import os
import logging
import hashlib
import psycopg
from notion_client import Client
from notion_client.errors import APIResponseError
from dotenv import load_dotenv
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter, MarkdownHeaderTextSplitter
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

# [C1 제거, 2026-07-10] 이름 화이트리스트('메뉴얼 DB') 폐지 — 통합에 공유된 모든 DB를 수집 대상으로.
# 배경: 특정 DB('...메뉴얼 DB')에만 있는 문서로 지식이 한정돼, 다른 DB의 규정(예: 장기근속/포상)을
#  답하지 못하는 문제. 이제 모든 DB를 읽고 문장유사도+리랭커로 관련 문서를 골라 답한다.
# 민감정보 유입 차단은 [C2] 페이지별 '게시' 체크박스로만 수행 — '게시' 속성이 없는 DB는 스킵한다.

# (legacy, 미사용) 화이트리스트 전환 전의 태그/제목 키워드 필터 — 참고용으로만 유지
INCLUDED_TYPES = {"복지/지원", "인사제도", "서비스/시설", "프로세스/내규", "행정/계약/품의", "메뉴얼", "SW인프라팀"}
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


def _get_corps(page: dict) -> list[str]:
    """'법인' 다중선택 속성 (C3 법인 구분용 메타데이터)."""
    prop = page.get("properties", {}).get("법인", {})
    return [s["name"] for s in prop.get("multi_select", [])]


def _is_rag_target(page: dict) -> bool:
    """(legacy, 미사용) 화이트리스트 전환 전 필터 — fetch_rag_pages가 더 이상 호출하지 않음."""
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


def _normalize_title(title: str) -> str:
    return "".join(title.split()).lower()


def dedupe_and_filter(pages: list[dict]) -> tuple[list[dict], list[dict], list[dict]]:
    """소스 중복/초안/템플릿 정리(P1-3 (b)).
    - 초안('초안')·템플릿('템플릿') 제목은 제외
    - 동일 제목(공백/대소문자 무시)은 1개만 유지: 태그 있음 > 본문 김 > 최근 수정 순
    반환: (유지, 제외_초안템플릿, 제외_중복)
    """
    excluded_dt = [p for p in pages if ("초안" in p["title"] or "템플릿" in p["title"])]
    candidates = [p for p in pages if p not in excluded_dt]

    groups: dict[str, list[dict]] = {}
    for p in candidates:
        groups.setdefault(_normalize_title(p["title"]), []).append(p)

    text_len_cache: dict[str, int] = {}
    def _len(p):
        if p["id"] not in text_len_cache:
            try:
                text_len_cache[p["id"]] = len(fetch_page_text(p["id"]))
            except Exception:
                text_len_cache[p["id"]] = 0
        return text_len_cache[p["id"]]

    winners, dup_losers = [], []
    for _, ps in groups.items():
        if len(ps) == 1:
            winners.append(ps[0])
            continue
        best = max(ps, key=lambda p: (bool(p["타입"]), _len(p), p["last_edited_time"]))
        winners.append(best)
        dup_losers.extend([p for p in ps if p is not best])

    return winners, excluded_dt, dup_losers


def _list_all_data_sources() -> list[dict]:
    """통합(integration)에 공유된 모든 데이터소스(DB) 목록.
    (기존 [C1] '메뉴얼 DB' 이름 화이트리스트 제거 — 이름 무관 전부 수집 후보로.
     실제 노출 여부는 [C2] 페이지 '게시' 체크로 결정한다.)"""
    client = _get_client()
    found, cursor = [], None
    while True:
        params = {"page_size": 100, "filter": {"value": "data_source", "property": "object"}}
        if cursor:
            params["start_cursor"] = cursor
        res = client.search(**params)
        for ds in res.get("results", []):
            name = "".join(t.get("plain_text", "") for t in ds.get("title", []))
            found.append({"id": ds["id"], "name": name})
        if not res.get("has_more"):
            break
        cursor = res.get("next_cursor")
    logger.info(f"수집 후보 DB {len(found)}개: {[d['name'] for d in found]}")
    return found


