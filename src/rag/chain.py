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

template = """당신은 사내 규정 및 가이드를 친절하고 정확하게 안내하는 AI 비서입니다.
아래 제공된 [참고 문서]의 내용만을 바탕으로 사용자의 [질문]에 답변하세요.
[참고 문서]에 질문에 대한 정보가 없다면, 일반 지식을 바탕으로 답변을 생성하지 말고 "제공된 사내 규정 문서에서는 해당 내용을 찾을 수 없습니다."라고 명확히 답변하세요.
문서 내용을 사용자가 직접 확인하도록 유도하지 말고, 반드시 문서에서 내용을 참고하여 사용자의 질문에 대한 답변을 생성하세요.
답변은 읽기 쉽게 정리해주고, 참고한 내용의 출처를 아래 형식으로 명시해주세요.
📎 출처: [노션 페이지 제목](URL)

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
