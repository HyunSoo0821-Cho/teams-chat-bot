import os
import time
from dotenv import load_dotenv
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_pinecone import PineconeVectorStore
from langchain_ollama import ChatOllama
from langchain_core.prompts import PromptTemplate
from langchain_core.output_parsers import StrOutputParser
from langchain_core.callbacks.manager import CallbackManager
from langchain_core.callbacks.streaming_stdout import StreamingStdOutCallbackHandler

load_dotenv()

# --- 1. 설정 ---
index_name = "est-chatbot-index"
embeddings = HuggingFaceEmbeddings(model_name="intfloat/multilingual-e5-small")
vector_store = PineconeVectorStore.from_existing_index(
    index_name=index_name,
    embedding=embeddings
)

# 🛑 불용어 리스트 (이 단어들은 키워드 매칭에서 무시함)
STOP_WORDS = {'회사', '우리', '대한', '관련', '경우', '있는', '어떤', '무엇', '알려줘', '해줘'}

def retrieve_smart_filter(query, k=3):
    print(f"\n🔍 검색어: {query}")
    start_time = time.time() # 검색 시간 측정 시작
    
    results = vector_store.similarity_search_with_score(query, k=k)
    
    valid_docs = []
    
    # 질문에서 불용어를 뺀 '진짜 핵심 키워드'만 추출
    query_words = set(query.split())
    keywords = query_words - STOP_WORDS 
    
    print(f"  🔑 추출된 핵심 키워드: {keywords}") # 디버깅용 출력

    for doc, score in results:
        preview = doc.page_content.replace('\n', ' ')[:30]
        
        # 1. 확실한 정답
        if score >= 0.85:
            print(f"  ✅ [프리패스] 유사도: {score:.4f} | 내용: {preview}...")
            valid_docs.append(doc)
            
        # 2. 애매한 구간 (0.80 ~ 0.85) -> 키워드 검사
        elif 0.80 <= score < 0.85:
            # 문서 내 단어들
            doc_words = set(doc.page_content.split())
            
            # 핵심 키워드가 문서에 포함되어 있는지 확인
            matched_keywords = keywords.intersection(doc_words)
            
            if matched_keywords:
                print(f"  🆗 [구제성공] 유사도: {score:.4f} | 매칭된 키워드: {matched_keywords} | 내용: {preview}...")
                valid_docs.append(doc)
            else:
                print(f"  🚫 [제외] 유사도: {score:.4f} (키워드 불일치) | 내용: {preview}...")
                
        # 3. 확실한 오답
        else:
            # 너무 낮은 점수는 로그 생략 (가독성 위해)
            pass

    search_time = time.time() - start_time
    print(f"  ⏱️ 검색 소요 시간: {search_time:.4f}초")

    if not valid_docs:
        return None 
    
    return "\n\n".join([d.page_content for d in valid_docs])

# --- 2. RAG 파이프라인 ---
template = """
당신은 사내 규정을 안내하는 AI 비서입니다.
아래 [참고 문서]를 바탕으로 답변하세요.

[제약 사항]
1. 답변은 **Markdown 문법(볼드체 등)을 절대 사용하지 말고**, 평범한 줄글로 쓰세요.
2. 문서에 내용이 있으면 최대한 상세히 설명하세요.
3. 문서에 없는 내용은 "죄송합니다. 관련 정보를 찾을 수 없습니다."라고 답하세요.

[참고 문서]
{context}

질문: {question}
답변:"""

prompt = PromptTemplate.from_template(template)

# ✅ [핵심] 스트리밍 콜백 추가 (타자 치듯 출력됨)
llm = ChatOllama(
    model="qwen3:8b", # 또는 gemma3:4b
    callback_manager=CallbackManager([StreamingStdOutCallbackHandler()])
)

def ask_chatbot(query):
    # 1. 문서 검색
    context_text = retrieve_smart_filter(query)
    
    if context_text is None:
        print("🤖 Bot: 죄송합니다. 사내 규정 문서에서 관련 내용을 찾을 수 없습니다. (검색 실패)")
        return
    
    print("⏳ 답변 생성 시작 (스트리밍)...")
    gen_start_time = time.time() # 생성 시간 측정 시작

    # 2. 체인 실행 (스트리밍 때문에 print 문 안에 넣을 필요 없음)
    chain = (prompt | llm | StrOutputParser())
    print("🤖 Bot: ", end="", flush=True) # 답변 앞머리
    
    # invoke만 해도 스트리밍으로 출력됨
    chain.invoke({"context": context_text, "question": query})
    
    gen_time = time.time() - gen_start_time
    print(f"\n  (⏱️ 생성 소요 시간: {gen_time:.2f}초)")

if __name__ == "__main__":
    print("--- 챗봇 테스트 (성능 측정 및 불용어 필터 적용) ---")
    
    # Case: 복지 (불용어 필터가 잘 작동하는지 확인)
    ask_chatbot("회사 복지 혜택에는 어떤 것들이 있어?")
    
    print("\n" + "="*50)
    
    # Case: 재택 (여전히 잘 막는지 확인)
    ask_chatbot("재택 근무 규정이 뭐야?")