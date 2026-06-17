# Project: EST 규정 봇 (Teams RAG Chatbot)

| **항목** | **내용** | 
| :--- | :--- |
| **목적** | 사내 문서 데이터 기반 RAG 챗봇 구축 및 MS Teams 연동 | 
| **플랫폼** | Microsoft Teams | 
| **주요 기술** | Python, LangChain, Pinecone, OpenAI API, FastAPI, Bot Framework, Notion API, PostgreSQL | 
| **최종 업데이트** | 2026-06-06 | 

<br>

## 프로젝트 개요

이 프로젝트는 사내 Notion 페이지를 실시간으로 동기화하여, 임직원의 질문에 자동으로 답변하고 출처를 제공하는 **RAG(Retrieval-Augmented Generation) 기반 챗봇**입니다.

Notion API로 인사제도, 복지/지원, 서비스/시설, 프로세스 등 약 270여 개 페이지를 Pinecone 벡터 DB에 자동 싱크하며, FastAPI를 통해 Microsoft Bot Framework와 통신하여 Teams 채널에 서비스됩니다.

<br>

## 폴더 및 파일 구조

~~~text
teams-rag-chatbot/
├── src/
│   ├── bot/
│   │   └── handler.py        (Bot Framework 메시지 핸들러, 스트리밍 응답 처리)
│   ├── rag/
│   │   ├── chain.py          (LLM 체인, ask_chatbot / stream_chatbot 인터페이스)
│   │   ├── retriever.py      (Pinecone 벡터 검색, 연결 실패 시 자동 복구)
│   │   └── notion_loader.py  (Notion API 연동, Pinecone 자동 싱크, 싱크 상태 PostgreSQL 저장)
│   └── store/
│       └── chat_store.py     (PostgreSQL 기반 대화 히스토리 및 트랜스크립트 저장)
├── legacy/
│   └── (초기 R&D 파일: rag_chatbot_v1~3.py, alan_api.py 등)
├── rag-chatbot-app/
│   ├── manifest.json
│   ├── color.png             (Teams 앱 아이콘)
│   ├── outline.png           (Teams 앱 아이콘 아웃라인)
│   └── Readme.md             (Teams 앱 패키징 가이드)
├── app.py                    (FastAPI 서버 진입점, 엔드포인트 및 봇 어댑터 설정)
├── requirements.txt
└── Readme.md
~~~

<br>

## 데이터 소스

사내 Notion 페이지를 Notion API로 직접 연동합니다. 서버 시작 시 자동으로 싱크되며, `POST /api/sync` 엔드포인트로 수동 싱크도 가능합니다.

**RAG 대상 카테고리 (~270개 페이지)**

| 카테고리 | 설명 |
| :--- | :--- |
| 인사제도 | 휴가, 수습평가, 시차출퇴근제 등 |
| 복지/지원 | 복지포인트, 경조사, 도서 지원 등 |
| 서비스/시설 | 물품 구매, 복합기, 주차, 택배 등 |
| 프로세스/내규 | IT 자산, 소프트웨어 라이선스 등 |
| 메뉴얼/가이드 | 각종 업무 안내 가이드 |

<br>

## 시스템 아키텍처

[시스템 아키텍처 다이어그램]

중앙에 PostgreSQL 데이터베이스(Render)가 있고, 주변에 4개의 서비스가 연결된 구조.

**1. Microsoft Teams — 좌측**
- 임직원이 질문을 입력하는 인터페이스
- Azure Bot Service를 통해 FastAPI 서버와 통신
- 스트리밍 방식으로 답변을 실시간 수신

**2. FastAPI 서버 (Render) — 중앙**
- Teams 메시지 수신, RAG 파이프라인 실행, 답변 생성 담당
- PostgreSQL과 psycopg3으로 연결 (대화 히스토리 저장)
- 서버 시작 시 Notion 자동 싱크 실행

**3. Notion — 상단**
- 사내 규정 문서 원본 저장소 (~270개 페이지)
- Notion API로 FastAPI 서버가 직접 연동
- 변경된 페이지만 증분 싱크 (last_edited_time 기반)

**4. OpenAI API — 우측**
- `text-embedding-3-small`: 질문/문서 벡터화
- `gpt-4o-mini`: 문서 관련성 리랭킹
- `gpt-4.1-mini`: 최종 답변 생성

**5. Pinecone — 하단**
- 노션 문서 벡터 저장소 (1536차원)
- 유사도 기반 상위 10개 문서 검색

화살표:
- 임직원 → Teams → Azure Bot Service → FastAPI
- FastAPI → Pinecone (벡터 검색)
- FastAPI → OpenAI API (임베딩 + 리랭킹 + 답변 생성)
- FastAPI → PostgreSQL (히스토리 저장/조회)
- Notion → FastAPI (자동 싱크)
- Pinecone ← FastAPI ← Notion (문서 업로드)

---

## 워크플로우

[질문 처리 워크플로우]

수직 흐름, 왼쪽에 역할(사용자/시스템) 표시, 오른쪽에 단계별 흐름.

**[사용자]**
① Teams 채팅창에서 질문 입력
② Azure Bot Service → FastAPI `/api/messages` 수신

**[시스템 — FastAPI]**
③ Bot Framework 인증 검증
④ PostgreSQL에서 해당 사용자 최근 5턴 대화 히스토리 조회 (24시간 TTL)
⑤ 질문을 `text-embedding-3-small`로 벡터화 (1536차원)
⑥ Pinecone에서 유사도 상위 10개 문서 검색 (임계값 0.3 이상)
⑦ `gpt-4o-mini`로 10개 문서 중 질문에 직접 관련된 최대 3개 문서 선별 (LLM 리랭킹)
⑧ 히스토리 + 선별 문서 + 질문을 프롬프트에 결합
⑨ `gpt-4.1-mini`로 답변 스트리밍 생성
⑩ 15토큰마다 `update_activity()`로 Teams 메시지 실시간 갱신

