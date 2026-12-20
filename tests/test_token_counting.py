# -*- coding: utf-8 -*-
"""token 计数模块测试（2026-12-20）——额度消耗可见性。"""

import pytest

from trinitycode.infrastructure.llm.adapters import LLMResponse


# ===========================================================================
# _CurlLLMAdapter._parse_usage——响应 usage 解析
# ===========================================================================

def test_parse_usage_full_with_reasoning():
    """完整 usage（含 reasoning_tokens）——推理吃额度的可见性维度。"""
    from trinitycode.tui.app import _CurlLLMAdapter

    resp = {
        "choices": [{"message": {"content": "ok"}}],
        "usage": {
            "prompt_tokens": 1200,
            "completion_tokens": 800,
            "completion_tokens_details": {"reasoning_tokens": 600},
        },
    }
    assert _CurlLLMAdapter._parse_usage(resp) == (1200, 800, 600)


def test_parse_usage_missing_usage_is_zero():
    """usage 缺失（畸形响应）——回 0，不抛异常影响主流程。"""
    from trinitycode.tui.app import _CurlLLMAdapter

    assert _CurlLLMAdapter._parse_usage({"choices": []}) == (0, 0, 0)
    assert _CurlLLMAdapter._parse_usage({}) == (0, 0, 0)


def test_parse_usage_malformed_values():
    """usage 值非数字——回 0，不炸。"""
    from trinitycode.tui.app import _CurlLLMAdapter

    resp = {"usage": {"prompt_tokens": "many", "completion_tokens": None}}
    assert _CurlLLMAdapter._parse_usage(resp) == (0, 0, 0)


def test_parse_usage_details_not_dict():
    """completion_tokens_details 不是 dict——reasoning 回 0。"""
    from trinitycode.tui.app import _CurlLLMAdapter

    resp = {"usage": {"prompt_tokens": 10, "completion_tokens": 5,
                      "completion_tokens_details": "bad"}}
    assert _CurlLLMAdapter._parse_usage(resp) == (10, 5, 0)


# ===========================================================================
# adapter 累计 + 快照
# ===========================================================================

def test_adapter_usage_accumulates_and_resets():
    """get_usage 快照、reset_usage 清零（audit_runner 靠快照差按文件归因）。"""
    from trinitycode.tui.app import _CurlLLMAdapter

    adapter = _CurlLLMAdapter(key="k", model="m", url="http://x")
    assert adapter.get_usage() == {
        "prompt_tokens": 0, "completion_tokens": 0,
        "reasoning_tokens": 0, "calls": 0,
    }
    adapter._total_usage["prompt_tokens"] += 100
    adapter._total_usage["calls"] += 1
    assert adapter.get_usage()["prompt_tokens"] == 100
    adapter.reset_usage()
    assert adapter.get_usage() == {
        "prompt_tokens": 0, "completion_tokens": 0,
        "reasoning_tokens": 0, "calls": 0,
    }


def test_llm_response_has_reasoning_field():
    """LLMResponse 带 reasoning_tokens——响应级归因。"""
    r = LLMResponse(content="x", model="m", reasoning_tokens=42)
    assert r.reasoning_tokens == 42
    default_r = LLMResponse(content="x", model="m")
    assert default_r.reasoning_tokens == 0


# ===========================================================================
# curl cross-platform (2026-12-20 CI measured lesson)
# ===========================================================================

def test_curl_binary_platform():
    """curl 二进制名跨平台——Windows 用 curl.exe，Linux/macOS 用 curl。

    2026-12-20 CI 实测：硬编码 curl.exe 在 ubuntu runner 上每个文件
    秒挂 [Errno 2]。Linux 分支由 CI 实测覆盖，本机验证 Windows 分支。
    """
    import sys

    from trinitycode.tui.app import _CurlLLMAdapter

    expected = "curl.exe" if sys.platform == "win32" else "curl"
    assert _CurlLLMAdapter._curl_binary() == expected


# ===========================================================================
# build_summary token aggregation
# ===========================================================================

def test_build_summary_token_aggregation():
    """汇总聚合 token 总量 + 推理占比（验证"推理吃额度"的数据源）。"""
    from trinitycode.core.trinity.audit_runner import build_summary

    results = [
        {"passed": 1, "failed": 0, "coverage": 80,
         "tokens": {"prompt_tokens": 1000, "completion_tokens": 500,
                    "reasoning_tokens": 300, "calls": 2}},
        {"passed": 0, "failed": 1, "coverage": 0,
         "tokens": {"prompt_tokens": 2000, "completion_tokens": 1000,
                    "reasoning_tokens": 900, "calls": 3}},
        {"passed": 0, "failed": 0, "coverage": 0},  # 无 token（旧 checkpoint）
    ]
    s = build_summary(results)
    assert s["tokens"]["total"] == 4500
    assert s["tokens"]["reasoning"] == 1200
    assert s["tokens"]["calls"] == 5
    assert s["tokens"]["reasoning_share"] == pytest.approx(1200 / 4500)


def test_build_summary_empty_results_no_tokens():
    """空结果——token 字段为 0，不炸。"""
    from trinitycode.core.trinity.audit_runner import build_summary

    s = build_summary([])
    assert s["tokens"]["total"] == 0
    assert s["tokens"]["calls"] == 0
