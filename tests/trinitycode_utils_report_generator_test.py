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

# === ReportGenerator.def __init__(self) ===
import pytest
from trinitycode.utils.report_generator import ReportGenerator


def test_ReportGenerator_def___init___self__constructs_instance():
    # 不变量：构造后必须得到 ReportGenerator 实例；__init__ 为 no-op，
    # 不应创建任何实例属性（无隐藏状态），公开方法必须可绑定调用
    gen = ReportGenerator()
    assert isinstance(gen, ReportGenerator)
    assert gen.__dict__ == {}  # no-op __init__：实例字典必须为空，无隐藏状态
    for method_name in ("generate_report", "save_report", "_analyze_failures"):
        assert callable(getattr(gen, method_name))


def test_ReportGenerator_def___init___self__no_state_leak_between_instances():
    # 不变量：多次构造互不干扰；__init__ 不共享可变默认状态——
    # 在一个实例上设置属性不得影响另一个实例
    g1 = ReportGenerator()
    g2 = ReportGenerator()
    assert g1 is not g2
    assert g1.__dict__ == {}
    assert g2.__dict__ == {}
    g1._audit_marker = "modified"
    assert g2.__dict__ == {}  # 强断言：g2 不受 g1 属性写入影响（无共享可变状态）


def test_ReportGenerator_def___init___self__accepts_no_arguments():
    # 边界：__init__ 签名无参数，传入任何参数必须抛 TypeError（防止误用带参构造）
    with pytest.raises(TypeError):
        ReportGenerator(invalid_arg=1)
    with pytest.raises(TypeError):
        ReportGenerator(1)
    # 失败构造不应污染类状态：正常无参构造仍然可用且实例干净
    gen = ReportGenerator()
    assert isinstance(gen, ReportGenerator)
    assert gen.__dict__ == {}

# === ReportGenerator.def _analyze_failures(self, failure_analyses: list[dict[str, Any]] | None) ===
import asyncio
import pytest
from trinitycode.utils.report_generator import ReportGenerator


def test_ReportGenerator__analyze_failures_unknown_type_not_counted_in_by_type():
    # Bug: failure_type not in known set is silently dropped from by_type,
    # causing total_failures != sum(by_type.values()) — report is internally inconsistent.
    # Business expectation: every failure must be accounted for in the breakdown.
    gen = ReportGenerator()
    result = asyncio.run(gen._analyze_failures([
        {"failure_type": "unknown", "error_category": "import_error"},
    ]))
    assert result["total_failures"] == 1
    # Expected: sum of by_type should equal total_failures (unknown should be tracked)
    assert sum(result["by_type"].values()) == result["total_failures"]


def test_ReportGenerator__analyze_failures_detailed_analyses_loses_type_info():
    # Bug: detailed_analyses entries omit failure_type and error_category,
    # making it impossible to correlate each detailed analysis with its category.
    # Business expectation: detailed analysis should preserve all identifying fields.
    gen = ReportGenerator()
    result = asyncio.run(gen._analyze_failures([
        {
            "failure_type": "code_defect",
            "error_category": "type_error",
            "root_cause": "bad cast",
            "fix_suggestion": "fix cast",
            "is_fixable_in_test": False,
            "is_fixable_in_code": True,
            "confidence": 0.9,
        },
    ]))
    detail = result["detailed_analyses"][0]
    assert detail.get("failure_type") == "code_defect"
    assert detail.get("error_category") == "type_error"


def test_ReportGenerator__analyze_failures_empty_list_returns_zero_report():
    # Normal path: empty list should return a properly zeroed report.
    gen = ReportGenerator()
    result = asyncio.run(gen._analyze_failures([]))
    assert result["total_failures"] == 0
    assert result["by_type"] == {"test_design_issue": 0, "code_defect": 0, "environment_issue": 0}
    assert result["by_category"] == {
        "import_error": 0, "type_error": 0, "assertion_error": 0, "runtime_error": 0,
    }
    assert result["detailed_analyses"] == []

# === ReportGenerator.def _classify_failures(self, failure_analyses: list[dict[str, Any]], test_files: list[Path]) ===
import pytest
from pathlib import Path
from trinitycode.utils.report_generator import ReportGenerator


