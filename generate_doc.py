#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
TraceHub 系统说明文档生成器
"""

from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn


def set_chinese_font(run, font_name='微软雅黑', size=11, bold=False):
    """设置中文字体"""
    font = run.font
    font.name = font_name
    run._element.rPr.rFonts.set(qn('w:eastAsia'), font_name)
    font.size = Pt(size)
    font.bold = bold


def add_heading_zh(doc, text, level=1):
    """添加中文标题"""
    heading = doc.add_heading(level=level)
    run = heading.add_run(text)
    font_name = '微软雅黑'
    font_size = {1: 18, 2: 14, 3: 12}.get(level, 11)
    set_chinese_font(run, font_name, font_size, bold=True)
    return heading


def add_paragraph_zh(doc, text, bold=False, size=11):
    """添加中文段落"""
    p = doc.add_paragraph()
    run = p.add_run(text)
    set_chinese_font(run, '微软雅黑', size, bold)
    return p


def main():
    doc = Document()

    # 设置文档默认字体
    style = doc.styles['Normal']
    style.font.name = '微软雅黑'
    style._element.rPr.rFonts.set(qn('w:eastAsia'), '微软雅黑')

    # ========== 标题 ==========
    title = doc.add_heading('TraceHub 日志追踪系统', level=0)
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = title.runs[0]
    set_chinese_font(run, '微软雅黑', 22, bold=True)

    # 副标题
    subtitle = doc.add_paragraph()
    subtitle.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = subtitle.add_run('技术说明文档')
    set_chinese_font(run, '微软雅黑', 14)

    doc.add_paragraph()

    # ========== 1. 系统概述 ==========
    add_heading_zh(doc, '一、系统概述', level=1)

    add_paragraph_zh(doc,
        'TraceHub 是一个可独立部署的高性能日志与追踪系统，专为微服务架构设计。'
        '系统提供了完整的日志采集、存储、检索和分析功能，支持分布式追踪和智能客诉分析。')

    # 核心特性
    add_heading_zh(doc, '1.1 核心特性', level=2)

    features = [
        ('接入简单', '业务代码仅需插入几行即可接入，提供Python SDK支持'),
        ('检索快速', 'SQLite + FTS5 全文搜索 / PostgreSQL + GIN 索引'),
        ('存储节省', '结构化字段使用 zlib 压缩，降低存储成本'),
        ('UI 清爽', '单页查询 + 明细查看 + Trace 时间线可视化'),
        ('隐私保护', '字段白名单 + 脱敏 + 采样控制'),
        ('双后端支持', 'SQLite (轻量部署) / PostgreSQL (大规模部署)'),
        ('智能分析', '集成 LLM 进行客诉数据分类和根因分析'),
    ]

    for name, desc in features:
        p = doc.add_paragraph(style='List Bullet')
        run = p.add_run(f'{name}：')
        set_chinese_font(run, '微软雅黑', 11, bold=True)
        run = p.add_run(desc)
        set_chinese_font(run, '微软雅黑', 11)

    # ========== 2. 系统架构 ==========
    add_heading_zh(doc, '二、系统架构', level=1)

    add_paragraph_zh(doc, 'TraceHub 采用分层架构设计，包含以下核心层次：')

    architecture = [
        ('前端层 (Frontend)', 'HTML + CSS + JavaScript 单页应用，提供日志查询、Trace 可视化和客诉分析界面'),
        ('API 层 (FastAPI)', 'RESTful API + 静态文件服务，提供高性能的 HTTP 接口'),
        ('存储层 (Storage)', 'SQLite (默认) / PostgreSQL (可选)，支持 WAL 模式、FTS5 全文搜索、zlib 压缩'),
        ('SDK 层 (Client SDK)', 'Python SDK - 异步批量上报 + 采样控制 + 字段脱敏'),
        ('Agent 层', 'LLM 客诉分析 Agent，集成火山引擎 Ark API 进行智能分析'),
    ]

    for layer, desc in architecture:
        p = doc.add_paragraph(style='List Number')
        run = p.add_run(f'{layer}\n')
        set_chinese_font(run, '微软雅黑', 11, bold=True)
        run = p.add_run(desc)
        set_chinese_font(run, '微软雅黑', 11)

    # ========== 3. 核心模块 ==========
    add_heading_zh(doc, '三、核心模块详解', level=1)

    # 3.1 服务端模块
    add_heading_zh(doc, '3.1 服务端模块 (server/)', level=2)

    server_modules = [
        ('main.py', 'FastAPI 主应用，定义所有 RESTful API 端点，包括日志写入、查询、Trace 查询、统计分析、客诉分析等接口'),
        ('storage.py', 'SQLite 存储实现，包含事件表结构设计、FTS5 全文搜索表、客诉分析结果表，支持数据压缩和索引优化'),
        ('postgres_storage.py', 'PostgreSQL 存储实现，使用 JSONB 字段和 GIN 索引，适用于大规模部署'),
        ('storage_factory.py', '存储后端工厂，根据环境变量自动选择 SQLite 或 PostgreSQL 后端'),
    ]

    for module, desc in server_modules:
        p = doc.add_paragraph(style='List Bullet')
        run = p.add_run(f'{module}：')
        set_chinese_font(run, '微软雅黑', 11, bold=True)
        run = p.add_run(desc)
        set_chinese_font(run, '微软雅黑', 11)

    # 3.2 Agent 模块
    add_heading_zh(doc, '3.2 客诉分析 Agent (server/agent/)', level=2)

    add_paragraph_zh(doc,
        '客诉分析 Agent 是系统的智能分析模块，集成火山引擎 Ark LLM API，'
        '对游戏客诉数据进行自动分类和根因分析。')

    agent_features = [
        ('自动翻译', '将日文客诉内容翻译为中文，统一游戏名称翻译（如「ぽちゃガチョ！」→「肥鹅健身房」）'),
        ('问题分类', '将客诉分为4大类：知识库需更新、AI匹配错误未发现、组长回复专业、术语翻译歧义'),
        ('差异分析', '对比 AI 回复与最终回复，找出核心差异点'),
        ('结构化输出', '返回标准化的 JSON 分析结果，便于后续统计和展示'),
    ]

    for feature, desc in agent_features:
        p = doc.add_paragraph(style='List Bullet')
        run = p.add_run(f'{feature}：')
        set_chinese_font(run, '微软雅黑', 11, bold=True)
        run = p.add_run(desc)
        set_chinese_font(run, '微软雅黑', 11)

    # 3.3 SDK 模块
    add_heading_zh(doc, '3.3 Python SDK (sdk/)', level=2)

    sdk_features = [
        ('TraceLogger 类', '核心日志记录器，支持同步/异步日志写入、Span 追踪上下文管理'),
        ('字段控制', '支持 include_fields 白名单、mask_fields 脱敏、mask_patterns 正则脱敏'),
        ('采样控制', '支持全局采样率 sample_rate 和按级别采样 level_sample_rates'),
        ('批量上报', '异步队列 + 批量发送，降低网络开销'),
        ('Span 追踪', '支持分布式追踪，自动管理 trace_id、span_id、parent_span_id'),
    ]

    for feature, desc in sdk_features:
        p = doc.add_paragraph(style='List Bullet')
        run = p.add_run(f'{feature}：')
        set_chinese_font(run, '微软雅黑', 11, bold=True)
        run = p.add_run(desc)
        set_chinese_font(run, '微软雅黑', 11)

    # 3.4 前端模块
    add_heading_zh(doc, '3.4 前端界面 (server/static/)', level=2)

    frontend_files = [
        ('index.html', '主查询界面，支持全文搜索、条件过滤、Trace 时间线展示'),
        ('analysis.html', '客诉分析界面，展示 LLM 分析结果和统计数据'),
        ('app.js', '前端逻辑，包含日志解析、格式化、搜索、分组展示等功能'),
        ('styles.css', '界面样式，提供清晰的日志展示和交互体验'),
    ]

    for file, desc in frontend_files:
        p = doc.add_paragraph(style='List Bullet')
        run = p.add_run(f'{file}：')
        set_chinese_font(run, '微软雅黑', 11, bold=True)
        run = p.add_run(desc)
        set_chinese_font(run, '微软雅黑', 11)

    # ========== 4. 数据库设计 ==========
    add_heading_zh(doc, '四、数据库设计', level=1)

    add_heading_zh(doc, '4.1 events 表（事件日志表）', level=2)

    add_paragraph_zh(doc, '存储所有日志事件，包含以下核心字段：')

    # 创建表格
    table = doc.add_table(rows=1, cols=3)
    table.style = 'Light Grid Accent 1'
    hdr_cells = table.rows[0].cells
    hdr_cells[0].text = '字段名'
    hdr_cells[1].text = '类型'
    hdr_cells[2].text = '说明'

    # 设置表头字体
    for cell in hdr_cells:
        for paragraph in cell.paragraphs:
            for run in paragraph.runs:
                set_chinese_font(run, '微软雅黑', 11, bold=True)

    event_fields = [
        ('id', 'TEXT PRIMARY KEY', '事件唯一标识'),
        ('ts_ms', 'INTEGER', '时间戳（毫秒）'),
        ('app', 'TEXT', '应用名称'),
        ('env', 'TEXT', '环境标识（prod/dev等）'),
        ('level', 'TEXT', '日志级别（INFO/WARN/ERROR等）'),
        ('trace_id', 'TEXT', '追踪链ID，用于关联同一请求的所有事件'),
        ('span_id', 'TEXT', 'Span标识，用于追踪单个操作'),
        ('parent_span_id', 'TEXT', '父Span标识，构建调用链'),
        ('name', 'TEXT', '事件名称'),
        ('message', 'TEXT', '消息内容'),
        ('status', 'TEXT', '状态（如 running/finished）'),
        ('duration_ms', 'REAL', '耗时（毫秒）'),
        ('tags_json', 'TEXT', '标签（JSON格式）'),
        ('fields_blob', 'BLOB', '扩展字段（zlib压缩）'),
        ('indexed_fields_text', 'TEXT', '可索引字段（用于全文搜索）'),
    ]

    for field, type_, desc in event_fields:
        row_cells = table.add_row().cells
        row_cells[0].text = field
        row_cells[1].text = type_
        row_cells[2].text = desc
        for cell in row_cells:
            for paragraph in cell.paragraphs:
                for run in paragraph.runs:
                    set_chinese_font(run, '微软雅黑', 10)

    add_heading_zh(doc, '4.2 complaint_analysis 表（客诉分析结果表）', level=2)

    add_paragraph_zh(doc, '存储 LLM 客诉分析结果：')

    table2 = doc.add_table(rows=1, cols=3)
    table2.style = 'Light Grid Accent 1'
    hdr_cells = table2.rows[0].cells
    hdr_cells[0].text = '字段名'
    hdr_cells[1].text = '类型'
    hdr_cells[2].text = '说明'

    for cell in hdr_cells:
        for paragraph in cell.paragraphs:
            for run in paragraph.runs:
                set_chinese_font(run, '微软雅黑', 11, bold=True)

    analysis_fields = [
        ('analysis_id', 'TEXT PRIMARY KEY', '分析结果唯一标识'),
        ('event_id', 'TEXT', '关联的事件ID'),
        ('trace_id', 'TEXT', '关联的Trace ID'),
        ('customer_content', 'TEXT', '玩家邮件内容（日文）'),
        ('ai_reply', 'TEXT', 'AI回复内容'),
        ('audit_reply', 'TEXT', '客服审核回复'),
        ('final_reply', 'TEXT', '日本最终回复（日文）'),
        ('translation_customer', 'TEXT', '玩家邮件翻译（中文）'),
        ('translation_final', 'TEXT', '最终回复翻译（中文）'),
        ('category', 'TEXT', '问题分类（1-1/1-2/2-1/2-2）'),
        ('category_reason', 'TEXT', '分类原因说明'),
        ('difference_analysis', 'TEXT', '差异分析结果'),
        ('status', 'TEXT', '分析状态（pending/completed/failed）'),
        ('created_at_ms', 'INTEGER', '创建时间戳'),
        ('completed_at_ms', 'INTEGER', '完成时间戳'),
        ('model_name', 'TEXT', '使用的LLM模型名称'),
    ]

    for field, type_, desc in analysis_fields:
        row_cells = table2.add_row().cells
        row_cells[0].text = field
        row_cells[1].text = type_
        row_cells[2].text = desc
        for cell in row_cells:
            for paragraph in cell.paragraphs:
                for run in paragraph.runs:
                    set_chinese_font(run, '微软雅黑', 10)

    # ========== 5. API 接口 ==========
    add_heading_zh(doc, '五、API 接口说明', level=1)

    add_paragraph_zh(doc, '所有 API 请求需在 Header 中携带：X-API-Key: <your-api-key>')

    add_heading_zh(doc, '5.1 日志相关接口', level=2)

    table3 = doc.add_table(rows=1, cols=4)
    table3.style = 'Light Grid Accent 1'
    hdr_cells = table3.rows[0].cells
    hdr_cells[0].text = '接口'
    hdr_cells[1].text = '方法'
    hdr_cells[2].text = '描述'
    hdr_cells[3].text = '参数'

    for cell in hdr_cells:
        for paragraph in cell.paragraphs:
            for run in paragraph.runs:
                set_chinese_font(run, '微软雅黑', 11, bold=True)

    log_apis = [
        ('/health', 'GET', '健康检查', '-'),
        ('/v1/ingest', 'POST', '批量写入日志', 'events: 事件列表'),
        ('/v1/events', 'GET', '条件查询日志', 'q, app, env, level, trace_id, start_ms, end_ms'),
        ('/v1/traces/{trace_id}', 'GET', '查询 Trace 详情', 'trace_id'),
        ('/v1/traces/{trace_id}/timeline', 'GET', 'Trace 时间线', 'trace_id'),
        ('/v1/stats', 'GET', '统计信息', '-'),
        ('/v1/admin/cleanup', 'DELETE', '清理历史数据', 'keep_days'),
    ]

    for api, method, desc, params in log_apis:
        row_cells = table3.add_row().cells
        row_cells[0].text = api
        row_cells[1].text = method
        row_cells[2].text = desc
        row_cells[3].text = params
        for cell in row_cells:
            for paragraph in cell.paragraphs:
                for run in paragraph.runs:
                    set_chinese_font(run, '微软雅黑', 10)

    add_heading_zh(doc, '5.2 客诉分析接口', level=2)

    table4 = doc.add_table(rows=1, cols=4)
    table4.style = 'Light Grid Accent 1'
    hdr_cells = table4.rows[0].cells
    hdr_cells[0].text = '接口'
    hdr_cells[1].text = '方法'
    hdr_cells[2].text = '描述'
    hdr_cells[3].text = '参数'

    for cell in hdr_cells:
        for paragraph in cell.paragraphs:
            for run in paragraph.runs:
                set_chinese_font(run, '微软雅黑', 11, bold=True)

    analysis_apis = [
        ('/v1/analysis', 'POST', '创建客诉分析', 'event_id, customer_content, ai_reply, audit_reply, final_reply'),
        ('/v1/analysis/batch', 'POST', '批量创建分析', 'analysis_list: 分析请求列表'),
        ('/v1/analysis', 'GET', '查询分析列表', 'category, status, event_id, trace_id, start_ms, end_ms'),
        ('/v1/analysis/{id}', 'GET', '获取分析详情', 'analysis_id'),
        ('/v1/analysis/by-event/{event_id}', 'GET', '通过事件ID查询', 'event_id'),
        ('/v1/analysis-stats', 'GET', '分析统计', '-'),
        ('/v1/analysis/{id}', 'DELETE', '删除分析', 'analysis_id'),
    ]

    for api, method, desc, params in analysis_apis:
        row_cells = table4.add_row().cells
        row_cells[0].text = api
        row_cells[1].text = method
        row_cells[2].text = desc
        row_cells[3].text = params
        for cell in row_cells:
            for paragraph in cell.paragraphs:
                for run in paragraph.runs:
                    set_chinese_font(run, '微软雅黑', 10)

    # ========== 6. 配置说明 ==========
    add_heading_zh(doc, '六、配置说明', level=1)

    add_heading_zh(doc, '6.1 环境变量', level=2)

    table5 = doc.add_table(rows=1, cols=3)
    table5.style = 'Light Grid Accent 1'
    hdr_cells = table5.rows[0].cells
    hdr_cells[0].text = '变量名'
    hdr_cells[1].text = '默认值'
    hdr_cells[2].text = '说明'

    for cell in hdr_cells:
        for paragraph in cell.paragraphs:
            for run in paragraph.runs:
                set_chinese_font(run, '微软雅黑', 11, bold=True)

    env_vars = [
        ('TRACE_API_KEY', 'trace-dev-key', 'API 认证密钥'),
        ('TRACE_DB_PATH', 'data/tracehub.db', 'SQLite 数据库路径'),
        ('TRACE_STORAGE_BACKEND', 'sqlite', '存储后端（sqlite/postgres）'),
        ('TRACE_PG_DSN', '', 'PostgreSQL 连接字符串'),
        ('ARK_API_KEY', '', '火山引擎 Ark API Key（客诉分析）'),
        ('ARK_MODEL', 'doubao-seed-1-8-251228', 'LLM 模型名称'),
        ('ARK_BASE_URL', 'https://ark.cn-beijing.volces.com/api/v3/chat/completions', 'Ark API 地址'),
    ]

    for var, default, desc in env_vars:
        row_cells = table5.add_row().cells
        row_cells[0].text = var
        row_cells[1].text = default
        row_cells[2].text = desc
        for cell in row_cells:
            for paragraph in cell.paragraphs:
                for run in paragraph.runs:
                    set_chinese_font(run, '微软雅黑', 10)

    # ========== 7. 部署指南 ==========
    add_heading_zh(doc, '七、部署指南', level=1)

    add_heading_zh(doc, '7.1 环境要求', level=2)

    requirements = [
        'Python 3.9+',
        '依赖包：fastapi, uvicorn, pydantic, httpx, psycopg (可选), python-docx (文档生成)',
    ]

    for req in requirements:
        p = doc.add_paragraph(style='List Bullet')
        run = p.add_run(req)
        set_chinese_font(run, '微软雅黑', 11)

    add_heading_zh(doc, '7.2 启动服务 (SQLite)', level=2)

    add_paragraph_zh(doc, 'Windows 环境：')

    p = doc.add_paragraph()
    run = p.add_run("set TRACE_API_KEY=trace-dev-key\nuvicorn server.main:app --host 0.0.0.0 --port 9000 --reload")
    set_chinese_font(run, 'Consolas', 10)

    add_paragraph_zh(doc, 'Linux/Mac 环境：')

    p = doc.add_paragraph()
    run = p.add_run('TRACE_API_KEY="trace-dev-key" uvicorn server.main:app --host 0.0.0.0 --port 9000 --reload')
    set_chinese_font(run, 'Consolas', 10)

    add_heading_zh(doc, '7.3 启动服务 (PostgreSQL)', level=2)

    p = doc.add_paragraph()
    run = p.add_run("""set TRACE_STORAGE_BACKEND=postgres
