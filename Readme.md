# Project: EST 규정 봇 (Teams RAG Chatbot)

| **항목** | **내용** | 
| :--- | :--- |
| **목적** | 사내 문서 데이터 기반 RAG 챗봇 구축 및 MS Teams 연동 | 
| **플랫폼** | Microsoft Teams | 
| **주요 기술** | Python, LangChain, Pinecone, OpenAI API, FastAPI, Bot Framework | 
| **최종 업데이트** | 2026-05-27 | 

<br>

## 프로젝트 개요

이 프로젝트는 사내 규정(Markdown) 및 첨부 가이드라인(PDF)을 학습하여, 임직원의 질문에 자동으로 답변하고 출처를 제공하는 **RAG(Retrieval-Augmented Generation) 기반 챗봇**입니다.

초기 로컬 LLM 및 사내 앨런(Alan) API를 활용한 MVP 테스트를 거쳐, 현재는 응답 속도, 검색 정확도, 대용량 컨텍스트 처리(POST 통신)에 강점이 있는 **OpenAI API** 기반의 아키텍처로 전면 개편되었습니다. 개발된 챗봇 엔진은 FastAPI를 통해 Microsoft Bot Framework와 통신하며 최종적으로 Teams 채널에 서비스됩니다.

<br>

## 폴더 및 파일 구조

~~~text
teams-rag-chatbot/ (최상위 폴더)
├── data/
│   └── (보안 정책상 GitHub에 업로드되지 않음. 하단 주의사항 참고)
├── devTools/
│   └── (로컬 테스트 도구. teamsapptester 포함)
├── rag-chatbot-app/
│   ├── color.png
│   ├── outline.png
│   ├── manifest.json
│   ├── logo.png
│   └── Readme.md (Teams 앱 패키징 가이드)
├── test/
│   └── (초기 R&D 파일: alan_api.py, embedding_test.py, rag_chatbot_v1~3.py 등)
├── app.py            (FastAPI 기반 웹 서버 및 MS Teams 라우터)
├── bot.py            (Bot Framework 메시지 핸들러, 스트리밍 응답 처리)
├── retriever.py      (Pinecone 벡터 검색 및 CrossEncoder 리랭킹)
├── chain.py          (LLM 체인, ask_chatbot / stream_chatbot 인터페이스)
├── chat_store.py     (SQLite 기반 대화 히스토리 및 트랜스크립트 저장)
├── data_loader.py    (Markdown 및 PDF 텍스트 병합 추출 로직)
├── embedding_pinecone.py (문서 청킹 및 Pinecone Vector DB 적재 로직)
├── requirements.txt
└── Readme.md (현재 파일)
~~~

<br>

## 데이터 세팅 주의사항 (필수)

**보안 정책상 사내 규정 원본 문서가 포함된 `data/` 폴더는 버전 관리 시스템(GitHub)에 업로드되지 않습니다.**
개발 및 테스트 환경을 세팅하기 위해서는 사내 위키(Notion)에서 규정 문서(Markdown 형식)와 첨부파일(PDF 형식)을 직접 Export 다운로드하여, 프로젝트 최상위 경로에 `data` 폴더를 직접 생성하고 그 안에 위치시켜야 합니다.

<br>

## 시스템 아키텍처 (Logic Flow)

사용자가 Teams에서 질문을 입력하면 아래 파이프라인을 통해 답변이 생성됩니다.

1. **수신:** Teams 메시지가 FastAPI `/api/messages`로 전달되고, Bot Framework가 `bot.py`의 `on_message_activity`를 호출합니다.
2. **히스토리 로드:** `chat_store.py`에서 해당 사용자의 최근 5턴 대화 이력을 SQLite에서 조회합니다. (24시간 TTL)
3. **임베딩 및 검색 (Pinecone):** 질문을 `text-embedding-3-small`로 벡터화하여 Pinecone에서 유사도 상위 10개 문서를 검색합니다. (유사도 임계값 0.3 이상)
4. **리랭킹 (CrossEncoder):** `BAAI/bge-reranker-v2-m3` 모델로 검색 결과를 재정렬하여 상위 3개 문서를 선택합니다. (리랭킹 임계값 0.5 이상)
5. **답변 생성 (LLM):** 이전 대화 + 검색 문서 + 질문을 프롬프트에 결합하여 `gpt-4o-mini`로 답변을 생성합니다.
6. **스트리밍 응답:** `chain.astream()`으로 토큰 단위 스트리밍하며, 15토큰마다 `update_activity()`로 Teams 메시지를 실시간 갱신합니다.
7. **히스토리 저장:** 완성된 질문/답변 쌍을 SQLite `chat_context` 및 `transcripts` 테이블에 저장합니다.

