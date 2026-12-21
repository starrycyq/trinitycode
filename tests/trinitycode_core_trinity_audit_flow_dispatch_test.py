# === pick_execution_tier ===
import pytest
from unittest.mock import MagicMock
from trinitycode.core.trinity.audit_flow.dispatch import pick_execution_tier


def _make_info(complexities):
    """构造 FileInfo mock，functions 列表中每个函数带 complexity 字段。"""
    info = MagicMock()
    info.functions = [{"complexity": c} for c in complexities]
    return info


def _make_info_none_complexity(complexities):
    """构造 FileInfo mock，functions 列表中每个函数 complexity 为 None。"""
    info = MagicMock()
    info.functions = [{"complexity": None} for _ in complexities]
    return info


# --- 基础分档逻辑 ---

def test_pick_execution_tier_empty_functions():
    # 边界：info.functions 为空列表时 max_cx 应为 0，tier 应为 quick
    info = MagicMock()
    info.functions = []
    assert pick_execution_tier(info) == "quick"


def test_pick_execution_tier_low_complexity():
    # 正常路径：复杂度 < 8 时 tier 为 quick
    info = _make_info([3])
    assert pick_execution_tier(info) == "quick"


def test_pick_execution_tier_standard_complexity():
    # 正常路径：8 <= 复杂度 <= 15 时 tier 为 standard
    info = _make_info([10])
    assert pick_execution_tier(info) == "standard"


def test_pick_execution_tier_deep_complexity():
    # 正常路径：16 <= 复杂度 <= 25 时 tier 为 deep
    info = _make_info([20])
    assert pick_execution_tier(info) == "deep"


def test_pick_execution_tier_coverage_complexity():
    # 正常路径：复杂度 > 25 时 tier 为 coverage
    info = _make_info([30])
    assert pick_execution_tier(info) == "coverage"


# --- intensity 下限逻辑 ---

def test_pick_execution_tier_intensity_deep_overrides_coverage():
    # 缺陷：intensity="deep" 应作为下限，但 coverage(>25) 被强制降为 deep，
    # 丢失了 coverage 档位信息——用户显式 deep 不应降级 coverage。
    # 期望行为：coverage 档位不应被 intensity="deep" 降级。
    info = _make_info([30])
    assert pick_execution_tier(info, intensity="deep") == "coverage"


def test_pick_execution_tier_intensity_coverage_not_enforced():
    # 缺陷：intensity="coverage" 应作为下限将 deep/coverage 以下提升到 coverage，
    # 但当前代码只识别 "deep"，coverage 被忽略。
    info = _make_info([20])
    assert pick_execution_tier(info, intensity="coverage") == "coverage"


def test_pick_execution_tier_intensity_standard_not_enforced():
    # 缺陷：intensity="standard" 应作为下限将 quick 提升到 standard，
    # 但当前代码只识别 "deep"，standard 被忽略。
    info = _make_info([3])
    assert pick_execution_tier(info, intensity="standard") == "standard"


def test_pick_execution_tier_intensity_deep_upgrades_standard():
    # 正常路径：intensity="deep" 将 standard 提升到 deep
    info = _make_info([10])
    assert pick_execution_tier(info, intensity="deep") == "deep"


def test_pick_execution_tier_intensity_deep_with_quick():
    # 正常路径：intensity="deep" 将 quick 提升到 deep
    info = _make_info([3])
    assert pick_execution_tier(info, intensity="deep") == "deep"


# --- None / 零值处理 ---

def test_pick_execution_tier_none_complexity():
    # 边界：complexity 为 None 时应视为 0，tier 为 quick
    info = _make_info_none_complexity([None, None])
    assert pick_execution_tier(info) == "quick"


def test_pick_execution_tier_zero_complexity():
    # 边界：complexity 为 0 时 tier 为 quick
    info = _make_info([0])
    assert pick_execution_tier(info) == "quick"


# --- 阈值边界 ---

def test_pick_execution_tier_boundary_8():
    # 边界：复杂度恰好 8 应进入 standard
    info = _make_info([8])
    assert pick_execution_tier(info) == "standard"


