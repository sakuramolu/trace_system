"""
TraceHub 增强版主程序
保留原有日志功能，新增通用分析接口
"""

import os
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Query, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .storage_factory import build_storage
from .agent.analysis_agent import ComplaintAnalyzer
from .agent.generic_analyzer import GenericAnalyzer


# ==================== 数据模型 ====================

class EventIn(BaseModel):
    """日志事件输入"""
    id: Optional[str] = None
    ts_ms: Optional[int] = None
    title: Optional[str] = None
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
    indexed_fields: Dict[str, Any] = Field(default_factory=dict)


class BatchIn(BaseModel):
    """批量事件输入"""
    events: List[EventIn]


# 原有客诉分析请求模型（保留兼容）
class AnalysisRequest(BaseModel):
    """客诉分析请求"""
    event_id: str
    customer_content: str
    ai_reply: str
    audit_reply: str = ""
    final_reply: str


# 新增：通用分析请求模型
class GenericAnalysisRequest(BaseModel):
    """通用分析请求 - 支持灵活的 JSON 输入"""
    analysis_type: str = Field(..., description="分析类型: complaint, classification, translation, custom")
    input_data: Dict[str, Any] = Field(..., description="分析输入数据（JSON 格式）")
    trace_id: Optional[str] = Field(None, description="可选的追踪 ID")
    save_to_log: bool = Field(True, description="是否保存分析日志")


class GenericAnalysisBatchRequest(BaseModel):
    """批量通用分析请求"""
    analysis_type: str = Field(..., description="分析类型")
    items: List[Dict[str, Any]] = Field(..., description="批量输入数据")
    save_to_log: bool = Field(True, description="是否保存分析日志")


class CustomAnalysisConfigRequest(BaseModel):
    """自定义分析配置请求"""
    config_type: str = Field(..., description="配置标识符")
    name: str = Field(..., description="配置名称")
    description: str = Field(..., description="配置描述")
    prompt_template: str = Field(..., description="Prompt 模板")
    output_schema: Dict[str, str] = Field(..., description="输出字段映射")
    fields: List[Dict[str, Any]] = Field(..., description="输入字段定义")
    category_mapping: Optional[Dict[str, str]] = Field(None, description="分类映射")


class AnalysisQuery(BaseModel):
    """分析查询参数"""
    category: str = ""
    status: str = ""
    event_id: str = ""
    trace_id: str = ""
    start_ms: Optional[int] = None
    end_ms: Optional[int] = None
    limit: int = 100
    offset: int = 0


# ==================== 配置初始化 ====================

# 尝试从 agent.config 导入配置
try:
    from .agent.config import API_KEY as DATA_API_KEY, BASE_URL, MODEL_NAME
    ARK_API_KEY = os.getenv("ARK_API_KEY", DATA_API_KEY)
    ARK_BASE_URL = os.getenv("ARK_BASE_URL", BASE_URL)
    ARK_MODEL = os.getenv("ARK_MODEL", MODEL_NAME)
except ImportError:
    try:
        import sys
        sys.path.insert(0, str(Path(__file__).parent))
        from agent.config import API_KEY as DATA_API_KEY, BASE_URL, MODEL_NAME
        ARK_API_KEY = os.getenv("ARK_API_KEY", DATA_API_KEY)
        ARK_BASE_URL = os.getenv("ARK_BASE_URL", BASE_URL)
        ARK_MODEL = os.getenv("ARK_MODEL", MODEL_NAME)
    except ImportError:
        ARK_API_KEY = os.getenv("ARK_API_KEY", "")
        ARK_BASE_URL = os.getenv("ARK_BASE_URL", "https://ark.cn-beijing.volces.com/api/v3/chat/completions")
        ARK_MODEL = os.getenv("ARK_MODEL", "doubao-seed-1-8-251228")

API_KEY = os.getenv("TRACE_API_KEY", "trace-qc-6f8d2b9e1a3c")
DB_PATH = os.getenv("TRACE_DB_PATH", "data/tracehub.db")
STORAGE_BACKEND = os.getenv("TRACE_STORAGE_BACKEND", "sqlite")
TRACE_PG_DSN = os.getenv("TRACE_PG_DSN", "")

