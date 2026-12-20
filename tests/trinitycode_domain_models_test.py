import json

import pytest

from trinitycode.domain.models import StrategyType


# 不变量：非法策略字符串必须被拒绝（大小写敏感、空串、近似值都不能放行）
@pytest.mark.parametrize("bad", ["BASIC", "", "basic ", "structuredx", "deep", None])
def test_StrategyType_rejects_invalid_value(bad):
    valid_values = [m.value for m in StrategyType]
    assert bad not in valid_values
    with pytest.raises(ValueError) as excinfo:
        StrategyType(bad)
    assert "not a valid StrategyType" in str(excinfo.value)
    # 拒绝后枚举成员集合不得被污染（非法值不能悄悄创建新成员）
    assert [m.value for m in StrategyType] == ["basic", "structured", "comprehensive"]


# 缺陷：str+Enum 混入在 Python<3.11 下 __str__ 仍返回 "StrategyType.BASIC"，
# 导致 f-string/日志/拼接产出非策略值。业务期望：字符串化必须等于其 value。
def test_StrategyType_str_interpolation_equals_value():
    for member in StrategyType:
        assert str(member) == member.value
        assert f"{member}" == member.value
        assert "strategy=" + member == "strategy=" + member.value


# 不变量：作为 str 枚举必须可直接 JSON 序列化为纯策略值（配置/请求体传输契约）
def test_StrategyType_json_serializes_to_plain_value():
    payload = {"strategy": StrategyType.STRUCTURED}
    assert json.loads(json.dumps(payload)) == {"strategy": "structured"}
    assert json.dumps(StrategyType.COMPREHENSIVE) == '"comprehensive"'

import pytest
from trinitycode.domain.models import Priority


# 不变量：三个优先级成员的值必须精确为 low/medium/high，且无别名/无多余成员
def test_Priority_members_and_values_exact():
    assert {m.name: m.value for m in Priority} == {
        "LOW": "low",
        "MEDIUM": "medium",
        "HIGH": "high",
    }
    assert len(list(Priority)) == 3
    assert len(set(m.value for m in Priority)) == 3  # 无值别名


# 非法输入必须被拒绝：空串/None/大小写变体/未知等级都不能构造出成员
@pytest.mark.parametrize("bad", ["", "LOW", "High", "critical", "low ", None, 0])
def test_Priority_rejects_invalid_value(bad):
    with pytest.raises(ValueError) as excinfo:
        Priority(bad)
    assert excinfo.type is ValueError
    assert "Priority" in str(excinfo.value)
    # 强断言：非法值既不在合法值集合中，也不等于任何成员
    assert bad not in {m.value for m in Priority}
    assert all(bad != m for m in Priority)


# str 混入契约：成员必须可直接当字符串用（相等/拼接/序列化），且按值反查得到同一成员
def test_Priority_str_mixin_contract():
    assert isinstance(Priority.HIGH, str)
    assert Priority.HIGH == "high"
    assert Priority("medium") is Priority.MEDIUM
    assert Priority.LOW.value == "low"
    assert {"p": Priority.HIGH}["p"] == "high"

import pytest
from trinitycode.domain.models import Paradigm


def test_Paradigm_values_and_str_contract():
    # 不变量：作为 str 枚举，成员必须与其字面值相等且可直接当字符串用（序列化契约）
    assert Paradigm.OOP.value == "oop"
    assert Paradigm.FUNCTIONAL.value == "functional"
    assert Paradigm.MIXED.value == "mixed"
    assert Paradigm.OOP == "oop"
    assert isinstance(Paradigm.MIXED, str)
    assert f"{Paradigm.MIXED.value}" == "mixed"
    assert [p.value for p in Paradigm] == ["oop", "functional", "mixed"]


def test_Paradigm_rejects_invalid_value():
    # 非法输入必须被拒绝：未知范式/大小写变体/空值/None 都不得被静默接受
    valid_values = [m.value for m in Paradigm]
    for bad in ["procedural", "OOP", "Mixed", "", None, 0]:
        assert bad not in valid_values  # 前置：确认该输入确实不属于合法值域
        with pytest.raises(ValueError) as excinfo:
            Paradigm(bad)
        assert "is not a valid Paradigm" in str(excinfo.value)
        assert str(bad) in str(excinfo.value)


