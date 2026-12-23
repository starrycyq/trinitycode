"""Complexity calculation rules for TrinityCode v3.2.0.

This module contains all complexity calculation logic.
All methods are designed to be pure functions with no side effects.
"""

from __future__ import annotations

import ast
import math
from typing import Any

from trinitycode.domain.models import (
    CodeSegment,
    ComplexityMetrics,
    Priority,
)


class ComplexityCalculator:
    """Calculator for various complexity metrics."""

    @staticmethod
    def calculate_cyclomatic_complexity(node: ast.AST) -> int:
        """Calculate cyclomatic complexity.

        Cyclomatic complexity = 1 + number of decision points.
        Decision points include: if, while, for, except, and, or.

        Args:
            node: AST node to analyze

        Returns:
            Cyclomatic complexity score
        """
        complexity = 1

        for child in ast.walk(node):
            if isinstance(child, ast.If | ast.While | ast.For | ast.AsyncFor):
                complexity += 1
            elif isinstance(child, ast.BoolOp):
                complexity += len(child.values) - 1
            elif isinstance(child, ast.Try):
                complexity += len(child.handlers)

        return complexity

    @staticmethod
    def calculate_cognitive_complexity(node: ast.AST) -> int:
        """Calculate cognitive complexity.

        Cognitive complexity measures how difficult it is to understand
        the code by counting nesting and decision points.

        Args:
            node: AST node to analyze

        Returns:
            Cognitive complexity score
        """
        complexity = 0

        def _dispatch(child: ast.AST, depth: int) -> None:
            """对单个 AST 节点计分并递归（作为 child 被父看到时才计分）。"""
            nonlocal complexity
            if isinstance(child, ast.If | ast.While | ast.For | ast.AsyncFor):
                complexity += 1 + depth
                if isinstance(child, ast.If):
                    # test 与 body 深入一层（嵌套条件吃嵌套惩罚）
                    _dispatch(child.test, depth + 1)
                    for stmt in child.body:
                        _dispatch(stmt, depth + 1)
                    if child.orelse:
                        if isinstance(child.orelse[0], ast.If):
                            # elif 链：不加深——elif 只 +1，无嵌套惩罚
                            for stmt in child.orelse:
                                _dispatch(stmt, depth)
                        else:
                            # else 分支 +1
                            complexity += 1
                            for stmt in child.orelse:
                                _dispatch(stmt, depth + 1)
                else:
                    _visit(child, depth + 1)  # while/for 整体深入
            elif isinstance(child, ast.ExceptHandler):
                complexity += 1 + depth
                _visit(child, depth + 1)  # except 体内部的控制结构吃嵌套惩罚
            elif isinstance(child, ast.BoolOp):
                complexity += (len(child.values) - 1) * (1 + depth)
                _visit(child, depth + 1)
            elif isinstance(child, ast.IfExp):
                complexity += 1 + depth
                _visit(child, depth + 1)
            elif isinstance(child, ast.comprehension):
                # 推导式的 if 过滤计分
                for _if in child.ifs:
                    complexity += 1 + depth
                _visit(child, depth)
            else:
                _visit(child, depth)

        def _visit(n: ast.AST, depth: int) -> None:
            """Recursively visit AST nodes and accumulate cognitive complexity.

            Args:
                n: Current AST node being visited
                depth: Current nesting depth (increases for nested control structures)
            """
            for child in ast.iter_child_nodes(n):
                _dispatch(child, depth)

        _visit(node, 0)
        return complexity

    @staticmethod
    def calculate_halstead_metrics(node: ast.AST) -> tuple[float, float, float]:
        """Calculate Halstead complexity metrics.

        Halstead metrics measure program complexity based on operators and operands.

        Args:
            node: AST node to analyze

        Returns:
            Tuple of (volume, difficulty, effort)
        """
        operators: set[str] = set()
        operands: set[str] = set()
        operator_count = 0
        operand_count = 0

        for child in ast.walk(node):
            if isinstance(child, ast.BinOp):
                op_type = type(child.op).__name__
                operators.add(op_type)
                operator_count += 1
            elif isinstance(child, ast.UnaryOp):
                op_type = type(child.op).__name__
                operators.add(op_type)
                operator_count += 1
            elif isinstance(child, ast.Compare):
                for op in child.ops:
                    op_type = type(op).__name__
                    operators.add(op_type)
                    operator_count += 1
            elif isinstance(child, ast.BoolOp):
                op_type = type(child.op).__name__
                operators.add(op_type)
                operator_count += len(child.values) - 1
            elif isinstance(child, ast.Name):
                operands.add(child.id)
                operand_count += 1
            elif isinstance(child, ast.Constant):
                operands.add(str(child.value))
                operand_count += 1

        n1 = len(operators)
        n2 = len(operands)
        N1 = operator_count
        N2 = operand_count

        if n1 == 0 or n2 == 0:
            return 0.0, 0.0, 0.0

        program_length = N1 + N2
        vocabulary = n1 + n2
        volume = program_length * math.log2(vocabulary) if vocabulary > 0 else 0.0
        difficulty = (n1 / 2) * (N2 / n2) if n2 > 0 else 0.0
        effort = difficulty * volume

        return volume, difficulty, effort

    @staticmethod
    def calculate_maintainability_index(
        cyclomatic: int, lines_of_code: int, halstead_volume: float, comment_ratio: float = 0.0
    ) -> float:
        """Calculate maintainability index.

        Maintainability index is a software metric that measures
        how maintainable a piece of code is.

        Args:
            cyclomatic: Cyclomatic complexity
            lines_of_code: Lines of code
            halstead_volume: Halstead volume
            comment_ratio: Ratio of comments to code

        Returns:
            Maintainability index (0-100)
        """
        if lines_of_code == 0:
            return 100.0

        halstead_log = math.log(max(1.0, halstead_volume))
        loc_log = math.log(max(1, lines_of_code))

        mi = 171.0 - 5.2 * halstead_log - 0.23 * cyclomatic - 16.2 * loc_log
        mi = mi * 100.0 / 171.0

        comment_ratio_clamped = max(0.0, min(1.0, comment_ratio))
        mi = mi + 50.0 * math.sin(math.sqrt(2.4 * comment_ratio_clamped))

        return max(0.0, min(100.0, mi))

    @staticmethod
    def calculate_lines_of_code(source_code: str) -> int:
        """Calculate lines of code.

        Args:
            source_code: Source code string

        Returns:
            Number of lines of code

        Raises:
            TypeError: If source_code is not a string
        """
        if not isinstance(source_code, str):
            raise TypeError(f"source_code must be str, got {type(source_code).__name__}")
        if not source_code:
            return 0

        lines = source_code.split("\n")
        code_lines = [line for line in lines if line.strip() and not line.strip().startswith("#")]
        return len(code_lines)

    @staticmethod
    def calculate_comment_ratio(source_code: str) -> float:
        """Calculate comment ratio.

        Args:
            source_code: Source code string

        Returns:
            Ratio of comments to code (0-1)

        Raises:
            TypeError: If source_code is not a string
        """
        if not isinstance(source_code, str):
            raise TypeError(f"source_code must be str, got {type(source_code).__name__}")
        if not source_code:
            return 0.0

        lines = source_code.split("\n")
        # 分母 = 代码行（非注释非空行）——纯注释返回 0.0（无代码可比）
        code_lines = len([line for line in lines
                          if line.strip() and not line.strip().startswith("#")])
        comment_lines = len([line for line in lines if line.strip().startswith("#")])

        if code_lines == 0:
            return 0.0

        return comment_lines / code_lines

    @staticmethod
    def calculate_parameter_count(node: ast.AST) -> int:
        """Calculate parameter count.

        Args:
            node: AST node to analyze

        Returns:
            Number of parameters
        """
        param_count = 0
        for child in ast.walk(node):
            if isinstance(child, ast.FunctionDef | ast.AsyncFunctionDef):
                a = child.args
                param_count += (
                    len(a.posonlyargs) + len(a.args) + len(a.kwonlyargs)
                    + (1 if a.vararg else 0) + (1 if a.kwarg else 0)
                )
                # Don't count 'self' parameter for methods
                if a.args and a.args[0].arg == "self":
                    param_count -= 1
        return param_count

    @staticmethod
    def analyze_control_flow(node: ast.AST) -> float:
        """Analyze control flow structures.

        Args:
            node: AST node to analyze

        Returns:
            Control flow complexity score
        """
        control_flow_count = 0

        for child in ast.walk(node):
            if isinstance(child, ast.If | ast.While | ast.For | ast.AsyncFor | ast.ExceptHandler):
                control_flow_count += 1
            elif isinstance(child, ast.BoolOp):
                control_flow_count += len(child.values) - 1
            # ast.Try 不另计——handlers 已被 ExceptHandler 计入（避免双计）

        return float(control_flow_count)

    @staticmethod
    def calculate_all_metrics(segment: CodeSegment) -> ComplexityMetrics:
        """Calculate all complexity metrics for a segment.

        Args:
            segment: Code segment to analyze

        Returns:
            ComplexityMetrics object with all calculated metrics
        """
        # Calculate cyclomatic complexity
        cyclomatic = segment.cyclomatic_complexity

        # Calculate cognitive complexity
        cognitive = ComplexityCalculator.calculate_cognitive_complexity(segment.node)

        # Calculate Halstead metrics
        (
            halstead_volume,
            halstead_difficulty,
            halstead_effort,
        ) = ComplexityCalculator.calculate_halstead_metrics(segment.node)

        # Calculate lines of code
        lines_of_code = ComplexityCalculator.calculate_lines_of_code(segment.source_code)

        # Calculate comment ratio
        comment_ratio = ComplexityCalculator.calculate_comment_ratio(segment.source_code)

        # Calculate maintainability index
        maintainability_index = ComplexityCalculator.calculate_maintainability_index(
            cyclomatic, lines_of_code, halstead_volume, comment_ratio
        )

        return ComplexityMetrics(
            cyclomatic=cyclomatic,
            cognitive=cognitive,
            halstead_volume=halstead_volume,
            halstead_difficulty=halstead_difficulty,
            halstead_effort=halstead_effort,
            maintainability_index=maintainability_index,
            lines_of_code=lines_of_code,
            comment_ratio=comment_ratio,
        )


