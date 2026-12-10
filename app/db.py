"""Read-only access to the SQLite database with row and time limits."""

import os
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path

DB_PATH = Path(os.getenv("DB_PATH", Path(__file__).resolve().parent.parent / "data" / "pharma.db"))
MAX_ROWS = 200
TIMEOUT_S = 5.0

_READ_ACTIONS = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION}


@dataclass
class QueryResult:
    columns: list[str]
    rows: list[list]
    truncated: bool
    elapsed_ms: int


class QueryError(Exception):
    pass


def _authorizer(action, *_):
    # Defence in depth on top of the SQL guard: the engine itself refuses anything but reads.
    return sqlite3.SQLITE_OK if action in _READ_ACTIONS else sqlite3.SQLITE_DENY


def connect() -> sqlite3.Connection:
    if not DB_PATH.exists():
        raise FileNotFoundError(f"{DB_PATH} not found; run `python scripts/build_db.py`")
    con = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True, check_same_thread=False)
    con.set_authorizer(_authorizer)
    return con


def run_query(sql: str) -> QueryResult:
    con = connect()
    start = time.monotonic()
    deadline = start + TIMEOUT_S
    con.set_progress_handler(lambda: 1 if time.monotonic() > deadline else 0, 10_000)
    try:
        cur = con.execute(sql)
        rows = cur.fetchmany(MAX_ROWS + 1)
        columns = [d[0] for d in cur.description or []]
    except sqlite3.Error as e:
        msg = "query took too long" if "interrupted" in str(e) else str(e)
        raise QueryError(msg) from e
    finally:
        con.close()
    return QueryResult(
        columns=columns,
        rows=[list(r) for r in rows[:MAX_ROWS]],
        truncated=len(rows) > MAX_ROWS,
        elapsed_ms=int((time.monotonic() - start) * 1000),
    )
