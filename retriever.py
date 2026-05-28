import os
from dotenv import load_dotenv
from langchain_openai import OpenAIEmbeddings
from langchain_pinecone import PineconeVectorStore
from sentence_transformers import CrossEncoder

load_dotenv()

# =====================================================================
# 전역 설정 및 상수 정의
# =====================================================================
INDEX_NAME = "est-chatbot-index"

# 데이터 업로드 시 사용했던 1536 차원의 OpenAI 임베딩 모델을 동일하게 호출
embeddings = OpenAIEmbeddings(model="text-embedding-3-small")

# [지연 초기화] 기존 코드 : 전역 공간에 바로 정의 -> pinecone 서버 오류 시 전체 코드가 실행되지 않는 문제 발생
_global_vectorstore = None

def get_vectorstore():
    global _global_vectorstore

    if _global_vectorstore is None:
        try:
            _global_vectorstore = PineconeVectorStore(
                index_name=INDEX_NAME,
                embedding=embeddings
            )
            print("[Main DB] PineconeVectorStore 연결 성공!")

        except Exception as e:
            print(f"[Main DB] PineconeVectorStore 연결 실패: {e}")
            return None

    return _global_vectorstore

# =====================================================================
# 리랭킹이 적용된 검색기(Retriever) 및 포매터 설정
# =====================================================================
_reranker_model = None

def get_reranker():
    global _reranker_model
    if _reranker_model is None:
        _reranker_model = CrossEncoder("BAAI/bge-reranker-v2-m3")
    return _reranker_model

def get_retriever():
    vectorstore = get_vectorstore()
    if vectorstore is None:
        print("벡터DB 연결 실패: Pinecone 연결이 원활하지 않습니다.")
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
    pairs = [(question, doc.page_content) for doc in docs]
    scores = reranker_model.predict(pairs)

    for idx, score in enumerate(scores):
        docs[idx].metadata["rerank_score"] = float(score)

    ranked_docs = sorted(docs, key=lambda x: x.metadata["rerank_score"], reverse=True)
    final_docs = [doc for doc in ranked_docs if doc.metadata["rerank_score"] >= 0.5][:3]

    if not final_docs:
        print("[Reranker] 모든 문서가 임계치(0.5) 미달입니다.")
        return []

    return final_docs


def format_docs(docs):
    """검색된 문서 객체를 프롬프트에 넣을 수 있는 하나의 문자열로 포매팅합니다."""
    if not docs:
        return "관련 문서 없음"
    return "\n\n".join([f"내용: {doc.page_content}\n출처: {doc.metadata.get('source', '알 수 없음')}" for doc in docs])
