import pytest
from trinitycode.utils.report_generator import TestSuiteReport


# 不变量：报告是数据载体，必须能用声明的字段构造并原样保存（当前类只有注解、无 __init__，构造即 TypeError）
def test_TestSuiteReport_constructs_and_stores_fields():
    report = TestSuiteReport(
        test_file="tests/test_x.py",
        test_count=10,
        passed=7,
        failed=2,
        errors=1,
        coverage_percent=85.5,
        quality_score=0.9,
    )
    assert report.test_file == "tests/test_x.py"
    assert report.test_count == 10
    assert report.passed == 7
    assert report.failed == 2
    assert report.errors == 1
    assert report.coverage_percent == 85.5
    assert report.quality_score == 0.9
    # 计数守恒不变量：passed + failed + errors == test_count
    assert report.passed + report.failed + report.errors == report.test_count


# 缺陷：计数不能为负数，非法构造必须被拒绝；当前实现无校验（甚至无法构造）
def test_TestSuiteReport_rejects_negative_counts():
    with pytest.raises((ValueError, TypeError)) as excinfo:
        TestSuiteReport(
            test_file="tests/test_x.py",
            test_count=10,
            passed=-5,
            failed=0,
            errors=0,
            coverage_percent=0.0,
            quality_score=0.0,
        )
    message = str(excinfo.value).lower()
    assert "passed" in message or "negative" in message or "count" in message, (
        f"拒绝负数计数时应给出与字段/负值相关的错误信息，实际: {excinfo.value!r}"
    )


# 缺陷：coverage_percent 是百分比，必须落在 [0, 100]；当前实现放行 150.0 这类非法值
def test_TestSuiteReport_rejects_out_of_range_coverage():
    with pytest.raises((ValueError, TypeError)) as excinfo:
        TestSuiteReport(
            test_file="tests/test_x.py",
            test_count=1,
            passed=1,
            failed=0,
            errors=0,
            coverage_percent=150.0,
            quality_score=1.0,
        )
    message = str(excinfo.value).lower()
    assert "coverage" in message or "100" in message or "range" in message, (
        f"拒绝越界覆盖率时应说明 coverage/范围问题，实际: {excinfo.value!r}"
    )

import pytest
from trinitycode.utils.report_generator import CodeQualityIssue


# 不变量：CodeQualityIssue 是带 5 个字段的值对象，必须能用字段构造并读回原值。
# 缺陷：类体只有类型注解、没有 @dataclass/__init__，关键字构造会 TypeError。
def test_CodeQualityIssue_construct_with_fields():
    issue = CodeQualityIssue(
        severity="high",
        category="security",
        location="src/app.py:10",
        description="SQL injection risk",
        suggestion="Use parameterized queries",
    )
    assert issue.severity == "high"
    assert issue.category == "security"
    assert issue.location == "src/app.py:10"
    assert issue.description == "SQL injection risk"
    assert issue.suggestion == "Use parameterized queries"


# 不变量：5 个字段均为必填，缺字段的 issue 是无效对象，构造必须被拒绝。
# 缺陷：无 __init__ 时 CodeQualityIssue() 静默成功，产出没有任何字段的残缺对象。
def test_CodeQualityIssue_rejects_missing_required_fields():
    with pytest.raises(TypeError) as excinfo:
        CodeQualityIssue()
    assert excinfo.type is TypeError
    assert "severity" in str(excinfo.value)

    with pytest.raises(TypeError) as excinfo_partial:
        CodeQualityIssue(severity="low", category="style")
    assert excinfo_partial.type is TypeError
    assert "location" in str(excinfo_partial.value)
    assert "suggestion" in str(excinfo_partial.value)


# 不变量：字段完全相同的两个 issue 表示同一个问题，应值相等（值对象语义）。
# 缺陷：未声明为 dataclass，退化为身份比较，相同内容被判为不同。
def test_CodeQualityIssue_value_equality():
    kwargs = dict(
        severity="medium",
        category="maintainability",
        location="src/util.py:3",
        description="Duplicate logic",
        suggestion="Extract helper",
    )
    assert CodeQualityIssue(**kwargs) == CodeQualityIssue(**kwargs)