**[사용자]**
⑪ Teams에서 스트리밍으로 답변 수신
⑫ 답변 하단 출처(노션 페이지 제목 + URL) 확인 및 클릭

**[시스템 — 저장]**
⑬ 질문/답변 쌍을 PostgreSQL `chat_context`(TTL 24h) 및 `transcripts`(보관 영구) 테이블에 저장

---

## 파이프라인

[배포 파이프라인 및 Notion 싱크 파이프라인]

두 개의 파이프라인을 나란히 배치.

**[배포 파이프라인 — 왼쪽]**

~~~
개발자 로컬
    ↓ git push
GitHub (feature 브랜치)
    ↓ Pull Request
GitHub main 브랜치 머지
    ↓ 자동 트리거
Render (백엔드 자동 빌드/배포)
    Python 의존성 설치
    uvicorn 서버 재시작
    URL: teams-rag-chatbot.onrender.com
~~~

**[Notion 싱크 파이프라인 — 오른쪽]**

~~~
서버 시작 시 자동 트리거
    ↓ asyncio 백그라운드 태스크
FastAPI (notion_loader.py)
    ↓ PostgreSQL에서 이전 싱크 상태 조회
Notion API (search)
    ↓ ~270개 RAG 대상 페이지 수집
변경 감지 (last_edited_time 비교)
    ├─ 신규/변경 페이지 → 텍스트 추출 → OpenAI 임베딩 → Pinecone 업로드
    ├─ 삭제된 페이지 → Pinecone 벡터 삭제
    └─ 미변경 페이지 → 스킵
    ↓
PostgreSQL notion_sync_state 테이블 업데이트
    (다음 배포 시 재사용 → 전체 재싱크 방지)
~~~

<br>

## 프로젝트 실행 가이드 (Local)

### 1. 환경 설정

~~~bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements.txt
~~~

### 2. 환경 변수 설정 (.env) [.env파일 또는 api key들은 render -> Environment에서 확인가능합니다. 창영님도 보유 중 입니다.]

프로젝트 루트 디렉토리에 `.env` 파일 생성 후 아래 키를 입력합니다.

~~~text
PINECONE_API_KEY=your_pinecone_api_key_here
OPENAI_API_KEY=your_openai_api_key_here
NOTION_API_KEY=your_notion_api_key_here
MICROSOFT_APP_ID=your_azure_bot_app_id_here
MICROSOFT_APP_PASSWORD=your_azure_bot_password_here
DATABASE_URL=postgresql://user:password@host:5432/dbname
~~~

### 3. 챗봇 서버 실행

~~~bash
python app.py
~~~

서버 시작 시 Notion 페이지가 자동으로 Pinecone에 싱크됩니다.

브라우저에서 `http://localhost:3978/api/test?query=질문내용`으로 RAG 로직을 단독 테스트할 수 있습니다.

### 4. 서버 엔드포인트

| 엔드포인트 | 메서드 | 설명 |
|---|---|---|
| `/api/messages` | POST | Teams Bot Framework 메시지 수신 |
| `/api/test` | GET | RAG 엔진 단독 테스트 (`?query=질문`) |
| `/api/sync` | POST | Notion → Pinecone 수동 싱크 (`?full=true` 전체 싱크) |

### 5. 수동 싱크

Notion 문서가 업데이트된 경우 아래 엔드포인트로 즉시 싱크할 수 있습니다.

~~~bash
# 증분 싱크 (변경된 페이지만)
curl -X POST http://localhost:3978/api/sync

# 전체 싱크 (모든 페이지 재업로드)
curl -X POST http://localhost:3978/api/sync?full=true
~~~

### 6. 로컬 Teams 테스트

~~~bash
teamsapptester start --app-endpoint http://localhost:3978/api/messages
~~~

<br>

## 추후 고도화 계획

**만족도 조사 방식 고도화 [창영님이 진행하시기로 했습니다.]**
* (MVP 단계) 응답 종료 후 Google Form 링크를 제공하여 대화 만족도 수집
* (고도화 단계) Teams 앱 내에 네이티브 설문 UI 임베딩

**[완료] 대화 히스토리(History) 및 멀티턴(Multi-turn) 구현**
* SQLite 기반 `chat_store.py`로 구현 완료 (2026-05-27)

**[완료] Notion API 연동 및 자동 싱크**
* 노션 페이지 변경 시 Pinecone 벡터 DB 자동 업데이트 (2026-06-01)

**[완료] SQLite → PostgreSQL 마이그레이션**
* 대화 히스토리 및 트랜스크립트 저장소를 PostgreSQL로 전환 (2026-06-05)
* Transcripts에 PII(전화번호, 이메일) 마스킹 적용
* Chat Context에는 PII(전화번호, 이메일) 마스킹 미적용

**[완료] CrossEncoder → LLM 리랭킹 전환**
* 로컬 CrossEncoder(CPU 66초, 1.5GB RAM) → GPT-4o-mini API 리랭킹으로 교체 (2026-06-06)
* 답변 생성 모델 gpt-4o-mini → gpt-4.1-mini 업그레이드

**추가하면 좋은 것**
* 현재 답변 시 텍스트만 나옵니다 근데 Notion에 이미지랑 같이있는 DB에서 이미지도 가져오는 것도 좋을거 같습니다.
* 향후 부서·법인·직급별 제한 문서가 포함될 경우, 챗봇 검색 시 Teams 사용자별 권한 필터링 적용
