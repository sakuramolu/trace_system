import os
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Query, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .storage_factory import build_storage
from .agent.analysis_agent import ComplaintAnalyzer


class EventIn(BaseModel):
    id: Optional[str] = None
    ts_ms: Optional[int] = None
    app: str = "unknown"
    env: str = "prod"
    level: str = "INFO"
    trace_id: Optional[str] = None
    span_id: Optional[str] = None
    parent_span_id: Optional[str] = None
    name: str
    message: str = ""
    status: Optional[str] = None
    duration_ms: Optional[float] = None
    tags: Dict[str, Any] = Field(default_factory=dict)
    fields: Dict[str, Any] = Field(default_factory=dict)
    indexed_fields: Dict[str, Any] = Field(default_factory=dict)


class BatchIn(BaseModel):
    events: List[EventIn]


class AnalysisRequest(BaseModel):
    event_id: str
    customer_content: str
    ai_reply: str
    audit_reply: str = ""
    final_reply: str


class AnalysisQuery(BaseModel):
    category: str = ""
    status: str = ""
    event_id: str = ""
    trace_id: str = ""
    start_ms: Optional[int] = None
    end_ms: Optional[int] = None
    limit: int = 100
    offset: int = 0


API_KEY = os.getenv("TRACE_API_KEY", "trace-dev-key")
ARK_API_KEY = os.getenv("ARK_API_KEY", "")
ARK_BASE_URL = os.getenv("ARK_BASE_URL", "https://ark.cn-beijing.volces.com/api/v3/chat/completions")
ARK_MODEL = os.getenv("ARK_MODEL", "doubao-seed-1-8-251228")
DB_PATH = os.getenv("TRACE_DB_PATH", "data/tracehub.db")
STORAGE_BACKEND = os.getenv("TRACE_STORAGE_BACKEND", "sqlite")
TRACE_PG_DSN = os.getenv("TRACE_PG_DSN", "")
UI_DIR = Path(__file__).parent / "static"

storage = build_storage(STORAGE_BACKEND, DB_PATH, TRACE_PG_DSN)

# 初始化 Analyzer（如果配置了 API Key）
analyzer: Optional[ComplaintAnalyzer] = None
if ARK_API_KEY:
    analyzer = ComplaintAnalyzer(
        api_key=ARK_API_KEY,
        base_url=ARK_BASE_URL,
        model_name=ARK_MODEL
    )

