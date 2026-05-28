import os
import asyncio
from dotenv import load_dotenv
from langchain_openai import OpenAIEmbeddings, ChatOpenAI
from langchain_pinecone import PineconeVectorStore
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import RunnablePassthrough
from langchain_core.output_parsers import StrOutputParser
from chat_store import get_recent_context, record_turn
from sentence_transformers import CrossEncoder

# 환경 변수 로드
load_dotenv()

# =====================================================================
# 1. 전역 설정 및 상수 정의
# =====================================================================
INDEX_NAME = "est-chatbot-index"
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379")

# 데이터 업로드 시 사용했던 1536 차원의 OpenAI 임베딩 모델을 동일하게 호출
embeddings = OpenAIEmbeddings(model="text-embedding-3-small")

# [지연 초기화] 기존 코드 : 전역 공간에 바로 정의 -> pinecone 서버 오류 시 전체 코드가 실행되지 않는 문제 발생
_global_vectorstore = None

def get_vectorstore():
    # PineconeVectorStore 인스턴스를 반환하는 함수. 이미 생성된 인스턴스가 있으면 재사용하고, 없으면 새로 생성합니다.
    global _global_vectorstore

    if _global_vectorstore is None:
        try:
            _global_vectorstore = PineconeVectorStore(
                index_name=INDEX_NAME,
                embedding=embeddings
            )
            print("[Main DB] PineconeVectorStore 연결 성공!")

        except Exception as e:
            # 벡터DB 연결 실패 시에도 웹 서버 멈추지 않도록 예외 처리
            print(f"[Main DB] PineconeVectorStore 연결 실패: {e}")
            return None # 실패 시 안전하게 None 리턴

    return _global_vectorstore

# =====================================================================
# 2. 리랭킹이 적용된 검색기(Retriever) 및 포매터 설정
# =====================================================================
# 리랭커 모델(Multilingual 지원)
# 질문과 문서를 입력하고 유사도를 출력하는 CrossEncoder 모델
# 기존 검색기는 단어의 분포와 빈도 중심 유사도로 검색하지만, 리랭커는 문장 수준의 의미적 유사도를 평가하여 검색 결과를 재정렬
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
        return None # 벡터DB 연결 실패 시 안전하게 None 리턴
    
    return vectorstore.as_retriever(
        search_type = "similarity_score_threshold",
        search_kwargs = {"k": 10, "score_threshold": 0.3}
    )

def rerank_documents(question: str, docs: list) -> list:
    """검색된 문서들을 질문과 함께 리랭킹하여 최상위 3개 문서 선택"""
    if not docs:
        return []
    
    # 리랭커 모델 입력용 (질문, 문서내용) 쌍 구축
    reranker_model = get_reranker()

    pairs = [(question, doc.page_content) for doc in docs]
    scores = reranker_model.predict(pairs)

    # 문서 메타데이터에 리랭킹 스코어 기록 (검색기 스코어랑 별도)
    for idx, score in enumerate(scores):
        docs[idx].metadata["rerank_score"] = float(score)

    # 점수 기준 내림차순 정렬
    ranked_docs = sorted(docs, key = lambda x: x.metadata["rerank_score"], reverse=True)

    # 0.5 이상 문서만 통과시키고, 최종 3개로 제한 (추후 문제발생시 threshold 0.5보다 작게 시도)
    final_docs = [doc for doc in ranked_docs if doc.metadata["rerank_score"] >= 0.5][:3]

    # 예외처리 : 0.5점 넘은 문서가 0개인 경우
    if not final_docs:
        print("[Reranker] 모든 문서가 임계치(0.5) 미달입니다.")
        return [] # 빈 리스트 반환해서 추후에 "찾을 수 없습니다" 처리 유도
    
    return final_docs


def format_docs(docs):
    """검색된 문서 객체를 프롬프트에 넣을 수 있는 하나의 문자열로 포매팅합니다."""
    if not docs:
        return "관련 문서 없음"
    return "\n\n".join([f"내용: {doc.page_content}\n출처: {doc.metadata.get('source', '알 수 없음')}" for doc in docs])

