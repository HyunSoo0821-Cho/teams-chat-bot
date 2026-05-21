import os
import logging
from fastapi import FastAPI, Request, Response

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)
from botbuilder.core import (
    BotFrameworkAdapterSettings,
    BotFrameworkAdapter,
)
from botbuilder.schema import Activity


from bot import MyBot # bot.py에서 MyBot 클래스 가져오기
from rag_chatbot import ask_chatbot #rag_chatbot.py에서 함수 가져오기

def _validate_env():
    required = ["OPENAI_API_KEY", "PINECONE_API_KEY"]
    missing = [k for k in required if not os.environ.get(k)]
    if missing:
        raise RuntimeError(f"필수 환경변수 없음: {missing}")

_validate_env()

# 1. 봇 설정
APP_ID = os.environ.get("MICROSOFT_APP_ID", "")
APP_PASSWORD = os.environ.get("MICROSOFT_APP_PASSWORD", "")
SETTINGS = BotFrameworkAdapterSettings(APP_ID, APP_PASSWORD)
ADAPTER = BotFrameworkAdapter(SETTINGS)

# 2. 봇 객체 생성
BOT = MyBot()

# 3. FastAPI 앱 생성
app = FastAPI()

# 4. Teams가 메시지를 보내는 주소 (Endpoint)
@app.post("/api/messages")
async def messages(req: Request):
    content_type = req.headers.get("content-type", "")
    if "application/json" not in content_type:
        return Response(status_code=415)
    body = await req.json()

    activity = Activity().deserialize(body)
    auth_header = req.headers.get("Authorization", "")

    try:
        response = await ADAPTER.process_activity(activity, auth_header, BOT.on_turn)
        if response:
            return response
        return Response(status_code=201)
    
    except Exception as exception:
        logger.error(f"Error: {exception}", exc_info=True)
        return Response(status_code=500)

# 5. 간편 테스트 경로 (RAG 엔진만 단독 테스트)
@app.get("/api/test")
async def test_endpoint(query: str):
    """
    Teams 없이 RAG 엔진만 테스트하는 경로입니다.
    사용법: http://localhost:3978/api/test?query=회의실예약
    """
    logger.info(f"테스트 요청 수신: {query}")
    try:
        bot_reply = ask_chatbot(query)
        return {"status": "success", "query": query, "reply": bot_reply}
    except Exception as e:
        return {"status": "error", "message": str(e)}
    

if __name__ == "__main__":
    import uvicorn

    port = int(os.environ.get("PORT", 3978))
    # host를 0.0.0.0으로 설정하여 외부 접속 허용
    uvicorn.run(app, host="0.0.0.0", port=port)