<br>

## 프로젝트 실행 가이드 (Local)

### 1. 환경 설정

~~~bash
# 가상환경 생성 및 패키지 설치
python -m venv .venv
# Windows: .venv\Scripts\activate
# Mac/Linux: source .venv/bin/activate
pip install -r requirements.txt
~~~

### 2. 환경 변수 설정 (.env)

프로젝트 루트 디렉토리에 `.env` 파일 생성 후 아래 키를 입력합니다.

~~~text
PINECONE_API_KEY=your_pinecone_api_key_here
OPENAI_API_KEY=your_openai_api_key_here
MICROSOFT_APP_ID=your_azure_bot_app_id_here
MICROSOFT_APP_PASSWORD=your_azure_bot_password_here
~~~

### 3. 데이터 임베딩 및 DB 적재 (최초 1회 또는 데이터 업데이트 시)

`data/` 폴더에 문서가 준비되었다면 아래 스크립트를 실행하여 Pinecone에 인덱스를 생성하고 데이터를 업로드합니다.

~~~bash
python embedding_pinecone.py
~~~

### 4. 챗봇 서버 실행

FastAPI 서버를 구동하여 Teams 봇 프레임워크와 통신할 준비를 마칩니다.

~~~bash
python app.py
~~~

서버 실행 후 브라우저에서 `http://localhost:3978/api/test?query=질문내용`으로 접속하여 RAG 로직의 단독 테스트가 가능합니다.

### 5. 로컬 Teams 테스트 (devTools)

로컬 테스트시 MICROSOFT_APP_ID, MICROSOFT_APP_PASSWORD는 제외하고 사용합니다.

Teams 없이 로컬에서 봇을 테스트하려면 `devTools`의 teamsapptester를 사용합니다.

~~~bash
# app.py 실행 중인 상태에서 별도 터미널로 실행
teamsapptester start --app-endpoint http://localhost:3978/api/messages
~~~

실행 후 브라우저에서 열리는 Agents Playground URL로 접속하여 대화를 테스트합니다.

<br>

## 챗봇 핵심 성과 지표 (KPI)

본 프로젝트는 도입 후 다음 세 가지 핵심 지표를 통해 성공 여부를 측정하고 관리합니다.

1. **탐색 시간 감소 관련 지표** (기존 노션 탐색 -> 챗봇 검색)
2. **셀프서비스 전환율 지표** (관련 부서 문의 -> 챗봇으로 스스로 해결)
3. **답변의 신뢰성 관련 지표** (인용 포함, 답변 유용성 설문 등)

<br>

## 추후 고도화 계획

**1. 만족도 조사 방식 고도화**
* (MVP 단계) 응답 종료 후 Google Form 링크를 제공하여 대화 만족도(O/X) 수집
* (고도화 단계) Teams 앱 내에 **네이티브 설문 UI**를 임베딩하여, 브라우저 이탈 없이 대화창에서 바로 만족도 평가가 가능하도록 개선

**2. Microsoft Graph API 연동 기반 사용자 식별 및 접근 권한(ACL) 제어**
* 질문자의 소속 법인, 부서, 직급 정보를 Graph API로 식별
* 사용자의 권한 등급에 따라 검색 가능한 문서의 범위를 제한하고, 맞춤형 규정(예: 법인별 상이한 복지 규정)을 구분하여 답변하는 로직 구현

**3. Adaptive Card를 활용한 Teams 챗봇 응답 UI 개선**
* 단순 텍스트(Plain Text) 응답 대신, Microsoft의 **Adaptive Cards (JSON)** 포맷을 활용
* 답변 본문, 강조 박스, 원문 문서 링크 버튼 등을 시각적으로 분리하여 가독성과 사용자 인터랙션을 대폭 향상

**4. [완료] 대화 히스토리(History) 및 멀티턴(Multi-turn) 구현**
* SQLite 기반 `chat_store.py`로 구현 완료 (2026-05-27)
* 사용자별 최근 5턴 대화를 24시간 TTL로 유지하여 문맥을 이어 답변
* 질문/답변 전체 로그를 `transcripts` 테이블에 누적 저장