def test_Paradigm_lookup_by_name_and_value_roundtrip():
    # 不变量：按名索引与按值构造必须互逆，且成员唯一（无别名合并）
    for member in Paradigm:
        assert Paradigm[member.name] is member
        assert Paradigm(member.value) is member
    assert len({m.value for m in Paradigm}) == len(list(Paradigm))
    assert len(list(Paradigm)) == 3
    with pytest.raises(KeyError):
        Paradigm["oop"]

import json

import pytest

from trinitycode.domain.models import NamingConvention


# 不变量：str 混入枚举用于序列化/拼接时，文本形式必须等于其 value；
# 缺陷：未覆盖 __str__，f-string/format 会输出 "NamingConvention.SNAKE_CASE" 而非 "snake_case"
def test_NamingConvention_str_format_yields_value():
    for member in NamingConvention:
        assert str(member) == member.value
        assert f"{member}" == member.value
        assert "{}".format(member) == member.value


# 不变量：非法/大小写不匹配的取值必须被拒绝（ValueError），不能静默接受或返回成员
def test_NamingConvention_rejects_invalid_value():
    valid_values = {m.value for m in NamingConvention}
    for bad in ["kebab-case", "SNAKE_CASE", "Snake_Case", "", None, 0]:
        assert bad not in valid_values
        with pytest.raises(ValueError) as excinfo:
            NamingConvention(bad)
        assert excinfo.type is ValueError
        assert repr(bad) in str(excinfo.value) or str(bad) in str(excinfo.value)
    # 拒绝之后枚举成员集合必须保持不变（无副作用）
    assert [m.value for m in NamingConvention] == ["snake_case", "camel_case", "pascal_case"]


# 不变量：value 唯一且可无损往返（value -> 成员 -> value），并可直接 JSON 序列化为字符串
def test_NamingConvention_value_roundtrip_and_json():
    values = [m.value for m in NamingConvention]
    assert values == ["snake_case", "camel_case", "pascal_case"]
    assert len(set(values)) == len(values)
    for member in NamingConvention:
        assert NamingConvention(member.value) is member
        assert member == member.value
    assert json.dumps({"naming": NamingConvention.CAMEL_CASE}) == '{"naming": "camel_case"}'

import pytest
from trinitycode.domain.models import TestPattern


# 不变量: 作为 str 枚举，成员的字符串化必须等于其值（用于配置序列化/f-string 拼接）；
# 缺陷: 未定义 __str__，Python<3.11 下 str(member) 返回 "TestPattern.PYTEST" 而非 "pytest"
def test_TestPattern_str_serialization_equals_value():
    assert str(TestPattern.PYTEST) == "pytest"
    assert str(TestPattern.UNTEST) == "unittest"
    assert f"{TestPattern.UNTEST}" == "unittest"


# 不变量: 非法值必须被拒绝（ValueError），且不得静默接受大小写/别名变体
def test_TestPattern_rejects_invalid_values():
    valid_values = {m.value for m in TestPattern}
    for bad in ("", "PYTEST", "Pytest", "nose", "unitest", None, 0):
        assert bad not in valid_values
        with pytest.raises(ValueError) as excinfo:
            TestPattern(bad)
        # 强断言: 异常必须指向被拒绝的具体输入值，而不是任意 ValueError
        assert repr(bad) in str(excinfo.value) or str(bad) in str(excinfo.value)


# 不变量: 枚举成员集合与取值必须完整且唯一（UNTEST 拼写不应污染 value）
def test_TestPattern_members_and_values_exact():
    assert {m.name: m.value for m in TestPattern} == {
        "PYTEST": "pytest",
        "UNTEST": "unittest",
    }
    assert TestPattern("unittest") is TestPattern.UNTEST
    assert isinstance(TestPattern.PYTEST, str)
    assert TestPattern.PYTEST == "pytest"

import pytest
from trinitycode.domain.models import ImportStyle