# PostgreSQL 配置（用于备份）
PG_HOST = os.getenv("PG_HOST", "localhost")
PG_PORT = os.getenv("PG_PORT", "5432")
PG_DB = os.getenv("PG_DB", "tracehub")
PG_USER = os.getenv("PG_USER", "trace_admin")
PG_PASSWORD = os.getenv("PG_PASSWORD", "TraceHub2026")
PG_DSN = os.getenv("TRACE_PG_DSN") or f"postgresql://{PG_USER}:{PG_PASSWORD}@{PG_HOST}:{PG_PORT}/{PG_DB}"

UI_DIR = Path(__file__).parent / "static"

# 初始化双存储（SQLite + PostgreSQL 备份）
from .dual_storage import DualLogStorage
storage = DualLogStorage(DB_PATH, PG_DSN)

# 初始化原有 Analyzer（兼容）
analyzer: Optional[ComplaintAnalyzer] = None
if ARK_API_KEY:
    analyzer = ComplaintAnalyzer(
        api_key=ARK_API_KEY,
        base_url=ARK_BASE_URL,
        model_name=ARK_MODEL
    )

# 初始化通用 Analyzer（新增）
generic_analyzer: Optional[GenericAnalyzer] = None
if ARK_API_KEY:
    generic_analyzer = GenericAnalyzer(
        api_key=ARK_API_KEY,
        base_url=ARK_BASE_URL,
        model_name=ARK_MODEL
    )

# ==================== FastAPI 应用 ====================