def test_pick_execution_tier_boundary_7():
    # 边界：复杂度 7 应仍为 quick
    info = _make_info([7])
    assert pick_execution_tier(info) == "quick"


def test_pick_execution_tier_boundary_15():
    # 边界：复杂度恰好 15 应进入 deep（>15 不满足，>=8 满足 standard）
    # 实际：15 不满足 >15，满足 >=8，所以是 standard
    info = _make_info([15])
    assert pick_execution_tier(info) == "standard"


def test_pick_execution_tier_boundary_16():
    # 边界：复杂度 16 应进入 deep
    info = _make_info([16])
    assert pick_execution_tier(info) == "deep"


def test_pick_execution_tier_boundary_25():
    # 边界：复杂度 25 应进入 deep（>25 不满足）
    info = _make_info([25])
    assert pick_execution_tier(info) == "deep"


def test_pick_execution_tier_boundary_26():
    # 边界：复杂度 26 应进入 coverage
    info = _make_info([26])
    assert pick_execution_tier(info) == "coverage"


# --- max 逻辑 ---

def test_pick_execution_tier_max_complexity_used():
    # 正常路径：多个函数取最大复杂度决定档位
    info = _make_info([3, 5, 20, 10])
    assert pick_execution_tier(info) == "deep"


def test_pick_execution_tier_intensity_deep_with_standard_complexity():
    # 正常路径：intensity="deep" + standard 档位 → deep
    info = _make_info([10])
    assert pick_execution_tier(info, intensity="deep") == "deep"


# --- 混合边界 ---

def test_pick_execution_tier_boundary_7_and_8():
    # 边界：两个函数复杂度 7 和 8，max=8 → standard
    info = _make_info([7, 8])
    assert pick_execution_tier(info) == "standard"


def test_pick_execution_tier_boundary_15_and_16():
    # 边界：两个函数复杂度 15 和 16，max=16 → deep
    info = _make_info([15, 16])
    assert pick_execution_tier(info) == "deep"


def test_pick_execution_tier_boundary_25_and_26():
    # 边界：两个函数复杂度 25 和 26，max=26 → coverage
    info = _make_info([25, 26])
    assert pick_execution_tier(info) == "coverage"

import pytest
from types import SimpleNamespace

from trinitycode.core.trinity.audit_flow.dispatch import pick_execution_tier


def _info(complexities):
    """构造 FileInfo 替身：被测函数只读 info.functions（元素为含 complexity 的 dict）。"""
    return SimpleNamespace(functions=[{"complexity": c} for c in complexities])


def test_pick_execution_tier_coverage_intensity_forces_coverage():
    # 缺陷：docstring 声明"用户强度是下限"，但代码只识别 intensity=="deep"，
    # intensity="coverage" 被静默忽略——低复杂度文件应抬到 coverage 却返回 quick。
    info = _info([5])
    assert pick_execution_tier(info, intensity="coverage") == "coverage"


def test_pick_execution_tier_standard_intensity_forces_standard():
    # 缺陷：intensity="standard" 未作为下限生效——复杂度 5（quick 档）应被抬到 standard，
    # 当前代码返回 quick，把用户显式强度当成了可丢弃的参数。
    info = _info([5])
    assert pick_execution_tier(info, intensity="standard") == "standard"


def test_pick_execution_tier_deep_does_not_downgrade_coverage():
    # 缺陷：intensity=="deep" 无条件覆盖 tier，把复杂度 30 的 coverage 档降级成 deep。
    # "下限"语义只能抬档不能降档（coverage > deep），正确行为应保持 coverage。
    info = _info([30])
    assert pick_execution_tier(info, intensity="deep") == "coverage"


