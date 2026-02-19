import os
from dotenv import load_dotenv
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_pinecone import PineconeVectorStore

# AlanClient 임포트
from alan_api import AlanClient

load_dotenv()

# --- 1. Pinecone 설정 ---
index_name = "est-chatbot-index"
print("임베딩 모델(MiniLM) 로드 중...")
embeddings = HuggingFaceEmbeddings(model_name="sentence-transformers/all-MiniLM-L6-v2")

vector_store = PineconeVectorStore.from_existing_index(
    index_name=index_name,
    embedding=embeddings
)

# --- 2. Alan Client 초기화 ---
alan_bot = AlanClient()

# --- 3. 검색 함수 ---
# 임베딩 함수가 달라짐에 따라 유사도 임계값을 낮춤
# get 방식의 URL 길이 제한 때문에 k=2로 줄임
# k-2는 너무 검색량이 적어 질문 내용을 잘 찾지 못함. 
# 이에 k=5로 늘리되 앞부분 300자씩만 잘라서 보내는 방식으로 변경 
def retrieve_with_threshold(query, k=20, threshold=0.22):
    print(f"\n검색어: {query}")
    results = vector_store.similarity_search_with_score(query, k=k)
    
    valid_docs = []
    total_length = 0

    print("[검색 결과]")
    for i, (doc, score) in enumerate(results):
        if score >= threshold:
            content_preview = doc.page_content[:300].replace('\n', ' ')
            
            print(f"[Rank {i+1}] {score:.4f} | 내용: {content_preview[:30]}...")
            
            # 프롬프트에 넣을 텍스트 가공
            formatted_doc = f"문서{i+1}: {content_preview}..."
            valid_docs.append(formatted_doc)
            total_length += len(formatted_doc)
        else:
            print(f"[Rank {i+1}] {score:.4f} | 내용: {content_preview[:30]}...")
            
    if not valid_docs:
        return None 
    
    print(f"선택된 문서: {len(valid_docs)}개 (총 길이 약 {total_length}자)")
    return "\n\n".join(valid_docs)

# --- 4. 챗봇 실행 함수 ---
def ask_alan_chatbot(query):
    # 4-1. 문서 검색
    context_text = retrieve_with_threshold(query)
    
    if context_text is None:
        print("Bot: 죄송합니다. 사내 규정 문서에서 관련 내용을 찾을 수 없습니다.")
        return

    # 4-2. 프롬프트 구성 (Alan API에 보낼 전체 메시지)
    # Alan API가 웹 검색을 하지 않도록 제약
    # 프롬프트를 줄여 문서 내용을 최대한 담기 위해 수정
    # full_prompt = f"""
    #     [지시사항]
    #     당신은 사내 규정 안내 봇입니다. 
    #     웹 검색을 하지 말고, 오직 아래 [참고 문서]의 내용만을 바탕으로 답변하세요.
    #     문서에 없는 내용은 "정보가 없습니다"라고 답하세요.

    #     [참고 문서]
    #     {context_text}

    #     [질문]
    #     {query}
    #                 """
    full_prompt = f"""아래 [내용]을 보고 질문에 답해. 정보가 없으면 "해당 정보가 없습니다"라고 답해. 검색하지 마. [내용] {context_text} [질문] {query}"""

    print(f"API 요청 전송 (길이: {len(full_prompt)}자)...")
    
    # 4-3. Alan API 호출 (답변 생성)
    # (참고: context_text가 너무 길면 URL 길이 제한 에러가 날 수 있음)
    response = alan_bot.ask(full_prompt)    
    print(f"Bot: {response}")

if __name__ == "__main__":
    print("--- Alan API 기반 RAG 챗봇 테스트 ---")
    ask_alan_chatbot("회의실 예약 방법 알려줘")