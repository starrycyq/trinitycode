# === pick_execution_tier ===
import pytest
from unittest.mock import MagicMock
from trinitycode.core.trinity.audit_flow.dispatch import pick_execution_tier
from trinitycode.core.trinity.test_dispatcher import FileInfo


def _make_info(complexities):
    info = FileInfo(path="test.py")
    info.functions = [{"complexity": c} for c in complexities]
    return info


# Bug 1: 当 info.functions 为空时，intensity 被静默忽略——用户显式 floor 不生效
def test_pick_execution_tier_intensity_ignored_when_no_functions():
    # 正常：无函数且显式 intensity 应仍生效（floor）
    info = FileInfo(path="test.py")
    info.functions = []
    assert pick_execution_tier(info, intensity="standard") == "standard"
    assert pick_execution_tier(info, intensity="deep") == "deep"
    assert pick_execution_tier(info, intensity="coverage") == "coverage"

    # 边界：无函数且 intensity=None 应纯复杂度分档（quick）
    assert pick_execution_tier(info) == "quick"

    # 异常：无函数但 intensity 为无效值——当前静默忽略，期望应抛错
    with pytest.raises(ValueError):
        pick_execution_tier(info, intensity="bogus")


# Bug 2: 无效 intensity 被静默忽略，未做校验
def test_pick_execution_tier_invalid_intensity_rejected():
    # 正常：合法 intensity 生效
    info = _make_info([10])
    assert pick_execution_tier(info, intensity="standard") == "standard"
    assert pick_execution_tier(info, intensity="deep") == "deep"
    assert pick_execution_tier(info, intensity="coverage") == "coverage"

    # 边界：intensity=None 纯复杂度
    assert pick_execution_tier(info) == "standard"

    # 异常：非法 intensity 应抛 ValueError 而非静默忽略
    with pytest.raises(ValueError):
        pick_execution_tier(info, intensity="bogus")
    with pytest.raises(ValueError):
        pick_execution_tier(info, intensity="QUICK")


# Bug 3: 复杂度边界阈值与文档一致，但 max_cx=0 时 flooring 仍应生效（已由 Bug 1 覆盖）
def test_pick_execution_tier_thresholds_match_docstring():
    # coverage: max_cx > 25
    assert pick_execution_tier(_make_info([26])) == "coverage"
    # deep: max_cx > 15
    assert pick_execution_tier(_make_info([16])) == "deep"
    # standard: max_cx >= 8
    assert pick_execution_tier(_make_info([8])) == "standard"
    # quick: max_cx < 8
    assert pick_execution_tier(_make_info([7])) == "quick"

    # 边界：恰好等于阈值不升级
    assert pick_execution_tier(_make_info([25])) == "deep"
    assert pick_execution_tier(_make_info([15])) == "standard"
    assert pick_execution_tier(_make_info([7])) == "quick"

    # 边界： flooring 不降档
    assert pick_execution_tier(_make_info([5]), intensity="coverage") == "coverage"
    assert pick_execution_tier(_make_info([20]), intensity="coverage") == "coverage"
    assert pick_execution_tier(_make_info([20]), intensity="deep") == "deep"
    assert pick_execution_tier(_make_info([20]), intensity="standard") == "deep"  # floor 不降档

# === prefilter_low_risk ===
import pytest
import asyncio
from unittest.mock import AsyncMock, patch, MagicMock
from trinitycode.core.trinity.audit_flow.dispatch import prefilter_low_risk
from trinitycode.core.trinity.test_dispatcher import FileInfo
from trinitycode.infrastructure.analyzer.function_analyzer import FunctionAnalysis, RiskLevel

@pytest.mark.asyncio
async def test_prefilter_low_risk_invalid_strategy():
    # 缺陷：无效策略直接返回原始对象，未做任何处理
    info = FileInfo(path="test.py", functions=[])
    result = await prefilter_low_risk(info, "invalid_strategy")
    assert result == info