def test_pick_execution_tier_boundaries_and_max_complexity():
    # 边界覆盖：阈值 8/15/25 的档位划分、多函数取最大复杂度、空 functions 兜底。
    # 用 intensity="quick"（最低档）隔离复杂度分档逻辑，避免下限逻辑干扰。
    assert pick_execution_tier(_info([7]), intensity="quick") == "quick"
    assert pick_execution_tier(_info([8]), intensity="quick") == "standard"
    assert pick_execution_tier(_info([15]), intensity="quick") == "standard"
    assert pick_execution_tier(_info([16]), intensity="quick") == "deep"
    assert pick_execution_tier(_info([25]), intensity="quick") == "deep"
    assert pick_execution_tier(_info([26]), intensity="quick") == "coverage"
    assert pick_execution_tier(_info([3, 30]), intensity="quick") == "coverage"
    assert pick_execution_tier(SimpleNamespace(functions=[]), intensity="quick") == "quick"

import pytest
from trinitycode.core.trinity.audit_flow.dispatch import pick_execution_tier


class _StubFileInfo:
    """pick_execution_tier 只读取 info.functions，用轻量桩避免依赖 FileInfo 构造细节。"""

    def __init__(self, functions):
        self.functions = functions


def test_pick_execution_tier_deep_intensity_keeps_coverage():
    # 缺陷：intensity=="deep" 无条件覆盖 tier，把复杂度分档得到的 "coverage" 降级成 "deep"；
    # 文档声明「用户强度是下限」，下限不应把更高档位拉低。
    info = _StubFileInfo([{"complexity": 30}])
    assert pick_execution_tier(info, intensity="deep") == "coverage"


def test_pick_execution_tier_standard_intensity_raises_floor():
    # 缺陷：只有 intensity=="deep" 分支生效，"standard" 未作为下限，
    # 低复杂度分档为 quick 时被直接返回，违反「用户强度是下限」。
    info = _StubFileInfo([{"complexity": 3}])
    assert pick_execution_tier(info, intensity="standard") == "standard"


def test_pick_execution_tier_coverage_intensity_raises_floor():
    # 缺陷：intensity=="coverage" 完全被忽略，低复杂度仍返回 "quick"，
    # 正确行为应按下限语义把档位提升到 "coverage"。
    info = _StubFileInfo([{"complexity": 0}])
    assert pick_execution_tier(info, intensity="coverage") == "coverage"

# === prefilter_low_risk ===
import pytest
import asyncio
from unittest.mock import AsyncMock, patch, MagicMock
from dataclasses import replace

from trinitycode.core.trinity.audit_flow.dispatch import prefilter_low_risk
from trinitycode.core.trinity.test_dispatcher import FileInfo
from trinitycode.infrastructure.analyzer.function_analyzer import FunctionAnalysis, RiskLevel


def _make_info(functions):
    # 兼容两种用法：复杂度数字列表（[_make_info([3])]）或函数 dict 列表
    # （[_make_info([_make_func(...)])]）——数字包装成 {"complexity": c}
    norm = [
        f if isinstance(f, dict) else {"complexity": f}
        for f in functions
    ]
    return FileInfo(
        path="test_module.py",
        functions=norm,
        language="python",
    )


def _make_func(name, source="", complexity=None):
    func = {"name": name, "source": source}
    if complexity is not None:
        func["complexity"] = complexity
    return func


def _make_analysis(risk_level=RiskLevel.LOW):
    analysis = MagicMock(spec=FunctionAnalysis)
    analysis.risk_level = risk_level
    return analysis


@pytest.mark.asyncio
async def test_prefilter_low_risk_skips_low_risk_simple_functions():
    # 缺陷验证：LOW风险且复杂度<=2的函数应被跳过
    funcs = [
        _make_func("get_name", complexity=1),
        _make_func("set_name", complexity=2),
    ]
    info = _make_info(funcs)

    with patch(
        "trinitycode.infrastructure.analyzer.function_analyzer.FunctionAnalyzer"
    ) as MockAnalyzer:
        mock_analyzer = AsyncMock()
        mock_analyzer.analyze = AsyncMock(
            side_effect=[_make_analysis(RiskLevel.LOW), _make_analysis(RiskLevel.LOW)]
        )
        MockAnalyzer.return_value = mock_analyzer

        result = await prefilter_low_risk(info, "unit")

    assert len(result.functions) == 0
    assert mock_analyzer.analyze.await_count == 2


