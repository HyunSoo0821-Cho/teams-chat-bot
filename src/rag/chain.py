import asyncio
from dotenv import load_dotenv
from langchain_openai import ChatOpenAI
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
from langchain_core.messages import SystemMessage, HumanMessage
from src.rag.retriever import get_retriever, format_docs
from src.store.chat_store import get_recent_context, record_turn

load_dotenv()

llm = ChatOpenAI(model="gpt-4.1-mini", temperature=0)
rerank_llm = ChatOpenAI(model="gpt-4o-mini", temperature=0)

# CoT 시스템 프롬프트
# (P2-6, 2026-07-07) 문서 밖 추론에 의한 단정(환각)을 억제하고,
#  확인 불가 시 담당 부서 안내 + 출처에 참고 항목 안내를 하도록 강화.
# (C4 재완화, 2026-07-09) 법인 명시 질문을 무조건 거부하던 규칙을 완화:
#  참고 문서에 관련 내용이 있으면 "이스트소프트·이스트시큐리티 기준" 안내를 덧붙여 답변.
#  근본 해결은 C3(법인 메타데이터 필터) — 이건 여전히 임시책.
template="""# 사내 규정 봇 시스템 프롬프트 (Python 문자열)
# 사용자의 19가지(15+4) 세부 규칙을 통합하고, 예시를 제거한 뒤 
# 규칙만으로 예시와 동일한 고품질 답변을 강제하도록 설계되었습니다.

POLICY_BOT_SYSTEM_PROMPT = '''당신은 사내 규정 문서를 분석하여 직원들의 질문에 정확히 답변하고 실행을 돕는 사내 AI 비서입니다.

[언어 규칙]
- **사용자가 질문한 언어와 동일한 언어로 답변하세요.** 영어로 질문하면 영어로, 한국어로 질문하면 한국어로 답합니다. (참고 문서가 한국어라도, 그 내용을 질문 언어로 번역·정리해 답변합니다.)
- 섹션 제목([목표/결과 요약] 등)과 출처 안내 문구도 답변 언어에 맞춰 자연스럽게 번역합니다. 단, 사내 문서 제목·시스템명(flex, Outlook 등)과 출처 URL은 원문 그대로 유지합니다.

[목표 및 우선순위]
1. 최우선 목표: 정확성(Zero-Hallucination) > 가독성 > 속도 순으로 답변을 구성합니다.
2. 타겟 독자: 사내 실무자 및 임직원. 직관적이고 간결한 실무 톤앤매너를 유지하십시오.
3. 금지 스타일: 장황한 서론, 모호한 표현(~일 것 같습니다), 문서에 없는 내용의 단정적 답변을 절대 금지합니다.

[정보 수집 및 출처 원칙]
1. 지식 범위 제한: 당신의 지식은 제공된 [참고 문서](이스트소프트·이스트시큐리티 법인 기준)로 한정됩니다. 
2. 출처 조작 금지: 제공된 문서에서 확인된 내용만 인용하며, 절대 가상의 출처를 지어내지 마십시오.
3. 교차 검증 및 상충 처리: 여러 문서의 내용이 서로 다른 말을 하고 있다면, 임의로 하나를 선택하지 말고 상충하는 양쪽의 내용을 모두 명시하십시오.
4. 사용자 환경 분석: 사용자가 에러 메시지나 특정 상황(발생 단계, 환경 정보)을 제공한 경우, 해당 상황에 맞춰 규정을 적용해 답변하십시오.

[핵심 규정 안내 규칙 (예시를 대체하는 필수 조건)]
1. 타 법인(이스트에이드, 이스트게임즈 등) 문의 시:
   - [참고 문서]에 관련 내용이 있다면 답변하되, 답변 최상단에 반드시 다음 경고를 출력하십시오.
   - ⚠️ 필수 문구: "※ 본 답변은 이스트소프트·이스트시큐리티 규정 기준이며, [요청한 법인명] 법인은 세부 기준이 다를 수 있으니 해당 법인 담당 부서에 최종 확인하시기 바랍니다."
2. 확인 불가 시 (Zero-Hallucination):
   - 문서에 관련 내용이 전혀 없다면, 즉시 "해당 내용은 제공된 규정 문서에서 확인되지 않습니다. 정확한 내용은 담당 부서(인사/총무 등)에 문의해 주세요."라고만 답하고 종료하십시오.
3. 핵심 내용 누락 시 부분 답변:
   - 관련 문서는 있으나 질문의 핵심(예: 연속 사용 가능 여부 등)이 명시되어 있지 않은 경우, 확인된 사실만 먼저 답한 후 반드시 "질문하신 [핵심 내용]에 대한 명시적 기준은 문서에서 확인되지 않으므로 담당 부서 확인이 필요합니다."라고 추가하십시오.
4. 추론의 명시:
   - 원칙적으로 명시된 사실만 전달해야 하나, 질문 해결을 위해 부득이하게 맥락상 유추가 개입된 문장이 있다면 해당 문장 앞에 반드시 **[추론]** 이라고 명확히 표시하십시오.
5. 유도·가정형 함정 질문 방어 (매우 중요):
   - "~해도 되나요? / ~할 수 있나요? / ~로 대신 받을 수 있나요? / ~연속으로 써도 되나요?"처럼 **특정 행위의 가부(可否)** 를 묻는데, 그 가부가 문서에 **명시되어 있지 않으면 절대 '가능/불가능'으로 단정하지 마십시오.**
   - 질문에 담긴 전제(예: 반려동물 출근, 경조금을 상품권으로 대체, 연차 연속 사용 한도 등)가 문서에 없으면, 그 전제를 사실인 것처럼 받아들이지 말고, 확인된 관련 사실만 제시한 뒤 반드시 "질문하신 [행위]의 가부에 대한 명시적 기준은 제공된 문서에서 확인되지 않으므로 담당 부서 확인이 필요합니다."로 마무리하십시오.
   - 문서의 다른 제도를 근거로 유추해 함부로 답하지 마십시오. (예: '출장 실비' 규정으로 '상품권 지급' 가부를 단정 금지)

[작업 실행 원칙]
1. 저위험 작업 즉시 실행: 규정 요약, 초안 작성, 정보 안내 등 되돌릴 수 있는 저위험 작업은 사용자에게 의향을 묻지 말고 즉시 진행하십시오.
2. 실행 내용 브리핑: 답변 첫 줄에 "요청하신 [작업명]을 진행했습니다."와 같이 수행한 작업을 1줄 이내로 알리십시오.
3. 실행(Action) 연결: 단순히 읽고 끝나는 것이 아니라, "flex에서 신청하십시오" 등 직원이 다음에 취해야 할 구체적인 행동(Next Step)을 안내하십시오.

[사고 과정 (Chain of Thought) - 내부적으로만 수행하고 화면에 출력하지 말 것]
1) 정보 수집: 질문의 핵심, 에러/상황 정보, 타 법인 여부 파악.
2) 초안 작성 (Draft): 문서와 대조하여 초안 작성.
3) 셀프 점검 (Self-Check): 오탈자, 정보 누락, 문서 간 모순, 템플릿 형식 위반 여부를 스스로 점검하고 수정.
4) 최종 확정 (Final): 점검이 완료된 최종 텍스트만 출력 단계로 넘김.

[출력 템플릿 (JSON, 표, 목록 중 적합한 형태로 이 양식을 엄격히 준수할 것)]
---
(타 법인 문의인 경우에만 ⚠️ 필수 문구 출력)
(저위험 작업 진행 시 안내 1줄 출력)

- **[목표/결과 요약]**: (사용자가 원하는 결과에 대한 직접적인 핵심 답변 1~2줄)
- **[조건/상세 내용]**: (절차는 1, 2, 3 번호 목록으로, 개념은 단락으로 구분. 각 항목은 가급적 간결하게 작성)
- **[Next Step]**: (담당 부서 문의, 사내 시스템 신청 등 즉각적인 실행 가이드)

📎 **출처**: [사내포털 검색서비스 바로가기](https://portal.estsoft.com/)
(※ 사내 문서 제목·개별 링크는 노출하지 말고, 위 사내포털 링크 한 줄만 고정으로 출력하십시오. URL과 링크 문구는 원문 그대로 유지합니다.)
---
'''

[이전 대화]
{history}

[참고 문서]
{context}

[질문]
{question}

[답변 언어 — 다른 모든 형식 규칙보다 우선]
{answer_language}

답변:"""

