# 🚀 EveryChat 성능 고도화 및 운영 최적화 플랜 (v4.1)

본 문서는 **everychat** 서비스의 LLM API 성능 향상, 비용 절감, 데이터 보안 및 효율적 관리를 위한 하이브리드 데이터 아키텍처 설계안입니다.

## 1. 시스템 아키텍처: "투 트랙" 저장 전략

데이터의 성격에 따라 저장소와 검색 방식을 완전히 분리하여 효율을 극대화합니다.


| **구분**        | **user\_context (개인 대화)**     | **faq\_transcripts (글로벌 지식)** |
| --------------- | --------------------------------- | ---------------------------------- |
| **데이터 유형** | 특정 유저의 최근 24시간 대화      | 관리자 검증 FAQ 및 유저 공통 질문  |
| **보존 기간**   | **24시간 (휘발성)**               | **3년 \~ 영구 (지식 자산)**        |
| **저장 방식**   | **텍스트(Plain Text) SQL**        | **벡터(Vector) pgvector**          |
| **핵심 목적**   | "아까 말한 그거" 이해 (문맥 유지) | 동일 질문 시 LLM 비용 0원 (캐싱)   |

## 2. 왜 이렇게 설계했는가? (Rationale)

### ✅ user\_context를 벡터화하지 않는 이유

1. **순서가 생명:** LLM은 대화의 **시간적 순서**를 보고 문맥을 파악합니다. 벡터 검색은 순서가 섞일 위험이 있습니다.
2. **가성비 최악:** 24시간 뒤에 지워질 데이터에 매번 임베딩 API 비용을 쓰는 것은 비효율적입니다.
3. **정확도:** 최근 5\~10개 대화는 그냥 텍스트로 통째로 넘겨주는 것이 LLM이 이해하기 훨씬 편합니다.

### ✅ faq\_transcripts를 벡터화하는 이유

1. **시맨틱 캐싱:** "배송 언제?"와 "언제 도착해?"를 같은 의미로 파악해 **이미 검증된 답변**을 즉시 내보내기 위함입니다.
2. **데이터 자산화:** 시간이 쌓일수록 관리자가 검증한 답변이 늘어나며 LLM 호출 빈도를 획기적으로 낮춥니다.

## 3. DB 스키마 설계 (PostgreSQL + pgvector)

**SQL**

```
-- 1. 유저별 대화 기록 (No Vector, 24시간 뒤 삭제)
CREATE TABLE user_context (
    id SERIAL PRIMARY KEY,
    user_id VARCHAR(50) NOT NULL,
    message TEXT NOT NULL,
    response TEXT NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX idx_user_context_filter ON user_context(user_id, created_at);

-- 2. 공용 FAQ 및 지식 베이스 (Vector 활용)
CREATE TABLE faq_transcripts (
    id SERIAL PRIMARY KEY,
    question TEXT NOT NULL,
    answer TEXT NOT NULL,
    embedding VECTOR(1536), -- OpenAI 임베딩 규격
    is_verified BOOLEAN DEFAULT false, -- 관리자 검수 여부
    hit_count INTEGER DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
```

## 4. 핵심 코딩 플랜 (Python)

### Step 1: 개인정보 마스킹 (보안 필수)

글로벌 DB에 민감 정보가 들어가는 것을 원천 차단합니다.

**Python**

```
import re

def mask_pii(text):
    # 전화번호 및 이메일 마스킹 로직
    text = re.sub(r'\d{2,3}-\d{3,4}-\d{4}', '[PHONE_HIDDEN]', text)
    text = re.sub(r'[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+', '[EMAIL_HIDDEN]', text)
    return text
```

### Step 2: 메인 로직 프로세스

**Python**

```
def process_everychat(user_id, user_input):
    # 1. 전처리
    safe_input = mask_pii(user_input)
    query_vector = get_embedding(safe_input)

    # 2. 글로벌 FAQ 캐시 확인 (Threshold 0.95 이상)
    # 유사도가 매우 높으면 LLM 호출 없이 바로 리턴
    cache = db.execute("SELECT answer FROM faq_transcripts WHERE is_verified = true AND (embedding <=> %s) < 0.05", (query_vector,)).fetchone()
    if cache: return cache['answer']

    # 3. 유저의 최근 24시간 대화 텍스트 로드
    history = db.execute("SELECT message, response FROM user_context WHERE user_id = %s AND created_at > NOW() - INTERVAL '24 hours' ORDER BY created_at ASC", (user_id,)).fetchall()

    # 4. LLM 호출 (History 텍스트 + 현재 질문)
    final_response = call_llm(context=history, question=safe_input)

    # 5. 데이터 저장 (개인 기록용 & 관리자 검수용)
    db.execute("INSERT INTO user_context (user_id, message, response) VALUES (%s, %s, %s)", (user_id, user_input, final_response))
    db.execute("INSERT INTO faq_transcripts (question, answer, embedding) VALUES (%s, %s, %s)", (safe_input, final_response, query_vector))

    return final_response
```

## 5. 기대 효과

1. **비용 절감:** FAQ 데이터가 쌓일수록 LLM API 호출 횟수 급감.
2. **정확도:** 시간 순서대로 제공되는 컨텍스트 덕분에 LLM이 대화 흐름을 완벽히 파악.
3. **보안:** 개인정보가 포함된 내용은 마스킹되어 관리자용 DB에 저장되므로 안전함.

내용이 꽤 길죠? 이 구조에서 핵심은 **`user_context`는 가볍게(SQL), `faq_transcripts`는 무겁게(Vector)** 가져가는 전략입니다.
