import os
from langchain_huggingface import HuggingFaceEndpointEmbeddings
from dotenv import load_dotenv

load_dotenv()

hf_api_token = os.environ.get("HUGGINGFACEHUB_API_TOKEN")
if not hf_api_token:
    raise ValueError("HUGGINGFACEHUB_API_TOKEN이 설정되지 않았습니다.")

embeddings = HuggingFaceEndpointEmbeddings(
    # model="intfloat/multilingual-e5-small",
    model="sentence-transformers/all-MiniLM-L6-v2",
    huggingfacehub_api_token=hf_api_token
)

query_result = embeddings.embed_query("This is a test query.")
print(query_result[:3])

