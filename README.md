# TraceHub

一个可独立部署的日志与追踪系统，目标是：

- 接入简单：业务代码插入几行即可
- 检索快：SQLite + FTS5 + 索引
- 存储省：结构化字段 zlib 压缩
- UI 清爽：单页查询 + 明细查看
- Trace 视图：支持 span 时间线
- 隐私与成本控制：字段白名单 + 脱敏 + 采样

## 1. 启动

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
TRACE_API_KEY="trace-dev-key" uvicorn server.main:app --host 0.0.0.0 --port 9000 --reload
```

打开 `http://127.0.0.1:9000`。

可选后端（PostgreSQL）：

```bash
TRACE_STORAGE_BACKEND="postgres" \
TRACE_PG_DSN="postgresql://user:pass@127.0.0.1:5432/tracehub" \
TRACE_API_KEY="trace-dev-key" \
uvicorn server.main:app --host 0.0.0.0 --port 9000
```

## 2. SDK 接入（插入式）

```python
from sdk.trace_logger import TraceLogger

logger = TraceLogger(
    base_url="http://127.0.0.1:9000",
    api_key="trace-dev-key",
    app="order-service",
    env="prod",
    include_fields=["user_id", "order_id", "error_type"],
    mask_fields=["token", "password"],
    mask_patterns=[r"secret", r"credential"],
    sample_rate=0.6,
    level_sample_rates={"ERROR": 1.0, "WARN": 1.0, "INFO": 0.4},
)

with logger.span("checkout", fields={"user_id": "u1", "order_id": "o9"}) as ctx:
    logger.log(
        name="db.query",
        message="select ...",
        trace_id=ctx["trace_id"],
        span_id=ctx["span_id"],
        indexed_fields={"table": "orders"},
    )
```

`include_fields` 用于只保留你想要的字段，降低存储占用。

- `mask_fields` / `mask_patterns`：敏感字段打码 `***`
- `sample_rate`：全局采样率
- `level_sample_rates`：按日志级别覆盖采样率

## 3. API

- `POST /v1/ingest` 批量写入
- `GET /v1/events` 条件检索（支持 `q` 全文搜索）
- `GET /v1/traces/{trace_id}` 查询整条 trace
- `GET /v1/traces/{trace_id}/timeline` 查询 span 时间线
- `GET /v1/stats` 看存储和计数
- `DELETE /v1/admin/cleanup?keep_days=30` 清理历史日志

### 客诉分析 API (Agent)

- `POST /v1/analysis` 创建客诉分析
- `POST /v1/analysis/batch` 批量创建分析
- `GET /v1/analysis` 查询分析列表
- `GET /v1/analysis/{analysis_id}` 获取分析详情
- `GET /v1/analysis/by-event/{event_id}` 通过事件ID查询
- `GET /v1/analysis-stats` 分析统计
- `DELETE /v1/analysis/{analysis_id}` 删除分析

请求头均需：`X-API-Key: <key>`。

#### 客诉分析配置

需要配置火山引擎 Ark API Key：

```bash
# Linux/Mac
export ARK_API_KEY="your-ark-api-key"
export ARK_MODEL="doubao-seed-1-8-251228"

# Windows
set ARK_API_KEY=your-ark-api-key
set ARK_MODEL=doubao-seed-1-8-251228
```

分析界面访问：`http://127.0.0.1:9000/assets/analysis.html`

## 4. 示例数据

先启动服务，再运行：

```bash
python examples/demo.py
```

## 5. 性能与存储设计点

- WAL 模式 + 多索引 + FTS5
- 字段压缩存储（`fields_blob`）
- SDK 端异步批量上报（队列 + 批处理）
- 支持日志保留策略清理
- 可切换 PostgreSQL 后端（大规模部署）
