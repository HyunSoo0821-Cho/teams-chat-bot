import os
import logging
import asyncio
import sys

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from src.store import chat_store

# print 대신 logging을 사용해 에러 추적과 레벨 관리가 가능하도록 변경 26.5.21
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)
from botbuilder.core import (
    BotFrameworkAdapterSettings,
    BotFrameworkAdapter,
)
from botbuilder.schema import Activity


from src.bot.handler import MyBot
from src.rag.chain import ask_chatbot
from src.rag.notion_loader import sync_notion_to_pinecone, _save_sync_state

# 키 없이 서버가 켜진 뒤 런타임에 실패하는 문제를 방지하기 위해 시작 시 검증 26.5.21
def _validate_env():
    required = ["OPENAI_API_KEY", "PINECONE_API_KEY"]
    missing = [k for k in required if not os.environ.get(k)]
    if missing:
        raise RuntimeError(f"필수 환경변수 없음: {missing}")

_validate_env()

# 1. 봇 설정
APP_ID = os.environ.get("MICROSOFT_APP_ID", "")
APP_PASSWORD = os.environ.get("MICROSOFT_APP_PASSWORD", "")
TENANT_ID = os.environ.get("MICROSOFT_TENANT_ID", "")
SETTINGS = BotFrameworkAdapterSettings(APP_ID, APP_PASSWORD, channel_auth_tenant=TENANT_ID or None)
ADAPTER = BotFrameworkAdapter(SETTINGS)

# 2. 봇 객체 생성
BOT = MyBot()

from contextlib import asynccontextmanager

@asynccontextmanager
async def lifespan(app: FastAPI):
    await chat_store.setup()
    asyncio.create_task(_run_notion_sync())
    try:
        yield
    finally:
        await chat_store.teardown()

# 3. FastAPI 앱 생성
app = FastAPI(lifespan=lifespan)
app.mount("/static", StaticFiles(directory="src/static"), name="static")

async def _run_notion_sync():
    try:
        result = await asyncio.wait_for(
            asyncio.to_thread(sync_notion_to_pinecone), timeout=300
        )
        logger.info(f"startup 노션 싱크 완료: {result}")
    except asyncio.TimeoutError:
        logger.error("startup 노션 싱크 타임아웃 (5분 초과)")
    except Exception as e:
        logger.error(f"startup 노션 싱크 실패: {e}", exc_info=True)

# 4. Teams가 메시지를 보내는 주소 (Endpoint)
@app.post("/api/messages")
async def messages(req: Request):
    content_type = req.headers.get("content-type", "")
    if "application/json" not in content_type:
        return Response(status_code=415)
    try:
        body = await req.json()
    except Exception:
        return Response(status_code=400)

    activity = Activity().deserialize(body)
    auth_header = req.headers.get("Authorization", "")

    try:
        response = await ADAPTER.process_activity(activity, auth_header, BOT.on_turn)
        if response:
            return response
        return Response(status_code=201)
    
    except Exception as exception:
        # exc_info=True로 스택 트레이스까지 로그에 포함 26.5.21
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
        bot_reply = await ask_chatbot(query, "test_user")
        return JSONResponse(
            content={"status": "success", "query": query, "reply": bot_reply},
            media_type="application/json; charset=utf-8"
        )
    except Exception as e:
        return JSONResponse(
            content={"status": "error", "message": str(e)},
            media_type="application/json; charset=utf-8"
        )
    

# 수동 싱크 엔드포인트
@app.post("/api/sync")
async def sync_notion(full:bool = False):
    try:
        if full:
            _save_sync_state({})  # 전체 싱크를 위해 상태 초기화
        result = await asyncio.to_thread(sync_notion_to_pinecone)
        return {"status": "success", "result": result}
    except Exception as e:
        logger.error(f"노션 싱크 오류: {e}", exc_info=True)
        return {"status": "error", "message": str(e)}

if __name__ == "__main__":
    import uvicorn

    port = int(os.environ.get("PORT", 3978))

    if sys.platform == "win32":
        # Windows + psycopg async: uvicorn 의 기본 loop(Proactor) 우회해서
        # 명시적으로 SelectorEventLoop 사용
        import selectors
        loop = asyncio.SelectorEventLoop(selectors.SelectSelector())
        asyncio.set_event_loop(loop)
        config = uvicorn.Config(app=app, host="0.0.0.0", port=port)
        server = uvicorn.Server(config)
        loop.run_until_complete(server.serve()) 
    else:
        uvicorn.run(app, host="0.0.0.0", port=port)