from typing import Any

from .postgres_storage import PostgresLogStorage
from .storage import LogStorage


def build_storage(backend: str, db_path: str, pg_dsn: str) -> Any:
    b = str(backend or "sqlite").strip().lower()
    if b == "postgres":
        if not pg_dsn:
            raise RuntimeError(
                "TRACE_PG_DSN is required when TRACE_STORAGE_BACKEND=postgres"
            )
        return PostgresLogStorage(pg_dsn)
    return LogStorage(db_path)