def test_ImportStyle_str_serialization_matches_value():
    # 缺陷: str 混入 Enum 在 py<3.11 下 str()/format() 返回 "ImportStyle.ABSOLUTE" 而非值,
    # 业务不变量: 作为字符串使用时必须等价于其配置值 "absolute"/"relative"
    assert str(ImportStyle.ABSOLUTE) == "absolute"
    assert str(ImportStyle.RELATIVE) == "relative"
    assert f"{ImportStyle.RELATIVE}" == "relative"
    assert "%s" % ImportStyle.ABSOLUTE == "absolute"


def test_ImportStyle_rejects_invalid_values():
    # 非法构造参数必须被拒绝: 空串/大小写变体/未知风格/None/0 均不得静默通过
    valid_values = {m.value for m in ImportStyle}
    for bad in ["", "ABSOLUTE", "Absolute", "abs", "hybrid", None, 0]:
        assert bad not in valid_values
        with pytest.raises(ValueError) as excinfo:
            ImportStyle(bad)
        # 强断言: 异常必须指向被拒绝的具体输入值, 而非无关错误
        assert repr(bad) in str(excinfo.value)
        assert excinfo.type is ValueError


def test_ImportStyle_value_roundtrip_and_membership():
    # 不变量: 值 <-> 成员双向唯一映射, 且风格集合恰好为 {absolute, relative}
    assert ImportStyle("absolute") is ImportStyle.ABSOLUTE
    assert ImportStyle("relative") is ImportStyle.RELATIVE
    assert ImportStyle.ABSOLUTE.value == "absolute"
    assert ImportStyle.RELATIVE.value == "relative"
    assert {m.value for m in ImportStyle} == {"absolute", "relative"}
    assert len(list(ImportStyle)) == 2
    assert ImportStyle.ABSOLUTE == "absolute"
    assert ImportStyle.ABSOLUTE != ImportStyle.RELATIVE

import json
import pytest
from trinitycode.domain.models import DocstringStyle


# 不变量：枚举只能由已定义的 value 构造；非法/大小写错误/空值/None 必须被拒绝（ValueError），不得静默放行
@pytest.mark.parametrize("bad", ["", "GOOGLE", "Google", "rest", "reST", "numpydoc", None, 0])
def test_DocstringStyle_rejects_invalid_value(bad):
    valid_values = {m.value for m in DocstringStyle}
    assert bad not in valid_values
    with pytest.raises(ValueError) as excinfo:
        DocstringStyle(bad)
    assert excinfo.type is ValueError
    # 拒绝后枚举成员集合不得被污染（不得动态新增成员）
    assert {m.value for m in DocstringStyle} == {"google", "numpy", "sphinx"}


# 不变量：风格集合恰好为 google/numpy/sphinx，值唯一且全小写；str 混入必须与裸字符串等价（可直接做 dict key）
def test_DocstringStyle_members_and_str_mixin_contract():
    assert {m.name for m in DocstringStyle} == {"GOOGLE", "NUMPY", "SPHINX"}
    values = [m.value for m in DocstringStyle]
    assert values == ["google", "numpy", "sphinx"]
    assert len(set(values)) == 3
    for m in DocstringStyle:
        assert isinstance(m, str)
        assert m.value == m.value.lower()
        assert m == m.value
        assert DocstringStyle(m.value) is m
        assert {m.value: 1}[m] == 1


# 缺陷：作为 str 枚举用于配置/序列化输出时，文本化必须产出其 value；
# 自定义 (str, Enum) 未覆盖 __str__，str()/f-string 会输出 "DocstringStyle.GOOGLE" 而非 "google"
def test_DocstringStyle_serializes_to_raw_value():
    for m in DocstringStyle:
        assert str(m) == m.value
        assert f"{m}" == m.value
        assert "%s" % m == m.value
        assert json.loads(json.dumps({"style": m.value}))["style"] == m.value

import ast
import json
from pathlib import Path

import pytest

from trinitycode.domain.models import CodeSegment


def _seg(**kw):
    base = dict(file=Path("m.py"), name="target", start_line=1, end_line=5)
    base.update(kw)
    return CodeSegment(**base)