import pytest
from trinitycode.utils.report_generator import CodeStructureInfo


def _make(**overrides):
    kwargs = dict(
        total_files=2,
        total_functions=5,
        total_classes=1,
        total_lines=100,
        average_complexity=2.5,
        high_complexity_functions=[],
        dependency_graph={},
    )
    kwargs.update(overrides)
    return CodeStructureInfo(**kwargs)


# 缺陷：类只有字段注解、没有 __init__/dataclass 装饰器，无法按声明的字段构造，
# 业务上它必须是可实例化并保留字段值的数据容器。
def test_CodeStructureInfo_constructs_and_preserves_fields():
    obj = _make(
        high_complexity_functions=[{"name": "f", "complexity": 20}],
        dependency_graph={"a.py": ["b.py"]},
    )
    assert obj.total_files == 2
    assert obj.total_functions == 5
    assert obj.total_classes == 1
    assert obj.total_lines == 100
    assert obj.average_complexity == 2.5
    assert obj.high_complexity_functions == [{"name": "f", "complexity": 20}]
    assert obj.dependency_graph == {"a.py": ["b.py"]}


# 不变量：每个实例的可变容器必须独立，实例间不得互相污染
# （共享类级默认列表/字典是典型缺陷）。
def test_CodeStructureInfo_mutable_fields_are_not_shared_between_instances():
    a = _make()
    b = _make()
    a.high_complexity_functions.append({"name": "f", "complexity": 20})
    a.dependency_graph["a.py"] = ["b.py"]
    assert b.high_complexity_functions == []
    assert b.dependency_graph == {}
    assert a.high_complexity_functions == [{"name": "f", "complexity": 20}]
    assert a.dependency_graph == {"a.py": ["b.py"]}
    assert a.high_complexity_functions is not b.high_complexity_functions
    assert a.dependency_graph is not b.dependency_graph


# 不变量：计数与复杂度是非负度量，非法负值必须被拒绝而不是静默接受。
def test_CodeStructureInfo_rejects_negative_counts():
    baseline = _make()
    assert baseline.total_files == 2
    assert baseline.total_lines == 100
    assert baseline.average_complexity == 2.5

    with pytest.raises(ValueError) as ei_files:
        _make(total_files=-1)
    assert ei_files.type is ValueError
    assert "total_files" in str(ei_files.value)

    with pytest.raises(ValueError) as ei_lines:
        _make(total_lines=-10)
    assert ei_lines.type is ValueError
    assert "total_lines" in str(ei_lines.value)

    with pytest.raises(ValueError) as ei_complexity:
        _make(average_complexity=-0.5)
    assert ei_complexity.type is ValueError
    assert "average_complexity" in str(ei_complexity.value)

    # 非法构造不得污染已存在的合法实例状态
    assert baseline.total_files == 2
    assert baseline.total_lines == 100
    assert baseline.average_complexity == 2.5

import dataclasses
import json

import pytest

from trinitycode.utils.report_generator import (
    TestReport,
    TestSuiteReport,
    CodeQualityIssue,
    CodeStructureInfo,
)


def _make_report():
    suite = TestSuiteReport(
        test_file="tests/test_a.py",
        test_count=3,
        passed=2,
        failed=1,
        errors=0,
        coverage_percent=80.0,
        quality_score=0.9,
    )
    issue = CodeQualityIssue(
        severity="high",
        category="security",
        location="src/a.py:10",
        description="hardcoded secret",
        suggestion="use env var",
    )
    structure = CodeStructureInfo(
        total_files=2,
        total_functions=5,
        total_classes=1,
        total_lines=120,
        average_complexity=3.5,
        high_complexity_functions=["src/a.py:foo"],
        dependency_graph={"src/a.py": ["src/b.py"]},
    )
    return TestReport(
        project_name="demo",
        generated_at="2024-01-01T00:00:00",
        summary={"total_tests": 3, "passed": 2, "failed": 1},
        test_suites=[suite],
        coverage_report={"total_percent": 80.0},
        code_quality_analysis=[issue],
        code_structure=structure,
        improvement_suggestions=["add edge case tests"],
        reasoning_chain_summary={"steps": 2},
    )