@pytest.mark.asyncio
async def test_ReportGenerator_classify_failures_unknown_type_not_environment():
    # Bug: failure_type="unknown" falls into else branch → misclassified as environment_issue
    # Business logic: unknown failure types should NOT be counted as environment issues
    gen = ReportGenerator()
    result = await gen._classify_failures([{"failure_type": "unknown"}], [])
    assert result["environment_issues"] == 0  # unknown ≠ environment
    assert result["test_design_issues"] == 0
    assert result["code_defects"] == 0


@pytest.mark.asyncio
async def test_ReportGenerator_classify_failures_missing_key_not_environment():
    # Bug: missing failure_type key → .get() returns None → else branch → misclassified as environment
    # Business logic: a failure analysis without failure_type should not be classified as environment issue
    gen = ReportGenerator()
    result = await gen._classify_failures([{}], [])
    assert result["environment_issues"] == 0  # missing key ≠ environment
    assert result["test_design_issues"] == 0
    assert result["code_defects"] == 0


@pytest.mark.asyncio
async def test_ReportGenerator_classify_failures_none_type_not_environment():
    # Bug: failure_type=None falls into else branch → misclassified as environment_issue
    # Business logic: None failure_type should not be classified as environment issue
    gen = ReportGenerator()
    result = await gen._classify_failures([{"failure_type": None}], [])
    assert result["environment_issues"] == 0  # None ≠ environment
    assert result["test_design_issues"] == 0
    assert result["code_defects"] == 0

# === ReportGenerator.def _generate_actionable_suggestions(self, failure_analysis_report: dict[str, Any], classification: dict[str, int], coverage_report: dict[str, Any]) ===
import pytest
from trinitycode.utils.report_generator import ReportGenerator


def _run(gen, failure_analysis_report, classification, coverage_report):
    import asyncio

    return asyncio.run(
        gen._generate_actionable_suggestions(
            failure_analysis_report, classification, coverage_report
        )
    )


def test_ReportGenerator__generate_actionable_suggestions_missing_total_failures_key_returns_empty():
    # 缺陷：failure_analysis_report 缺少 total_failures 键时直接下标访问会抛 KeyError，
    # 业务期望：应使用 .get("total_failures", 0) 容错，返回空列表而非崩溃。
    gen = ReportGenerator()
    suggestions = _run(gen, {}, {"test_design_issues": 0, "code_defects": 0, "environment_issues": 0}, {})
    assert suggestions == []


def test_ReportGenerator__generate_actionable_suggestions_total_failures_none_treated_as_zero():
    # 缺陷：total_failures 为 None 时 `None > 0` 抛 TypeError，业务期望：None 应被视为 0。
    gen = ReportGenerator()
    suggestions = _run(gen, {"total_failures": None}, {"test_design_issues": 0, "code_defects": 0, "environment_issues": 0}, {})
    assert suggestions == []


def test_ReportGenerator__generate_actionable_suggestions_classification_missing_keys():
    # 缺陷：classification 缺少 test_design_issues 等键时直接下标访问抛 KeyError，
    # 业务期望：应使用 .get() 容错，返回空列表。
    gen = ReportGenerator()
    suggestions = _run(gen, {"total_failures": 0}, {}, {})
    assert suggestions == []


def test_ReportGenerator__generate_actionable_suggestions_normal_path_rate_above_half():
    # 正常路径不变量：3/4 test design issues → 计数建议 + 比率(75.0%)建议，
    # code_defects 计数建议；environment_issues 为 0 不产生建议。
    gen = ReportGenerator()
    classification = {
        "test_design_issues": 3,
        "code_defects": 1,
        "environment_issues": 0,
    }
    suggestions = _run(gen, {"total_failures": 4}, classification, {})
    assert len(suggestions) == 3
    assert any("Found 3 test design issues" in s for s in suggestions)
    assert any("Found 1 code defects" in s for s in suggestions)
    assert any("75.0%" in s for s in suggestions)
    assert not any("environment issues" in s for s in suggestions)

# === ReportGenerator.def _build_test_suites(self, test_files: list[Path], generation_result: GenerationResult) ===
import asyncio
import pytest
from pathlib import Path
from unittest.mock import Mock

