"""LLM 适配器基类——不内置任何供应商。

用户自行配置 api_url + api_key + model，通过 CurlLLMAdapter（infrastructure/llm/curl_adapter.py）
或任意 OpenAI 兼容客户端调用。

本模块只提供：
- LLMResponse: 统一的响应数据结构
- BaseAdapter: 适配器基类（定义接口契约）
"""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Iterator

logger = logging.getLogger(__name__)


@dataclass
class LLMResponse:
    """LLM 响应的统一数据结构。"""

    content: str
    model: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    reasoning_tokens: int = 0  # 推理 token（思考链）——额度消耗的嫌疑维度
    latency_ms: float = 0.0
    cost: float = 0.0
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        # 负数拒绝——token/耗时/成本都是物理非负量，负值污染统计
        for field_name in ("prompt_tokens", "completion_tokens", "reasoning_tokens", "total_tokens"):
            if getattr(self, field_name) < 0:
                raise ValueError(f"{field_name} 不能为负数，实际 {getattr(self, field_name)}")
        if self.latency_ms < 0:
            raise ValueError(f"latency_ms 不能为负数，实际 {self.latency_ms}")
        if self.cost < 0:
            raise ValueError(f"cost 不能为负数，实际 {self.cost}")
        # total_tokens 缺省时由 prompt + completion 推导（未显式给出时统计自洽）
        if self.total_tokens == 0:
            self.total_tokens = self.prompt_tokens + self.completion_tokens


class BaseAdapter(ABC):
    """LLM 适配器基类。

    所有适配器必须实现 generate() 和 generate_with_metadata() 方法。
    """

    def __init__(
        self,
        api_key: str | None = None,
        model: str = "",
        timeout: int = 300,
        max_retries: int = 3,
    ):
        """初始化适配器。

        Args:
            api_key: API 密钥
            model: 模型名称
            timeout: 请求超时（秒）
            max_retries: 最大重试次数
        """
        self.api_key = api_key
        self.model = model
        self.timeout = timeout
        self.max_retries = max_retries
        self._total_usage = {
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "reasoning_tokens": 0,
            "calls": 0,
        }

    @abstractmethod
    def generate(self, prompt: str, system_prompt: str | None = None) -> str:
        """生成响应（简化接口）。

        Args:
            prompt: 用户输入
            system_prompt: 系统提示词

        Returns:
            生成的文本内容
        """
        pass

    @abstractmethod
    def generate_with_metadata(
        self, prompt: str, system_prompt: str | None = None, **kwargs
    ) -> LLMResponse:
        """生成响应（包含元数据）。

        Args:
            prompt: 用户输入
            system_prompt: 系统提示词
            **kwargs: 额外参数（如 temperature, max_tokens）

        Returns:
            LLMResponse 对象
        """
        pass

    @abstractmethod
    async def generate_async(
        self, prompt: str, system_prompt: str | None = None, **kwargs
    ) -> LLMResponse:
        """异步生成响应。

        Args:
            prompt: 用户输入
            system_prompt: 系统提示词
            **kwargs: 额外参数

        Returns:
            LLMResponse 对象
        """
        pass

    @abstractmethod
    def stream(
        self, prompt: str, system_prompt: str | None = None, **kwargs
    ) -> Iterator[str]:
        """流式生成响应。

        Args:
            prompt: 用户输入
            system_prompt: 系统提示词
            **kwargs: 额外参数

        Yields:
            文本片段
        """
        pass

    def get_usage(self) -> dict:
        """获取使用统计（快照拷贝，不含内部 reasoning_tokens 维度）。"""
        return {
            "prompt_tokens": self._total_usage.get("prompt_tokens", 0),
            "completion_tokens": self._total_usage.get("completion_tokens", 0),
            "calls": self._total_usage.get("calls", 0),
        }

    def reset_usage(self) -> None:
        """重置使用统计。"""
        self._total_usage = {"prompt_tokens": 0, "completion_tokens": 0, "calls": 0}

    @staticmethod
    def _extract_content(result: dict) -> str:
        """从 LLM 响应中提取内容，处理 reasoning_content 回退。

        某些推理模型可能把内容放在 reasoning_content 而不是 content。
        本方法统一处理：

        1. 优先取 content
        2. content 为空时回退到 reasoning_content
        3. 最终兜底为空字符串（避免 None 污染下游字符串操作）
        """
        try:
            message = result.get("choices", [{}])[0].get("message", {})
        except (IndexError, KeyError, TypeError, AttributeError):
            return ""
        if not isinstance(message, dict):
            return ""
        content = message.get("content")
        if not content and "reasoning_content" in message:
            content = message["reasoning_content"]
        if content is None:
            return ""
        if not isinstance(content, str):
            return str(content)  # 非 str（如 int）——归一化为字符串
        return content