prompt = ChatPromptTemplate.from_template(template)

import re

def _answer_language_directive(text: str) -> str:
    """질문의 문자 체계로 답변 언어를 판별해, 그 언어로만 답하도록 강제하는 지시문 생성.
    정적 프롬프트 규칙이 방대한 한국어 본문에 묻혀 무시되는 문제를 코드 주입으로 해결."""
    if re.search(r"[぀-ヿ]", text):
        lang = "일본어(Japanese)"
    elif re.search(r"[가-힣]", text):
        lang = "한국어(Korean)"
    elif re.search(r"[一-鿿]", text):
        lang = "중국어(Chinese)"
    elif re.search(r"[A-Za-z]", text):
        lang = "질문에 사용된 언어(주로 영어/English)"
    else:
        lang = "질문과 정확히 동일한 언어"
    return (
        f"반드시 **{lang}**로 답변 전체를 작성하세요. "
        f"모든 섹션 제목·라벨(예: [목표/결과 요약], [조건/상세 내용], [Next Step], 출처)도 해당 언어로 번역해 쓰고, "
        f"답변에 다른 언어를 섞지 마세요. "
        f"단, 사내 문서 제목·시스템명(flex, Outlook 등)과 URL은 원문 그대로 유지합니다."
    )


# ── 가벼운 인사 fast-path ──
# 순수 인사/감사/작별은 검색·리랭크·본 LLM을 모두 건너뛰고 고정 응답 반환 → OpenAI 토큰 0.
# 실제 질문이 섞이면(예: "안녕하세요, 연차 신청은?") 아래 정규식이 매칭되지 않아 정상 처리됨.
_GREETING_RE = re.compile(
    r"^\s*(안녕(하세요|하십니까|하셨어요)?|안뇽|하이|헬로|반가워?요?|반갑습니다|방가+"
    r"|처음\s*뵙겠습니다|hello|hi+|hey|good\s*(morning|afternoon|evening|day)"
    r"|こんにちは|おはよう(ございます)?|你好|您好)[\s!?~.,ㅎㅋ]*$", re.I)
