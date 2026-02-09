import os
import time
import re # 정규식 모듈 추가 (키워드 청소용)
from dotenv import load_dotenv
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_pinecone import PineconeVectorStore
from langchain_ollama import ChatOllama
from langchain_core.prompts import PromptTemplate
from langchain_core.output_parsers import StrOutputParser

load_dotenv()

# --- 1. 설정 ---
index_name = "est-chatbot-index"
embeddings = HuggingFaceEmbeddings(model_name="intfloat/multilingual-e5-small")
vector_store = PineconeVectorStore.from_existing_index(
    index_name=index_name,
    embedding=embeddings
)

# 불용어 리스트
STOP_WORDS = {'회사', '우리', '대한', '관련', '경우', '있는', '어떤', '무엇', '알려줘', '해줘', '에는', '에서', '으로', '대해'}

def clean_text(text):
    """
    정규식(Regex)을 사용하여 특수문자 제거 및 조사 처리
    """
    # 1. 특수문자(물음표, 마침표 등) 제거
    text = re.sub(r'[^\w\s]', '', text)
    
    # 2. 간단한 조사 제거 (끝 글자 확인)
    josa_list = ['은', '는', '이', '가', '을', '를', '의', '에', '로', '도', '만', '과', '와']
    for josa in josa_list:
        if text.endswith(josa) and len(text) > 2:
            return text[:-len(josa)]
    return text

def retrieve_smart_filter(query, k=3):
    print(f"\n[검색어] {query}")
    start_time = time.time()
    
    results = vector_store.similarity_search_with_score(query, k=k)
    valid_docs = []
    
    # 1. 키워드 추출 로직 개선 (정규식 활용)
    raw_words = query.split()
    keywords = set()
    for word in raw_words:
        cleaned = clean_text(word) # 특수문자 및 조사 제거
        if cleaned not in STOP_WORDS and len(cleaned) >= 2:
            keywords.add(cleaned)
    
    print(f" [추출된 핵심 키워드] {keywords}")

    for doc, score in results:
        preview = doc.page_content.replace('\n', ' ')[:30]
        
        # 1. 확실한 정답
        if score >= 0.85:
            print(f"  [프리패스] 유사도: {score:.4f} | 내용: {preview}...")
            valid_docs.append(doc)
            
        # 2. 애매한 구간
        elif 0.80 <= score < 0.85:
            match_found = False
            for kw in keywords:
                if kw in doc.page_content:
                    match_found = True
                    break
            
            if match_found:
                print(f"  [구제성공] 유사도: {score:.4f} | 키워드 포함 | 내용: {preview}...")
                valid_docs.append(doc)
            else:
                print(f"  [제외] 유사도: {score:.4f} (키워드 미포함) | 내용: {preview}...")
        else:
            pass

    print(f" [검색 소요 시간] {time.time() - start_time:.4f}초")

    if not valid_docs:
        return None 
    return "\n\n".join([d.page_content for d in valid_docs])

# --- 2. RAG 파이프라인 ---
# [수정] 프롬프트 제약 완화 (부정 명령문 제거 -> 긍정 명령문 사용)
template = """
당신은 사내 규정을 안내하는 AI 비서입니다.
아래 [참고 문서]를 바탕으로 답변하세요.

[지침]
1. 답변은 읽기 쉬운 줄글 형태로 작성하세요.
2. 문서에 내용이 있으면 최대한 상세히 설명하세요.
3. 문서에 없는 내용은 "죄송합니다. 관련 정보를 찾을 수 없습니다."라고 답하세요.

[참고 문서]
{context}

질문: {question}
답변:"""

prompt = PromptTemplate.from_template(template)

# [수정] 스트리밍 제거 (안정성 확보)
llm = ChatOllama(model="qwen3:8b") 

def ask_chatbot(query):
    context_text = retrieve_smart_filter(query)
    
    if context_text is None:
        print("Bot: 죄송합니다. 사내 규정 문서에서 관련 내용을 찾을 수 없습니다. (검색 실패)")
        return
    
    print("답변 생성 중... (잠시만 기다려주세요)")
    gen_start_time = time.time()

    # invoke() 결과를 변수에 담아서 한 번에 출력 (디버깅 용이)
    chain = (prompt | llm | StrOutputParser())
    response = chain.invoke({"context": context_text, "question": query})
    
    print(f"Bot: {response}") # 결과 강제 출력
    print(f" (생성 소요 시간: {time.time() - gen_start_time:.2f}초)")

if __name__ == "__main__":
    print("--- 챗봇 최종 테스트 ---")
    
    # 1. 키워드 전처리가 잘 되는지 확인 (물음표 제거 등)
    ask_chatbot("회사 복지 혜택에는 어떤 것들이 있어?")
    
    print("\n" + "="*50)
    
    # 2. 답변이 정상적으로 출력되는지 확인
    ask_chatbot("포상휴가에 대해 알려줘")