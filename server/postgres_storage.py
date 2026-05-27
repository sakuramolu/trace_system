import json
import time
import uuid
from typing import Any, Dict, Iterable, List, Optional

try:
    import psycopg
    from psycopg.rows import dict_row
except Exception:  # pragma: no cover
    psycopg = None
    dict_row = None


class PostgresLogStorage:
    def __init__(self, dsn: str) -> None:
        if psycopg is None:
            raise RuntimeError("psycopg is required for postgres backend")
        self.dsn = dsn
        self._init_db()

    def _conn(self):
        return psycopg.connect(self.dsn, row_factory=dict_row)

    def _init_db(self) -> None:
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS events (
                        id TEXT PRIMARY KEY,
                        ts_ms BIGINT NOT NULL,
                        app TEXT NOT NULL,
                        env TEXT NOT NULL,
                        level TEXT NOT NULL,
                        trace_id TEXT,
                        span_id TEXT,
                        parent_span_id TEXT,
                        name TEXT NOT NULL,
                        message TEXT,
                        status TEXT,
                        duration_ms DOUBLE PRECISION,
                        tags_json JSONB,
                        fields_json JSONB,
                        indexed_fields_text TEXT
                    )
                    """
                )
                cur.execute(
                    "CREATE INDEX IF NOT EXISTS idx_events_ts ON events(ts_ms DESC)"
                )
                cur.execute(
                    "CREATE INDEX IF NOT EXISTS idx_events_trace ON events(trace_id, ts_ms DESC)"
                )
                cur.execute(
                    "CREATE INDEX IF NOT EXISTS idx_events_app_env_ts ON events(app, env, ts_ms DESC)"
                )
                cur.execute(
                    "CREATE INDEX IF NOT EXISTS idx_events_level_ts ON events(level, ts_ms DESC)"
                )
                cur.execute(
                    "CREATE INDEX IF NOT EXISTS idx_events_search ON events USING GIN (to_tsvector('simple', coalesce(message,'') || ' ' || coalesce(name,'' ) || ' ' || coalesce(indexed_fields_text,'')))"
                )

    def ingest(self, events: Iterable[Dict[str, Any]]) -> int:
        rows = []
        now_ms = int(time.time() * 1000)
        for ev in events:
            event_id = str(ev.get("id") or uuid.uuid4())
            ts_ms = int(ev.get("ts_ms") or now_ms)
            app = str(ev.get("app") or "unknown")
            env = str(ev.get("env") or "prod")
            level = str(ev.get("level") or "INFO").upper()
            trace_id = ev.get("trace_id")
            span_id = ev.get("span_id")
            parent_span_id = ev.get("parent_span_id")
            name = str(ev.get("name") or "event")
            message = str(ev.get("message") or "")
            status = ev.get("status")
            duration_ms = ev.get("duration_ms")
            tags = ev.get("tags") or {}
            fields = ev.get("fields") or {}
            indexed_fields = ev.get("indexed_fields") or {}
            indexed_text = " ".join([f"{k}:{v}" for k, v in indexed_fields.items()])
            rows.append(
                (
                    event_id,
                    ts_ms,
                    app,
                    env,
                    level,
                    trace_id,
                    span_id,
                    parent_span_id,
                    name,
                    message,
                    status,
                    duration_ms,
                    json.dumps(tags, ensure_ascii=False),
                    json.dumps(fields, ensure_ascii=False),
                    indexed_text,
                )
            )
        if not rows:
            return 0
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.executemany(
                    """
                    INSERT INTO events (
                        id, ts_ms, app, env, level, trace_id, span_id, parent_span_id,
                        name, message, status, duration_ms, tags_json, fields_json, indexed_fields_text
                    ) VALUES (
                        %s, %s, %s, %s, %s, %s, %s, %s,
                        %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s
                    )
                    ON CONFLICT (id) DO NOTHING
                    """,
                    rows,
                )
        return len(rows)

    def query(
        self,
        q: str = "",
        session_id: str = "",
        start_ms: Optional[int] = None,
        end_ms: Optional[int] = None,
        limit: int = 100,
        offset: int = 0,
    ) -> Dict[str, Any]:
        where = ["1=1"]
        params: List[Any] = []
        if session_id:
            where.append("id = %s")
            params.append(session_id)
        if start_ms is not None:
            where.append("ts_ms >= %s")
            params.append(int(start_ms))
        if end_ms is not None:
            where.append("ts_ms <= %s")
            params.append(int(end_ms))
        if q:
            where.append("message ILIKE %s")
            params.append(f"%{q}%")
        where_sql = " AND ".join(where)

        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f"SELECT COUNT(1) AS c FROM events WHERE {where_sql}", params
                )
                total = int(cur.fetchone()["c"])
                cur.execute(
                    f"""
                    SELECT * FROM events
                    WHERE {where_sql}
                    ORDER BY ts_ms DESC
                    LIMIT %s OFFSET %s
                    """,
                    [*params, int(limit), int(offset)],
                )
                rows = cur.fetchall()

        items = []
        for r in rows:
            items.append(
                {
                    "id": r["id"],
                    "ts_ms": r["ts_ms"],
                    "app": r["app"],
                    "env": r["env"],
                    "level": r["level"],
                    "trace_id": r["trace_id"],
                    "span_id": r["span_id"],
                    "parent_span_id": r["parent_span_id"],
                    "name": r["name"],
                    "message": r["message"],
                    "status": r["status"],
                    "duration_ms": r["duration_ms"],
                    "tags": r.get("tags_json") or {},
                    "fields": r.get("fields_json") or {},
                }
            )
        return {"total": total, "items": items}

    def trace(self, trace_id: str) -> List[Dict[str, Any]]:
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT * FROM events WHERE trace_id = %s ORDER BY ts_ms ASC",
                    [trace_id],
                )
                rows = cur.fetchall()
        out = []
        for r in rows:
            out.append(
                {
                    "id": r["id"],
                    "ts_ms": r["ts_ms"],
                    "name": r["name"],
                    "message": r["message"],
                    "level": r["level"],
                    "status": r["status"],
                    "span_id": r["span_id"],
                    "parent_span_id": r["parent_span_id"],
                    "duration_ms": r["duration_ms"],
                    "tags": r.get("tags_json") or {},
                    "fields": r.get("fields_json") or {},
                }
            )
        return out

    def trace_timeline(self, trace_id: str) -> Dict[str, Any]:
        events = self.trace(trace_id)
        if not events:
            return {
                "trace_id": trace_id,
                "started_at_ms": None,
                "ended_at_ms": None,
                "duration_ms": 0,
                "spans": [],
            }

        by_span: Dict[str, Dict[str, Any]] = {}
        for ev in events:
            span_id = str(ev.get("span_id") or "")
            if not span_id:
                continue
            item = by_span.get(span_id)
            if item is None:
                item = {
                    "span_id": span_id,
                    "parent_span_id": str(ev.get("parent_span_id") or "") or None,
                    "name": str(ev.get("name") or "span"),
                    "status": ev.get("status") or "",
                    "start_ms": int(ev.get("ts_ms") or 0),
                    "end_ms": int(ev.get("ts_ms") or 0),
                    "duration_ms": float(ev.get("duration_ms") or 0),
                    "events": 0,
                }
                by_span[span_id] = item
            item["events"] += 1
            ts = int(ev.get("ts_ms") or 0)
            item["start_ms"] = min(int(item["start_ms"]), ts)
            item["end_ms"] = max(int(item["end_ms"]), ts)
            if ev.get("status"):
                item["status"] = ev.get("status")
            name = str(ev.get("name") or "")
            if name.endswith(".finish") or name.endswith(".error"):
                item["duration_ms"] = float(
                    ev.get("duration_ms") or (item["end_ms"] - item["start_ms"])
                )

        spans = list(by_span.values())
        spans.sort(key=lambda x: (x["start_ms"], x["span_id"]))
        span_map = {s["span_id"]: s for s in spans}
        for s in spans:
            parent = s.get("parent_span_id")
            depth = 0
            seen = set()
            while parent and parent in span_map and parent not in seen:
                seen.add(parent)
                depth += 1
                parent = span_map[parent].get("parent_span_id")
            s["depth"] = depth
            if not s.get("duration_ms"):
                s["duration_ms"] = max(0, float(s["end_ms"] - s["start_ms"]))

        started_at = int(events[0]["ts_ms"])
        ended_at = int(events[-1]["ts_ms"])
        return {
            "trace_id": trace_id,
            "started_at_ms": started_at,
            "ended_at_ms": ended_at,
            "duration_ms": max(0, ended_at - started_at),
            "spans": spans,
        }

    def stats(self) -> Dict[str, Any]:
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(1) AS c FROM events")
                total = int(cur.fetchone()["c"])
                cur.execute(
                    "SELECT level, COUNT(1) AS c FROM events GROUP BY level ORDER BY c DESC"
                )
                by_level_rows = cur.fetchall()
                cur.execute("SELECT MAX(ts_ms) AS m FROM events")
                newest = cur.fetchone()["m"]
                cur.execute("SELECT MIN(ts_ms) AS m FROM events")
                oldest = cur.fetchone()["m"]
        by_level = {r["level"]: int(r["c"]) for r in by_level_rows}
        return {
            "total_events": total,
            "by_level": by_level,
            "newest_ts_ms": newest,
            "oldest_ts_ms": oldest,
            "db_size_bytes": None,
        }

    def cleanup(self, keep_days: int = 30) -> int:
        cutoff = int((time.time() - keep_days * 86400) * 1000)
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM events WHERE ts_ms < %s", [cutoff])
                deleted = cur.rowcount or 0
        return int(deleted)
