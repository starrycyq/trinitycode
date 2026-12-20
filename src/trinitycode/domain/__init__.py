"""Domain layer for TrinityCode v3.2.0.

This module contains all domain models, rules, and strategies.
The domain layer is independent of infrastructure and contains
pure business logic.
"""

from trinitycode.domain.models import (
    CodeSegment,
    ComplexityMetrics,
    CoverageReport,
    DesignStyle,
    DocstringStyle,
    GenerationResult,
    ImportStyle,
    NamingConvention,
    Paradigm,
    Priority,
    StrategyType,
    TestPattern,
    TestResult,
    TestStrategy,
)

__all__ = [
    "CodeSegment",
    "CoverageReport",
    "TestResult",
    "GenerationResult",
    "DesignStyle",
    "ComplexityMetrics",
    "TestStrategy",
    "StrategyType",
    "Priority",
    "Paradigm",
    "NamingConvention",
    "TestPattern",
    "ImportStyle",
    "DocstringStyle",
]