# BUG: from_dict 在名字不匹配时回退到 parsed.body[0]，把无关的 AST 节点挂到 segment 上。
# 不变量：node 要么为 None，要么其 name 必须等于 segment.name。
def test_CodeSegment_from_dict_must_not_attach_unrelated_node():
    data = _seg(source_code="def other():\n    return 1\n").to_dict()
    restored = CodeSegment.from_dict(data)
    assert restored.node is None or restored.node.name == "target"


# BUG: missing_branches 序列化为 tuple 列表，经 JSON 变成 list，from_dict 用 set() 直接炸
# (TypeError: unhashable type 'list')；序列化往返必须无损且不抛异常。
def test_CodeSegment_json_roundtrip_preserves_missing_branches():
    seg = _seg(missing_branches={(2, 4), (3, 5)}, missing_lines={2, 3}, covered_lines={1})
    payload = json.loads(json.dumps(seg.to_dict()))
    restored = CodeSegment.from_dict(payload)
    assert restored.missing_branches == {(2, 4), (3, 5)}
    assert restored.missing_lines == {2, 3}
    assert restored.covered_lines == {1}


# BUG: coverage_percentage 直接用 len(covered_lines)，未过滤区间外的行，导致 >100%。
# 不变量：覆盖率是 [0,100] 内的比例，只统计 [start_line, end_line] 内的行。
def test_CodeSegment_coverage_percentage_ignores_lines_outside_range():
    seg = _seg(start_line=1, end_line=5, covered_lines={1, 2, 3, 4, 5, 99})
    assert seg.coverage_percentage == pytest.approx(100.0)
    assert seg.is_fully_covered is True

import pytest
from datetime import datetime
from pathlib import Path

from trinitycode.domain.models import CoverageReport


def test_CoverageReport_rejects_covered_lines_exceeding_total():
    # 不变量: covered <= total，覆盖率必须落在 [0,100]；构造非法计数应被拒绝而非算出 150%
    with pytest.raises(ValueError):
        report = CoverageReport(total_lines=100, covered_lines=150)
        assert 0.0 <= report.line_coverage <= 100.0, (
            f"非法计数被放行，line_coverage={report.line_coverage} 超出 [0,100]"
        )


def test_CoverageReport_rejects_inconsistent_test_counts():
    # 不变量: tests_run == passed + failed + skipped；3+2+1=6 != 10 属非法状态，应拒绝
    with pytest.raises(ValueError):
        report = CoverageReport(
            tests_run=10, tests_passed=3, tests_failed=2, tests_skipped=1
        )
        assert report.tests_run == (
            report.tests_passed + report.tests_failed + report.tests_skipped
        ), (
            f"计数不一致被放行: run={report.tests_run} != "
            f"{report.tests_passed}+{report.tests_failed}+{report.tests_skipped}"
        )


def test_CoverageReport_percentages_and_to_dict_consistency(tmp_path):
    # 正常路径: 加权 overall = 0.6*line + 0.4*branch，to_dict 必须与属性一致且 Path 键转 str
    ts = datetime(2024, 1, 2, 3, 4, 5)
    f = tmp_path / "a.py"
    r = CoverageReport(
        total_lines=200, covered_lines=150,
        total_branches=40, covered_branches=20,
        file_coverage={f: {"lines": 75.0}},
        tests_run=10, tests_passed=8, tests_failed=1, tests_skipped=1,
        timestamp=ts,
    )
    assert r.line_coverage == 75.0
    assert r.branch_coverage == 50.0
    assert r.overall_coverage == pytest.approx(65.0)
    assert r.success_rate == pytest.approx(80.0)

    d = r.to_dict()
    assert d["file_coverage"] == {str(f): {"lines": 75.0}}
    assert d["overall_coverage"] == pytest.approx(65.0)
    assert d["success_rate"] == pytest.approx(80.0)
    assert d["timestamp"] == ts.isoformat()

    # 无分支时 overall 应退化为行覆盖率；空报告所有比率必须为 0.0（不得除零）
    assert CoverageReport(total_lines=4, covered_lines=1).overall_coverage == 25.0
    empty = CoverageReport()
    assert (empty.line_coverage, empty.branch_coverage,
            empty.overall_coverage, empty.success_rate) == (0.0, 0.0, 0.0, 0.0)

