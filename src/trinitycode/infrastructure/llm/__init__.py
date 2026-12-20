"""Infrastructure layer - LLM adapter base for TrinityCode v3.2.

不内置任何供应商——用户自行配置 api_url + api_key + model。
本模块只提供 BaseAdapter 抽象基类和 LLMResponse 数据结构。
"""

from trinitycode.infrastructure.llm.adapters import (
    BaseAdapter,
    LLMResponse,
)

__all__ = [
    "BaseAdapter",
    "LLMResponse",
]
