#!/usr/bin/env python3
"""
游戏客诉支持迁移脚本
为 cs_analysis_log 表添加游戏客诉相关的字段和索引
"""

import psycopg

DB_CONFIG = {
    "host": "43.106.142.12",
    "port": "5432",
    "dbname": "postgres",
    "user": "fb_webhook",
    "password": "qingci123",
}

MIGRATION_SQL = """
-- ==================== 游戏客诉相关字段 ====================

-- 1. 添加消息发送者角色字段（客服/玩家/AI）
ALTER TABLE cs_analysis_log 
ADD COLUMN IF NOT EXISTS sender_role VARCHAR(32);
COMMENT ON COLUMN cs_analysis_log.sender_role IS '消息发送者角色：agent(客服), player(玩家), ai(AI助手), system(系统)';

-- 2. 添加游戏相关信息
ALTER TABLE cs_analysis_log 
ADD COLUMN IF NOT EXISTS game_id VARCHAR(64);
COMMENT ON COLUMN cs_analysis_log.game_id IS '游戏ID';

ALTER TABLE cs_analysis_log 
ADD COLUMN IF NOT EXISTS game_name VARCHAR(128);
COMMENT ON COLUMN cs_analysis_log.game_name IS '游戏名称';

ALTER TABLE cs_analysis_log 
ADD COLUMN IF NOT EXISTS game_server_id VARCHAR(64);
COMMENT ON COLUMN cs_analysis_log.game_server_id IS '游戏服务器ID';

ALTER TABLE cs_analysis_log 
ADD COLUMN IF NOT EXISTS game_server_name VARCHAR(128);
COMMENT ON COLUMN cs_analysis_log.game_server_name IS '游戏服务器名称';

-- 3. 玩家信息扩展
ALTER TABLE cs_analysis_log 
ADD COLUMN IF NOT EXISTS player_id VARCHAR(64);
COMMENT ON COLUMN cs_analysis_log.player_id IS '玩家唯一ID';

ALTER TABLE cs_analysis_log 
ADD COLUMN IF NOT EXISTS player_nickname VARCHAR(128);
COMMENT ON COLUMN cs_analysis_log.player_nickname IS '玩家昵称';

ALTER TABLE cs_analysis_log 
ADD COLUMN IF NOT EXISTS player_level INTEGER;
COMMENT ON COLUMN cs_analysis_log.player_level IS '玩家等级';

ALTER TABLE cs_analysis_log 
ADD COLUMN IF NOT EXISTS player_vip_level INTEGER;
COMMENT ON COLUMN cs_analysis_log.player_vip_level IS '玩家VIP等级';

ALTER TABLE cs_analysis_log 
ADD COLUMN IF NOT EXISTS player_registration_time TIMESTAMP WITH TIME ZONE;
COMMENT ON COLUMN cs_analysis_log.player_registration_time IS '玩家注册时间';

ALTER TABLE cs_analysis_log 
ADD COLUMN IF NOT EXISTS player_total_recharge DECIMAL(15,2);
COMMENT ON COLUMN cs_analysis_log.player_total_recharge IS '玩家累计充值金额';

-- 4. 客服信息
ALTER TABLE cs_analysis_log 
ADD COLUMN IF NOT EXISTS agent_id VARCHAR(64);
COMMENT ON COLUMN cs_analysis_log.agent_id IS '客服ID';

ALTER TABLE cs_analysis_log 
ADD COLUMN IF NOT EXISTS agent_name VARCHAR(128);
COMMENT ON COLUMN cs_analysis_log.agent_name IS '客服姓名';

ALTER TABLE cs_analysis_log 
ADD COLUMN IF NOT EXISTS agent_group VARCHAR(64);
COMMENT ON COLUMN cs_analysis_log.agent_group IS '客服分组/技能组';

-- 5. 客诉分类信息
ALTER TABLE cs_analysis_log 
ADD COLUMN IF NOT EXISTS complaint_type VARCHAR(64);
COMMENT ON COLUMN cs_analysis_log.complaint_type IS '客诉类型：充值问题, 账号问题, 游戏BUG, 投诉建议, 其他';

ALTER TABLE cs_analysis_log 
ADD COLUMN IF NOT EXISTS complaint_subtype VARCHAR(64);
COMMENT ON COLUMN cs_analysis_log.complaint_subtype IS '客诉子类型';

ALTER TABLE cs_analysis_log 
ADD COLUMN IF NOT EXISTS complaint_severity VARCHAR(16);
COMMENT ON COLUMN cs_analysis_log.complaint_severity IS '严重程度：low, medium, high, critical';

ALTER TABLE cs_analysis_log 
ADD COLUMN IF NOT EXISTS complaint_status VARCHAR(32);
COMMENT ON COLUMN cs_analysis_log.complaint_status IS '客诉状态：new, processing, resolved, closed, escalated';

-- 6. 订单/充值相关信息
ALTER TABLE cs_analysis_log 
ADD COLUMN IF NOT EXISTS order_id VARCHAR(64);
COMMENT ON COLUMN cs_analysis_log.order_id IS '订单ID';

ALTER TABLE cs_analysis_log 
ADD COLUMN IF NOT EXISTS order_amount DECIMAL(15,2);
COMMENT ON COLUMN cs_analysis_log.order_amount IS '订单金额';

ALTER TABLE cs_analysis_log 
ADD COLUMN IF NOT EXISTS order_status VARCHAR(32);
COMMENT ON COLUMN cs_analysis_log.order_status IS '订单状态';

-- 7. 对话内容分析字段
ALTER TABLE cs_analysis_log 
ADD COLUMN IF NOT EXISTS message_text TEXT;
COMMENT ON COLUMN cs_analysis_log.message_text IS '消息文本内容';

ALTER TABLE cs_analysis_log 
ADD COLUMN IF NOT EXISTS message_text_length INTEGER;
COMMENT ON COLUMN cs_analysis_log.message_text_length IS '消息文本长度';

ALTER TABLE cs_analysis_log 
ADD COLUMN IF NOT EXISTS has_attachment BOOLEAN DEFAULT FALSE;
COMMENT ON COLUMN cs_analysis_log.has_attachment IS '是否包含附件';

ALTER TABLE cs_analysis_log 
ADD COLUMN IF NOT EXISTS attachment_types VARCHAR(32)[];
COMMENT ON COLUMN cs_analysis_log.attachment_types IS '附件类型列表：image, video, file';

-- 8. AI 分析结果扩展
ALTER TABLE cs_analysis_log 
ADD COLUMN IF NOT EXISTS ai_analysis_result JSONB;
COMMENT ON COLUMN cs_analysis_log.ai_analysis_result IS 'AI分析结果：情感、意图、关键词等';

ALTER TABLE cs_analysis_log 
ADD COLUMN IF NOT EXISTS ai_suggested_reply TEXT;
COMMENT ON COLUMN cs_analysis_log.ai_suggested_reply IS 'AI建议回复';

ALTER TABLE cs_analysis_log 
ADD COLUMN IF NOT EXISTS ai_suggested_solution VARCHAR(64);
COMMENT ON COLUMN cs_analysis_log.ai_suggested_solution IS 'AI建议解决方案类型';

-- 9. 会话质量指标
ALTER TABLE cs_analysis_log 
ADD COLUMN IF NOT EXISTS response_time_ms INTEGER;
COMMENT ON COLUMN cs_analysis_log.response_time_ms IS '响应时间（毫秒）';

ALTER TABLE cs_analysis_log 
ADD COLUMN IF NOT EXISTS first_response_time_ms INTEGER;
COMMENT ON COLUMN cs_analysis_log.first_response_time_ms IS '首次响应时间';

ALTER TABLE cs_analysis_log 
ADD COLUMN IF NOT EXISTS resolution_time_ms INTEGER;
COMMENT ON COLUMN cs_analysis_log.resolution_time_ms IS '解决时间';

ALTER TABLE cs_analysis_log 
ADD COLUMN IF NOT EXISTS player_satisfaction_score INTEGER;
COMMENT ON COLUMN cs_analysis_log.player_satisfaction_score IS '玩家满意度评分 1-5';

-- 10. 标签系统
ALTER TABLE cs_analysis_log 
ADD COLUMN IF NOT EXISTS manual_tags VARCHAR(64)[];
COMMENT ON COLUMN cs_analysis_log.manual_tags IS '人工标签';

ALTER TABLE cs_analysis_log 
ADD COLUMN IF NOT EXISTS auto_tags VARCHAR(64)[];
COMMENT ON COLUMN cs_analysis_log.auto_tags IS '自动标签';

-- ==================== 创建新索引 ====================

-- 游戏相关索引
CREATE INDEX IF NOT EXISTS idx_cs_analysis_log_game 
    ON cs_analysis_log(game_id, event_timestamp DESC);

CREATE INDEX IF NOT EXISTS idx_cs_analysis_log_player 
    ON cs_analysis_log(player_id, event_timestamp DESC);

CREATE INDEX IF NOT EXISTS idx_cs_analysis_log_agent 
    ON cs_analysis_log(agent_id, event_timestamp DESC);

-- 角色索引
CREATE INDEX IF NOT EXISTS idx_cs_analysis_log_sender_role 
    ON cs_analysis_log(sender_role, event_timestamp DESC);

-- 客诉分类索引
CREATE INDEX IF NOT EXISTS idx_cs_analysis_log_complaint_type 
    ON cs_analysis_log(complaint_type, event_timestamp DESC);

CREATE INDEX IF NOT EXISTS idx_cs_analysis_log_complaint_status 
    ON cs_analysis_log(complaint_status, event_timestamp DESC);

CREATE INDEX IF NOT EXISTS idx_cs_analysis_log_severity 
    ON cs_analysis_log(complaint_severity, event_timestamp DESC);

-- 复合索引：游戏 + 客诉类型
CREATE INDEX IF NOT EXISTS idx_cs_analysis_log_game_complaint 
    ON cs_analysis_log(game_id, complaint_type, event_timestamp DESC);

-- 复合索引：客服 + 会话
CREATE INDEX IF NOT EXISTS idx_cs_analysis_log_agent_session 
    ON cs_analysis_log(agent_id, session_id, event_timestamp DESC);

-- 玩家满意度索引
CREATE INDEX IF NOT EXISTS idx_cs_analysis_log_satisfaction 
    ON cs_analysis_log(player_satisfaction_score, event_timestamp DESC);

-- AI分析结果 GIN 索引
CREATE INDEX IF NOT EXISTS idx_cs_analysis_log_ai_analysis_gin 
    ON cs_analysis_log USING GIN(ai_analysis_result jsonb_path_ops);

-- 标签数组 GIN 索引
CREATE INDEX IF NOT EXISTS idx_cs_analysis_log_manual_tags_gin 
    ON cs_analysis_log USING GIN(manual_tags);

CREATE INDEX IF NOT EXISTS idx_cs_analysis_log_auto_tags_gin 
    ON cs_analysis_log USING GIN(auto_tags);

-- 全文搜索索引（消息内容）
CREATE INDEX IF NOT EXISTS idx_cs_analysis_log_message_text_fts 
    ON cs_analysis_log USING GIN(
        to_tsvector('simple', coalesce(message_text, ''))
    );

-- ==================== 创建视图 ====================

-- 玩家会话统计视图
CREATE OR REPLACE VIEW v_player_session_stats AS
SELECT 
    player_id,
    player_nickname,
    game_id,
    game_name,
    COUNT(DISTINCT session_id) as total_sessions,
    COUNT(*) as total_messages,
    COUNT(*) FILTER (WHERE sender_role = 'player') as player_messages,
    COUNT(*) FILTER (WHERE sender_role = 'agent') as agent_messages,
    COUNT(*) FILTER (WHERE sender_role = 'ai') as ai_messages,
    AVG(response_time_ms) as avg_response_time,
    AVG(player_satisfaction_score) as avg_satisfaction,
    MAX(event_timestamp) as last_contact_time
FROM cs_analysis_log
WHERE player_id IS NOT NULL
GROUP BY player_id, player_nickname, game_id, game_name;

-- 客服工作统计视图
CREATE OR REPLACE VIEW v_agent_work_stats AS
SELECT 
    agent_id,
    agent_name,
    agent_group,
    COUNT(DISTINCT session_id) as handled_sessions,
    COUNT(*) as total_messages,
    AVG(response_time_ms) as avg_response_time,
    AVG(first_response_time_ms) as avg_first_response,
    AVG(player_satisfaction_score) as avg_satisfaction,
    COUNT(*) FILTER (WHERE complaint_status = 'resolved') as resolved_count
FROM cs_analysis_log
WHERE agent_id IS NOT NULL
GROUP BY agent_id, agent_name, agent_group;

-- 客诉类型统计视图
CREATE OR REPLACE VIEW v_complaint_type_stats AS
SELECT 
    game_id,
    game_name,
    complaint_type,
    complaint_subtype,
    complaint_severity,
    COUNT(*) as count,
    AVG(player_satisfaction_score) as avg_satisfaction,
    AVG(resolution_time_ms) as avg_resolution_time
FROM cs_analysis_log
WHERE complaint_type IS NOT NULL
GROUP BY game_id, game_name, complaint_type, complaint_subtype, complaint_severity;

-- ==================== 创建枚举类型检查约束 ====================

-- 注意：PostgreSQL 16+ 支持，低版本请使用 CHECK 约束
-- 发送者角色检查
ALTER TABLE cs_analysis_log 
ADD CONSTRAINT chk_sender_role 
CHECK (sender_role IS NULL OR sender_role IN ('agent', 'player', 'ai', 'system'));

-- 严重程度检查
ALTER TABLE cs_analysis_log 
ADD CONSTRAINT chk_complaint_severity 
CHECK (complaint_severity IS NULL OR complaint_severity IN ('low', 'medium', 'high', 'critical'));

-- 客诉状态检查
ALTER TABLE cs_analysis_log 
ADD CONSTRAINT chk_complaint_status 
CHECK (complaint_status IS NULL OR complaint_status IN ('new', 'processing', 'resolved', 'closed', 'escalated'));

-- ==================== 更新表注释 ====================
COMMENT ON TABLE cs_analysis_log IS '客服分析日志表 - 支持游戏客诉聊天对话数据存储与分析';
"""


