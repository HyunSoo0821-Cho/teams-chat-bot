import os
from dotenv import load_dotenv
from langchain_huggingface import HuggingFaceEmbeddings
# 에러가 났었다면 langchain_community.vectorstores 사용, 해결됐다면 langchain_pinecone 사용
from langchain_pinecone import PineconeVectorStore 

load_dotenv()

# 1. 설정 (업로드할 때와 똑같은 모델을 써야 합니다!)
index_name = "est-chatbot-index"
print("임베딩 모델 로드 중...")
embeddings = HuggingFaceEmbeddings(model_name="intfloat/multilingual-e5-small")

# 2. Pinecone 연결 (데이터를 넣을 때와 달리, 읽기만 하므로 로딩이 빠름)
vector_store = PineconeVectorStore.from_existing_index(
    index_name=index_name,
    embedding=embeddings
)

# 3. 검색 테스트 함수
def test_search(query, k=3):
    print(f"\n────────────────────────────────────────")
    print(f"질문: {query}")
    print(f"────────────────────────────────────────")
    
    # 유사도 검색 (Similarity Search)
    # k=3: 가장 유사한 문서 3개를 가져옴
    results = vector_store.similarity_search_with_score(query, k=k)
    
    for i, (doc, score) in enumerate(results):
        print(f"\n[Rank {i+1}] (유사도: {score:.4f})")
        # 내용이 너무 길면 앞부분만 출력
        content_preview = doc.page_content.replace('\n', ' ')[:200]
        print(f"내용: {content_preview}...")
        
        # 파일명 메타데이터가 있다면 출력 (Notion 로더가 source 메타데이터를 자동 생성함)
        if "source" in doc.metadata:
            print(f"출처: {doc.metadata['source']}")

# --- 실행 ---
if __name__ == "__main__":
    print("검색 테스트 시작...")
    # 업로드가 되어 있는 파일 기반 질문들
    test_search("회의실 예약은 어떻게 해?")
    test_search("Outlook으로 회의실 예약은 어떻게 하나요?") # pdf 첨부파일에 있는 내용
    test_search("회사 복지 혜택에는 어떤 것들이 있어?")
    test_search("프로필 사진에 대한 가이드라인을 알려 줘")

    # 문서에 없는 내용 테스트    
    test_search("재택 근무 규정이 뭐야?", k=2)
    test_search("우리 회사의 핵심 가치는 무엇인가?", k=2) 
        # 위의 질문 모두 문서에 없는 내용이라 연관이 없는 내용들이 출처로 표기됨