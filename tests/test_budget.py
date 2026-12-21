# -*- coding: utf-8 -*-
"""token 预算上限（--budget）测试——停止信号语义。"""

from trinitycode.core.trinity.budget import budget_exhausted, format_budget_report


# ===========================================================================
# budget_exhausted——达到即停
# ===========================================================================

def test_unlimited_when_none():
    assert budget_exhausted(0, None) is False
    assert budget_exhausted(10_000_000, None) is False  # 花再多也不限


def test_unlimited_when_zero_or_negative():
    assert budget_exhausted(0, 0) is False
    assert budget_exhausted(999, 0) is False
    assert budget_exhausted(999, -5) is False


def test_not_exhausted_below_budget():
    assert budget_exhausted(499, 500) is False


def test_exhausted_at_budget():
    """达到即停——不留"还差一点"的模糊区间。"""
    assert budget_exhausted(500, 500) is True


def test_exhausted_over_budget():
    assert budget_exhausted(501, 500) is True


# ===========================================================================
# format_budget_report——超支如实说
# ===========================================================================

def test_report_within_budget():
    r = format_budget_report(300, 500, 2, 10)
    assert "预算 500" in r and "本轮已用 300" in r
    assert "未超支" in r
    assert "剩余 2 个文件 / 10 个单元未审" in r


def test_report_over_budget_states_overshoot():
    """最后一个文件超支——如实报告超支额（诚实语义）。"""
    r = format_budget_report(800, 500, 1, 3)
    assert "超支 300" in r
    assert "最后一个文件的代价" in r


def test_report_unlimited_returns_empty():
    assert format_budget_report(999, 0, 1, 1) == ""
    assert format_budget_report(999, None, 1, 1) == ""


def test_report_exact_budget_no_overspend_note():
    r = format_budget_report(500, 500, 0, 0)
    assert "未超支" in r
    assert "超支 " not in r  # 不带数字的超支说明（"超支 300"形态）不该出现


def test_report_within_budget_no_stray_paren():
    """真回归（审计发现）：未超支分支曾输出 stray 右括号"未超支）"——
    严格形态断言（宽松的 "未超支" in r 抓不到 stray paren）。"""
    r = format_budget_report(500, 1000, 3, 5)
    assert "本轮已用 500，未超支——剩余" in r  # 逗号后直接"未超支"，无 stray 括号
    assert "未超支）" not in r
    assert r.endswith("（账本已记已审部分）")  # 尾部括号配对完整