def migrate():
    """执行迁移"""
    conn_str = f"host={DB_CONFIG['host']} port={DB_CONFIG['port']} dbname={DB_CONFIG['dbname']} user={DB_CONFIG['user']} password={DB_CONFIG['password']}"
    
    print("=" * 60)
    print("游戏客诉支持迁移脚本")
    print("=" * 60)
    print(f"\n连接到: {DB_CONFIG['host']}:{DB_CONFIG['port']}")
    
    try:
        with psycopg.connect(conn_str) as conn:
            print("✅ 连接成功！")
            print("\n执行迁移...")
            print("-" * 60)
            
            with conn.cursor() as cur:
                # 执行迁移 SQL
                cur.execute(MIGRATION_SQL)
                conn.commit()
                
                print("✅ 迁移完成！")
                print("-" * 60)
                
                # 验证新增字段
                cur.execute("""
                    SELECT column_name, data_type 
                    FROM information_schema.columns 
                    WHERE table_name = 'cs_analysis_log' 
                    AND column_name IN (
                        'sender_role', 'game_id', 'player_id', 'agent_id',
                        'complaint_type', 'complaint_status', 'message_text',
                        'ai_analysis_result', 'player_satisfaction_score'
                    )
                    ORDER BY ordinal_position;
                """)
                
                print("\n新增字段验证:")
                print(f"{'字段名':<30} {'数据类型':<30}")
                print("-" * 60)
                for row in cur.fetchall():
                    print(f"{row[0]:<30} {row[1]:<30}")
                
                # 验证索引
                cur.execute("""
                    SELECT indexname 
                    FROM pg_indexes 
                    WHERE tablename = 'cs_analysis_log'
                    AND indexname LIKE 'idx_cs_analysis_log_%'
                    ORDER BY indexname;
                """)
                
                indexes = cur.fetchall()
                print(f"\n\n索引总数: {len(indexes)}")
                print("\n游戏客诉相关索引:")
                for idx in indexes:
                    if any(x in idx[0] for x in ['game', 'player', 'agent', 'complaint', 'sender', 'satisfaction', 'ai_analysis', 'tags']):
                        print(f"  - {idx[0]}")
                
                # 验证视图
                cur.execute("""
                    SELECT viewname FROM pg_views 
                    WHERE schemaname = 'public' 
                    AND viewname LIKE 'v_%_stats';
                """)
                
                print("\n统计视图:")
                for row in cur.fetchall():
                    print(f"  - {row[0]}")
                
    except Exception as e:
        print(f"\n❌ 错误: {e}")
        raise


if __name__ == "__main__":
    migrate()
    print("\n" + "=" * 60)
    print("🎉 游戏客诉支持迁移完成！")
    print("=" * 60)
