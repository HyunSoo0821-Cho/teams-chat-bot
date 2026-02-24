import os
import time
from dotenv import load_dotenv
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_openai import OpenAIEmbeddings
from langchain_pinecone import PineconeVectorStore
from pinecone import Pinecone, ServerlessSpec

# md와 pdf를 병합하여 Document 객체로 반환하는 함수
from data_loader import load_and_merge_data 

load_dotenv()

PINECONE_API_KEY = os.getenv("PINECONE_API_KEY")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")

INDEX_NAME = "est-chatbot-index" 

def embed_and_upload():
    print("1. 데이터 탐색 및 병합 시작...")
    docs = load_and_merge_data("data")
    if not docs:
        print("업로드할 문서가 없습니다. 'data' 폴더를 확인해주세요.")
        return

    print("2. 텍스트 청킹(분할) 시작...")
    text_splitter = RecursiveCharacterTextSplitter(
        chunk_size=1000, chunk_overlap=200
    )
    chunks = text_splitter.split_documents(docs)
    print(f"총 {len(chunks)}개의 청크가 생성되었습니다.")

    print("3. Pinecone 연결 및 환경 확인...")
    pc = Pinecone(api_key=PINECONE_API_KEY)
    
    # 인덱스 존재 여부 체크 및 생성
    if INDEX_NAME not in pc.list_indexes().names():
        print(f"에러: '{INDEX_NAME}' 인덱스가 존재하지 않습니다.")
        print(f"'{INDEX_NAME}' 인덱스가 없어 새로 생성합니다...")
        pc.create_index(
            name=INDEX_NAME,
            dimension=1536, 
            metric="cosine", 
            spec=ServerlessSpec(
                cloud="aws",
                region="us-east-1"
            )
        )
        while not pc.describe_index(INDEX_NAME).status['ready']:
            time.sleep(1)
        print(f"'{INDEX_NAME}' 인덱스 준비 완료!")

    print("4. OpenAI 임베딩 변환 시작...")
    embeddings = OpenAIEmbeddings(model="text-embedding-3-small")
    
    print(f"5. Pinecone에 {len(chunks)}개의 데이터 업로드 시작...")
    PineconeVectorStore.from_documents(
        chunks,
        embeddings,
        index_name=INDEX_NAME
    )

    print("데이터 업로드가 완료되었습니다! Pinecone에서 인덱스를 확인해주세요.")

if __name__ == "__main__":
    embed_and_upload()