from trinitycode.utils.report_generator import ReportGenerator


def _make_generation_result():
    # _build_test_suites 不读取 generation_result 的任何字段，用轻量 stub 满足签名
    return Mock(name="GenerationResult")


def test_ReportGenerator__build_test_suites_does_not_fabricate_failure_counts(tmp_path):
    # 缺陷：无任何执行数据时硬编码 passed=0 / failed=test_count，
    # 把「未执行」谎报成「全部失败」，伪造的失败数会污染整份报告。
    # 业务期望：没有执行数据时 failed 必须为 0（没跑过 => 没有失败）。
    test_file = tmp_path / "test_foo.py"
    test_file.write_text(
        "def test_a():\n    assert True\n\ndef test_b():\n    assert True\n",
        encoding="utf-8",
    )

    gen = ReportGenerator()
    suites = asyncio.run(
        gen._build_test_suites([test_file], _make_generation_result())
    )

    assert len(suites) == 1
    assert suites[0].test_count == 2
    assert suites[0].failed == 0   # 当前实现返回 2 —— 暴露伪造失败数缺陷
    assert suites[0].passed == 0   # 无执行数据时 passed 也应为 0


def test_ReportGenerator__build_test_suites_counts_only_real_test_functions(tmp_path):
    # 缺陷：content.count("def test_") 是子串匹配，注释/字符串中的
    # "def test_" 也会被计入，导致 test_count 虚高。
    # 业务期望：只统计真正的测试函数定义行（以 def test_ 开头的行）。
    test_file = tmp_path / "test_miscount.py"
    test_file.write_text(
        "# def test_commented_out():\n"
        '    """def test_in_docstring():"""\n'
        "def test_real():\n"
        "    pass\n",
        encoding="utf-8",
    )

    gen = ReportGenerator()
    suites = asyncio.run(
        gen._build_test_suites([test_file], _make_generation_result())
    )

    assert len(suites) == 1
    assert suites[0].test_count == 1  # 当前实现返回 3 —— 暴露子串误计缺陷


def test_ReportGenerator__build_test_suites_does_not_silently_drop_missing_files(tmp_path):
    # 缺陷：文件不存在时静默 continue，报告悄悄少算测试文件且无任何告警，
    # 调用方无法区分「没生成」和「丢了」。
    # 业务期望：声明的每个测试文件都必须体现在报告中（缺失应显式标记或报错），
    # 报告条目数不得少于声明文件数。
    existing = tmp_path / "test_real.py"
    existing.write_text("def test_a():\n    pass\n", encoding="utf-8")
    missing = tmp_path / "test_missing.py"  # 故意不创建

    gen = ReportGenerator()
    suites = asyncio.run(
        gen._build_test_suites([existing, missing], _make_generation_result())
    )

    assert len(suites) == 2  # 当前实现返回 1 —— 暴露静默丢文件缺陷

# === ReportGenerator.def _build_coverage_report(self, coverage: CoverageReport | None, generation_result: GenerationResult) ===
import pytest

from trinitycode.utils.report_generator import ReportGenerator


class CoverageReport:
    """Attribute-surface stub for CoverageReport (the method only does attribute access)."""

    def __init__(
        self,
        line_coverage=0.0,
        branch_coverage=0.0,
        overall_coverage=0.0,
        total_lines=0,
        covered_lines=0,
        total_branches=0,
        covered_branches=0,
        tests_run=0,
        tests_passed=0,
        tests_failed=0,
        tests_skipped=0,
        success_rate=0.0,
        falsy=False,
    ):
        self.line_coverage = line_coverage
        self.branch_coverage = branch_coverage
        self.overall_coverage = overall_coverage
        self.total_lines = total_lines
        self.covered_lines = covered_lines
        self.total_branches = total_branches
        self.covered_branches = covered_branches
        self.tests_run = tests_run
        self.tests_passed = tests_passed
        self.tests_failed = tests_failed
        self.tests_skipped = tests_skipped
        self.success_rate = success_rate
        self._falsy = falsy

    def __bool__(self):
        # 模拟实现了 __bool__/__len__ 语义的 CoverageReport（如空报告为假值）
        return not self._falsy


