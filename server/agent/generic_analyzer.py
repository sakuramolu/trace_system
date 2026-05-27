"""
通用分析器模块
支持灵活的 JSON 输入格式，同时保留原有日志功能
"""

import json
import re
import time
import uuid
from typing import Any, Dict, List, Optional, Callable
from dataclasses import dataclass, field, asdict
from enum import Enum

import httpx


class AnalysisType(str, Enum):
    """分析类型枚举"""
    COMPLAINT = "complaint"           # 客诉分析
    QUALITY_CHECK = "quality_check"   # 质检分析
    CLASSIFICATION = "classification" # 分类分析
    TRANSLATION = "translation"       # 翻译分析
    CUSTOM = "custom"                 # 自定义分析


@dataclass
class AnalysisField:
    """分析字段定义"""
    name: str
    source_key: str                    # 输入 JSON 中的 key
    required: bool = True
    default_value: Any = None
    transform: Optional[Callable] = None  # 可选的转换函数


@dataclass
class AnalysisConfig:
    """分析配置"""
    analysis_type: AnalysisType
    name: str
    description: str
    fields: List[AnalysisField]        # 输入字段定义
    prompt_template: str               # Prompt 模板
    output_schema: Dict[str, str]      # 输出字段定义
    category_mapping: Optional[Dict[str, str]] = None  # 分类映射


@dataclass
class GenericAnalysisResult:
    """通用分析结果"""
    analysis_id: str
    analysis_type: str
    status: str                        # completed / failed
    
    # 输入数据（原始）
    input_data: Dict[str, Any] = field(default_factory=dict)
    
    # 分析结果
    results: Dict[str, Any] = field(default_factory=dict)
    
    # 分类信息
    category: Optional[str] = None
    category_code: Optional[str] = None
    category_reason: Optional[str] = None
    
    # 元数据
    error_msg: Optional[str] = None
    created_at_ms: int = 0
    completed_at_ms: Optional[int] = None
    model_name: str = ""
    
    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return asdict(self)