# 不变量：to_dict 必须是无损导出——报告里的每个字段/子字段都要出现在导出结果中。
# 缺陷：手写逐字段映射会漏掉 dataclass 新增/已有字段（如 suite/issue/structure 的其它属性），造成静默数据丢失。
def test_TestReport_to_dict_is_lossless():
    report = _make_report()
    exported = report.to_dict()
    assert exported == dataclasses.asdict(report)


# 不变量：to_dict 的结果必须可直接 JSON 序列化（文档声明 "for JSON export"），空集合不得导致异常或 None 占位。
def test_TestReport_to_dict_empty_collections_json_serializable():
    report = TestReport(
        project_name="empty",
        generated_at="2024-01-01T00:00:00",
        summary={},
        test_suites=[],
        coverage_report={},
        code_quality_analysis=[],
        code_structure=CodeStructureInfo(
            total_files=0,
            total_functions=0,
            total_classes=0,
            total_lines=0,
            average_complexity=0.0,
            high_complexity_functions=[],
            dependency_graph={},
        ),
        improvement_suggestions=[],
        reasoning_chain_summary={},
    )
    exported = report.to_dict()
    assert exported["test_suites"] == []
    assert exported["code_quality_analysis"] == []
    assert exported["code_structure"]["total_files"] == 0
    assert json.loads(json.dumps(exported)) == exported


# 不变量：导出快照必须与内部状态解耦——修改返回的 dict（含嵌套 summary/coverage）不得回写报告状态。
# 缺陷：to_dict 直接返回 self.summary / self.coverage_report 等引用，导出结果被消费方修改会污染报告。
def test_TestReport_to_dict_does_not_alias_internal_state():
    report = _make_report()
    exported = report.to_dict()
    exported["summary"]["passed"] = 999
    exported["coverage_report"]["total_percent"] = -1.0
    exported["code_structure"]["dependency_graph"]["src/a.py"].append("evil.py")
    assert report.summary["passed"] == 2
    assert report.coverage_report["total_percent"] == 80.0
    assert report.code_structure.dependency_graph == {"src/a.py": ["src/b.py"]}

import asyncio

import pytest

from trinitycode.utils.report_generator import ReportGenerator


def _analyze(analyses):
    return asyncio.run(ReportGenerator()._analyze_failures(analyses))


def _classify(analyses):
    return asyncio.run(ReportGenerator()._classify_failures(analyses, []))


# BUG: _analyze_failures 丢弃未知 failure_type/error_category（无 else 分支），
# 不变量 sum(by_type.values()) == total_failures 被破坏，失败被静默吞掉。
def test_ReportGenerator_analyze_failures_accounting_is_lossless():
    analyses = [
        {"failure_type": "code_defect", "error_category": "assertion_error"},
        {"failure_type": "flaky_timeout", "error_category": "timeout_error"},
        {"failure_type": "unknown", "error_category": "unknown"},
    ]
    report = _analyze(analyses)
    assert report["total_failures"] == 3
    assert sum(report["by_type"].values()) == report["total_failures"]
    assert sum(report["by_category"].values()) == report["total_failures"]


# BUG: _classify_failures 把任何非 test_design_issue/code_defect 的类型（含 unknown/缺失）
# 一律算成 environment_issue —— 非法/未知输入必须被拒绝或单列，不能伪造环境结论。
def test_ReportGenerator_classify_failures_unknown_type_not_environment():
    analyses = [{"failure_type": "unknown"}, {}]
    classification = _classify(analyses)
    assert classification["environment_issues"] == 0
    assert classification["test_design_issues"] == 0
    assert classification["code_defects"] == 0