class GenerationResult:
    """Attribute-surface stub for GenerationResult."""

    def __init__(
        self,
        total_tests_generated=0,
        total_tests_passed=0,
        total_tests_failed=0,
        final_coverage=0.0,
        success_rate=0.0,
        coverage_improvement=0.0,
        errors=None,
        warnings=None,
    ):
        self.total_tests_generated = total_tests_generated
        self.total_tests_passed = total_tests_passed
        self.total_tests_failed = total_tests_failed
        self.final_coverage = final_coverage
        self.success_rate = success_rate
        self.coverage_improvement = coverage_improvement
        self.errors = errors or []
        self.warnings = warnings or []


def test_ReportGenerator__build_coverage_report__non_none_falsy_coverage_is_used():
    # 缺陷：用 `if coverage:` 真值判断而非 `is not None`——
    # 一个合法但为假值的 CoverageReport（如零值/空报告实现了 __bool__/__len__）
    # 会被静默丢弃并回退到 generation_result 数据，真实覆盖数据丢失。
    gen = GenerationResult(total_tests_generated=5, final_coverage=10.0)
    coverage = CoverageReport(
        line_coverage=42.0,
        overall_coverage=42.0,
        total_lines=200,
        covered_lines=84,
        tests_run=10,
        falsy=True,
    )
    report = ReportGenerator()._build_coverage_report(coverage, gen)
    # 业务期望：非 None 的 coverage 必须被采用，而不是被真值判断吞掉
    assert report["line_coverage"] == 42.0
    assert report["total_lines"] == 200
    assert report["covered_lines"] == 84


def test_ReportGenerator__build_coverage_report__tests_run_matches_outcome_sum():
    # 缺陷：coverage 为 None 时 tests_run 直接取 total_tests_generated，
    # 破坏不变量 tests_run == tests_passed + tests_failed + tests_skipped
    # （生成 10 个 ≠ 通过 8 + 失败 1 + 跳过 0，有 1 个测试未计入任何结果）。
    gen = GenerationResult(
        total_tests_generated=10,
        total_tests_passed=8,
        total_tests_failed=1,
        final_coverage=0.0,
    )
    report = ReportGenerator()._build_coverage_report(None, gen)
    # 业务期望：tests_run 必须等于实际执行并有结果的测试总数
    assert report["tests_run"] == report["tests_passed"] + report["tests_failed"] + report["tests_skipped"]
    assert report["tests_run"] == 9


def test_ReportGenerator__build_coverage_report__line_coverage_consistent_with_line_counts():
    # 缺陷：coverage 为 None 时 line_coverage 伪造为 final_coverage=75.0，
    # 但 total_lines=0 / covered_lines=0——非零覆盖率与零行数自相矛盾，
    # 下游按 covered_lines/total_lines 复算覆盖率会除零或得到 0%。
    gen = GenerationResult(
        total_tests_generated=4,
        total_tests_passed=4,
        total_tests_failed=0,
        final_coverage=75.0,
    )
    report = ReportGenerator()._build_coverage_report(None, gen)
    # 业务期望：覆盖率报告内部自洽——声称非零覆盖率时必须有正的行数且比例吻合
    if report["line_coverage"] > 0:
        assert report["total_lines"] > 0
        assert report["covered_lines"] / report["total_lines"] * 100 == pytest.approx(
            report["line_coverage"]
        )

# === ReportGenerator.def _generate_suggestions(self, coverage_report: dict[str, Any], quality_issues: list[CodeQualityIssue], code_structure: CodeStructureInfo, generation_result: GenerationResult) ===
import asyncio
import pytest
from unittest.mock import MagicMock
from trinitycode.utils.report_generator import ReportGenerator


def _make_quality_issue(severity="low"):
    issue = MagicMock()
    issue.severity = severity
    return issue


def _make_code_structure(high_complexity_functions=None, average_complexity=5.0):
    structure = MagicMock()
    structure.high_complexity_functions = high_complexity_functions or []
    structure.average_complexity = average_complexity
    return structure


