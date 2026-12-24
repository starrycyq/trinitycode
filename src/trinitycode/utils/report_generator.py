"""Report generator for TrinityCode v3.2.0.

This module generates comprehensive test reports in multiple formats.
All methods are async and support multiple output formats.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

# None 容错用的空结构桩——_generate_suggestions 各输入 None 时回退
from types import SimpleNamespace as _NS

_EMPTY_STRUCTURE = _NS(
    high_complexity_functions=[], average_complexity=0.0,
)
_EMPTY_RESULT = _NS(
    coverage_improvement=0.0, success_rate=100.0, errors=[], warnings=[],
)

from trinitycode.domain.models import (
    CoverageReport,
    GenerationResult,
)


@dataclass
class TestSuiteReport:
    __test__ = False  # pytest 收集抑制：数据类非测试
    """Report for a generated test suite."""

    test_file: str
    test_count: int
    passed: int
    failed: int
    errors: int
    coverage_percent: float
    quality_score: float

    def __post_init__(self) -> None:
        """构造校验——负数计数/覆盖率越界是非法状态。"""
        for name in ("test_count", "passed", "failed", "errors"):
            v = getattr(self, name)
            if not isinstance(v, int) or isinstance(v, bool) or v < 0:
                raise ValueError(f"{name} 必须是非负整数，实际 {v!r}")
        if self.passed + self.failed + self.errors > self.test_count:
            raise ValueError("passed+failed+errors 不能超过 test_count")
        if not (0.0 <= self.coverage_percent <= 100.0):
            raise ValueError(f"coverage_percent 必须在 [0,100]，实际 {self.coverage_percent!r}")
        if not (0.0 <= self.quality_score <= 100.0):
            raise ValueError(f"quality_score 必须在 [0,100]，实际 {self.quality_score!r}")


@dataclass
class CodeQualityIssue:
    """A code quality issue found during testing."""

    severity: str
    category: str
    location: str
    description: str
    suggestion: str


@dataclass
class CodeStructureInfo:
    """Information about code structure."""

    total_files: int
    total_functions: int
    total_classes: int
    total_lines: int
    average_complexity: float
    high_complexity_functions: list[dict[str, Any]]
    dependency_graph: dict[str, list[str]]

    def __post_init__(self) -> None:
        """构造校验——负数计数/复杂度越界是非法状态。"""
        for name in ("total_files", "total_functions", "total_classes", "total_lines"):
            v = getattr(self, name)
            if not isinstance(v, int) or isinstance(v, bool) or v < 0:
                raise ValueError(f"{name} 必须是非负整数，实际 {v!r}")
        if self.average_complexity < 0:
            raise ValueError(f"average_complexity 不能为负，实际 {self.average_complexity!r}")


@dataclass
class TestReport:
    __test__ = False  # pytest 收集抑制：数据类非测试
    """Complete test generation report."""

    project_name: str = ""
    generated_at: str = ""
    summary: dict[str, Any] = field(default_factory=dict)
    test_suites: list[TestSuiteReport] = field(default_factory=list)
    coverage_report: dict[str, Any] = field(default_factory=dict)
    code_quality_analysis: list[CodeQualityIssue] = field(default_factory=list)
    code_structure: CodeStructureInfo | None = None
    improvement_suggestions: list[str] = field(default_factory=list)
    reasoning_chain_summary: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary for JSON export——独立副本（不别名内部状态）。"""
        return {
            "project_name": self.project_name,
            "generated_at": self.generated_at,
            "summary": {k: (dict(v) if isinstance(v, dict) else v) for k, v in (self.summary or {}).items()},  # 深拷贝嵌套 dict
            "test_suites": [
                {
                    "test_file": s.test_file,
                    "test_count": s.test_count,
                    "passed": s.passed,
                    "failed": s.failed,
                    "errors": s.errors,
                    "coverage_percent": s.coverage_percent,
                    "quality_score": s.quality_score,
                }
                for s in (self.test_suites or [])  # None 容错——视为空列表
            ],
            "coverage_report": dict(self.coverage_report) if self.coverage_report else {},  # 独立副本
            "code_quality_analysis": [
                {
                    "severity": i.severity,
                    "category": i.category,
                    "location": i.location,
                    "description": i.description,
                    "suggestion": i.suggestion,
                }
                for i in (self.code_quality_analysis or [])
            ],
            # None code_structure 原样输出 None（不伪造全 0 结构）
            "code_structure": (
                {
                    "total_files": self.code_structure.total_files,
                    "total_functions": self.code_structure.total_functions,
                    "total_classes": self.code_structure.total_classes,
                    "total_lines": self.code_structure.total_lines,
                    "average_complexity": self.code_structure.average_complexity,
                    "high_complexity_functions": list(self.code_structure.high_complexity_functions),
                    "dependency_graph": {
                        k: list(v)
                        for k, v in self.code_structure.dependency_graph.items()  # 深拷贝嵌套 list
                    },
                }
                if self.code_structure
                else None
            ),
            "improvement_suggestions": list(self.improvement_suggestions or []),  # 独立副本
            "reasoning_chain_summary": dict(self.reasoning_chain_summary) if self.reasoning_chain_summary else {},  # 独立副本
        }


