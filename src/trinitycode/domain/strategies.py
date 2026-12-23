"""Test strategy selection for TrinityCode v3.2.0.

This module contains all strategy selection logic.
Strategies are selected based on complexity metrics and code characteristics.
"""

from __future__ import annotations

import ast
import re

from trinitycode.domain.models import (
    CodeSegment,
    ComplexityMetrics,
    Priority,
    StrategyType,
    TestStrategy,
)


class StrategySelector:
    """Selector for test generation strategies."""

    def __init__(self, runtime_service=None) -> None:
        self.runtime_service = runtime_service

    async def select_strategy(
        self,
        segment: CodeSegment,
        metrics: ComplexityMetrics,
        test_types: list[str],
        priority: Priority,
    ) -> TestStrategy:
        """Select optimal test generation strategy for a segment.

        Args:
            segment: Code segment to generate tests for
            metrics: Complexity metrics for the segment
            test_types: Recommended test types
            priority: Testing priority

        Returns:
            TestStrategy object with selected strategy
        """
        # Determine strategy type
        strategy_type = await self._determine_strategy_type(metrics, priority, test_types, segment)

        # Determine priority
        strategy_priority = priority

        # Calculate confidence
        confidence = await self._calculate_confidence(metrics, priority, test_types, segment)

        # Determine strategy details
        details = await self._determine_strategy_details(
            strategy_type, metrics, test_types, segment
        )

        strategy = TestStrategy(
            strategy_type=strategy_type,
            priority=strategy_priority,
            confidence=confidence,
            include_boundary_tests=details.get("include_boundary_tests", False),
            include_property_based=details.get("include_property_based", False),
            include_mutation_testing=details.get("include_mutation_testing", False),
            max_test_cases=details.get("max_test_cases", 10),
            temperature=details.get("temperature", 0.2),
        )

        if self.runtime_service:
            await self.runtime_service.record(
                stage="strategy_selection",
                node_type="strategy_selector",
                data={
                    "function_name": segment.name,
                    "class_name": segment.class_name,
                    "strategy_type": strategy_type.value,
                    "test_types": test_types,
                    "priority": priority.value,
                    "confidence": confidence,
                    "include_boundary_tests": strategy.include_boundary_tests,
                    "include_property_based": strategy.include_property_based,
                    "include_mutation_testing": strategy.include_mutation_testing,
                    "max_test_cases": strategy.max_test_cases,
                    "temperature": strategy.temperature,
                },
                function_name=segment.name,
            )

        return strategy

    async def _determine_strategy_type(
        self,
        metrics: ComplexityMetrics,
        priority: Priority,
        test_types: list[str],
        segment: CodeSegment,
    ) -> StrategyType:
        """Determine the best strategy type.

        Args:
            metrics: Complexity metrics
            priority: Testing priority
            test_types: Recommended test types
            segment: Code segment

        Returns:
            StrategyType enum value
        """
        # Check if it's a simple accessor
        if self._is_simple_accessor(segment.name, segment.source_code):
            return StrategyType.BASIC

        # High priority or high complexity -> comprehensive
        if priority == Priority.HIGH or metrics.combined_score >= 15.0:
            return StrategyType.COMPREHENSIVE

        # Medium priority or medium complexity -> structured
        if priority == Priority.MEDIUM or metrics.combined_score >= 8.0:
            return StrategyType.STRUCTURED

        # Low complexity -> basic
        return StrategyType.BASIC

    async def _calculate_confidence(
        self,
        metrics: ComplexityMetrics,
        priority: Priority,
        test_types: list[str],
        segment: CodeSegment,
    ) -> float:
        """Calculate confidence in the selected strategy.

        Args:
            metrics: Complexity metrics
            priority: Testing priority
            test_types: Recommended test types
            segment: Code segment

        Returns:
            Confidence score (0-1)
        """
        confidence = 0.85

        # Adjust based on priority
        if priority == Priority.HIGH:
            confidence = 0.95
        elif priority == Priority.MEDIUM:
            confidence = 0.90

        # Adjust based on complexity
        if metrics.combined_score >= 15.0:
            confidence = min(1.0, confidence + 0.05)
        elif metrics.combined_score >= 8.0:
            confidence = min(1.0, confidence + 0.02)

        # Adjust based on code characteristics
        source_code = segment.source_code.lower() if segment.source_code else ""

        # If it has side effects, reduce confidence slightly
        if self._has_side_effects(source_code):
            confidence = max(0.7, confidence - 0.1)

        # If it has exception handling, increase confidence
        if self._has_exception_handling(source_code):
            confidence = min(1.0, confidence + 0.05)

        # If it's a simple accessor, increase confidence
        if self._is_simple_accessor(segment.name, source_code):
            confidence = 0.95

        return confidence

    async def _determine_strategy_details(
        self,
        strategy_type: StrategyType,
        metrics: ComplexityMetrics,
        test_types: list[str],
        segment: CodeSegment,
    ) -> dict[str, Any]:
        """Determine strategy-specific details.

        Args:
            strategy_type: Selected strategy type
            metrics: Complexity metrics
            test_types: Recommended test types
            segment: Code segment

        Returns:
            Dictionary with strategy details
        """
        details = {}

        if strategy_type == StrategyType.COMPREHENSIVE:
            details = {
                "include_boundary_tests": True,
                "include_property_based": True,
                "include_mutation_testing": True,
                "max_test_cases": 15,
                "temperature": 0.4,
            }
        elif strategy_type == StrategyType.STRUCTURED:
            details = {
                "include_boundary_tests": True,
                "include_property_based": False,
                "include_mutation_testing": False,
                "max_test_cases": 10,
                "temperature": 0.3,
            }
        else:  # BASIC
            details = {
                "include_boundary_tests": False,
                "include_property_based": False,
                "include_mutation_testing": False,
                "max_test_cases": 5,
                "temperature": 0.2,
            }

        # Adjust based on test types
        if "path_coverage" in test_types:
            details["include_boundary_tests"] = True

        if "property_based" in test_types:
            details["include_property_based"] = True

        # Adjust based on complexity
        if metrics.cyclomatic >= 5:
            details["max_test_cases"] = min(20, details["max_test_cases"] + 5)

        return details

    def _is_simple_accessor(self, func_name: str, source_code: str) -> bool:
        """Check if function is a simple getter/setter.

        AST 判定——函数体只能由 Return/Assign 组成；
        含 If/Raise/For/While 等控制逻辑（含比较算子包装的 "="）即非简单。

        Args:
            func_name: Function name
            source_code: Function source code

        Returns:
            True if function is a simple accessor
        """
        is_getter = func_name.startswith(("get_", "is_", "has_", "can_", "should_"))
        is_setter = func_name.startswith("set_")

        if not (is_getter or is_setter):
            return False

        if not source_code:
            return False
        try:
            tree = ast.parse(source_code)
        except (SyntaxError, ValueError):
            return False

        funcs = [
            n
            for n in ast.walk(tree)
            if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef)
        ]
        # 找同名函数——不检查 funcs[0]（源码含多个函数时检查错对象）
        target = next((f for f in funcs if f.name == func_name), None)
        if target is None:
            return False

        for stmt in target.body:
            # 只允许裸 return / 单一赋值——验证逻辑（if/raise）不是简单访问器
            if not isinstance(stmt, ast.Return | ast.Assign | ast.AnnAssign):
                return False
            # return 含比较算子（== 等）——不是简单访问器
            if isinstance(stmt, ast.Return) and isinstance(stmt.value, ast.Compare):
                return False
        return True

    def _has_side_effects(self, source_code: str) -> bool:
        """Check if code has side effects.

        词边界匹配（rewrite 不误中 write），大小写不敏感，None 容错。

        Args:
            source_code: Source code to check

        Returns:
            True if code has side effects
        """
        if not source_code or not isinstance(source_code, str):
            return False

        pattern = re.compile(
            r"\b(open|print|write|save|delete|create|update|insert|execute|commit)\w*\("
            r"|\brequests\."
            r"|\bdel\b",
            re.IGNORECASE,
        )
        return bool(pattern.search(source_code))

    def _has_exception_handling(self, source_code: str) -> bool:
        """Check if code has exception handling.

        AST 判定——注释/字符串字面量中的 "try:" 文本不误判，None 容错。

        Args:
            source_code: Source code to check

        Returns:
            True if code has exception handling
        """
        if not source_code or not isinstance(source_code, str):
            return False
        try:
            tree = ast.parse(source_code)
        except (SyntaxError, ValueError):
            return False
        try_star = getattr(ast, "TryStar", None)
        return any(
            isinstance(node, ast.Try) or (try_star is not None and isinstance(node, try_star))
            for node in ast.walk(tree)
        )


