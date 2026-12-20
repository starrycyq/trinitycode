"""Core layer for TrinityCode v3.2.0.

This layer contains core functionality including error handling.
"""

from trinitycode.core.exceptions import (
    AnalyzerError,
    APIError,
    CacheError,
    ConfigurationError,
    ExecutorError,
    FileOperationError,
    GeneratorError,
    LLMError,
    NodeError,
    RateLimitError,
    SecurityError,
    TrinityCodeError,
    TrinityTimeoutError,
    ValidationError,
    WorkflowError,
    handle_error,
)

__all__ = [
    "TrinityCodeError",
    "ConfigurationError",
    "NodeError",
    "AnalyzerError",
    "GeneratorError",
    "ExecutorError",
    "WorkflowError",
    "ValidationError",
    "LLMError",
    "CacheError",
    "APIError",
    "TrinityTimeoutError",
    "RateLimitError",
    "FileOperationError",
    "SecurityError",
    "handle_error",
]