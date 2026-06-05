# Project: EST 규정 봇 (Teams RAG Chatbot)

| **항목** | **내용** | 
| :--- | :--- |
| **목적** | 사내 문서 데이터 기반 RAG 챗봇 구축 및 MS Teams 연동 | 
| **플랫폼** | Microsoft Teams | 
| **주요 기술** | Python, LangChain, Pinecone, OpenAI API, FastAPI, Bot Framework, Notion API | 
| **최종 업데이트** | 2026-06-05 | 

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
│   │   ├── retriever.py      (Pinecone 벡터 검색 및 CrossEncoder 리랭킹)
│   │   └── notion_loader.py  (Notion API 연동, Pinecone 자동 싱크)
│   └── store/
│       └── chat_store.py     (PostgreSQL 기반 대화 히스토리 및 트랜스크립트 저장)
├── legacy/
│   └── (초기 R&D 파일: rag_chatbot_v1~3.py, alan_api.py 등)
├── rag-chatbot-app/
│   ├── manifest.json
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

## 시스템 아키텍처 (Logic Flow)

사용자가 Teams에서 질문을 입력하면 아래 파이프라인을 통해 답변이 생성됩니다.

1. **수신:** Teams 메시지가 FastAPI `/api/messages`로 전달되고, Bot Framework가 `handler.py`의 `on_message_activity`를 호출합니다.
2. **히스토리 로드:** `chat_store.py`에서 해당 사용자의 최근 5턴 대화 이력을 PostgreSQL에서 조회합니다. (24시간 TTL)
3. **임베딩 및 검색 (Pinecone):** 질문을 `text-embedding-3-small`로 벡터화하여 Pinecone에서 유사도 상위 10개 문서를 검색합니다. (유사도 임계값 0.3 이상)
4. **리랭킹 (CrossEncoder):** `BAAI/bge-reranker-v2-m3` 모델로 검색 결과를 재정렬하여 상위 3개 문서를 선택합니다. (리랭킹 임계값 0.5 이상)
5. **답변 생성 (LLM):** 이전 대화 + 검색 문서 + 질문을 프롬프트에 결합하여 `gpt-4o-mini`로 답변을 생성합니다.
6. **스트리밍 응답:** `chain.astream()`으로 토큰 단위 스트리밍하며, 15토큰마다 `update_activity()`로 Teams 메시지를 실시간 갱신합니다.
7. **히스토리 저장:** 완성된 질문/답변 쌍을 PostgreSQL `chat_context` 및 `transcripts` 테이블에 저장합니다.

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

### 4. 수동 싱크

Notion 문서가 업데이트된 경우 아래 엔드포인트로 즉시 싱크할 수 있습니다.

~~~bash
# 증분 싱크 (변경된 페이지만)
curl -X POST http://localhost:3978/api/sync

# 전체 싱크 (모든 페이지 재업로드)
curl -X POST http://localhost:3978/api/sync?full=true
~~~

### 5. 로컬 Teams 테스트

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
* PII(전화번호, 이메일) 마스킹 처리 추가