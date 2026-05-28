# Teams RAG 챗봇 설정 가이드

## 1. 환경 설정 체크리스트

### ✅ 완료된 사항
- [x] Python 3.13 가상환경 생성
- [x] requirements.txt 패키지 설치 완료
- [x] data/ 폴더에 사내 문서 존재 확인

### ⏳ 진행 필요 사항
- [ ] `.env` 파일 생성 및 API 키 설정
- [ ] Pinecone 인덱스 생성 및 데이터 업로드
- [ ] Azure Bot Service 연동 설정
- [ ] 로컬 서버 테스트
- [ ] Render/Vercel 배포 확인

---

## 2. 환경변수 설정

### 단계 1: .env 파일 생성
```bash
cp .env.example .env
```

### 단계 2: API 키 입력
`.env` 파일을 열고 아래 값들을 입력하세요:

#### Pinecone API Key
1. https://app.pinecone.io/ 접속
2. 로그인 후 API Keys 메뉴 선택
3. API Key 복사하여 `.env`에 입력

#### OpenAI API Key
1. https://platform.openai.com/api-keys 접속
2. Create new secret key 클릭
3. API Key 복사하여 `.env`에 입력

#### Azure Bot Service (Teams 연동)
1. https://portal.azure.com/ 접속
2. Azure Bot 리소스 생성
3. App ID와 Password 복사하여 `.env`에 입력

---

## 3. Pinecone 인덱스 생성 및 데이터 업로드

### 단계 1: 인덱스 생성 확인
Pinecone 웹사이트에서 `est-chatbot-index` 인덱스가 있는지 확인

### 단계 2: 데이터 임베딩 및 업로드
```bash
# 가상환경 활성화
source .venv/bin/activate

# 문서 임베딩 및 Pinecone 업로드
python embedding_pinecone.py
```

이 작업은 처음 1회만 실행하거나, data/ 폴더의 문서가 업데이트될 때마다 실행합니다.

**예상 소요 시간**: 문서 양에 따라 3~10분

---

## 4. 로컬 서버 실행 및 테스트

### 단계 1: 서버 실행
```bash
# 가상환경 활성화 (이미 활성화되어 있으면 스킵)
source .venv/bin/activate

# FastAPI 서버 시작
python app.py
```

서버가 정상적으로 시작되면:
```
INFO:     Started server process [xxxxx]
INFO:     Waiting for application startup.
INFO:     Application startup complete.
INFO:     Uvicorn running on http://0.0.0.0:3978 (Press CTRL+C to quit)
```

### 단계 2: RAG 엔진 단독 테스트
브라우저에서 아래 URL 접속:
```
http://localhost:3978/api/test?query=회의실예약
```

**정상 응답 예시**:
```json
{
  "status": "success",
  "query": "회의실예약",
  "reply": "회의실 예약은 ... (답변 내용)"
}
```

---

## 5. Teams 연동 테스트

### Azure Bot Service Endpoint 설정
1. Azure Portal에서 Bot Framework 리소스 선택
2. **Configuration** → **Messaging endpoint** 설정
   - 로컬: `https://your-ngrok-url.ngrok.io/api/messages`
   - 배포: `https://your-render-app.onrender.com/api/messages`

### ngrok을 사용한 로컬 테스트 (선택사항)
```bash
# ngrok 설치 (Homebrew 사용 시)
brew install ngrok

# 로컬 서버를 외부에 노출
ngrok http 3978
```

ngrok이 제공하는 HTTPS URL을 Azure Bot의 Messaging endpoint에 입력

---

## 6. 프로젝트 구조

```
teams-rag-chatbot-main/
├── app.py                      # FastAPI 메인 서버
├── bot.py                      # Teams Bot 메시지 핸들러
├── rag_chatbot.py              # RAG 검색 및 답변 생성 코어
├── embedding_pinecone.py       # 문서 임베딩 & Pinecone 업로드
├── data_loader.py              # Markdown + PDF 문서 로더
├── requirements.txt            # Python 패키지 의존성
├── .env                        # 환경변수 (Git 무시됨)
├── .env.example                # 환경변수 템플릿
├── data/                       # 사내 규정 문서 (Git 무시됨)
│   ├── [서비스 시설] 회의실 이용/
│   │   ├── [서비스 시설] 회의실 이용.md
│   │   └── 회의실_예약_방법_가이드.pdf
│   └── ...
├── rag-chatbot-app/            # Teams 앱 매니페스트
└── test/                       # 초기 R&D 코드

```

---

## 7. 주요 명령어 모음

```bash
# 가상환경 활성화
source .venv/bin/activate

# 패키지 설치
pip install -r requirements.txt

# 데이터 임베딩 (최초 1회 또는 데이터 업데이트 시)
python embedding_pinecone.py

# 서버 실행
python app.py

# 테스트
curl "http://localhost:3978/api/test?query=회의실예약"
```

---

## 8. 문제 해결 (Troubleshooting)

### 문제 1: 패키지 설치 실패
```bash
# pip 캐시 정리
pip cache purge

# 타임아웃 늘려서 재시도
pip install --default-timeout=100 -r requirements.txt
```

### 문제 2: Pinecone 연결 실패
- `.env` 파일의 `PINECONE_API_KEY` 확인
- Pinecone 웹사이트에서 인덱스 `est-chatbot-index` 존재 확인

### 문제 3: OpenAI API 오류
- `.env` 파일의 `OPENAI_API_KEY` 확인
- OpenAI 계정의 크레딧 잔액 확인

### 문제 4: Teams에서 응답 없음
- Azure Bot의 Messaging endpoint 설정 확인
- 서버가 외부에서 접근 가능한지 확인 (ngrok 사용)
- Azure Bot의 App ID/Password가 `.env`와 일치하는지 확인

---

## 9. 다음 단계

### 당장 필요한 작업
1. ✅ 팀원으로부터 환경변수(.env) 받기
2. ✅ Pinecone 계정 정보 받기
3. ✅ Azure Bot Service 정보 받기
4. ⏳ Render/Vercel 배포 계정 접근 권한 받기
5. ⏳ GitHub 저장소 접근 권한 받기

### 향후 개발 계획
1. **FAQ봇 추가**: 고정 Q&A DB (Supabase) 연동
2. **에이전트봇 추가**: 실제 시스템 API 호출 기능
3. **의도 분류**: LLM으로 FAQ/RAG/에이전트 자동 분류
4. **Adaptive Card**: Teams UI 개선
5. **MongoDB**: 대화 이력 저장 및 멀티턴 지원

---

## 10. 참고 자료

- [Pinecone 문서](https://docs.pinecone.io/)
- [OpenAI API 문서](https://platform.openai.com/docs)
- [Azure Bot Service 문서](https://learn.microsoft.com/en-us/azure/bot-service/)
- [LangChain 문서](https://python.langchain.com/)
- [FastAPI 문서](https://fastapi.tiangolo.com/)
