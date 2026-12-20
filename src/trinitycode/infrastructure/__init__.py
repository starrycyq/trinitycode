"""Infrastructure layer for TrinityCode v3.0.

This layer contains external integrations and implementations.
"""

from trinitycode.infrastructure.analyzer import ASTAnalyzer, CoverageAnalyzer
from trinitycode.infrastructure.llm import (
    BaseAdapter,
    LLMResponse,
)

try:
    from trinitycode.infrastructure.executor import PytestExecutor, TestExecutor
except ImportError:
    # executor 模块已迁移到 core/trinity/local_executors.py
    # 保留兼容导入，实际执行器通过 get_executor() 获取
    PytestExecutor = None
    TestExecutor = None

__all__ = [
    "ASTAnalyzer",
    "CoverageAnalyzer",
    "BaseAdapter",
    "LLMResponse",
    "PytestExecutor",
    "TestExecutor",
]