def _make_generation_result(
    coverage_improvement=10.0,
    success_rate=95.0,
    errors=None,
    warnings=None,
):
    result = MagicMock()
    result.coverage_improvement = coverage_improvement
    result.success_rate = success_rate
    result.errors = errors or []
    result.warnings = warnings or []
    return result


class TestGenerateSuggestionsCoverageGap:
    """Bug: coverage in [80, 90) range produces no coverage suggestion,
    and can trigger misleading 'Excellent work!' fallback."""

    def test_generate_suggestions_coverage_gap_85(self):
        # Bug: coverage 85% falls in gap [80,90) — no coverage suggestion generated.
        # Business expectation: 85% coverage should still get a coverage suggestion.
        gen = ReportGenerator()
        coverage_report = {"line_coverage": 85.0}
        quality_issues = []
        code_structure = _make_code_structure()
        generation_result = _make_generation_result()

        suggestions = asyncio.run(
            gen._generate_suggestions(
                coverage_report, quality_issues, code_structure, generation_result
            )
        )

        coverage_suggestions = [s for s in suggestions if "Coverage" in s or "coverage" in s]
        assert len(coverage_suggestions) > 0, (
            "Coverage 85% should produce a coverage suggestion"
        )

    def test_generate_suggestions_coverage_gap_80_boundary(self):
        # Bug: coverage exactly 80.0 falls in gap — no suggestion generated.
        # Business expectation: 80.0% should produce a coverage suggestion.
        gen = ReportGenerator()
        coverage_report = {"line_coverage": 80.0}
        quality_issues = []
        code_structure = _make_code_structure()
        generation_result = _make_generation_result()

        suggestions = asyncio.run(
            gen._generate_suggestions(
                coverage_report, quality_issues, code_structure, generation_result
            )
        )

        coverage_suggestions = [s for s in suggestions if "Coverage" in s or "coverage" in s]
        assert len(coverage_suggestions) > 0, (
            "Coverage 80.0% should produce a coverage suggestion"
        )

    def test_generate_suggestions_coverage_gap_triggers_misleading_fallback(self):
        # Bug: coverage=85% falls in the gap, so no coverage suggestion.
        # With all other metrics perfect, suggestions is empty and the
        # misleading "Excellent work!" fallback fires despite coverage being only 85%.
        gen = ReportGenerator()
        coverage_report = {"line_coverage": 85.0}
        quality_issues = []
        code_structure = _make_code_structure()
        generation_result = _make_generation_result()

        suggestions = asyncio.run(
            gen._generate_suggestions(
                coverage_report, quality_issues, code_structure, generation_result
            )
        )

        assert not any("Excellent work" in s for s in suggestions), (
            "Coverage 85% should not trigger 'Excellent work' fallback"
        )

# === ReportGenerator.def _build_summary(self, test_suites: list[TestSuiteReport], coverage_report: dict[str, Any], quality_issues: list[CodeQualityIssue]) ===
import pytest
from types import SimpleNamespace
from trinitycode.utils.report_generator import ReportGenerator


def _make_suite(test_count=10, passed=5, failed=5, errors=0):
    return SimpleNamespace(
        test_file="test_demo.py",
        test_count=test_count,
        passed=passed,
        failed=failed,
        errors=errors,
        coverage_percent=0.0,
        quality_score=0.8,
    )


def _make_issue(severity="low"):
    return SimpleNamespace(severity=severity)


def test_build_summary_all_tests_fail_with_high_coverage_should_be_fail():
    # Bug: _build_summary determines overall_status solely from coverage and
    # quality issues, completely ignoring test pass/fail counts. If every test
    # fails, the status must be "fail" regardless of coverage.
    gen = ReportGenerator()
    suites = [_make_suite(test_count=10, passed=0, failed=10, errors=0)]
    coverage = {"line_coverage": 95.0, "branch_coverage": 90.0}
    issues = []

    summary = gen._build_summary(suites, coverage, issues)
    assert summary["overall_status"] == "fail"