import pytest
from trinitycode.domain.models import TestResult


# 缺陷1: 无 __post_init__ 校验，负数计数被接受；计数类不变量要求 test_count/passed/failed >= 0
def test_TestResult_rejects_negative_counts():
    baseline = TestResult(test_file="t.py", function_name="f", test_count=3, passed=2, failed=1)
    assert baseline.test_count == 3
    assert baseline.passed == 2
    assert baseline.failed == 1

    invalid_cases = [
        {"test_count": -1, "passed": 0, "failed": 0},
        {"test_count": 3, "passed": -2, "failed": 0},
        {"test_count": 3, "passed": 0, "failed": -1},
    ]
    for case in invalid_cases:
        rejected = False
        try:
            TestResult(test_file="t.py", function_name="f", **case)
        except ValueError:
            rejected = True
        assert rejected is True, f"负数计数必须被拒绝: {case}"


# 缺陷2: success 恒为默认 True，与 failed>0 矛盾；不变量: 有失败用例时 success 必须为 False（to_dict 同步）
def test_TestResult_success_must_reflect_failures():
    r = TestResult(test_file="t.py", function_name="f", test_count=3, passed=1, failed=2)
    assert r.success is False
    d = r.to_dict()
    assert d["success"] is False
    assert d["failed"] == 2 and d["passed"] == 1 and d["test_count"] == 3
    # 计数一致性: passed + failed 不得超过 test_count
    with pytest.raises(ValueError):
        TestResult(test_file="t.py", function_name="f", test_count=1, passed=3, failed=2)


# 缺陷3: coverage 无范围校验（应为 0..100 的百分比）；越界值必须拒绝，0 表示无新增覆盖
def test_TestResult_rejects_out_of_range_coverage():
    zero = TestResult(test_file="t.py", function_name="f", coverage=0.0)
    assert zero.has_new_coverage is False
    assert zero.to_dict()["coverage"] == 0.0
    with pytest.raises(ValueError):
        TestResult(test_file="t.py", function_name="f", coverage=150.0)
    with pytest.raises(ValueError):
        TestResult(test_file="t.py", function_name="f", coverage=-10.0)

import pytest
from pathlib import Path
from datetime import datetime

from trinitycode.domain.models import GenerationResult


# 不变量：成功率是百分比，必须落在 [0,100]；passed 超过 generated（统计口径不一致/重复计数）时
# 当前实现直接 passed/generated*100 会返回 200%，属于明显逻辑错（应校验或按实际执行数计算并夹紧）。
def test_GenerationResult_success_rate_must_never_exceed_100():
    r = GenerationResult(
        total_tests_generated=5,
        total_tests_passed=10,
        total_tests_failed=0,
    )
    rate = r.success_rate
    assert 0.0 <= rate <= 100.0, f"success_rate 越界: {rate}"
    assert r.total_tests_passed + r.total_tests_failed == r.total_tests_generated
    assert r.to_dict()["success_rate"] == pytest.approx(rate)


# 缺陷：dataclass 缺少 __post_init__ 校验，负覆盖率 / 超 100 覆盖率 / 负测试计数被静默接受，
# 破坏「覆盖率 ∈ [0,100]、计数 ≥ 0」的构造后不变量，非法输入必须被拒绝。
def test_GenerationResult_rejects_invalid_construction_values():
    rejected = False
    try:
        GenerationResult(
            initial_coverage=-10.0,
            final_coverage=150.0,
            total_tests_generated=-3,
            total_tests_passed=-1,
        )
    except (ValueError, TypeError):
        rejected = True
    assert rejected, "非法构造参数（负覆盖率/超范围覆盖率/负计数）未被拒绝"

    ok = GenerationResult(initial_coverage=10.0, final_coverage=90.0,
                          total_tests_generated=2, total_tests_passed=2)
    assert 0.0 <= ok.initial_coverage <= 100.0
    assert 0.0 <= ok.final_coverage <= 100.0
    assert ok.total_tests_generated >= 0 and ok.total_tests_passed >= 0