app = FastAPI(
    title="TraceHub",
    version="1.1.0",
    description="TraceHub 日志追踪与分析系统 - 支持通用 JSON 分析"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def verify_api_key(x_api_key: Optional[str] = Header(default=None)) -> None:
    """API 密钥验证"""
    if x_api_key != API_KEY:
        raise HTTPException(status_code=401, detail="invalid api key")


# ==================== 基础接口 ====================

@app.get("/health")
def health() -> Dict[str, Any]:
    """健康检查"""
    return {
        "ok": True,
        "version": "1.1.0",
        "ts_ms": int(time.time() * 1000),
        "features": {
            "logging": True,
            "analysis": analyzer is not None,
            "generic_analysis": generic_analyzer is not None
        }
    }


# ==================== 日志功能接口（完全保留）====================

@app.post("/v1/ingest")
def ingest(batch: BatchIn, _: None = Depends(verify_api_key)) -> Dict[str, Any]:
    """
    摄入日志事件
    
    示例请求:
    ```json
    {
      "events": [{
        "app": "game-server",
        "name": "user_login",
        "message": "用户登录成功",
        "level": "INFO",
        "trace_id": "trace-001"
      }]
    }
    ```
    """
    count = storage.ingest([ev.model_dump() for ev in batch.events])
    return {"ok": True, "ingested": count}


@app.get("/v1/events")
def query_events(
    q: str = Query(default="", description="搜索关键词"),
    session_id: str = Query(default="", description="会话ID"),
    start_ms: Optional[int] = Query(default=None, description="开始时间戳"),
    end_ms: Optional[int] = Query(default=None, description="结束时间戳"),
    limit: int = Query(default=100, ge=1, le=5000, description="返回数量"),
    offset: int = Query(default=0, ge=0, description="偏移量"),
    _: None = Depends(verify_api_key),
) -> Dict[str, Any]:
    """查询日志事件列表"""
    return storage.query(
        q=q,
        session_id=session_id,
        start_ms=start_ms,
        end_ms=end_ms,
        limit=limit,
        offset=offset,
    )


@app.get("/v1/events/aggregated")
def get_aggregated_events(
    q: str = Query(default="", description="搜索关键词"),
    session_id: str = Query(default="", description="会话ID"),
    start_ms: Optional[int] = Query(default=None, description="开始时间戳"),
    end_ms: Optional[int] = Query(default=None, description="结束时间戳"),
    page: int = Query(default=1, ge=1, description="页码"),
    page_size: int = Query(default=50, ge=1, le=200, description="每页条数"),
    _: None = Depends(verify_api_key),
) -> Dict[str, Any]:
    """按ID聚合事件，服务端分页（用于日志列表聚合视图）"""
    return storage.aggregated_events(
        q=q,
        session_id=session_id,
        start_ms=start_ms,
        end_ms=end_ms,
        page=page,
        page_size=page_size,
    )


@app.get("/v1/dashboard/stats")
def get_dashboard_stats(
    start_ms: Optional[int] = Query(default=None, description="开始时间戳"),
    end_ms: Optional[int] = Query(default=None, description="结束时间戳"),
    _: None = Depends(verify_api_key),
) -> Dict[str, Any]:
    """仪表盘聚合统计数据"""
    return storage.dashboard_stats(start_ms=start_ms, end_ms=end_ms)


@app.get("/v1/dashboard/node-stats")
def get_node_stats(
    start_ms: Optional[int] = Query(default=None, description="开始时间戳"),
    end_ms: Optional[int] = Query(default=None, description="结束时间戳"),
    _: None = Depends(verify_api_key),
) -> Dict[str, Any]:
    """仪表盘节点状态统计"""
    return storage.dashboard_node_stats(start_ms=start_ms, end_ms=end_ms)


@app.get("/v1/dashboard/ai-pass-rate")
def get_ai_pass_rate(
    start_ms: Optional[int] = Query(default=None, description="开始时间戳"),
    end_ms: Optional[int] = Query(default=None, description="结束时间戳"),
    _: None = Depends(verify_api_key),
) -> Dict[str, Any]:
    """AI建议通过率统计"""
    return storage.ai_pass_rate_stats(start_ms=start_ms, end_ms=end_ms)


@app.get("/v1/traces/{trace_id}")
def get_trace(trace_id: str, _: None = Depends(verify_api_key)) -> Dict[str, Any]:
    """获取追踪详情"""
    return {"trace_id": trace_id, "events": storage.trace(trace_id)}


@app.get("/v1/traces/{trace_id}/timeline")
def get_trace_timeline(
    trace_id: str, _: None = Depends(verify_api_key)
) -> Dict[str, Any]:
    """获取追踪时间线"""
    return storage.trace_timeline(trace_id)


@app.get("/v1/stats")
def get_stats(_: None = Depends(verify_api_key)) -> Dict[str, Any]:
    """获取系统统计"""
    return storage.stats()


@app.delete("/v1/admin/cleanup")
def cleanup(
    keep_days: int = Query(default=30, ge=1, description="保留天数"),
    _: None = Depends(verify_api_key)
) -> Dict[str, Any]:
    """清理旧数据"""
    deleted = storage.cleanup(keep_days=keep_days)
    return {"ok": True, "deleted": deleted, "keep_days": keep_days}


# ==================== 数据中台统计接口 ====================

@app.get("/v1/dashboard/stats")
def get_dashboard_stats(
    start_ms: Optional[int] = Query(default=None, description="开始时间戳"),
    end_ms: Optional[int] = Query(default=None, description="结束时间戳"),
    _: None = Depends(verify_api_key),
) -> Dict[str, Any]:
    """数据中台统计概览"""
    return storage.dashboard_stats(start_ms=start_ms, end_ms=end_ms)


@app.get("/v1/dashboard/app-distribution")
def get_app_distribution(
    start_ms: Optional[int] = Query(default=None, description="开始时间戳"),
    end_ms: Optional[int] = Query(default=None, description="结束时间戳"),
    _: None = Depends(verify_api_key),
) -> Dict[str, Any]:
    """游戏分布统计"""
    return storage.app_distribution(start_ms=start_ms, end_ms=end_ms)


@app.get("/v1/dashboard/level-distribution")
def get_level_distribution(
    start_ms: Optional[int] = Query(default=None, description="开始时间戳"),
    end_ms: Optional[int] = Query(default=None, description="结束时间戳"),
    _: None = Depends(verify_api_key),
) -> Dict[str, Any]:
    """日志级别分布统计"""
    return storage.level_distribution(start_ms=start_ms, end_ms=end_ms)


@app.get("/v1/dashboard/hourly-trend")
def get_hourly_trend(
    start_ms: Optional[int] = Query(default=None, description="开始时间戳"),
    end_ms: Optional[int] = Query(default=None, description="结束时间戳"),
    _: None = Depends(verify_api_key),
) -> Dict[str, Any]:
    """24小时日志趋势"""
    return storage.hourly_trend(start_ms=start_ms, end_ms=end_ms)


@app.get("/v1/dashboard/session-list")
def get_session_list(
    q: str = Query(default="", description="搜索关键词"),
    start_ms: Optional[int] = Query(default=None, description="开始时间戳"),
    end_ms: Optional[int] = Query(default=None, description="结束时间戳"),
    limit: int = Query(default=100, ge=1, le=500, description="返回数量"),
    offset: int = Query(default=0, ge=0, description="偏移量"),
    _: None = Depends(verify_api_key),
) -> Dict[str, Any]:
    """会话聚合列表"""
    return storage.session_list(q=q, start_ms=start_ms, end_ms=end_ms, limit=limit, offset=offset)


@app.get("/v1/dashboard/session/{session_id}")
def get_session_detail(
    session_id: str,
    _: None = Depends(verify_api_key),
) -> Dict[str, Any]:
    """会话详情分析"""
    return storage.session_detail(session_id=session_id)


@app.get("/v1/analysis/grouped-events")
def get_grouped_events(
    q: str = Query(default="", description="搜索关键词（匹配app或id）"),
    session_id: str = Query(default="", description="事件ID"),
    start_ms: Optional[int] = Query(default=None, description="开始时间戳"),
    end_ms: Optional[int] = Query(default=None, description="结束时间戳"),
    cs_reason: str = Query(default="", description="客服修改原因筛选"),
    page: int = Query(default=1, ge=1, description="页码"),
    page_size: int = Query(default=10, ge=1, le=100, description="每页条数"),
    _: None = Depends(verify_api_key),
) -> Dict[str, Any]:
    """按事件ID聚合查询（客诉分析页面专用）"""
    return storage.grouped_events(
        q=q,
        session_id=session_id,
        start_ms=start_ms,
        end_ms=end_ms,
        cs_reason=cs_reason,
        page=page,
        page_size=page_size,
    )


# ==================== 原有客诉分析接口（保留兼容）====================

@app.get("/v1/analysis/export")
def export_analysis(
    q: str = Query(default="", description="搜索关键词（匹配app或id）"),
    session_id: str = Query(default="", description="事件ID"),
    start_ms: Optional[int] = Query(default=None, description="开始时间戳"),
    end_ms: Optional[int] = Query(default=None, description="结束时间戳"),
    _: None = Depends(verify_api_key),
):
    """导出客诉分析报告为 Excel 文件"""
    excel_bytes = storage.export_analysis(
        q=q,
        session_id=session_id,
        start_ms=start_ms,
        end_ms=end_ms,
    )
    from datetime import datetime as _dt
    filename = f"客诉分析报告_{_dt.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
    return StreamingResponse(
        __import__("io").BytesIO(excel_bytes),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{_url_encode(filename)}"}
    )


def _url_encode(s: str) -> str:
    from urllib.parse import quote
    return quote(s, safe="")


@app.get("/v1/analysis/session-events/{session_id}")
def get_session_events(
    session_id: str,
    _: None = Depends(verify_api_key),
) -> List[Dict[str, Any]]:
    """获取某个会话的完整事件列表（含message），供详情弹窗懒加载"""
    return storage.get_session_events(session_id)


@app.get("/v1/analysis/knowledge-details/{session_id}")
def get_knowledge_details(
    session_id: str,
    _: None = Depends(verify_api_key),
) -> List[Dict[str, Any]]:
    """获取某个会话的知识检索详情（从flow_414中提取所有知识检索节点的outputs）"""
    return storage.get_knowledge_retrieval_details(session_id)


@app.get("/v1/analysis/terminology-details/{session_id}")
def get_terminology_details(
    session_id: str,
    _: None = Depends(verify_api_key),
) -> List[Dict[str, Any]]:
    """获取某个会话的术语详情（从flow_414中提取回复术语和邮件术语节点）"""
    return storage.get_terminology_details(session_id)


# ==================== 原有客诉分析接口（保留兼容）====================

@app.post("/v1/analysis")
def create_analysis(
    req: AnalysisRequest,
    background_tasks: BackgroundTasks,
    _: None = Depends(verify_api_key)
) -> Dict[str, Any]:
    """
    创建客诉分析（原有接口，保持兼容）
    
    示例请求:
    ```json
    {
      "event_id": "evt-001",
      "customer_content": "游戏无法登录",
      "ai_reply": "请检查网络连接",
      "audit_reply": "",
      "final_reply": "已修复服务器问题"
    }
    ```
    """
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
    category: str = Query(default="", description="分类过滤"),
    status: str = Query(default="", description="状态过滤"),
    event_id: str = Query(default="", description="事件ID过滤"),
    trace_id: str = Query(default="", description="追踪ID过滤"),
    start_ms: Optional[int] = Query(default=None, description="开始时间戳"),
    end_ms: Optional[int] = Query(default=None, description="结束时间戳"),
    limit: int = Query(default=100, ge=1, le=5000, description="返回数量"),
    offset: int = Query(default=0, ge=0, description="偏移量"),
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
    """批量创建客诉分析（原有接口）"""
    if not analyzer:
        raise HTTPException(status_code=503, detail="Analyzer not configured. Set ARK_API_KEY env var.")
    
    results = []
    for req in reqs:
        result = analyzer.analyze(
            event_id=req.event_id,
            trace_id=None,
            customer_content=req.customer_content,
            ai_reply=req.ai_reply,
            audit_reply=req.audit_reply,
            final_reply=req.final_reply
        )
        
        result_dict = {
            "analysis_id": result.analysis_id,
            "event_id": result.event_id,
            "category": result.category,
            "status": result.status,
        }
        storage.save_analysis({
            **result_dict,
            "trace_id": result.trace_id,
            "customer_content": result.customer_content,
            "ai_reply": result.ai_reply,
            "audit_reply": result.audit_reply,
            "final_reply": result.final_reply,
            "translation_customer": result.translation_customer,
            "translation_final": result.translation_final,
            "category_reason": result.category_reason,
            "difference_analysis": result.difference_analysis,
            "error_msg": result.error_msg,
            "created_at_ms": result.created_at_ms,
            "completed_at_ms": result.completed_at_ms,
            "model_name": result.model_name,
        })
        
        results.append(result_dict)
    
    return {"ok": True, "count": len(results), "results": results}


# ==================== 新增：通用分析接口 ====================

@app.get("/v2/analysis/types")
def list_analysis_types(_: None = Depends(verify_api_key)) -> Dict[str, Any]:
    """
    获取可用的分析类型列表
    
    返回所有支持的分析类型及其描述
    """
    if not generic_analyzer:
        raise HTTPException(status_code=503, detail="Analyzer not configured")
    
    return {
        "ok": True,
        "types": generic_analyzer.list_configs()
    }


@app.post("/v2/analysis")
def create_generic_analysis(
    req: GenericAnalysisRequest,
    _: None = Depends(verify_api_key)
) -> Dict[str, Any]:
    """
    创建通用分析（支持灵活 JSON 输入）
    
    示例请求 - 客诉分析:
    ```json
    {
      "analysis_type": "complaint",
      "input_data": {
        "customer_content": "游戏无法登录",
        "ai_reply": "请检查网络",
        "audit_reply": "",
        "final_reply": "已修复服务器"
      },
      "trace_id": "trace-001",
      "save_to_log": true
    }
    ```
    
    示例请求 - 分类分析:
    ```json
    {
      "analysis_type": "classification",
      "input_data": {
        "content": "这是一个投诉内容",
        "categories": ["技术问题", "账号问题", "支付问题"]
      },
      "save_to_log": true
    }
    ```
    """
    if not generic_analyzer:
        raise HTTPException(status_code=503, detail="Analyzer not configured. Set ARK_API_KEY env var.")
    
    # 执行分析
    result = generic_analyzer.analyze(
        analysis_type=req.analysis_type,
        input_data=req.input_data,
        trace_id=req.trace_id
    )
    
    # 可选：保存到日志系统
    if req.save_to_log and result.status == "completed":
        # 创建分析事件日志
        analysis_event = {
            "id": f"analysis-{result.analysis_id}",
            "ts_ms": result.created_at_ms,
            "app": "tracehub-analyzer",
            "env": "prod",
            "level": "INFO",
            "trace_id": req.trace_id or result.analysis_id,
            "name": f"generic_analysis_{req.analysis_type}",
            "message": f"分析完成: {result.category or 'N/A'}",
            "status": result.status,
            "tags": {
                "analysis_type": req.analysis_type,
                "category": result.category_code or "unknown",
                "model": result.model_name
            },
            "fields": {
                "analysis_id": result.analysis_id,
                "results": result.results
            }
        }
        storage.ingest([analysis_event])
        
        # 保存分析结果
        storage.save_analysis({
            "analysis_id": result.analysis_id,
            "analysis_type": result.analysis_type,
            "event_id": None,
            "trace_id": req.trace_id,
            "input_data": result.input_data,
            "results": result.results,
            "category": result.category,
            "category_code": result.category_code,
            "category_reason": result.category_reason,
            "status": result.status,
            "error_msg": result.error_msg,
            "created_at_ms": result.created_at_ms,
            "completed_at_ms": result.completed_at_ms,
            "model_name": result.model_name,
        })
    
    return {
        "ok": True,
        "analysis_id": result.analysis_id,
        "analysis_type": result.analysis_type,
        "status": result.status,
        "category": result.category,
        "category_code": result.category_code,
        "category_reason": result.category_reason,
        "results": result.results,
        "processing_time_ms": (result.completed_at_ms or 0) - result.created_at_ms
    }


@app.post("/v2/analysis/batch")
def create_generic_batch_analysis(
    req: GenericAnalysisBatchRequest,
    _: None = Depends(verify_api_key)
) -> Dict[str, Any]:
    """
    批量通用分析
    
    示例请求:
    ```json
    {
      "analysis_type": "complaint",
      "items": [
        {
          "customer_content": "问题1",
          "ai_reply": "回复1",
          "final_reply": "最终1"
        },
        {
          "customer_content": "问题2",
          "ai_reply": "回复2",
          "final_reply": "最终2"
        }
      ],
      "save_to_log": true
    }
    ```
    """
    if not generic_analyzer:
        raise HTTPException(status_code=503, detail="Analyzer not configured")
    
    results = generic_analyzer.analyze_batch(
        analysis_type=req.analysis_type,
        items=req.items
    )
    
    # 保存结果
    if req.save_to_log:
        for result in results:
            if result.status == "completed":
                storage.save_analysis({
                    "analysis_id": result.analysis_id,
                    "analysis_type": result.analysis_type,
                    "input_data": result.input_data,
                    "results": result.results,
                    "category": result.category,
                    "category_code": result.category_code,
                    "category_reason": result.category_reason,
                    "status": result.status,
                    "created_at_ms": result.created_at_ms,
                    "completed_at_ms": result.completed_at_ms,
                    "model_name": result.model_name,
                })
    
    return {
        "ok": True,
        "count": len(results),
        "results": [
            {
                "analysis_id": r.analysis_id,
                "status": r.status,
                "category": r.category,
                "category_code": r.category_code
            }
            for r in results
        ]
    }


@app.get("/v2/analysis/{analysis_id}")
def get_generic_analysis(
    analysis_id: str,
    _: None = Depends(verify_api_key)
) -> Dict[str, Any]:
    """获取通用分析结果详情"""
    result = storage.get_analysis(analysis_id)
    if not result:
        raise HTTPException(status_code=404, detail="Analysis not found")
    return {"ok": True, "data": result}


# ==================== 静态文件服务 ====================

if UI_DIR.exists():
    app.mount("/assets", StaticFiles(directory=str(UI_DIR)), name="assets")


@app.get("/")
def ui() -> FileResponse:
    """Web UI 首页"""
    index_path = UI_DIR / "index.html"
    if not index_path.exists():
        raise HTTPException(status_code=404, detail="ui not found")
    return FileResponse(index_path)


@app.get("/index.html")
def index_page() -> FileResponse:
    """日志列表页面"""
    path = UI_DIR / "index.html"
    if not path.exists():
        raise HTTPException(status_code=404, detail="index not found")
    return FileResponse(path)


@app.get("/dashboard.html")
def dashboard_page() -> FileResponse:
    """数据中台页面"""
    path = UI_DIR / "dashboard.html"
    if not path.exists():
        raise HTTPException(status_code=404, detail="dashboard not found")
    return FileResponse(path)


@app.get("/analysis.html")
def analysis_page() -> FileResponse:
    """客诉分析页面"""
    path = UI_DIR / "analysis.html"
    if not path.exists():
        raise HTTPException(status_code=404, detail="analysis not found")
    return FileResponse(path)


@app.get("/favicon.ico")
def favicon() -> Response:
    """返回空 favicon 避免浏览器 404 报错"""
    return Response(status_code=204)
