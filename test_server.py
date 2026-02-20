import requests
import urllib.parse

# 1. 서버 주소 설정 (로컬)
BASE_URL = "http://localhost:3978"

def check_server_health(query):
    print(f"📡 서버({BASE_URL})에 질문을 보냅니다: '{query}'")
    
    # URL 인코딩 (한글 처리)
    encoded_query = urllib.parse.quote(query)
    
    try:
        # GET 요청 전송
        response = requests.get(f"{BASE_URL}/api/test?query={encoded_query}")
        
        if response.status_code == 200:
            result = response.json()
            print("\n✅ 서버 응답 성공!")
            print(f"   [질문]: {result['query']}")
            print(f"   [답변]: {result['reply']}")
        else:
            print(f"\n❌ 서버 에러 발생: {response.status_code}")
            print(response.text)
            
    except Exception as e:
        print(f"\n❌ 연결 실패: {e}")
        print("   (서버가 켜져 있는지 확인하세요: python app.py)")

if __name__ == "__main__":
    # 테스트 질문
    check_server_health("회의실 예약은 어떻게 해?")