#!/usr/bin/env python3
"""
创建 cs_analysis_log 表用于存储完整的日志数据
支持会话-消息-事件三层级结构，便于后续数据分析
"""

import psycopg

# 数据库连接配置
DB_CONFIG = {
    "host": "43.106.142.12",
    "port": "5432",
    "dbname": "postgres",  # 默认数据库，可根据需要修改
    "user": "fb_webhook",
    "password": "qingci123",
}

# 建表 SQL
CREATE_TABLE_SQL = """
-- 删除旧表（如果存在）
DROP TABLE IF EXISTS cs_analysis_log CASCADE;

-- 创建 cs_analysis_log 表
CREATE TABLE cs_analysis_log (
    -- ==================== 主键 ====================
    id BIGSERIAL PRIMARY KEY,
    
    -- ==================== 会话层级 (Session) ====================
    -- 会话ID：标识一次完整的对话/邮件来往
    session_id VARCHAR(128) NOT NULL,
    session_type VARCHAR(32),  -- 会话类型：email, chat, ticket 等
    session_start_time TIMESTAMP WITH TIME ZONE,
    session_end_time TIMESTAMP WITH TIME ZONE,
    session_status VARCHAR(32),  -- active, closed, pending 等
    
    -- ==================== 消息层级 (Message) ====================
    -- 消息ID：带顺序编号的ID，标识会话中的单条消息
    message_id VARCHAR(128) NOT NULL,
    message_seq INTEGER,  -- 消息在会话中的顺序号
    message_type VARCHAR(32),  -- incoming, outgoing, internal, system
    
    -- 消息元数据
    message_subject VARCHAR(512),
    message_from VARCHAR(256),
    message_to VARCHAR(256)[],
    message_cc VARCHAR(256)[],
    
    -- 消息时间
    message_created_at TIMESTAMP WITH TIME ZONE,
    message_received_at TIMESTAMP WITH TIME ZONE,
    message_sent_at TIMESTAMP WITH TIME ZONE,
    
    -- 消息内容摘要（完整内容可存外部存储）
    message_content_hash VARCHAR(64),  -- 内容哈希用于去重
    message_content_length INTEGER,
    message_language VARCHAR(16),
    
    -- ==================== 事件层级 (Event) ====================
    -- 事件ID：单条消息的处理过程，原子化事件
    event_id VARCHAR(128) NOT NULL,
    event_seq INTEGER,  -- 事件在消息处理中的顺序
    event_type VARCHAR(64) NOT NULL,  -- receive, parse, analyze, route, reply 等
    event_action VARCHAR(128),  -- 具体动作
    
    -- 事件时间（核心字段）
    event_timestamp TIMESTAMP WITH TIME ZONE NOT NULL,
    event_start_time TIMESTAMP WITH TIME ZONE,
    event_end_time TIMESTAMP WITH TIME ZONE,
    event_duration_ms INTEGER,  -- 事件耗时（毫秒）
    
    -- 事件状态
    event_status VARCHAR(32),  -- started, completed, failed, retrying
    event_error_code VARCHAR(64),
    event_error_message TEXT,
    
    -- ==================== 业务字段 ====================
    -- 应用信息
    app_name VARCHAR(64),
    app_version VARCHAR(32),
    app_environment VARCHAR(32),  -- prod, staging, dev
    
    -- 服务信息
    service_name VARCHAR(64),
    service_instance VARCHAR(128),
    service_host VARCHAR(256),
    
    -- 租户/客户信息
    tenant_id VARCHAR(64),
    customer_id VARCHAR(64),
    customer_email VARCHAR(256),
    
    -- 工单信息
    ticket_id VARCHAR(64),
    ticket_status VARCHAR(32),
    ticket_priority VARCHAR(16),
    
    -- ==================== 处理详情 ====================
    -- 处理组件/模块
    processor_module VARCHAR(64),
    processor_component VARCHAR(64),
    processor_method VARCHAR(128),
    
    -- AI/NLP 处理结果
    ai_model_name VARCHAR(64),
    ai_confidence_score DECIMAL(5,4),  -- 0.0000 - 1.0000
    ai_intent VARCHAR(64),
    ai_sentiment VARCHAR(16),  -- positive, negative, neutral
    ai_category VARCHAR(64),
    ai_tags VARCHAR(64)[],
    
    -- 路由决策
    route_target VARCHAR(64),
    route_rule_id VARCHAR(64),
    route_decision_reason TEXT,
    
    -- ==================== 性能指标 ====================
    -- 资源使用
    cpu_usage_ms INTEGER,
    memory_usage_mb INTEGER,
    io_read_bytes BIGINT,
    io_write_bytes BIGINT,
    
    -- 外部调用
    external_api_name VARCHAR(128),
    external_api_duration_ms INTEGER,
    external_api_status_code INTEGER,
    external_api_retry_count INTEGER DEFAULT 0,
    
    -- ==================== 扩展字段 ====================
    -- JSONB 字段存储灵活的数据结构
    event_payload JSONB,  -- 事件原始数据
    event_result JSONB,   -- 事件处理结果
    event_context JSONB,  -- 上下文信息
    custom_fields JSONB,  -- 自定义字段
    
    -- 原始日志（压缩存储）
    raw_log TEXT,
    
    -- ==================== 审计字段 ====================
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    created_by VARCHAR(64) DEFAULT 'system',
    updated_by VARCHAR(64) DEFAULT 'system',
    
    -- ==================== 数据质量标记 ====================
    is_test_data BOOLEAN DEFAULT FALSE,
    is_deleted BOOLEAN DEFAULT FALSE,
    data_source VARCHAR(32),  -- 数据来源
    
    -- ==================== 唯一约束 ====================
    CONSTRAINT uk_session_msg_event UNIQUE (session_id, message_id, event_id)
);

-- ==================== 索引设计 ====================

-- 1. 主查询索引：按时间范围查询
CREATE INDEX idx_cs_analysis_log_event_time 
    ON cs_analysis_log(event_timestamp DESC);

-- 2. 会话查询索引
CREATE INDEX idx_cs_analysis_log_session 
    ON cs_analysis_log(session_id, message_seq, event_seq);

-- 3. 消息查询索引
CREATE INDEX idx_cs_analysis_log_message 
    ON cs_analysis_log(message_id, event_seq);

-- 4. 复合查询索引：会话类型 + 时间
CREATE INDEX idx_cs_analysis_log_session_type_time 
    ON cs_analysis_log(session_type, event_timestamp DESC);

-- 5. 事件类型查询
CREATE INDEX idx_cs_analysis_log_event_type 
    ON cs_analysis_log(event_type, event_timestamp DESC);

-- 6. 状态查询
CREATE INDEX idx_cs_analysis_log_status 
    ON cs_analysis_log(event_status, event_timestamp DESC);

-- 7. 客户查询
CREATE INDEX idx_cs_analysis_log_customer 
    ON cs_analysis_log(customer_id, event_timestamp DESC);

-- 8. 工单查询
CREATE INDEX idx_cs_analysis_log_ticket 
    ON cs_analysis_log(ticket_id, event_timestamp DESC);

-- 9. 租户查询
CREATE INDEX idx_cs_analysis_log_tenant 
    ON cs_analysis_log(tenant_id, event_timestamp DESC);

-- 10. JSONB 字段 GIN 索引（用于灵活查询）
CREATE INDEX idx_cs_analysis_log_payload_gin 
    ON cs_analysis_log USING GIN(event_payload jsonb_path_ops);

CREATE INDEX idx_cs_analysis_log_context_gin 
    ON cs_analysis_log USING GIN(event_context jsonb_path_ops);

-- 11. 全文搜索索引（消息主题和内容）
CREATE INDEX idx_cs_analysis_log_fts 
    ON cs_analysis_log USING GIN(
        to_tsvector('simple', 
            coalesce(message_subject, '') || ' ' || 
            coalesce(event_error_message, '')
        )
    );

-- 12. 应用/服务查询
CREATE INDEX idx_cs_analysis_log_app_service 
    ON cs_analysis_log(app_name, service_name, event_timestamp DESC);

-- 13. AI 分析结果查询
CREATE INDEX idx_cs_analysis_log_ai_sentiment 
    ON cs_analysis_log(ai_sentiment, event_timestamp DESC);

CREATE INDEX idx_cs_analysis_log_ai_intent 
    ON cs_analysis_log(ai_intent, event_timestamp DESC);

-- ==================== 分区表设计（可选，大数据量时启用）====================
-- 按时间范围分区，每月一个分区
-- CREATE TABLE cs_analysis_log_y2024m01 PARTITION OF cs_analysis_log
--     FOR VALUES FROM ('2024-01-01') TO ('2024-02-01');

-- ==================== 注释说明 ====================
COMMENT ON TABLE cs_analysis_log IS '客服分析日志表，存储会话-消息-事件三层级完整日志数据';
COMMENT ON COLUMN cs_analysis_log.session_id IS '会话ID，标识一次完整的对话/邮件来往';
COMMENT ON COLUMN cs_analysis_log.message_id IS '消息ID，带顺序编号，标识会话中的单条消息';
COMMENT ON COLUMN cs_analysis_log.event_id IS '事件ID，标识单条消息处理过程中的原子化事件';
COMMENT ON COLUMN cs_analysis_log.event_payload IS 'JSONB格式存储事件原始数据';
COMMENT ON COLUMN cs_analysis_log.event_result IS 'JSONB格式存储事件处理结果';

-- ==================== 自动更新时间戳函数 ====================
CREATE OR REPLACE FUNCTION update_updated_at_column()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = CURRENT_TIMESTAMP;
    RETURN NEW;
END;
$$ language 'plpgsql';

CREATE TRIGGER update_cs_analysis_log_updated_at 
    BEFORE UPDATE ON cs_analysis_log 
    FOR EACH ROW 
    EXECUTE FUNCTION update_updated_at_column();
"""


