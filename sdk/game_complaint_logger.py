#!/usr/bin/env python3
"""
游戏客诉日志记录器
专门用于记录游戏客服系统中的聊天对话数据
支持客服/玩家/AI 三类角色
"""

import json
import time
import uuid
from dataclasses import dataclass, field, asdict
from datetime import datetime
from typing import Any, Dict, List, Optional, Union
from enum import Enum

import psycopg


class SenderRole(str, Enum):
    """消息发送者角色"""
    AGENT = "agent"      # 客服
    PLAYER = "player"    # 玩家
    AI = "ai"            # AI助手
    SYSTEM = "system"    # 系统


class ComplaintType(str, Enum):
    """客诉类型"""
    RECHARGE = "recharge"           # 充值问题
    ACCOUNT = "account"             # 账号问题
    GAME_BUG = "game_bug"           # 游戏BUG
    GAMEPLAY = "gameplay"           # 玩法咨询
    COMPLAINT = "complaint"         # 投诉建议
    CHEAT = "cheat"                 # 作弊举报
    OTHER = "other"                 # 其他


class ComplaintSeverity(str, Enum):
    """严重程度"""
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class ComplaintStatus(str, Enum):
    """客诉状态"""
    NEW = "new"
    PROCESSING = "processing"
    RESOLVED = "resolved"
    CLOSED = "closed"
    ESCALATED = "escalated"


@dataclass
class PlayerInfo:
    """玩家信息"""
    player_id: str
    nickname: Optional[str] = None
    level: Optional[int] = None
    vip_level: Optional[int] = None
    registration_time: Optional[datetime] = None
    total_recharge: Optional[float] = None
    email: Optional[str] = None


@dataclass
class AgentInfo:
    """客服信息"""
    agent_id: str
    name: Optional[str] = None
    group: Optional[str] = None  # 技能组


@dataclass
class GameInfo:
    """游戏信息"""
    game_id: str
    name: Optional[str] = None
    server_id: Optional[str] = None
    server_name: Optional[str] = None


@dataclass
class AIAnalysisResult:
    """AI分析结果"""
    sentiment: Optional[str] = None           # 情感：positive, negative, neutral
    sentiment_score: Optional[float] = None   # 情感分数 0-1
    intent: Optional[str] = None              # 意图
    intent_confidence: Optional[float] = None # 意图置信度
    keywords: List[str] = field(default_factory=list)
    category: Optional[str] = None            # 分类
    suggested_reply: Optional[str] = None     # 建议回复
    suggested_solution: Optional[str] = None  # 建议解决方案
    urgency_score: Optional[float] = None     # 紧急程度 0-1


@dataclass
class ChatMessage:
    """聊天消息"""
    # 基础信息
    session_id: str
    message_id: str
    message_seq: int
    sender_role: SenderRole
    
    # 时间
    timestamp: datetime = field(default_factory=datetime.now)
    
    # 内容
    text: Optional[str] = None
    text_length: Optional[int] = None
    has_attachment: bool = False
    attachment_types: List[str] = field(default_factory=list)
    
    # 关联信息
    player_info: Optional[PlayerInfo] = None
    agent_info: Optional[AgentInfo] = None
    game_info: Optional[GameInfo] = None
    
    # 客诉信息
    complaint_type: Optional[ComplaintType] = None
    complaint_subtype: Optional[str] = None
    complaint_severity: Optional[ComplaintSeverity] = None
    complaint_status: Optional[ComplaintStatus] = None
    
    # 订单信息
    order_id: Optional[str] = None
    order_amount: Optional[float] = None
    order_status: Optional[str] = None
    
    # AI分析
    ai_analysis: Optional[AIAnalysisResult] = None
    
    # 质量指标
    response_time_ms: Optional[int] = None
    first_response_time_ms: Optional[int] = None
    
    # 标签
    manual_tags: List[str] = field(default_factory=list)
    auto_tags: List[str] = field(default_factory=list)
    
    # 扩展字段
    extra_data: Dict[str, Any] = field(default_factory=dict)
    
    def __post_init__(self):
        if self.text and self.text_length is None:
            self.text_length = len(self.text)


