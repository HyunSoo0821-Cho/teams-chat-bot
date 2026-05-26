import os
import time
import hashlib
from dotenv import load_dotenv
from langchain_text_splitters import RecursiveCharacterTextSplitter, MarkdownHeaderTextSplitter
from langchain_openai import OpenAIEmbeddings
from langchain_pinecone import PineconeVectorStore
from pinecone import Pinecone, ServerlessSpec

# md와 pdf를 병합하여 Document 객체로 반환하는 함수
from data_loader import load_and_merge_data 

load_dotenv()

PINECONE_API_KEY = os.getenv("PINECONE_API_KEY")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")

# apikey 받으면 ifnot 제대로 작동하는지 확인필요
if not PINECONE_API_KEY:
    raise EnvironmentError("PINECONE_API_KEY가 .env 파일에 설정되어 있지 않습니다.")
if not OPENAI_API_KEY:
    raise EnvironmentError("OPENAI_API_KEY가 .env 파일에 설정되어 있지 않습니다.")

INDEX_NAME = "est-chatbot-index"
EMBEDDING_MODEL = "text-embedding-3-small"
EMBEDDING_DIM = 1536

# 내용이 달라져도 같은 파일에 같은 ID 적용
def _file_id(source: str) -> str:
    return hashlib.sha256(source.encode("utf-8")).hexdigest()

# 파일 내용에 대한 값으로 변경사항 감지
def _content_hash(text: str) -> str:
    return hashlib.sha256(("v2:" + text).encode("utf-8")).hexdigest()

# pinecone 작업량 조절
def _batched(items, size=1000):
    items = list(items)
    for i in range(0, len(items), size):
        yield items[i:i + size]

# 새로운 인덱스는 생성
def _ensure_index(pc: Pinecone) -> None:
    if INDEX_NAME not in pc.list_indexes().names():
        print(f"'{INDEX_NAME}' 인덱스가 존재하지 않습니다. 새로 생성합니다...")
        pc.create_index(
            name=INDEX_NAME,
            dimension=EMBEDDING_DIM,
            metric="cosine",
            spec=ServerlessSpec(
                cloud="aws",
                region="us-east-1"
            )
        )
        while not pc.describe_index(INDEX_NAME).status['ready']:
            time.sleep(1)
        print(f"'{INDEX_NAME}' 인덱스 준비 완료!")

# 기존 인덱스에서 파일 ID에 해당하는 벡터 ID 수집
def _collect_existing_ids(index):
    existing = {}
    for page in index.list():
        for vid in page:
            existing.setdefault(vid.split("#")[0], []).append(vid)
    return existing

# 마크다운 헤더는 쪼개지지 않게 방지
_HEADERS = [("#", "h1"), ("##", "h2"), ("###", "h3")]

def _build_chunks(docs):
    """파일 유형에 맞춰서 청크 생성.
    - .md : 헤더 단위로 1차 분할(섹션 경계/계층 보존) -> 너무 큰 섹션은 글자수로 2차 분할
    - 기타 : 기존 글자 수로만 분할
    부모 doc.metadata(source/folder/fid/file_hash/category/title)는 모든 청크에 전파됨.
    """
    char_splitter = RecursiveCharacterTextSplitter(chunk_size=1000, chunk_overlap=200)
    md_splitter = MarkdownHeaderTextSplitter(headers_to_split_on=_HEADERS, strip_headers=False)

    all_chunks = []
    for doc in docs:
        source = doc.metadata.get("source", "")
        if source.lower().endswith(".md"):
            sections = md_splitter.split_text(doc.page_content)
            for s in sections:
                s.metadata = {**doc.metadata, **s.metadata}
            all_chunks.extend(char_splitter.split_documents(sections))
        else:
            all_chunks.extend(char_splitter.split_documents([doc]))
    return all_chunks

def embed_and_upload():
    print("1. 데이터 탐색 및 병합 시작...")
    docs = load_and_merge_data("data")
    if not docs:
        print("업로드할 문서가 없습니다. 'data' 폴더를 확인해주세요.")
        return

    for doc in docs:
        doc.metadata["fid"] = _file_id(doc.metadata["source"])
        doc.metadata["file_hash"] = _content_hash(doc.page_content)

    print("2. 텍스트 청킹(분할) 시작...")
    chunks = _build_chunks(docs)
    print(f"총 {len(chunks)}개의 청크가 생성되었습니다.")

    current = {}
    counters = {}
    for ch in chunks:
        fid = ch.metadata["fid"]
        n = counters.get(fid, 0)
        counters[fid] = n + 1
        entry = current.setdefault(fid, {
            "source": ch.metadata.get("source", "unknown"),
            "file_hash": ch.metadata["file_hash"],
            "ids": [],
            "chunks": [],
        })
        entry["ids"].append(f"{fid}#{n}")
        entry["chunks"].append(ch)

    print("3. Pinecone 연결 및 환경 확인...")
    pc = Pinecone(api_key=PINECONE_API_KEY)
    _ensure_index(pc)
    index = pc.Index(INDEX_NAME)

    existing = _collect_existing_ids(index)
    current_fids = set(current)
    existing_fids = set(existing)

    orphan_fids = existing_fids - current_fids
    new_fids = current_fids - existing_fids
    present_fids = current_fids & existing_fids

    changed_fids, unchanged_fids = set(), set()
    # 파일 내용 감지되면 변경된 chunk만 업데이트
    if present_fids:
        stored = {}
        rep_ids = [f"{fid}#0" for fid in present_fids]
        for batch in _batched(rep_ids):
            res = index.fetch(ids=batch)
            for vid, vec in res.vectors.items():
                meta = vec.metadata or {}
                stored[vid.split("#")[0]] = meta.get("file_hash")
        for fid in present_fids:
            if stored.get(fid) != current[fid]["file_hash"]:
                changed_fids.add(fid)
            else:
                unchanged_fids.add(fid)

    # 삭제된 파일 벡터 제거
    for fid in orphan_fids:
        for batch in _batched(existing[fid]):
            index.delete(ids=batch)
        print(f"'{fid}'에 해당하는 벡터가 인덱스에서 제거되었습니다.")

    # chunk만 사라진 경우
    for fid in changed_fids:
        new_ids = set(current[fid]["ids"])
        surplus = [vid for vid in existing[fid] if vid not in new_ids]
        for batch in _batched(surplus):
            index.delete(ids=batch)

    # 전체 업데이트 말고 신규 & 변경된 파일만 업데이트
    embeddings = OpenAIEmbeddings(model=EMBEDDING_MODEL)
    up_chunks, up_ids = [], []
    for fid in (new_fids | changed_fids):
        up_chunks.extend(current[fid]["chunks"])
        up_ids.extend(current[fid]["ids"])

    if up_chunks:
        print(f"4. OpenAI 임베딩 변환 시작... {len(up_chunks)}개의 청크가 변환됩니다.")
        PineconeVectorStore.from_documents(
            up_chunks,
            embeddings,
            index_name=INDEX_NAME,
            ids=up_ids,
        )
    else:
        print("4. 임베딩 변환이 필요하지 않습니다. 모든 파일이 최신 상태입니다.")

    print("\n=== 동기화 요약 ===")
    print(f"신규 {len(new_fids)} / 변경 {len(changed_fids)} / 삭제 {len(orphan_fids)} / 유지 {len(unchanged_fids)}")
    print("완료되었습니다! Pinecone에서 인덱스를 확인해주세요.")

if __name__ == "__main__":
    embed_and_upload()