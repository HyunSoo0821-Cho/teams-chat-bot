import os
from dotenv import load_dotenv
from langchain_openai import OpenAIEmbeddings, ChatOpenAI
from langchain_pinecone import PineconeVectorStore
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import RunnablePassthrough
from langchain_core.output_parsers import StrOutputParser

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
# 2. 검색기(Retriever) 및 포매터 설정
# =====================================================================
def get_retriever():
    """안전하게 연결된 VectorStore로부터 검색기(Retriever)를 생성하여 반환합니다."""
    vectorstore = get_vectorstore()
    if vectorstore is None:
        print("[Main DB] 검색기 생성 실패: VectorStore 연결이 불안정합니다.")
        return None # 연결 실패 시 안전하게 None 리턴
    
    # OpenAI 임베딩은 코사인 유사도 점수가 전반적으로 높게 나오는 경향이 있으므로
    # 점수 기반 필터링(score_threshold)을 0.5 이상으로 설정하여 엉뚱한 문서를 걸러냅니다.
    return vectorstore.as_retriever(
        search_type="similarity_score_threshold",
        search_kwargs={"k": 3, "score_threshold": 0.5} 
    )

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

[참고 문서]
{context}

[질문]
{question}

답변:"""

prompt = ChatPromptTemplate.from_template(template)

# =====================================================================
# 4. 메인 인터페이스 함수 (최종 RAG 파이프라인 실행)
# =====================================================================
def ask_chatbot(question: str) -> str:
    """외부(app.py나 bot.py)에서 질문을 던질 때 호출하는 메인 함수"""
    try:
        # 질문 시점에 검색기(Retriever) 조사
        retriever = get_retriever()

        if retriever is None:
            return "현재 사내 문서 데이터베이스 시스템 연결이 원활하지 않습니다. 잠시 후 다시 시도해주세요."
        

        # LCEL(LangChain Expression Language) 기반의 RAG 파이프라인 구성
        # 검색기 유효할 때 파이프라인 조립
        rag_chain = (
            {"context": retriever | format_docs, "question": RunnablePassthrough()}
            | prompt
            | llm
            | StrOutputParser()
        )
        response = rag_chain.invoke(question)
        return response

    except Exception as e:
        return f"문서를 검색하고 답변을 생성하는 중 오류가 발생했습니다: {str(e)}"