class PriorityCalculator:
    """Calculator for testing priority based on complexity metrics."""

    @staticmethod
    def determine_priority(metrics: ComplexityMetrics) -> Priority:
        """Determine testing priority based on complexity metrics.

        Args:
            metrics: Complexity metrics

        Returns:
            Priority level
        """
        score = metrics.combined_score

        if score >= 15.0:
            return Priority.HIGH
        elif score >= 8.0:
            return Priority.MEDIUM
        else:
            return Priority.LOW

    @staticmethod
    def recommend_test_types(metrics: ComplexityMetrics) -> list[str]:
        """Recommend test types based on complexity metrics.

        Args:
            metrics: Complexity metrics

        Returns:
            List of recommended test types
        """
        recommendations = []

        # High cyclomatic complexity suggests need for path coverage tests
        if metrics.cyclomatic >= 3:
            recommendations.append("path_coverage")

        # High cognitive complexity suggests need for unit tests
        if metrics.cognitive >= 5:
            recommendations.append("unit_tests")

        # High Halstead difficulty suggests need for integration tests
        if metrics.halstead_difficulty >= 10.0:
            recommendations.append("integration_tests")

        # Low maintainability index suggests need for refactoring tests
        if metrics.maintainability_index < 50.0:
            recommendations.append("refactoring_tests")

        # Always recommend basic functionality tests
        recommendations.append("functionality")

        return recommendations


