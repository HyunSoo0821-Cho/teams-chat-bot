import os
from dotenv import load_dotenv
from langchain_huggingface import HuggingFaceEndpointEmbeddings
from langchain_pinecone import PineconeVectorStore

# AlanClient 임포트
from alan_api import AlanClient

load_dotenv()

# --- 1. Pinecone 및 임베딩 모델 설정 ---
print("임베딩 모델 로드 중...")
hf_api_token = os.environ.get("HUGGINGFACEHUB_API_TOKEN")
embeddings = HuggingFaceEndpointEmbeddings(
    model="sentence-transformers/all-MiniLM-L6-v2",
    huggingfacehub_api_token=hf_api_token
)

index_name = "est-chatbot-index"
vector_store = PineconeVectorStore.from_existing_index(
    index_name=index_name,
    embedding=embeddings
)

# --- 2. Alan Client 초기화 ---
alan_bot = AlanClient()

# --- 3. 검색 함수 ---
# 이슈 1. 이전 0.85의 임곗값이 너무 높아 어떤 문서도 해당 임곗값 기준을 넘지 못함
# 해결 1. 임베딩 함수가 달라짐에 따라 유사도 임계값을 낮춤 (0.85 -> 0.2)

# 이슈 2. 앨런 API가 기본으로 질문을 보내는 get 방식이 URL 길이 제한이 걸림
#          이는 검색된 문서를 그대로 쿼리에 넣어 보내는 방식이기 때문.
# 해결 2. k=2로 검색하여 문서 양을 줄여 URL의 길이를 조절함

# 이슈 3. k-2는 너무 검색량이 적어 질문 내용을 잘 찾지 못함.
# 해결 3. 이에 k=4~20으로 늘리되 앞부분 300자씩만 잘라서 보내는 방식으로 변경 

# 이슈 4. [지시] -> [문서] -> [질문] 순서로 하니 문서 길이가 길 경우 질문 내용이 생략됨
# 해결 4. [지시] -> [질문] -> [문서] 순서로 바꾼 뒤, 문서 길이 또한 850자로 제한함.
def retrieve_smart_budget(query, k=10, threshold=0.15, max_length=850):
    print(f"\n검색어: {query}")
    results = vector_store.similarity_search_with_score(query, k=k)
    
    valid_docs = []
    current_length = 0

    print("[검색 결과]")
    for i, (doc, score) in enumerate(results):
        content_preview = doc.page_content[:300].replace('\n', ' ')
        doc_text = f"[문서{i+1}] {content_preview}..."

        if score >= threshold:
            # 길이 예산 확인 (850자 넘으면 중단)
            if current_length + len(doc_text) > max_length:
                print(f"[예산 가득 참] {current_length}자 + {len(doc_text)}자 > {max_length}자")
                break
            
            print(f"[채택] {score:.4f} | {content_preview[:40]}...")
            valid_docs.append(doc_text)
            current_length += len(doc_text)
        else:
            print(f"[제외] {score:.4f} | 내용: {content_preview[:40]}...")
            
    if not valid_docs:
        return None 
    
    print(f"선택된 문서: {len(valid_docs)}개 (총 길이 약 {current_length}자)")
    return "\n\n".join(valid_docs)

# --- 4. 챗봇 실행 함수 ---
def get_rag_response(query):
    # 4-1. 문서 검색
    context_text = retrieve_smart_budget(query)
    
    if context_text is None:
        error_message = "죄송합니다. 사내 규정 문서에서 관련 내용을 찾을 수 없습니다."
        print(f"Bot: {error_message}")
        return error_message

    # 4-2. 프롬프트 구성 (Alan API에 보낼 전체 메시지)
    # Alan API가 웹 검색을 하지 않도록 제약
    # 프롬프트를 줄여 문서 내용을 최대한 담기 위해 수정
    # [지시]-[문서]-[질문] > [지시]-[질문]-[문서] 로 순서 변경
    full_prompt = f"""아래 [내용]을 보고 질문에 답해. 정보가 없으면 "해당 정보가 없습니다"라고 답해. 검색하지 마. [질문] {query} [내용] {context_text}"""

    print(f"API 요청 전송 (길이: {len(full_prompt)}자)...")
    
    # 4-3. Alan API 호출 (답변 생성)
    # (참고: context_text가 너무 길면 URL 길이 제한 에러가 날 수 있음)
    response = alan_bot.ask(full_prompt)    
    print(f"Bot: {response}")
    return response

if __name__ == "__main__":
    print("--- Alan API 기반 RAG 챗봇 테스트 ---")
    get_rag_response("회의실 예약은 어떻게 해?")
    get_rag_response("포상휴가에 대해서 알려 줘.")
    get_rag_response("프로필 사진 촬영은 어디서 해?")
    get_rag_response("주차장 이용은 어떻게 해?")
    get_rag_response("사내 핵심가치에 대해서 알려 줘.")