import os
import time
from dotenv import load_dotenv

from pinecone import Pinecone, ServerlessSpec

from langchain_huggingface import HuggingFaceEndpointEmbeddings
from langchain_pinecone import PineconeVectorStore 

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
embeddings = HuggingFaceEndpointEmbeddings(
    # model="intfloat/multilingual-e5-small",
    model="sentence-transformers/all-MiniLM-L6-v2",
    huggingfacehub_api_token=hf_api_token
)

# 3-3. API 서버 예열 (Wake-up)
print("허깅페이스 API 서버 예열(Wake-up) 중... (최대 1시간 대기)")
max_retries = 360
for attempt in range(max_retries):
    try:
        # 가짜 텍스트를 하나 보내서 서버가 정상적으로 숫자를 뱉어내는지 테스트합니다.
        test_vector = embeddings.embed_query("테스트 문장입니다.")
        print(f"API 정상 작동 확인! (벡터 차원: {len(test_vector)})")
        break
    except Exception as e:
        print(f"서버가 준비 중입니다... (시도 {attempt+1}/{max_retries})")
        time.sleep(10)
else:
    print("허깅페이스 서버가 아직 깨어나지 않았거나 혼잡합니다. 잠시 후 다시 실행해 주세요.")
    exit()

# 4. Pinecone에 데이터 업로드 (Upsert)
print(f"Pinecone에 {len(chunked_docs)}개의 데이터 업로드 시작...")
docsearch = PineconeVectorStore.from_documents(
    documents=chunked_docs, 
    embedding=embeddings,
    index_name=index_name
)
print("업로드 완료! Pinecone 대시보드를 확인하세요.")