# 不变量：to_dict 是快照，返回的 errors/warnings 列表不得泄漏内部可变引用；
# 同时校验 coverage_improvement / success_rate / timestamp 的具体值。
def test_GenerationResult_to_dict_returns_independent_snapshot():
    ts = datetime(2024, 1, 2, 3, 4, 5)
    r = GenerationResult(
        tests=[Path("a_test.py")],
        initial_coverage=20.0,
        final_coverage=65.5,
        errors=["boom"],
        warnings=["careful"],
        total_tests_generated=4,
        total_tests_passed=3,
        total_tests_failed=1,
        timestamp=ts,
    )
    d = r.to_dict()
    assert d["coverage_improvement"] == pytest.approx(45.5)
    assert r.coverage_improvement == pytest.approx(45.5)
    assert d["success_rate"] == pytest.approx(75.0)
    assert d["tests"] == ["a_test.py"]
    assert d["timestamp"] == "2024-01-02T03:04:05"

    d["errors"].append("injected")
    d["warnings"].clear()
    assert r.errors == ["boom"], "to_dict 泄漏内部 errors 引用"
    assert r.warnings == ["careful"], "to_dict 泄漏内部 warnings 引用"

import pytest
from trinitycode.domain.models import DesignStyle


def test_DesignStyle_rejects_out_of_range_confidence():
    # 不变量: confidence 是概率, 必须落在 [0,1]; 非法值构造应被拒绝而非静默接受
    with pytest.raises(ValueError) as exc_high:
        DesignStyle(paradigm_confidence=1.5)
    assert "confidence" in str(exc_high.value).lower()

    with pytest.raises(ValueError) as exc_low:
        DesignStyle(naming_confidence=-0.1)
    assert "confidence" in str(exc_low.value).lower()

    # 合法边界必须被接受且原值保留
    ok = DesignStyle(paradigm_confidence=1.0, naming_confidence=0.0)
    assert ok.paradigm_confidence == 1.0
    assert ok.naming_confidence == 0.0


def test_DesignStyle_to_dict_does_not_leak_mutable_state():
    # to_dict 是快照导出, 调用方修改返回值不得污染模型内部 sample_patterns (防御性拷贝)
    style = DesignStyle(sample_patterns={"naming": ["get_user"]})
    exported = style.to_dict()
    assert exported["sample_patterns"] == {"naming": ["get_user"]}
    exported["sample_patterns"]["naming"].append("INJECTED")
    exported["sample_patterns"]["evil"] = ["x"]
    assert style.sample_patterns == {"naming": ["get_user"]}


def test_DesignStyle_to_dict_roundtrip_preserves_style():
    # to_dict 必须可无损还原(枚举被降级为 str 后无法重建 => 序列化不对称缺陷)
    from trinitycode.domain.models import Paradigm, DocstringStyle

    style = DesignStyle(
        paradigm=Paradigm.FUNCTIONAL,
        paradigm_confidence=0.9,
        docstring_style=DocstringStyle.NUMPY,
        use_type_hints=True,
    )
    assert style.is_functional_heavy is True
    assert style.is_oop_heavy is False
    assert style.test_function_prefix == "test_"
    assert style.test_class_prefix is None
    ctx = style.to_prompt_context()
    assert "functional style" in ctx and "NumPy-style" in ctx and "type hints" in ctx

    restored = DesignStyle(**style.to_dict())
    assert restored == style
    assert restored.is_functional_heavy is True
    assert restored.to_prompt_context() == ctx

import math
import pytest

from trinitycode.domain.models import ComplexityMetrics


# 缺陷：非负校验只用 `< 0`，NaN 比较恒为 False，导致 halstead_* 接受 NaN，破坏「指标必须为有限非负数」不变量。
@pytest.mark.parametrize("field", ["halstead_volume", "halstead_difficulty", "halstead_effort"])
def test_ComplexityMetrics_rejects_nan_metrics(field):
    with pytest.raises(ValueError) as excinfo:
        ComplexityMetrics(**{field: float("nan")})
    assert field in str(excinfo.value)
    assert ">= 0" in str(excinfo.value)