app = FastAPI(title="TraceHub", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def verify_api_key(x_api_key: Optional[str] = Header(default=None)) -> None:
    if x_api_key != API_KEY:
        raise HTTPException(status_code=401, detail="invalid api key")


@app.get("/health")
def health() -> Dict[str, Any]:
    return {"ok": True, "ts_ms": int(time.time() * 1000)}


@app.post("/v1/ingest")
def ingest(batch: BatchIn, _: None = Depends(verify_api_key)) -> Dict[str, Any]:
    count = storage.ingest([ev.model_dump() for ev in batch.events])
    return {"ok": True, "ingested": count}


@app.get("/v1/events")
def query_events(
    q: str = Query(default=""),
    session_id: str = Query(default=""),
    start_ms: Optional[int] = Query(default=None),
    end_ms: Optional[int] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    _: None = Depends(verify_api_key),
) -> Dict[str, Any]:
    return storage.query(
        q=q,
        session_id=session_id,
        start_ms=start_ms,
        end_ms=end_ms,
        limit=limit,
        offset=offset,
    )


@app.get("/v1/traces/{trace_id}")
def get_trace(trace_id: str, _: None = Depends(verify_api_key)) -> Dict[str, Any]:
    return {"trace_id": trace_id, "events": storage.trace(trace_id)}


@app.get("/v1/traces/{trace_id}/timeline")
def get_trace_timeline(
    trace_id: str, _: None = Depends(verify_api_key)
) -> Dict[str, Any]:
    return storage.trace_timeline(trace_id)


@app.get("/v1/stats")
def get_stats(_: None = Depends(verify_api_key)) -> Dict[str, Any]:
    return storage.stats()


@app.delete("/v1/admin/cleanup")
def cleanup(
    keep_days: int = Query(default=30, ge=1), _: None = Depends(verify_api_key)
) -> Dict[str, Any]:
    deleted = storage.cleanup(keep_days=keep_days)
    return {"ok": True, "deleted": deleted, "keep_days": keep_days}


# ==================== 客诉分析 API ====================

@app.post("/v1/analysis")
def create_analysis(
    req: AnalysisRequest,
    background_tasks: BackgroundTasks,
    _: None = Depends(verify_api_key)
) -> Dict[str, Any]:
    """创建客诉分析任务（同步执行）"""
    if not analyzer:
        raise HTTPException(status_code=503, detail="Analyzer not configured. Set ARK_API_KEY env var.")
    
    # 获取事件信息
    event = None
    if req.event_id:
        events = storage.query(q="", limit=1, offset=0)
        for e in events.get("items", []):
            if e["id"] == req.event_id:
                event = e
                break
    
    trace_id = event["trace_id"] if event else None
    
    # 执行分析
    result = analyzer.analyze(
        event_id=req.event_id,
        trace_id=trace_id,
        customer_content=req.customer_content,
        ai_reply=req.ai_reply,
        audit_reply=req.audit_reply,
        final_reply=req.final_reply
    )
    
    # 保存结果
    result_dict = {
        "analysis_id": result.analysis_id,
        "event_id": result.event_id,
        "trace_id": result.trace_id,
        "customer_content": result.customer_content,
        "ai_reply": result.ai_reply,
        "audit_reply": result.audit_reply,
        "final_reply": result.final_reply,
        "translation_customer": result.translation_customer,
        "translation_final": result.translation_final,
        "category": result.category,
        "category_reason": result.category_reason,
        "difference_analysis": result.difference_analysis,
        "status": result.status,
        "error_msg": result.error_msg,
        "created_at_ms": result.created_at_ms,
        "completed_at_ms": result.completed_at_ms,
        "model_name": result.model_name,
    }
    storage.save_analysis(result_dict)
    
    return {
        "ok": True,
        "analysis_id": result.analysis_id,
        "status": result.status,
        "category": result.category,
        "category_reason": result.category_reason,
    }


@app.get("/v1/analysis/{analysis_id}")
def get_analysis(
    analysis_id: str,
    _: None = Depends(verify_api_key)
) -> Dict[str, Any]:
    """获取分析结果详情"""
    result = storage.get_analysis(analysis_id)
    if not result:
        raise HTTPException(status_code=404, detail="Analysis not found")
    return {"ok": True, "data": result}


@app.get("/v1/analysis/by-event/{event_id}")
def get_analysis_by_event(
    event_id: str,
    _: None = Depends(verify_api_key)
) -> Dict[str, Any]:
    """通过事件ID获取分析结果"""
    result = storage.get_analysis_by_event(event_id)
    if not result:
        raise HTTPException(status_code=404, detail="Analysis not found for this event")
    return {"ok": True, "data": result}


@app.get("/v1/analysis")
def query_analysis(
    category: str = Query(default=""),
    status: str = Query(default=""),
    event_id: str = Query(default=""),
    trace_id: str = Query(default=""),
    start_ms: Optional[int] = Query(default=None),
    end_ms: Optional[int] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    _: None = Depends(verify_api_key)
) -> Dict[str, Any]:
    """查询分析结果列表"""
    return storage.query_analysis(
        category=category,
        status=status,
        event_id=event_id,
        trace_id=trace_id,
        start_ms=start_ms,
        end_ms=end_ms,
        limit=limit,
        offset=offset,
    )


@app.get("/v1/analysis-stats")
def get_analysis_stats(_: None = Depends(verify_api_key)) -> Dict[str, Any]:
    """获取分析统计信息"""
    return storage.get_analysis_stats()


@app.delete("/v1/analysis/{analysis_id}")
def delete_analysis(
    analysis_id: str,
    _: None = Depends(verify_api_key)
) -> Dict[str, Any]:
    """删除分析结果"""
    deleted = storage.delete_analysis(analysis_id)
    return {"ok": deleted, "analysis_id": analysis_id}


@app.post("/v1/analysis/batch")
def create_batch_analysis(
    reqs: List[AnalysisRequest],
    _: None = Depends(verify_api_key)
) -> Dict[str, Any]:
    """批量创建客诉分析"""
    if not analyzer:
        raise HTTPException(status_code=503, detail="Analyzer not configured. Set ARK_API_KEY env var.")
    
    results = []
    for req in reqs:
        # 获取事件信息
        event = None
        if req.event_id:
            events = storage.query(q="", limit=1, offset=0)
            for e in events.get("items", []):
                if e["id"] == req.event_id:
                    event = e
                    break
        
        trace_id = event["trace_id"] if event else None
        
        # 执行分析
        result = analyzer.analyze(
            event_id=req.event_id,
            trace_id=trace_id,
            customer_content=req.customer_content,
            ai_reply=req.ai_reply,
            audit_reply=req.audit_reply,
            final_reply=req.final_reply
        )
        
        # 保存结果
        result_dict = {
            "analysis_id": result.analysis_id,
            "event_id": result.event_id,
            "trace_id": result.trace_id,
            "customer_content": result.customer_content,
            "ai_reply": result.ai_reply,
            "audit_reply": result.audit_reply,
            "final_reply": result.final_reply,
            "translation_customer": result.translation_customer,
            "translation_final": result.translation_final,
            "category": result.category,
            "category_reason": result.category_reason,
            "difference_analysis": result.difference_analysis,
            "status": result.status,
            "error_msg": result.error_msg,
            "created_at_ms": result.created_at_ms,
            "completed_at_ms": result.completed_at_ms,
            "model_name": result.model_name,
        }
        storage.save_analysis(result_dict)
        
        results.append({
            "analysis_id": result.analysis_id,
            "event_id": result.event_id,
            "status": result.status,
            "category": result.category,
        })
    
    return {"ok": True, "count": len(results), "results": results}


if UI_DIR.exists():
    app.mount("/assets", StaticFiles(directory=str(UI_DIR)), name="assets")


@app.get("/")
def ui() -> FileResponse:
    index_path = UI_DIR / "index.html"
    if not index_path.exists():
        raise HTTPException(status_code=404, detail="ui not found")
    return FileResponse(index_path)
