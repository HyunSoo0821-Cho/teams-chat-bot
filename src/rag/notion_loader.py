import os
import logging
import hashlib
import psycopg
from notion_client import Client
from dotenv import load_dotenv
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_openai import OpenAIEmbeddings
from langchain_pinecone import PineconeVectorStore
from pinecone import Pinecone

load_dotenv()

logger = logging.getLogger(__name__)

NOTION_API_KEY = os.getenv("NOTION_API_KEY")
PINECONE_API_KEY = os.getenv("PINECONE_API_KEY")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
DATABASE_URL = os.getenv("DATABASE_URL")
INDEX_NAME = "est-chatbot-index"
EMBEDDING_MODEL = "text-embedding-3-small"

# 타입 태그 기준 포함 카테고리
INCLUDED_TYPES = {"복지/지원", "인사제도", "서비스/시설", "프로세스/내규", "행정/계약/품의", "메뉴얼", "SW인프라팀"}

# 미태깅 페이지 제목 패턴 (포함)
UNTAGGED_INCLUDE_KEYWORDS = ("가이드", "안내", "메뉴얼", "매뉴얼", "방법", "인사", "복지", "채용", "휴가", "급여", "연봉")


def _load_sync_state() -> dict:
    if not DATABASE_URL:
        return {}
    try:
        with psycopg.connect(DATABASE_URL) as conn:
            rows = conn.execute(
                "SELECT page_id, last_edited_time FROM chatbot.notion_sync_state"
            ).fetchall()
            return {r[0]: r[1] for r in rows}
    except Exception as e:
        logger.warning(f"싱크 상태 로드 실패, 전체 싱크 수행: {e}")
        return {}


def _save_sync_state(state: dict) -> None:
    if not DATABASE_URL:
        return
    try:
        with psycopg.connect(DATABASE_URL) as conn:
            conn.execute("DELETE FROM chatbot.notion_sync_state")
            for page_id, last_edited_time in state.items():
                conn.execute(
                    "INSERT INTO chatbot.notion_sync_state(page_id, last_edited_time) VALUES (%s, %s)",
                    (page_id, last_edited_time)
                )
    except Exception as e:
        logger.error(f"싱크 상태 저장 실패: {e}")


def _page_id_hash(page_id: str) -> str:
    return hashlib.sha256(page_id.encode()).hexdigest()


def _get_title(page: dict) -> str:
    for v in page.get("properties", {}).values():
        if v.get("type") == "title":
            parts = v.get("title", [])
            return parts[0]["plain_text"] if parts else ""
    return ""


def _get_types(page: dict) -> list[str]:
    prop = page.get("properties", {}).get("타입", {})
    return [s["name"] for s in prop.get("multi_select", [])]


def _is_rag_target(page: dict) -> bool:
    types = _get_types(page)
    if any(t in INCLUDED_TYPES for t in types):
        return True
    title = _get_title(page)
    return any(kw in title for kw in UNTAGGED_INCLUDE_KEYWORDS)


_notion_client = None

def _get_client() -> Client:
    global _notion_client
    if _notion_client is None:
        _notion_client = Client(auth=NOTION_API_KEY)
    return _notion_client


def fetch_rag_pages() -> list[dict]:
    client = _get_client()
    all_pages = []
    cursor = None

    while True:
        params = {"page_size": 100}
        if cursor:
            params["start_cursor"] = cursor
        res = client.search(**params)
        for item in res.get("results", []):
            if item.get("object") == "page" and _is_rag_target(item):
                all_pages.append({
                    "id": item["id"],
                    "title": _get_title(item),
                    "last_edited_time": item["last_edited_time"],
                    "타입": _get_types(item),
                    "url": item.get("url", ""),
                })
        if not res.get("has_more"):
            break
        cursor = res.get("next_cursor")

    logger.info(f"RAG 대상 페이지 {len(all_pages)}개 수집 완료")
    return all_pages


