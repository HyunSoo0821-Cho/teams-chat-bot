# 🤖 Project: Teams RAG Chatbot

| **항목** | **내용** |
| :--- | :--- |
| **목적** | 사내 문서 데이터 기반 RAG 챗봇 구축 및 Teams 연동 |
| **플랫폼** | Microsoft Teams |
| **주요 기술** | Python, LangChain, Pinecone, Ollama (Local LLM), FastAPI |
| **담당자** | @iamJasonHan |
| **최종 업데이트** | 2026-02-11 |

<br>

## 📂 프로젝트 개요

이 프로젝트는 사내 규정(PDF, Markdown 등)을 학습하여, 임직원의 질문에 자동으로 답변하는 **RAG(Retrieval-Augmented Generation) 기반 챗봇**입니다.
현재 RAG 코어 엔진 개발이 완료되었으며, Microsoft Teams 채널에 이식하여 서비스하는 것을 최종 목표로 합니다.

<br>

## 🏗️ 시스템 아키텍처 (Logic Flow)

사용자가 질문을 입력하면 아래 파이프라인을 통해 답변이 생성됩니다.

1.  **Query Analysis:** 사용자의 질문을 벡터화(Embedding)합니다.
2.  **Retrieval (Pinecone):** 벡터 DB에서 가장 유사한 문서를 검색합니다. (Threshold 0.85 적용)
3.  **Prompt Engineering:** 검색된 문서와 질문을 결합하여 프롬프트를 생성합니다.
4.  **Generation (LLM):** Ollama(Qwen/Llama)가 문서를 바탕으로 답변을 생성합니다.
5.  **Response:** 최종 답변을 사용자에게 반환합니다.

<br>

## 📄 파일별 기능 및 실행 가이드

### 1. 데이터 파이프라인 (ETL)

* **`data_loader.py`**:
    * **기능**: Notion Export 데이터(Markdown)와 첨부파일(PDF)을 읽어 텍스트를 추출하고 병합합니다.
    * **실행**: 단독 실행 시 샘플 데이터 청킹(Chunking) 결과를 출력합니다.

* **`embedding_pinecone.py`**:
    * **기능**: 처리된 데이터를 임베딩 모델(`multilingual-e5-small`)로 변환하여 Pinecone DB에 적재(Upsert)합니다.
    * **실행**: `python embedding_pinecone.py` (최초 1회 또는 데이터 변경 시 실행)

### 2. 검색 및 챗봇 엔진

* **`test_retrieval.py`**:
    * **기능**: LLM 없이 **검색 성능(Retrieval Accuracy)**만 테스트합니다. 문서가 잘 찾아지는지 확인할 때 사용합니다.
    * **실행**: `python test_retrieval.py`

* **`rag_chatbot_v1.py` (Stable / Main)**:
    * **기능**: **현재 프로덕션 기준 코드입니다.** 유사도 임계값(0.85)을 적용하여 할루시네이션을 방어합니다.
    * **실행**: `python rag_chatbot_v1.py`

* **`rag_chatbot_v3.py` (Experimental / Dev)**:
    * **기능**: 키워드 필터링 및 정규식 전처리가 포함된 실험 버전입니다. (현재 응답 지연 이슈로 연구 중)

<br>

## 🛠️ 개발 로그 및 주요 이슈 해결 (Troubleshooting)

프로젝트 진행 중 발생한 주요 문제점과 해결 전략을 기록합니다.

### 🛑 Issue 1: 할루시네이션 및 비관련 문서 참조

* **상황**: "재택 근무 규정이 뭐야?"(문서 없음)라는 질문에 "프로필 사진 가이드" 문서를 가져와 억지로 답변하는 현상 발생.
* **원인**: 임베딩 모델의 특성상 비관련 문서도 0.83 수준의 높은 유사도를 기록(Score Inflation).
* **해결**:
    * Similarity Threshold(유사도 임계값)를 **0.85**로 설정.
    * 0.85 미만인 문서는 과감히 버리고 "정보를 찾을 수 없습니다"라고 답변하도록 방어 로직 구현.

### 🛑 Issue 2: 키워드 불일치로 인한 검색 누락

* **상황**: "회사 복지" 질문 시, "포상휴가" 문서(유사도 0.82)가 임계값 미달로 탈락함.
* **원인**: 문서 내에 '복지'라는 단어가 명시적으로 없어 벡터 유사도가 낮게 측정됨.
* **시도**:
    * 파이썬 코드로 키워드 매칭(Hybrid Search) 시도 (`v2`, `v3`).
    * 하지만 실행 속도 저하 및 조사 처리 문제 발생.
* **결론**: 코드 복잡도를 높이는 대신, **문서 자체에 메타데이터(Tag)를 보강**하는 것이 근본적인 해결책임을 확인.

### 🛑 Issue 3: 인덱스 분리 vs 단일 인덱스

* **고민**: 부서별(인사/총무/IT)로 Pinecone 인덱스를 나누는 것이 좋을까?
* **결정**: **단일 인덱스(Single Index) 유지.**
    * 사용자에게 카테고리 선택을 강요하는 것은 나쁜 UX(은행 챗봇 사례).
    * 라우팅(Routing) 실패 시 아예 답변을 못 하는 리스크가 큼.
    * 단일 인덱스 내에서 메타데이터 필터링을 하는 것이 속도와 정확도 면에서 유리함.

<br>

## 🚀 How to Run (Local)

### 1. 환경 설정

```bash
# 가상환경 생성 및 패키지 설치
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### 2. 환경 변수 설정 (`.env`)

```Plaintext
PINECONE_API_KEY=your_api_key_here
# OPENAI_API_KEY=sk-... (Optional: 추후 도입 시)
```

### 3. 챗봇 실행

```bash
python rag_chatbot_v1.py
```