@pytest.mark.asyncio
async def test_prefilter_low_risk_keeps_high_risk_functions():
    # 缺陷验证：HIGH风险函数不应被跳过
    funcs = [_make_func("dangerous_op", complexity=1)]
    info = _make_info(funcs)

    with patch(
        "trinitycode.infrastructure.analyzer.function_analyzer.FunctionAnalyzer"
    ) as MockAnalyzer:
        mock_analyzer = AsyncMock()
        mock_analyzer.analyze = AsyncMock(
            side_effect=[_make_analysis(RiskLevel.HIGH)]
        )
        MockAnalyzer.return_value = mock_analyzer

        result = await prefilter_low_risk(info, "unit")

    assert len(result.functions) == 1
    assert result.functions[0]["name"] == "dangerous_op"


@pytest.mark.asyncio
async def test_prefilter_low_risk_keeps_complex_low_risk_functions():
    # 缺陷验证：LOW风险但复杂度>2的函数不应被跳过
    funcs = [_make_func("complex_low_risk", complexity=5)]
    info = _make_info(funcs)

    with patch(
        "trinitycode.infrastructure.analyzer.function_analyzer.FunctionAnalyzer"
    ) as MockAnalyzer:
        mock_analyzer = AsyncMock()
        mock_analyzer.analyze = AsyncMock(
            side_effect=[_make_analysis(RiskLevel.LOW)]
        )
        MockAnalyzer.return_value = mock_analyzer

        result = await prefilter_low_risk(info, "unit")

    assert len(result.functions) == 1
    assert result.functions[0]["name"] == "complex_low_risk"


@pytest.mark.asyncio
async def test_prefilter_low_risk_returns_original_on_invalid_strategy():
    # 缺陷验证：无效strategy应直接返回原info，不做任何分析
    funcs = [_make_func("some_func", complexity=1)]
    info = _make_info(funcs)

    with patch(
        "trinitycode.infrastructure.analyzer.function_analyzer.FunctionAnalyzer"
    ) as MockAnalyzer:
        result = await prefilter_low_risk(info, "invalid_strategy")

    assert result is info
    MockAnalyzer.assert_not_called()


@pytest.mark.asyncio
async def test_prefilter_low_risk_returns_original_on_empty_functions():
    # 缺陷验证：空functions列表应直接返回原info
    info = _make_info([])

    with patch(
        "trinitycode.infrastructure.analyzer.function_analyzer.FunctionAnalyzer"
    ) as MockAnalyzer:
        result = await prefilter_low_risk(info, "unit")

    assert result is info
    MockAnalyzer.assert_not_called()


@pytest.mark.asyncio
async def test_prefilter_low_risk_keeps_function_on_analysis_exception():
    # 缺陷验证：分析抛异常时函数应保留（宁可多调LLM不漏缺陷）
    funcs = [_make_func("fragile_func", complexity=1)]
    info = _make_info(funcs)

    with patch(
        "trinitycode.infrastructure.analyzer.function_analyzer.FunctionAnalyzer"
    ) as MockAnalyzer:
        mock_analyzer = AsyncMock()
        mock_analyzer.analyze = AsyncMock(side_effect=RuntimeError("analysis failed"))
        MockAnalyzer.return_value = mock_analyzer

        result = await prefilter_low_risk(info, "unit")

    assert len(result.functions) == 1
    assert result.functions[0]["name"] == "fragile_func"


@pytest.mark.asyncio
async def test_prefilter_low_risk_keeps_function_on_non_function_analysis():
    # 缺陷验证：分析返回非FunctionAnalysis实例时应保留函数
    funcs = [_make_func("weird_func", complexity=1)]
    info = _make_info(funcs)

    with patch(
        "trinitycode.infrastructure.analyzer.function_analyzer.FunctionAnalyzer"
    ) as MockAnalyzer:
        mock_analyzer = AsyncMock()
        mock_analyzer.analyze = AsyncMock(return_value="not an analysis")
        MockAnalyzer.return_value = mock_analyzer

        result = await prefilter_low_risk(info, "unit")

    assert len(result.functions) == 1
    assert result.functions[0]["name"] == "weird_func"


