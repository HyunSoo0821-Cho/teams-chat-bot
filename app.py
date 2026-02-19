import os
import sys
import traceback
from datetime import datetime

from fastapi import FastAPI, Request, Response
from botbuilder.core import (
    BotFrameworkAdapterSettings,
    BotFrameworkAdapter,
)
from botbuilder.schema import Activity

from bot import MyBot

# [추가] RAG 엔진 함수 직접 가져오기 (테스트용)
from rag_chatbot import get_rag_response

APP_ID = os.environ.get("MICROSOFT_APP_ID", "")
# APP_PASSWORD = os.environ.get("MICROSOFT_APP_PASSWORD", "")
SETTINGS = BotFrameworkAdapterSettings(APP_ID, "")
ADAPTER = BotFrameworkAdapter(SETTINGS)

# 1. 봇 설정
SETTINGS = BotFrameworkAdapterSettings("", "")
ADAPTER = BotFrameworkAdapter(SETTINGS)

# 2. 봇 객체 생성
BOT = MyBot()

# 3. FastAPI 앱 생성
app = FastAPI()

# 4. Teams가 메시지를 보내는 주소 (Endpoint)
@app.post("/api/messages")
async def messages(req: Request):
    if "application/json" in req.headers["content-type"]:
        body = await req.json()
    else:
        return Response(status_code=415)

    activity = Activity().deserialize(body)
    auth_header = req.headers.get("Authorization", "")

    try:
        response = await ADAPTER.process_activity(activity, auth_header, BOT.on_turn)
        if response:
            return response
        return Response(status_code=201)
    except Exception as exception:
        print(f"Error: {exception}")
        traceback.print_exc()
        return Response(status_code=500)

# [추가] 브라우저나 스크립트에서 바로 테스트할 수 있는 간편 경로
@app.get("/api/test")
async def test_endpoint(query: str):
    """
    Teams 없이 RAG 엔진만 테스트하는 경로입니다.
    사용법: http://localhost:3978/api/test?query=회의실예약
    """
    print(f"🧪 테스트 요청 수신: {query}")
    try:
        # RAG 엔진 호출
        bot_reply = get_rag_response(query)
        return {"status": "success", "query": query, "reply": bot_reply}
    except Exception as e:
        return {"status": "error", "message": str(e)}

if __name__ == "__main__":
    import uvicorn

    # Render 환경변수 처리
    port = int(os.environ.get("PORT", 3978))
    # host를 0.0.0.0으로 설정하여 외부 접속 허용
    uvicorn.run(app, host="0.0.0.0", port=port)