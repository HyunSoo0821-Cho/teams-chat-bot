import os
import requests
import json
from dotenv import load_dotenv

load_dotenv()

class AlanClient:
    def __init__(self):
        self.api_key = os.getenv("ALAN_API_KEY")

        # 기본 URL (질문용)
        self.base_url = "https://kdt-api-function.azurewebsites.net/api/v1/question"
        # 초기화 URL (맥락 삭제용)
        self.reset_url = "https://kdt-api-function.azurewebsites.net/api/v1/reset-state"

        if not self.api_key:
            raise ValueError(".env 파일에 ALAN_API_KEY가 설정되지 않았습니다.")

    def reset_context(self):
        """
        이전 대화 맥락을 초기화하는 함수
        """
        params = {"client_id": self.api_key}
        try:
            requests.delete(self.reset_url, params=params)
            # print("대화 맥락 초기화 완료")
        except Exception as e:
            print(f"초기화 실패 (무시 가능): {e}")

    def ask(self, query):
        """
        Alan API에 질문을 보내고 답변을 받아오는 함수
        현재 GET 방식으로 질문을 보냄.
        """
        # 1. 먼저 맥락을 초기화 (Stateless RAG)
        self.reset_context()

        # 2. URL 길이 안전 제한 (약 1200자)
        # URL 인코딩 시 한글은 3배 이상 길어질 수 있어 보수적으로 잡아야 함
        safe_query = query[:1200] 
        
        if len(query) > 1200:
            print(f"경고: 프롬프트가 너무 길어 1200자로 잘랐습니다. (GET 방식 한계)")

        params = {
            "content": safe_query,
            "client_id": self.api_key
        }

        try:
            # 3. API 호출
            response = requests.get(self.base_url, params=params)
            response.raise_for_status()
            
            result = response.json()
            answer = result.get("content", "답변을 찾을 수 없습니다.")
            return answer

        except requests.exceptions.HTTPError as e:
            if e.response.status_code == 414:
                return "오류: 질문 내용이 너무 깁니다. (414 URI Too Long)"
            return f"API 호출 오류: {e}"
        except Exception as e:
            return f"통신 오류: {e}"

# --- 테스트 코드 (이 파일만 실행 시 동작) ---
if __name__ == "__main__":
    client = AlanClient()
    print("Alan API 테스트 중...")
    
    # 간단한 질문 테스트
    reply = client.ask("26년도 동계올림픽 한국 메달 갯수")
    print("-" * 50)
    print(f"답변: {reply}")
    print("-" * 50)