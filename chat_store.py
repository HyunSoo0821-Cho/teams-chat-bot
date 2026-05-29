import os
import sqlite3
from contextlib import contextmanager


DB_PATH = os.environ.get(
    "CHAT_DB_PATH",
    os.path.join(os.path.dirname(__file__), "chat.db"),
)

_db_dir = os.path.dirname(DB_PATH)
if _db_dir:
    os.makedirs(_db_dir, exist_ok=True)

CONTEXT_TTL_HOURS = 24
TRANSCRIPT_TTL_DAYS = 365 * 3

_SCHEMA = """
CREATE TABLE IF NOT EXISTS chat_context (
    user_id   TEXT NOT NULL,
    timestamp TEXT NOT NULL,
    role      TEXT NOT NULL CHECK (role IN ('user','assistant')),
    content   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_ctx_user_time
    ON chat_context(user_id, timestamp DESC);

CREATE TABLE IF NOT EXISTS transcripts (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    user_id   TEXT NOT NULL,
    question  TEXT NOT NULL,
    answer    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_tx_user_time
    ON transcripts(user_id, timestamp);
"""


@contextmanager
def _connect():
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _init_schema() -> None:
    with _connect() as conn:
        conn.executescript(_SCHEMA)

_init_schema()


def record_turn(user_id: str, question: str, answer: str) -> None:
    with _connect() as conn:
        conn.execute(
            "DELETE FROM chat_context WHERE timestamp <= datetime('now', ?)",
            (f"-{CONTEXT_TTL_HOURS} hours",),
        )
        conn.execute(
            "DELETE FROM transcripts WHERE timestamp <= datetime('now', ?)",
            (f"-{TRANSCRIPT_TTL_DAYS} days",),
        )
        conn.execute(
            "INSERT INTO chat_context(user_id, timestamp, role, content) "
            "VALUES (?, datetime('now'), 'user', ?)",
            (user_id, question),
        )
        conn.execute(
            "INSERT INTO chat_context(user_id, timestamp, role, content) "
            "VALUES (?, datetime('now'), 'assistant', ?)",
            (user_id, answer),
        )
        conn.execute(
            "INSERT INTO transcripts(timestamp, user_id, question, answer) "
            "VALUES (datetime('now'), ?, ?, ?)",
            (user_id, question, answer),
        )



def get_recent_context(user_id: str, max_turns: int = 5) -> list[dict]:
    limit = max(0, max_turns) * 2
    if limit == 0:
        return []
    with _connect() as conn:
        rows = conn.execute(
            """
            SELECT role, content
            FROM chat_context
            WHERE user_id = ?
              AND timestamp > datetime('now', ?)
            ORDER BY timestamp DESC, rowid DESC
            LIMIT ?
            """,
            (user_id, f"-{CONTEXT_TTL_HOURS} hours", limit),
        ).fetchall()
    return [{"role": r["role"], "content": r["content"]} for r in reversed(rows)]


if __name__ == "__main__":
    test_user = "smoke_test_user"
    record_turn(test_user, "회의실 예약 어떻게 하나요?", "예약 가이드는 이렇습니다.")
    print("최근 컨텍스트:", get_recent_context(test_user, max_turns=3))
    print(f"DB 파일: {DB_PATH}")