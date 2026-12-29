"""Where data is kept: SQLite files by default, PostgreSQL when a database URL is given.

Both hold the same two things: the numbered timetables (store.py) and the saved progress of
each run (LangGraph's checkpoints).
"""

from __future__ import annotations

import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path


class SqliteDb:
    def __init__(self, path: str | Path) -> None:
        self._path = str(path)

    @contextmanager
    def transaction(self, visitor: str):
        """Yield `run(sql, params)`. Only one transaction can write at a time."""
        with closing(sqlite3.connect(self._path, timeout=10, isolation_level=None)) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                yield db.execute
                db.execute("COMMIT")
            except BaseException:
                db.execute("ROLLBACK")
                raise


class PostgresDb:
    def __init__(self, pool) -> None:
        self._pool = pool

    @contextmanager
    def transaction(self, visitor: str):
        """Yield `run(sql, params)`. Transactions for the same visitor take turns."""
        with self._pool.connection() as db, db.transaction():
            db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (visitor,))
            yield lambda sql, params=(): db.execute(sql.replace("?", "%s"), params)


def open_storage(folder: Path, database_url: str | None = None):
    """Return (database for timetables, LangGraph checkpointer)."""
    if not database_url:
        from langgraph.checkpoint.sqlite import SqliteSaver

        folder.mkdir(parents=True, exist_ok=True)
        runs = sqlite3.connect(folder / "runs.db", check_same_thread=False, timeout=10)
        return SqliteDb(folder / "timetables.db"), SqliteSaver(runs)

    from langgraph.checkpoint.postgres import PostgresSaver
    from psycopg.rows import dict_row, tuple_row
    from psycopg_pool import ConnectionPool

    def pool(**options) -> ConnectionPool:
        # No idle connections are kept, so a free database can go to sleep. Each one is
        # checked before use, because sleeping cuts it off.
        return ConnectionPool(
            database_url, min_size=0, max_size=6, max_idle=60, timeout=30, open=True,
            check=ConnectionPool.check_connection, kwargs={"connect_timeout": 15, **options})

    saver = PostgresSaver(pool(autocommit=True, prepare_threshold=0, row_factory=dict_row))
    saver.setup()
    return PostgresDb(pool(row_factory=tuple_row)), saver
