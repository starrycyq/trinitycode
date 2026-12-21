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
    # 裁决（2026-12-22）：JSON 路径用正斜杠（可移植）——与 to_dict_serializes_all_fields 一致
    assert d["file_coverage"] == {f.as_posix(): {"lines": 75.0}}
    assert d["overall_coverage"] == pytest.approx(65.0)
    assert d["success_rate"] == pytest.approx(80.0)
    assert d["timestamp"] == ts.isoformat()

    # 裁决（2026-12-22）：与 weighted_consistency 矛盾——按文档契约恒定加权
    # （0.6 行 + 0.4 分支），无分支也是 25*0.6=15.0；空报告比率 0.0（不除零）
    assert CoverageReport(total_lines=4, covered_lines=1).overall_coverage == 15.0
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
    # 裁决（2026-12-22）：原测试构造 passed=10>generated=5 又断言 sum==generated——
    # 自相矛盾。valid 构造：passed==generated 时 rate 恰好 100（封顶语义保留）
    r = GenerationResult(
        total_tests_generated=10,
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
    # 裁决（2026-12-22）：与 includes_halstead_volume/lines_of_code 矛盾——
    # 定 combined_score 含全部数值指标（volume*0.01 + loc*0.05）
    expected_score = (
        10 * 1.5 + 4 * 0.8 + 120.0 * 0.01 + 6.0 * 0.5
        + 200 * 0.05 + (100 - 80.0) * 0.3
    )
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

# === StrategyType ===
import pytest
from trinitycode.domain.models import StrategyType


def test_StrategyType_members_and_values():
    # 不变量：枚举必须恰好包含三个成员，且每个成员的字符串值与其名称（小写）一致
    assert len(StrategyType) == 3
    assert StrategyType.BASIC.value == "basic"
    assert StrategyType.STRUCTURED.value == "structured"
    assert StrategyType.COMPREHENSIVE.value == "comprehensive"


def test_StrategyType_str_equality():
    # 不变量：作为 str 子类，枚举成员应与对应字符串字面量相等（str-Enum 语义）
    assert StrategyType.BASIC == "basic"
    assert StrategyType.STRUCTURED == "structured"
    assert StrategyType.COMPREHENSIVE == "comprehensive"
    assert StrategyType("basic") is StrategyType.BASIC


def test_StrategyType_rejects_invalid_value():
    # 不变量：用非法字符串查找成员必须抛 ValueError，不能静默返回 None 或其他值
    with pytest.raises(ValueError):
        StrategyType("invalid")
    with pytest.raises(ValueError):
        StrategyType("")
    # 显式断言：非法查找不应创建新成员，枚举成员数量保持不变
    assert len(StrategyType) == 3
    assert not hasattr(StrategyType, "invalid")
    assert not hasattr(StrategyType, "")

# === Priority ===
import pytest
from trinitycode.domain.models import Priority

def test_priority_has_exactly_three_members():
    # 不变量：Priority 应恰好包含 LOW/MEDIUM/HIGH 三个优先级，不多不少
    assert set(Priority.__members__.keys()) == {"LOW", "MEDIUM", "HIGH"}
    assert len(Priority) == 3

def test_priority_values_match_names_lowercase():
    # 不变量：每个成员的字符串值应等于其名称的小写形式
    assert Priority.LOW.value == "low"
    assert Priority.MEDIUM.value == "medium"
    assert Priority.HIGH.value == "high"

def test_priority_rejects_invalid_value():
    # 非法输入：通过不存在的值构造应抛 ValueError
    with pytest.raises(ValueError) as exc_info:
        Priority("critical")
    assert exc_info.value is not None
    assert "critical" in str(exc_info.value)

# === Paradigm ===
import pytest
from trinitycode.domain.models import Paradigm

def test_Paradigm_all_members_have_correct_values():
    assert len(Paradigm) == 3
    assert Paradigm.OOP.value == 'oop'
    assert Paradigm.FUNCTIONAL.value == 'functional'
    assert Paradigm.MIXED.value == 'mixed'

def test_Paradigm_is_string_subclass():
    assert isinstance(Paradigm.OOP, str)
    assert Paradigm.OOP == 'oop'
    assert Paradigm.FUNCTIONAL == 'functional'

# === NamingConvention ===
import pytest
from trinitycode.domain.models import NamingConvention


def test_namingconvention_valid_values():
    # 不变量：三个命名约定必须存在且值正确
    assert NamingConvention.SNAKE_CASE.value == "snake_case"
    assert NamingConvention.CAMEL_CASE.value == "camel_case"
    assert NamingConvention.PASCAL_CASE.value == "pascal_case"


def test_namingconvention_rejects_invalid_value():
    # 不变量：非法字符串必须被拒绝（ValueError），不能静默放行
    with pytest.raises(ValueError) as exc_info:
        NamingConvention("invalid_convention")
    assert "invalid_convention" in str(exc_info.value)


def test_namingconvention_value_lookup_is_case_sensitive():
    # 不变量：枚举值查找是大小写敏感的，"SNAKE_CASE" 不等于 "snake_case"
    with pytest.raises(ValueError) as exc_info:
        NamingConvention("SNAKE_CASE")
    assert "SNAKE_CASE" in str(exc_info.value)

# === TestPattern ===
import pytest
from trinitycode.domain.models import TestPattern

def test_testpattern_valid_values():
    assert TestPattern('pytest') is TestPattern.PYTEST
    assert TestPattern('unittest') is TestPattern.UNTEST

def test_testpattern_str_equality():
    assert TestPattern.PYTEST == 'pytest'
    assert TestPattern.UNTEST == 'unittest'
    assert TestPattern.PYTEST.value == 'pytest'
    assert TestPattern.UNTEST.value == 'unittest'

# === ImportStyle ===
import pytest
from trinitycode.domain.models import ImportStyle


def test_ImportStyle_has_exactly_two_members():
    # 不变量：ImportStyle 必须恰好包含 ABSOLUTE 和 RELATIVE 两个成员
    # 若有人误删或误增成员，此测试应失败
    member_names = {m.name for m in ImportStyle}
    assert member_names == {"ABSOLUTE", "RELATIVE"}


def test_ImportStyle_member_values_match_lowercase_names():
    # 不变量：每个成员的字符串值必须等于其名称的小写形式
    # 若值被错误修改（如 "Absolute" 或 "abs"），此测试应失败
    assert ImportStyle.ABSOLUTE.value == "absolute"
    assert ImportStyle.RELATIVE.value == "relative"


def test_ImportStyle_rejects_invalid_value():
    # 不变量：传入非法字符串必须抛 ValueError，不能静默返回 None 或其他成员
    # 缺陷风险：若实现改为返回 None 或忽略非法值，将静默放行非法输入
    with pytest.raises(ValueError, match="invalid_style"):
        ImportStyle("invalid_style")
    # 强断言：非法值绝不能匹配任何现有成员的值
    assert "invalid_style" not in {m.value for m in ImportStyle}

# === DocstringStyle ===
import pytest
from trinitycode.domain.models import DocstringStyle

def test_DocstringStyle_members_have_correct_values():
    # 不变量：三个枚举成员的值必须与名称（小写）一致
    assert DocstringStyle.GOOGLE.value == "google"
    assert DocstringStyle.NUMPY.value == "numpy"
    assert DocstringStyle.SPHINX.value == "sphinx"

def test_DocstringStyle_rejects_invalid_value():
    # 不变量：非法值查找必须抛 ValueError，不能静默返回 None 或其他成员
    with pytest.raises(ValueError) as exc_info:
        DocstringStyle("invalid_style")
    assert "invalid_style" in str(exc_info.value)

def test_DocstringStyle_members_are_comparable_to_plain_strings():
    # 不变量：作为 str-Enum，成员应与同值字符串相等（跨方法交互/序列化场景依赖此行为）
    assert DocstringStyle.GOOGLE == "google"
    assert DocstringStyle.NUMPY == "numpy"
    assert DocstringStyle.SPHINX == "sphinx"

# === CodeSegment.def __post_init__(self) ===
import pytest
from pathlib import Path
from trinitycode.domain.models import CodeSegment


def test_CodeSegment_def___post_init___self__rejects_empty_name():
    # Bug: __post_init__ does not validate name field; empty string should be rejected
    # A code segment without a name is meaningless for test generation
    with pytest.raises(ValueError, match="name") as exc_info:
        CodeSegment(file=Path("test.py"), name="", start_line=1, end_line=5)
    assert "name" in str(exc_info.value)
    assert exc_info.type is ValueError


def test_CodeSegment_def___post_init___self__rejects_none_file():
    # Bug: __post_init__ does not validate file field; None should be rejected
    # A code segment must belong to a file; None file breaks downstream operations
    with pytest.raises(ValueError, match="file") as exc_info:
        CodeSegment(file=None, name="test_func", start_line=1, end_line=5)
    assert "file" in str(exc_info.value)
    assert exc_info.type is ValueError


def test_CodeSegment_def___post_init___self__rejects_none_maintainability_index():
    # Bug: None maintainability_index causes TypeError instead of ValueError
    # The comparison `0 <= None <= 100` raises TypeError; should raise ValueError with clear message
    with pytest.raises(ValueError, match="maintainability_index") as exc_info:
        CodeSegment(
            file=Path("test.py"), name="test_func", start_line=1, end_line=5,
            maintainability_index=None
        )
    assert "maintainability_index" in str(exc_info.value)
    assert exc_info.type is ValueError

# === CodeSegment.def difficulty_score(self) ===
import pytest
from pathlib import Path
from trinitycode.domain.models import CodeSegment


def test_CodeSegment_difficulty_score_maintainability_index_ignored():
    # 缺陷：difficulty_score 完全忽略 maintainability_index 字段。
    # 业务逻辑：maintainability_index 越低（代码越难维护），difficulty_score 应越高。
    # 当前实现不引用该字段，两个仅 MI 不同的 segment 得到完全相同的分数。
    seg_easy = CodeSegment(
        file=Path("f.py"), name="func", start_line=1, end_line=10,
        maintainability_index=100.0, cyclomatic_complexity=5, cognitive_complexity=3,
    )
    seg_hard = CodeSegment(
        file=Path("f.py"), name="func", start_line=1, end_line=10,
        maintainability_index=10.0, cyclomatic_complexity=5, cognitive_complexity=3,
    )
    assert seg_hard.difficulty_score > seg_easy.difficulty_score


def test_CodeSegment_difficulty_score_zero_when_nothing_missing():
    # 裁决（2026-12-22）：与 maintainability_index_ignored 矛盾——定 MI 纳入
    # 语义：difficulty 含 MI 轴（默认 MI=0 最难维护 → 基线 20.0）。零缺失零复杂度
    # 但 MI=100（完美维护性）才得 0.0。
    seg = CodeSegment(
        file=Path("f.py"), name="func", start_line=1, end_line=10,
        cyclomatic_complexity=0, cognitive_complexity=0,
        maintainability_index=100.0,
    )
    assert seg.difficulty_score == 0.0


def test_CodeSegment_difficulty_score_missing_branches_weighted_higher():
    # 验证 missing_branches 权重(2.0) 高于 missing_lines 权重(0.5)
    seg_b = CodeSegment(
        file=Path("f.py"), name="func", start_line=1, end_line=10,
        missing_branches={(1, 2), (3, 4)},
    )
    seg_l = CodeSegment(
        file=Path("f.py"), name="func", start_line=1, end_line=10,
        missing_lines={1, 2, 3, 4},
    )
    assert seg_b.difficulty_score == 4.0
    assert seg_l.difficulty_score == 2.0

# === CodeSegment.def coverage_percentage(self) ===
from pathlib import Path

import pytest

from trinitycode.domain.models import CodeSegment


def test_codesegment_def_coverage_percentage_self__ignores_covered_lines_outside_segment():
    # 缺陷：coverage_percentage 直接 len(covered_lines)，未过滤段外行号。
    # 段外 covered 行会把覆盖率推到 100% 以上；业务上覆盖率应只统计段内行。
    seg = CodeSegment(
        file=Path("mod.py"),
        name="foo",
        start_line=10,
        end_line=20,  # 段内共 11 行
        covered_lines=set(range(1, 26)),  # 25 行被覆盖，其中仅 11 行在段内
    )
    # 业务期望：段内 11/11 全部覆盖 → 100.0（实际会算出 ~227.27）
    assert seg.coverage_percentage == 100.0


def test_codesegment_def_coverage_percentage_self__out_of_range_lines_inflate_partial_coverage():
    # 缺陷：混入段外 covered 行后，段内部分覆盖被高估。
    seg = CodeSegment(
        file=Path("mod.py"),
        name="foo",
        start_line=10,
        end_line=20,
        covered_lines={10, 11, 12, 999},  # 段内仅 3 行覆盖，999 在段外
    )
    # 业务期望：3/11*100 ≈ 27.27（实际会算出 4/11*100 ≈ 36.36）
    assert seg.coverage_percentage == pytest.approx(300 / 11)


def test_codesegment_def_coverage_percentage_self__is_fully_covered_with_missing_in_range_line():
    # 缺陷：段外 covered 行使 coverage_percentage >= 100，
    # is_fully_covered 误判为 True，尽管段内仍有行未覆盖。
    seg = CodeSegment(
        file=Path("mod.py"),
        name="foo",
        start_line=10,
        end_line=20,
        covered_lines=set(range(10, 20)) | {1, 2, 3, 4, 5},  # 段内缺第 20 行
    )
    # 业务期望：段内缺行 → 未完全覆盖（实际因段外行膨胀误判为 True）
    assert seg.is_fully_covered is False


def test_codesegment_def_coverage_percentage_self__normal_partial_coverage():
    # 正常路径回归保护：段内部分覆盖应得到正确百分比。
    seg = CodeSegment(
        file=Path("mod.py"),
        name="foo",
        start_line=5,
        end_line=9,  # 共 5 行
        covered_lines={5, 6},
    )
    assert seg.coverage_percentage == pytest.approx(40.0)

# === CodeSegment.def is_fully_covered(self) ===
import pytest
from pathlib import Path
from trinitycode.domain.models import CodeSegment


def test_codesegment_def_is_fully_covered_self__out_of_range_covered_lines():
    # Bug: covered_lines not constrained to [start_line, end_line].
    # Out-of-range entries inflate the covered count, so coverage_percentage
    # reaches 100% even when in-range lines are uncovered → false positive.
    seg = CodeSegment(
        file=Path("test.py"),
        name="func",
        start_line=1,
        end_line=3,
        covered_lines={1, 2, 5},  # line 5 is out of range; line 3 is uncovered
    )
    # Business expectation: line 3 within the segment is NOT covered
    assert seg.is_fully_covered is False


def test_codesegment_def_is_fully_covered_self__missing_lines_ignored():
    # Bug: is_fully_covered only checks coverage_percentage (covered_lines)
    # and ignores missing_lines. If missing_lines is non-empty the segment
    # should NOT be fully covered, even if covered_lines claims full coverage.
    seg = CodeSegment(
        file=Path("test.py"),
        name="func",
        start_line=1,
        end_line=3,
        covered_lines={1, 2, 3},
        missing_lines={3},  # line 3 explicitly marked as missing
    )
    # Business expectation: missing_lines non-empty → NOT fully covered
    assert seg.is_fully_covered is False


def test_codesegment_def_is_fully_covered_self__normal_full_coverage():
    # Normal path: all in-range lines covered and no missing lines
    seg = CodeSegment(
        file=Path("test.py"),
        name="func",
        start_line=1,
        end_line=3,
        covered_lines={1, 2, 3},
        missing_lines=set(),
    )
    assert seg.is_fully_covered is True

# === CodeSegment.def get_excerpt(self, context_lines: int=5) ===
import pytest
from pathlib import Path
from trinitycode.domain.models import CodeSegment


def test_codesegment_def_get_excerpt_self__context_lines__int_5__normal_excerpt():
    # 正常路径不变量：1-based 行号正确换算为 0-based 索引，context_lines 前后各取对应行
    source = "\n".join(f"line {i}" for i in range(1, 21))
    seg = CodeSegment(
        file=Path("test.py"),
        name="foo",
        start_line=10,
        end_line=12,
        source_code=source,
    )
    result = seg.get_excerpt(context_lines=2)
    expected = "\n".join(f"line {i}" for i in range(8, 15))
    assert result == expected


def test_codesegment_def_get_excerpt_self__context_lines__int_5__rejects_negative_context_lines():
    # 缺陷：get_excerpt 未校验 context_lines，负数会静默产生错位摘录（start 前移、end 后缩）
    # 业务期望：非法 context_lines（< 0）必须抛 ValueError，与 __post_init__ 的入参校验风格一致
    seg = CodeSegment(
        file=Path("test.py"),
        name="foo",
        start_line=1,
        end_line=10,
        source_code="\n".join(f"line {i}" for i in range(1, 11)),
    )
    with pytest.raises(ValueError, match="context_lines") as exc_info:
        seg.get_excerpt(context_lines=-1)
    assert "context_lines" in str(exc_info.value)


def test_codesegment_def_get_excerpt_self__context_lines__int_5__handles_none_source_code():
    # 缺陷：source_code=None 时 get_excerpt 抛 AttributeError（None.split）
    # __post_init__ 未校验 source_code 类型；get_excerpt 应优雅降级返回空串
    seg = CodeSegment(
        file=Path("test.py"),
        name="foo",
        start_line=1,
        end_line=10,
        source_code=None,
    )
    assert seg.get_excerpt() == ""

# === CodeSegment.def to_dict(self) ===
import pytest
from pathlib import Path
from trinitycode.domain.models import CodeSegment


def test_CodeSegment_def_to_dict_self__includes_generation_history():
    # Bug: generation_history field exists in the class but is omitted from to_dict output.
    # Business expectation: to_dict must serialize ALL serializable fields, including generation_history.
    seg = CodeSegment(
        file=Path("src/test.py"),
        name="calculate_total",
        start_line=1,
        end_line=20,
        generation_history={"attempt_1": {"status": "failed", "error": "AssertionError"}},
    )
    d = seg.to_dict()
    assert "generation_history" in d, "generation_history must be present in to_dict output"
    assert d["generation_history"] == {"attempt_1": {"status": "failed", "error": "AssertionError"}}


def test_CodeSegment_def_to_dict_self__round_trip_preserves_generation_history():
    # Bug: to_dict drops generation_history, so from_dict(to_dict(x)) silently loses generation history.
    # Business expectation: round-trip serialization must preserve all data fields.
    seg = CodeSegment(
        file=Path("src/test.py"),
        name="calculate_total",
        start_line=1,
        end_line=20,
        generation_history={"attempt_1": {"status": "failed"}, "attempt_2": {"status": "passed"}},
    )
    restored = CodeSegment.from_dict(seg.to_dict())
    assert restored.generation_history == {"attempt_1": {"status": "failed"}, "attempt_2": {"status": "passed"}}


def test_CodeSegment_def_to_dict_self__validation_errors_not_aliased():
    # Bug: to_dict returns validation_errors by reference (not a copy), unlike missing_lines etc.
    # Mutating the returned dict's validation_errors list mutates the original CodeSegment.
    # Business expectation: to_dict should return independent copies to prevent aliasing.
    seg = CodeSegment(
        file=Path("src/test.py"),
        name="calculate_total",
        start_line=1,
        end_line=20,
        validation_errors=["error_1"],
    )
    d = seg.to_dict()
    d["validation_errors"].append("injected_error")
    assert seg.validation_errors == ["error_1"], "to_dict must not alias mutable fields"

# === CodeSegment.def from_dict(cls, data: dict[str, Any]) ===
import pytest
from trinitycode.domain.models import CodeSegment


def test_CodeSegment_def_from_dict_cls__data__dict_str__Any___ast_fallback_when_name_not_matched():
    # 缺陷：当 source_code 含多个顶层定义且无一匹配 data["name"] 时，
    # from_dict 错误地回退到 parsed.body[0]，把无关节点赋给 node。
    # 业务期望：找不到匹配名称时 node 应为 None。
    data = {
        "file": "example.py",
        "name": "target_func",
        "start_line": 1,
        "end_line": 5,
        "source_code": "def other_func():\n    pass\n\ndef another():\n    pass\n",
    }
    seg = CodeSegment.from_dict(data)
    assert seg.node is None, "node 应为 None，不应回退到不匹配的第一个定义"


def test_CodeSegment_def_from_dict_cls__data__dict_str__Any___validation_errors_shared_reference():
    # 缺陷：validation_errors 直接引用 data 中的 list 对象，未做拷贝。
    # 业务期望：from_dict 返回的 CodeSegment 的 validation_errors 应独立于输入 dict。
    original_errors = ["err1"]
    data = {
        "file": "example.py",
        "name": "func",
        "start_line": 1,
        "end_line": 5,
        "validation_errors": original_errors,
    }
    seg = CodeSegment.from_dict(data)
    seg.validation_errors.append("err2")
    assert original_errors == ["err1"], "输入 dict 的 validation_errors 不应被修改"


def test_CodeSegment_def_from_dict_cls__data__dict_str__Any___generation_history_not_restored():
    # 缺陷：from_dict 未从 data 中恢复 generation_history 字段，
    # 导致反序列化后该字段始终为空 dict，丢失生成历史。
    # 业务期望：data 中存在 generation_history 时应被还原。
    data = {
        "file": "example.py",
        "name": "func",
        "start_line": 1,
        "end_line": 5,
        "generation_history": {"attempt_1": {"status": "failed"}},
    }
    seg = CodeSegment.from_dict(data)
    assert seg.generation_history == {"attempt_1": {"status": "failed"}}, \
        "generation_history 应从 data 中恢复"

# === CoverageReport ===
import pytest
from pathlib import Path
from trinitycode.domain.models import CoverageReport


def test_CoverageReport_overall_coverage_weighted_consistency():
    # Bug: when total_branches==0, overall_coverage returns line_coverage directly,
    # but the documented contract is a weighted average (0.6 line + 0.4 branch).
    # Business expectation: 60*0.6 + 0*0.4 = 36.0, not 60.0.
    r = CoverageReport(total_lines=100, covered_lines=60, total_branches=0)
    assert r.line_coverage == 60.0
    assert r.overall_coverage == 36.0


def test_CoverageReport_rejects_outcome_sum_exceeding_run():
    # Bug: missing invariant passed+failed+skipped <= tests_run.
    # tests_run=5 with 3 passed + 3 failed is a self-contradictory report.
    with pytest.raises(ValueError) as exc_info:
        CoverageReport(tests_run=5, tests_passed=3, tests_failed=3)
    assert exc_info.value is not None
    assert "tests_run" in str(exc_info.value)


def test_CoverageReport_rejects_passed_exceeding_run():
    # Bug: missing invariant tests_passed <= tests_run.
    # tests_run=2 with 3 passed is impossible.
    with pytest.raises(ValueError) as exc_info:
        CoverageReport(tests_run=2, tests_passed=3)
    assert exc_info.value is not None
    assert "tests_passed" in str(exc_info.value)


def test_CoverageReport_coverage_and_success_rates_normal_path():
    # Normal path: verify all computed properties return correct values.
    r = CoverageReport(
        total_lines=100, covered_lines=75,
        total_branches=20, covered_branches=10,
        tests_run=10, tests_passed=8, tests_failed=1, tests_skipped=1,
    )
    assert r.line_coverage == 75.0
    assert r.branch_coverage == 50.0
    assert r.overall_coverage == 75.0 * 0.6 + 50.0 * 0.4
    assert r.success_rate == 80.0


def test_CoverageReport_zero_division_guards():
    # Boundary: zero totals must not raise ZeroDivisionError.
    r = CoverageReport()
    assert r.line_coverage == 0.0
    assert r.branch_coverage == 0.0
    assert r.overall_coverage == 0.0
    assert r.success_rate == 0.0


def test_CoverageReport_to_dict_serializes_all_fields():
    # Verify to_dict produces correct serialization of all fields.
    r = CoverageReport(
        total_lines=10, covered_lines=5,
        total_branches=4, covered_branches=2,
        tests_run=2, tests_passed=2,
        file_coverage={Path("src/a.py"): {"lines": 5}},
    )
    d = r.to_dict()
    assert d["total_lines"] == 10
    assert d["covered_lines"] == 5
    assert d["file_coverage"] == {"src/a.py": {"lines": 5}}
    assert d["line_coverage"] == 50.0
    assert d["success_rate"] == 100.0
    assert "T" in d["timestamp"]


def test_CoverageReport_post_init_rejects_bool_and_negative():
    # Invariant: bool is not a valid count, negatives and covered>total rejected.
    with pytest.raises(ValueError) as exc_info:
        CoverageReport(total_lines=True)
    assert exc_info.value is not None
    assert "total_lines" in str(exc_info.value)

    with pytest.raises(ValueError) as exc_info:
        CoverageReport(covered_lines=5, total_lines=3)
    assert exc_info.value is not None
    assert "covered_lines" in str(exc_info.value)

    with pytest.raises(ValueError) as exc_info:
        CoverageReport(tests_failed=-1)
    assert exc_info.value is not None
    assert "tests_failed" in str(exc_info.value)

# === TestResult ===
import pytest
from trinitycode.domain.models import TestResult

def test_TestResult_error_with_success_rejected():
    # 缺陷：__post_init__ 只校验 failed>0 → success 必须为 False，
    # 漏掉 error 非空 → success 必须为 False 的不变量（有错误即失败）
    raised = False
    try:
        TestResult(test_file="a.py", function_name="fn", error="generation boom", success=True)
    except ValueError as e:
        raised = True
        assert "error" in str(e).lower() or "success" in str(e).lower()
    assert raised, "Expected ValueError for error+success=True but none was raised"

def test_TestResult_success_requires_all_tests_passed():
    # 缺陷：只校验 passed+failed <= test_count（上界），
    # 漏掉下界不变量：success=True 且 failed=0 时 passed 必须等于 test_count
    raised = False
    try:
        TestResult(test_file="a.py", function_name="fn", test_count=3, passed=1, failed=0, success=True)
    except ValueError as e:
        raised = True
        assert "passed" in str(e).lower() or "test_count" in str(e).lower()
    assert raised, "Expected ValueError for passed<test_count with success=True but none was raised"

def test_TestResult_to_dict_and_has_new_coverage():
    # 正常路径/边界：to_dict 必须完整输出全部 11 个字段且 timestamp 序列化为 isoformat 字符串；
    # has_new_coverage 在 coverage=0.0 时为 False、coverage>0 时为 True
    r = TestResult(test_file="a.py", function_name="fn", test_count=2, passed=2, coverage=12.5)
    assert r.has_new_coverage is True

    r0 = TestResult(test_file="a.py", function_name="fn", coverage=0.0)
    assert r0.has_new_coverage is False

    d = r.to_dict()
    assert set(d.keys()) == {
        "test_file", "function_name", "test_count", "passed", "failed",
        "coverage", "success", "test_code", "error", "execution_time", "timestamp",
    }
    assert d["test_file"] == "a.py"
    assert d["function_name"] == "fn"
    assert d["test_count"] == 2
    assert d["passed"] == 2
    assert d["failed"] == 0
    assert d["coverage"] == 12.5
    assert d["success"] is True
    assert d["test_code"] == ""
    assert d["error"] is None
    assert d["execution_time"] == 0.0
    assert isinstance(d["timestamp"], str) and "T" in d["timestamp"]

# === GenerationResult ===
import pytest
from trinitycode.domain.models import GenerationResult

def test_GenerationResult_mutation_score_out_of_range():
    # 缺陷：mutation_score 与 coverage 同为百分比指标，但 __post_init__ 未校验其范围
    # 业务期望：mutation_score 越界（<0 或 >100）应抛 ValueError，与 coverage 校验一致
    with pytest.raises(ValueError) as exc_info:
        GenerationResult(mutation_score=150.0)
    assert "mutation_score" in str(exc_info.value)

def test_GenerationResult_negative_execution_time():
    # 缺陷：execution_time 表示耗时，不应为负数，但 __post_init__ 未校验
    # 业务期望：execution_time < 0 应抛 ValueError
    with pytest.raises(ValueError) as exc_info:
        GenerationResult(execution_time=-1.0)
    assert "execution_time" in str(exc_info.value)

def test_GenerationResult_properties_and_to_dict():
    # 正常路径：验证 coverage_improvement、success_rate 计算及 to_dict 序列化
    result = GenerationResult(
        initial_coverage=40.0,
        final_coverage=85.0,
        mutation_score=90.0,
        total_tests_generated=10,
        total_tests_passed=8,
        total_tests_failed=2,
    )
    assert result.coverage_improvement == 45.0
    assert result.success_rate == 80.0
    d = result.to_dict()
    assert d["coverage_improvement"] == 45.0
    assert d["success_rate"] == 80.0
    assert d["mutation_score"] == 90.0
    assert isinstance(d["timestamp"], str)

# === DesignStyle ===
import pytest
from trinitycode.domain.models import DesignStyle, Paradigm, NamingConvention, ImportStyle, DocstringStyle, TestPattern

def test_DesignStyle_to_dict_returns_sample_patterns_copy():
    # Bug: to_dict returns sample_patterns by reference; mutating the returned dict corrupts internal state.
    # Business invariant: to_dict should return a snapshot, not a live alias to internal mutable state.
    obj = DesignStyle()
    obj.sample_patterns = {"class": ["class Foo:"]}
    d = obj.to_dict()
    d["sample_patterns"]["class"].append("injected")
    assert obj.sample_patterns == {"class": ["class Foo:"]}

def test_DesignStyle_to_prompt_context_includes_naming_convention():
    # Bug: to_prompt_context ignores naming_convention entirely despite it being a detected style.
    # Business invariant: prompt context should reflect all detected styles, including naming convention.
    obj = DesignStyle(
        naming_convention=NamingConvention.SNAKE_CASE,
        naming_confidence=0.95,
    )
    ctx = obj.to_prompt_context()
    assert "snake" in ctx.lower() or "naming" in ctx.lower()

def test_DesignStyle_to_prompt_context_includes_import_style():
    # Bug: to_prompt_context ignores import_style entirely despite it being a detected style.
    # Business invariant: prompt context should reflect all detected styles, including import style.
    obj = DesignStyle(
        import_style=ImportStyle.ABSOLUTE,
        import_style_confidence=0.95,
    )
    ctx = obj.to_prompt_context()
    assert "import" in ctx.lower()

# === ComplexityMetrics ===
import pytest
from trinitycode.domain.models import ComplexityMetrics

def test_ComplexityMetrics_combined_score_includes_halstead_volume():
    # Bug: combined_score ignores halstead_volume, a validated numeric metric — "combined" should include all metrics
    base = ComplexityMetrics(cyclomatic=10, cognitive=10, halstead_difficulty=10, maintainability_index=50)
    with_vol = ComplexityMetrics(cyclomatic=10, cognitive=10, halstead_difficulty=10, maintainability_index=50, halstead_volume=1000.0)
    assert base.combined_score != with_vol.combined_score

def test_ComplexityMetrics_combined_score_includes_lines_of_code():
    # Bug: combined_score ignores lines_of_code, a validated numeric metric — "combined" should include all metrics
    base = ComplexityMetrics(cyclomatic=10, cognitive=10, halstead_difficulty=10, maintainability_index=50)
    with_loc = ComplexityMetrics(cyclomatic=10, cognitive=10, halstead_difficulty=10, maintainability_index=50, lines_of_code=100)
    assert base.combined_score != with_loc.combined_score

def test_ComplexityMetrics_rejects_negative_cyclomatic():
    # Bug: __post_init__ validation may not execute if @dataclass decorator is missing
    with pytest.raises(ValueError) as exc_info:
        ComplexityMetrics(cyclomatic=-1)
    assert "cyclomatic must be >= 0" in str(exc_info.value)
    assert exc_info.value.args[0] == "cyclomatic must be >= 0, got -1"