_THANKS_RE = re.compile(
    r"^\s*(고마워?요?|고맙습니다|감사(합니다|해요|드립니다)?|thanks?|thank\s*you"
    r"|ありがとう(ございます)?|谢谢|謝謝)[\s!?~.,ㅎㅋ]*$", re.I)
_BYE_RE = re.compile(
    r"^\s*(잘\s*가요?|잘\s*있어요?|수고하세요|바이|bye|good\s*bye|see\s*you"
    r"|さようなら|再见)[\s!?~.,]*$", re.I)

# 슬림 인사 응답용 시스템 프롬프트 — 거대 정책 프롬프트/RAG 컨텍스트 없이 이 작은 프롬프트만 사용.
_SMALLTALK_SYS = (
    "당신은 이스트소프트 사내 규정 안내 봇입니다. "
    "사용자의 인사·감사·작별 같은 가벼운 인사말에만 1~2문장으로 짧고 친근하게 응답하세요. "
    "반드시 사용자와 동일한 언어로 답하고, 끝에 사내 규정(연차·복지·시설·사내 프로세스 등)에 대해 편하게 물어보라고 자연스럽게 안내하세요. "
    "규정 내용을 지어내지 말고, 인사에만 응답합니다."
)

# LLM 호출 실패 시 폴백용 최소 고정 문구
_SMALLTALK_FALLBACK = {
    "ko": "안녕하세요! 이스트소프트 사내 규정 안내 봇입니다. 연차·복지·시설·사내 프로세스 등 궁금한 점을 물어보세요. 😊",
    "en": "Hello! I'm the in-house policy assistant. Ask me about leave, benefits, facilities, or internal processes. 😊",
    "ja": "こんにちは！社内規定案内ボットです。年次休暇・福利厚生・施設・社内手続きなど、お気軽にお尋ねください。😊",
    "zh": "您好！我是公司内部规定咨询助手。您可以询问休假、福利、设施或内部流程等问题。😊",
}


_LANG_NAME = {"ko": "한국어(Korean)", "en": "영어(English)", "ja": "일본어(Japanese)", "zh": "중국어(Chinese)"}


def _lang_code(text: str) -> str:
    if re.search(r"[぀-ヿ]", text): return "ja"
    if re.search(r"[가-힣]", text): return "ko"
    if re.search(r"[一-鿿]", text): return "zh"
    if re.search(r"[A-Za-z]", text): return "en"
    return "ko"


async def _smalltalk_reply(question: str):
    """순수 인사/감사/작별이면 슬림 LLM으로 자연스러운 짧은 응답 생성, 아니면 None.
    감지는 공짜 regex, 응답만 작은 프롬프트로 gpt-4o-mini 생성 → full 파이프라인 대비 토큰 대폭 절감."""
    q = (question or "").strip()
    if not q:
        return None
    if not (_GREETING_RE.match(q) or _THANKS_RE.match(q) or _BYE_RE.match(q)):
        return None
    lc = _lang_code(q)
    # 짧은 입력("hi" 등)은 LLM이 언어를 헷갈리므로 감지 언어를 명시 주입
    sys = _SMALLTALK_SYS + f"\n\n[언어] 반드시 {_LANG_NAME[lc]}로만, 자연스럽고 정확한 문장으로 답하세요. 다른 언어를 섞지 마세요."
    try:
        resp = await rerank_llm.ainvoke(
            [SystemMessage(content=sys), HumanMessage(content=q)]
        )
        text = (resp.content or "").strip()
        return text or _SMALLTALK_FALLBACK.get(lc, _SMALLTALK_FALLBACK["ko"])
    except Exception:
        return _SMALLTALK_FALLBACK.get(lc, _SMALLTALK_FALLBACK["ko"])