def test_build_summary_should_include_total_errors():
    # Bug: summary aggregates passed and failed from test suites but omits
    # the errors field entirely. total_errors must be present and correctly summed.
    gen = ReportGenerator()
    suites = [
        _make_suite(test_count=10, passed=5, failed=3, errors=2),
        _make_suite(test_count=5, passed=2, failed=2, errors=1),
    ]
    coverage = {"line_coverage": 90.0, "branch_coverage": 85.0}
    issues = []

    summary = gen._build_summary(suites, coverage, issues)
    assert "total_errors" in summary
    assert summary["total_errors"] == 3


def test_build_summary_should_include_tests_skipped():
    # Bug: coverage_report dict carries tests_skipped but _build_summary drops it.
    # Skipped test count must be surfaced in the summary for a complete picture.
    gen = ReportGenerator()
    suites = [_make_suite(test_count=10, passed=8, failed=2, errors=0)]
    coverage = {
        "line_coverage": 90.0,
        "branch_coverage": 85.0,
        "tests_skipped": 3,
    }
    issues = []

    summary = gen._build_summary(suites, coverage, issues)
    assert "tests_skipped" in summary
    assert summary["tests_skipped"] == 3

# === ReportGenerator.def save_report(self, report: TestReport, output_path: Path, format: str='json') ===
import asyncio
import json
import pytest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock
from trinitycode.utils.report_generator import ReportGenerator


def _run_async(coro):
    return asyncio.run(coro)


@pytest.fixture
def mock_report():
    report = MagicMock()
    report.to_dict.return_value = {"summary": {"overall_status": "pass"}}
    return report


def test_save_report_json_normal_path(mock_report, tmp_path):
    # 正常路径不变量：json 格式应写入 test_report.json，返回该路径，文件内容与 to_dict() 一致
    gen = ReportGenerator()
    result = _run_async(gen.save_report(mock_report, tmp_path, "json"))
    assert result == tmp_path / "test_report.json"
    assert result.exists()
    with open(result, encoding="utf-8") as f:
        data = json.load(f)
    assert data == {"summary": {"overall_status": "pass"}}


def test_save_report_none_report_raises_meaningful_error(tmp_path):
    # Bug: report=None 时代码抛 AttributeError（None 无 to_dict 方法），
    # 业务上应抛 ValueError/TypeError 表明非法输入；且非法输入不应写出任何文件
    gen = ReportGenerator()
    with pytest.raises((ValueError, TypeError)):
        _run_async(gen.save_report(None, tmp_path, "json"))
    assert not (tmp_path / "test_report.json").exists()


def test_save_report_invalid_format_raises_without_side_effects(mock_report, tmp_path):
    # Bug: format 校验发生在 mkdir 之后——非法格式也会创建输出目录（副作用泄漏），
    # 正确行为：校验失败应零副作用，目录不应被创建
    output_dir = tmp_path / "out"
    gen = ReportGenerator()
    with pytest.raises(ValueError):
        _run_async(gen.save_report(mock_report, output_dir, "xml"))
    assert not output_dir.exists()


def test_save_report_html_uses_generator_and_writes_file(mock_report, tmp_path):
    # html 路径不变量：应调用 _generate_html_report 并把返回内容写入 .html 文件
    gen = ReportGenerator()
    gen._generate_html_report = AsyncMock(return_value="<html>report</html>")
    result = _run_async(gen.save_report(mock_report, tmp_path, "html"))
    assert result == tmp_path / "test_report.html"
    assert result.read_text(encoding="utf-8") == "<html>report</html>"
    gen._generate_html_report.assert_awaited_once_with(mock_report)


def test_save_report_uppercase_format_should_be_accepted(mock_report, tmp_path):
    # Bug: format="JSON" 抛 ValueError；format 应大小写不敏感，与 "json" 等价
    gen = ReportGenerator()
    result = _run_async(gen.save_report(mock_report, tmp_path, "JSON"))
    assert result.exists()
    assert result.suffix == ".json"

# === ReportGenerator.def _generate_html_report(self, report: TestReport) ===
"""Audit tests for ReportGenerator._generate_html_report (HTML rendering logic)."""

import asyncio

import pytest

from trinitycode.utils.report_generator import ReportGenerator, TestReport, TestSuiteReport