def create_table():
    """连接到 PostgreSQL 并创建表"""
    conn_str = f"host={DB_CONFIG['host']} port={DB_CONFIG['port']} dbname={DB_CONFIG['dbname']} user={DB_CONFIG['user']} password={DB_CONFIG['password']}"
    
    print(f"正在连接到 PostgreSQL...")
    print(f"主机: {DB_CONFIG['host']}:{DB_CONFIG['port']}")
    print(f"用户: {DB_CONFIG['user']}")
    print(f"数据库: {DB_CONFIG['dbname']}")
    print("-" * 50)
    
    try:
        with psycopg.connect(conn_str) as conn:
            print("✅ 连接成功！")
            print("-" * 50)
            
            with conn.cursor() as cur:
                print("正在执行建表 SQL...")
                cur.execute(CREATE_TABLE_SQL)
                conn.commit()
                print("✅ 表 cs_analysis_log 创建成功！")
                print("-" * 50)
                
                # 验证表结构
                print("正在验证表结构...")
                cur.execute("""
                    SELECT column_name, data_type, is_nullable 
                    FROM information_schema.columns 
                    WHERE table_name = 'cs_analysis_log' 
                    ORDER BY ordinal_position;
                """)
                columns = cur.fetchall()
                print(f"\n表字段数量: {len(columns)}")
                print("\n主要字段列表:")
                print(f"{'字段名':<30} {'数据类型':<30} {'可空':<10}")
                print("-" * 70)
                for col in columns[:20]:  # 显示前20个字段
                    print(f"{col[0]:<30} {col[1]:<30} {col[2]:<10}")
                if len(columns) > 20:
                    print(f"... 还有 {len(columns) - 20} 个字段")
                
                # 验证索引
                cur.execute("""
                    SELECT indexname, indexdef 
                    FROM pg_indexes 
                    WHERE tablename = 'cs_analysis_log';
                """)
                indexes = cur.fetchall()
                print(f"\n\n索引数量: {len(indexes)}")
                print("\n索引列表:")
                for idx in indexes:
                    print(f"  - {idx[0]}")
                
    except psycopg.Error as e:
        print(f"❌ 数据库错误: {e}")
        raise
    except Exception as e:
        print(f"❌ 错误: {e}")
        raise


if __name__ == "__main__":
    create_table()
    print("\n" + "=" * 50)
    print("🎉 所有操作完成！")
    print("=" * 50)
