# Agent 模块初始化

from .analysis_agent import ComplaintAnalyzer, AnalysisResult
from .generic_analyzer import GenericAnalyzer, GenericAnalysisResult, AnalysisConfig, AnalysisField, AnalysisType

__all__ = [
    # 原有分析器
    "ComplaintAnalyzer",
    "AnalysisResult",
    # 新增通用分析器
    "GenericAnalyzer",
    "GenericAnalysisResult",
    "AnalysisConfig",
    "AnalysisField",
    "AnalysisType",
]