def _make_report_html(**overrides):
    """Build a minimal TestReport using the same kwargs as generate_report()."""
    fields = {
        "project_name": "demo_project",
        "generated_at": "2024-01-01T00:00:00",
        "summary": {"overall_status": "pass"},
        "test_suites": [],
        "coverage_report": {"line_coverage": 85.0, "branch_coverage": 70.0},
        "code_quality_analysis": [],
        "code_structure": None,
        "improvement_suggestions": [],
        "reasoning_chain_summary": {},
    }
    fields.update(overrides)
    return TestReport(**fields)


def _render(report):
    """Invoke the private async HTML renderer and return the string."""
    return asyncio.run(ReportGenerator()._generate_html_report(report))


def test_reportgenerator_def__generate_html_report_self__report__testreport__status_color_mapping():
    # 不变量: 三种已知状态必须各自映射到约定颜色，未知状态回退到灰色 #6c757d
    for status, color in [
        ("pass", "#28a745"),
        ("warning", "#ffc107"),
        ("fail", "#dc3545"),
    ]:
        html = _render(_make_report_html(summary={"overall_status": status}))
        assert f"background: {color}" in html, f"status {status} should use color {color}"

    html_unknown = _render(_make_report_html(summary={"overall_status": "bogus_status"}))
    assert "#6c757d" in html_unknown, "unknown status must fall back to gray"


def test_reportgenerator_def__generate_html_report_self__report__testreport__zero_tests_no_division_by_zero():
    # 边界: 0 个测试时不得触发除零；空套件列表也应能渲染完整 HTML
    html_empty = _render(_make_report_html(test_suites=[]))
    assert "<!DOCTYPE html>" in html_empty
    assert "demo_project" in html_empty

    zero_suite = TestSuiteReport(
        test_file="test_empty.py",
        test_count=0,
        passed=0,
        failed=0,
        errors=0,
        coverage_percent=0.0,
        quality_score=0.8,
    )
    html_zero = _render(_make_report_html(test_suites=[zero_suite]))
    assert "<!DOCTYPE html>" in html_zero
    assert "test_empty.py" in html_zero


def test_reportgenerator_def__generate_html_report_self__report__testreport__summary_none_no_crash():
    # 缺陷: report.summary 为 None 时 report.summary.get(...) 直接 AttributeError；
    # 业务期望: 缺省 summary 也能渲染出带默认灰色徽章的 HTML，而不是崩溃
    html = _render(_make_report_html(summary=None))
    assert "<!DOCTYPE html>" in html
    assert "#6c757d" in html  # 未知状态的默认灰色徽章

# === ReportGenerator.def _generate_markdown_report(self, report: TestReport) ===
"""审计测试: ReportGenerator._generate_markdown_report 的空值/除零/缺键容错缺陷.

被测方法为 async, save_report 中以 await 调用, 故用 asyncio.run 驱动.
TestReport / TestSuiteReport / CodeStructureInfo 优先从被测模块导入,
失败则回退到 models 包.
"""

import asyncio

import pytest

from trinitycode.utils.report_generator import ReportGenerator

try:
    from trinitycode.utils.report_generator import (
        CodeStructureInfo,
        TestReport,
        TestSuiteReport,
    )
except ImportError:
    from trinitycode.models import (
        CodeStructureInfo,
        TestReport,
        TestSuiteReport,
    )


def _make_report_md(**overrides):
    """构造最小可用 TestReport; overrides 覆盖默认字段."""
    kwargs = dict(
        project_name="demo_proj",
        generated_at="2024-01-01T00:00:00",
        summary={
            "overall_status": "pass",
            "total_test_files": 1,
            "total_tests": 1,
            "tests_passed": 1,
            "tests_failed": 0,
            "line_coverage": 95.0,
            "branch_coverage": 90.0,
            "critical_issues": 0,
            "high_issues": 0,
            "total_issues": 0,
        },
        test_suites=[
            TestSuiteReport(
                test_file="test_a.py",
                test_count=1,
                passed=1,
                failed=0,
                errors=0,
                coverage_percent=95.0,
                quality_score=0.8,
            )
        ],
        coverage_report={
            "line_coverage": 95.0,
            "branch_coverage": 90.0,
            "overall_coverage": 93.0,
            "total_lines": 100,
            "covered_lines": 95,
            "total_branches": 10,
            "covered_branches": 9,
            "tests_run": 1,
            "tests_passed": 1,
            "tests_failed": 0,
            "tests_skipped": 0,
            "success_rate": 100.0,
        },
        code_quality_analysis=[],
        code_structure=CodeStructureInfo(
            total_files=1,
            total_functions=1,
            total_classes=0,
            total_lines=10,
            average_complexity=1.0,
            high_complexity_functions=[],
            dependency_graph={},
        ),
        improvement_suggestions=["Add more edge case tests."],
        reasoning_chain_summary={
            "total_tests": 1,
            "coverage_improvement": 10.0,
            "success_rate": 100.0,
        },
    )
    kwargs.update(overrides)
    return TestReport(**kwargs)


