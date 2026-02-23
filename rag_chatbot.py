import os
from dotenv import load_dotenv

# 메모리 초과의 주범인 임베딩 및 벡터스토어 임포트 비활성화
# from langchain_huggingface import HuggingFaceEmbeddings
# from langchain_pinecone import PineconeVectorStore

load_dotenv()

# 임베딩 및 DB 연결 주석 처리
# index_name = "est-chatbot-index"
# embeddings = HuggingFaceEmbeddings(model_name="intfloat/multilingual-e5-small")
# vector_store = PineconeVectorStore.from_existing_index(...)

# 서버용 응답 함수 (완전한 Mock 처리)
def get_rag_response(query):
    print(f"요청 수신: {query}")
    
    # DB 검색 없이 바로 가짜 문자열 반환
    mock_reply = f"[Mock 서버 정상 작동 확인]\n"
    mock_reply += f"질문하신 '{query}' 메시지가 Render 서버에 성공적으로 도착했습니다.\n"
    mock_reply += "Teams 연동이 완벽하게 구성되었습니다."
    
    return mock_reply