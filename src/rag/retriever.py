import os
from dotenv import load_dotenv
import logging
import threading
import time
from contextlib import asynccontextmanager
from fastapi import FastAPI
from langchain_openai import OpenAIEmbeddings
from langchain_pinecone import PineconeVectorStore
from sentence_transformers import CrossEncoder

load_dotenv()
logger = logging.getLogger(__name__)

# =====================================================================
# 전역 설정 및 상수 정의
# =====================================================================
INDEX_NAME = "est-chatbot-index"

# 데이터 업로드 시 사용했던 1536 차원의 OpenAI 임베딩 모델을 동일하게 호출
embeddings = OpenAIEmbeddings(model="text-embedding-3-small")

_global_vectorstore = None
_last_failure_time = None
_lock = threading.Lock()
RETRY_COOLDOWN = 5

_reranker_model = None

# =====================================================================
# lifespan: 앱 시작/종료 시 1회 실행
# =====================================================================
@asynccontextmanager
async def lifespan(app: FastAPI):
    global _reranker_model

    try:
        _reranker_model = CrossEncoder("BAAI/bge-reranker-v2-m3")
        logger.info("CrossEncoder 로드 성공!")
    except Exception as e:
        logger.error(f"CrossEncoder 로드 실패: {e}")

    yield

# =====================================================================

def get_vectorstore():
    """ Pinecone 연결을 반환하되,
    - 연결 실패 시 RETRY_COOLDOWN(30초) 후 자동 재시도
    - threading.Lock으로 동시 요청 시 중복 연결 방지
    """
    global _global_vectorstore, _last_failure_time

    # 이미 연결된 경우 즉시 재사용(정상)
    if _global_vectorstore is not None:
        return _global_vectorstore
    
    with _lock:
        # 락 진입 전 다른 스레드가 이미 연결했을 수 있으므로 재확인
        if _global_vectorstore is not None:
            return _global_vectorstore

        # 쿨다운 체크: 최근 실패 후 5초 이내면 재시도 스킵
        if _last_failure_time is not None:
            elapsed = time.time() - _last_failure_time
            if elapsed < RETRY_COOLDOWN:
                logger.warning(f"재시도 대기 중... {int(RETRY_COOLDOWN - elapsed)}초 후 가능")
                return None

        # 연결 재시도
        try:
            _global_vectorstore = PineconeVectorStore(
                index_name=INDEX_NAME,
                embedding=embeddings
            )
            _last_failure_time = None
            logger.info("PineconeVectorStore 연결 성공!")
            return _global_vectorstore

        except Exception as e:
            logger.error(f"PineconeVectorStore 연결 실패: {e}")
            _last_failure_time = time.time()
            return None
# =====================================================================
# 리랭킹이 적용된 검색기(Retriever) 및 포매터 설정
# =====================================================================

def get_reranker():
    if _reranker_model is None:
        logger.error("CrossEncoder 로드에 실패하여 리랭킹을 사용할 수 없습니다.")
        return None
    return _reranker_model

def get_retriever():
    vectorstore = get_vectorstore()
    if vectorstore is None:
        logger.error("벡터DB 연결 실패: Pinecone 연결이 원활하지 않습니다.")
        return None

    return vectorstore.as_retriever(
        search_type="similarity_score_threshold",
        search_kwargs={"k": 10, "score_threshold": 0.3}
    )

def rerank_documents(question: str, docs: list) -> list:
    """검색된 문서들을 질문과 함께 리랭킹하여 최상위 3개 문서 선택"""
    if not docs:
        return []

    reranker_model = get_reranker()
    if reranker_model is None:
        raise RuntimeError("CrossEncoder 로드 실패로 리랭킹을 수행할 수 없습니다.")
    
    pairs = [(question, doc.page_content) for doc in docs]
    scores = reranker_model.predict(pairs)

    for idx, score in enumerate(scores):
        docs[idx].metadata["rerank_score"] = float(score)

    ranked_docs = sorted(docs, key=lambda x: x.metadata["rerank_score"], reverse=True)
    final_docs = [doc for doc in ranked_docs if doc.metadata["rerank_score"] >= 0.3][:3]

    if not final_docs:
        logger.info("[Reranker] 모든 문서가 임계치(0.3) 미달입니다.")
        return []

    return final_docs


def format_docs(docs):
    """검색된 문서 객체를 프롬프트에 넣을 수 있는 하나의 문자열로 포매팅합니다."""
    if not docs:
        return "관련 문서 없음"
    
    result = []
    for doc in docs:
        source = doc.metadata.get("source", "알 수 없음")
        url = doc.metadata.get("url", "")
        result.append(f"내용: {doc.page_content}\n제목: {source}\nURL: {url}")
    return "\n\n".join(result)
