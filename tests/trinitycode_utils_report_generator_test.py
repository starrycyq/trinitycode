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