# 跨方法不变量：同一批 failure_analyses，两份统计的口径必须一致
# （_analyze_failures 丢弃未知类型，_classify_failures 却计入 environment_issues）。
def test_ReportGenerator_failure_reports_are_mutually_consistent():
    analyses = [
        {"failure_type": "test_design_issue"},
        {"failure_type": "mystery"},
    ]
    report = _analyze(analyses)
    classification = _classify(analyses)
    assert sum(classification.values()) == report["total_failures"]
    assert sum(report["by_type"].values()) == sum(classification.values())
    assert classification["environment_issues"] == report["by_type"]["environment_issue"]

# === ReportGenerator.async def _analyze_failures(self, failure_analyses: list[dict[str, Any]] | None) -> dict[str, Any] ===
import asyncio
import pytest
from trinitycode.utils.report_generator import ReportGenerator


def test_analyze_failures_none_element_returns_valid_report():
    # Defect: None element in failure_analyses causes AttributeError on .get()
    # Expected: should handle gracefully, return valid report with total_failures=0
    obj = ReportGenerator()
    result = asyncio.run(obj._analyze_failures([None]))
    assert result["total_failures"] == 0
    assert "by_type" in result
    assert "by_category" in result
    assert "detailed_analyses" in result


def test_analyze_failures_none_failure_type_no_none_key():
    # Defect: None value for failure_type creates None key in by_type dict
    # Expected: None should be coerced to "unknown", not pollute by_type
    obj = ReportGenerator()
    result = asyncio.run(obj._analyze_failures([{"failure_type": None}]))
    assert None not in result["by_type"]


def test_analyze_failures_none_error_category_no_none_key():
    # Defect: None value for error_category creates None key in by_category dict
    # Expected: None should be coerced to "unknown", not pollute by_category
    obj = ReportGenerator()
    result = asyncio.run(obj._analyze_failures([{"error_category": None}]))
    assert None not in result["by_category"]

# === ReportGenerator.async def _classify_failures(self, failure_analyses: list[dict[str, Any]], test_files: list[Path]) -> dict[str, int] ===
import pytest
from pathlib import Path
from trinitycode.utils.report_generator import ReportGenerator


async def test_classify_failures_key_mismatch_with_analyze_failures():
    # 缺陷: _classify_failures 用 "test_design_issues"(复数)，_analyze_failures 用 "test_design_issue"(单数)——两方法口径不一致
    obj = ReportGenerator()
    analyses = [
        {"failure_type": "test_design_issue", "error_category": "assertion_error"},
        {"failure_type": "code_defect", "error_category": "runtime_error"},
    ]
    report = await obj._analyze_failures(analyses)
    classification = await obj._classify_failures(analyses, [])
    assert "test_design_issue" in report["by_type"]
    assert "test_design_issues" not in report["by_type"]
    assert "test_design_issues" in classification
    assert classification["test_design_issues"] == 1  # 复数键是计数（int），不是名字集合


async def test_classify_failures_unused_test_files_parameter():
    # 缺陷: test_files 参数声明但从未使用——不同 test_files 输入产生相同分类结果
    obj = ReportGenerator()
    analyses = [
        {"failure_type": "test_design_issue"},
        {"failure_type": "code_defect"},
        {"failure_type": "environment_issue"},
    ]
    result1 = await obj._classify_failures(analyses, [Path("/a"), Path("/b")])
    result2 = await obj._classify_failures(analyses, [Path("/c")])
    assert result1 == result2


async def test_classify_failures_missing_failure_type_goes_to_unclassified():
    # 边界: 缺 failure_type 或为 None 时归入 unclassified（与 _analyze_failures 口径一致）
    obj = ReportGenerator()
    analyses = [
        {"failure_type": "test_design_issue"},
        {},
        {"failure_type": None},
    ]
    result = await obj._classify_failures(analyses, [])
    assert result["test_design_issues"] == 1
    assert result["unclassified"] == 2

