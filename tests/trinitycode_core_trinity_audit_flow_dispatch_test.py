# === _merge_reports ===
import pytest
from trinitycode.core.trinity.audit_flow.dispatch import _merge_reports
from trinitycode.core.trinity.test_dispatcher import TestReport, FileInfo

def _make_report(**overrides):
    fields = dict(
        file="test.py", language="python", strategy="chunk",
        functions_tested=0, tests_passed=0, tests_failed=0,
        coverage=0.0, error="", skipped=False, skip_reason="",
    )
    fields.update(overrides)
    return TestReport(**fields)

def _make_fileinfo():
    return FileInfo(path="test.py", language="python")

# Bug: 当 total_tested==0 时 coverage 用 max() 计算，会高估（小块高覆盖拉高整体），应为 0.0

def test__merge_reports_coverage_zero_when_no_functions_tested():
    # 边界：所有分块 functions_tested=0，merged coverage 应为 0.0 而非 max()
    reports = [
        _make_report(functions_tested=0, coverage=0.5),
        _make_report(functions_tested=0, coverage=0.3),
    ]
    result = _merge_reports(reports, _make_fileinfo())
    assert result.coverage == 0.0

def test__merge_reports_coverage_weighted_average_normal():
    # 正常：加权平均计算正确（回归保护）
    reports = [
        _make_report(functions_tested=10, coverage=0.8),
        _make_report(functions_tested=5, coverage=0.6),
    ]
    result = _merge_reports(reports, _make_fileinfo())
    assert result.functions_tested == 15
    assert result.coverage == pytest.approx((0.8 * 10 + 0.6 * 5) / 15)

def test__merge_reports_coverage_all_skipped_zero_functions():
    # 异常：所有分块均跳过且 functions_tested=0，coverage 应为 0.0
    reports = [
        _make_report(functions_tested=0, coverage=0.9, skipped=True, skip_reason="too small"),
        _make_report(functions_tested=0, coverage=0.7, skipped=True, skip_reason="syntax error"),
    ]
    result = _merge_reports(reports, _make_fileinfo())
    assert result.skipped is True
    assert result.coverage == 0.0

import pytest
from trinitycode.core.trinity.audit_flow.dispatch import _merge_reports
from trinitycode.core.trinity.test_dispatcher import TestReport, FileInfo

def test__merge_reports_coverage_zero_when_no_functions_tested():
    # 缺陷：total_tested==0 时 coverage 用 max() 取值，小块高覆盖会虚高整体覆盖率
    info = FileInfo(path="/test.py", language="python")
    r1 = TestReport(file=info.path, language=info.language, strategy="chunk",
                    functions_tested=0, tests_passed=0, tests_failed=0,
                    coverage=1.0, error="", skipped=False, skip_reason="")
    r2 = TestReport(file=info.path, language=info.language, strategy="chunk",
                    functions_tested=0, tests_passed=0, tests_failed=0,
                    coverage=0.5, error="", skipped=False, skip_reason="")
    result = _merge_reports([r1, r2], info)
    assert result.coverage == 0.0

def test__merge_reports_coverage_zero_when_all_skipped():
    # 缺陷：全跳过时 functions_tested 全为 0，total_tested==0，coverage 应为 0.0
    info = FileInfo(path="/test.py", language="python")
    r1 = TestReport(file=info.path, language=info.language, strategy="chunk",
                    functions_tested=0, tests_passed=0, tests_failed=0,
                    coverage=1.0, error="", skipped=True, skip_reason="无法解析")
    r2 = TestReport(file=info.path, language=info.language, strategy="chunk",
                    functions_tested=0, tests_passed=0, tests_failed=0,
                    coverage=0.3, error="", skipped=True, skip_reason="语法错误")
    result = _merge_reports([r1, r2], info)
    assert result.coverage == 0.0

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