# 缺陷：同上，无穷大也绕过非负校验；inf 会让 combined_score/effort 变成无意义值，必须拒绝。
def test_ComplexityMetrics_rejects_infinite_halstead_effort():
    with pytest.raises(ValueError) as excinfo:
        ComplexityMetrics(halstead_effort=float("inf"))
    assert "halstead_effort" in str(excinfo.value)
    assert ">= 0" in str(excinfo.value)


# 不变量：to_dict 必须完整、无损地序列化所有字段，且 combined_score 与属性计算一致、priority 为其枚举值。
def test_ComplexityMetrics_to_dict_roundtrip_and_score_consistency():
    m = ComplexityMetrics(
        cyclomatic=10,
        cognitive=4,
        halstead_volume=120.0,
        halstead_difficulty=6.0,
        halstead_effort=720.0,
        maintainability_index=80.0,
        lines_of_code=200,
        comment_ratio=0.25,
    )
    expected_score = 10 * 1.5 + 4 * 0.8 + 6.0 * 0.5 + (100 - 80.0) * 0.3
    assert m.combined_score == pytest.approx(expected_score)

    d = m.to_dict()
    assert d["cyclomatic"] == 10
    assert d["cognitive"] == 4
    assert d["halstead_volume"] == 120.0
    assert d["halstead_difficulty"] == 6.0
    assert d["halstead_effort"] == 720.0
    assert d["maintainability_index"] == 80.0
    assert d["lines_of_code"] == 200
    assert d["comment_ratio"] == 0.25
    assert d["combined_score"] == pytest.approx(expected_score)
    assert d["priority"] == m.priority.value
    assert not any(isinstance(v, float) and math.isnan(v) for v in d.values())

import pytest
from trinitycode.domain.models import TestStrategy, StrategyType, Priority


def _valid_data() -> dict:
    # 用枚举的首个成员构造合法输入，避免硬编码枚举字面量
    return {
        "strategy_type": list(StrategyType)[0].value,
        "priority": list(Priority)[0].value,
        "confidence": 0.8,
    }


def test_TestStrategy_to_dict_from_dict_roundtrip_preserves_all_fields():
    # 不变量：to_dict/from_dict 必须是无损往返，且默认值必须被完整保留
    original = TestStrategy(
        strategy_type=list(StrategyType)[0],
        priority=list(Priority)[0],
        confidence=0.75,
        include_boundary_tests=True,
        include_property_based=True,
        include_mutation_testing=True,
        max_test_cases=25,
        temperature=0.9,
    )
    restored = TestStrategy.from_dict(original.to_dict())
    assert restored.to_dict() == original.to_dict()
    assert restored.confidence == 0.75
    assert restored.max_test_cases == 25
    assert restored.temperature == 0.9
    assert restored.include_boundary_tests is True
    assert restored.include_property_based is True
    assert restored.include_mutation_testing is True

    defaults = TestStrategy.from_dict(_valid_data())
    assert defaults.max_test_cases == 10
    assert defaults.temperature == 0.2
    assert defaults.include_boundary_tests is False
    assert defaults.include_property_based is False
    assert defaults.include_mutation_testing is False


def test_TestStrategy_from_dict_rejects_out_of_range_confidence():
    # 缺陷：confidence 是置信度，必须落在 [0,1]；from_dict 直接透传未校验，非法值被接受
    for bad in (-0.1, 1.5):
        data = _valid_data()
        data["confidence"] = bad
        rejected = False
        message = ""
        try:
            TestStrategy.from_dict(data)
        except ValueError as exc:
            rejected = True
            message = str(exc).lower()
        assert rejected is True, f"confidence={bad} 应被拒绝，实际被接受"
        assert "confidence" in message


def test_TestStrategy_from_dict_rejects_non_positive_max_test_cases():
    # 缺陷：max_test_cases 是生成用例上限，必须 >= 1；0/负数会造成空生成或下游除零，应被拒绝
    for bad in (0, -3):
        data = _valid_data()
        data["max_test_cases"] = bad
        rejected = False
        message = ""
        try:
            TestStrategy.from_dict(data)
        except ValueError as exc:
            rejected = True
            message = str(exc).lower()
        assert rejected is True, f"max_test_cases={bad} 应被拒绝，实际被接受"
        assert "max_test_cases" in message