class StrategyAnalyzer:
    """Analyzer for test strategies."""

    def __init__(self) -> None:
        self.selector = StrategySelector()

    async def analyze_segment(
        self,
        segment: CodeSegment,
        metrics: ComplexityMetrics,
        test_types: list[str],
        priority: Priority,
    ) -> dict[str, Any]:
        """Analyze a code segment and select test strategy.

        Args:
            segment: Code segment to analyze
            metrics: Complexity metrics
            test_types: Recommended test types
            priority: Testing priority

        Returns:
            Dictionary with strategy analysis results
        """
        # Select strategy
        strategy = await self.selector.select_strategy(segment, metrics, test_types, priority)

        strategy_details = {
            "strategy_type": strategy.strategy_type.value,
            "priority": strategy.priority.value,
            "include_boundary_tests": strategy.include_boundary_tests,
            "include_property_based": strategy.include_property_based,
            "include_mutation_testing": strategy.include_mutation_testing,
            "max_test_cases": strategy.max_test_cases,
            "temperature": strategy.temperature,
        }

        to_dict = getattr(strategy, "to_dict", None)
        selected_strategy = to_dict() if callable(to_dict) else dict(strategy_details)

        return {
            "segment_name": segment.name,
            "file_path": str(segment.file),
            "selected_strategy": selected_strategy,
            "strategy_confidence": strategy.confidence,
            "strategy_details": strategy_details,
        }

    async def analyze_segments(
        self,
        segments: list[CodeSegment],
        metrics_list: list[ComplexityMetrics],
        test_types_list: list[list[str]],
        priorities: list[Priority],
    ) -> dict[str, Any]:
        """Analyze multiple code segments and select strategies.

        Args:
            segments: List of code segments
            metrics_list: List of complexity metrics
            test_types_list: List of recommended test types
            priorities: List of testing priorities

        Returns:
            Dictionary with strategy analysis results for all segments
        """
        if not segments:
            return {
                "strategy_selections": [],
                "summary": {
                    "total_segments": 0,
                    "strategy_distribution": {},
                    "high_priority_segments": [],
                },
            }

        # Analyze all segments
        strategy_selections = []
        for i, segment in enumerate(segments):
            analysis = await self.analyze_segment(
                segment, metrics_list[i], test_types_list[i], priorities[i]
            )
            strategy_selections.append(analysis)

        # Calculate summary
        total_segments = len(strategy_selections)
        strategy_distribution = self._get_strategy_distribution(strategy_selections)
        high_priority_segments = [
            item
            for item in strategy_selections
            if item["strategy_details"]["priority"] == Priority.HIGH.value
        ]

        return {
            "strategy_selections": strategy_selections,
            "summary": {
                "total_segments": total_segments,
                "strategy_distribution": strategy_distribution,
                "high_priority_segments": high_priority_segments,
            },
        }

    def _get_strategy_distribution(
        self, strategy_selections: list[dict[str, Any]]
    ) -> dict[str, int]:
        """Get count of each strategy type.

        Args:
            strategy_selections: List of strategy selections

        Returns:
            Dictionary with strategy type counts
        """
        distribution: dict[str, int] = {}
        for selection in strategy_selections:
            strategy_type = selection["strategy_details"]["strategy_type"]
            distribution[strategy_type] = distribution.get(strategy_type, 0) + 1
        return distribution