def fetch_rag_pages() -> list[dict]:
    """[C2] 모든 DB를 순회하며 '게시' 체크된 페이지만 수집.
    '게시'(checkbox) 속성이 없는 DB는 매뉴얼 규약을 따르지 않는 DB로 보고 건너뛴다
    → 회의록·개발문서·개인정보 등 비규격 DB가 통째로 유입되는 것을 방지."""
    client = _get_client()
    all_pages = []
    skipped_no_flag = []

    for src in _list_all_data_sources():
        cursor = None
        while True:
            body = {
                "page_size": 100,
                # [C2] '게시' 체크박스가 켜진 문서만 (미완성/내부용/민감 문서 노출 방지)
                "filter": {"property": "게시", "checkbox": {"equals": True}},
            }
            if cursor:
                body["start_cursor"] = cursor
            try:
                res = client.request(path=f"data_sources/{src['id']}/query", method="POST", body=body)
            except APIResponseError:
                # '게시' 속성이 없는 DB → 수집 대상 아님으로 간주하고 스킵
                skipped_no_flag.append(src["name"])
                break
            for item in res.get("results", []):
                all_pages.append({
                    "id": item["id"],
                    "title": _get_title(item),
                    "last_edited_time": item["last_edited_time"],
                    "타입": _get_types(item),
                    "법인": _get_corps(item),
                    "url": item.get("url", ""),
                    "소속DB": src["name"],
                })
            if not res.get("has_more"):
                break
            cursor = res.get("next_cursor")

    logger.info(
        f"RAG 대상 페이지 {len(all_pages)}개 수집 완료 (게시 체크 문서만). "
        f"'게시' 속성 없어 스킵한 DB {len(skipped_no_flag)}개: {skipped_no_flag}"
    )
    return all_pages


def _fetch_block_lines(block_id: str, depth: int = 0) -> list[str]:
    """블록과 그 하위(중첩) 블록의 텍스트를 재귀적으로 수집.
    기존에는 최상위 블록만 읽어 토글·표·컬럼·중첩 리스트 안의 내용이 누락됐음.
    (예: '경조사 지원' 617자 → 2174자, FAQ 답변 등 다수 누락 — 실증 후 수정)
    """
    if depth > 8:  # 비정상적 깊이로 인한 무한 재귀/과다 호출 방지
        return []
    client = _get_client()
    lines: list[str] = []
    cursor = None

    while True:
        params = {"block_id": block_id, "page_size": 100}
        if cursor:
            params["start_cursor"] = cursor
        res = client.blocks.children.list(**params)

        for block in res.get("results", []):
            text = _extract_block_text(block)
            if text:
                lines.append(("  " * depth) + text)
            # child_page(별도 페이지)는 그 자체가 독립 RAG 대상이므로 제외,
            # 그 외 자식이 있는 블록(토글·컬럼·표·중첩리스트 등)은 재귀 수집
            if block.get("has_children") and block.get("type") != "child_page":
                lines.extend(_fetch_block_lines(block["id"], depth + 1))

        if not res.get("has_more"):
            break
        cursor = res.get("next_cursor")

    return lines


def fetch_page_text(page_id: str) -> str:
    return "\n".join(_fetch_block_lines(page_id))


def _extract_block_text(block: dict) -> str:
    block_type = block.get("type", "")
    content = block.get(block_type, {})

    # 표(table)의 각 행(table_row)은 rich_text가 아니라 cells(2차원) 구조라 별도 처리
    if block_type == "table_row":
        cells = content.get("cells", [])
        row = " | ".join(
            "".join(t.get("plain_text", "") for t in cell) for cell in cells
        )
        return row if row.strip(" |") else ""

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


# ── 구조 인식 청킹(P2-8) ──
# 기존: 글자수(1000)만 기준 → 소제목/FAQ Q&A가 청크 경계에서 잘림.
# 개선: 소제목(#/##/###)으로 먼저 섹션 분할 → 긴 섹션만 세분.
#       섹션·FAQ Q&A가 한 청크에 유지되어 검색·답변 정확도 향상.
# (튜닝 실험 후 복원, 2026-07-10) chunk_size 550 실험 → answerable 정답률 100%→62% 급락
#   (복지포인트·연차 일수 등 정답 청크를 검색이 놓침)으로 1000/200 복원. 벤치 근거: eval/tune_result.md
_HEADERS_TO_SPLIT = [("#", "h1"), ("##", "h2"), ("###", "h3")]
_md_splitter = MarkdownHeaderTextSplitter(headers_to_split_on=_HEADERS_TO_SPLIT, strip_headers=False)
_char_splitter = RecursiveCharacterTextSplitter(chunk_size=1000, chunk_overlap=200)