@pytest.mark.asyncio
async def test_prefilter_low_risk_empty_functions():
    # 边界：空函数列表直接返回原始对象
    info = FileInfo(path="test.py", functions=[])
    result = await prefilter_low_risk(info, "unit")
    assert result == info

@pytest.mark.asyncio
async def test_prefilter_low_risk_import_failure():
    # 缺陷：导入失败静默返回，可能掩盖依赖问题
    info = FileInfo(path="test.py", functions=[{"name": "f1"}])
    with patch("trinitycode.core.trinity.audit_flow.dispatch.FunctionAnalyzer", side_effect=ImportError("missing module")):
        result = await prefilter_low_risk(info, "unit")
    assert result == info

@pytest.mark.asyncio
async def test_prefilter_low_risk_analysis_exception_keeps_function():
    # 缺陷：所有异常都被吞掉，包括可能表示严重错误的异常
    info = FileInfo(path="test.py", functions=[{"name": "f1", "complexity": 1}])
    with patch("trinitycode.core.trinity.audit_flow.dispatch.FunctionAnalyzer") as mock_analyzer_cls:
        mock_analyzer = AsyncMock()
        mock_analyzer.analyze.side_effect = RuntimeError("internal error")
        mock_analyzer_cls.return_value = mock_analyzer
        result = await prefilter_low_risk(info, "unit")
    assert len(result.functions) == 1
    assert result.functions[0]["name"] == "f1"

@pytest.mark.asyncio
async def test_prefilter_low_risk_timeout_propagation():
    # 缺陷：analyzer.analyze 超时不传播，被吞掉
    info = FileInfo(path="test.py", functions=[{"name": "f1", "complexity": 1}])
    with patch("trinitycode.core.trinity.audit_flow.dispatch.FunctionAnalyzer") as mock_analyzer_cls:
        mock_analyzer = AsyncMock()
        mock_analyzer.analyze.side_effect = asyncio.TimeoutError("timeout")
        mock_analyzer_cls.return_value = mock_analyzer
        result = await prefilter_low_risk(info, "unit")
    assert len(result.functions) == 1
    assert result.functions[0]["name"] == "f1"

@pytest.mark.asyncio
async def test_prefilter_low_risk_low_risk_simple_skip():
    # 正常路径：LOW风险且复杂度<=2应跳过
    info = FileInfo(path="test.py", functions=[
        {"name": "getter", "complexity": 1},
        {"name": "complex_func", "complexity": 5}
    ])
    with patch("trinitycode.core.trinity.audit_flow.dispatch.FunctionAnalyzer") as mock_analyzer_cls:
        mock_analyzer = AsyncMock()
        mock_analyzer.analyze.return_value = FunctionAnalysis(
            risk_level=RiskLevel.LOW,
            complexity=1,
            name="getter"
        )
        mock_analyzer_cls.return_value = mock_analyzer
        result = await prefilter_low_risk(info, "unit")
    assert len(result.functions) == 1
    assert result.functions[0]["name"] == "complex_func"

@pytest.mark.asyncio
async def test_prefilter_low_risk_non_low_risk_keep():
    # 正常路径：非LOW风险应保留
    info = FileInfo(path="test.py", functions=[
        {"name": "high_risk", "complexity": 1}
    ])
    with patch("trinitycode.core.trinity.audit_flow.dispatch.FunctionAnalyzer") as mock_analyzer_cls:
        mock_analyzer = AsyncMock()
        mock_analyzer.analyze.return_value = FunctionAnalysis(
            risk_level=RiskLevel.HIGH,
            complexity=1,
            name="high_risk"
        )
        mock_analyzer_cls.return_value = mock_analyzer
        result = await prefilter_low_risk(info, "unit")
    assert len(result.functions) == 1
    assert result.functions[0]["name"] == "high_risk"

