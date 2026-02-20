import os
import time
from dotenv import load_dotenv

from pinecone import Pinecone, ServerlessSpec

from langchain_community.embeddings import HuggingFaceInferenceAPIEmbeddings
from langchain_pinecone import PineconeVectorStore 
from langchain_community.document_loaders import DirectoryLoader
from langchain_text_splitters import RecursiveCharacterTextSplitter

from data_loader import get_chunked_documents 

load_dotenv()

# 1. 데이터를 먼저 가져옵니다 (data_loader.py 실행됨)
print("문서 데이터를 불러옵니다...")
chunked_docs = get_chunked_documents()
if not chunked_docs:
    print("처리할 문서가 없습니다. 프로그램을 종료합니다.")
    exit()

# 2. Pinecone 초기화
pc = Pinecone(api_key=os.getenv("PINECONE_API_KEY"))
index_name = "est-chatbot-index"
if index_name not in pc.list_indexes().names():
    print(f"'{index_name}' 인덱스가 없어 새로 생성합니다...")
    pc.create_index(
        name=index_name,
        dimension=384, 
        metric="cosine", 
        spec=ServerlessSpec(
            cloud="aws",
            region="us-east-1"
        )
    )
    while not pc.describe_index(index_name).status['ready']:
        time.sleep(1)
print(f"'{index_name}' 인덱스 준비 완료!")

# 3. 임베딩 모델 설정
print("임베딩 모델 로드 중...")

# 3-1. 허깅페이스 API 토큰 확인
hf_api_token = os.environ.get("HUGGINGFACEHUB_API_TOKEN")
if not hf_api_token:
    raise ValueError("HUGGINGFACEHUB_API_TOKEN이 설정되지 않았습니다.")

# 3-2. 로컬 임베딩 대신 허깅페이스 API 임베딩 사용
# embeddings = HuggingFaceEmbeddings(model_name="intfloat/multilingual-e5-small")
# embeddings = HuggingFaceEmbeddings(model_name="sentence-transformers/all-MiniLM-L6-v2")
embeddings = HuggingFaceInferenceAPIEmbeddings(
    api_key=hf_api_token,
    model_name="intfloat/multilingual-e5-small"
)

# 4. Pinecone에 데이터 업로드 (Upsert)
print(f"Pinecone에 {len(chunked_docs)}개의 데이터 업로드 시작...")
docsearch = PineconeVectorStore.from_documents(
    documents=chunked_docs, 
    embedding=embeddings,
    index_name=index_name
)
print("업로드 완료! Pinecone 대시보드를 확인하세요.")