set TRACE_PG_DSN=postgresql://user:pass@127.0.0.1:5432/tracehub
set TRACE_API_KEY=trace-dev-key
uvicorn server.main:app --host 0.0.0.0 --port 9000""")
    set_chinese_font(run, 'Consolas', 10)

    add_heading_zh(doc, '7.4 访问界面', level=2)

    add_paragraph_zh(doc, '服务启动后，打开浏览器访问：')

    p = doc.add_paragraph()
    run = p.add_run('http://127.0.0.1:9000')
    set_chinese_font(run, 'Consolas', 11)

    add_paragraph_zh(doc, '客诉分析界面：')

    p = doc.add_paragraph()
    run = p.add_run('http://127.0.0.1:9000/analysis.html')
    set_chinese_font(run, 'Consolas', 11)

    # ========== 8. SDK 使用示例 ==========
    add_heading_zh(doc, '八、SDK 使用示例', level=1)

    add_paragraph_zh(doc, '基础日志记录：')

    code1 = '''from sdk.trace_logger import TraceLogger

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
)'''

    p = doc.add_paragraph()
    run = p.add_run(code1)
    set_chinese_font(run, 'Consolas', 9)

    add_paragraph_zh(doc, '分布式追踪（Span）：')

    code2 = '''# 使用 Span 追踪操作
with logger.span("checkout", fields={"order_id": "456"}) as ctx:
    logger.log(
        name="payment.process",
        trace_id=ctx["trace_id"],
        span_id=ctx["span_id"],
    )
    # 其他操作...
    logger.log(
        name="payment.success",
        trace_id=ctx["trace_id"],
        span_id=ctx["span_id"],
    )'''

    p = doc.add_paragraph()
    run = p.add_run(code2)
    set_chinese_font(run, 'Consolas', 9)

    # ========== 9. 总结 ==========
    add_heading_zh(doc, '九、总结', level=1)

    add_paragraph_zh(doc,
        'TraceHub 是一个功能完善的日志追踪系统，具备以下优势：')

    summary_points = [
        '轻量级部署：默认使用 SQLite，无需额外数据库服务',
        '高性能：WAL 模式、批量写入、异步上报',
        '易扩展：支持切换到 PostgreSQL 应对大规模场景',
        '智能化：集成 LLM 实现客诉自动分类和分析',
        '安全可靠：字段脱敏、API 认证、采样控制',
        '界面友好：提供清晰的日志查询和 Trace 可视化',
    ]

    for point in summary_points:
        p = doc.add_paragraph(style='List Bullet')
        run = p.add_run(point)
        set_chinese_font(run, '微软雅黑', 11)

    # 保存文档
    output_path = 'TraceHub系统说明文档.docx'
    doc.save(output_path)
    print(f'文档已生成：{output_path}')


if __name__ == '__main__':
    main()