# === ReportGenerator.async def _generate_actionable_suggestions(self, failure_analysis_report: dict[str, Any], classification: dict[str, int], coverage_report: dict[str, Any]) -> list[str] ===
import pytest
from trinitycode.utils.report_generator import ReportGenerator


@pytest.mark.asyncio
async def test_coverage_report_should_influence_suggestions():
    # Defect: coverage_report parameter is accepted but never used;
    # method should generate coverage-related suggestions when coverage is low
    obj = ReportGenerator()
    report = {"total_failures": 10, "by_type": {}, "by_category": {}, "detailed_analyses": []}
    classification = {"test_design_issues": 6, "code_defects": 4, "environment_issues": 0, "unclassified": 0}
    coverage = {"line_coverage": 40.0, "branch_coverage": 30.0, "overall_coverage": 40.0, "total_lines": 100, "covered_lines": 40, "total_branches": 50, "covered_branches": 30, "tests_run": 10, "tests_passed": 4, "tests_failed": 6, "tests_skipped": 0, "success_rate": 40.0}
    result = await obj._generate_actionable_suggestions(report, classification, coverage)
    assert any("coverage" in s.lower() for s in result), "coverage_report should influence suggestions"


@pytest.mark.asyncio
async def test_low_coverage_without_failures_still_suggests_coverage():
    # Defect: coverage_report is ignored even when there are no failures,
    # so low coverage never triggers a coverage suggestion
    obj = ReportGenerator()
    report = {"total_failures": 0, "by_type": {}, "by_category": {}, "detailed_analyses": []}
    classification = {"test_design_issues": 0, "code_defects": 0, "environment_issues": 0, "unclassified": 0}
    coverage = {"line_coverage": 30.0, "branch_coverage": 20.0, "overall_coverage": 30.0, "total_lines": 100, "covered_lines": 30, "total_branches": 50, "covered_branches": 20, "tests_run": 0, "tests_passed": 0, "tests_failed": 0, "tests_skipped": 0, "success_rate": 0.0}
    result = await obj._generate_actionable_suggestions(report, classification, coverage)
    assert any("coverage" in s.lower() for s in result), "low coverage should produce a coverage suggestion even with no failures"


@pytest.mark.asyncio
async def test_empty_inputs_returns_empty_list():
    # Defect: when all inputs are None, should return empty list without errors
    obj = ReportGenerator()
    result = await obj._generate_actionable_suggestions(None, None, None)
    assert result == []

# === ReportGenerator.async def _generate_suggestions(self, coverage_report: dict[str, Any], quality_issues: list[CodeQualityIssue], code_structure: CodeStructureInfo, generation_result: GenerationResult) -> list[str] ===
import asyncio
import pytest
from types import SimpleNamespace
from trinitycode.utils.report_generator import ReportGenerator


def test_generate_suggestions_none_average_complexity():
    # 缺陷: average_complexity=None 时 > 比较抛 TypeError
    gen = ReportGenerator()
    cov = {"line_coverage": 95.0}
    struct = SimpleNamespace(high_complexity_functions=[], average_complexity=None)
    result = SimpleNamespace(coverage_improvement=10.0, success_rate=95.0, errors=[], warnings=[])
    suggestions = asyncio.run(gen._generate_suggestions(cov, [], struct, result))
    assert isinstance(suggestions, list)


def test_generate_suggestions_none_coverage_improvement():
    # 缺陷: coverage_improvement=None 时 < 比较抛 TypeError
    gen = ReportGenerator()
    cov = {"line_coverage": 95.0}
    struct = SimpleNamespace(high_complexity_functions=[], average_complexity=5.0)
    result = SimpleNamespace(coverage_improvement=None, success_rate=95.0, errors=[], warnings=[])
    suggestions = asyncio.run(gen._generate_suggestions(cov, [], struct, result))
    assert isinstance(suggestions, list)


