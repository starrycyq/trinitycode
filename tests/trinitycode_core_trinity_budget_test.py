# === budget_exhausted ===
import pytest
from trinitycode.core.trinity.budget import budget_exhausted


def test_budget_exhausted_exactly_at_budget():
    # 边界: spent == budget 应判定为已耗尽（文档明确 spent >= budget 即停）
    # 若代码误写为 spent > budget，此测试会失败
    assert budget_exhausted(10, 10) is True


def test_budget_exhausted_unlimited_budget_variants():
    # 边界: None/0/负数预算 = 不限，应一律返回 False
    # 覆盖 not budget 与 budget <= 0 两条短路路径
    assert budget_exhausted(999, None) is False
    assert budget_exhausted(999, 0) is False
    assert budget_exhausted(999, -1) is False


def test_budget_exhausted_below_and_above_budget():
    # 边界: spent < budget 未耗尽，spent > budget 已耗尽
    assert budget_exhausted(5, 10) is False
    assert budget_exhausted(15, 10) is True

# === format_budget_report ===
import pytest
from trinitycode.core.trinity.budget import format_budget_report


def test_format_budget_report_none_budget_returns_empty():
    # 边界: budget=None，not budget 为 True，应返回空字符串
    result = format_budget_report(spent=100, budget=None, remaining_files=3, remaining_units=5)
    assert result == ""


def test_format_budget_report_zero_budget_returns_empty():
    # 边界: budget=0，not budget 为 True，应返回空字符串
    result = format_budget_report(spent=100, budget=0, remaining_files=3, remaining_units=5)
    assert result == ""


def test_format_budget_report_negative_budget_returns_empty():
    # 边界: budget<0，budget <= 0 为 True，应返回空字符串
    result = format_budget_report(spent=100, budget=-500, remaining_files=3, remaining_units=5)
    assert result == ""


def test_format_budget_report_over_budget():
    # 正常场景: spent > budget，应显示超支金额，括号匹配正确
    result = format_budget_report(spent=1500, budget=1000, remaining_files=3, remaining_units=5)
    expected = (
        "预算停止: 预算 1,000 token，本轮已用 1,500"
        "（超支 500——最后一个文件的代价）"
        "——剩余 3 个文件 / 5 个单元未审"
        "——下次 audit 继续（账本已记已审部分）"
    )
    assert result == expected


def test_format_budget_report_not_over_budget_stray_paren():
    # Bug: spent < budget 时，代码输出 "，未超支）" —— 多了一个不匹配的右括号 ）
    # 业务期望: 应为 "，未超支"（无多余右括号）
    result = format_budget_report(spent=500, budget=1000, remaining_files=3, remaining_units=5)
    expected = (
        "预算停止: 预算 1,000 token，本轮已用 500，未超支"
        "——剩余 3 个文件 / 5 个单元未审"
        "——下次 audit 继续（账本已记已审部分）"
    )
    assert result == expected


def test_format_budget_report_exactly_at_budget():
    # 边界: spent == budget，over=False，应显示未超支（无多余括号）
    result = format_budget_report(spent=1000, budget=1000, remaining_files=0, remaining_units=0)
    expected = (
        "预算停止: 预算 1,000 token，本轮已用 1,000，未超支"
        "——剩余 0 个文件 / 0 个单元未审"
        "——下次 audit 继续（账本已记已审部分）"
    )
    assert result == expected
