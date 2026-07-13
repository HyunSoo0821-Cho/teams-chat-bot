import os
import json
import logging
import asyncio
import sys

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

from fastapi import FastAPI, Request, Response, Depends, HTTPException
from fastapi.responses import JSONResponse, StreamingResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware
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
from src.rag.chain import ask_chatbot, stream_chatbot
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

# ── SSO (Entra ID) 설정 — 봇 앱 등록(rag-chat-bot)을 웹 로그인에도 재사용 ──
# 필수 3종(client id/secret/tenant)이 있을 때만 인증 활성화.
# 로컬에서 로그인 없이 테스트하려면 DISABLE_AUTH=1 로 실행.
ENTRA_CLIENT_ID = os.environ.get("ENTRA_CLIENT_ID") or APP_ID
ENTRA_CLIENT_SECRET = os.environ.get("ENTRA_CLIENT_SECRET") or APP_PASSWORD
ENTRA_TENANT_ID = os.environ.get("ENTRA_TENANT_ID") or TENANT_ID
ENTRA_AUTHORITY = f"https://login.microsoftonline.com/{ENTRA_TENANT_ID}" if ENTRA_TENANT_ID else None
ENTRA_SCOPES = ["User.Read"]
REDIRECT_PATH = "/auth/callback"
SESSION_SECRET = os.environ.get("SESSION_SECRET") or os.urandom(32).hex()
COOKIE_SECURE = bool(os.environ.get("RENDER"))  # Render(https)=True, 로컬(http)=False
AUTH_ENABLED = (
    bool(ENTRA_CLIENT_ID and ENTRA_CLIENT_SECRET and ENTRA_TENANT_ID)
    and os.environ.get("DISABLE_AUTH") not in ("1", "true", "True")
)
logger.info("SSO 활성화 (Entra 로그인 필요)" if AUTH_ENABLED
            else "SSO 비활성화 — 인증 없이 열림 (로컬/미설정)")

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
app.add_middleware(SessionMiddleware, secret_key=SESSION_SECRET,
                   https_only=COOKIE_SECURE, same_site="lax")


# ── 인증(로그인) 라우트 ───────────────────────────────────
def _msal_app():
    import msal
    return msal.ConfidentialClientApplication(
        ENTRA_CLIENT_ID, authority=ENTRA_AUTHORITY, client_credential=ENTRA_CLIENT_SECRET
    )


def require_user(request: Request):
    """로그인 가드. 인증 비활성(로컬/미설정) 시 익명 통과."""
    if not AUTH_ENABLED:
        return {"name": "anonymous", "email": None, "anon": True}
    user = request.session.get("user")
    if not user:
        raise HTTPException(status_code=401, detail="login_required")
    return user


def _public_base(request: Request) -> str:
    """리디렉션 URI용 베이스 URL. Render(프록시) 뒤에선 요청이 http로 보여
    등록된 https redirect_uri와 어긋나므로 BASE_URL(https)을 사용, 로컬은 요청 URL."""
    if os.environ.get("RENDER") and os.environ.get("BASE_URL"):
        return os.environ["BASE_URL"].rstrip("/")
    return str(request.base_url).rstrip("/")


@app.get("/login")
async def login(request: Request):
    if not AUTH_ENABLED:
        return RedirectResponse("/static/chat.html")
    flow = _msal_app().initiate_auth_code_flow(
        ENTRA_SCOPES, redirect_uri=_public_base(request) + REDIRECT_PATH
    )
    request.session["flow"] = flow
    return RedirectResponse(flow["auth_uri"])


@app.get(REDIRECT_PATH)
async def auth_callback(request: Request):
    if not AUTH_ENABLED:
        return RedirectResponse("/static/chat.html")
    try:
        result = _msal_app().acquire_token_by_auth_code_flow(
            request.session.get("flow", {}), dict(request.query_params)
        )
    except Exception as e:
        return JSONResponse({"error": f"auth_failed: {e}"}, status_code=400)
    if "error" in result:
        return JSONResponse(
            {"error": result.get("error_description", result.get("error"))}, status_code=401
        )
    claims = result.get("id_token_claims", {})
    request.session["user"] = {
        "name": claims.get("name"),
        "email": claims.get("preferred_username"),
        "oid": claims.get("oid"),
    }
    request.session.pop("flow", None)
    return RedirectResponse("/static/chat.html")


@app.get("/api/me")
async def api_me(request: Request):
    if not AUTH_ENABLED:
        return {"authenticated": True, "auth_enabled": False,
                "user": {"name": "anonymous", "email": None}}
    user = request.session.get("user")
    if not user:
        return JSONResponse({"authenticated": False}, status_code=401)
    return {"authenticated": True, "auth_enabled": True, "user": user}


@app.get("/logout")
async def logout(request: Request):
    request.session.clear()
    if AUTH_ENABLED and ENTRA_AUTHORITY:
        return RedirectResponse(
            f"{ENTRA_AUTHORITY}/oauth2/v2.0/logout?post_logout_redirect_uri={_public_base(request)}/static/chat.html"
        )
    return RedirectResponse("/static/chat.html")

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
async def test_endpoint(query: str, user_id: str = "test_user", user: dict = Depends(require_user)):
    """
    Teams 없이 RAG 엔진만 테스트하는 경로입니다.
    사용법: http://localhost:3978/api/test?query=회의실예약
    user_id를 지정하면 해당 사용자의 대화 히스토리를 사용합니다.
    (미지정 시 test_user 공유 → 히스토리 누적/오염 주의. 깨끗한 테스트는 매번 새 user_id 전달)
    """
    logger.info(f"테스트 요청 수신: {query} (user_id={user_id})")
    try:
        bot_reply = await ask_chatbot(query, user_id)
        return JSONResponse(
            content={"status": "success", "query": query, "reply": bot_reply},
            media_type="application/json; charset=utf-8"
        )
    except Exception as e:
        return JSONResponse(
            content={"status": "error", "message": str(e)},
            media_type="application/json; charset=utf-8"
        )
    

# 5-1. 웹 스트리밍 엔드포인트 (SSE) — 웹 채팅 UI 전용. (Teams는 /api/messages 사용)
@app.get("/api/chat/stream")
async def chat_stream(query: str, user_id: str = "web_anon", user: dict = Depends(require_user)):
    """stream_chatbot()의 토큰을 Server-Sent Events로 흘려보냅니다.
    - 토큰: `data: {"delta": "..."}` / 오류: `data: {"error": "..."}` / 종료: `event: done`
    - require_user 가드로 보호(로그인 시). EventSource가 동일 출처 쿠키를 자동 전송.
    """
    # 로그인된 경우 서버가 신뢰하는 신원(이메일)을 user_id로 사용 (클라이언트 위조 방지)
    if user.get("email"):
        user_id = user["email"]

    async def event_gen():
        try:
            async for chunk in stream_chatbot(query, user_id):
                yield f"data: {json.dumps({'delta': chunk}, ensure_ascii=False)}\n\n"
        except Exception as e:
            logger.error(f"stream 오류: {e}", exc_info=True)
            yield f"data: {json.dumps({'error': str(e)}, ensure_ascii=False)}\n\n"
        yield "event: done\ndata: {}\n\n"

    return StreamingResponse(
        event_gen(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",   # 프록시(Render/nginx) 버퍼링 방지
            "Connection": "keep-alive",
        },
    )


# 수동 싱크 엔드포인트
@app.post("/api/sync")
async def sync_notion(full: bool = False, user: dict = Depends(require_user)):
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