class ReportGenerator:
    """Generates comprehensive test reports."""

    def __init__(self) -> None:
        """Initialize report generator."""
        pass

    async def _analyze_failures(
        self, failure_analyses: list[dict[str, Any]] | None
    ) -> dict[str, Any]:
        """Deep analysis of test failures."""
        if not failure_analyses:
            return {
                "total_failures": 0,
                "by_type": {"test_design_issue": 0, "code_defect": 0, "environment_issue": 0},
                "by_category": {
                    "import_error": 0,
                    "type_error": 0,
                    "assertion_error": 0,
                    "runtime_error": 0,
                },
                "detailed_analyses": [],
            }

        analysis_report = {
            "total_failures": 0,  # 只计有效 dict 元素（None/非 dict 不算失败）
            "by_type": {"test_design_issue": 0, "code_defect": 0, "environment_issue": 0},
            "by_category": {
                "import_error": 0,
                "type_error": 0,
                "assertion_error": 0,
                "runtime_error": 0,
            },
            "detailed_analyses": [],
        }

        for analysis in failure_analyses:
            if not isinstance(analysis, dict):
                continue  # None/非 dict 元素——跳过（如实，不崩）
            analysis_report["total_failures"] += 1
            ftype = analysis.get("failure_type", "unknown")
            if ftype is None:
                ftype = "unknown"  # None → "unknown"，不污染 by_type
            if ftype in analysis_report["by_type"]:
                analysis_report["by_type"][ftype] += 1
            else:
                analysis_report["by_type"][ftype] = analysis_report["by_type"].get(ftype, 0) + 1
            ecat = analysis.get("error_category", "unknown")
            if ecat is None:
                ecat = "unknown"  # None → "unknown"，不污染 by_category
            if ecat in analysis_report["by_category"]:
                analysis_report["by_category"][ecat] += 1
            else:
                analysis_report["by_category"][ecat] = analysis_report["by_category"].get(ecat, 0) + 1
            analysis_report["detailed_analyses"].append(
                {
                    "failure_type": ftype,  # 保留类型信息
                    "error_category": ecat,  # 保留错误分类（关联每条详析与其类别）
                    "root_cause": analysis.get("root_cause", ""),
                    "fix_suggestion": analysis.get("fix_suggestion", ""),
                    "is_fixable_in_test": analysis.get("is_fixable_in_test", False),
                    "is_fixable_in_code": analysis.get("is_fixable_in_code", False),
                    "confidence": analysis.get("confidence", 0.0),
                }
            )

        return analysis_report

    async def _classify_failures(
        self, failure_analyses: list[dict[str, Any]], test_files: list[Path]
    ) -> dict[str, int]:
        """Classify failures into test design issues vs code defects."""
        classification = {
            "test_design_issues": 0,
            "code_defects": 0,
            "environment_issues": 0,
            "unclassified": 0,  # 未知/缺失类型单列——与 _analyze_failures 口径一致（不伪造环境结论）
        }

        for analysis in failure_analyses:
            ftype = analysis.get("failure_type")
            if ftype == "test_design_issue":
                classification["test_design_issues"] += 1
            elif ftype == "code_defect":
                classification["code_defects"] += 1
            elif ftype == "environment_issue":
                classification["environment_issues"] += 1
            else:
                classification["unclassified"] += 1  # unknown/缺失不计入任何已知类

        return classification

    async def _generate_actionable_suggestions(
        self,
        failure_analysis_report: dict[str, Any],
        classification: dict[str, int],
        coverage_report: dict[str, Any],
    ) -> list[str]:
        """Generate actionable, specific suggestions。"""
        suggestions = []

        # None 输入——返回空列表（不崩）
        if failure_analysis_report is None and classification is None and coverage_report is None:
            return suggestions

        # 全 .get 容错——缺失键/None 按零处理
        total_failures = (failure_analysis_report or {}).get("total_failures") or 0
        classification_test = (classification or {}).get("test_design_issues") or 0
        code_defects = (classification or {}).get("code_defects") or 0
        environment_issues = (classification or {}).get("environment_issues") or 0

        if classification_test > 0:
            suggestions.append(
                f"Found {classification_test} test design issues. "
                "These are issues with the generated tests themselves. "
                "Review test design patterns and improve API usage."
            )

        if code_defects > 0:
            suggestions.append(
                f"Found {code_defects} code defects. "
                "These are actual bugs in the source code that tests discovered. "
                "Review and fix these defects to improve code quality."
            )

        if environment_issues > 0:
            suggestions.append(
                f"Found {environment_issues} environment issues. "
                "These may be due to missing dependencies, configuration problems, "
                "or test environment setup issues."
            )

        test_design_rate = classification_test / total_failures if total_failures > 0 else 0
        if test_design_rate > 0.5:
            suggestions.append(
                f"Test design issue rate is {test_design_rate:.1%}. "
                "This suggests TrinityCode's test generation needs improvement. "
                "Focus on enhancing API signature understanding, import checking, "
                "and type annotation handling."
            )

        # 覆盖率建议——coverage_report 低覆盖时给建议（不再被忽略）
        line_coverage = (coverage_report or {}).get("line_coverage", 100.0)
        try:
            line_coverage = float(line_coverage)
        except (TypeError, ValueError):
            line_coverage = 100.0
        if line_coverage < 80.0:
            suggestions.append(
                f"Coverage is {line_coverage:.1f}%. "
                "Consider adding more tests for uncovered code paths."
            )

        return suggestions

    async def generate_report(
        self,
        project_name: str,
        generation_result: GenerationResult,
        test_files: list[Path],
        coverage: CoverageReport | None = None,
        quality_issues: list[CodeQualityIssue] | None = None,
        structure_info: CodeStructureInfo | None = None,
        failure_analyses: list[dict[str, Any]] | None = None,
    ) -> TestReport:
        """Generate a complete test report.

        Args:
            project_name: Name of the project
            generation_result: Result of test generation
            test_files: List of generated test files
            coverage: Coverage report
            quality_issues: List of quality issues
            structure_info: Code structure information
            failure_analyses: List of failure analysis results

        Returns:
            Complete TestReport
        """
        test_suites = await self._build_test_suites(
            test_files,
            generation_result,
        )

        coverage_report = self._build_coverage_report(
            coverage,
            generation_result,
        )

        code_quality = quality_issues or []

        code_structure = structure_info or CodeStructureInfo(
            total_files=0,
            total_functions=0,
            total_classes=0,
            total_lines=0,
            average_complexity=0.0,
            high_complexity_functions=[],
            dependency_graph={},
        )

        failure_analysis_report = await self._analyze_failures(failure_analyses)
        classification = await self._classify_failures(failure_analyses or [], test_files)

        actionable_suggestions = await self._generate_actionable_suggestions(
            failure_analysis_report,
            classification,
            coverage_report,
        )

        suggestions = await self._generate_suggestions(
            coverage_report,
            code_quality,
            code_structure,
            generation_result,
        )

        suggestions.extend(actionable_suggestions)

        summary = self._build_summary(
            test_suites,
            coverage_report,
            code_quality,
        )

        summary["failure_analysis"] = failure_analysis_report
        summary["failure_classification"] = classification

        return TestReport(
            project_name=project_name,
            generated_at=datetime.now().isoformat(),
            summary=summary,
            test_suites=test_suites,
            coverage_report=coverage_report,
            code_quality_analysis=code_quality,
            code_structure=code_structure,
            improvement_suggestions=suggestions,
            reasoning_chain_summary={
                "total_tests": generation_result.total_tests_generated,
                "coverage_improvement": generation_result.coverage_improvement,
                "success_rate": generation_result.success_rate,
                "failure_analysis": failure_analysis_report,
                "failure_classification": classification,
            },
        )

    async def _build_test_suites(
        self,
        test_files: list[Path],
        generation_result: GenerationResult,
    ) -> list[TestSuiteReport]:
        """Build test suite reports.

        Args:
            test_files: List of test file paths
            generation_result: Generation result

        Returns:
            List of TestSuiteReport objects
        """
        suites: list[TestSuiteReport] = []

        for test_file in test_files:
            if not test_file.exists():
                # 不静默丢——缺失文件也给条目（test_count=0，如实反映"未生成"）
                suites.append(
                    TestSuiteReport(
                        test_file=test_file.name,
                        test_count=0,
                        passed=0,
                        failed=0,
                        errors=0,
                        coverage_percent=0.0,
                        quality_score=0.8,
                    )
                )
                continue

            content = test_file.read_text(encoding="utf-8", errors="ignore")
            # 只数真正的测试函数（def test_ 开头——排除注释/字符串里的）
            import ast as _ast
            try:
                tree = _ast.parse(content)
                test_count = sum(
                    1 for n in _ast.walk(tree)
                    if isinstance(n, (_ast.FunctionDef, _ast.AsyncFunctionDef))
                    and n.name.startswith("test_")
                )
            except SyntaxError:
                # 语法错误的文件退回行首匹配（注释/字符串里的 def test_ 不计）
                import re as _re

                test_count = len(_re.findall(r"^\s*def test_", content, _re.MULTILINE))

            # 不编造 pass/fail——无真实执行数据时全 0（调用方拿到真实结果后覆盖）
            suite = TestSuiteReport(
                test_file=test_file.name,
                test_count=test_count,
                passed=0,
                failed=0,
                errors=0,
                coverage_percent=0.0,
                quality_score=0.8,
            )
            suites.append(suite)

        return suites

    def _build_coverage_report(
        self,
        coverage: CoverageReport | None,
        generation_result: GenerationResult,
    ) -> dict[str, Any]:
        """Build coverage report section.

        Args:
            coverage: Coverage report
            generation_result: Generation result

        Returns:
            Dictionary with coverage data
        """
        if coverage is not None:
            # tests_run 必须等于 passed+failed+skipped（结果一致性）
            tests_run = coverage.tests_passed + coverage.tests_failed + coverage.tests_skipped
            return {
                "line_coverage": coverage.line_coverage,
                "branch_coverage": coverage.branch_coverage,
                "overall_coverage": coverage.overall_coverage,
                "total_lines": coverage.total_lines,
                "covered_lines": coverage.covered_lines,
                "total_branches": coverage.total_branches,
                "covered_branches": coverage.covered_branches,
                "tests_run": tests_run,
                "tests_passed": coverage.tests_passed,
                "tests_failed": coverage.tests_failed,
                "tests_skipped": coverage.tests_skipped,
                "success_rate": coverage.success_rate,
            }
        else:
            # coverage=None——从 generation_result 取，tests_run 一致性
            tests_run = generation_result.total_tests_passed + generation_result.total_tests_failed
            return {
                # 行级数据不存在——行数未知（0）时不得声称非零行覆盖率（比例自洽）
                "line_coverage": 0.0,
                "branch_coverage": 0.0,
                "overall_coverage": generation_result.final_coverage,
                "total_lines": 0,
                "covered_lines": 0,
                "total_branches": 0,
                "covered_branches": 0,
                "tests_run": tests_run,
                "tests_passed": generation_result.total_tests_passed,
                "tests_failed": generation_result.total_tests_failed,
                "tests_skipped": 0,
                "success_rate": generation_result.success_rate,
            }

    async def _generate_suggestions(
        self,
        coverage_report: dict[str, Any],
        quality_issues: list[CodeQualityIssue],
        code_structure: CodeStructureInfo,
        generation_result: GenerationResult,
    ) -> list[str]:
        """Generate improvement suggestions.

        Args:
            coverage_report: Coverage report data
            quality_issues: List of quality issues
            code_structure: Code structure information
            generation_result: Generation result

        Returns:
            List of improvement suggestions
        """
        suggestions: list[str] = []

        # None 容错——各输入独立判空（不崩）
        coverage_report = coverage_report or {}
        quality_issues = quality_issues or []
        code_structure = code_structure or _EMPTY_STRUCTURE
        generation_result = generation_result or _EMPTY_RESULT

        # Coverage suggestions——80-90% 区间也给建议（不误导 "Excellent" 回退）
        line_coverage = coverage_report.get("line_coverage", 0.0)
        try:
            line_coverage = float(line_coverage)
        except (TypeError, ValueError):
            line_coverage = 0.0
        if line_coverage < 80.0:
            suggestions.append(
                f"Coverage is {line_coverage:.1f}%. "
                "Consider adding more tests for uncovered code paths."
            )
        elif line_coverage < 90.0:
            suggestions.append(
                f"Coverage is {line_coverage:.1f}%. "
                "Good, but consider adding more tests for critical paths."
            )
        elif line_coverage >= 90.0:
            suggestions.append(
                f"Excellent coverage of {line_coverage:.1f}%! "
                "Consider adding edge case tests for critical paths."
            )

        # Quality issues suggestions
        critical_issues = [i for i in quality_issues if i.severity == "critical"]
        if critical_issues:
            suggestions.append(
                f"Found {len(critical_issues)} critical quality issues. "
                "Address these before deployment."
            )

        high_issues = [i for i in quality_issues if i.severity == "high"]
        if high_issues:
            suggestions.append(
                f"Found {len(high_issues)} high-priority quality issues. "
                "Review and fix these issues."
            )

        # Complexity suggestions
        high_complexity = getattr(code_structure, "high_complexity_functions", [])
        if high_complexity:
            suggestions.append(
                f"Found {len(high_complexity)} high-complexity functions. "
                "Consider refactoring to improve maintainability."
            )

        avg_cx = getattr(code_structure, "average_complexity", 0.0)
        try:
            avg_cx = float(avg_cx)
        except (TypeError, ValueError):
            avg_cx = 0.0
        if avg_cx > 10.0:
            suggestions.append(
                f"Average complexity is {avg_cx:.1f}. "
                "Consider breaking down complex functions."
            )

        # Generation result suggestions
        coverage_improvement = getattr(generation_result, "coverage_improvement", 0.0)
        try:
            coverage_improvement = float(coverage_improvement)
        except (TypeError, ValueError):
            coverage_improvement = 0.0
        if coverage_improvement < 5.0:
            suggestions.append(
                "Coverage improvement is minimal. "
                "Consider adjusting test generation strategy or focusing on high-priority segments."
            )

        success_rate = getattr(generation_result, "success_rate", 100.0)
        try:
            success_rate = float(success_rate)
        except (TypeError, ValueError):
            success_rate = 100.0
        if success_rate < 80.0:
            suggestions.append(
                f"Test success rate is {generation_result.success_rate:.1f}%. "
                "Review failed tests and improve test quality."
            )

        # Errors and warnings
        if generation_result.errors:
            suggestions.append(
                f"Found {len(generation_result.errors)} errors during generation. "
                "Review error logs for details."
            )

        if generation_result.warnings:
            suggestions.append(
                f"Found {len(generation_result.warnings)} warnings. "
                "Review warnings for potential improvements."
            )

        if not suggestions:
            suggestions.append(
                "Excellent work! Code quality and coverage look good. "
                "Continue maintaining test coverage and consider adding edge case tests."
            )

        return suggestions

    def _build_summary(
        self,
        test_suites: list[TestSuiteReport],
        coverage_report: dict[str, Any],
        quality_issues: list[CodeQualityIssue],
    ) -> dict[str, Any]:
        """Build overall summary.

        Args:
            test_suites: List of test suite reports
            coverage_report: Coverage report data
            quality_issues: List of quality issues

        Returns:
            Dictionary with summary data
        """
        total_tests = sum(s.test_count for s in test_suites)
        total_passed = sum(s.passed for s in test_suites)
        total_failed = sum(s.failed for s in test_suites)
        total_errors = sum(s.errors for s in test_suites)  # errors 字段汇总

        critical_count = len([i for i in quality_issues if i.severity == "critical"])
        high_count = len([i for i in quality_issues if i.severity == "high"])

        line_coverage = coverage_report.get("line_coverage", 0.0)

        # Determine overall status——测试全失败必须是 fail（不管覆盖率多高）
        if total_failed > 0 and total_passed == 0:
            overall_status = "fail"
        elif line_coverage < 60.0 or critical_count > 0:
            overall_status = "fail"
        elif line_coverage < 80.0 or high_count > 0:
            overall_status = "warning"
        else:
            overall_status = "pass"

        return {
            "overall_status": overall_status,
            "total_test_files": len(test_suites),
            "total_tests": total_tests,
            "tests_passed": total_passed,
            "tests_failed": total_failed,
            "tests_errors": total_errors,  # errors 汇总
            "total_errors": total_errors,  # 兼容别名
            "tests_skipped": coverage_report.get("tests_skipped", 0),  # 从 coverage 取
            "line_coverage": line_coverage,
            "branch_coverage": coverage_report.get("branch_coverage", 0.0),
            "critical_issues": critical_count,
            "high_issues": high_count,
            "total_issues": len(quality_issues),
        }

    async def save_report(
        self,
        report: TestReport,
        output_path: Path,
        format: str = "json",
    ) -> Path:
        """Save report to file.

        Args:
            report: The report to save
            output_path: Directory to save in
            format: Output format ('json' or 'html')

        Returns:
            Path to saved file
        """
        if report is None:
            raise ValueError("report 不能为 None")

        fmt = format.lower()  # 大小写不敏感——"JSON" 与 "json" 等价
        if fmt not in ("json", "html", "markdown"):
            raise ValueError(f"Unsupported format: {format}")  # 格式校验在副作用前

        output_path.mkdir(parents=True, exist_ok=True)

        if fmt == "json":
            file_path = output_path / "test_report.json"
            with open(file_path, "w", encoding="utf-8") as f:
                json.dump(report.to_dict(), f, ensure_ascii=False, indent=2)
            return file_path

        elif fmt == "html":
            file_path = output_path / "test_report.html"
            html_content = await self._generate_html_report(report)
            file_path.write_text(html_content, encoding="utf-8")
            return file_path

        elif fmt == "markdown":
            file_path = output_path / "test_report.md"
            markdown_content = await self._generate_markdown_report(report)
            file_path.write_text(markdown_content, encoding="utf-8")
            return file_path

    async def _generate_html_report(self, report: TestReport) -> str:
        """Generate HTML report.

        Args:
            report: Test report

        Returns:
            HTML content
        """
        status_color = {
            "pass": "#28a745",
            "warning": "#ffc107",
            "fail": "#dc3545",
        }

        # summary/coverage_report None 容错（不崩溃，渲染默认灰色徽章）
        summary = report.summary or {}
        coverage_report = report.coverage_report or {}
        reasoning_chain = report.reasoning_chain_summary or {}
        status = summary.get("overall_status", "unknown")
        color = status_color.get(status, "#6c757d")

        html = f'''<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>TrinityCode Report - {report.project_name}</title>
    <style>
        body {{
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
            max-width: 1200px;
            margin: 0 auto;
            padding: 20px;
            background: #f5f5f5;
        }}
        .header {{
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
            padding: 30px;
            border-radius: 10px;
            margin-bottom: 20px;
        }}
        .status-badge {{
            display: inline-block;
            padding: 8px 16px;
            border-radius: 20px;
            font-weight: bold;
            background: {color};
            color: white;
        }}
        .card {{
            background: white;
            border-radius: 10px;
            padding: 20px;
            margin-bottom: 20px;
            box-shadow: 0 2px 4px rgba(0,0,0,0.1);
        }}
        .metric {{
            display: inline-block;
            margin-right: 30px;
        }}
        .metric-value {{
            font-size: 2em;
            font-weight: bold;
            color: #333;
        }}
        .metric-label {{
            color: #666;
            font-size: 0.9em;
        }}
        .coverage-bar {{
            background: #e9ecef;
            border-radius: 10px;
            height: 20px;
            overflow: hidden;
        }}
        .coverage-fill {{
            background: linear-gradient(90deg, #28a745, #20c997);
            height: 100%;
            transition: width 0.5s ease;
        }}
        table {{
            width: 100%;
            border-collapse: collapse;
        }}
        th, td {{
            padding: 12px;
            text-align: left;
            border-bottom: 1px solid #eee;
        }}
        th {{
            background: #f8f9fa;
            font-weight: 600;
        }}
        .severity-critical {{ color: #dc3545; }}
        .severity-high {{ color: #fd7e14; }}
        .severity-medium {{ color: #ffc107; }}
        .severity-low {{ color: #28a745; }}
        .suggestion {{
            padding: 10px 15px;
            background: #f8f9fa;
            border-left: 4px solid #667eea;
            margin-bottom: 10px;
        }}
    </style>
</head>
<body>
    <div class="header">
        <h1>🧪 TrinityCode Report</h1>
        <p>Project: {report.project_name}</p>
        <p>Generated: {report.generated_at}</p>
        <span class="status-badge">{status.upper()}</span>
    </div>

    <div class="card">
        <h2>📊 Summary</h2>
        <div class="metric">
            <div class="metric-value">{summary.get('total_tests', 0)}</div>
            <div class="metric-label">Total Tests</div>
        </div>
        <div class="metric">
            <div class="metric-value" style="color: #28a745;">
                {summary.get('tests_passed', 0)}
            </div>
            <div class="metric-label">Passed</div>
        </div>
        <div class="metric">
            <div class="metric-value" style="color: #dc3545;">
                {summary.get('tests_failed', 0)}
            </div>
            <div class="metric-label">Failed</div>
        </div>
        <div class="metric">
            <div class="metric-value">
                {summary.get('line_coverage', 0):.1f}%
            </div>
            <div class="metric-label">Line Coverage</div>
        </div>
    </div>

    <div class="card">
        <h2>📈 Coverage</h2>
        <p>Line Coverage: {coverage_report.get('line_coverage', 0):.1f}%</p>
        <div class="coverage-bar">
            <div class="coverage-fill"
                 style="width: {coverage_report.get('line_coverage', 0):.1f}%">
            </div>
        </div>
        <p style="margin-top: 10px;">
            Branch Coverage: {coverage_report.get('branch_coverage', 0):.1f}%
        </p>
    </div>

    <div class="card">
        <h2>📁 Test Suites</h2>
        <table>
            <thead>
                <tr>
                    <th>File</th>
                    <th>Tests</th>
                    <th>Passed</th>
                    <th>Failed</th>
                    <th>Coverage</th>
                </tr>
            </thead>
            <tbody>
                {''.join(
                    f'<tr><td>{s.test_file}</td><td>{s.test_count}</td>'
                    f'<td>{s.passed}</td><td>{s.failed}</td>'
                    f'<td>{s.coverage_percent:.1f}%</td></tr>'
                    for s in report.test_suites
                )}
            </tbody>
        </table>
    </div>

    <div class="card">
        <h2>🔍 Code Quality Issues</h2>
        {''.join(
            f'<p class="severity-{i.severity}">[{i.severity.upper()}] '
            f'{i.location}: {i.description}</p>'
            for i in report.code_quality_analysis[:10]
        )}
    </div>

    <div class="card">
        <h2>💡 Improvement Suggestions</h2>
        {''.join(
            f'<div class="suggestion">{s}</div>'
            for s in report.improvement_suggestions
        )}
    </div>

    <div class="card">
        <h2>🧠 Reasoning Chain Summary</h2>
        <p>Total Tests: {reasoning_chain.get('total_tests', 0)}</p>
        <p>
            Coverage Improvement:
            {reasoning_chain.get('coverage_improvement', 0):.1f}%
        </p>
        <p>Success Rate: {reasoning_chain.get('success_rate', 0):.1f}%</p>
    </div>
</body>
</html>'''
        return html

    async def _generate_markdown_report(self, report: TestReport) -> str:
        """Generate Markdown report.

        Args:
            report: Test report

        Returns:
            Markdown content
        """
        status_emoji = {
            "pass": "✅",
            "warning": "⚠️",
            "fail": "❌",
        }

        # summary/coverage_report None 容错
        summary = report.summary or {}
        coverage_report = report.coverage_report or {}
        reasoning_chain = report.reasoning_chain_summary or {}
        status = summary.get("overall_status", "unknown")
        emoji = status_emoji.get(status, "❓")

        test_suites_table = "".join(
            f"| {s.test_file} | {s.test_count} | {s.passed} | "
            f"{s.failed} | {s.coverage_percent:.1f}% |\n"
            for s in report.test_suites
        )
        code_quality_issues = "".join(
            f"- **[{i.severity.upper()}]** {i.location}: {i.description}\n"
            for i in report.code_quality_analysis[:10]
        )
        improvement_suggestions = "".join(
            f"- {s}\n" for s in report.improvement_suggestions
        )

        md = f'''# TrinityCode Report

**Project:** {report.project_name}
**Generated:** {report.generated_at}
**Status:** {emoji} {status.upper()}

## 📊 Summary

- **Total Tests:** {summary.get('total_tests', 0)}
- **Passed:** {summary.get('tests_passed', 0)}
- **Failed:** {summary.get('tests_failed', 0)}
- **Line Coverage:** {summary.get('line_coverage', 0):.1f}%
- **Branch Coverage:** {summary.get('branch_coverage', 0):.1f}%

## 📈 Coverage

- **Line Coverage:** {coverage_report.get('line_coverage', 0):.1f}%
- **Branch Coverage:** {coverage_report.get('branch_coverage', 0):.1f}%
- **Overall Coverage:** {coverage_report.get('overall_coverage', 0):.1f}%
- **Tests Run:** {coverage_report.get('tests_run', 0)}
- **Success Rate:** {coverage_report.get('success_rate', 0):.1f}%

## 📁 Test Suites

| File | Tests | Passed | Failed | Coverage |
|-------|--------|---------|---------|----------|
{test_suites_table}

## 🔍 Code Quality Issues

{code_quality_issues}

## 💡 Improvement Suggestions

{improvement_suggestions}

## 🧠 Reasoning Chain Summary

- **Total Tests:** {reasoning_chain.get('total_tests', 0)}
- **Coverage Improvement:** {reasoning_chain.get('coverage_improvement', 0):.1f}%
- **Success Rate:** {reasoning_chain.get('success_rate', 0):.1f}%

---
*Generated by TrinityCode v3.2.0*
'''
        return md