@pytest.mark.asyncio
async def test_prefilter_low_risk_default_complexity_when_missing():
    # 缺陷验证：func缺少complexity字段时默认按1处理，LOW风险应被跳过
    funcs = [{"name": "no_complexity_func", "source": "x = 1"}]
    info = _make_info(funcs)

    with patch(
        "trinitycode.infrastructure.analyzer.function_analyzer.FunctionAnalyzer"
    ) as MockAnalyzer:
        mock_analyzer = AsyncMock()
        mock_analyzer.analyze = AsyncMock(
            side_effect=[_make_analysis(RiskLevel.LOW)]
        )
        MockAnalyzer.return_value = mock_analyzer

        result = await prefilter_low_risk(info, "unit")

    assert len(result.functions) == 0


@pytest.mark.asyncio
async def test_prefilter_low_risk_mixed_risk_levels():
    # 缺陷验证：混合风险级别时只跳过LOW且复杂度<=2的
    funcs = [
        _make_func("low_simple", complexity=1),
        _make_func("low_complex", complexity=3),
        _make_func("high_simple", complexity=1),
        _make_func("medium_simple", complexity=2),
    ]
    info = _make_info(funcs)

    with patch(
        "trinitycode.infrastructure.analyzer.function_analyzer.FunctionAnalyzer"
    ) as MockAnalyzer:
        mock_analyzer = AsyncMock()
        mock_analyzer.analyze = AsyncMock(
            side_effect=[
                _make_analysis(RiskLevel.LOW),
                _make_analysis(RiskLevel.LOW),
                _make_analysis(RiskLevel.HIGH),
                _make_analysis(RiskLevel.MEDIUM),
            ]
        )
        MockAnalyzer.return_value = mock_analyzer

        result = await prefilter_low_risk(info, "unit")

    assert len(result.functions) == 3
    kept_names = [f["name"] for f in result.functions]
    assert "low_simple" not in kept_names
    assert "low_complex" in kept_names
    assert "high_simple" in kept_names
    assert "medium_simple" in kept_names


@pytest.mark.asyncio
async def test_prefilter_low_risk_passes_correct_segment_to_analyzer():
    # 缺陷验证：analyzer.analyze应收到正确的Segment(name, source_code)
    funcs = [_make_func("my_func", source="def my_func(): pass", complexity=1)]
    info = _make_info(funcs)

    with patch(
        "trinitycode.infrastructure.analyzer.function_analyzer.FunctionAnalyzer"
    ) as MockAnalyzer:
        mock_analyzer = AsyncMock()
        mock_analyzer.analyze = AsyncMock(return_value=_make_analysis(RiskLevel.LOW))
        MockAnalyzer.return_value = mock_analyzer

        await prefilter_low_risk(info, "unit")

        call_args = mock_analyzer.analyze.call_args
        segment = call_args[0][0]
        assert segment.name == "my_func"
        assert segment.source_code == "def my_func(): pass"


@pytest.mark.asyncio
async def test_prefilter_low_risk_does_not_mutate_original_info():
    # 缺陷验证：原函数列表不应被修改（使用replace而非原地修改）
    funcs = [_make_func("func_a", complexity=1), _make_func("func_b", complexity=1)]
    info = _make_info(funcs)
    original_len = len(info.functions)

    with patch(
        "trinitycode.infrastructure.analyzer.function_analyzer.FunctionAnalyzer"
    ) as MockAnalyzer:
        mock_analyzer = AsyncMock()
        mock_analyzer.analyze = AsyncMock(
            side_effect=[_make_analysis(RiskLevel.LOW), _make_analysis(RiskLevel.LOW)]
        )
        MockAnalyzer.return_value = mock_analyzer

        result = await prefilter_low_risk(info, "unit")

    assert len(info.functions) == original_len
    assert result is not info
    assert len(result.functions) == 0


