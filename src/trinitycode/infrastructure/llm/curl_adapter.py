# -*- coding: utf-8 -*-
"""curl 版 LLM 适配器——OpenAI 兼容端点的进程外调用。

分层归属：适配器是基础设施，CLI（cli.py audit）与 TUI（audit_runner）共同依赖，
不归属任何 UI 模块。token 记账（reasoning_tokens 单列）供审计按文件归因。
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from trinitycode.infrastructure.llm.adapters import LLMResponse


class CurlLLMAdapter:
    """用 curl 调 LLM 的适配器（OpenAI 兼容 chat/completions）。"""

    def __init__(self, key: str, model: str, url: str,
                 thinking_budget: int | None = None) -> None:
        self.key = key
        self.model = model
        self.url = url
        self.thinking_budget = thinking_budget
        # token 计数（2026-12-20）——额度消耗可见性：reasoning_tokens 单列，
        # 验证"推理吃额度"猜想；空响应也记账（烧了就是烧了）
        self._total_usage = {
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "reasoning_tokens": 0,
            "calls": 0,
        }

    @staticmethod
    def _curl_binary() -> str:
        """curl 二进制名——Windows 是 curl.exe，Linux/macOS 是 curl。

        2026-12-20 CI 实测教训：硬编码 curl.exe 在 ubuntu runner 上
        每个文件秒挂 [Errno 2]，本机 Windows 永远暴露不了这个 bug。
        """
        return "curl.exe" if sys.platform == "win32" else "curl"

    def generate_with_metadata(self, prompt: str, system_prompt: str | None = None, **kwargs) -> Any:
        payload_dict = {
            "model": self.model,
            "messages": [{"role": "user", "content": prompt}],
            "max_tokens": kwargs.get("max_tokens", 16000),
            "temperature": kwargs.get("temperature", 0.2),
        }
        # 推理模型（qwen3 系等）审计场景需要长链推理（读源码推 bug），但思考吃 token——
        # thinking_budget 保留推理、限制长度（审计要推理，不能全关；实测 budget=4000 时
        # reasoning 5460 字符真分析 + 代码都出来）。None = 模型默认（不限制）。
        if self.thinking_budget is not None:
            payload_dict["thinking_budget"] = self.thinking_budget

        payload = json.dumps(payload_dict, ensure_ascii=False)

        # 用临时文件名避免并发冲突
        payload_file = Path(tempfile.gettempdir()) / f"trinitycode_payload_{id(self)}.json"
        payload_file.parent.mkdir(exist_ok=True)
        with open(payload_file, "w", encoding="utf-8") as f:
            f.write(payload)

        # 指数退避：5s → 15s → 45s
        curl_bin = self._curl_binary()
        for attempt in range(3):
            result = subprocess.run(
                [curl_bin, "-s", "-X", "POST",
                 "-H", "Authorization: Bearer " + self.key,
                 "-H", "Content-Type: application/json",
                 "-d", "@" + str(payload_file),
                 "--max-time", "500",
                 self.url],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=550,
            )
            if result.returncode == 0 and result.stdout.strip():
                try:
                    resp = json.loads(result.stdout)
                    content = resp.get("choices", [{}])[0].get("message", {}).get("content") or ""
                    # token 记账——usage 在响应里，空响应也烧 token，照样记
                    prompt_tok, completion_tok, reasoning_tok = self._parse_usage(resp)
                    self._total_usage["prompt_tokens"] += prompt_tok
                    self._total_usage["completion_tokens"] += completion_tok
                    self._total_usage["reasoning_tokens"] += reasoning_tok
                    self._total_usage["calls"] += 1
                    if content:
                        return LLMResponse(
                            content=content, model=self.model,
                            prompt_tokens=prompt_tok,
                            completion_tokens=completion_tok,
                            total_tokens=prompt_tok + completion_tok,
                            reasoning_tokens=reasoning_tok,
                        )
                except (json.JSONDecodeError, KeyError, TypeError, ValueError):
                    pass
            # 指数退避：5s → 15s → 45s
            delay = 5 * (3 ** attempt)
            time.sleep(delay)
        return LLMResponse(content="", model=self.model)

    def generate(self, prompt: str, system_prompt: str | None = None) -> str:
        return self.generate_with_metadata(prompt).content

    def generate_async(self, prompt: str, system_prompt: str | None = None, **kwargs):
        return self.generate_with_metadata(prompt, **kwargs)

    def get_usage(self) -> dict:
        """token 用量快照（audit_runner 按文件前后快照差 → 按文件归因）。"""
        return self._total_usage.copy()

    @staticmethod
    def _parse_usage(resp: dict) -> tuple[int, int, int]:
        """从 LLM 响应解析 (prompt_tokens, completion_tokens, reasoning_tokens)。

        usage 缺失/畸形一律回 0——记账失败不能影响生成主流程。
        reasoning_tokens 在 completion_tokens_details 里（推理模型才有）。
        """
        usage = resp.get("usage")
        if not isinstance(usage, dict):
            return 0, 0, 0
        try:
            prompt_tok = int(usage.get("prompt_tokens") or 0)
            completion_tok = int(usage.get("completion_tokens") or 0)
        except (TypeError, ValueError):
            return 0, 0, 0
        reasoning_tok = 0
        details = usage.get("completion_tokens_details")
        if isinstance(details, dict):
            try:
                reasoning_tok = int(details.get("reasoning_tokens") or 0)
            except (TypeError, ValueError):
                reasoning_tok = 0
        return prompt_tok, completion_tok, reasoning_tok

    def reset_usage(self) -> None:
        self._total_usage = {
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "reasoning_tokens": 0,
            "calls": 0,
        }

    def stream(self, prompt: str, system_prompt: str | None = None, **kwargs):
        return iter([self.generate(prompt)])
