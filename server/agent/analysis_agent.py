"""
客诉数据分析 Agent 模块
整合 LLM 分析能力，对日志中的客诉数据进行分类和根因分析
"""

import json
import re
import time
from typing import Any, Dict, List, Optional
from dataclasses import dataclass, asdict

import httpx


@dataclass
class AnalysisResult:
    """分析结果数据结构"""
    analysis_id: str
    event_id: str
    trace_id: Optional[str]
    
    # 输入数据
    customer_content: str
    ai_reply: str
    audit_reply: str
    final_reply: str
    
    # 分析结果
    translation_customer: str
    translation_final: str
    category: str
    category_reason: str
    difference_analysis: str
    
    # 元数据
    status: str
    error_msg: Optional[str]
    created_at_ms: int
    completed_at_ms: Optional[int]
    model_name: str


class ComplaintAnalyzer:
    """客诉分析器 - 使用 LLM 进行智能分析"""
    
    # 问题分类定义
    CATEGORIES = {
        "1-1": "知识库需更新 - AI回复与最终正确回复存在明显差异",
        "1-2": "AI匹配错误未发现 - AI回复错误且客服未修正",
        "2-1": "组长回复专业 - AI回复错误但客服修正为正确答案",
        "2-2": "术语翻译歧义 - 整体意思正确但中日术语表达存在歧义",
    }
    
    def __init__(
        self,
        api_key: str,
        base_url: str = "https://ark.cn-beijing.volces.com/api/v3/chat/completions",
        model_name: str = "doubao-seed-1-8-251228",
        timeout: float = 120.0
    ):
        self.api_key = api_key
        self.base_url = base_url
        self.model_name = model_name
        self.timeout = timeout
        self.headers = {
            "Content-Type": "application/json; charset=utf-8",
            "Authorization": f"Bearer {api_key}"
        }
    
    @staticmethod
    def normalize_text(text: Optional[str]) -> str:
        """文本清洗"""
        if not text:
            return ""
        text = str(text)
        text = text.replace("\r", " ").replace("\n", " ")
        text = re.sub(r"\s+", " ", text)
        return text.strip()
    
    def _build_prompt(
        self,
        customer_content: str,
        ai_reply: str,
        audit_reply: str,
        final_reply: str
    ) -> str:
        """构建 LLM Prompt"""
        return f"""
请完成以下三个任务：

【任务1：翻译】
将以下内容翻译为中文：
- 玩家邮件（日文）
- 日本最终回复（日文）

规则：
- 游戏名「ぽちゃガチョ！」统一翻译为「肥鹅健身房」
- 不要换行
- 不要解释

【任务2：问题分类】
以"日本最终回复"为唯一正确答案标准：

规则：
- 客服回复为空 = 客服认可AI回复
- 判断AI回复是否与最终正确答案一致
- 判断客服是否修正为正确答案

分类标准：

1）知识库需更新
1-1:AI回复与最终正确回复存在明显差异，说明知识库或原标准回复需要更新

2）AI匹配错误未发现
1-2:AI回复错误，且客服未修正（客服为空或认可AI）

3）组长回复专业
2-1:AI回复错误，但客服修正为正确答案

4）术语翻译歧义
2-2:整体意思正确，但中日术语表达存在歧义

【任务3：差异说明】
说明AI回复与日本最终回复的核心差异：
- 忽略《肥鹅》和《肥鹅健身房》不一致这个差异
- 一句话
- 不评价对错
- 不重复原文
- 只说明差异点
- 不用太过于执着于找出错误，若ai回复和日本最终回复在语义上几乎一致，则说明语义无太大区别即可

----------------------

玩家邮件（日文）：
{customer_content}

AI回复：
{ai_reply}

客服回复：
{audit_reply}

日本最终回复（日文）：
{final_reply}

----------------------

请严格输出JSON：

{{
"玩家邮件内容": "",
"日本最终回复": "",
"问题分析结果": "",
"日本修改与AI差异说明": ""
}}
""".strip()
    
    def _parse_llm_response(self, content: str) -> Dict[str, str]:
        """解析 LLM 响应"""
        # 尝试直接解析 JSON
        try:
            return json.loads(content)
        except json.JSONDecodeError:
            pass
        
        # 尝试从代码块中提取
        json_match = re.search(r'```(?:json)?\s*(\{.*?\})\s*```', content, re.DOTALL)
        if json_match:
            try:
                return json.loads(json_match.group(1))
            except json.JSONDecodeError:
                pass
        
        # 尝试从文本中提取 JSON 对象
        json_match = re.search(r'(\{[\s\S]*"玩家邮件内容"[\s\S]*\})', content)
        if json_match:
            try:
                return json.loads(json_match.group(1))
            except json.JSONDecodeError:
                pass
        
        raise ValueError(f"无法解析 LLM 响应: {content[:200]}")
    
    def _extract_category(self, analysis_result: str) -> tuple:
        """从分析结果中提取分类代码和原因"""
        # 匹配分类代码 (如 1-1, 2-1)
        match = re.search(r'([12]-[12])', analysis_result)
        if match:
            code = match.group(1)
            reason = self.CATEGORIES.get(code, "未知分类")
            return code, reason
        return "unknown", "无法确定分类"
    
    def analyze(
        self,
        event_id: str,
        trace_id: Optional[str],
        customer_content: str,
        ai_reply: str,
        audit_reply: str,
        final_reply: str
    ) -> AnalysisResult:
        """
        执行客诉分析
        
        Args:
            event_id: 关联的日志事件ID
            trace_id: 关联的 trace_id
            customer_content: 玩家邮件内容(日文)
            ai_reply: AI回复内容
            audit_reply: 客服审核回复
            final_reply: 日本最终回复(日文)
        
        Returns:
            AnalysisResult: 分析结果
        """
        import uuid
        
        analysis_id = str(uuid.uuid4())
        created_at_ms = int(time.time() * 1000)
        
        try:
            # 清洗输入文本
            customer_clean = self.normalize_text(customer_content)
            ai_clean = self.normalize_text(ai_reply)
            audit_clean = self.normalize_text(audit_reply)
            final_clean = self.normalize_text(final_reply)
            
            # 调用 LLM
            prompt = self._build_prompt(customer_clean, ai_clean, audit_clean, final_clean)
            
            payload = {
                "model": self.model_name,
                "messages": [
                    {"role": "system", "content": "你是专业的游戏客服质检分析模型。"},
                    {"role": "user", "content": prompt}
                ],
                "temperature": 0.1
            }
            
            with httpx.Client(timeout=self.timeout) as client:
                response = client.post(
                    self.base_url,
                    headers=self.headers,
                    json=payload
                )
                response.raise_for_status()
                
                result = response.json()
                llm_content = result["choices"][0]["message"]["content"].strip()
                
                # 解析响应
                parsed = self._parse_llm_response(llm_content)
                
                # 提取分类
                category, category_reason = self._extract_category(
                    parsed.get("问题分析结果", "")
                )
                
                completed_at_ms = int(time.time() * 1000)
                
                return AnalysisResult(
                    analysis_id=analysis_id,
                    event_id=event_id,
                    trace_id=trace_id,
                    customer_content=customer_clean,
                    ai_reply=ai_clean,
                    audit_reply=audit_clean,
                    final_reply=final_clean,
                    translation_customer=parsed.get("玩家邮件内容", ""),
                    translation_final=parsed.get("日本最终回复", ""),
                    category=category,
                    category_reason=category_reason,
                    difference_analysis=parsed.get("日本修改与AI差异说明", ""),
                    status="completed",
                    error_msg=None,
                    created_at_ms=created_at_ms,
                    completed_at_ms=completed_at_ms,
                    model_name=self.model_name
                )
                
        except Exception as e:
            return AnalysisResult(
                analysis_id=analysis_id,
                event_id=event_id,
                trace_id=trace_id,
                customer_content=self.normalize_text(customer_content),
                ai_reply=self.normalize_text(ai_reply),
                audit_reply=self.normalize_text(audit_reply),
                final_reply=self.normalize_text(final_reply),
                translation_customer="",
                translation_final="",
                category="error",
                category_reason="",
                difference_analysis="",
                status="failed",
                error_msg=str(e),
                created_at_ms=created_at_ms,
                completed_at_ms=int(time.time() * 1000),
                model_name=self.model_name
            )
    
    def analyze_batch(
        self,
        items: List[Dict[str, Any]]
    ) -> List[AnalysisResult]:
        """批量分析"""
        results = []
        for item in items:
            result = self.analyze(
                event_id=item.get("event_id", ""),
                trace_id=item.get("trace_id"),
                customer_content=item.get("customer_content", ""),
                ai_reply=item.get("ai_reply", ""),
                audit_reply=item.get("audit_reply", ""),
                final_reply=item.get("final_reply", "")
            )
            results.append(result)
        return results