@pytest.mark.asyncio
async def test_prefilter_low_risk_import_error_returns_original():
    # 缺陷验证：ImportError时应返回原info不做过滤
    funcs = [_make_func("some_func", complexity=1)]
    info = _make_info(funcs)

    with patch.dict("sys.modules", {"trinitycode": None}):
        import builtins
        real_import = builtins.__import__

        def mock_import(name, *args, **kwargs):
            if "function_analyzer" in name:
                raise ImportError("No module named 'function_analyzer'")
            return real_import(name, *args, **kwargs)

        with patch.object(builtins, "__import__", side_effect=mock_import):
            result = await prefilter_low_risk(info, "unit")

    assert result is info
    assert len(result.functions) == 1


@pytest.mark.asyncio
async def test_prefilter_low_risk_all_functions_skipped():
    # 缺陷验证：所有函数都是LOW风险简单函数时返回空列表
    funcs = [
        _make_func("a", complexity=1),
        _make_func("b", complexity=2),
        _make_func("c", complexity=1),
    ]
    info = _make_info(funcs)

    with patch(
        "trinitycode.infrastructure.analyzer.function_analyzer.FunctionAnalyzer"
    ) as MockAnalyzer:
        mock_analyzer = AsyncMock()
        mock_analyzer.analyze = AsyncMock(
            side_effect=[
                _make_analysis(RiskLevel.LOW),
                _make_analysis(RiskLevel.LOW),
                _make_analysis(RiskLevel.LOW),
            ]
        )
        MockAnalyzer.return_value = mock_analyzer

        result = await prefilter_low_risk(info, "unit")

    assert result.functions == []
    assert mock_analyzer.analyze.await_count == 3


@pytest.mark.asyncio
async def test_prefilter_low_risk_no_functions_skipped():
    # 缺陷验证：没有函数被跳过时functions列表保持不变
    funcs = [_make_func("only_func", complexity=5)]
    info = _make_info(funcs)

    with patch(
        "trinitycode.infrastructure.analyzer.function_analyzer.FunctionAnalyzer"
    ) as MockAnalyzer:
        mock_analyzer = AsyncMock()
        mock_analyzer.analyze = AsyncMock(
            side_effect=[_make_analysis(RiskLevel.HIGH)]
        )
        MockAnalyzer.return_value = mock_analyzer

        result = await prefilter_low_risk(info, "unit")

    assert len(result.functions) == 1
    assert result.functions[0] is funcs[0]


@pytest.mark.asyncio
async def test_prefilter_low_risk_validates_all_strategies():
    # 缺陷验证：所有6种有效strategy都应触发过滤
    valid_strategies = ["unit", "module", "mock", "async", "circular", "class"]
    for strategy in valid_strategies:
        funcs = [_make_func("test_func", complexity=1)]
        info = _make_info(funcs)

        with patch(
            "trinitycode.infrastructure.analyzer.function_analyzer.FunctionAnalyzer"
        ) as MockAnalyzer:
            mock_analyzer = AsyncMock()
            mock_analyzer.analyze = AsyncMock(
                side_effect=[_make_analysis(RiskLevel.LOW)]
            )
            MockAnalyzer.return_value = mock_analyzer

            result = await prefilter_low_risk(info, strategy)

        assert len(result.functions) == 0, f"Strategy '{strategy}' should trigger prefilter"


@pytest.mark.asyncio
async def test_prefilter_low_risk_partial_failure_keeps_remaining():
    # 缺陷验证：部分分析失败时，失败的函数保留，成功的按规则过滤
    funcs = [
        _make_func("will_fail", complexity=1),
        _make_func("low_risk", complexity=1),
        _make_func("high_risk", complexity=1),
    ]
    info = _make_info(funcs)

    with patch(
        "trinitycode.infrastructure.analyzer.function_analyzer.FunctionAnalyzer"
    ) as MockAnalyzer:
        mock_analyzer = AsyncMock()
        mock_analyzer.analyze = AsyncMock(
            side_effect=[
                RuntimeError("fail"),
                _make_analysis(RiskLevel.LOW),
                _make_analysis(RiskLevel.HIGH),
            ]
        )
        MockAnalyzer.return_value = mock_analyzer

        result = await prefilter_low_risk(info, "unit")

    assert len(result.functions) == 2
    kept_names = [f["name"] for f in result.functions]
    assert "will_fail" in kept_names
    assert "low_risk" not in kept_names
    assert "high_risk" in kept_names