class ComplexityAnalyzer:
    """Analyzer for code complexity."""

    def __init__(self, runtime_service=None) -> None:
        self.calculator = ComplexityCalculator()
        self.priority_calculator = PriorityCalculator()
        self.runtime_service = runtime_service

    async def analyze_segment(self, segment: CodeSegment) -> ComplexityMetrics:
        """Analyze a code segment and return complexity metrics.

        Args:
            segment: Code segment to analyze

        Returns:
            ComplexityMetrics object with priority set
        """
        metrics = self.calculator.calculate_all_metrics(segment)
        metrics.priority = self.priority_calculator.determine_priority(metrics)

        if self.runtime_service:
            await self.runtime_service.record(
                stage="complexity_analysis",
                node_type="complexity_analyzer",
                data={
                    "function_name": segment.name,
                    "class_name": segment.class_name,
                    "cyclomatic_complexity": metrics.cyclomatic,
                    "cognitive_complexity": metrics.cognitive,
                    "lines_of_code": metrics.lines_of_code,
                    "maintainability_index": metrics.maintainability_index,
                    "priority": metrics.priority.value,
                },
                function_name=segment.name,
            )

        return metrics

    async def analyze_segments(self, segments: list[CodeSegment]) -> dict[str, Any]:
        """Analyze multiple code segments.

        Args:
            segments: List of code segments to analyze

        Returns:
            Dictionary with complexity analysis results for all segments
        """
        if not segments:
            return {
                "complexity_analysis": [],
                "summary": {
                    "total_segments": 0,
                    "average_complexity": 0.0,
                    "high_complexity_segments": [],
                },
            }

        complexity_analysis = []
        for segment in segments:
            metrics = await self.analyze_segment(segment)
            complexity_analysis.append(
                {
                    "segment_name": segment.name,
                    "file_path": str(segment.file),
                    "complexity_metrics": metrics.to_dict(),
                    "testing_priority": metrics.priority.value,
                }
            )

        total_segments = len(complexity_analysis)
        average_complexity = (
            sum(item["complexity_metrics"]["combined_score"] for item in complexity_analysis)
            / total_segments
            if total_segments > 0
            else 0.0
        )
        high_complexity_segments = [
            item for item in complexity_analysis if item["testing_priority"] == Priority.HIGH.value
        ]

        return {
            "complexity_analysis": complexity_analysis,
            "summary": {
                "total_segments": total_segments,
                "average_complexity": average_complexity,
                "high_complexity_segments": high_complexity_segments,
            },
        }
