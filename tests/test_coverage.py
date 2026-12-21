# -*- coding: utf-8 -*-
"""覆盖率基线（coverage）测试——delta 形态 + 套件计数解析。

run_suite_coverage 真跑套件（分钟级）——只在真实端到端验证；
单测覆盖纯函数：format_coverage_delta 全分支、_count_collected。
"""

from trinitycode.core.trinity.coverage import _count_collected, format_coverage_delta


# ===========================================================================
# format_coverage_delta——审计前后指标改变（用户核心反馈诉求）
# ===========================================================================

def test_delta_improvement():
    r = format_coverage_delta(
        {"total_pct": 43.2, "error": None},
        {"total_pct": 45.1, "error": None, "files_measured": 26},
    )
    assert "43.2% → 45.1%" in r
    assert "+1.9%" in r
    assert "26 个文件被测" in r


def test_delta_regression_shows_negative():
    r = format_coverage_delta(
        {"total_pct": 50.0, "error": None},
        {"total_pct": 48.5, "error": None},
    )
    assert "50.0% → 48.5%" in r
    assert "-1.5%" in r  # 回归如实显示负数


def test_delta_unchanged():
    r = format_coverage_delta(
        {"total_pct": 45.0, "error": None},
        {"total_pct": 45.0, "error": None},
    )
    assert "45.0% → 45.0%" in r
    assert "0.0%" in r


def test_delta_unavailable_when_error():
    r = format_coverage_delta(
        {"total_pct": None, "error": "pytest-cov 未装"},
        {"total_pct": None, "error": None},
    )
    assert "覆盖率不可用" in r


def test_delta_missing_side_returns_empty():
    assert format_coverage_delta(None, {"total_pct": 45.0}) == ""
    assert format_coverage_delta({"total_pct": 45.0}, None) == ""
    assert format_coverage_delta(
        {"total_pct": None}, {"total_pct": 45.0}) == ""


# ===========================================================================
# _count_collected——套件收集数解析
# ===========================================================================

def test_count_collected():
    assert _count_collected("3 tests collected in 1.2s") == 3
    assert _count_collected("1 test collected") == 1
    assert _count_collected("no match here") == 0
    assert _count_collected("") == 0
