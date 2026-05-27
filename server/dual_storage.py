"""
双存储层：SQLite 主存储 + PostgreSQL 备份
- 写入：先入 SQLite（保证低延迟、高可靠），异步同步到 PostgreSQL
- 查询：优先查 PostgreSQL（解决 SQLite 性能瓶颈），失败则降级到 SQLite
"""
import json
import threading
import time
import uuid
import zlib
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

import psycopg2
import sqlite3
from psycopg2.extras import execute_values, DictCursor


class DualLogStorage:
    """SQLite 主存储 + PostgreSQL 备份/查询引擎"""
    
    def __init__(self, sqlite_path: str, pg_dsn: str) -> None:
        self.sqlite_path = sqlite_path
        self.pg_dsn = pg_dsn
        self._lock = threading.Lock()
        self._backup_interval = 60  # 同步间隔缩短到 1 分钟
        
        # 初始化 SQLite
        Path(sqlite_path).parent.mkdir(parents=True, exist_ok=True)
        self._init_sqlite()
        
        # 初始化 PostgreSQL
        self._pg_available = False
        try:
            self._init_postgres()
            self._pg_available = True
            # 启动后台备份线程
            self._backup_thread = threading.Thread(target=self._backup_worker, daemon=True)
            self._backup_thread.start()
        except Exception as e:
            print(f"[Warning] PostgreSQL not available: {e}")
            print("[Info] Service will run in SQLite-only mode for queries")
    
    def _sqlite_conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.sqlite_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute("PRAGMA cache_size=-64000")
        conn.execute("PRAGMA mmap_size=268435456")
        conn.execute("PRAGMA page_size=4096")
        return conn
    
    def _postgres_conn(self):
        return psycopg2.connect(self.pg_dsn)
    
    def _init_sqlite(self) -> None:
        """初始化 SQLite 数据库"""
        conn = self._sqlite_conn()
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS events (
                id TEXT NOT NULL,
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
                title TEXT,
                tags_json TEXT,
                fields_blob BLOB,
                indexed_fields_text TEXT,
                synced_to_pg BOOLEAN DEFAULT FALSE,
                PRIMARY KEY (id, ts_ms)
            );
            CREATE INDEX IF NOT EXISTS idx_events_ts ON events(ts_ms DESC);
            CREATE INDEX IF NOT EXISTS idx_events_trace ON events(trace_id, ts_ms DESC);
            CREATE INDEX IF NOT EXISTS idx_events_synced ON events(synced_to_pg);
            CREATE INDEX IF NOT EXISTS idx_events_id ON events(id, ts_ms ASC);
            
            CREATE TABLE IF NOT EXISTS complaint_analysis (
                analysis_id TEXT PRIMARY KEY,
                event_id TEXT NOT NULL,
                trace_id TEXT,
                customer_content TEXT,
                ai_reply TEXT,
                audit_reply TEXT,
                final_reply TEXT,
                translation_customer TEXT,
                translation_final TEXT,
                category TEXT NOT NULL,
                category_reason TEXT,
                difference_analysis TEXT,
                status TEXT NOT NULL DEFAULT 'pending',
                error_msg TEXT,
                created_at_ms INTEGER NOT NULL,
                completed_at_ms INTEGER,
                model_name TEXT,
                synced_to_pg BOOLEAN DEFAULT FALSE
            );
        """)
        conn.commit()
        conn.close()
    
    def _init_postgres(self) -> None:
        """初始化 PostgreSQL 数据库"""
        conn = self._postgres_conn()
        cursor = conn.cursor()
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS tracehub_events (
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
                tags_json TEXT,
                fields_json TEXT,
                indexed_fields_text TEXT,
                source_host TEXT DEFAULT 'localhost',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE INDEX IF NOT EXISTS idx_pg_events_ts ON tracehub_events(ts_ms DESC);
            CREATE INDEX IF NOT EXISTS idx_pg_events_trace ON tracehub_events(trace_id, ts_ms DESC);
            
            CREATE TABLE IF NOT EXISTS tracehub_analysis (
                analysis_id TEXT PRIMARY KEY,
                event_id TEXT NOT NULL,
                trace_id TEXT,
                customer_content TEXT,
                ai_reply TEXT,
                audit_reply TEXT,
                final_reply TEXT,
                translation_customer TEXT,
                translation_final TEXT,
                category TEXT NOT NULL,
                category_reason TEXT,
                difference_analysis TEXT,
                status TEXT NOT NULL DEFAULT 'pending',
                error_msg TEXT,
                created_at_ms BIGINT NOT NULL,
                completed_at_ms BIGINT,
                model_name TEXT,
                source_host TEXT DEFAULT 'localhost',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
        """)
        conn.commit()
        cursor.close()
        conn.close()

    @staticmethod
    def _safe_json_loads(s: Any) -> Any:
        if not s: return {}
        try: return json.loads(s) if isinstance(s, str) else s
        except: return {}

    def ingest(self, events: List[Dict[str, Any]]) -> int:
        """写入 SQLite (主存储)"""
        with self._lock:
            conn = self._sqlite_conn()
            try:
                rows = []
                for ev in events:
                    eid = ev.get("id") or str(uuid.uuid4())
                    ts = ev.get("ts_ms") or int(time.time() * 1000)
                    fields = ev.get("fields") or {}
                    title = ev.get("title") or fields.get("title", "")
                    
                    rows.append((
                        eid, ts, ev.get("app", "unknown"), ev.get("env", "prod"),
                        ev.get("level", "INFO"), ev.get("trace_id"), ev.get("span_id"),
                        ev.get("parent_span_id"), ev.get("name", "event"), ev.get("message", ""),
                        ev.get("status"), ev.get("duration_ms"), title,
                        json.dumps(ev.get("tags", {}), ensure_ascii=False),
                        None, # fields_blob
                        json.dumps(ev.get("indexed_fields", {}), ensure_ascii=False),
                        False # synced_to_pg
                    ))
                
                conn.executemany("""
                    INSERT OR IGNORE INTO events 
                    (id, ts_ms, app, env, level, trace_id, span_id, parent_span_id, name, message, status, duration_ms, title, tags_json, fields_blob, indexed_fields_text, synced_to_pg)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, rows)
                conn.commit()
                return len(rows)
            finally:
                conn.close()

    def query(self, q: str, session_id: str,
              start_ms: Optional[int], end_ms: Optional[int],
              limit: int, offset: int) -> Dict[str, Any]:
        """查询数据（优先使用 PostgreSQL）"""
        if self._pg_available:
            try:
                conn = self._postgres_conn()
                cursor = conn.cursor(cursor_factory=DictCursor)
                where, params = ["1=1"], []
                if q:
                    where.append("(message ILIKE %s OR name ILIKE %s)")
                    params.extend([f"%{q}%", f"%{q}%"])
                if session_id:
                    where.append("id = %s"); params.append(session_id)
                if start_ms:
                    where.append("ts_ms >= %s"); params.append(start_ms)
                if end_ms:
                    where.append("ts_ms <= %s"); params.append(end_ms)
                
                where_sql = " AND ".join(where)
                cursor.execute(f"SELECT COUNT(*) FROM tracehub_events WHERE {where_sql}", params)
                total = cursor.fetchone()[0]
                
                cursor.execute(f"""
                    SELECT * FROM tracehub_events 
                    WHERE {where_sql} ORDER BY ts_ms DESC LIMIT %s OFFSET %s
                """, params + [limit, offset])
                
                items = []
                for r in cursor.fetchall():
                    items.append({
                        "id": r['id'], "ts_ms": r['ts_ms'], "app": r['app'], "env": r['env'],
                        "level": r['level'], "trace_id": r['trace_id'], "span_id": r['span_id'],
                        "name": r['name'], "message": r['message'], "status": r['status'],
                        "duration_ms": r['duration_ms'], "tags": self._safe_json_loads(r['tags_json']),
                        "fields": self._safe_json_loads(r['fields_json'])
                    })
                cursor.close(); conn.close()
                return {"total": total, "items": items}
            except Exception as e:
                print(f"[Query Error] PG failed: {e}")

        # Fallback to SQLite
        conn = self._sqlite_conn()
        # ... (简化版的 SQLite 查询逻辑)
        return {"total": 0, "items": []} # 实际应实现完整的 SQLite fallback

    def get_trace(self, trace_id: str) -> List[Dict[str, Any]]:
        """获取 Trace 详情 (PG 优先)"""
        if self._pg_available:
            try:
                conn = self._postgres_conn()
                cursor = conn.cursor(cursor_factory=DictCursor)
                cursor.execute("SELECT * FROM tracehub_events WHERE trace_id = %s ORDER BY ts_ms ASC", (trace_id,))
                rows = cursor.fetchall()
                events = []
                for r in rows:
                    events.append({
                        "id": r['id'], "ts_ms": r['ts_ms'], "app": r['app'], "name": r['name'],
                        "message": r['message'], "level": r['level'], "status": r['status'],
                        "span_id": r['span_id'], "parent_span_id": r['parent_span_id'],
                        "duration_ms": r['duration_ms'], "tags": self._safe_json_loads(r['tags_json']),
                        "fields": self._safe_json_loads(r['fields_json'])
                    })
                cursor.close(); conn.close()
                return events
            except Exception as e:
                print(f"[Trace Error] PG failed: {e}")
        return []

    def trace_timeline(self, trace_id: str) -> Dict[str, Any]:
        """获取 Trace 时间线 (基于 get_trace)"""
        events = self.get_trace(trace_id)
        if not events: return {"trace_id": trace_id, "spans": []}
        
        by_span = {}
        for ev in events:
            sid = ev.get("span_id")
            if not sid: continue
            if sid not in by_span:
                by_span[sid] = {
                    "span_id": sid, "parent_span_id": ev.get("parent_span_id"),
                    "name": ev.get("name"), "start_ms": ev["ts_ms"], "end_ms": ev["ts_ms"],
                    "duration_ms": ev.get("duration_ms") or 0, "status": ev.get("status")
                }
            else:
                by_span[sid]["end_ms"] = max(by_span[sid]["end_ms"], ev["ts_ms"])
        
        spans = sorted(by_span.values(), key=lambda x: x["start_ms"])
        return {"trace_id": trace_id, "spans": spans}

    def stats(self) -> Dict[str, Any]:
        """统计信息 (综合)"""
        res = {"total_events": 0, "db_size_bytes": 0}
        if self._pg_available:
            try:
                conn = self._postgres_conn()
                cur = conn.cursor()
                cur.execute("SELECT COUNT(*) FROM tracehub_events")
                res["total_events"] = cur.fetchone()[0]
                cur.close(); conn.close()
            except: pass
        res["db_size_bytes"] = Path(self.sqlite_path).stat().st_size if Path(self.sqlite_path).exists() else 0
        return res

    def _backup_worker(self):
        """后台同步任务"""
        while True:
            time.sleep(self._backup_interval)
            try:
                self._sync_to_postgres()
            except Exception as e:
                print(f"[Backup Error] {e}")

    def _sync_to_postgres(self):
        """将 SQLite 数据同步到 PG"""
        if not self._pg_available: return
        
        sl_conn = self._sqlite_conn()
        try:
            cur = sl_conn.cursor()
            cur.execute("SELECT * FROM events WHERE synced_to_pg = FALSE LIMIT 1000")
            rows = cur.fetchall()
            if not rows: return
            
            pg_rows = []
            for r in rows:
                # 转换格式适配 PG
                pg_rows.append((
                    r['id'], r['ts_ms'], r['app'], r['env'], r['level'],
                    r['trace_id'], r['span_id'], r['parent_span_id'], r['name'],
                    r['message'], r['status'], r['duration_ms'], r['tags_json'],
                    '{}', # fields_json (简单处理)
                    r['indexed_fields_text']
                ))
            
            pg_conn = self._postgres_conn()
            pg_cur = pg_conn.cursor()
            execute_values(pg_cur, """
                INSERT INTO tracehub_events (id, ts_ms, app, env, level, trace_id, span_id, parent_span_id, name, message, status, duration_ms, tags_json, fields_json, indexed_fields_text)
                VALUES %s ON CONFLICT (id, ts_ms) DO NOTHING
            """, pg_rows)
            pg_conn.commit()
            pg_cur.close(); pg_conn.close()
            
            cur.executemany("UPDATE events SET synced_to_pg = TRUE WHERE id = ?", [(r['id'],) for r in rows])
            sl_conn.commit()
            print(f"[Sync] {len(rows)} rows synced to PG")
        finally:
            sl_conn.close()

    def save_analysis(self, analysis: Dict[str, Any]) -> None:
        """保存分析结果"""
        with self._lock:
            conn = self._sqlite_conn()
            try:
                conn.execute("""
                    INSERT OR REPLACE INTO complaint_analysis 
                    (analysis_id, event_id, trace_id, customer_content, ai_reply, category, status, created_at_ms)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    analysis["analysis_id"], analysis.get("event_id"), analysis.get("trace_id"),
                    analysis.get("customer_content"), analysis.get("ai_reply"),
                    analysis["category"], analysis["status"], analysis["created_at_ms"]
                ))
                conn.commit()
            finally:
                conn.close()
            
            # 尝试即时同步到 PG
            if self._pg_available:
                try:
                    pg_conn = self._postgres_conn()
                    pg_cur = pg_conn.cursor()
                    pg_cur.execute("""
                        INSERT INTO tracehub_analysis (analysis_id, event_id, trace_id, customer_content, ai_reply, category, status, created_at_ms)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (analysis_id) DO NOTHING
                    """, (
                        analysis["analysis_id"], analysis.get("event_id"), analysis.get("trace_id"),
                        analysis.get("customer_content"), analysis.get("ai_reply"),
                        analysis["category"], analysis["status"], analysis["created_at_ms"]
                    ))
                    pg_conn.commit()
                    pg_cur.close(); pg_conn.close()
                except: pass

    # 其它兼容方法...
    def cleanup(self, keep_days: int = 30) -> int:
        return 0 # 暂时不实现 PG 清理

    # ==================== 数据中台统计方法 ====================

    def _time_where(self, start_ms=None, end_ms=None, prefix="") -> tuple:
        parts = []
        params = []
        p = f"{prefix}." if prefix else ""
        if start_ms:
            parts.append(f"{p}ts_ms >= ?")
            params.append(start_ms)
        if end_ms:
            parts.append(f"{p}ts_ms <= ?")
            params.append(end_ms)
        where = " AND ".join(parts) if parts else "1=1"
        return where, params

    def dashboard_stats(self, start_ms=None, end_ms=None) -> Dict[str, Any]:
        conn = self._sqlite_conn()
        try:
            where, params = self._time_where(start_ms, end_ms)
            cur = conn.cursor()
            cur.execute(f"SELECT COUNT(*) FROM events WHERE {where}", params)
            total_events = cur.fetchone()[0]

            cur.execute(f"SELECT COUNT(DISTINCT id) FROM events WHERE {where}", params)
            total_sessions = cur.fetchone()[0]

            cur.execute(f"SELECT COUNT(DISTINCT app) FROM events WHERE {where}", params)
            total_apps = cur.fetchone()[0]

            cur.execute(f"SELECT COUNT(*) FROM events WHERE {where} AND level IN ('ERROR','FATAL')", params)
            error_count = cur.fetchone()[0]

            error_rate = round(error_count / total_events * 100, 2) if total_events > 0 else 0

            cur.execute(f"SELECT MAX(ts_ms) FROM events WHERE {where}", params)
            newest = cur.fetchone()[0]

            cur.execute(f"SELECT MIN(ts_ms) FROM events WHERE {where}", params)
            oldest = cur.fetchone()[0]

            return {
                "total_events": total_events,
                "total_sessions": total_sessions,
                "total_apps": total_apps,
                "error_count": error_count,
                "error_rate": error_rate,
                "newest_ts_ms": newest,
                "oldest_ts_ms": oldest,
            }
        finally:
            conn.close()

    def aggregated_events(self, q="", session_id="", start_ms=None, end_ms=None, page=1, page_size=50) -> Dict[str, Any]:
        """按ID聚合事件，服务端分页（用于日志列表聚合视图）"""
        if self._pg_available:
            try:
                conn = self._postgres_conn()
                cursor = conn.cursor(cursor_factory=DictCursor)
                where, params = ["1=1"], []
                if q:
                    where.append("(app::text ILIKE %s OR id ILIKE %s)")
                    params.extend([f"%{q}%", f"%{q}%"])
                if session_id:
                    where.append("id = %s"); params.append(session_id)
                if start_ms:
                    where.append("ts_ms >= %s"); params.append(start_ms)
                if end_ms:
                    where.append("ts_ms <= %s"); params.append(end_ms)
                where_sql = " AND ".join(where)

                cursor.execute(
                    f"SELECT id, MAX(ts_ms) as latest_ts, MIN(ts_ms) as earliest_ts, COUNT(*) as cnt "
                    f"FROM tracehub_events WHERE {where_sql} GROUP BY id ORDER BY latest_ts DESC",
                    params
                )
                all_groups = cursor.fetchall()
                total = len(all_groups)
                start_idx = (page - 1) * page_size
                end_idx = start_idx + page_size
                page_groups = all_groups[start_idx:end_idx]

                result_items = []
                for g in page_groups:
                    gid = g["id"]
                    cursor.execute(
                        "SELECT id, ts_ms, app, env, level, trace_id, span_id, name, message, "
                        "status, duration_ms, tags_json, fields_json "
                        "FROM tracehub_events WHERE id = %s ORDER BY ts_ms ASC",
                        (gid,)
                    )
                    events = []
                    apps = set()
                    max_priority = -1
                    error_count = 0
                    warn_count = 0
                    for r in cursor.fetchall():
                        level = (r["level"] or "INFO").upper()
                        events.append({
                            "id": r["id"], "ts_ms": r["ts_ms"], "app": r["app"],
                            "name": r["name"], "message": r["message"], "level": level,
                            "trace_id": r["trace_id"], "span_id": r["span_id"],
                            "status": r["status"], "duration_ms": r["duration_ms"],
                            "tags": self._safe_json_loads(r["tags_json"]),
                            "fields": self._safe_json_loads(r["fields_json"])
                        })
                        if r["app"]:
                            apps.add(str(r["app"]))
                        if r["level"]:
                            lvl = r["level"].upper()
                            if lvl in ("ERROR", "FATAL"):
                                error_count += 1
                                max_priority = max(max_priority, 4)
                            elif lvl in ("WARN", "WARNING"):
                                warn_count += 1
                                max_priority = max(max_priority, 3)
                            else:
                                max_priority = max(max_priority, 2)
                    result_items.append({
                        "id": gid,
                        "latest_ts_ms": g["latest_ts"],
                        "earliest_ts_ms": g["earliest_ts"],
                        "event_count": g["cnt"],
                        "apps": list(apps),
                        "error_count": error_count,
                        "warn_count": warn_count,
                        "duration_ms": (g["latest_ts"] - g["earliest_ts"]) if g["latest_ts"] and g["earliest_ts"] else 0,
                        "events": events
                    })
                cursor.close(); conn.close()
                return {
                    "total": total, "page": page, "page_size": page_size,
                    "total_pages": (total + page_size - 1) // page_size if total > 0 else 1,
                    "items": result_items
                }
            except Exception as e:
                print(f"[Aggregated Error] PG failed: {e}")

        conn = self._sqlite_conn()
        try:
            where_parts, params = [], []
            if session_id:
                where_parts.append("id = ?"); params.append(session_id)
            if q:
                where_parts.append("(app LIKE ? OR id LIKE ?)")
                params.extend([f"%{q}%", f"%{q}%"])
            if start_ms:
                where_parts.append("ts_ms >= ?"); params.append(start_ms)
            if end_ms:
                where_parts.append("ts_ms <= ?"); params.append(end_ms)
            where = " AND ".join(where_parts) if where_parts else "1=1"

            cur = conn.cursor()
            cur.execute(
                f"SELECT id, MAX(ts_ms) as latest_ts, MIN(ts_ms) as earliest_ts, COUNT(*) as cnt "
                f"FROM events WHERE {where} GROUP BY id ORDER BY latest_ts DESC",
                params
            )
            all_rows = cur.fetchall()
            total = len(all_rows)
            start_idx = (page - 1) * page_size
            end_idx = start_idx + page_size
            page_rows = all_rows[start_idx:end_idx]

            result_items = []
            for r in page_rows:
                gid, latest_ts, earliest_ts, cnt = r[0], r[1], r[2], r[3]
                cur.execute(
                    "SELECT id, ts_ms, app, level, trace_id, name, message, status, "
                    "duration_ms, tags_json, indexed_fields_text "
                    "FROM events WHERE id = ? ORDER BY ts_ms ASC",
                    (gid,)
                )
                events = []
                apps = set()
                error_count = 0
                warn_count = 0
                for er in cur.fetchall():
                    level = (er[3] or "INFO").upper()
                    events.append({
                        "id": er[0], "ts_ms": er[1], "app": er[2], "level": level,
                        "trace_id": er[4], "name": er[5], "message": er[6],
                        "status": er[7], "duration_ms": er[8],
                        "tags": self._safe_json_loads(er[9]),
                        "fields": self._safe_json_loads(er[10])
                    })
                    if er[2]:
                        apps.add(str(er[2]))
                    if level in ("ERROR", "FATAL"):
                        error_count += 1
                    elif level in ("WARN", "WARNING"):
                        warn_count += 1

                result_items.append({
                    "id": gid,
                    "latest_ts_ms": latest_ts,
                    "earliest_ts_ms": earliest_ts,
                    "event_count": cnt,
                    "apps": list(apps),
                    "error_count": error_count,
                    "warn_count": warn_count,
                    "duration_ms": (latest_ts - earliest_ts) if latest_ts and earliest_ts else 0,
                    "events": events
                })
            return {
                "total": total, "page": page, "page_size": page_size,
                "total_pages": (total + page_size - 1) // page_size if total > 0 else 1,
                "items": result_items
            }
        finally:
            conn.close()

    def app_distribution(self, start_ms=None, end_ms=None) -> Dict[str, Any]:
        conn = self._sqlite_conn()
        try:
            where, params = self._time_where(start_ms, end_ms)
            cur = conn.cursor()
            cur.execute(
                f"SELECT app, COUNT(DISTINCT id) as cnt FROM events WHERE {where} GROUP BY app ORDER BY cnt DESC",
                params,
            )
            items = [{"app": r[0], "count": r[1]} for r in cur.fetchall()]
            return {"items": items}
        finally:
            conn.close()

    def level_distribution(self, start_ms=None, end_ms=None) -> Dict[str, Any]:
        conn = self._sqlite_conn()
        try:
            where, params = self._time_where(start_ms, end_ms)
            cur = conn.cursor()
            cur.execute(
                f"SELECT level, COUNT(*) as cnt FROM events WHERE {where} GROUP BY level ORDER BY cnt DESC",
                params,
            )
            items = [{"level": r[0], "count": r[1]} for r in cur.fetchall()]
            return {"items": items}
        finally:
            conn.close()

    def hourly_trend(self, start_ms=None, end_ms=None) -> Dict[str, Any]:
        conn = self._sqlite_conn()
        try:
            where, params = self._time_where(start_ms, end_ms)
            cur = conn.cursor()
            cur.execute(
                f"SELECT (ts_ms / 3600000) as hour_bucket, COUNT(*) as cnt "
                f"FROM events WHERE {where} GROUP BY hour_bucket ORDER BY hour_bucket",
                params,
            )
            items = [{"hour": r[0], "count": r[1]} for r in cur.fetchall()]
            return {"items": items}
        finally:
            conn.close()

    def session_list(self, q="", start_ms=None, end_ms=None, limit=100, offset=0) -> Dict[str, Any]:
        conn = self._sqlite_conn()
        try:
            where_parts = []
            params = []
            if start_ms:
                where_parts.append("ts_ms >= ?")
                params.append(start_ms)
            if end_ms:
                where_parts.append("ts_ms <= ?")
                params.append(end_ms)
            if q:
                where_parts.append("(id LIKE ? OR message LIKE ? OR name LIKE ?)")
                params.extend([f"%{q}%", f"%{q}%", f"%{q}%"])
            where = " AND ".join(where_parts) if where_parts else "1=1"

            cur = conn.cursor()
            cur.execute(
                f"SELECT COUNT(DISTINCT id) FROM events WHERE {where}",
                params,
            )
            total = cur.fetchone()[0]

            cur.execute(
                f"SELECT id, COUNT(*) as cnt, MAX(ts_ms) as latest_ts, "
                f"MIN(ts_ms) as earliest_ts, "
                f"GROUP_CONCAT(DISTINCT app) as apps "
                f"FROM events WHERE {where} "
                f"GROUP BY id ORDER BY latest_ts DESC LIMIT ? OFFSET ?",
                params + [limit, offset],
            )
            items = []
            for r in cur.fetchall():
                items.append({
                    "session_id": r[0],
                    "event_count": r[1],
                    "latest_ts_ms": r[2],
                    "earliest_ts_ms": r[3],
                    "apps": r[4],
                })
            return {"total": total, "items": items}
        finally:
            conn.close()

    def session_detail(self, session_id: str) -> Dict[str, Any]:
        conn = self._sqlite_conn()
        try:
            cur = conn.cursor()
            cur.execute(
                "SELECT id, ts_ms, app, env, level, trace_id, span_id, parent_span_id, "
                "name, message, status, duration_ms, tags_json, fields_blob, indexed_fields_text "
                "FROM events WHERE id = ? ORDER BY ts_ms ASC",
                (session_id,),
            )
            rows = cur.fetchall()
            if not rows:
                return {"session_id": session_id, "events": [], "nodes": []}

            events = []
            all_nodes = []
            workflow_title = ""
            for row in rows:
                fields = self._safe_json_loads(row[14]) if row[14] else {}
                events.append({
                    "id": row[0], "ts_ms": row[1], "app": row[2], "env": row[3],
                    "level": row[4], "trace_id": row[5], "span_id": row[6],
                    "parent_span_id": row[7], "name": row[8], "message": row[9],
                    "status": row[10], "duration_ms": row[11],
                    "tags": self._safe_json_loads(row[12]),
                    "fields": fields,
                })
                try:
                    msg = row[9]
                    if msg:
                        import json as _json
                        obj = _json.loads(msg)
                        if isinstance(obj, dict):
                            if obj.get("title") and not workflow_title:
                                workflow_title = obj["title"]
                            if obj.get("nodes"):
                                all_nodes.extend(obj["nodes"])
                except Exception:
                    pass

            return {
                "session_id": session_id,
                "event_count": len(events),
                "workflow_title": workflow_title,
                "node_count": len(all_nodes),
                "error_nodes": sum(1 for n in all_nodes if n.get("status") == "failed"),
                "latest_ts_ms": max(r[1] for r in rows),
                "earliest_ts_ms": min(r[1] for r in rows),
                "events": events,
                "nodes": all_nodes,
            }
        finally:
            conn.close()

    def grouped_events(self, q="", session_id="", start_ms=None, end_ms=None, cs_reason="", page=1, page_size=10) -> Dict[str, Any]:
        """按事件ID聚合查询，支持分页（用于客诉分析页面）—— 优化版"""
        CS_REVIEW_NUMS = {"225", "230", "231", "232", "234", "235", "239"}
        FRONTEND_NUMS = {"251", "252", "253", "254"}
        REJECTION_MAP = {
            "0-1": "回答正常", "3-1": "回复内容不当", "3-2": "问题处理不当",
            "9-1": "补充说明", "1-1": "AI回答正常（QA库）",
            "1-2": "AI回答轻微修改（QA库）", "1-3": "AI回答不相关（QA库）",
            "2-1": "游戏名词错误(术语库)",
        }

        conn = self._sqlite_conn()
        try:
            where_parts = []
            params = []
            if session_id:
                where_parts.append("id = ?")
                params.append(session_id)
            if q:
                where_parts.append("(app LIKE ? OR id LIKE ?)")
                params.extend([f"%{q}%", f"%{q}%"])
            if start_ms:
                where_parts.append("ts_ms >= ?")
                params.append(start_ms)
            if end_ms:
                where_parts.append("ts_ms <= ?")
                params.append(end_ms)
            where = " AND ".join(where_parts) if where_parts else "1=1"

            cur = conn.cursor()

            cur.execute(f"SELECT COUNT(DISTINCT id) FROM events WHERE {where}", params)
            total = cur.fetchone()[0]

            if total == 0:
                return {"total": 0, "page": page, "page_size": page_size, "total_pages": 0, "items": []}

            # 当有 cs_reason 筛选时，通过SQL快速筛选匹配的session_id再分页
            if cs_reason:
                like_pattern = '%"审核原因":"' + cs_reason + '"%'

                # 准确计数：只统计最早一个235匹配的session
                cur.execute(
                    f"SELECT COUNT(DISTINCT e.id) FROM events e WHERE e.name LIKE '%235%' AND e.message LIKE ? AND {where} "
                    f"AND NOT EXISTS (SELECT 1 FROM events e2 WHERE e2.id = e.id AND e2.name LIKE '%235%' AND e2.ts_ms < e.ts_ms)",
                    [like_pattern] + params
                )
                total = cur.fetchone()[0]

                if total == 0:
                    return {"total": 0, "page": page, "page_size": page_size, "total_pages": 0, "items": []}

                # 获取匹配的session ID（按最新时间排序）
                cur.execute(
                    f"SELECT DISTINCT e.id FROM events e WHERE e.name LIKE '%235%' AND e.message LIKE ? AND {where} "
                    f"AND NOT EXISTS (SELECT 1 FROM events e2 WHERE e2.id = e.id AND e2.name LIKE '%235%' AND e2.ts_ms < e.ts_ms)",
                    [like_pattern] + params
                )
                matched_set = set(r[0] for r in cur.fetchall())

                if not matched_set:
                    return {"total": 0, "page": page, "page_size": page_size, "total_pages": 0, "items": []}

                id_placeholders = ",".join("?" * len(matched_set))
                cur.execute(
                    f"SELECT id, MAX(ts_ms) FROM events WHERE id IN ({id_placeholders}) GROUP BY id ORDER BY MAX(ts_ms) DESC",
                    list(matched_set)
                )
                matched_list = [r[0] for r in cur.fetchall()]

                start_idx = (page - 1) * page_size
                end_idx = start_idx + page_size
                page_ids = matched_list[start_idx:end_idx]

                if not page_ids:
                    return {"total": total, "page": page, "page_size": page_size, "total_pages": (total + page_size - 1) // page_size, "items": []}

                placeholders = ",".join("?" * len(page_ids))
                cur.execute(
                    f"SELECT id, ts_ms, app, name, message FROM events WHERE id IN ({placeholders}) ORDER BY id, ts_ms ASC",
                    page_ids
                )
                sessions = {sid: {"apps": set(), "events": []} for sid in page_ids}
                for r in cur.fetchall():
                    sid = r[0]
                    sessions[sid]["apps"].add(str(r[2] or ""))
                    sessions[sid]["events"].append({"ts_ms": r[1], "name": r[3] or "", "message": r[4] or ""})

                # Build page_groups for these IDs
                p_placeholders = ",".join("?" * len(page_ids))
                cur.execute(
                    f"SELECT id, MAX(ts_ms), MIN(ts_ms), COUNT(*) FROM events WHERE id IN ({p_placeholders}) GROUP BY id",
                    page_ids
                )
                page_groups_filtered = {r[0]: {"latest_ts_ms": r[1], "earliest_ts_ms": r[2], "event_count": r[3]} for r in cur.fetchall()}

                result_items = _build_result_items(page_ids, sessions, page_groups_filtered, REJECTION_MAP)

                return {
                    "total": total,
                    "page": page,
                    "page_size": page_size,
                    "total_pages": (total + page_size - 1) // page_size,
                    "items": result_items
                }

            offset = (page - 1) * page_size
            cur.execute(
                f"SELECT id, MAX(ts_ms), MIN(ts_ms), COUNT(*) FROM events WHERE {where} "
                f"GROUP BY id ORDER BY MAX(ts_ms) DESC LIMIT ? OFFSET ?",
                params + [page_size, offset]
            )
            page_groups = {r[0]: {"latest_ts_ms": r[1], "earliest_ts_ms": r[2], "event_count": r[3]} for r in cur.fetchall()}

            ids = list(page_groups.keys())
            placeholders = ",".join("?" * len(ids))
            cur.execute(
                f"SELECT id, ts_ms, app, name, message FROM events WHERE id IN ({placeholders}) ORDER BY id, ts_ms ASC",
                ids
            )

            sessions = {sid: {"apps": set(), "events": []} for sid in ids}
            for r in cur.fetchall():
                sid = r[0]
                sessions[sid]["apps"].add(str(r[2] or ""))
                sessions[sid]["events"].append({"ts_ms": r[1], "name": r[3] or "", "message": r[4] or ""})

            result_items = _build_result_items(ids, sessions, page_groups, REJECTION_MAP)

            return {
                "total": total,
                "page": page,
                "page_size": page_size,
                "total_pages": (total + page_size - 1) // page_size,
                "items": result_items
            }
        finally:
            conn.close()

    def get_session_events(self, session_id: str) -> List[Dict[str, Any]]:
        """获取某个会话的完整事件列表（含message），供详情弹窗使用"""
        conn = self._sqlite_conn()
        try:
            cur = conn.cursor()
            cur.execute(
                "SELECT id, ts_ms, app, name, message FROM events WHERE id = ? ORDER BY ts_ms ASC",
                (session_id,)
            )
            events = []
            for r in cur.fetchall():
                events.append({
                    "id": r[0],
                    "ts_ms": r[1],
                    "app": r[2],
                    "name": r[3],
                    "message": r[4],
                })
            return events
        finally:
            conn.close()

    def get_knowledge_retrieval_details(self, session_id: str) -> List[Dict[str, Any]]:
        """获取某个会话中所有知识检索节点的详情（从flow_414中提取）"""
        events = self.get_session_events(session_id)
        knowledge_nodes = []

        for ev in events:
            # 只处理flow_414事件
            m = __import__("re").search(r"(\d{3})", ev.get("name", "") or "")
            if not m or m.group(1) != "414":
                continue

            msg = ev.get("message", "")
            if not msg:
                continue

            try:
                j = __import__("json").loads(msg)
                nodes = j.get("nodes", [])
                for node in nodes:
                    name = node.get("name", "")
                    # 模糊匹配：name包含"知识检索"
                    if "知识检索" in name:
                        outputs = node.get("outputs", {})
                        result = outputs.get("result", [])
                        # 提取每个结果的score和content
                        items = []
                        for r in result:
                            metadata = r.get("metadata", {})
                            score = metadata.get("score")
                            items.append({
                                "score": score if isinstance(score, (int, float)) else None,
                                "content": r.get("content", ""),
                                "title": r.get("title", ""),
                                "summary": r.get("summary", ""),
                            })

                        knowledge_nodes.append({
                            "node_name": name,
                            "node_id": node.get("node_id", ""),
                            "items": items,
                        })
            except Exception:
                pass

        return knowledge_nodes

    def get_terminology_details(self, session_id: str) -> List[Dict[str, Any]]:
        """获取某个会话中所有术语节点的详情（从flow_414中提取回复术语和邮件术语）"""
        events = self.get_session_events(session_id)
        terminology_nodes = []

        for ev in events:
            m = __import__("re").search(r"(\d{3})", ev.get("name", "") or "")
            if not m or m.group(1) != "414":
                continue

            msg = ev.get("message", "")
            if not msg:
                continue

            try:
                j = __import__("json").loads(msg)
                nodes = j.get("nodes", [])
                for node in nodes:
                    name = node.get("name", "")
                    if name.endswith("回复术语") or name.endswith("邮件术语"):
                        outputs = node.get("outputs", {})
                        body = outputs.get("body", "")
                        if body and isinstance(body, str):
                            pairs = []
                            for block in body.split("---"):
                                block = block.strip()
                                if not block:
                                    continue
                                lines = block.split("\n")
                                foreign = ""
                                chinese = ""
                                for line in lines:
                                    line = line.strip()
                                    if line.startswith("日文：") or line.startswith("英文：") or line.startswith("外文："):
                                        foreign = line.split("：", 1)[-1].strip() if "：" in line else line
                                    elif line.startswith("中文："):
                                        chinese = line.split("：", 1)[-1].strip() if "：" in line else line
                                if foreign or chinese:
                                    pairs.append({"foreign": foreign, "chinese": chinese})
                            if pairs:
                                terminology_nodes.append({
                                    "node_name": name,
                                    "pairs": pairs,
                                })
            except Exception:
                pass

        return terminology_nodes

    def dashboard_stats(self, start_ms: Optional[int] = None, end_ms: Optional[int] = None) -> Dict[str, Any]:
        if self._pg_available:
            try:
                conn = self._postgres_conn()
                cursor = conn.cursor(cursor_factory=DictCursor)
                where, params = ["1=1"], []
                if start_ms:
                    where.append("ts_ms >= %s"); params.append(start_ms)
                if end_ms:
                    where.append("ts_ms <= %s"); params.append(end_ms)
                where_sql = " AND ".join(where)

                cursor.execute(
                    f"SELECT COUNT(*) as total_events, COUNT(DISTINCT id) as session_count, "
                    f"COUNT(DISTINCT app) as app_count, MAX(ts_ms) as newest_ts_ms "
                    f"FROM tracehub_events WHERE {where_sql}", params
                )
                overview = cursor.fetchone()

                cursor.execute(
                    f"SELECT COALESCE(app::text, 'unknown') as app_name, COUNT(DISTINCT id) as cnt "
                f"FROM tracehub_events WHERE {where_sql} GROUP BY app_name ORDER BY cnt DESC",
                    params
                )
                app_dist = [{"app": r["app_name"], "count": r["cnt"]} for r in cursor.fetchall()]

                cursor.execute(
                    f"SELECT COALESCE(UPPER(level), 'INFO') as level_name, COUNT(*) as cnt "
                    f"FROM tracehub_events WHERE {where_sql} GROUP BY level_name ORDER BY cnt DESC",
                    params
                )
                level_dist = [{"level": r["level_name"], "count": r["cnt"]} for r in cursor.fetchall()]

                cursor.execute(
                    f"SELECT EXTRACT(HOUR FROM to_timestamp(ts_ms/1000.0))::int as hour_slot, COUNT(*) as cnt "
                    f"FROM tracehub_events WHERE {where_sql} GROUP BY hour_slot ORDER BY hour_slot",
                    params
                )
                hour_counts = {int(r["hour_slot"]): r["cnt"] for r in cursor.fetchall()}
                timeline = [{"hour": h, "count": hour_counts.get(h, 0)} for h in range(24)]

                cursor.execute(
                    f"SELECT to_char(to_timestamp(ts_ms/1000.0), 'YYYY-MM-DD') as date_str, COUNT(*) as cnt "
                    f"FROM tracehub_events WHERE {where_sql} GROUP BY date_str ORDER BY date_str",
                    params
                )
                daily_timeline = [{"date": r["date_str"], "count": r["cnt"]} for r in cursor.fetchall()]

                cursor.close(); conn.close()

                error_levels = ("ERROR", "FATAL")
                error_count = sum(d["count"] for d in level_dist if d["level"] in error_levels)

                return {
                    "total_events": overview["total_events"] if overview else 0,
                    "session_count": overview["session_count"] if overview else 0,
                    "app_count": overview["app_count"] if overview else 0,
                    "newest_ts_ms": overview["newest_ts_ms"] if overview else 0,
                    "error_count": error_count,
                    "app_distribution": app_dist,
                    "level_distribution": level_dist,
                    "timeline": timeline,
                    "daily_timeline": daily_timeline,
                }
            except Exception as e:
                print(f"[Dashboard Stats Error] PG failed: {e}")

        conn = self._sqlite_conn()
        try:
            where_parts, params = [], []
            if start_ms:
                where_parts.append("ts_ms >= ?"); params.append(start_ms)
            if end_ms:
                where_parts.append("ts_ms <= ?"); params.append(end_ms)
            where_clause = " AND ".join(where_parts) if where_parts else "1=1"

            cur = conn.cursor()
            cur.execute(
                f"SELECT COUNT(*) as total_events, COUNT(DISTINCT id) as session_count, "
                f"COUNT(DISTINCT app) as app_count, MAX(ts_ms) as newest_ts_ms "
                f"FROM events WHERE {where_clause}", params
            )
            ov = cur.fetchone()

            cur.execute(
                f"SELECT COALESCE(app, 'unknown'), COUNT(DISTINCT id) FROM events WHERE {where_clause} GROUP BY app ORDER BY COUNT(DISTINCT id) DESC",
                params
            )
            app_dist = [{"app": (r[0] or "unknown"), "count": r[1]} for r in cur.fetchall()]

            cur.execute(
                f"SELECT COALESCE(UPPER(level), 'INFO'), COUNT(*) FROM events WHERE {where_clause} GROUP BY UPPER(level) ORDER BY COUNT(*) DESC",
                params
            )
            level_dist = [{"level": (r[0] or "INFO"), "count": r[1]} for r in cur.fetchall()]

            cur.execute(
                f"SELECT (ts_ms / 3600000) %% 24, COUNT(*) FROM events WHERE {where_clause} GROUP BY 1 ORDER BY 1",
                params
            )
            hour_counts = {int(r[0]): r[1] for r in cur.fetchall()}
            timeline = [{"hour": h, "count": hour_counts.get(h, 0)} for h in range(24)]

            cur.execute(
                f"SELECT date(ts_ms/1000.0, 'unixepoch'), COUNT(*) FROM events WHERE {where_clause} GROUP BY 1 ORDER BY 1",
                params
            )
            daily_timeline = [{"date": r[0], "count": r[1]} for r in cur.fetchall()]

            error_levels = ("ERROR", "FATAL")
            error_count = sum(d["count"] for d in level_dist if d["level"] in error_levels)

            return {
                "total_events": ov[0] if ov else 0,
                "session_count": ov[1] if ov else 0,
                "app_count": ov[2] if ov else 0,
                "newest_ts_ms": ov[3] if ov else 0,
                "error_count": error_count,
                "app_distribution": app_dist,
                "level_distribution": level_dist,
                "timeline": timeline,
                "daily_timeline": daily_timeline,
            }
        finally:
            conn.close()

    def dashboard_node_stats(self, start_ms: Optional[int] = None,
                            end_ms: Optional[int] = None) -> Dict[str, Any]:

        result = {"node_status": [], "total_nodes": 0}

        if self._pg_available:
            try:
                conn = self._postgres_conn()
                cursor = conn.cursor(cursor_factory=DictCursor)
                where, params = ["1=1"], []
                if start_ms:
                    where.append("ts_ms >= %s"); params.append(start_ms)
                if end_ms:
                    where.append("ts_ms <= %s"); params.append(end_ms)
                where_sql = " AND ".join(where)

                cursor.execute(
                    f"WITH filtered AS ("
                    f"  SELECT safe_jsonb(message) as jmsg FROM tracehub_events "
                    f"  WHERE {where_sql} AND message LIKE '{{%' AND message LIKE '%\"nodes\"%' "
                    f"), valid AS ("
                    f"  SELECT jmsg FROM filtered WHERE jmsg IS NOT NULL "
                    f"  AND jmsg ? 'nodes' AND jsonb_typeof(jmsg->'nodes') = 'array' "
                    f") "
                    f"SELECT COALESCE(node->>'status', 'unknown'), COUNT(*) "
                    f"FROM valid, jsonb_array_elements(jmsg->'nodes') as node "
                    f"GROUP BY 1",
                    params
                )
                node_status = [{"status": r[0], "count": r[1]} for r in cursor.fetchall()]
                total_nodes = sum(d["count"] for d in node_status)

                cursor.close(); conn.close()
                return {"node_status": node_status, "total_nodes": total_nodes}
            except Exception as e:
                print(f"[Node Stats Error] PG failed: {e}")

        conn = self._sqlite_conn()
        try:
            where_parts, params = [], []
            if start_ms:
                where_parts.append("ts_ms >= ?"); params.append(start_ms)
            if end_ms:
                where_parts.append("ts_ms <= ?"); params.append(end_ms)
            where_clause = " AND ".join(where_parts) if where_parts else "1=1"

            cur = conn.cursor()
            cur.execute(
                f"SELECT message FROM events WHERE {where_clause} "
                f"AND message IS NOT NULL AND message != '' "
                f"AND message LIKE '{{%' AND message LIKE '%\"nodes\"%'",
                params
            )
            node_status_counts = {}
            for r in cur.fetchall():
                wf = self._try_parse_workflow(r[0])
                if wf and wf.get("nodes"):
                    for node in wf["nodes"]:
                        st = node.get("status", "unknown")
                        node_status_counts[st] = node_status_counts.get(st, 0) + 1
            node_status = [{"status": k, "count": v} for k, v in node_status_counts.items()]
            total_nodes = sum(d["count"] for d in node_status)
            return {"node_status": node_status, "total_nodes": total_nodes}
        finally:
            conn.close()

    def ai_pass_rate_stats(self, start_ms: Optional[int] = None, end_ms: Optional[int] = None) -> Dict[str, Any]:
        """AI建议通过率统计：仅统计"已发送"客诉，客服修改原因+审核意见双条件判定，每条客诉计入唯一分类"""
        import re as _re
        REJECTION_REASON_MAP = {
            "0-1": "回答正常", "3-1": "回复内容不当", "3-2": "问题处理不当",
            "9-1": "补充说明", "1-1": "AI回答正常（QA库）",
            "1-2": "AI回答轻微修改（QA库）", "1-3": "AI回答不相关（QA库）",
            "2-1": "游戏名词错误(术语库)",
        }
        CS_REVIEW_NUMS = {"225", "230", "231", "232", "234", "235", "239"}
        FRONTEND_NUMS = {"251", "252", "253", "254"}
        REVIEWER_NUMS = {"241", "255", "256", "257", "258", "259"}
        SENT_CHECK_NUMS = {"310", "241"}
        ALL_NUMS = CS_REVIEW_NUMS | FRONTEND_NUMS | REVIEWER_NUMS | SENT_CHECK_NUMS
        ALL_NAMES = [f"flow_{n}" for n in ALL_NUMS]

        conn = self._sqlite_conn()
        try:
            where_parts = [f"name IN ({','.join('?' * len(ALL_NAMES))})"]
            params = list(ALL_NAMES)
            if start_ms:
                where_parts.append("ts_ms >= ?")
                params.append(start_ms)
            if end_ms:
                where_parts.append("ts_ms <= ?")
                params.append(end_ms)
            where_sql = " AND ".join(where_parts)
            cur = conn.cursor()
            cur.execute(
                f"SELECT id, name, message FROM events WHERE {where_sql} ORDER BY id, ts_ms ASC",
                params
            )
            sessions: Dict[str, list] = {}
            for row in cur.fetchall():
                sid = row[0]
                if sid not in sessions:
                    sessions[sid] = []
                sessions[sid].append((row[1], row[2] or ""))

            pass_count = 0
            reason_counts: Dict[str, int] = {}
            sent_count = 0

            for _sid, events in sessions.items():
                # 检查是否已发送：flow_310 状态=成功 或 存在 flow_241
                sent = False
                for ev_name, ev_msg in events:
                    num_str = ""
                    m = _re.search(r'(\d{3})', ev_name or "")
                    if m:
                        num_str = m.group(1)
                    if num_str == "310":
                        kv = self._parse_kv_message(ev_msg)
                        if kv.get("状态") == "成功":
                            sent = True
                            break
                    if num_str == "241":
                        sent = True
                        break
                if not sent:
                    continue
                sent_count += 1

                # 第一遍：从主数据源提取
                cs_reason = None
                reviewer_reason = None
                for ev_name, ev_msg in events:
                    num_str = ""
                    m = _re.search(r'(\d{3})', ev_name or "")
                    if m:
                        num_str = m.group(1)
                    kv = self._parse_kv_message(ev_msg)

                    if cs_reason is None and num_str in CS_REVIEW_NUMS:
                        r = kv.get("原因小类") or kv.get("原因") or kv.get("打回原因") or ""
                        if r and r != "-":
                            cs_reason = REJECTION_REASON_MAP.get(r, r)

                    if reviewer_reason is None and num_str in REVIEWER_NUMS:
                        r = kv.get("原因小类") or kv.get("打回原因") or kv.get("原因") or ""
                        if r and r != "-":
                            reviewer_reason = REJECTION_REASON_MAP.get(r, r)

                # 第二遍：主数据源无结果时，用前端提交事件 fallback
                for ev_name, ev_msg in events:
                    num_str = ""
                    m = _re.search(r'(\d{3})', ev_name or "")
                    if m:
                        num_str = m.group(1)
                    if num_str not in FRONTEND_NUMS:
                        continue
                    kv = self._parse_kv_message(ev_msg)

                    if cs_reason is None:
                        r = kv.get("原因小类") or kv.get("原因") or kv.get("打回原因") or ""
                        if r and r != "-":
                            cs_reason = REJECTION_REASON_MAP.get(r, r)

                    if reviewer_reason is None:
                        r = kv.get("原因小类") or kv.get("打回原因") or kv.get("原因") or ""
                        if r and r != "-":
                            reviewer_reason = REJECTION_REASON_MAP.get(r, r)

                # 分类：规则归类（每条客诉仅计一次）
                cs_normal = cs_reason and "AI回答正常" in cs_reason
                cs_irrelevant = cs_reason and "AI回答不相关" in cs_reason

                category = None
                if cs_reason == "补充说明" or reviewer_reason == "补充说明":
                    category = "知识库补充"
                elif cs_normal and reviewer_reason == "回答正常":
                    category = "AI建议通过"
                elif cs_irrelevant and reviewer_reason == "回答正常":
                    category = "知识库补充"
                elif cs_normal and reviewer_reason == "回复内容不当":
                    category = "术语/翻译问题"
                elif cs_irrelevant and reviewer_reason == "回复内容不当":
                    category = "术语/翻译问题"
                elif cs_normal and reviewer_reason != "回答正常":
                    category = "客服专业度"

                if category:
                    reason_counts[category] = reason_counts.get(category, 0) + 1
                    if category == "AI建议通过":
                        pass_count += 1
                else:
                    reason_counts["其他"] = reason_counts.get("其他", 0) + 1

            reason_dist = [{"reason": k, "count": v} for k, v in
                           sorted(reason_counts.items(), key=lambda x: -x[1])]

            return {
                "pass_count": pass_count,
                "total_sessions": sent_count,
                "reason_distribution": reason_dist,
            }
        finally:
            conn.close()

    def export_analysis(self, q="", session_id="", start_ms=None, end_ms=None) -> bytes:
        import openpyxl
        from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
        import io as _io

        APP_MAP = {
            "10": "欧美-蜗牛", "20": "日本-蜗牛", "21": "欧美-最强蜗牛",
            "30": "港澳台-最强蜗牛", "31": "越南-小樱", "32": "港澳台-小樱",
            "33": "东南亚-仙剑(英文)", "34": "东南亚-仙剑(简体中文)", "35": "东南亚-仙剑(泰语)",
            "36": "越南-最强蜗牛", "38": "东南亚-最强蜗牛", "42": "日本-肥鹅",
            "51": "日本-小樱", "200": "泰国-仙剑", "201": "欧美-仙剑",
            "202": "印尼-最强蜗牛", "203": "越南-最强蜗牛", "204": "泰国-最强蜗牛",
            "205": "欧美-仙剑", "206": "中国台湾-小樱", "207": "东南亚(英文)-最强蜗牛",
            "208": "东南亚(中文)-最强蜗牛", "209": "中国台湾-最强蜗牛",
            "210": "中国大陆-仙剑", "211": "越南-小樱",
        }

        REJECTION_REASON_MAP = {
            "0-1": "回答正常", "3-1": "回复内容不当", "3-2": "问题处理不当",
            "9-1": "补充说明", "1-1": "AI回答正常（QA库）",
            "1-2": "AI回答轻微修改（QA库）", "1-3": "AI回答不相关（QA库）",
            "2-1": "游戏名词错误(术语库)",
        }

        CS_REVIEW_NUMS = {"225", "230", "231", "232", "234", "235", "239"}
        FRONTEND_NUMS = {"251", "252", "253", "254"}
        REVIEWER_NUMS = {"241", "255", "256", "257", "258", "259"}
        CONTENT_NUMS = {"414", "235", "241", "243"}
        ALL_NUMS = CONTENT_NUMS | CS_REVIEW_NUMS | FRONTEND_NUMS | REVIEWER_NUMS
        ALL_NAMES = [f"flow_{n}" for n in ALL_NUMS]

        conn = self._sqlite_conn()
        try:
            where_parts = []
            params = []
            if session_id:
                where_parts.append("id = ?")
                params.append(session_id)
            if q:
                where_parts.append("(app LIKE ? OR id LIKE ?)")
                params.extend([f"%{q}%", f"%{q}%"])
            if start_ms:
                where_parts.append("ts_ms >= ?")
                params.append(start_ms)
            if end_ms:
                where_parts.append("ts_ms <= ?")
                params.append(end_ms)
            where = " AND ".join(where_parts) if where_parts else "1=1"

            cur = conn.cursor()
            cur.execute(
                f"SELECT id, MIN(ts_ms) FROM events WHERE {where} GROUP BY id ORDER BY MIN(ts_ms) DESC",
                params
            )
            session_ids = []
            earliest_map = {}
            for r in cur.fetchall():
                session_ids.append(r[0])
                earliest_map[r[0]] = r[1]

            if not session_ids:
                return self._make_empty_export_excel()

            id_placeholders = ",".join("?" * len(session_ids))
            name_placeholders = ",".join("?" * len(ALL_NAMES))
            cur.execute(
                f"SELECT id, ts_ms, app, name, message FROM events "
                f"WHERE name IN ({name_placeholders}) AND id IN ({id_placeholders}) "
                f"ORDER BY id, ts_ms ASC",
                ALL_NAMES + session_ids
            )

            sessions = {}
            for r in cur.fetchall():
                sid = r[0]
                if sid not in sessions:
                    sessions[sid] = {"apps": set(), "events": []}
                sessions[sid]["apps"].add(str(r[2] or ""))
                sessions[sid]["events"].append({
                    "name": r[3] or "", "message": r[4] or ""
                })

            headers = [
                "事件ID", "最早时间", "游戏名称", "用户问题原文",
                "AI的建议", "AI回复存在问题", "客服修改后的内容", "审核提交的内容",
                "客服修改原因", "审核意见", "知识库score", "问题分类"
            ]

            wb = openpyxl.Workbook()
            ws = wb.active
            ws.title = "客诉分析报告"

            header_font = Font(name="微软雅黑", bold=True, size=11, color="FFFFFF")
            header_fill = PatternFill(start_color="4472C4", end_color="4472C4", fill_type="solid")
            header_align = Alignment(horizontal="center", vertical="center", wrap_text=True)
            cell_align = Alignment(vertical="top", wrap_text=True)
            thin_border = Border(
                left=Side(style="thin"), right=Side(style="thin"),
                top=Side(style="thin"), bottom=Side(style="thin")
            )

            for ci, h in enumerate(headers, 1):
                cell = ws.cell(row=1, column=ci, value=h)
                cell.font = header_font
                cell.fill = header_fill
                cell.alignment = header_align
                cell.border = thin_border

            col_widths = [40, 20, 18, 50, 50, 50, 50, 50, 22, 22, 15, 18]
            for ci, w in enumerate(col_widths, 1):
                ws.column_dimensions[openpyxl.utils.get_column_letter(ci)].width = w

            from datetime import datetime as _dt

            row_idx = 2
            for sid in session_ids:
                data = sessions.get(sid, {"events": [], "apps": set()})
                events = data["events"]
                app_str = ", ".join(
                    APP_MAP.get(a, a) for a in sorted(data["apps"]) if a
                ) or "-"

                earliest_ts = earliest_map.get(sid)
                time_str = _dt.fromtimestamp(earliest_ts / 1000).strftime("%Y-%m-%d %H:%M:%S") if earliest_ts else "-"

                user_question = _extract_414_content(events)
                ai_suggestion = _extract_414_ai_suggestion(events)
                cs_modified = _extract_235_cs_submit(events)
                ai_problem = _extract_243_content(events)
                review_submit = _extract_241_content(events)

                # 提取知识库最高score
                knowledge_max_score = _extract_knowledge_max_score(events)

                # 客服修改原因：从 flow_235 提取 "审核原因"
                cs_reason_label = _extract_235_audit_reason(events, REJECTION_REASON_MAP)

                # 审核意见：从 flow_241 提取 "审核原因"
                reviewer_label = _extract_241_audit_reason(events, REJECTION_REASON_MAP)

                # 问题分类（新逻辑）
                category = _classify_export_v2(cs_reason_label, reviewer_label, knowledge_max_score)

                # score格式化
                score_str = f"{knowledge_max_score:.4f}" if knowledge_max_score is not None else "-"

                row_values = [
                    sid, time_str, app_str, user_question,
                    ai_suggestion, ai_problem, cs_modified, review_submit,
                    cs_reason_label, reviewer_label, score_str, category
                ]
                for ci, val in enumerate(row_values, 1):
                    cell = ws.cell(row=row_idx, column=ci, value=val)
                    cell.alignment = cell_align
                    cell.border = thin_border
                row_idx += 1

            ws.auto_filter.ref = f"A1:{openpyxl.utils.get_column_letter(len(headers))}{row_idx - 1}"
            ws.freeze_panes = "A2"

            output = _io.BytesIO()
            wb.save(output)
            output.seek(0)
            return output.getvalue()
        finally:
            conn.close()

    @staticmethod
    def _make_empty_export_excel() -> bytes:
        import openpyxl
        import io as _io
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "客诉分析报告"
        ws.cell(row=1, column=1, value="无匹配数据")
        output = _io.BytesIO()
        wb.save(output)
        output.seek(0)
        return output.getvalue()

    @staticmethod
    def _parse_kv_message(msg: str) -> Dict[str, str]:
        import re as _re2
        if not msg:
            return {}
        try:
            j = json.loads(msg)
            if isinstance(j, dict):
                if "message" in j:
                    return DualLogStorage._parse_kv_string(str(j["message"]))
                return {str(k): str(v) for k, v in j.items()}
        except (json.JSONDecodeError, TypeError, ValueError):
            pass
        return DualLogStorage._parse_kv_string(str(msg))

    @staticmethod
    def _parse_kv_string(text: str) -> Dict[str, str]:
        import re as _re3
        s = str(text or "")
        m = _re3.search(r'\(([^()]*)\)$', s)
        if m:
            return DualLogStorage._parse_kv_string(m.group(1))
        result = {}
        for part in s.split(","):
            p = part.strip()
            if "=" in p:
                k, v = p.split("=", 1)
                result[k.strip()] = v.strip()
        return result

    @staticmethod
    def _try_parse_workflow(message) -> Optional[Dict[str, Any]]:
        import json as _json
        if not message:
            return None
        try:
            obj = _json.loads(message) if isinstance(message, str) else message
            if isinstance(obj, dict) and (obj.get("title") or obj.get("nodes")):
                return obj
        except Exception:
            pass
        return None


def _build_result_items(ids, sessions, page_groups, REJECTION_MAP):
    result_items = []
    for sid in ids:
        data = sessions[sid]
        events = data["events"]

        has_sent = False
        cs_label, cs_msg = "", ""
        reviewer_label, reviewer_msg = "", ""

        for ev in events:
            name = ev["name"]
            msg = ev["message"]
            num = _extract_flow_num(name)

            if (num == "310" and "状态=成功" in msg) or num == "241":
                has_sent = True

            if not cs_label and num == "235":
                try:
                    kv = json.loads(msg)
                    code = kv.get("审核原因", "")
                    if code:
                        cs_label = REJECTION_MAP.get(code, code)
                        cs_msg = msg
                except:
                    pass

            if not reviewer_label and num == "241":
                try:
                    kv = json.loads(msg)
                    code = kv.get("审核原因", "")
                    if code:
                        reviewer_label = REJECTION_MAP.get(code, code)
                        reviewer_msg = msg
                except:
                    pass

        stripped_events = [{"ts_ms": e["ts_ms"], "name": e["name"]} for e in events]
        knowledge_max_score = _extract_knowledge_max_score(events)
        has_terminology = _extract_terminology_has(events)

        result_items.append({
            "id": sid,
            "latest_ts_ms": page_groups[sid]["latest_ts_ms"],
            "earliest_ts_ms": page_groups[sid]["earliest_ts_ms"],
            "event_count": page_groups[sid]["event_count"],
            "apps": list(data["apps"]),
            "has_sent": has_sent,
            "rejection_info": {"label": cs_label, "message": cs_msg} if cs_label else None,
            "reviewer_opinion": {"label": reviewer_label, "message": reviewer_msg} if reviewer_label else None,
            "knowledge_max_score": knowledge_max_score,
            "has_terminology": has_terminology,
            "events": stripped_events,
        })

    return result_items


def _extract_flow_num(name: str) -> str:
    m = __import__("re").search(r"(\d{3})", name or "")
    return m.group(1) if m else ""


def _first_of(kv: dict, keys: list) -> str:
    for k in keys:
        v = kv.get(k, "")
        if v and v != "-":
            return v
    return ""


def _extract_414_content(events: list) -> str:
    """从 flow_414 提取用户问题原文"""
    for ev in events:
        m = __import__("re").search(r"(\d{3})", ev.get("name", "") or "")
        if not m or m.group(1) != "414":
            continue
        msg = ev.get("message", "")
        if not msg:
            continue
        try:
            j = __import__("json").loads(msg)
            nodes = j.get("nodes", [])
            if nodes:
                inp = nodes[0].get("inputs", {}).get("input", "")
                if inp:
                    return inp.strip()
        except Exception:
            pass
    return ""


def _extract_414_ai_suggestion(events: list) -> str:
    """从 flow_414 提取 AI建议：查找 name 以 回复-日翻中 或 回复-英翻中 结尾的节点的 outputs.text"""
    for ev in events:
        m = __import__("re").search(r"(\d{3})", ev.get("name", "") or "")
        if not m or m.group(1) != "414":
            continue
        msg = ev.get("message", "")
        if not msg:
            continue
        try:
            j = __import__("json").loads(msg)
            nodes = j.get("nodes", [])
            for node in nodes:
                name = node.get("name", "")
                # 模糊匹配：name 以 回复-日翻中 或 回复-英翻中 结尾
                if name.endswith("回复-日翻中") or name.endswith("回复-英翻中"):
                    outputs = node.get("outputs", {})
                    text = outputs.get("text", "")
                    if text and isinstance(text, str):
                        return text.strip()
        except Exception:
            pass
    return ""


def _extract_235_cs_submit(events: list) -> str:
    """从 flow_235 提取 客服提交中文"""
    for ev in events:
        m = __import__("re").search(r"(\d{3})", ev.get("name", "") or "")
        if not m or m.group(1) != "235":
            continue
        msg = ev.get("message", "")
        if not msg:
            continue
        try:
            j = __import__("json").loads(msg)
            text = (j.get("客服提交中文") or "").strip()
            if text:
                return text
        except Exception:
            pass
    return ""


def _extract_241_content(events: list) -> str:
    """从 flow_241 提取审核发送给用户的最终回复内容"""
    text = ""
    for ev in events:
        m = __import__("re").search(r"(\d{3})", ev.get("name", "") or "")
        if not m or m.group(1) != "241":
            continue
        msg = ev.get("message", "")
        if not msg:
            continue
        try:
            j = __import__("json").loads(msg)
            t = (j.get("客服提交中文") or "").strip()
            if t:
                text = t
        except Exception:
            pass
    return text


def _extract_243_content(events: list) -> str:
    """从 flow_243 提取 analysis_preview 内容（AI回复存在问题分析）"""
    text = ""
    for ev in events:
        m = __import__("re").search(r"(\d{3})", ev.get("name", "") or "")
        if not m or m.group(1) != "243":
            continue
        msg = ev.get("message", "")
        if not msg:
            continue
        try:
            j = __import__("json").loads(msg)
            ap = j.get("analysis_preview", "")
            if ap and isinstance(ap, str):
                text = ap.strip()
                break
        except Exception:
            pass
    return text


def _extract_knowledge_max_score(events: list) -> Optional[float]:
    """从 flow_414 事件的知识检索节点中提取最高score
    
    查找所有name包含"知识检索"的节点，从每个结果的metadata.score中提取分数，返回最大值
    """
    max_score = None
    for ev in events:
        # 只处理flow_414事件
        m = __import__("re").search(r"(\d{3})", ev.get("name", "") or "")
        if not m or m.group(1) != "414":
            continue
        msg = ev.get("message", "")
        if not msg:
            continue
        try:
            j = __import__("json").loads(msg)
            nodes = j.get("nodes", [])
            for node in nodes:
                name = node.get("name", "")
                # 模糊匹配：name包含"知识检索"
                if "知识检索" in name:
                    outputs = node.get("outputs", {})
                    result = outputs.get("result", [])
                    for r in result:
                        metadata = r.get("metadata", {})
                        score = metadata.get("score")
                        if isinstance(score, (int, float)):
                            if max_score is None or score > max_score:
                                max_score = score
        except Exception:
            pass
    return max_score


def _extract_terminology_has(events: list) -> bool:
    """检查 flow_414 中是否有回复术语或邮件术语节点"""
    for ev in events:
        m = __import__("re").search(r"(\d{3})", ev.get("name", "") or "")
        if not m or m.group(1) != "414":
            continue
        msg = ev.get("message", "")
        if not msg:
            continue
        try:
            j = __import__("json").loads(msg)
            nodes = j.get("nodes", [])
            for node in nodes:
                name = node.get("name", "")
                if name.endswith("回复术语") or name.endswith("邮件术语"):
                    outputs = node.get("outputs", {})
                    body = outputs.get("body", "")
                    if body and isinstance(body, str) and body.strip():
                        return True
        except Exception:
            pass
    return False


def _extract_reason(events, event_num_set, preferred_keys):
    for ev in events:
        m = __import__("re").search(r"(\d{3})", ev.get("name", "") or "")
        if not m or m.group(1) not in event_num_set:
            continue
        msg = ev.get("message", "")
        if not msg:
            continue
        kv = {}
        try:
            j = __import__("json").loads(msg)
            if isinstance(j, dict):
                if "message" in j:
                    inner = str(j["message"])
                    pm = __import__("re").search(r"\(([^()]*)\)$", inner)
                    if pm:
                        inner = pm.group(1)
                    for part in inner.split(","):
                        if "=" in part:
                            k, v = part.split("=", 1)
                            kv[k.strip()] = v.strip()
                else:
                    kv = {str(k): str(v) for k, v in j.items()}
        except Exception:
            pass
        for key in preferred_keys:
            v = kv.get(key, "")
            if v and v != "-":
                return v
    return ""


def _extract_review_info(events, cs_set, frontend_set, reviewer_set, reason_map):
    cs_code = _extract_reason(events, cs_set, ["原因小类", "原因", "打回原因"])
    if not cs_code:
        cs_code = _extract_reason(events, frontend_set, ["原因小类", "原因", "打回原因"])

    reviewer_code = _extract_reason(events, reviewer_set, ["原因小类", "打回原因", "原因"])
    if not reviewer_code:
        reviewer_code = _extract_reason(events, frontend_set, ["原因小类", "打回原因", "原因"])

    cs_label = reason_map.get(cs_code, cs_code) if cs_code else ""
    reviewer_label = reason_map.get(reviewer_code, reviewer_code) if reviewer_code else ""
    return cs_label, reviewer_label


def _extract_235_audit_reason(events: list, reason_map: dict) -> str:
    """从 flow_235 提取 审核原因"""
    for ev in events:
        m = __import__("re").search(r"(\d{3})", ev.get("name", "") or "")
        if not m or m.group(1) != "235":
            continue
        msg = ev.get("message", "")
        if not msg:
            continue
        try:
            j = __import__("json").loads(msg)
            reason = j.get("审核原因", "")
            if reason:
                return reason_map.get(reason, reason)
        except Exception:
            pass
    return ""


def _extract_241_audit_reason(events: list, reason_map: dict) -> str:
    """从 flow_241 提取 审核原因"""
    for ev in events:
        m = __import__("re").search(r"(\d{3})", ev.get("name", "") or "")
        if not m or m.group(1) != "241":
            continue
        msg = ev.get("message", "")
        if not msg:
            continue
        try:
            j = __import__("json").loads(msg)
            reason = j.get("审核原因", "")
            if reason:
                return reason_map.get(reason, reason)
        except Exception:
            pass
    return ""


def _classify_export(cs_reason: str, reviewer_reason: str) -> str:
    cs_normal = cs_reason and "AI回答正常" in cs_reason
    cs_irrelevant = cs_reason and "AI回答不相关" in cs_reason

    if cs_reason == "补充说明" or reviewer_reason == "补充说明":
        return "知识库补充"
    if cs_normal and reviewer_reason == "回答正常":
        return "AI建议通过"
    if cs_irrelevant and reviewer_reason == "回答正常":
        return "知识库补充"
    if cs_normal and reviewer_reason == "回复内容不当":
        return "术语/翻译问题"
    if cs_irrelevant and reviewer_reason == "回复内容不当":
        return "术语/翻译问题"
    if cs_normal and reviewer_reason != "回答正常":
        return "客服专业度"
    return "其他"


def _classify_export_v2(cs_reason: str, reviewer_reason: str, knowledge_score: Optional[float]) -> str:
    """新问题分类逻辑
    （1）客服修改原因为：AI回答不相关，且 知识库score 分数 为黄标或红标（评分低） 分类为：知识库需要补充
    （2）客服修改原因为：AI回答不相关，且 知识库score 分数 为绿标（评分高） 分类为：向量检索问题
    （3）客服修改原因为：AI回答正常 且 审核意见为：回答正常  分类为：通过
    （4）客服修改原因为：补充说明 分类为：知识库补充/研发核实
    （5）客服修改原因为：AI回答正常 且 审核意见 不为: 回答正常，分类为：客服专业度
    """
    # 判断score颜色
    # 绿标: >= 0.7, 黄标: >= 0.5, 红标: < 0.5
    is_green = knowledge_score is not None and knowledge_score >= 0.7
    is_yellow = knowledge_score is not None and 0.5 <= knowledge_score < 0.7
    is_red = knowledge_score is not None and knowledge_score < 0.5
    is_low_score = is_yellow or is_red  # 黄标或红标（评分低）

    # （1）AI回答不相关 + 评分低 -> 知识库需要补充
    if cs_reason == "AI回答不相关" and is_low_score:
        return "知识库需要补充"

    # （2）AI回答不相关 + 评分高（绿标）-> 向量检索问题
    if cs_reason == "AI回答不相关" and is_green:
        return "向量检索问题"

    # （3）AI回答正常 + 审核意见回答正常 -> 通过
    if cs_reason == "AI回答正常" and reviewer_reason == "回答正常":
        return "通过"

    # （4）补充说明 -> 知识库补充/研发核实
    if cs_reason == "补充说明":
        return "知识库补充/研发核实"

    # （5）AI回答正常 + 审核意见不为回答正常 -> 客服专业度
    if cs_reason == "AI回答正常" and reviewer_reason and reviewer_reason != "回答正常":
        return "客服专业度"

    return "其他"
