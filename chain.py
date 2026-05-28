import asyncio
from dotenv import load_dotenv
from langchain_openai import ChatOpenAI
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
from retriever import get_retriever, rerank_documents, format_docs
from chat_store import get_recent_context, record_turn

load_dotenv()

# =====================================================================
# LLM 및 프롬프트 기본 설정
# =====================================================================
llm = ChatOpenAI(model="gpt-4o-mini", temperature=0)

template = """당신은 사내 규정 및 가이드를 친절하고 정확하게 안내하는 AI 비서입니다.
아래 제공된 [참고 문서]의 내용만을 바탕으로 사용자의 [질문]에 답변하세요.
[참고 문서]에 질문에 대한 정보가 없다면, 본인의 지식을 지어내지 말고 "제공된 사내 규정 문서에서는 해당 내용을 찾을 수 없습니다."라고 명확히 답변하세요.
답변은 읽기 쉽게 정리해주고, 참고한 내용의 파일 경로(출처)를 명시해주세요.

[이전 대화]
{history}

[참고 문서]
{context}

[질문]
{question}

답변:"""

prompt = ChatPromptTemplate.from_template(template)

# =====================================================================
# 메인 인터페이스 함수 (최종 RAG 파이프라인 실행)
# =====================================================================
def ask_chatbot(question: str, user_id: str) -> str:
    """외부(app.py나 bot.py)에서 질문을 던질 때 호출하는 메인 함수"""
    try:
        retriever = get_retriever()

        if retriever is None:
            return "현재 사내 문서 데이터베이스 시스템 연결이 원활하지 않습니다. 잠시 후 다시 시도해주세요."

        history_list = get_recent_context(user_id)
        history = "\n".join([f"{h['role']}: {h['content']}" for h in history_list]) or "없음"

        initial_docs = retriever.invoke(question)
        final_docs = rerank_documents(question, initial_docs)
        context = format_docs(final_docs)

        chain = prompt | llm | StrOutputParser()
        response = chain.invoke({
            "history": history,
            "context": context,
            "question": question})
        record_turn(user_id, question, response)
        return response

    except Exception as e:
        return f"문서를 검색하고 답변을 생성하는 중 오류가 발생했습니다: {str(e)}"

# =====================================================================
# 스트리밍 인터페이스 함수
# =====================================================================
async def stream_chatbot(question: str, user_id: str):
    """토큰 단위로 답변을 yield하는 스트리밍 함수. bot.py에서 실시간 메시지 업데이트에 사용."""
    try:
        retriever = get_retriever()
        if retriever is None:
            yield "현재 사내 문서 데이터베이스 시스템 연결이 원활하지 않습니다. 잠시 후 다시 시도해주세요."
            return

        history_list = get_recent_context(user_id)
        history = "\n".join([f"{h['role']}: {h['content']}" for h in history_list]) or "없음"

        initial_docs = await asyncio.to_thread(retriever.invoke, question)
        final_docs = await asyncio.to_thread(rerank_documents, question, initial_docs)
        context = format_docs(final_docs)

        chain = prompt | llm | StrOutputParser()
        full_response = ""
        async for chunk in chain.astream({"history": history, "context": context, "question": question}):
            full_response += chunk
            yield chunk

        await asyncio.to_thread(record_turn, user_id, question, full_response)

    except Exception as e:
        yield f"문서를 검색하고 답변을 생성하는 중 오류가 발생했습니다: {str(e)}"