class GameComplaintLogger:
    """游戏客诉日志记录器"""
    
    def __init__(
        self,
        pg_host: str = "43.106.142.12",
        pg_port: str = "5432",
        pg_db: str = "postgres",
        pg_user: str = "fb_webhook",
        pg_password: str = "qingci123",
        app_name: str = "game-cs",
        env: str = "prod"
    ):
        self.conn_str = f"host={pg_host} port={pg_port} dbname={pg_db} user={pg_user} password={pg_password}"
        self.app_name = app_name
        self.env = env
        self._buffer: List[ChatMessage] = []
        self._buffer_size = 100
        
    def _get_connection(self):
        """获取数据库连接"""
        return psycopg.connect(self.conn_str)
    
    def log_message(
        self,
        session_id: str,
        sender_role: Union[SenderRole, str],
        text: Optional[str] = None,
        message_seq: Optional[int] = None,
        player_info: Optional[PlayerInfo] = None,
        agent_info: Optional[AgentInfo] = None,
        game_info: Optional[GameInfo] = None,
        complaint_type: Optional[Union[ComplaintType, str]] = None,
        complaint_severity: Optional[Union[ComplaintSeverity, str]] = None,
        complaint_status: Optional[Union[ComplaintStatus, str]] = None,
        ai_analysis: Optional[AIAnalysisResult] = None,
        **kwargs
    ) -> str:
        """
        记录一条聊天消息
        
        Args:
            session_id: 会话ID
            sender_role: 发送者角色
            text: 消息文本
            message_seq: 消息序号（不传则自动递增）
            player_info: 玩家信息
            agent_info: 客服信息
            game_info: 游戏信息
            complaint_type: 客诉类型
            complaint_severity: 严重程度
            complaint_status: 客诉状态
            ai_analysis: AI分析结果
            **kwargs: 其他字段
        
        Returns:
            message_id: 消息ID
        """
        # 转换枚举
        if isinstance(sender_role, str):
            sender_role = SenderRole(sender_role)
        if isinstance(complaint_type, str):
            complaint_type = ComplaintType(complaint_type)
        if isinstance(complaint_severity, str):
            complaint_severity = ComplaintSeverity(complaint_severity)
        if isinstance(complaint_status, str):
            complaint_status = ComplaintStatus(complaint_status)
        
        # 生成消息ID和序号
        message_id = str(uuid.uuid4())
        if message_seq is None:
            message_seq = self._get_next_seq(session_id)
        
        # 创建消息对象
        message = ChatMessage(
            session_id=session_id,
            message_id=message_id,
            message_seq=message_seq,
            sender_role=sender_role,
            text=text,
            player_info=player_info,
            agent_info=agent_info,
            game_info=game_info,
            complaint_type=complaint_type,
            complaint_severity=complaint_severity,
            complaint_status=complaint_status,
            ai_analysis=ai_analysis,
            **kwargs
        )
        
        # 保存到数据库
        self._save_message(message)
        
        return message_id
    
    def _get_next_seq(self, session_id: str) -> int:
        """获取会话的下一条消息序号"""
        try:
            with self._get_connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        SELECT COALESCE(MAX(message_seq), 0) + 1 
                        FROM cs_analysis_log 
                        WHERE session_id = %s
                        """,
                        (session_id,)
                    )
                    result = cur.fetchone()
                    return result[0] if result else 1
        except Exception:
            return 1
    
    def _save_message(self, msg: ChatMessage):
        """保存消息到数据库"""
        # 构建AI分析结果JSON
        ai_analysis_json = None
        if msg.ai_analysis:
            ai_analysis_json = json.dumps({
                "sentiment": msg.ai_analysis.sentiment,
                "sentiment_score": msg.ai_analysis.sentiment_score,
                "intent": msg.ai_analysis.intent,
                "intent_confidence": msg.ai_analysis.intent_confidence,
                "keywords": msg.ai_analysis.keywords,
                "category": msg.ai_analysis.category,
                "suggested_reply": msg.ai_analysis.suggested_reply,
                "suggested_solution": msg.ai_analysis.suggested_solution,
                "urgency_score": msg.ai_analysis.urgency_score,
            }, ensure_ascii=False)
        
        # 构建插入数据
        data = {
            "session_id": msg.session_id,
            "message_id": msg.message_id,
            "message_seq": msg.message_seq,
            "sender_role": msg.sender_role.value if msg.sender_role else None,
            "message_created_at": msg.timestamp,
            "event_timestamp": msg.timestamp,
            "message_text": msg.text,
            "message_text_length": msg.text_length,
            "has_attachment": msg.has_attachment,
            "attachment_types": msg.attachment_types if msg.attachment_types else None,
            
            # 玩家信息
            "player_id": msg.player_info.player_id if msg.player_info else None,
            "player_nickname": msg.player_info.nickname if msg.player_info else None,
            "player_level": msg.player_info.level if msg.player_info else None,
            "player_vip_level": msg.player_info.vip_level if msg.player_info else None,
            "player_registration_time": msg.player_info.registration_time if msg.player_info else None,
            "player_total_recharge": msg.player_info.total_recharge if msg.player_info else None,
            "customer_id": msg.player_info.player_id if msg.player_info else None,
            "customer_email": msg.player_info.email if msg.player_info else None,
            
            # 客服信息
            "agent_id": msg.agent_info.agent_id if msg.agent_info else None,
            "agent_name": msg.agent_info.name if msg.agent_info else None,
            "agent_group": msg.agent_info.group if msg.agent_info else None,
            
            # 游戏信息
            "game_id": msg.game_info.game_id if msg.game_info else None,
            "game_name": msg.game_info.name if msg.game_info else None,
            "game_server_id": msg.game_info.server_id if msg.game_info else None,
            "game_server_name": msg.game_info.server_name if msg.game_info else None,
            
            # 客诉信息
            "complaint_type": msg.complaint_type.value if msg.complaint_type else None,
            "complaint_subtype": msg.complaint_subtype,
            "complaint_severity": msg.complaint_severity.value if msg.complaint_severity else None,
            "complaint_status": msg.complaint_status.value if msg.complaint_status else None,
            
            # 订单信息
            "order_id": msg.order_id,
            "order_amount": msg.order_amount,
            "order_status": msg.order_status,
            
            # AI分析
            "ai_analysis_result": ai_analysis_json,
            "ai_suggested_reply": msg.ai_analysis.suggested_reply if msg.ai_analysis else None,
            "ai_suggested_solution": msg.ai_analysis.suggested_solution if msg.ai_analysis else None,
            
            # 质量指标
            "response_time_ms": msg.response_time_ms,
            "first_response_time_ms": msg.first_response_time_ms,
            
            # 标签
            "manual_tags": msg.manual_tags if msg.manual_tags else None,
            "auto_tags": msg.auto_tags if msg.auto_tags else None,
            
            # 系统字段
            "app_name": self.app_name,
            "app_environment": self.env,
            "event_id": str(uuid.uuid4()),
            "event_type": "chat_message",
            "event_status": "completed",
        }
        
        # 插入数据库
        with self._get_connection() as conn:
            with conn.cursor() as cur:
                columns = list(data.keys())
                values = list(data.values())
                placeholders = ", ".join(["%s"] * len(columns))
                column_names = ", ".join(columns)
                
                sql = f"""
                    INSERT INTO cs_analysis_log ({column_names})
                    VALUES ({placeholders})
                """
                cur.execute(sql, values)
                conn.commit()
    
    def update_session_status(
        self,
        session_id: str,
        status: Union[ComplaintStatus, str],
        resolution_time_ms: Optional[int] = None,
        player_satisfaction_score: Optional[int] = None
    ):
        """更新会话状态"""
        if isinstance(status, str):
            status = ComplaintStatus(status)
        
        with self._get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE cs_analysis_log 
                    SET complaint_status = %s,
                        resolution_time_ms = COALESCE(%s, resolution_time_ms),
                        player_satisfaction_score = COALESCE(%s, player_satisfaction_score)
                    WHERE session_id = %s
                    """,
                    (status.value, resolution_time_ms, player_satisfaction_score, session_id)
                )
                conn.commit()
    
    def get_session_messages(
        self,
        session_id: str,
        limit: int = 100
    ) -> List[Dict[str, Any]]:
        """获取会话的所有消息"""
        with self._get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT 
                        message_id,
                        message_seq,
                        sender_role,
                        message_text,
                        message_created_at,
                        player_id,
                        player_nickname,
                        agent_id,
                        agent_name,
                        complaint_type,
                        complaint_status,
                        ai_analysis_result,
                        manual_tags,
                        auto_tags
                    FROM cs_analysis_log
                    WHERE session_id = %s
                    ORDER BY message_seq ASC
                    LIMIT %s
                    """,
                    (session_id, limit)
                )
                
                columns = [desc[0] for desc in cur.description]
                results = []
                for row in cur.fetchall():
                    results.append(dict(zip(columns, row)))
                return results
    
    def query_complaints(
        self,
        game_id: Optional[str] = None,
        complaint_type: Optional[str] = None,
        complaint_status: Optional[str] = None,
        player_id: Optional[str] = None,
        agent_id: Optional[str] = None,
        start_time: Optional[datetime] = None,
        end_time: Optional[datetime] = None,
        limit: int = 100
    ) -> List[Dict[str, Any]]:
        """查询客诉数据"""
        conditions = ["1=1"]
        params = []
        
        if game_id:
            conditions.append("game_id = %s")
            params.append(game_id)
        if complaint_type:
            conditions.append("complaint_type = %s")
            params.append(complaint_type)
        if complaint_status:
            conditions.append("complaint_status = %s")
            params.append(complaint_status)
        if player_id:
            conditions.append("player_id = %s")
            params.append(player_id)
        if agent_id:
            conditions.append("agent_id = %s")
            params.append(agent_id)
        if start_time:
            conditions.append("event_timestamp >= %s")
            params.append(start_time)
        if end_time:
            conditions.append("event_timestamp <= %s")
            params.append(end_time)
        
        where_clause = " AND ".join(conditions)
        
        with self._get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f"""
                    SELECT DISTINCT ON (session_id)
                        session_id,
                        player_id,
                        player_nickname,
                        game_id,
                        game_name,
                        complaint_type,
                        complaint_severity,
                        complaint_status,
                        agent_id,
                        agent_name,
                        event_timestamp,
                        player_satisfaction_score
                    FROM cs_analysis_log
                    WHERE {where_clause}
                    ORDER BY session_id, message_seq DESC
                    LIMIT %s
                    """,
                    params + [limit]
                )
                
                columns = [desc[0] for desc in cur.description]
                results = []
                for row in cur.fetchall():
                    results.append(dict(zip(columns, row)))
                return results


# ==================== 使用示例 ====================

if __name__ == "__main__":
    # 初始化日志记录器
    logger = GameComplaintLogger(
        app_name="game-cs-demo",
        env="dev"
    )
    
    # 模拟会话ID
    session_id = f"session_{uuid.uuid4().hex[:8]}"
    
    print(f"创建新会话: {session_id}")
    
    # 1. 玩家发送消息
    player_msg_id = logger.log_message(
        session_id=session_id,
        sender_role=SenderRole.PLAYER,
        text="我充值了但是没到账，订单号是ORD123456",
        message_seq=1,
        player_info=PlayerInfo(
            player_id="P12345",
            nickname="龙骑士",
            level=50,
            vip_level=3,
            total_recharge=5000.00
        ),
        game_info=GameInfo(
            game_id="G001",
            name="龙之谷",
            server_id="S01",
            server_name="艾欧里亚"
        ),
        complaint_type=ComplaintType.RECHARGE,
        complaint_severity=ComplaintSeverity.HIGH,
        complaint_status=ComplaintStatus.NEW,
        order_id="ORD123456",
        order_amount=648.00,
        ai_analysis=AIAnalysisResult(
            sentiment="negative",
            sentiment_score=0.8,
            intent="recharge_issue",
            intent_confidence=0.95,
            keywords=["充值", "未到账", "订单"],
            category="充值问题",
            urgency_score=0.9
        ),
        auto_tags=["充值", "紧急", "VIP用户"]
    )
    print(f"玩家消息已记录: {player_msg_id}")
    
    # 2. AI 辅助回复建议
    ai_msg_id = logger.log_message(
        session_id=session_id,
        sender_role=SenderRole.AI,
        text="[AI建议回复] 尊敬的玩家您好，我已收到您的充值问题反馈...",
        message_seq=2,
        ai_analysis=AIAnalysisResult(
            suggested_reply="尊敬的玩家您好，我已收到您的充值问题反馈，正在为您核实订单状态...",
            suggested_solution="verify_recharge_order"
        ),
        auto_tags=["AI建议"]
    )
    print(f"AI消息已记录: {ai_msg_id}")
    
    # 3. 客服回复
    agent_msg_id = logger.log_message(
        session_id=session_id,
        sender_role=SenderRole.AGENT,
        text="您好，我是客服小王，已为您核实订单，充值将在5分钟内到账",
        message_seq=3,
        agent_info=AgentInfo(
            agent_id="A001",
            name="小王",
            group="充值组"
        ),
        response_time_ms=120000,  # 2分钟响应
        first_response_time_ms=120000,
        manual_tags=["已处理", "充值延迟"]
    )
    print(f"客服消息已记录: {agent_msg_id}")
    
    # 4. 玩家确认
    player_confirm_id = logger.log_message(
        session_id=session_id,
        sender_role=SenderRole.PLAYER,
        text="收到了，谢谢！",
        message_seq=4,
        player_info=PlayerInfo(player_id="P12345"),
        ai_analysis=AIAnalysisResult(
            sentiment="positive",
            sentiment_score=0.9,
            intent="confirmation"
        )
    )
    print(f"玩家确认消息已记录: {player_confirm_id}")
    
    # 更新会话状态为已解决
    logger.update_session_status(
        session_id=session_id,
        status=ComplaintStatus.RESOLVED,
        resolution_time_ms=300000,  # 5分钟解决
        player_satisfaction_score=5
    )
    print("会话状态已更新为已解决")
    
    # 查询会话消息
    print("\n会话消息列表:")
    messages = logger.get_session_messages(session_id)
    for msg in messages:
        print(f"  [{msg['sender_role']}] {msg['message_text'][:30]}...")
    
    print("\n✅ 示例数据写入完成！")