# =====================================================================
# 3. LLM 및 프롬프트 기본 설정
# =====================================================================
# gpt-4o-mini 모델 사용
llm = ChatOpenAI(model="gpt-4o-mini", temperature=0)

# 프롬프트 템플릿 설정 (할루시네이션 방지)
template = """당신은 사내 규정 및 가이드를 친절하고 정확하게 안내하는 AI 비서입니다.
아래 제공된 [참고 문서]의 내용만을 바탕으로 사용자의 [질문]에 답변하세요.
[참고 문서]에 질문에 대한 정보가 없다면, 본인의 지식을 지어내지 말고 "제공된 사내 규정 문서에서는 해당 내용을 찾을 수 없습니다."라고 명확히 답변하세요.
답변은 읽기 쉽게 정리해주고, 참고한 내용의 파일 경로(출처)를 명시해주세요.

[이전 대화]
{history}

[참고 문서]
{context}

[질문]
{question}

답변:"""

prompt = ChatPromptTemplate.from_template(template)

# =====================================================================
# 4. 메인 인터페이스 함수 (최종 RAG 파이프라인 실행)
# =====================================================================
def ask_chatbot(question: str, user_id: str) -> str:
    """외부(app.py나 bot.py)에서 질문을 던질 때 호출하는 메인 함수"""
    try:
        # 질문 시점에 검색기(Retriever) 조사
        retriever = get_retriever()

        if retriever is None:
            return "현재 사내 문서 데이터베이스 시스템 연결이 원활하지 않습니다. 잠시 후 다시 시도해주세요."
        
        # 4-0. 이전 대화기록 불러오기
        history_list = get_recent_context(user_id) # [{"role": ..., "content": ...}] 형태로 반환
        history = "\n".join([f"{h['role']}: {h['content']}" for h in history_list]) or "없음" # 대화 기록이 없는 경우 "없음"으로 표시

        # 4-1. Pinecone에서 1차 후보 문서 추출(최대 10개)
        initial_docs = retriever.invoke(question)

        # 4-2. 리랭킹 모델로 후보 문서 재정렬 및 상위 3개 선택
        final_docs = rerank_documents(question, initial_docs)

        # 4-3. 최종 문서들을 프롬프트에 넣을 수 있는 문자열로 포매팅
        context = format_docs(final_docs)

        chain = prompt | llm | StrOutputParser()
        response = chain.invoke({
            "history": history,
            "context": context,
            "question": question})
        record_turn(user_id, question, response) # 대화 기록 저장
        return response

    except Exception as e:
        return f"문서를 검색하고 답변을 생성하는 중 오류가 발생했습니다: {str(e)}"

# =====================================================================
# 5. 스트리밍 인터페이스 함수 26.5.27
# =====================================================================
async def stream_chatbot(question: str, user_id: str):
    """토큰 단위로 답변을 yield하는 스트리밍 함수. bot.py에서 실시간 메시지 업데이트에 사용."""
    try:
        retriever = get_retriever()
        if retriever is None:
            yield "현재 사내 문서 데이터베이스 시스템 연결이 원활하지 않습니다. 잠시 후 다시 시도해주세요."
            return

        history_list = get_recent_context(user_id)
        history = "\n".join([f"{h['role']}: {h['content']}" for h in history_list]) or "없음"

        # Pinecone 검색과 리랭킹은 동기 함수라 별도 스레드에서 실행 26.5.27
        initial_docs = await asyncio.to_thread(retriever.invoke, question)
        final_docs = await asyncio.to_thread(rerank_documents, question, initial_docs)
        context = format_docs(final_docs)

        chain = prompt | llm | StrOutputParser()
        full_response = ""
        async for chunk in chain.astream({"history": history, "context": context, "question": question}):
            full_response += chunk
            yield chunk

        # 스트리밍 완료 후 DB 저장 26.5.27
        await asyncio.to_thread(record_turn, user_id, question, full_response)

    except Exception as e:
        yield f"문서를 검색하고 답변을 생성하는 중 오류가 발생했습니다: {str(e)}"