def test_generate_suggestions_none_success_rate():
    # 缺陷: success_rate=None 时 < 比较抛 TypeError
    gen = ReportGenerator()
    cov = {"line_coverage": 95.0}
    struct = SimpleNamespace(high_complexity_functions=[], average_complexity=5.0)
    result = SimpleNamespace(coverage_improvement=10.0, success_rate=None, errors=[], warnings=[])
    suggestions = asyncio.run(gen._generate_suggestions(cov, [], struct, result))
    assert isinstance(suggestions, list)

# === TestSuiteReport ===
import pytest
from trinitycode.utils.report_generator import TestSuiteReport


def test_TestSuiteReport_rejects_inconsistent_counts():
    # 缺陷：类无任何校验，test_count 与 passed+failed+errors 不一致时静默放行
    # 业务期望：报告必须自洽，账目不平应抛 ValueError
    # 先验证合法构造后各字段值正确
    valid = TestSuiteReport(
        test_file="suite.py",
        test_count=10,
        passed=4,
        failed=3,
        errors=3,
        coverage_percent=85.0,
        quality_score=80.0,
    )
    assert valid.test_count == 10
    assert valid.passed == 4
    assert valid.failed == 3
    assert valid.errors == 3
    assert valid.coverage_percent == 85.0
    assert valid.quality_score == 80.0
    # 账目少计不抛（与“未执行”合法场景兼容——_build_test_suites：test_count>0 但全 0）：
    # 只有超额（和 > test_count）被拒绝；“未执行”的合法状态需要账目小于总数。
    under = TestSuiteReport(
        test_file="suite.py",
        test_count=10,
        passed=4,
        failed=3,
        errors=2,  # 4+3+2=9 < 10：未执行/未收齐——合法构造，不抛
        coverage_percent=85.0,
        quality_score=80.0,
    )
    assert under.errors == 2
    # 超额必须拒绝（账目不能凭空多出测试）
    with pytest.raises(ValueError):
        TestSuiteReport(
            test_file="suite.py",
            test_count=10,
            passed=4,
            failed=3,
            errors=4,  # 4+3+4=11 > 10
            coverage_percent=85.0,
            quality_score=80.0,
        )


def test_TestSuiteReport_rejects_negative_counts():
    # 缺陷：负数的 passed/failed/errors 未被拒绝
    # 业务期望：计数值不能为负
    valid = TestSuiteReport(
        test_file="suite.py",
        test_count=5,
        passed=5,
        failed=0,
        errors=0,
        coverage_percent=50.0,
        quality_score=50.0,
    )
    assert valid.test_count == 5
    assert valid.passed == 5
    assert valid.failed == 0
    assert valid.errors == 0
    assert valid.coverage_percent == 50.0
    assert valid.quality_score == 50.0
    with pytest.raises(ValueError):
        TestSuiteReport(
            test_file="suite.py",
            test_count=5,
            passed=-1,
            failed=0,
            errors=0,
            coverage_percent=50.0,
            quality_score=50.0,
        )


def test_TestSuiteReport_rejects_out_of_range_coverage():
    # 缺陷：coverage_percent 超出 [0,100] 合法区间未被拒绝
    # 业务期望：覆盖率是百分比，超出区间的值应抛 ValueError
    valid = TestSuiteReport(
        test_file="suite.py",
        test_count=5,
        passed=5,
        failed=0,
        errors=0,
        coverage_percent=100.0,
        quality_score=90.0,
    )
    assert valid.coverage_percent == 100.0
    assert valid.quality_score == 90.0
    with pytest.raises(ValueError):
        TestSuiteReport(
            test_file="suite.py",
            test_count=5,
            passed=5,
            failed=0,
            errors=0,
            coverage_percent=150.0,
            quality_score=90.0,
        )

# === CodeQualityIssue ===
import pytest
from trinitycode.utils.report_generator import CodeQualityIssue

