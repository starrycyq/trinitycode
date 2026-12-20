"""Test strategy selection for TrinityCode v3.2.0.

This module contains all strategy selection logic.
Strategies are selected based on complexity metrics and code characteristics.
"""

from __future__ import annotations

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

        Args:
            func_name: Function name
            source_code: Function source code

        Returns:
            True if function is a simple accessor
        """
        # Check if function name suggests it's an accessor
        is_getter = func_name.startswith(("get_", "is_", "has_", "can_", "should_"))
        is_setter = func_name.startswith("set_")

        if not (is_getter or is_setter):
            return False

        # Check if it's really simple (just returns a value or sets a field)
        lines = [line.strip() for line in source_code.split("\n") if line.strip()]
        if len(lines) > 5:
            return False

        # Check if it just returns or assigns a value
        content = " ".join(lines).lower()
        return "return" in content or "=" in content

    def _has_side_effects(self, source_code: str) -> bool:
        """Check if code has side effects.

        Args:
            source_code: Source code to check

        Returns:
            True if code has side effects
        """
        side_effect_indicators = [
            "open(",
            "requests.",
            "print(",
            "write(",
            "save(",
            "delete(",
            "create(",
            "update(",
            "insert(",
            "execute(",
            "commit(",
        ]

        return any(indicator in source_code for indicator in side_effect_indicators)

    def _has_exception_handling(self, source_code: str) -> bool:
        """Check if code has exception handling.

        Args:
            source_code: Source code to check

        Returns:
            True if code has exception handling
        """
        return "try:" in source_code or "except:" in source_code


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

        return {
            "segment_name": segment.name,
            "file_path": str(segment.file),
            "selected_strategy": strategy.to_dict(),
            "strategy_confidence": strategy.confidence,
            "strategy_details": {
                "strategy_type": strategy.strategy_type.value,
                "priority": strategy.priority.value,
                "include_boundary_tests": strategy.include_boundary_tests,
                "include_property_based": strategy.include_property_based,
                "include_mutation_testing": strategy.include_mutation_testing,
                "max_test_cases": strategy.max_test_cases,
                "temperature": strategy.temperature,
            },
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