def fetch_page_text(page_id: str) -> str:
    client = _get_client()
    lines = []
    cursor = None

    while True:
        params = {"block_id": page_id, "page_size": 100}
        if cursor:
            params["start_cursor"] = cursor
        res = client.blocks.children.list(**params)

        for block in res.get("results", []):
            text = _extract_block_text(block)
            if text:
                lines.append(text)

        if not res.get("has_more"):
            break
        cursor = res.get("next_cursor")

    return "\n".join(lines)


def _extract_block_text(block: dict) -> str:
    block_type = block.get("type", "")
    content = block.get(block_type, {})
    rich_text = content.get("rich_text", [])
    text = "".join(t.get("plain_text", "") for t in rich_text)

    prefixes = {
        "heading_1": "# ",
        "heading_2": "## ",
        "heading_3": "### ",
        "bulleted_list_item": "- ",
        "numbered_list_item": "1. ",
        "toggle": "- ",
    }
    return prefixes.get(block_type, "") + text if text else ""


def _batched(items, size=100):
    items = list(items)
    for i in range(0, len(items), size):
        yield items[i:i + size]


def sync_notion_to_pinecone() -> dict:
    if not NOTION_API_KEY:
        raise RuntimeError("NOTION_API_KEY 환경변수가 설정되지 않았습니다.")

    logger.info("노션 RAG 싱크 시작...")
    pages = fetch_rag_pages()
    current = {p["id"]: p["last_edited_time"] for p in pages}
    prev_state = _load_sync_state()

    new_ids = set(current) - set(prev_state)
    deleted_ids = set(prev_state) - set(current)
    changed_ids = {pid for pid in set(current) & set(prev_state) if current[pid] != prev_state[pid]}

    page_map = {p["id"]: p for p in pages}
    counters = {"added": 0, "updated": 0, "deleted": 0, "unchanged": len(current) - len(new_ids) - len(changed_ids)}

    pc = Pinecone(api_key=PINECONE_API_KEY)
    index = pc.Index(INDEX_NAME)
    embeddings = OpenAIEmbeddings(model=EMBEDDING_MODEL)
    splitter = RecursiveCharacterTextSplitter(chunk_size=1000, chunk_overlap=200)

    # 삭제된 페이지 벡터 제거
    for pid in deleted_ids:
        pid_hash = _page_id_hash(pid)
        existing_ids = []
        for page in index.list(prefix=pid_hash):
            existing_ids.extend(page)
        for batch in _batched(existing_ids):
            index.delete(ids=batch)
        counters["deleted"] += 1
        logger.info(f"삭제: {pid}")

    # 신규 + 변경 페이지 임베딩 업로드
    to_upsert = [(pid, "added") for pid in new_ids] + [(pid, "updated") for pid in changed_ids]

    for pid, change_type in to_upsert:
        page = page_map[pid]
        try:
            text = fetch_page_text(pid)
            if not text.strip():
                logger.warning(f"본문 없음 스킵: {page['title']}")
                current.pop(pid, None)
                continue

            doc = Document(
                page_content=text,
                metadata={
                    "source": page["title"],
                    "notion_id": pid,
                    "타입": ", ".join(page["타입"]),
                    "last_edited_time": page["last_edited_time"],
                    "url": page["url"],
                }
            )
            chunks = splitter.split_documents([doc])
            pid_hash = _page_id_hash(pid)
            chunk_ids = [f"{pid_hash}#{i}" for i in range(len(chunks))]

            # 변경 시 기존 벡터 먼저 제거
            if change_type == "updated":
                existing_ids = []
                for page_res in index.list(prefix=pid_hash):
                    existing_ids.extend(page_res)
                for batch in _batched(existing_ids):
                    index.delete(ids=batch)

            PineconeVectorStore.from_documents(
                chunks,
                embeddings,
                index_name=INDEX_NAME,
                ids=chunk_ids,
            )
            counters["added" if change_type == "added" else "updated"] += 1
            logger.info(f"{change_type}: {page['title']} ({len(chunks)}청크)")

        except Exception as e:
            logger.error(f"페이지 처리 실패 {page['title']}: {e}")

    _save_sync_state(current)
    logger.info(f"싱크 완료: {counters}")
    return counters
