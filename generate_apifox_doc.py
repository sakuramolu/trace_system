#!/usr/bin/env python3
"""生成 Apifox 格式的 Word API 文档"""

from docx import Document
from docx.shared import Pt
from docx.enum.text import WD_ALIGN_PARAGRAPH

def main():
    doc = Document()

    # 标题
    title = doc.add_heading('TraceHub API 接口文档（Apifox 格式）', 0)
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER

    # 基础信息
    doc.add_heading('基础信息', 1)
    table = doc.add_table(rows=5, cols=2)
    table.style = 'Light Grid Accent 1'
    table.rows[0].cells[0].text = '项目名称'
    table.rows[0].cells[1].text = 'TraceHub 日志追踪与分析系统'
    table.rows[1].cells[0].text = '版本'
    table.rows[1].cells[1].text = '1.1.0'
    table.rows[2].cells[0].text = 'Base URL'
    table.rows[2].cells[1].text = 'http://43.106.142.12:8001'
    table.rows[3].cells[0].text = '认证方式'
    table.rows[3].cells[1].text = 'API Key (Header: X-API-Key)'
    table.rows[4].cells[0].text = 'Content-Type'
    table.rows[4].cells[1].text = 'application/json'

    doc.add_page_break()

    # 接口目录
    doc.add_heading('接口目录', 1)
    interfaces = [
        ('1. 健康检查', '/health'),
        ('2. 日志摄入', '/v1/ingest'),
        ('3. 日志查询', '/v1/events'),
        ('4. 追踪详情', '/v1/traces/{trace_id}'),
        ('5. 追踪时间线', '/v1/traces/{trace_id}/timeline'),
        ('6. 系统统计', '/v1/stats'),
        ('7. 数据清理', '/v1/admin/cleanup'),
        ('8. 客诉分析', '/v1/analysis'),
        ('9. 批量客诉分析', '/v1/analysis/batch'),
        ('10. 查询分析结果', '/v1/analysis'),
        ('11. 获取分析详情', '/v1/analysis/{analysis_id}'),
        ('12. 分析统计', '/v1/analysis-stats'),
        ('13. 删除分析', '/v1/analysis/{analysis_id}'),
        ('14. 通用分析类型', '/v2/analysis/types'),
        ('15. 通用分析', '/v2/analysis'),
        ('16. 批量通用分析', '/v2/analysis/batch'),
    ]
    for name, path in interfaces:
        doc.add_paragraph(f'{name}: {path}', style='List Number')

    doc.add_page_break()

    # 1. 健康检查
    doc.add_heading('1. 健康检查', 1)
    table = doc.add_table(rows=3, cols=2)
    table.style = 'Light Grid Accent 1'
    table.rows[0].cells[0].text = '接口地址'
    table.rows[0].cells[1].text = 'GET /health'
    table.rows[1].cells[0].text = '认证要求'
    table.rows[1].cells[1].text = '否'
    table.rows[2].cells[0].text = '说明'
    table.rows[2].cells[1].text = '检查服务健康状态'

    doc.add_paragraph('响应参数:')
    table = doc.add_table(rows=3, cols=4)
    table.style = 'Light Grid Accent 1'
    table.rows[0].cells[0].text = '参数名'
    table.rows[0].cells[1].text = '类型'
    table.rows[0].cells[2].text = '必填'
    table.rows[0].cells[3].text = '说明'
    table.rows[1].cells[0].text = 'ok'
    table.rows[1].cells[1].text = 'boolean'
    table.rows[1].cells[2].text = '是'
    table.rows[1].cells[3].text = '服务状态'
    table.rows[2].cells[0].text = 'ts_ms'
    table.rows[2].cells[1].text = 'integer'
    table.rows[2].cells[2].text = '是'
    table.rows[2].cells[3].text = '当前时间戳'

    doc.add_paragraph('响应示例:')
    code = doc.add_paragraph()
    code.style = 'Intense Quote'
    code.add_run('{\n  "ok": true,\n  "ts_ms": 1704067200000\n}')

    # 2. 日志摄入
    doc.add_page_break()
    doc.add_heading('2. 日志摄入', 1)
    table = doc.add_table(rows=4, cols=2)
    table.style = 'Light Grid Accent 1'
    table.rows[0].cells[0].text = '接口地址'
    table.rows[0].cells[1].text = 'POST /v1/ingest'
    table.rows[1].cells[0].text = '认证要求'
    table.rows[1].cells[1].text = '是 (X-API-Key)'
    table.rows[2].cells[0].text = 'Content-Type'
    table.rows[2].cells[1].text = 'application/json'
    table.rows[3].cells[0].text = '说明'
    table.rows[3].cells[1].text = '批量摄入日志事件'

    doc.add_paragraph('请求头:')
    table = doc.add_table(rows=2, cols=2)
    table.style = 'Light Grid Accent 1'
    table.rows[0].cells[0].text = '参数名'
    table.rows[0].cells[1].text = '说明'
    table.rows[1].cells[0].text = 'X-API-Key'
    table.rows[1].cells[1].text = 'API 认证密钥'

    doc.add_paragraph('请求参数:')
    table = doc.add_table(rows=2, cols=4)
    table.style = 'Light Grid Accent 1'
    table.rows[0].cells[0].text = '参数名'
    table.rows[0].cells[1].text = '类型'
    table.rows[0].cells[2].text = '必填'
    table.rows[0].cells[3].text = '说明'
    table.rows[1].cells[0].text = 'events'
    table.rows[1].cells[1].text = 'array'
    table.rows[1].cells[2].text = '是'
    table.rows[1].cells[3].text = '事件列表'

    doc.add_paragraph('EventIn 对象:')
    table = doc.add_table(rows=14, cols=4)
    table.style = 'Light Grid Accent 1'
    table.rows[0].cells[0].text = '参数名'
    table.rows[0].cells[1].text = '类型'
    table.rows[0].cells[2].text = '必填'
    table.rows[0].cells[3].text = '说明'

    event_fields = [
        ('id', 'string', '否', '事件ID'),
        ('ts_ms', 'integer', '否', '时间戳(毫秒)'),
        ('app', 'string', '否', '应用名称'),
        ('env', 'string', '否', '环境'),
        ('level', 'string', '否', '日志级别'),
        ('trace_id', 'string', '否', '追踪ID'),
        ('span_id', 'string', '否', '跨度ID'),
        ('parent_span_id', 'string', '否', '父跨度ID'),
        ('name', 'string', '是', '事件名称'),
        ('message', 'string', '否', '消息内容'),
        ('status', 'string', '否', '状态'),
        ('duration_ms', 'float', '否', '持续时间'),
        ('tags', 'object', '否', '标签'),
    ]
    for i, (field, type_, required, desc) in enumerate(event_fields, 1):
        table.rows[i].cells[0].text = field
        table.rows[i].cells[1].text = type_
        table.rows[i].cells[2].text = required
        table.rows[i].cells[3].text = desc

    doc.add_paragraph('请求示例:')
    code = doc.add_paragraph()
    code.style = 'Intense Quote'
    code.add_run('{\n  "events": [{\n    "app": "game-server",\n    "name": "user_login",\n    "message": "用户登录成功",\n    "level": "INFO",\n    "trace_id": "trace-001"\n  }]\n}')

    # 3. 日志查询
    doc.add_page_break()
    doc.add_heading('3. 日志查询', 1)
    table = doc.add_table(rows=3, cols=2)
    table.style = 'Light Grid Accent 1'
    table.rows[0].cells[0].text = '接口地址'
    table.rows[0].cells[1].text = 'GET /v1/events'
    table.rows[1].cells[0].text = '认证要求'
    table.rows[1].cells[1].text = '是 (X-API-Key)'
    table.rows[2].cells[0].text = '说明'
    table.rows[2].cells[1].text = '查询日志事件列表'

    doc.add_paragraph('查询参数:')
    table = doc.add_table(rows=10, cols=4)
    table.style = 'Light Grid Accent 1'
    table.rows[0].cells[0].text = '参数名'
    table.rows[0].cells[1].text = '类型'
    table.rows[0].cells[2].text = '必填'
    table.rows[0].cells[3].text = '说明'

    params = [
        ('q', 'string', '否', '搜索关键词'),
        ('app', 'string', '否', '应用名称'),
        ('env', 'string', '否', '环境'),
        ('level', 'string', '否', '日志级别'),
        ('trace_id', 'string', '否', '追踪ID'),
        ('start_ms', 'integer', '否', '开始时间戳'),
        ('end_ms', 'integer', '否', '结束时间戳'),
        ('limit', 'integer', '否', '返回数量(1-1000)'),
        ('offset', 'integer', '否', '偏移量'),
    ]
    for i, (param, type_, required, desc) in enumerate(params, 1):
        table.rows[i].cells[0].text = param
        table.rows[i].cells[1].text = type_
        table.rows[i].cells[2].text = required
        table.rows[i].cells[3].text = desc

    # 4. 追踪详情
    doc.add_page_break()
    doc.add_heading('4. 追踪详情', 1)
    table = doc.add_table(rows=3, cols=2)
    table.style = 'Light Grid Accent 1'
    table.rows[0].cells[0].text = '接口地址'
    table.rows[0].cells[1].text = 'GET /v1/traces/{trace_id}'
    table.rows[1].cells[0].text = '认证要求'
    table.rows[1].cells[1].text = '是 (X-API-Key)'
    table.rows[2].cells[0].text = '说明'
    table.rows[2].cells[1].text = '获取指定追踪ID的所有事件'

    doc.add_paragraph('路径参数:')
    table = doc.add_table(rows=2, cols=4)
    table.style = 'Light Grid Accent 1'
    table.rows[0].cells[0].text = '参数名'
    table.rows[0].cells[1].text = '类型'
    table.rows[0].cells[2].text = '必填'
    table.rows[0].cells[3].text = '说明'
    table.rows[1].cells[0].text = 'trace_id'
    table.rows[1].cells[1].text = 'string'
    table.rows[1].cells[2].text = '是'
    table.rows[1].cells[3].text = '追踪ID'

    # 5. 客诉分析
    doc.add_page_break()
    doc.add_heading('5. 客诉分析', 1)
    table = doc.add_table(rows=4, cols=2)
    table.style = 'Light Grid Accent 1'
    table.rows[0].cells[0].text = '接口地址'
    table.rows[0].cells[1].text = 'POST /v1/analysis'
    table.rows[1].cells[0].text = '认证要求'
    table.rows[1].cells[1].text = '是 (X-API-Key)'
    table.rows[2].cells[0].text = 'Content-Type'
    table.rows[2].cells[1].text = 'application/json'
    table.rows[3].cells[0].text = '说明'
    table.rows[3].cells[1].text = '创建客诉分析任务'

    doc.add_paragraph('请求参数:')
    table = doc.add_table(rows=6, cols=4)
    table.style = 'Light Grid Accent 1'
    table.rows[0].cells[0].text = '参数名'
    table.rows[0].cells[1].text = '类型'
    table.rows[0].cells[2].text = '必填'
    table.rows[0].cells[3].text = '说明'

    analysis_fields = [
        ('event_id', 'string', '是', '事件ID'),
        ('customer_content', 'string', '是', '客户内容'),
        ('ai_reply', 'string', '是', 'AI回复'),
        ('audit_reply', 'string', '否', '审核回复'),
        ('final_reply', 'string', '是', '最终回复'),
    ]
    for i, (field, type_, required, desc) in enumerate(analysis_fields, 1):
        table.rows[i].cells[0].text = field
        table.rows[i].cells[1].text = type_
        table.rows[i].cells[2].text = required
        table.rows[i].cells[3].text = desc

    doc.add_paragraph('请求示例:')
    code = doc.add_paragraph()
    code.style = 'Intense Quote'
    code.add_run('{\n  "event_id": "evt-001",\n  "customer_content": "游戏无法登录",\n  "ai_reply": "请检查网络",\n  "audit_reply": "",\n  "final_reply": "已修复服务器"\n}')

    doc.add_paragraph('响应参数:')
    table = doc.add_table(rows=5, cols=4)
    table.style = 'Light Grid Accent 1'
    table.rows[0].cells[0].text = '参数名'
    table.rows[0].cells[1].text = '类型'
    table.rows[0].cells[2].text = '必填'
    table.rows[0].cells[3].text = '说明'
    table.rows[1].cells[0].text = 'ok'
    table.rows[1].cells[1].text = 'boolean'
    table.rows[1].cells[2].text = '是'
    table.rows[1].cells[3].text = '操作状态'
    table.rows[2].cells[0].text = 'analysis_id'
    table.rows[2].cells[1].text = 'string'
    table.rows[2].cells[2].text = '是'
    table.rows[2].cells[3].text = '分析ID'
    table.rows[3].cells[0].text = 'status'
    table.rows[3].cells[1].text = 'string'
    table.rows[3].cells[2].text = '是'
    table.rows[3].cells[3].text = '分析状态'
    table.rows[4].cells[0].text = 'category'
    table.rows[4].cells[1].text = 'string'
    table.rows[4].cells[2].text = '是'
    table.rows[4].cells[3].text = '问题分类'

    # 6. 通用分析
    doc.add_page_break()
    doc.add_heading('6. 通用分析', 1)
    table = doc.add_table(rows=4, cols=2)
    table.style = 'Light Grid Accent 1'
    table.rows[0].cells[0].text = '接口地址'
    table.rows[0].cells[1].text = 'POST /v2/analysis'
    table.rows[1].cells[0].text = '认证要求'
    table.rows[1].cells[1].text = '是 (X-API-Key)'
    table.rows[2].cells[0].text = 'Content-Type'
    table.rows[2].cells[1].text = 'application/json'
    table.rows[3].cells[0].text = '说明'
    table.rows[3].cells[1].text = '创建通用分析（支持灵活JSON输入）'

    doc.add_paragraph('请求参数:')
    table = doc.add_table(rows=5, cols=4)
    table.style = 'Light Grid Accent 1'
    table.rows[0].cells[0].text = '参数名'
    table.rows[0].cells[1].text = '类型'
    table.rows[0].cells[2].text = '必填'
    table.rows[0].cells[3].text = '说明'

    generic_fields = [
        ('analysis_type', 'string', '是', '分析类型: complaint/classification/translation'),
        ('input_data', 'object', '是', '输入数据(JSON对象)'),
        ('trace_id', 'string', '否', '追踪ID'),
        ('save_to_log', 'boolean', '否', '是否保存日志'),
    ]
    for i, (field, type_, required, desc) in enumerate(generic_fields, 1):
        table.rows[i].cells[0].text = field
        table.rows[i].cells[1].text = type_
        table.rows[i].cells[2].text = required
        table.rows[i].cells[3].text = desc

    doc.add_paragraph('请求示例 - 客诉分析:')
    code = doc.add_paragraph()
    code.style = 'Intense Quote'
    code.add_run('{\n  "analysis_type": "complaint",\n  "input_data": {\n    "customer_content": "游戏无法登录",\n    "ai_reply": "请检查网络",\n    "final_reply": "已修复服务器"\n  },\n  "trace_id": "trace-001",\n  "save_to_log": true\n}')

    doc.add_paragraph('请求示例 - 内容分类:')
    code = doc.add_paragraph()
    code.style = 'Intense Quote'
    code.add_run('{\n  "analysis_type": "classification",\n  "input_data": {\n    "content": "充值未到账",\n    "categories": ["支付问题", "技术问题"]\n  }\n}')

    doc.add_paragraph('响应参数:')
    table = doc.add_table(rows=8, cols=4)
    table.style = 'Light Grid Accent 1'
    table.rows[0].cells[0].text = '参数名'
    table.rows[0].cells[1].text = '类型'
    table.rows[0].cells[2].text = '必填'
    table.rows[0].cells[3].text = '说明'

    resp_fields = [
        ('ok', 'boolean', '是', '操作状态'),
        ('analysis_id', 'string', '是', '分析ID'),
        ('analysis_type', 'string', '是', '分析类型'),
        ('status', 'string', '是', '分析状态'),
        ('category', 'string', '是', '分类结果'),
        ('category_code', 'string', '否', '分类代码'),
        ('results', 'object', '是', '详细结果'),
    ]
    for i, (field, type_, required, desc) in enumerate(resp_fields, 1):
        table.rows[i].cells[0].text = field
        table.rows[i].cells[1].text = type_
        table.rows[i].cells[2].text = required
        table.rows[i].cells[3].text = desc

    # 7. 批量通用分析
    doc.add_page_break()
    doc.add_heading('7. 批量通用分析', 1)
    table = doc.add_table(rows=4, cols=2)
    table.style = 'Light Grid Accent 1'
    table.rows[0].cells[0].text = '接口地址'
    table.rows[0].cells[1].text = 'POST /v2/analysis/batch'
    table.rows[1].cells[0].text = '认证要求'
    table.rows[1].cells[1].text = '是 (X-API-Key)'
    table.rows[2].cells[0].text = 'Content-Type'
    table.rows[2].cells[1].text = 'application/json'
    table.rows[3].cells[0].text = '说明'
    table.rows[3].cells[1].text = '批量执行通用分析'

    doc.add_paragraph('请求参数:')
    table = doc.add_table(rows=4, cols=4)
    table.style = 'Light Grid Accent 1'
    table.rows[0].cells[0].text = '参数名'
    table.rows[0].cells[1].text = '类型'
    table.rows[0].cells[2].text = '必填'
    table.rows[0].cells[3].text = '说明'
    table.rows[1].cells[0].text = 'analysis_type'
    table.rows[1].cells[1].text = 'string'
    table.rows[1].cells[2].text = '是'
    table.rows[1].cells[3].text = '分析类型'
    table.rows[2].cells[0].text = 'items'
    table.rows[2].cells[1].text = 'array'
    table.rows[2].cells[2].text = '是'
    table.rows[2].cells[3].text = '批量输入数据'
    table.rows[3].cells[0].text = 'save_to_log'
    table.rows[3].cells[1].text = 'boolean'
    table.rows[3].cells[2].text = '否'
    table.rows[3].cells[3].text = '是否保存日志'

    # 8. 通用分析类型
    doc.add_page_break()
    doc.add_heading('8. 通用分析类型', 1)
    table = doc.add_table(rows=3, cols=2)
    table.style = 'Light Grid Accent 1'
    table.rows[0].cells[0].text = '接口地址'
    table.rows[0].cells[1].text = 'GET /v2/analysis/types'
    table.rows[1].cells[0].text = '认证要求'
    table.rows[1].cells[1].text = '是 (X-API-Key)'
    table.rows[2].cells[0].text = '说明'
    table.rows[2].cells[1].text = '获取所有可用的分析类型'

    # 附录
    doc.add_page_break()
    doc.add_heading('附录 A: 状态码说明', 1)
    table = doc.add_table(rows=6, cols=2)
    table.style = 'Light Grid Accent 1'
    table.rows[0].cells[0].text = '状态码'
    table.rows[0].cells[1].text = '说明'

    codes = [
        ('200', '请求成功'),
        ('401', '认证失败 - API Key 无效'),
        ('404', '资源不存在'),
        ('422', '请求参数错误'),
        ('503', '服务不可用 - Analyzer 未配置'),
    ]
    for i, (code, desc) in enumerate(codes, 1):
        table.rows[i].cells[0].text = code
        table.rows[i].cells[1].text = desc

    doc.add_heading('附录 B: 环境变量', 1)
    table = doc.add_table(rows=7, cols=3)
    table.style = 'Light Grid Accent 1'
    table.rows[0].cells[0].text = '变量名'
    table.rows[0].cells[1].text = '默认值'
    table.rows[0].cells[2].text = '说明'

    envs = [
        ('TRACE_API_KEY', 'trace-dev-key', 'API 认证密钥'),
        ('ARK_API_KEY', '""', '火山引擎 API Key'),
        ('ARK_BASE_URL', 'https://ark.cn-beijing...', '火山引擎地址'),
        ('ARK_MODEL', 'doubao-seed-1-8-251228', '默认模型'),
        ('TRACE_DB_PATH', 'data/tracehub.db', '数据库路径'),
        ('TRACE_STORAGE_BACKEND', 'sqlite', '存储后端'),
    ]
    for i, (var, default, desc) in enumerate(envs, 1):
        table.rows[i].cells[0].text = var
        table.rows[i].cells[1].text = default
        table.rows[i].cells[2].text = desc

    doc.add_heading('附录 C: cURL 示例', 1)

    doc.add_paragraph('健康检查:')
    code = doc.add_paragraph()
    code.style = 'Intense Quote'
    code.add_run('curl http://43.106.142.12:8001/health')

    doc.add_paragraph('日志摄入:')
    code = doc.add_paragraph()
    code.style = 'Intense Quote'
    code.add_run('curl -X POST http://43.106.142.12:8001/v1/ingest -H "X-API-Key: trace-dev-key" -H "Content-Type: application/json" -d \'{"events":[{"app":"test","name":"event","message":"test"}]}\'')

    doc.add_paragraph('客诉分析:')
    code = doc.add_paragraph()
    code.style = 'Intense Quote'
    code.add_run('curl -X POST http://43.106.142.12:8001/v1/analysis -H "X-API-Key: trace-dev-key" -H "Content-Type: application/json" -d \'{"event_id":"evt-001","customer_content":"问题描述","ai_reply":"AI回复","final_reply":"最终回复"}\'')

    doc.add_paragraph('通用分析:')
    code = doc.add_paragraph()
    code.style = 'Intense Quote'
    code.add_run('curl -X POST http://43.106.142.12:8001/v2/analysis -H "X-API-Key: trace-dev-key" -H "Content-Type: application/json" -d \'{"analysis_type":"complaint","input_data":{"customer_content":"问题","ai_reply":"回复","final_reply":"最终"}}\'')

    # 保存
    doc.save('TraceHub_Apifox_API文档.docx')
    print('Word文档已生成: TraceHub_Apifox_API文档.docx')

if __name__ == '__main__':
    main()
EOF