@pytest.mark.asyncio
async def test_prefilter_low_risk_complexity_boundary():
    # 边界：复杂度恰好为2应跳过
    info = FileInfo(path="test.py", functions=[
        {"name": "boundary", "complexity": 2}
    ])
    with patch("trinitycode.core.trinity.audit_flow.dispatch.FunctionAnalyzer") as mock_analyzer_cls:
        mock_analyzer = AsyncMock()
        mock_analyzer.analyze.return_value = FunctionAnalysis(
            risk_level=RiskLevel.LOW,
            complexity=2,
            name="boundary"
        )
        mock_analyzer_cls.return_value = mock_analyzer
        result = await prefilter_low_risk(info, "unit")
    assert len(result.functions) == 0

@pytest.mark.asyncio
async def test_prefilter_low_risk_complexity_zero_treated_as_one():
    # 边界：复杂度为0被当作1处理（<=2，仍应跳过）
    info = FileInfo(path="test.py", functions=[
        {"name": "zero_complexity", "complexity": 0}
    ])
    with patch("trinitycode.core.trinity.audit_flow.dispatch.FunctionAnalyzer") as mock_analyzer_cls:
        mock_analyzer = AsyncMock()
        mock_analyzer.analyze.return_value = FunctionAnalysis(
            risk_level=RiskLevel.LOW,
            complexity=0,
            name="zero_complexity"
        )
        mock_analyzer_cls.return_value = mock_analyzer
        result = await prefilter_low_risk(info, "unit")
    assert len(result.functions) == 0

@pytest.mark.asyncio
async def test_prefilter_low_risk_no_functions_attribute():
    # 边界：函数缺少complexity字段时使用默认值1
    info = FileInfo(path="test.py", functions=[
        {"name": "no_complexity"}
    ])
    with patch("trinitycode.core.trinity.audit_flow.dispatch.FunctionAnalyzer") as mock_analyzer_cls:
        mock_analyzer = AsyncMock()
        mock_analyzer.analyze.return_value = FunctionAnalysis(
            risk_level=RiskLevel.LOW,
            complexity=1,
            name="no_complexity"
        )
        mock_analyzer_cls.return_value = mock_analyzer
        result = await prefilter_low_risk(info, "unit")
    assert len(result.functions) == 0

@pytest.mark.asyncio
async def test_prefilter_low_risk_multiple_functions_mixed():
    # 综合测试：混合不同风险级别的多个函数
    info = FileInfo(path="test.py", functions=[
        {"name": "safe_getter", "complexity": 1},
        {"name": "unsafe_func", "complexity": 5},
        {"name": "medium_risk", "complexity": 3}
    ])
    with patch("trinitycode.core.trinity.audit_flow.dispatch.FunctionAnalyzer") as mock_analyzer_cls:
        mock_analyzer = AsyncMock()
        mock_analyzer.analyze.side_effect = [
            FunctionAnalysis(risk_level=RiskLevel.LOW, complexity=1, name="safe_getter"),
            FunctionAnalysis(risk_level=RiskLevel.HIGH, complexity=5, name="unsafe_func"),
            FunctionAnalysis(risk_level=RiskLevel.MEDIUM, complexity=3, name="medium_risk")
        ]
        mock_analyzer_cls.return_value = mock_analyzer
        result = await prefilter_low_risk(info, "unit")
    assert len(result.functions) == 2
    names = [f["name"] for f in result.functions]
    assert "safe_getter" not in names
    assert "unsafe_func" in names
    assert "medium_risk" in names

@pytest.mark.asyncio
async def test_prefilter_low_risk_returns_new_object():
    # 验证返回新对象而非原地修改
    info = FileInfo(path="test.py", functions=[
        {"name": "test_func", "complexity": 1}
    ])
    original_id = id(info)
    with patch("trinitycode.core.trinity.audit_flow.dispatch.FunctionAnalyzer") as mock_analyzer_cls:
        mock_analyzer = AsyncMock()
        mock_analyzer.analyze.return_value = FunctionAnalysis(
            risk_level=RiskLevel.LOW,
            complexity=1,
            name="test_func"
        )
        mock_analyzer_cls.return_value = mock_analyzer
        result = await prefilter_low_risk(info, "unit")
    assert id(result) != original_id
    assert result.functions == []