def test_reportgenerator_generate_markdown_report_normal_path():
    # 正常路径: 报告各段落应完整渲染; 强断言验证项目名/套件名/状态/建议条目均出现
    report = _make_report_md()
    md = asyncio.run(ReportGenerator()._generate_markdown_report(report))
    assert isinstance(md, str)
    assert md.strip() != ""
    assert "demo_proj" in md
    assert "test_a.py" in md
    assert "PASS" in md  # 状态渲染为全大写（PASS/WARNING/FAIL）
    assert "Add more edge case tests." in md


def test_reportgenerator_generate_markdown_report_zero_total_tests():
    # 缺陷: total_tests=0 时若直接计算通过率会 ZeroDivisionError;
    # 业务期望: 渲染 0% 或 N/A, 不崩溃; 空套件列表不应渲染任何套件文件名
    report = _make_report_md(
        summary={
            "overall_status": "pass",
            "total_test_files": 0,
            "total_tests": 0,
            "tests_passed": 0,
            "tests_failed": 0,
            "line_coverage": 0.0,
            "branch_coverage": 0.0,
            "critical_issues": 0,
            "high_issues": 0,
            "total_issues": 0,
        },
        test_suites=[],
        coverage_report={
            "line_coverage": 0.0,
            "branch_coverage": 0.0,
            "overall_coverage": 0.0,
            "total_lines": 0,
            "covered_lines": 0,
            "total_branches": 0,
            "covered_branches": 0,
            "tests_run": 0,
            "tests_passed": 0,
            "tests_failed": 0,
            "tests_skipped": 0,
            "success_rate": 0.0,
        },
    )
    md = asyncio.run(ReportGenerator()._generate_markdown_report(report))
    assert isinstance(md, str)
    assert "demo_proj" in md
    assert "test_a.py" not in md  # 空套件列表: 不应渲染任何套件段落
    assert "nan" not in md.lower()


def test_reportgenerator_generate_markdown_report_none_coverage_report():
    # 缺陷: coverage_report=None 时直接取字段会 TypeError/AttributeError;
    # 业务期望: 覆盖率段落渲染为 N/A 或 0, 其余段落照常, 不崩溃
    report = _make_report_md(coverage_report=None)
    md = asyncio.run(ReportGenerator()._generate_markdown_report(report))
    assert isinstance(md, str)
    assert "demo_proj" in md
    assert "test_a.py" in md  # 套件段落仍应渲染
    assert ("N/A" in md) or ("0.0" in md) or ("0%" in md)


def test_reportgenerator_generate_markdown_report_summary_without_failure_analysis():
    # 缺陷: summary 缺 failure_analysis 键时链式下标会 KeyError;
    # 业务期望: 容错渲染(用 .get), 报告其余段落完整, 不崩溃
    summary = {
        "overall_status": "pass",
        "total_test_files": 1,
        "total_tests": 1,
        "tests_passed": 1,
        "tests_failed": 0,
        "line_coverage": 95.0,
        "branch_coverage": 90.0,
        "critical_issues": 0,
        "high_issues": 0,
        "total_issues": 0,
    }
    report = _make_report_md(summary=summary)
    md = asyncio.run(ReportGenerator()._generate_markdown_report(report))
    assert isinstance(md, str)
    assert "demo_proj" in md
    assert "test_a.py" in md
    assert "Add more edge case tests." in md