# === _merge_reports ===
import pytest
from trinitycode.core.trinity.audit_flow.dispatch import _merge_reports
from trinitycode.core.trinity.test_dispatcher import FileInfo, TestReport


def _make_report(**kwargs):
    defaults = dict(
        file="chunk.py",
        language="python",
        strategy="chunk",
        functions_tested=0,
        tests_passed=0,
        tests_failed=0,
        coverage=0.0,
        error="",
        skipped=False,
        skip_reason="",
    )
    defaults.update(kwargs)
    return TestReport(**defaults)


def _make_fallback(**kwargs):
    defaults = dict(
        path="original.py",
        language="python",
    )
    defaults.update(kwargs)
    return FileInfo(**defaults)


def test__merge_reports_empty_returns_skipped():
    # Edge case: empty reports list should return a skipped report with specific reason
    result = _merge_reports([], _make_fallback())
    assert result.file == "original.py"
    assert result.language == "python"
    assert result.strategy == "chunk"
    assert result.skipped is True
    assert result.skip_reason == "分块后无可测内容"


def test__merge_reports_sums_counts():
    # Correct behavior: counts should be summed across all chunk reports
    reports = [
        _make_report(functions_tested=3, tests_passed=2, tests_failed=1),
        _make_report(functions_tested=5, tests_passed=4, tests_failed=1),
    ]
    result = _merge_reports(reports, _make_fallback())
    assert result.functions_tested == 8
    assert result.tests_passed == 6
    assert result.tests_failed == 2


def test__merge_reports_uses_fallback_file_and_language():
    # Correct behavior: file and language should come from fallback, not from individual reports
    reports = [
        _make_report(file="chunk1.py", language="javascript"),
        _make_report(file="chunk2.py", language="javascript"),
    ]
    result = _merge_reports(reports, _make_fallback())
    assert result.file == "original.py"
    assert result.language == "python"


def test__merge_reports_error_from_second_report():
    # Correct behavior: error should be propagated even if first report has no error
    reports = [
        _make_report(error=""),
        _make_report(error="error2"),
    ]
    result = _merge_reports(reports, _make_fallback())
    assert result.error == "error2"


def test__merge_reports_multiple_errors_only_first_kept():
    # Bug: only first error is kept, subsequent errors are silently dropped
    # Correct behavior: all errors should be aggregated so no failure is hidden
    reports = [
        _make_report(error="error1"),
        _make_report(error="error2"),
    ]
    result = _merge_reports(reports, _make_fallback())
    assert result.error == "error1; error2"


def test__merge_reports_coverage_uses_max_not_average():
    # Correct behavior: coverage should be max across chunks, not average
    reports = [
        _make_report(coverage=0.3),
        _make_report(coverage=0.7),
    ]
    result = _merge_reports(reports, _make_fallback())
    assert result.coverage == 0.7


def test__merge_reports_all_skipped_no_skip_reason():
    # Correct behavior: when all reports are skipped, skip_reason from first skipped report
    reports = [
        _make_report(skipped=True, skip_reason="no content"),
        _make_report(skipped=True, skip_reason=""),
    ]
    result = _merge_reports(reports, _make_fallback())
    assert result.skipped is True
    assert result.skip_reason == "no content"


def test__merge_reports_skip_reason_from_non_skipped_report():
    # Bug: skip_reason leaks from a skipped chunk into a non-skipped merged report
    # Correct behavior: when merged.skipped is False, skip_reason should be ""
    reports = [
        _make_report(skipped=True, skip_reason="no content in chunk 1"),
        _make_report(skipped=False, skip_reason=""),
    ]
    result = _merge_reports(reports, _make_fallback())
    assert result.skipped is False
    assert result.skip_reason == ""