class GenericAnalyzer:
    """通用分析器 - 支持灵活的 JSON 输入"""
    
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
        
        # 预定义的分析配置
        self._configs: Dict[str, AnalysisConfig] = {}
        self._register_default_configs()
    
    def _register_default_configs(self):
        """注册默认的分析配置"""
        
        # 1. 客诉分析配置（兼容原有功能）
        self._configs["complaint"] = AnalysisConfig(
            analysis_type=AnalysisType.COMPLAINT,
            name="客诉分析",
            description="分析玩家客诉内容，进行问题分类",
            fields=[
                AnalysisField("customer_content", "customer_content", True),
                AnalysisField("ai_reply", "ai_reply", True),
                AnalysisField("audit_reply", "audit_reply", False, ""),
                AnalysisField("final_reply", "final_reply", True),
            ],
            prompt_template="""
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
""",
            output_schema={
                "玩家邮件内容": "translation_customer",
                "日本最终回复": "translation_final",
                "问题分析结果": "analysis_result",
                "日本修改与AI差异说明": "difference_analysis"
            },
            category_mapping={
                "1-1": "知识库需更新 - AI回复与最终正确回复存在明显差异",
                "1-2": "AI匹配错误未发现 - AI回复错误且客服未修正",
                "2-1": "组长回复专业 - AI回复错误但客服修正为正确答案",
                "2-2": "术语翻译歧义 - 整体意思正确但中日术语表达存在歧义"
            }
        )
        
        # 2. 简单分类分析配置
        self._configs["classification"] = AnalysisConfig(
            analysis_type=AnalysisType.CLASSIFICATION,
            name="内容分类",
            description="对输入内容进行智能分类",
            fields=[
                AnalysisField("content", "content", True),
                AnalysisField("categories", "categories", False, []),
            ],
            prompt_template="""
请对以下内容进行分类分析：

内容：
{content}

可选分类：
{categories}

请输出JSON格式：
{{
    "分类": "",
    "置信度": 0.0,
    "原因": ""
}}
""",
            output_schema={
                "分类": "category",
                "置信度": "confidence",
                "原因": "reason"
            }
        )
        
        # 3. 翻译分析配置
        self._configs["translation"] = AnalysisConfig(
            analysis_type=AnalysisType.TRANSLATION,
            name="翻译分析",
            description="翻译内容并保持术语一致性",
            fields=[
                AnalysisField("text", "text", True),
                AnalysisField("source_lang", "source_lang", False, "auto"),
                AnalysisField("target_lang", "target_lang", True),
                AnalysisField("terminology", "terminology", False, {}),
            ],
            prompt_template="""
请将以下内容从 {source_lang} 翻译为 {target_lang}：

原文：
{text}

术语对照表：
{terminology}

请输出JSON格式：
{{
    "翻译结果": "",
    "术语替换": [],
    "备注": ""
}}
""",
            output_schema={
                "翻译结果": "translated_text",
                "术语替换": "terminology_used",
                "备注": "notes"
            }
        )
    
    def register_config(self, config: AnalysisConfig):
        """注册自定义分析配置"""
        self._configs[config.analysis_type.value] = config
    
    def get_config(self, analysis_type: str) -> Optional[AnalysisConfig]:
        """获取分析配置"""
        return self._configs.get(analysis_type)
    
    def list_configs(self) -> List[Dict[str, str]]:
        """列出所有可用的分析配置"""
        return [
            {
                "type": key,
                "name": config.name,
                "description": config.description
            }
            for key, config in self._configs.items()
        ]
    
    @staticmethod
    def normalize_text(text: Optional[str]) -> str:
        """文本清洗"""
        if not text:
            return ""
        text = str(text)
        text = text.replace("\r", " ").replace("\n", " ")
        text = re.sub(r"\s+", " ", text)
        return text.strip()
    
    def _extract_input_values(
        self,
        config: AnalysisConfig,
        input_data: Dict[str, Any]
    ) -> Dict[str, Any]:
        """从输入数据中提取字段值"""
        values = {}
        for field in config.fields:
            value = input_data.get(field.source_key, field.default_value)
            if field.required and value is None:
                raise ValueError(f"必填字段缺失: {field.source_key}")
            if field.transform:
                value = field.transform(value)
            values[field.name] = self.normalize_text(value) if isinstance(value, str) else value
        return values
    
    def _build_prompt(self, config: AnalysisConfig, values: Dict[str, Any]) -> str:
        """构建 Prompt"""
        try:
            return config.prompt_template.format(**values)
        except KeyError as e:
            raise ValueError(f"Prompt 模板变量缺失: {e}")
    
    def _parse_llm_response(self, content: str) -> Dict[str, Any]:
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
        json_match = re.search(r'(\{[\s\S]*"[\w\u4e00-\u9fa5]+"[\s\S]*\})', content)
        if json_match:
            try:
                return json.loads(json_match.group(1))
            except json.JSONDecodeError:
                pass
        
        raise ValueError(f"无法解析 LLM 响应: {content[:200]}")
    
    def _extract_category(
        self,
        config: AnalysisConfig,
        parsed_result: Dict[str, Any]
    ) -> tuple:
        """提取分类信息"""
        if not config.category_mapping:
            return None, None, None
        
        # 从分析结果中查找分类代码
        analysis_text = json.dumps(parsed_result, ensure_ascii=False)
        
        for code in config.category_mapping.keys():
            if code in analysis_text:
                reason = config.category_mapping[code]
                return code, reason, f"{code}: {reason}"
        
        return "unknown", "无法确定分类", "无法确定分类"
    
    def analyze(
        self,
        analysis_type: str,
        input_data: Dict[str, Any],
        trace_id: Optional[str] = None
    ) -> GenericAnalysisResult:
        """
        执行通用分析
        
        Args:
            analysis_type: 分析类型 (complaint, classification, translation, custom)
            input_data: 输入数据（JSON 格式）
            trace_id: 可选的追踪 ID
        
        Returns:
            GenericAnalysisResult: 分析结果
        """
        analysis_id = str(uuid.uuid4())
        created_at_ms = int(time.time() * 1000)
        
        try:
            # 获取配置
            config = self.get_config(analysis_type)
            if not config:
                raise ValueError(f"未知的分析类型: {analysis_type}")
            
            # 提取输入值
            values = self._extract_input_values(config, input_data)
            
            # 构建 Prompt
            prompt = self._build_prompt(config, values)
            
            # 调用 LLM
            payload = {
                "model": self.model_name,
                "messages": [
                    {"role": "system", "content": "你是专业的分析模型。"},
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
                
                # 映射输出字段
                results = {}
                for output_key, result_key in config.output_schema.items():
                    results[result_key] = parsed.get(output_key, "")
                
                # 提取分类
                category_code, category_reason, category = self._extract_category(config, parsed)
                
                completed_at_ms = int(time.time() * 1000)
                
                return GenericAnalysisResult(
                    analysis_id=analysis_id,
                    analysis_type=analysis_type,
                    status="completed",
                    input_data=input_data,
                    results=results,
                    category=category,
                    category_code=category_code,
                    category_reason=category_reason,
                    error_msg=None,
                    created_at_ms=created_at_ms,
                    completed_at_ms=completed_at_ms,
                    model_name=self.model_name
                )
                
        except Exception as e:
            return GenericAnalysisResult(
                analysis_id=analysis_id,
                analysis_type=analysis_type,
                status="failed",
                input_data=input_data,
                results={},
                category=None,
                category_code=None,
                category_reason=None,
                error_msg=str(e),
                created_at_ms=created_at_ms,
                completed_at_ms=int(time.time() * 1000),
                model_name=self.model_name
            )
    
    def analyze_batch(
        self,
        analysis_type: str,
        items: List[Dict[str, Any]]
    ) -> List[GenericAnalysisResult]:
        """批量分析"""
        results = []
        for item in items:
            result = self.analyze(
                analysis_type=analysis_type,
                input_data=item
            )
            results.append(result)
        return results
