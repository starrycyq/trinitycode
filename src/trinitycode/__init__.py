"""TrinityCode v3.0.0 - AI-enhanced automated test generation tool.

This package provides automated test generation using LLMs and static analysis.
"""

__version__ = "3.0.0"
__author__ = "TrinityCode Team"
__email__ = "trinitycode@example.com"
__license__ = "MIT"

from trinitycode.config import get_settings
from trinitycode.domain.models import (
    CodeSegment,
    ComplexityMetrics,
    CoverageReport,
    GenerationResult,
    TestResult,
    TestStrategy,
)

__all__ = [
    "get_settings",
    "CodeSegment",
    "CoverageReport",
    "TestResult",
    "GenerationResult",
    "TestStrategy",
    "ComplexityMetrics",
]
