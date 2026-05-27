# TraceHub 日志追踪系统

一个可独立部署的高性能日志与追踪系统，专为微服务架构设计。

## 目录

- [功能特性](#功能特性)
- [系统架构](#系统架构)
- [快速开始](#快速开始)
- [数据库设计](#数据库设计)
- [API 接口](#api-接口)
- [SDK 使用](#sdk-使用)
- [前端界面](#前端界面)
- [配置说明](#配置说明)
- [部署指南](#部署指南)

---

## 功能特性

| 特性 | 说明 |
|------|------|
| **接入简单** | 业务代码仅需插入几行即可接入 |
| **检索快速** | SQLite + FTS5 + 索引 / PostgreSQL + GIN |
| **存储节省** | 结构化字段使用 zlib 压缩 |
| **UI 清爽** | 单页查询 + 明细查看 + Trace 时间线 |
| **Trace 视图** | 支持 span 时间线展示 |
| **隐私保护** | 字段白名单 + 脱敏 + 采样控制 |
| **双后端支持** | SQLite (轻量) / PostgreSQL (大规模) |

---

## 系统架构

```
┌─────────────────────────────────────────────────────────────┐
│                    前端层 (Frontend)                         │
│         HTML + CSS + JavaScript 单页应用                     │
├─────────────────────────────────────────────────────────────┤
│                    API 层 (FastAPI)                         │
│              RESTful API + 静态文件服务                      │
├─────────────────────────────────────────────────────────────┤
│                  存储层 (Storage)                           │
│    SQLite (默认)              PostgreSQL (可选)              │
│    - WAL 模式                  - JSONB 字段                  │
│    - FTS5 全文搜索             - GIN 索引                    │
│    - zlib 压缩                 - 全文检索                    │
├─────────────────────────────────────────────────────────────┤
│                   SDK 层 (Client SDK)                       │
│         Python SDK - 异步批量上报 + 采样控制                  │
└─────────────────────────────────────────────────────────────┘
```

---

## 快速开始

### 1. 安装依赖

```bash
python -m venv .venv
source .venv/bin/activate  # Linux/Mac
# 或 .venv\Scripts\activate  # Windows

pip install -r requirements.txt
```

### 2. 启动服务 (SQLite)

```bash
# Linux/Mac
TRACE_API_KEY="trace-dev-key" uvicorn server.main:app --host 0.0.0.0 --port 9000 --reload

# Windows
set TRACE_API_KEY=trace-dev-key
uvicorn server.main:app --host 0.0.0.0 --port 9000 --reload
```

### 3. 访问界面

打开浏览器访问: http://127.0.0.1:9000

### 4. 接入 SDK

```python
from sdk.trace_logger import TraceLogger

logger = TraceLogger(
    base_url="http://127.0.0.1:9000",
    api_key="trace-dev-key",
    app="order-service",
    env="prod",
    include_fields=["user_id", "order_id"],
    mask_fields=["token", "password"],
    sample_rate=0.8,
)

# 记录日志
logger.log(
    name="user.login",
    level="INFO",
    message="User logged in",
    fields={"user_id": "123", "token": "secret"}
)

# 使用 Span
with logger.span("checkout", fields={"order_id": "456"}) as ctx:
    logger.log(
        name="payment.process",
        trace_id=ctx["trace_id"],
        span_id=ctx["span_id"],
    )
```

---

## 数据库设计

### SQLite 表结构

#### events 表

| 字段 | 类型 | 说明 |
|------|------|------|
| id | TEXT PRIMARY KEY | 事件唯一标识 |
| ts_ms | INTEGER | 时间戳(毫秒) |
| app | TEXT | 应用名称 |
| env | TEXT | 环境标识 |
| level | TEXT | 日志级别 |
| trace_id | TEXT | 追踪链ID |
| span_id | TEXT | Span标识 |
| parent_span_id | TEXT | 父Span标识 |
| name | TEXT | 事件名称 |
| message | TEXT | 消息内容 |
| status | TEXT | 状态 |
| duration_ms | REAL | 耗时(毫秒) |
| tags_json | TEXT | 标签(JSON) |
| fields_blob | BLOB | 扩展字段(压缩) |
| indexed_fields_text | TEXT | 可索引字段 |

#### 索引

```sql
CREATE INDEX idx_events_ts ON events(ts_ms DESC);
CREATE INDEX idx_events_trace ON events(trace_id, ts_ms DESC);
CREATE INDEX idx_events_app_env_ts ON events(app, env, ts_ms DESC);
CREATE INDEX idx_events_level_ts ON events(level, ts_ms DESC);
```

#### FTS5 全文搜索表

```sql
CREATE VIRTUAL TABLE events_fts USING fts5(
    event_id UNINDEXED,
    content,
    tokenize = 'porter unicode61'
);
```

### PostgreSQL 表结构

与 SQLite 类似，主要区别:
- `tags_json` 和 `fields_json` 使用 JSONB 类型
- 使用 GIN 索引支持全文搜索

---

## API 接口

### 认证

所有 API 请求需在 Header 中携带:
```
X-API-Key: <your-api-key>
```

### 接口列表

| 接口 | 方法 | 描述 |
|------|------|------|
| `/health` | GET | 健康检查 |
| `/v1/ingest` | POST | 批量写入日志 |
| `/v1/events` | GET | 条件查询日志 |
| `/v1/traces/{trace_id}` | GET | 查询 Trace 详情 |
| `/v1/traces/{trace_id}/timeline` | GET | Trace 时间线 |
| `/v1/stats` | GET | 统计信息 |
| `/v1/admin/cleanup` | DELETE | 清理历史数据 |

### 请求示例

#### 写入日志

```bash
curl -X POST http://localhost:9000/v1/ingest \
  -H "X-API-Key: trace-dev-key" \
  -H "Content-Type: application/json" \
  -d '{
    "events": [
      {
        "app": "my-app",
        "env": "prod",
        "level": "INFO",
        "name": "test.event",
        "message": "Test message"
      }
    ]
  }'
```

#### 查询日志

```bash
curl "http://localhost:9000/v1/events?q=error&limit=10" \
  -H "X-API-Key: trace-dev-key"
```

---

## SDK 使用

### TraceLogger 配置参数

| 参数 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| base_url | str | 必填 | 服务端地址 |
| api_key | str | 必填 | API 密钥 |
| app | str | 必填 | 应用名称 |
| env | str | "prod" | 环境标识 |
| include_fields | List[str] | None | 字段白名单 |
| mask_fields | List[str] | None | 脱敏字段 |
| mask_patterns | List[str] | None | 脱敏正则 |
| sample_rate | float | 1.0 | 全局采样率 |
| level_sample_rates | Dict | None | 级别采样率 |
| batch_size | int | 50 | 批量大小 |
| flush_interval_sec | float | 1.0 | 刷新间隔 |

### 方法说明

#### log()

记录单条日志。

```python
logger.log(
    name="event.name",           # 事件名称
    level="INFO",                # 日志级别
    message="message",           # 消息内容
    fields={},                   # 扩展字段
    tags={},                     # 标签
    indexed_fields={},           # 可索引字段
    trace_id=None,               # Trace ID
    span_id=None,                # Span ID
    parent_span_id=None,         # 父 Span ID
    status=None,                 # 状态
    duration_ms=None,            # 耗时
)
```

#### span()

上下文管理器，自动记录 Span 开始和结束。

```python
with logger.span("operation", fields={}) as ctx:
    # ctx["trace_id"] - 当前 Trace ID
    # ctx["span_id"] - 当前 Span ID
    pass
```

---

## 前端界面

### 功能模块

1. **日志列表** - 表格展示，支持分页
2. **搜索过滤** - 全文搜索 + 多条件筛选
3. **详情面板** - 点击行查看完整事件信息
4. **Trace 视图** - 时间线展示 Span 关系
5. **Run 聚合** - 按 run_id 聚合展示
6. **Case 回放** - 通过 mail_id 定位

### 界面截图说明

- 顶部: API Key 输入 + 保存
- 过滤器: 全文搜索、应用、环境、级别、Trace ID
- 统计栏: 总日志数、数据库大小、最新日志时间
- 主区域: 左侧日志列表 + 右侧详情面板

---

## 配置说明

### 环境变量

| 变量名 | 说明 | 默认值 |
|--------|------|--------|
| TRACE_API_KEY | API 认证密钥 | trace-dev-key |
| TRACE_DB_PATH | SQLite 数据库路径 | data/tracehub.db |
| TRACE_STORAGE_BACKEND | 存储后端 | sqlite |
| TRACE_PG_DSN | PostgreSQL 连接串 | 空 |

### PostgreSQL 配置示例

```bash
# Linux/Mac
export TRACE_STORAGE_BACKEND=postgres
export TRACE_PG_DSN="postgresql://user:pass@127.0.0.1:5432/tracehub"
export TRACE_API_KEY="trace-dev-key"

# Windows
set TRACE_STORAGE_BACKEND=postgres
set TRACE_PG_DSN=postgresql://user:pass@127.0.0.1:5432/tracehub
set TRACE_API_KEY=trace-dev-key
```

---

## 部署指南

### 单机部署 (SQLite)

适合中小规模应用，无需额外数据库服务。

```bash
# 使用 systemd
[Unit]
Description=TraceHub Service
After=network.target

[Service]
Type=simple
User=tracehub
WorkingDirectory=/opt/tracehub
Environment=TRACE_API_KEY=your-secret-key
ExecStart=/opt/tracehub/.venv/bin/uvicorn server.main:app --host 0.0.0.0 --port 9000
Restart=always

[Install]
WantedBy=multi-user.target
```

### 集群部署 (PostgreSQL)

适合大规模部署，多实例共享数据库。

```yaml
# docker-compose.yml
version: '3'
services:
  tracehub:
    image: tracehub:latest
    ports:
      - "9000:9000"
    environment:
      - TRACE_STORAGE_BACKEND=postgres
      - TRACE_PG_DSN=postgresql://user:pass@postgres:5432/tracehub
      - TRACE_API_KEY=your-secret-key
    deploy:
      replicas: 3
  
  postgres:
    image: postgres:15
    environment:
      - POSTGRES_USER=user
      - POSTGRES_PASSWORD=pass
      - POSTGRES_DB=tracehub
    volumes:
      - pgdata:/var/lib/postgresql/data

volumes:
  pgdata:
```

---

## 项目结构

```
trace_system/
├── server/
│   ├── main.py              # FastAPI 主服务
│   ├── storage.py           # SQLite 存储实现
│   ├── postgres_storage.py  # PostgreSQL 存储实现
│   ├── storage_factory.py   # 存储工厂
│   ├── static/              # 前端静态文件
│   │   ├── index.html
│   │   ├── app.js
│   │   └── styles.css
│   └── agent/
│       └── analysis_data.py # 客服质检分析工具
├── sdk/
│   ├── trace_logger.py      # Python SDK
│   └── game_complaint_logger.py
├── examples/
│   └── demo.py              # 示例代码
├── data/                    # 数据库文件目录
├── requirements.txt         # Python 依赖
└── README.md               # 项目说明
```

---

## 依赖列表

```
fastapi==0.116.1
uvicorn==0.35.0
pydantic==2.11.7
httpx==0.28.1
psycopg[binary]==3.2.9
```

---

## 许可证

MIT License