import pytest
from trinitycode.core.trinity.audit_flow.dispatch import _merge_reports
from trinitycode.core.trinity.test_dispatcher import FileInfo, TestReport


def _make_report(**kwargs):
    defaults = dict(
        file="a.py", language="python", strategy="chunk",
        functions_tested=0, tests_passed=0, tests_failed=0,
        coverage=0.0, error="", skipped=False, skip_reason="",
    )
    defaults.update(kwargs)
    return TestReport(**defaults)


def test__merge_reports_skip_reason_inconsistency():
    # Bug: skipped=False but skip_reason is non-empty
    # When some reports are skipped and some are not, the merged report
    # should not carry a skip_reason since it is not fully skipped
    r1 = _make_report(skipped=True, skip_reason="no functions")
    r2 = _make_report(skipped=False, skip_reason="")
    result = _merge_reports([r1, r2], _make_fallback())
    assert result.skipped is False
    assert result.skip_reason == ""


def test__merge_reports_error_loss():
    # Bug: only first error is kept, other errors are silently lost
    # When multiple chunks fail with different errors, all should be preserved
    r1 = _make_report(error="timeout")
    r2 = _make_report(error="syntax error")
    result = _merge_reports([r1, r2], _make_fallback())
    assert "timeout" in result.error
    assert "syntax error" in result.error


def test__merge_reports_coverage_overestimate():
    # Bug: coverage uses max() instead of weighted average by functions_tested
    # max() overestimates when one chunk has high coverage on few functions
    r1 = _make_report(functions_tested=1, coverage=1.0)
    r2 = _make_report(functions_tested=99, coverage=0.5)
    result = _merge_reports([r1, r2], _make_fallback())
    # Expected: weighted average = (1*1.0 + 99*0.5) / 100 = 0.505
    assert result.coverage == pytest.approx(0.505)

import pytest
from trinitycode.core.trinity.audit_flow.dispatch import _merge_reports
from trinitycode.core.trinity.test_dispatcher import FileInfo, TestReport


def _report(**kw):
    defaults = dict(
        file="", language="", strategy="chunk",
        functions_tested=0, tests_passed=0, tests_failed=0,
        coverage=0.0, error="", skipped=False, skip_reason="",
    )
    defaults.update(kw)
    return TestReport(**defaults)


def _fallback(**kw):
    defaults = dict(path="test.py", language="python")
    defaults.update(kw)
    return FileInfo(**defaults)


def test__merge_reports_empty_returns_skipped():
    # Edge: empty reports list should return a skipped report with fallback file info
    result = _merge_reports([], _fallback())
    assert result.file == "test.py"
    assert result.language == "python"
    assert result.strategy == "chunk"
    assert result.skipped is True
    assert result.skip_reason == "分块后无可测内容"


def test__merge_reports_partial_skip_inconsistent_skip_reason():
    # Bug: skipped=all(...) is False when some chunks not skipped,
    # but skip_reason still picks up reason from a skipped chunk — inconsistent state
    reports = [
        _report(skipped=True, skip_reason="no functions in chunk 0"),
        _report(skipped=False),
    ]
    result = _merge_reports(reports, _fallback())
    assert result.skipped is False
    assert result.skip_reason == ""


def test__merge_reports_multiple_errors_should_join_all():
    # Bug: only first error kept (errors[0]), losing subsequent errors
    reports = [
        _report(error="syntax error in chunk 0"),
        _report(error="timeout in chunk 1"),
    ]
    result = _merge_reports(reports, _fallback())
    assert result.error == "syntax error in chunk 0; timeout in chunk 1"


def test__merge_reports_all_skipped_should_join_reasons():
    # Bug: only first skip_reason kept (next(...)), losing other reasons
    reports = [
        _report(skipped=True, skip_reason="no functions in chunk 0"),
        _report(skipped=True, skip_reason="empty file chunk 1"),
    ]
    result = _merge_reports(reports, _fallback())
    assert result.skipped is True
    assert result.skip_reason == "no functions in chunk 0; empty file chunk 1"
