"""Unified error handling for TrinityCode.

This module provides a unified error handling mechanism
with clear error type hierarchy.
"""

from __future__ import annotations

from typing import Any


class TrinityCodeError(Exception):
    """Base exception for all TrinityCode errors."""

    def __init__(
        self,
        message: str,
        details: dict[str, Any] | None = None,
        cause: Exception | None = None,
    ) -> None:
        """Initialize TrinityCode error.

        Args:
            message: Error message
            details: Additional error details
            cause: Original exception that caused this error
        """
        super().__init__(message)
        self.message = message
        self.details = details or {}
        self.cause = cause

    def __str__(self) -> str:
        """Get string representation.

        Returns:
            Error message string
        """
        if self.cause:
            return f"{self.message} (caused by: {self.cause})"
        return self.message


class ConfigurationError(TrinityCodeError):
    """Configuration related errors."""

    pass


class NodeError(TrinityCodeError):
    """Node related errors."""

    pass


class AnalyzerError(NodeError):
    """Analyzer node errors."""

    pass


class GeneratorError(NodeError):
    """Generator node errors."""

    pass


class ExecutorError(NodeError):
    """Executor node errors."""

    pass


class WorkflowError(TrinityCodeError):
    """Workflow related errors."""

    pass


class CacheError(TrinityCodeError):
    """Cache related errors."""

    pass


class LLMError(TrinityCodeError):
    """LLM provider errors."""

    pass


class FileOperationError(TrinityCodeError):
    """File operation errors."""

    pass


class SecurityError(TrinityCodeError):
    """Security related errors."""

    pass


class ValidationError(TrinityCodeError):
    """Validation errors."""

    pass


class APIError(TrinityCodeError):
    """API related errors."""

    def __init__(
        self,
        message: str,
        status_code: int | None = None,
        response_data: dict[str, Any] | None = None,
        details: dict[str, Any] | None = None,
        cause: Exception | None = None,
    ) -> None:
        """Initialize API error.

        Args:
            message: Error message
            status_code: HTTP status code
            response_data: API response data
            details: Additional error details
            cause: Original exception that caused this error
        """
        super().__init__(message, details, cause)
        self.status_code = status_code
        self.response_data = response_data or {}

    def __str__(self) -> str:
        """Get string representation.

        Returns:
            Error message string
        """
        if self.status_code:
            return f"{self.message} (status: {self.status_code})"
        return super().__str__()


class TrinityTimeoutError(TrinityCodeError):
    """Timeout errors.

    Note: Named TrinityTimeoutError to avoid shadowing the built-in TimeoutError.
    """

    pass


class RateLimitError(TrinityCodeError):
    """Rate limit errors."""

    def __init__(
        self,
        message: str,
        retry_after: float | None = None,
        details: dict[str, Any] | None = None,
        cause: Exception | None = None,
    ) -> None:
        """Initialize rate limit error.

        Args:
            message: Error message
            retry_after: Seconds to wait before retry
            details: Additional error details
            cause: Original exception that caused this error
        """
        super().__init__(message, details, cause)
        self.retry_after = retry_after


def handle_error(error: Exception, context: dict[str, Any] | None = None) -> TrinityCodeError:
    """Convert any exception to TrinityCode error.

    Args:
        error: Original exception
        context: Additional context information

    Returns:
        TrinityCode error
    """
    if isinstance(error, TrinityCodeError):
        return error

    # OSError 子类（IsADirectory/NotADirectory/FileExists）携带特定语义——透传不包装
    if isinstance(error, (IsADirectoryError, NotADirectoryError, FileExistsError)):
        return error  # type: ignore[return-value]

    # 拷贝调用方 context——错误对象后续写 details 不污染调用方（不共享可变状态）
    details = dict(context) if context else {}

    if isinstance(error, FileNotFoundError):
        # filename 为 None（手动 raise）时保留原始错误信息，不产生 "None"
        target = error.filename if error.filename else str(error)
        return FileOperationError(
            message=f"File not found: {target}",
            details=details,
            cause=error,
        )
    elif isinstance(error, PermissionError):
        target = error.filename if error.filename else str(error)
        return FileOperationError(
            message=f"Permission denied: {target}",
            details=details,
            cause=error,
        )
    elif isinstance(error, (TimeoutError, TrinityTimeoutError)):
        return TrinityTimeoutError(
            message=str(error),
            details=details,
            cause=error,
        )
    else:
        return TrinityCodeError(
            message=str(error),
            details=details,
            cause=error,
        )
