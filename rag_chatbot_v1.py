import os
from dotenv import load_dotenv
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_pinecone import PineconeVectorStore

from langchain_core.prompts import PromptTemplate
from langchain_core.runnables import RunnablePassthrough
from langchain_core.output_parsers import StrOutputParser

# 테스트용 더미 LLM (프로덕션: ChatOpenAI/ALAN 으로 교체)
from langchain_community.llms import FakeListLLM
# from langchain_openai import ChatOpenAI (개인 키 사용 예정)
# from langchain_ollama import ChatOllama

load_dotenv()

# --- 1. Pinecone 벡터 스토어 설정 ---
index_name = "est-chatbot-index"
embeddings = HuggingFaceEmbeddings(model_name="intfloat/multilingual-e5-small")
vector_store = PineconeVectorStore.from_existing_index(
    index_name=index_name,
    embedding=embeddings
)

# --- 2. 유사도 임계값 기반 문서 검색 ---
# k: 검색할 문서 개수, threshold: 유사도 임계값 (0.85 이상만 채택)
def retrieve_with_threshold(query, k=3, threshold=0.85):
    print(f"\n검색어: {query}")
    results = vector_store.similarity_search_with_score(query, k=k)
    
    valid_docs = []
    for doc, score in results:
        preview = doc.page_content.replace('\n', ' ')[:30] # 앞부분 30자 미리보기
        
        if score >= threshold:
            print(f"[채택] 유사도: {score:.4f} | 내용: {preview}...")
            valid_docs.append(doc)
        else:
            print(f"[제외] 유사도: {score:.4f} | 기준({threshold}) 미달 | 내용: {preview}...")
            
    if not valid_docs:
        return None 
    
    return "\n\n".join([d.page_content for d in valid_docs])

# --- 3. RAG 프롬프트 템플릿 ---
template = """
당신은 사내 규정 안내 봇입니다. 
아래 [참고 문서]에 있는 내용만 가지고 대답하세요.

[제약 사항]
1. 답변은 **Markdown 문법(볼드체, 리스트 등)을 절대 사용하지 마세요**.
2. 그냥 사람이 말하듯이 평범한 줄글(Plain Text)로 작성하세요.
3. 문서에 없는 내용은 "죄송합니다. 관련 정보를 찾을 수 없습니다."라고 답하세요

[참고 문서]
{context}

질문: {question}
답변:"""

prompt = PromptTemplate.from_template(template)

# --- 4. LLM 설정 ---
llm = FakeListLLM(responses=["(LLM이 연결되면 답변이 생성됩니다.)"])
# llm = ChatOpenAI(model="gpt-4o-mini", api_key="sk-...")
# print("로컬 LLM(Ollama)을 불러오는 중입니다...")
# llm = ChatOllama(model="qwen3:8b")

# --- 5. 챗봇 함수 ---
# 문서 검색 → LLM 답변 생성
def ask_chatbot(query):
    context_text = retrieve_with_threshold(query)
    # context_text = retrieve_with_threshold(query, k=3, threshold=0.85) # 기본값
    
    if context_text is None:
        print("Bot: 죄송합니다. 사내 규정 문서에서 관련 내용을 찾을 수 없습니다. (검색 실패)")
        return
    
    chain = (prompt | llm | StrOutputParser())
    response = chain.invoke({"context": context_text, "question": query})
    print(f"Bot: {response}")

# 서버용 함수: print하지 않고 text를 return
def get_rag_response(query):
    context_text = retrieve_with_threshold(query)
    
    if context_text is None:
        return "죄송합니다. 사내 규정 문서에서 관련 내용을 찾을 수 없습니다."
    
    chain = (prompt | llm | StrOutputParser())
    response = chain.invoke({"context": context_text, "question": query})
    return response

if __name__ == "__main__":
    print("--- 챗봇 테스트 시작 (Threshold: 0.85) ---")
    
    # Test 1: 정답이 있는 질문 (예상 유사도: 0.86 이상 → 채택)
    ask_chatbot("회의실 예약은 어떻게 해?")
    ask_chatbot("프로필 사진 가이드라인 알려줘")
    ask_chatbot("회사 복지 혜택에는 어떤 것들이 있어?")
    
    print("\n" + "="*50)

    # Test 2: 정답이 없는 질문 (예상 유사도: 0.83 이하 → 제외)
    ask_chatbot("재택 근무 규정이 뭐야?") 
    ask_chatbot("우리 회사의 핵심 가치는?")
    ask_chatbot("신입사원 교육은 어떻게 진행돼?")