def _chunk_page(text: str, base_metadata: dict) -> list[Document]:
    try:
        sections = _md_splitter.split_text(text)
    except Exception as e:
        logger.warning(f"헤더 분할 실패, 글자수 분할로 폴백: {e}")
        sections = []
    if not sections:
        sections = [Document(page_content=text)]

    docs = []
    for sec in sections:
        header_path = " > ".join(
            str(v) for k, v in sec.metadata.items() if k in ("h1", "h2", "h3") and v
        )
        meta = dict(base_metadata)
        if header_path:
            meta["section"] = header_path
        docs.append(Document(page_content=sec.page_content, metadata=meta))

    # 1000자 초과 섹션만 세분(메타데이터 보존)
    return _char_splitter.split_documents(docs)


def sync_notion_to_pinecone() -> dict:
    if not NOTION_API_KEY:
        raise RuntimeError("NOTION_API_KEY 환경변수가 설정되지 않았습니다.")

    logger.info("노션 RAG 싱크 시작...")
    pages = fetch_rag_pages()
    pages, excluded_dt, dup_losers = dedupe_and_filter(pages)
    logger.info(
        f"소스 필터 적용: 유지 {len(pages)}개 "
        f"(초안·템플릿 제외 {len(excluded_dt)}, 중복 제외 {len(dup_losers)})"
    )
    current = {p["id"]: p["last_edited_time"] for p in pages}
    prev_state = _load_sync_state()

    new_ids = set(current) - set(prev_state)
    deleted_ids = set(prev_state) - set(current)
    changed_ids = {pid for pid in set(current) & set(prev_state) if current[pid] != prev_state[pid]}

    page_map = {p["id"]: p for p in pages}
    counters = {"added": 0, "updated": 0, "deleted": 0, "unchanged": len(current) - len(new_ids) - len(changed_ids), "failed": 0}

    pc = Pinecone(api_key=PINECONE_API_KEY)
    index = pc.Index(INDEX_NAME)
    embeddings = OpenAIEmbeddings(model=EMBEDDING_MODEL)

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

            base_metadata = {
                "source": page["title"],
                "notion_id": pid,
                "타입": ", ".join(page["타입"]),
                "법인": page.get("법인", []),  # C3(법인 구분 필터)용 — multi_select 그대로 리스트 저장
                "last_edited_time": page["last_edited_time"],
                "url": page["url"],
            }
            chunks = _chunk_page(text, base_metadata)
            pid_hash = _page_id_hash(pid)
            chunk_ids = [f"{pid_hash}#{i}" for i in range(len(chunks))]

            # 새 벡터를 먼저 upsert(동일 id 덮어쓰기) → 실패해도 기존 벡터가 보존됨
            PineconeVectorStore.from_documents(
                chunks,
                embeddings,
                index_name=INDEX_NAME,
                ids=chunk_ids,
            )
            # 변경 페이지: 청크 수가 줄어든 경우 새 청크 집합에 없는 옛 청크(orphan)만 제거
            if change_type == "updated":
                new_id_set = set(chunk_ids)
                stale = []
                for page_res in index.list(prefix=pid_hash):
                    stale.extend(i for i in page_res if i not in new_id_set)
                for batch in _batched(stale):
                    index.delete(ids=batch)

            counters["added" if change_type == "added" else "updated"] += 1
            logger.info(f"{change_type}: {page['title']} ({len(chunks)}청크)")

        except Exception as e:
            # 실패한 페이지는 '싱크됨'으로 저장하지 않음 → 다음 싱크에서 자동 재시도
            logger.error(f"페이지 처리 실패(재시도 대상) {page['title']}: {e}")
            current.pop(pid, None)
            counters["failed"] += 1

    _save_sync_state(current)
    logger.info(f"싱크 완료: {counters}")
    return counters
