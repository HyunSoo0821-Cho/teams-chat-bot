import os
import re
from dotenv import load_dotenv
from psycopg_pool import AsyncConnectionPool
from psycopg.rows import dict_row


load_dotenv()

DATABASE_URL = os.environ.get("DATABASE_URL")
if not DATABASE_URL:
    raise EnvironmentError(
        "DATABASE_URL 환경변수가 없습니다 (.env 또는 App Service 설정)."
    )

CONTEXT_TTL_HOURS = 24
TRANSCRIPT_TTL_DAYS = 0
_POOL_MAX = int(os.getenv("CHAT_DB_POOL_MAX", "5"))


# 풀은 명시적 open() — 모듈 import 시점엔 이벤트 루프 없을 수 있어서
_pool = AsyncConnectionPool(
    conninfo=DATABASE_URL,
    min_size=1,
    max_size=_POOL_MAX,
    open=False,
    kwargs={"row_factory": dict_row},
)


_PHONE_RE = re.compile(
    r'(?<!\d)'
    r'(?:\+?82[-\s]?)?'
    r'0\d{1,2}'
    r'[-\s]?\d{3,4}'
    r'[-\s]?\d{4}'
    r'(?!\d)'
)
_EMAIL_RE = re.compile(r'[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+')


def _mask_pii(text: str) -> str:
    text = _PHONE_RE.sub('[PHONE_HIDDEN]', text)
    text = _EMAIL_RE.sub('[EMAIL_HIDDEN]', text)
    return text


_DDL = [
    """
    CREATE TABLE IF NOT EXISTS chatbot.chat_context (
        id        BIGSERIAL PRIMARY KEY,
        user_id   TEXT NOT NULL,
        ts        TIMESTAMPTZ NOT NULL DEFAULT now(),
        role      TEXT NOT NULL CHECK (role IN ('user','assistant')),
        content   TEXT NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_ctx_user_time ON chatbot.chat_context(user_id, ts DESC)",
    """
    CREATE TABLE IF NOT EXISTS chatbot.transcripts (
        id        BIGSERIAL PRIMARY KEY,
        ts        TIMESTAMPTZ NOT NULL DEFAULT now(),
        question  TEXT NOT NULL,
        answer    TEXT NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_tx_time ON chatbot.transcripts(ts)",
    """
    CREATE TABLE IF NOT EXISTS chatbot.notion_sync_state (
        page_id          TEXT PRIMARY KEY,
        last_edited_time TEXT NOT NULL
    )
    """,
]


async def _require_chatbot_schema() -> None:
    async with _pool.connection() as conn:
        cur = await conn.execute(
            "SELECT 1 FROM information_schema.schemata WHERE schema_name = 'chatbot'"
        )
        row = await cur.fetchone()
        if not row:
            raise EnvironmentError(
                "DB에 'chatbot' 스키마가 없습니다. "
                "DBeaver에서 'CREATE SCHEMA chatbot;' 먼저 실행하세요."
            )


async def _init_schema() -> None:
    async with _pool.connection() as conn:
        for stmt in _DDL:
            await conn.execute(stmt)


async def setup() -> None:
    """앱 시작 시 한 번 호출 (FastAPI lifespan/startup 에서)."""
    await _pool.open()
    await _require_chatbot_schema()
    await _init_schema()


async def teardown() -> None:
    """앱 종료 시."""
    await _pool.close()


async def record_turn(user_id: str, question: str, answer: str) -> None:
    async with _pool.connection() as conn:
        await conn.execute(
            "DELETE FROM chatbot.chat_context WHERE ts <= now() - make_interval(hours => %s)",
            (CONTEXT_TTL_HOURS,),
        )
        if TRANSCRIPT_TTL_DAYS > 0:
            await conn.execute(
                "DELETE FROM chatbot.transcripts WHERE ts <= now() - make_interval(days => %s)",
                (TRANSCRIPT_TTL_DAYS,),
            )
        await conn.execute(
            "INSERT INTO chatbot.chat_context(user_id, role, content) VALUES (%s, 'user', %s)",
            (user_id, question),
        )
        await conn.execute(
            "INSERT INTO chatbot.chat_context(user_id, role, content) VALUES (%s, 'assistant', %s)",
            (user_id, answer),
        )
        await conn.execute(
            "INSERT INTO chatbot.transcripts(question, answer) VALUES (%s, %s)",
            (_mask_pii(question), _mask_pii(answer)),
        )


async def get_recent_context(user_id: str, max_turns: int = 5) -> list[dict]:
    limit = max(0, max_turns) * 2
    if limit == 0:
        return []
    async with _pool.connection() as conn:
        cur = await conn.execute(
            """
            SELECT role, content
            FROM chatbot.chat_context
            WHERE user_id = %s
              AND ts > now() - make_interval(hours => %s)
            ORDER BY ts DESC, id DESC
            LIMIT %s
            """,
            (user_id, CONTEXT_TTL_HOURS, limit),
        )
        rows = await cur.fetchall()
    return [{"role": r["role"], "content": r["content"]} for r in reversed(rows)]


if __name__ == "__main__":
    import asyncio
    import sys

    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

    async def _main():
        await setup()
        test_user = "smoke_test_user"
        await record_turn(
            test_user,
            "내 번호는 010-1234-5678 이고 회의실 예약법 알려줘",
            "예약 방법은 ...",
        )
        print("최근 컨텍스트(raw):", await get_recent_context(test_user, max_turns=3))
        async with _pool.connection() as conn:
            cur = await conn.execute(
                "SELECT question, answer FROM chatbot.transcripts ORDER BY id DESC LIMIT 1"
            )
            print("transcripts (마스킹됨):", await cur.fetchone())
        print(f"DB host: {DATABASE_URL.split('@')[-1].split('?')[0]}")
        await teardown()

    asyncio.run(_main())