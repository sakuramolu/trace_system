import json
import sqlite3
import threading
import time
import uuid
import zlib
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional


class LogStorage:
    def __init__(self, db_path: str) -> None:
        self.db_path = db_path
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._init_db()

    def _conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute("PRAGMA temp_store=MEMORY")
        conn.execute("PRAGMA cache_size=-20000")
        return conn

    def _init_db(self) -> None:
        conn = self._conn()
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS events (
                id TEXT PRIMARY KEY,
                ts_ms INTEGER NOT NULL,
                app TEXT NOT NULL,
                env TEXT NOT NULL,
                level TEXT NOT NULL,
                trace_id TEXT,
                span_id TEXT,
                parent_span_id TEXT,
                name TEXT NOT NULL,
                message TEXT,
                status TEXT,
                duration_ms REAL,
                tags_json TEXT,
                fields_blob BLOB,
                indexed_fields_text TEXT
            );

            CREATE INDEX IF NOT EXISTS idx_events_ts ON events(ts_ms DESC);
            CREATE INDEX IF NOT EXISTS idx_events_trace ON events(trace_id, ts_ms DESC);
            CREATE INDEX IF NOT EXISTS idx_events_app_env_ts ON events(app, env, ts_ms DESC);
            CREATE INDEX IF NOT EXISTS idx_events_level_ts ON events(level, ts_ms DESC);

            CREATE VIRTUAL TABLE IF NOT EXISTS events_fts USING fts5(
                event_id UNINDEXED,
                content,
                tokenize = 'porter unicode61'
            );

            -- 客诉分析结果表
            CREATE TABLE IF NOT EXISTS complaint_analysis (
                analysis_id TEXT PRIMARY KEY,
                event_id TEXT NOT NULL,
                trace_id TEXT,
                
                -- 输入数据
                customer_content TEXT,
                ai_reply TEXT,
                audit_reply TEXT,
                final_reply TEXT,
                
                -- 分析结果
                translation_customer TEXT,
                translation_final TEXT,
                category TEXT NOT NULL,
                category_reason TEXT,
                difference_analysis TEXT,
                
                -- 元数据
                status TEXT NOT NULL DEFAULT 'pending',
                error_msg TEXT,
                created_at_ms INTEGER NOT NULL,
                completed_at_ms INTEGER,
                model_name TEXT,
                
                FOREIGN KEY (event_id) REFERENCES events(id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_analysis_event ON complaint_analysis(event_id);
            CREATE INDEX IF NOT EXISTS idx_analysis_trace ON complaint_analysis(trace_id);
            CREATE INDEX IF NOT EXISTS idx_analysis_category ON complaint_analysis(category);
            CREATE INDEX IF NOT EXISTS idx_analysis_status ON complaint_analysis(status);
            CREATE INDEX IF NOT EXISTS idx_analysis_created ON complaint_analysis(created_at_ms DESC);
            """
        )
        conn.commit()
        conn.close()

    @staticmethod
    def _compress_obj(v: Any) -> bytes:
        raw = json.dumps(v or {}, ensure_ascii=False, separators=(",", ":")).encode(
            "utf-8"
        )
        return zlib.compress(raw, level=6)

    @staticmethod
    def _decompress_obj(v: Optional[bytes]) -> Dict[str, Any]:
        if not v:
            return {}
        try:
            return json.loads(zlib.decompress(v).decode("utf-8"))
        except Exception:
            return {}

    def ingest(self, events: Iterable[Dict[str, Any]]) -> int:
        rows = []
        fts_rows = []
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

            fields_blob = self._compress_obj(fields)
            tags_json = json.dumps(tags, ensure_ascii=False, separators=(",", ":"))
            indexed_text = " ".join([f"{k}:{v}" for k, v in indexed_fields.items()])

            search_text = " ".join(
                [
                    app,
                    env,
                    level,
                    str(trace_id or ""),
                    str(name),
                    str(message),
                    indexed_text,
                ]
            )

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
                    tags_json,
                    fields_blob,
                    indexed_text,
                )
            )
            fts_rows.append((event_id, search_text))

        if not rows:
            return 0

        with self._lock:
            conn = self._conn()
            try:
                conn.executemany(
                    """
                    INSERT INTO events (
                        id, ts_ms, app, env, level, trace_id, span_id, parent_span_id,
                        name, message, status, duration_ms, tags_json, fields_blob, indexed_fields_text
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    rows,
                )
                conn.executemany(
                    "INSERT INTO events_fts(event_id, content) VALUES(?, ?)",
                    fts_rows,
                )
                conn.commit()
            finally:
                conn.close()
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
        where_parts = ["1=1"]
        params: List[Any] = []

        if session_id:
            where_parts.append("e.id = ?")
            params.append(session_id)
        if start_ms is not None:
            where_parts.append("e.ts_ms >= ?")
            params.append(int(start_ms))
        if end_ms is not None:
            where_parts.append("e.ts_ms <= ?")
            params.append(int(end_ms))

        join_fts = False
        if q:
            where_parts.append("e.message LIKE ?")
            params.append(f"%{q}%")

        where_sql = " AND ".join(where_parts)

        conn = self._conn()
        rows = []
        total = 0
        try:
            from_sql = "events e"
            if join_fts:
                from_sql = "events e JOIN events_fts f ON f.event_id = e.id"

            total_sql = f"SELECT COUNT(1) AS c FROM {from_sql} WHERE {where_sql}"
            total = int(conn.execute(total_sql, params).fetchone()["c"])

            data_sql = f"""
                SELECT e.*
                FROM {from_sql}
                WHERE {where_sql}
                ORDER BY e.ts_ms DESC
                LIMIT ? OFFSET ?
            """
            data_params = [*params, int(limit), int(offset)]
            rows = conn.execute(data_sql, data_params).fetchall()
        except sqlite3.OperationalError:
            # 降级兜底
            fallback_where_parts = ["1=1"]
            fallback_params: List[Any] = []
            if session_id:
                fallback_where_parts.append("id = ?")
                fallback_params.append(session_id)
            if start_ms is not None:
                fallback_where_parts.append("ts_ms >= ?")
                fallback_params.append(int(start_ms))
            if end_ms is not None:
                fallback_where_parts.append("ts_ms <= ?")
                fallback_params.append(int(end_ms))
            if q:
                fallback_where_parts.append("message LIKE ?")
                fallback_params.append(f"%{q}%")

            fallback_where_sql = " AND ".join(fallback_where_parts)
            total = int(
                conn.execute(
                    f"SELECT COUNT(1) AS c FROM events WHERE {fallback_where_sql}",
                    fallback_params,
                ).fetchone()["c"]
            )
            rows = conn.execute(
                f"""
                SELECT *
                FROM events
                WHERE {fallback_where_sql}
                ORDER BY ts_ms DESC
                LIMIT ? OFFSET ?
                """,
                [*fallback_params, int(limit), int(offset)],
            ).fetchall()
        finally:
            conn.close()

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
                    "tags": json.loads(r["tags_json"] or "{}"),
                    "fields": self._decompress_obj(r["fields_blob"]),
                }
            )

        return {"total": total, "items": items}

    def trace(self, trace_id: str) -> List[Dict[str, Any]]:
        conn = self._conn()
        rows = conn.execute(
            "SELECT * FROM events WHERE trace_id = ? ORDER BY ts_ms ASC",
            [trace_id],
        ).fetchall()
        conn.close()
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
                    "tags": json.loads(r["tags_json"] or "{}"),
                    "fields": self._decompress_obj(r["fields_blob"]),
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
            parent_span_id = str(ev.get("parent_span_id") or "") or None
            item = by_span.get(span_id)
            if item is None:
                item = {
                    "span_id": span_id,
                    "parent_span_id": parent_span_id,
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
            if name.endswith(".start"):
                item["start_ms"] = min(int(item["start_ms"]), ts)
            if name.endswith(".finish") or name.endswith(".error"):
                item["end_ms"] = max(int(item["end_ms"]), ts)
                if ev.get("duration_ms") is not None:
                    item["duration_ms"] = float(ev.get("duration_ms") or 0)

        spans = list(by_span.values())
        spans.sort(key=lambda x: (x["start_ms"], x["span_id"]))
        span_map = {s["span_id"]: s for s in spans}

        def _depth(span: Dict[str, Any]) -> int:
            d = 0
            parent = span.get("parent_span_id")
            seen = set()
            while parent and parent in span_map and parent not in seen:
                seen.add(parent)
                d += 1
                parent = span_map[parent].get("parent_span_id")
            return d

        for s in spans:
            if not s.get("duration_ms"):
                s["duration_ms"] = max(0, float(s["end_ms"] - s["start_ms"]))
            s["depth"] = _depth(s)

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
        conn = self._conn()
        total = int(conn.execute("SELECT COUNT(1) FROM events").fetchone()[0])
        by_level_rows = conn.execute(
            "SELECT level, COUNT(1) AS c FROM events GROUP BY level ORDER BY c DESC"
        ).fetchall()
        newest = conn.execute("SELECT MAX(ts_ms) FROM events").fetchone()[0]
        oldest = conn.execute("SELECT MIN(ts_ms) FROM events").fetchone()[0]
        page_count = int(conn.execute("PRAGMA page_count").fetchone()[0])
        page_size = int(conn.execute("PRAGMA page_size").fetchone()[0])
        db_size = page_count * page_size
        conn.close()
        by_level = {r["level"]: int(r["c"]) for r in by_level_rows}
        return {
            "total_events": total,
            "by_level": by_level,
            "newest_ts_ms": newest,
            "oldest_ts_ms": oldest,
            "db_size_bytes": db_size,
        }

    def cleanup(self, keep_days: int = 30) -> int:
        cutoff = int((time.time() - keep_days * 86400) * 1000)
        with self._lock:
            conn = self._conn()
            try:
                rows = conn.execute(
                    "SELECT id FROM events WHERE ts_ms < ?", [cutoff]
                ).fetchall()
                ids = [r["id"] for r in rows]
                if not ids:
                    return 0
                conn.executemany("DELETE FROM events WHERE id = ?", [(i,) for i in ids])
                conn.executemany(
                    "DELETE FROM events_fts WHERE event_id = ?", [(i,) for i in ids]
                )
                conn.execute("VACUUM")
                conn.commit()
            finally:
                conn.close()
        return len(ids)

    # ==================== 客诉分析相关方法 ====================

    def save_analysis(self, analysis: Dict[str, Any]) -> str:
        """保存分析结果"""
        with self._lock:
            conn = self._conn()
            try:
                conn.execute(
                    """
                    INSERT INTO complaint_analysis (
                        analysis_id, event_id, trace_id,
                        customer_content, ai_reply, audit_reply, final_reply,
                        translation_customer, translation_final, category, category_reason,
                        difference_analysis, status, error_msg, created_at_ms, completed_at_ms, model_name
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        analysis["analysis_id"],
                        analysis["event_id"],
                        analysis.get("trace_id"),
                        analysis.get("customer_content", ""),
                        analysis.get("ai_reply", ""),
                        analysis.get("audit_reply", ""),
                        analysis.get("final_reply", ""),
                        analysis.get("translation_customer", ""),
                        analysis.get("translation_final", ""),
                        analysis["category"],
                        analysis.get("category_reason", ""),
                        analysis.get("difference_analysis", ""),
                        analysis["status"],
                        analysis.get("error_msg"),
                        analysis["created_at_ms"],
                        analysis.get("completed_at_ms"),
                        analysis.get("model_name", ""),
                    ),
                )
                conn.commit()
            finally:
                conn.close()
        return analysis["analysis_id"]

    def get_analysis(self, analysis_id: str) -> Optional[Dict[str, Any]]:
        """获取单个分析结果"""
        conn = self._conn()
        row = conn.execute(
            "SELECT * FROM complaint_analysis WHERE analysis_id = ?",
            [analysis_id],
        ).fetchone()
        conn.close()
        if not row:
            return None
        return dict(row)

    def get_analysis_by_event(self, event_id: str) -> Optional[Dict[str, Any]]:
        """通过事件ID获取分析结果"""
        conn = self._conn()
        row = conn.execute(
            "SELECT * FROM complaint_analysis WHERE event_id = ? ORDER BY created_at_ms DESC LIMIT 1",
            [event_id],
        ).fetchone()
        conn.close()
        if not row:
            return None
        return dict(row)

    def query_analysis(
        self,
        category: str = "",
        status: str = "",
        event_id: str = "",
        trace_id: str = "",
        start_ms: Optional[int] = None,
        end_ms: Optional[int] = None,
        limit: int = 100,
        offset: int = 0,
    ) -> Dict[str, Any]:
        """查询分析结果列表"""
        where_parts = ["1=1"]
        params: List[Any] = []

        if category:
            where_parts.append("category = ?")
            params.append(category)
        if status:
            where_parts.append("status = ?")
            params.append(status)
        if event_id:
            where_parts.append("event_id = ?")
            params.append(event_id)
        if trace_id:
            where_parts.append("trace_id = ?")
            params.append(trace_id)
        if start_ms is not None:
            where_parts.append("created_at_ms >= ?")
            params.append(int(start_ms))
        if end_ms is not None:
            where_parts.append("created_at_ms <= ?")
            params.append(int(end_ms))

        where_sql = " AND ".join(where_parts)

        conn = self._conn()
        total = int(
            conn.execute(
                f"SELECT COUNT(1) AS c FROM complaint_analysis WHERE {where_sql}",
                params,
            ).fetchone()["c"]
        )

        rows = conn.execute(
            f"""
            SELECT * FROM complaint_analysis
            WHERE {where_sql}
            ORDER BY created_at_ms DESC
            LIMIT ? OFFSET ?
            """,
            [*params, int(limit), int(offset)],
        ).fetchall()
        conn.close()

        items = [dict(r) for r in rows]
        return {"total": total, "items": items}

    def get_analysis_stats(self) -> Dict[str, Any]:
        """获取分析统计信息"""
        conn = self._conn()
        total = int(
            conn.execute("SELECT COUNT(1) FROM complaint_analysis").fetchone()[0]
        )
        by_category = conn.execute(
            "SELECT category, COUNT(1) AS c FROM complaint_analysis GROUP BY category"
        ).fetchall()
        by_status = conn.execute(
            "SELECT status, COUNT(1) AS c FROM complaint_analysis GROUP BY status"
        ).fetchall()
        conn.close()

        return {
            "total": total,
            "by_category": {r["category"]: r["c"] for r in by_category},
            "by_status": {r["status"]: r["c"] for r in by_status},
        }

    def delete_analysis(self, analysis_id: str) -> bool:
        """删除分析结果"""
        with self._lock:
            conn = self._conn()
            try:
                cur = conn.execute(
                    "DELETE FROM complaint_analysis WHERE analysis_id = ?",
                    [analysis_id],
                )
                conn.commit()
            finally:
                conn.close()
        return cur.rowcount > 0