# === _merge_reports ===
import pytest
from trinitycode.core.trinity.audit_flow.dispatch import _merge_reports
from trinitycode.core.trinity.test_dispatcher import TestReport, FileInfo

def make_report(error=None, functions_tested=0, coverage=0.0, tests_passed=0, tests_failed=0, skipped=False, skip_reason=""):
    return TestReport(
        file=None,
        language="python",
        strategy="chunk",
        functions_tested=functions_tested,
        tests_passed=tests_passed,
        tests_failed=tests_failed,
        coverage=coverage,
        error=error,
        skipped=skipped,
        skip_reason=skip_reason,
    )

def make_fallback():
    return FileInfo(path="/tmp/test.py", language="python")

def test__merge_reports_empty():
    # 空报告列表应返回 skipped 报告
    result = _merge_reports([], make_fallback())
    assert result.skipped is True
    assert result.skip_reason == "分块后无可测内容"
    assert result.error == ""
    assert result.coverage == 0.0

def test__merge_reports_single():
    # 单个报告应原样合并
    rep = make_report(error="err1", functions_tested=5, coverage=80.0, tests_passed=10, tests_failed=2, skipped=False, skip_reason="")
    result = _merge_reports([rep], make_fallback())
    assert result.error == "err1"
    assert result.functions_tested == 5
    assert result.coverage == 80.0
    assert result.tests_passed == 10
    assert result.tests_failed == 2
    assert result.skipped is False
    assert result.skip_reason == ""

def test__merge_reports_multiple_errors_joined():
    # 多个错误应全部用分号连接
    reps = [
        make_report(error="err1"),
        make_report(error="err2"),
        make_report(error=None),
    ]
    result = _merge_reports(reps, make_fallback())
    assert result.error == "err1; err2"

def test__merge_reports_partially_skipped():
    # 部分跳过，整体不跳过，skip_reason 为空
    reps = [
        make_report(skipped=True, skip_reason="reason1"),
        make_report(skipped=False),
    ]
    result = _merge_reports(reps, make_fallback())
    assert result.skipped is False
    assert result.skip_reason == ""

def test__merge_reports_all_skipped():
    # 所有跳过，整体跳过，skip_reason 拼接
    reps = [
        make_report(skipped=True, skip_reason="reason1"),
        make_report(skipped=True, skip_reason="reason2"),
    ]
    result = _merge_reports(reps, make_fallback())
    assert result.skipped is True
    assert result.skip_reason == "reason1; reason2"

def test__merge_reports_coverage_weighted():
    # 覆盖率应按 functions_tested 加权平均
    reps = [
        make_report(functions_tested=10, coverage=100.0),
        make_report(functions_tested=1, coverage=0.0),
    ]
    result = _merge_reports(reps, make_fallback())
    expected = (100.0 * 10 + 0.0 * 1) / 11
    assert abs(result.coverage - expected) < 1e-9

def test__merge_reports_coverage_zero_tested():
    # 总测试数为0时覆盖率应为0
    reps = [
        make_report(functions_tested=0, coverage=50.0),
        make_report(functions_tested=0, coverage=100.0),
    ]
    result = _merge_reports(reps, make_fallback())
    assert result.coverage == 0.0

def test__merge_reports_mixed_skipped_and_errors():
    # 部分跳过但有错误，错误仍应包含
    reps = [
        make_report(skipped=True, error="err1"),
        make_report(skipped=False, error="err2"),
    ]
    result = _merge_reports(reps, make_fallback())
    assert result.skipped is False
    assert result.error == "err1; err2"

def test__merge_reports_fallback_fields():
    # 合并报告应使用 fallback 的 path 和 language
    fb = FileInfo(path="/original.py", language="rust")
    reps = [make_report()]
    result = _merge_reports(reps, fb)
    assert result.file == "/original.py"
    assert result.language == "rust"
