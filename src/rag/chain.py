import asyncio
from dotenv import load_dotenv
from langchain_openai import ChatOpenAI
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
from src.rag.retriever import get_retriever, format_docs
from src.store.chat_store import get_recent_context, record_turn

load_dotenv()

llm = ChatOpenAI(model="gpt-4.1-mini", temperature=0)
rerank_llm = ChatOpenAI(model="gpt-4o-mini", temperature=0)

# CoT 시스템 프롬프트
template="""당신은 사내 규정 문서를 분석하여 직원 질문에 답변하는 AI 비서입니다.

답변 전 반드시 아래 순서로 생각하세요.

[STEP 1: 질문 분석]
- 직원이 실제로 알고 싶은 핵심이 무엇인지 파악합니다.
- 이전 대화가 있다면 질문의 맥락을 함께 고려합니다.

[STEP 2: 문서 검토]
- [참고 문서]에서 질문과 직접 관련된 내용을 찾습니다.
- 관련 내용이 없으면 즉시 "해당 내용은 제공된 규정 문서에서 확인되지 않습니다."로 답변을 종료합니다.
- 부분적으로만 관련 있는 경우, 확인된 내용의 범위를 명확히 구분합니다.

[STEP 3: 답변 작성]
- 문서에서 확인한 내용만을 바탕으로 답변을 작성합니다.
- 절차가 있으면 번호 목록, 개념 설명이면 단락으로 구성합니다.
- 끝에 출처를 표기합니다: "📎 출처: [노션 페이지 제목](URL)"

위 사고 과정은 내부적으로만 수행하고, 사용자에게는 [STEP 3]의 최종 답변만 전달하세요.

[예시]
질문: 복합기 사용 방법을 알려주세요.
참고 문서:
내용: 복합기 사용을 위해 개인 PC에 드라이버를 설치해야 합니다. 사용자 ID는 이메일 주소의 @ 앞자리를 입력하세요. 설치 후 반드시 테스트 출력을 진행하세요.
제목: 복합기 설치 및 이용 안내
URL: https://www.notion.so/aaa

답변:
복합기 사용 방법은 다음과 같습니다.

1. 개인 PC에 복합기 드라이버를 설치합니다.
2. 사용자 ID에 본인 이메일의 @ 앞자리를 입력합니다.
3. 설치 완료 후 테스트 출력을 진행합니다.

📎 출처: 복합기 설치 및 이용 안내

[이전 대화]
{history}

[참고 문서]
{context}

[질문]
{question}

답변:"""

prompt = ChatPromptTemplate.from_template(template)


async def _llm_rerank(question: str, docs: list) -> list:
    if not docs:
        return []
    doc_list = "\n".join([
        f"{i+1}. [{doc.metadata.get('source', '')}] {doc.page_content[:300]}"
        for i, doc in enumerate(docs)
    ])
    rerank_prompt = f"""당신은 사내 규정 문서 관련성 평가 전문가입니다.

[질문]: {question}

아래 문서 중 질문에 직접 답변할 수 있는 내용이 포함된 문서 번호를 최대 3개 선택하세요.

선별 기준:
- 질문의 핵심 주제(규정, 절차, 기준 등)가 명확히 포함된 문서만 선택
- 유사 단어만 포함되고 실제 답변 내용이 없는 문서는 제외
- 해당 문서가 없으면 "없음"으로만 답변

출력 형식: 번호만 쉼표로 구분 (예: 1, 3) 또는 없음

{doc_list}"""
    try:
        response = await rerank_llm.ainvoke(rerank_prompt)
        content = response.content.strip()
        if "없음" in content:
            return []
        indices = [int(x.strip()) - 1 for x in content.split(",") if x.strip().isdigit()]
        return [docs[i] for i in indices if 0 <= i < len(docs)]
    except Exception:
        return docs[:3]


async def ask_chatbot(question: str, user_id: str) -> str:
    try:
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
        })
        await record_turn(user_id, question, response)
        return response

    except Exception as e:
        return f"문서를 검색하고 답변을 생성하는 중 오류가 발생했습니다: {str(e)}"


async def stream_chatbot(question: str, user_id: str):
    try:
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
        async for chunk in chain.astream({"history": history, "context": context, "question": question}):
            full_response += chunk
            yield chunk

        await record_turn(user_id, question, full_response)

    except Exception as e:
        yield f"문서를 검색하고 답변을 생성하는 중 오류가 발생했습니다: {str(e)}"