def test_CodeQualityIssue_construction_with_all_fields():
    issue = CodeQualityIssue(severity='high', category='security', location='src/main.py:42', description='SQL injection vulnerability', suggestion='Use parameterized queries')
    assert issue.severity == 'high'
    assert issue.category == 'security'
    assert issue.location == 'src/main.py:42'
    assert issue.description == 'SQL injection vulnerability'
    assert issue.suggestion == 'Use parameterized queries'

# === CodeStructureInfo ===
import pytest
from trinitycode.utils.report_generator import CodeStructureInfo


def test_CodeStructureInfo_construction_with_valid_args():
    # Invariant: after construction all seven fields must be readable and
    # exactly equal to the values passed in (business expectation, not code behavior).
    info = CodeStructureInfo(
        total_files=10,
        total_functions=50,
        total_classes=5,
        total_lines=1000,
        average_complexity=3.5,
        high_complexity_functions=[{"name": "foo", "complexity": 12}],
        dependency_graph={"module_a": ["module_b"]},
    )
    assert info.total_files == 10
    assert info.total_functions == 50
    assert info.total_classes == 5
    assert info.total_lines == 1000
    assert info.average_complexity == 3.5
    assert info.high_complexity_functions == [{"name": "foo", "complexity": 12}]
    assert info.dependency_graph == {"module_a": ["module_b"]}


def test_CodeStructureInfo_rejects_negative_counts():
    # Defect: the class performs no validation, so negative counts are silently
    # accepted. Business expectation: negative count fields must raise ValueError.
    with pytest.raises(ValueError):
        CodeStructureInfo(
            total_files=-1,
            total_functions=50,
            total_classes=5,
            total_lines=1000,
            average_complexity=3.5,
            high_complexity_functions=[],
            dependency_graph={},
        )
    # Boundary: zero is a legal value and must be accepted and stored exactly.
    info = CodeStructureInfo(
        total_files=0,
        total_functions=0,
        total_classes=0,
        total_lines=0,
        average_complexity=0.0,
        high_complexity_functions=[],
        dependency_graph={},
    )
    assert info.total_files == 0
    assert info.total_functions == 0
    assert info.total_classes == 0
    assert info.total_lines == 0


def test_CodeStructureInfo_rejects_negative_average_complexity():
    # Defect: average_complexity has no lower-bound check, so negative values
    # are silently accepted. Business expectation: average_complexity < 0
    # must raise ValueError.
    with pytest.raises(ValueError):
        CodeStructureInfo(
            total_files=0,
            total_functions=0,
            total_classes=0,
            total_lines=0,
            average_complexity=-0.5,
            high_complexity_functions=[],
            dependency_graph={},
        )
    # Boundary: 0.0 is a legal value and must be accepted and stored exactly.
    info = CodeStructureInfo(
        total_files=0,
        total_functions=0,
        total_classes=0,
        total_lines=0,
        average_complexity=0.0,
        high_complexity_functions=[],
        dependency_graph={},
    )
    assert info.average_complexity == 0.0
    assert info.total_files == 0

# === TestReport ===
import pytest
from unittest.mock import MagicMock
from trinitycode.utils.report_generator import TestReport


