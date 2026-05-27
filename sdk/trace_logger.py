import contextlib
import hashlib
import queue
import re
import threading
import time
import traceback
import uuid
from typing import Any, Dict, Iterable, List, Optional

import httpx


def _pick_fields(
    source: Dict[str, Any], include: Optional[Iterable[str]]
) -> Dict[str, Any]:
    if not include:
        return source
    out: Dict[str, Any] = {}
    for k in include:
        if k in source:
            out[k] = source[k]
    return out


class TraceLogger:
    def __init__(
        self,
        base_url: str,
        api_key: str,
        app: str,
        env: str = "prod",
        include_fields: Optional[List[str]] = None,
        mask_fields: Optional[List[str]] = None,
        mask_patterns: Optional[List[str]] = None,
        sample_rate: float = 1.0,
        level_sample_rates: Optional[Dict[str, float]] = None,
        max_field_value_len: int = 2000,
        batch_size: int = 50,
        flush_interval_sec: float = 1.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.app = app
        self.env = env
        self.include_fields = include_fields or []
        self.mask_fields = set(mask_fields or [])
        self.mask_patterns = [re.compile(p) for p in (mask_patterns or [])]
        self.sample_rate = max(0.0, min(1.0, float(sample_rate)))
        self.level_sample_rates = {
            str(k).upper(): max(0.0, min(1.0, float(v)))
            for k, v in (level_sample_rates or {}).items()
        }
        self.max_field_value_len = max(100, int(max_field_value_len))
        self.batch_size = max(1, batch_size)
        self.flush_interval_sec = flush_interval_sec
        self._q: "queue.Queue[Dict[str, Any]]" = queue.Queue(maxsize=50000)
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._worker, daemon=True)
        self._thread.start()

    def close(self) -> None:
        self._stop.set()
        self._thread.join(timeout=2)
        self._flush_once(max_items=10000)

    def _worker(self) -> None:
        while not self._stop.is_set():
            self._flush_once(max_items=self.batch_size)
            time.sleep(self.flush_interval_sec)

    def _flush_once(self, max_items: int) -> None:
        batch = []
        while len(batch) < max_items:
            try:
                batch.append(self._q.get_nowait())
            except queue.Empty:
                break
        if not batch:
            return
        try:
            with httpx.Client(timeout=10.0) as cli:
                cli.post(
                    f"{self.base_url}/v1/ingest",
                    headers={"X-API-Key": self.api_key},
                    json={"events": batch},
                )
        except Exception:
            pass

    def _sample_for(self, level: str, trace_id: Optional[str]) -> bool:
        lv = str(level or "INFO").upper()
        rate = self.level_sample_rates.get(lv, self.sample_rate)
        if rate >= 1.0:
            return True
        if rate <= 0.0:
            return False
        seed = str(trace_id or uuid.uuid4())
        h = hashlib.md5(seed.encode("utf-8")).hexdigest()
        val = int(h[:8], 16) / 0xFFFFFFFF
        return val <= rate

    def _mask_value(self, key: str, value: Any) -> Any:
        if key in self.mask_fields:
            return "***"
        for p in self.mask_patterns:
            if p.search(key):
                return "***"
        if isinstance(value, str) and len(value) > self.max_field_value_len:
            return value[: self.max_field_value_len] + "...<truncated>"
        return value

    def _sanitize_fields(self, fields: Dict[str, Any]) -> Dict[str, Any]:
        picked = _pick_fields(fields or {}, self.include_fields)
        out: Dict[str, Any] = {}
        for k, v in picked.items():
            if isinstance(v, dict):
                nested = {}
                for nk, nv in v.items():
                    nested[str(nk)] = self._mask_value(f"{k}.{nk}", nv)
                out[k] = nested
            elif isinstance(v, list):
                arr = []
                for i, x in enumerate(v[:500]):
                    arr.append(self._mask_value(f"{k}[{i}]", x))
                out[k] = arr
            else:
                out[k] = self._mask_value(k, v)
        return out

    def log(
        self,
        name: str,
        level: str = "INFO",
        message: str = "",
        fields: Optional[Dict[str, Any]] = None,
        tags: Optional[Dict[str, Any]] = None,
        indexed_fields: Optional[Dict[str, Any]] = None,
        trace_id: Optional[str] = None,
        span_id: Optional[str] = None,
        parent_span_id: Optional[str] = None,
        status: Optional[str] = None,
        duration_ms: Optional[float] = None,
    ) -> str:
        event_id = str(uuid.uuid4())
        if not self._sample_for(level, trace_id):
            return event_id
        payload = {
            "id": event_id,
            "ts_ms": int(time.time() * 1000),
            "app": self.app,
            "env": self.env,
            "level": level.upper(),
            "trace_id": trace_id,
            "span_id": span_id,
            "parent_span_id": parent_span_id,
            "name": name,
            "message": message,
            "status": status,
            "duration_ms": duration_ms,
            "tags": tags or {},
            "fields": self._sanitize_fields(fields or {}),
            "indexed_fields": indexed_fields or {},
        }
        try:
            self._q.put_nowait(payload)
        except queue.Full:
            pass
        return event_id

    @contextlib.contextmanager
    def span(
        self,
        name: str,
        trace_id: Optional[str] = None,
        parent_span_id: Optional[str] = None,
        fields: Optional[Dict[str, Any]] = None,
        indexed_fields: Optional[Dict[str, Any]] = None,
    ):
        trace_id = trace_id or str(uuid.uuid4())
        span_id = str(uuid.uuid4())
        start = time.time()
        self.log(
            name=f"{name}.start",
            level="INFO",
            message="span start",
            fields=fields,
            indexed_fields=indexed_fields,
            trace_id=trace_id,
            span_id=span_id,
            parent_span_id=parent_span_id,
            status="running",
        )
        try:
            yield {"trace_id": trace_id, "span_id": span_id}
            self.log(
                name=f"{name}.finish",
                level="INFO",
                message="span finish",
                fields=fields,
                indexed_fields=indexed_fields,
                trace_id=trace_id,
                span_id=span_id,
                parent_span_id=parent_span_id,
                status="ok",
                duration_ms=round((time.time() - start) * 1000, 3),
            )
        except Exception as e:
            self.log(
                name=f"{name}.error",
                level="ERROR",
                message=str(e),
                fields={
                    **(fields or {}),
                    "error_type": type(e).__name__,
                    "stack": traceback.format_exc(limit=10),
                },
                indexed_fields=indexed_fields,
                trace_id=trace_id,
                span_id=span_id,
                parent_span_id=parent_span_id,
                status="error",
                duration_ms=round((time.time() - start) * 1000, 3),
            )
            raise