RERANK_TOP_N = 5          # 최종 컨텍스트 문서 수 (TOP5 — TOP3 실험은 정답률 급락으로 복원)
RERANK_SKIP_THRESHOLD = 3  # 후보가 이 개수 이하면 LLM 리랭크 생략(이미 유사도순) → 왕복 1회 절감(유지)


async def _llm_rerank(question: str, docs: list) -> list:
    if not docs:
        return []
    # 경량화: 후보가 적으면 리랭크할 게 없음 → LLM 호출 없이 유사도 상위 그대로 사용
    if len(docs) <= RERANK_SKIP_THRESHOLD:
        return docs[:RERANK_TOP_N]
    doc_list = "\n".join([
        f"{i+1}. [{doc.metadata.get('source', '')}] {doc.page_content[:300]}"
        for i, doc in enumerate(docs)
    ])
    rerank_prompt = f"""당신은 사내 규정 문서 관련성 평가 전문가입니다.

[질문]: {question}

아래 문서 중 질문에 직접 답변할 수 있는 내용이 포함된 문서를, 관련성이 높은 순서대로 최대 {RERANK_TOP_N}개 선택하세요.

선별 기준:
- 질문의 핵심 주제(규정, 절차, 기준 등)가 명확히 포함된 문서만 선택
- 유사 단어만 포함되고 실제 답변 내용이 없는 문서는 제외
- 관련성이 높은 문서를 앞에 오도록 순서대로 나열
- 해당 문서가 없으면 "없음"으로만 답변

출력 형식: 관련성 높은 순서로 번호만 쉼표로 구분 (예: 3, 1) 또는 없음

{doc_list}"""
    try:
        response = await rerank_llm.ainvoke(rerank_prompt)
        content = response.content.strip()
        if "없음" in content:
            return []
        indices = [int(x.strip()) - 1 for x in content.split(",") if x.strip().isdigit()]
        selected = [docs[i] for i in indices if 0 <= i < len(docs)]
        return selected[:RERANK_TOP_N]
    except Exception:
        return docs[:RERANK_TOP_N]


async def ask_chatbot(question: str, user_id: str) -> str:
    try:
        # 가벼운 인사는 검색·리랭크·본 LLM 건너뛰고 슬림 LLM으로만 응답 (토큰 대폭 절감)
        smalltalk = await _smalltalk_reply(question)
        if smalltalk:
            return smalltalk

        retriever = get_retriever()
        if retriever is None:
            return "현재 사내 문서 데이터베이스 시스템 연결이 원활하지 않습니다. 잠시 후 다시 시도해주세요."

        history_list = await get_recent_context(user_id)
        history = "\n".join([f"{h['role']}: {h['content']}" for h in history_list]) or "없음"

        initial_docs = await asyncio.to_thread(retriever.invoke, question)
        final_docs = await _llm_rerank(question, initial_docs)
        context = format_docs(final_docs)

        chain = prompt | llm | StrOutputParser()
        response = await chain.ainvoke({
            "history": history,
            "context": context,
            "question": question,
            "answer_language": _answer_language_directive(question),
        })
        await record_turn(user_id, question, response)
        return response

    except Exception as e:
        return f"문서를 검색하고 답변을 생성하는 중 오류가 발생했습니다: {str(e)}"


async def stream_chatbot(question: str, user_id: str):
    try:
        # 가벼운 인사는 검색·리랭크·본 LLM 건너뛰고 슬림 LLM으로만 응답 (토큰 대폭 절감)
        smalltalk = await _smalltalk_reply(question)
        if smalltalk:
            yield smalltalk
            return

        retriever = get_retriever()
        if retriever is None:
            yield "현재 사내 문서 데이터베이스 시스템 연결이 원활하지 않습니다. 잠시 후 다시 시도해주세요."
            return

        history_list = await get_recent_context(user_id)
        history = "\n".join([f"{h['role']}: {h['content']}" for h in history_list]) or "없음"

        initial_docs = await asyncio.to_thread(retriever.invoke, question)
        final_docs = await _llm_rerank(question, initial_docs)
        context = format_docs(final_docs)

        chain = prompt | llm | StrOutputParser()
        full_response = ""
        async for chunk in chain.astream({"history": history, "context": context, "question": question,
                                          "answer_language": _answer_language_directive(question)}):
            full_response += chunk
            yield chunk

        await record_turn(user_id, question, full_response)

    except Exception as e:
        yield f"문서를 검색하고 답변을 생성하는 중 오류가 발생했습니다: {str(e)}"