def test_TestReport_to_dict_serializes_all_fields():
    # 验证 to_dict() 正确序列化所有字段，包括嵌套对象的完整字段
    report = TestReport()
    report.project_name = "my_project"
    report.generated_at = "2024-01-01T00:00:00"
    report.summary = {"total": 10, "passed": 8, "failed": 2}

    suite = MagicMock()
    suite.test_file = "test_main.py"
    suite.test_count = 5
    suite.passed = 4
    suite.failed = 1
    suite.errors = 0
    suite.coverage_percent = 92.5
    suite.quality_score = 88
    report.test_suites = [suite]

    report.coverage_report = {"overall": 85.0, "branches": 70.0}

    issue = MagicMock()
    issue.severity = "high"
    issue.category = "security"
    issue.location = "src/auth.py:42"
    issue.description = "SQL injection risk"
    issue.suggestion = "Use parameterized queries"
    report.code_quality_analysis = [issue]

    structure = MagicMock()
    structure.total_files = 15
    structure.total_functions = 80
    structure.total_classes = 8
    structure.total_lines = 2500
    structure.average_complexity = 4.2
    structure.high_complexity_functions = ["process_data", "validate_input"]
    structure.dependency_graph = {"auth.py": ["db.py", "utils.py"]}
    report.code_structure = structure

    report.improvement_suggestions = ["Add unit tests for auth module"]
    report.reasoning_chain_summary = {"steps": 5, "confidence": 0.85}

    result = report.to_dict()

    assert result["project_name"] == "my_project"
    assert result["generated_at"] == "2024-01-01T00:00:00"
    assert result["summary"] == {"total": 10, "passed": 8, "failed": 2}
    assert result["coverage_report"] == {"overall": 85.0, "branches": 70.0}
    assert result["improvement_suggestions"] == ["Add unit tests for auth module"]
    assert result["reasoning_chain_summary"] == {"steps": 5, "confidence": 0.85}

    assert len(result["test_suites"]) == 1
    assert result["test_suites"][0]["test_file"] == "test_main.py"
    assert result["test_suites"][0]["test_count"] == 5
    assert result["test_suites"][0]["passed"] == 4
    assert result["test_suites"][0]["failed"] == 1
    assert result["test_suites"][0]["errors"] == 0
    assert result["test_suites"][0]["coverage_percent"] == 92.5
    assert result["test_suites"][0]["quality_score"] == 88

    assert len(result["code_quality_analysis"]) == 1
    assert result["code_quality_analysis"][0]["severity"] == "high"
    assert result["code_quality_analysis"][0]["category"] == "security"
    assert result["code_quality_analysis"][0]["location"] == "src/auth.py:42"
    assert result["code_quality_analysis"][0]["description"] == "SQL injection risk"
    assert result["code_quality_analysis"][0]["suggestion"] == "Use parameterized queries"

    assert result["code_structure"]["total_files"] == 15
    assert result["code_structure"]["total_functions"] == 80
    assert result["code_structure"]["total_classes"] == 8
    assert result["code_structure"]["total_lines"] == 2500
    assert result["code_structure"]["average_complexity"] == 4.2
    assert result["code_structure"]["high_complexity_functions"] == ["process_data", "validate_input"]
    assert result["code_structure"]["dependency_graph"] == {"auth.py": ["db.py", "utils.py"]}


def test_TestReport_to_dict_handles_none_test_suites():
    # 缺陷：to_dict() 在 test_suites 为 None 时崩溃（TypeError: 'NoneType' object is not iterable）
    # 业务期望：None 应被视为空列表，返回 test_suites: []
    report = TestReport()
    report.project_name = "test_project"
    report.generated_at = "2024-01-01"
    report.summary = {}
    report.test_suites = None
    report.coverage_report = {}
    report.code_quality_analysis = []

    structure = MagicMock()
    structure.total_files = 0
    structure.total_functions = 0
    structure.total_classes = 0
    structure.total_lines = 0
    structure.average_complexity = 0
    structure.high_complexity_functions = []
    structure.dependency_graph = {}
    report.code_structure = structure

    report.improvement_suggestions = []
    report.reasoning_chain_summary = {}

    result = report.to_dict()
    assert result["test_suites"] == []


def test_TestReport_to_dict_handles_none_code_structure():
    # 缺陷：to_dict() 在 code_structure 为 None 时崩溃（AttributeError: 'NoneType' object has no attribute 'total_files'）
    # 业务期望：None code_structure 应被优雅处理，输出中 code_structure 为 None
    report = TestReport()
    report.project_name = "test_project"
    report.generated_at = "2024-01-01"
    report.summary = {}
    report.test_suites = []
    report.coverage_report = {}
    report.code_quality_analysis = []
    report.code_structure = None
    report.improvement_suggestions = []
    report.reasoning_chain_summary = {}

    result = report.to_dict()
    assert result["code_structure"] is None
