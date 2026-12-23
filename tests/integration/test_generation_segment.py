"""段级集成测试：生成段。

真实 build_prompt 组装提示词 → mock LLM 返回测试代码 → 真实 validate_test_code_for 校验。
段间边界：LLM 调用 mock（返回假 LLMResponse），其余真实执行。
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

from trinitycode.core.trinity.audit_flow.units.prompts import build_prompt
from trinitycode.core.trinity.audit_flow.spec import ALL_SPECS
from trinitycode.core.trinity.audit_flow.units.llm import generate_validated
from trinitycode.core.trinity.audit_flow.units.rules import validate_test_code_for
from trinitycode.infrastructure.llm.adapters import LLMResponse


@pytest.fixture
def mock_llm_adapter():
    """mock LLM 适配器——返回假 LLMResponse（含合法测试代码）。"""
    adapter = MagicMock()
    adapter.generate_with_metadata = MagicMock(
        return_value=LLMResponse(
            content="import pytest\n\ndef test_simple_fn():\n    assert simple_fn(1, 2) == 3\n",
            model="test-model",
        )
    )
    return adapter


@pytest.fixture
def simple_obj():
    """简单函数对象——与 build_prompt 兼容。"""
    return {
        "name": "simple_fn",
        "source": "def simple_fn(a, b):\n    return a + b\n",
        "docstring": "",
        "imports": "import os\n",
        "signature": "def simple_fn(a, b)",
        "complexity": 1,
    }


class TestGenerationSegment:
    """生成段——真实 build_prompt + mock LLM + 真实 validate。"""

    def test_build_prompt_contains_function_source(self, simple_obj):
        """真实 build_prompt——提示词含函数源码。"""
        spec = ALL_SPECS["unit"]
        prompt = build_prompt(spec, simple_obj, "test", "test.py", [])
        assert "simple_fn" in prompt
        assert "a + b" in prompt  # 函数源码在提示词中

    def test_build_prompt_contains_test_instructions(self, simple_obj):
        """真实 build_prompt——提示词含测试生成指令。"""
        spec = ALL_SPECS["unit"]
        prompt = build_prompt(spec, simple_obj, "test", "test.py", [])
        assert "pytest" in prompt.lower() or "test" in prompt.lower()

    def test_generate_validated_returns_valid_code(self, mock_llm_adapter, simple_obj, tmp_path):
        """真实 generate_validated——mock LLM 返回的代码通过校验。"""
        spec = ALL_SPECS["unit"]
        prompt = build_prompt(spec, simple_obj, "test", "test.py", [])

        test_code, error, analysis = generate_validated(
            llm_adapter=mock_llm_adapter,
            prompt=prompt,
            validate_kwargs={"source_names": ["simple_fn"], "source_module": "test"},
            max_tokens=4000,
            language="python",
        )
        assert test_code is not None
        assert error == ""
        assert "test_simple_fn" in test_code

    def test_validate_test_code_accepts_valid_code(self, tmp_path):
        """真实 validate_test_code_for——合法测试代码通过。"""
        code = "import pytest\nfrom target import add\n\ndef test_add():\n    assert add(1, 1) == 2\n"
        is_valid, error = validate_test_code_for(
            "python", code, source_names=["add"], source_module="target"
        )
        assert is_valid is True
        assert error == ""

    def test_validate_test_code_rejects_syntax_error(self, tmp_path):
        """真实 validate_test_code_for——语法错误被拒。"""
        code = "def test_broken(:\n    pass\n"
        is_valid, error = validate_test_code_for(
            "python", code, source_names=["add"], source_module="target"
        )
        assert is_valid is False
        assert "语法" in error or "syntax" in error.lower()

    def test_generate_validated_retries_on_invalid_code(self, tmp_path):
        """真实 generate_validated——LLM 返回非法代码 → 重试。"""
        simple_obj = {
            "name": "test_good",
            "source": "def test_good():\n    pass\n",
            "docstring": "",
            "imports": "",
            "signature": "def test_good()",
            "complexity": 1,
        }
        adapter = MagicMock()
        # 第一次返回语法错误，第二次返回合法代码
        adapter.generate_with_metadata = MagicMock(
            side_effect=[
                LLMResponse(content="import pytest\n\ndef test_bad(:\n    pass\n", model="m"),
                LLMResponse(content="import pytest\n\ndef test_good():\n    assert test_good() == 42\n", model="m"),
                LLMResponse(content="import pytest\n\ndef test_good():\n    assert test_good() == 42\n", model="m"),
            ]
        )
        spec = ALL_SPECS["unit"]
        prompt = build_prompt(spec, simple_obj, "test", "test.py", [])

        test_code, error, analysis = generate_validated(
            llm_adapter=adapter,
            prompt=prompt,
            validate_kwargs={"source_names": ["test_good"], "source_module": "test"},
            max_tokens=4000,
            language="python",
        )
        assert test_code is not None
        assert "test_good" in test_code
