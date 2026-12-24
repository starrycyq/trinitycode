"""Sensitive data masking for TrinityCode.

This module provides functionality to mask sensitive data
in logs and error messages to prevent information leakage.
"""

from __future__ import annotations

import logging
import re
import threading
from typing import Any

logger = logging.getLogger(__name__)

# Maximum input length for regex operations to prevent DoS
MAX_MASKING_INPUT_LENGTH = 100_000


class SensitiveDataMasker:
    """Masker for sensitive data.

    This class provides methods to mask sensitive information
    such as API keys, passwords, tokens, etc.

    Note:
        All regex patterns include length limits to prevent ReDoS attacks.
        Input strings longer than MAX_MASKING_INPUT_LENGTH will be truncated.
    """

    # Patterns with explicit length limits to prevent ReDoS
    # Each pattern limits quantifiers to reasonable maximums
    SENSITIVE_PATTERNS = [
        # API keys and secrets - limit to 64 chars for key value.
        # 替换保留 key 名（\1=***）——审计契约：api_key=sk-xxx → api_key=***，
        # key 名本身是元数据不是秘密，值才是
        (
            r'(?i)(api[_-]?key|apikey|secret|token|password|passwd|pwd)\s*[=:]\s*[\'"]?([a-zA-Z0-9_\-\.]{1,64})[\'"]?',
            r"\1=***",
        ),
        # Bearer tokens - limit to 100 chars
        (r"(?i)(bearer)\s+[a-zA-Z0-9_\-\.]{1,100}", "Bearer ***"),
        # Authorization header - limit to 100 chars
        (r"(?i)(authorization)\s*:\s*[^\s]{1,100}", "Authorization: ***"),
        # OpenAI-style keys——变长匹配（{20,128}：短 key 20 起、长 key 全吞——
        # 固定 {32} 会让长 key 尾部泄露、短 key 漏匹配——审计红测试发现）
        (r"(?i)(sk-[a-zA-Z0-9]{20,128})", "sk-***"),
        (r"(?i)(gsk_[a-zA-Z0-9]{20,128})", "gsk_***"),
        # Google client IDs - limit subdomain to 50 chars
        (r"(?i)([a-zA-Z0-9]{32}\.apps\.googleusercontent\.com)", "***.apps.googleusercontent.com"),
        # Firebase URLs - limit subdomain to 50 chars
        (r"(?i)([a-zA-Z0-9\-_]{1,50}\.firebaseio\.com)", "***.firebaseio.com"),
        (r"(?i)([a-zA-Z0-9\-_]{1,50}@auth\.firebaseio\.com)", "***@auth.firebaseio.com"),
        # Database URLs - limit username/password to 50 chars each
        (r"(?i)(mongodb://[^\s@]{1,50}:[^\s@]{1,50}@)", "mongodb://***:***@"),
        (r"(?i)(postgresql://[^\s@]{1,50}:[^\s@]{1,50}@)", "postgresql://***:***@"),
        (r"(?i)(mysql://[^\s@]{1,50}:[^\s@]{1,50}@)", "mysql://***:***@"),
        (r"(?i)(redis://[^\s@]{1,50}:[^\s@]{1,50}@)", "redis://***:***@"),
        (r"(?i)(s3://[^\s@]{1,50}:[^\s@]{1,50}@)", "s3://***:***@"),
        (r"(?i)(https?://[^\s:]{1,50}:[^\s@]{1,50}@)", "https://***:***@"),
    ]

    # Email pattern with length limits - max 64 local part, 255 domain
    EMAIL_PATTERN = r"(?i)([a-zA-Z0-9._%+\-]{1,64}@[a-zA-Z0-9.\-]{1,255}\.[a-zA-Z]{2,})"
    EMAIL_MASK = "***@***.***"

    IP_PATTERN = r"\b(\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3})\b"
    IP_MASK = "***.***.***.***"

    # Phone pattern with limited repetition
    PHONE_PATTERN = r"(?i)(\+?\d{1,3}[-.\s]?)?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}"
    PHONE_MASK = "***-***-****"

    def __init__(self, custom_patterns: list[tuple[str, str]] | None = None) -> None:
        """Initialize sensitive data masker.

        Args:
            custom_patterns: Custom patterns to mask (list of (pattern, replacement) tuples).
                Note: Custom patterns should include length limits to prevent ReDoS.
        """
        self.patterns = self.SENSITIVE_PATTERNS.copy()

        if custom_patterns:
            self.patterns.extend(custom_patterns)

    def mask_string(self, text: str) -> str:
        """Mask sensitive data in a string.

        Args:
            text: Text to mask

        Returns:
            Masked text

        Raises:
            ValueError: If text is None
        """
        if text is None:
            raise ValueError("mask_string() received None; expected str")
        if not text:
            return ""

        # Truncate very long inputs to prevent DoS
        if len(text) > MAX_MASKING_INPUT_LENGTH:
            logger.warning(
                f"Input text truncated from {len(text)} to {MAX_MASKING_INPUT_LENGTH} chars "
                "for security masking"
            )
            text = text[:MAX_MASKING_INPUT_LENGTH]

        masked_text = text

        for pattern, replacement in self.patterns:
            masked_text = re.sub(pattern, replacement, masked_text, flags=re.IGNORECASE)

        masked_text = re.sub(self.EMAIL_PATTERN, self.EMAIL_MASK, masked_text)
        masked_text = re.sub(self.IP_PATTERN, self.IP_MASK, masked_text)
        masked_text = re.sub(self.PHONE_PATTERN, self.PHONE_MASK, masked_text)

        return masked_text

    def mask_dict(self, data: dict[str, Any]) -> dict[str, Any]:
        """Mask sensitive data in a dictionary.

        Args:
            data: Dictionary to mask

        Returns:
            Masked dictionary
        """
        masked = {}

        for key, value in data.items():
            if isinstance(value, str):
                masked[key] = self.mask_string(value)
            elif isinstance(value, bytes):
                masked[key] = self.mask_string(value.decode("utf-8", errors="replace"))
            elif isinstance(value, dict):
                masked[key] = self.mask_dict(value)
            elif isinstance(value, list):
                masked[key] = self.mask_list(value)
            else:
                masked[key] = value

        return masked

    def mask_list(self, data: list[Any]) -> list[Any]:
        """Mask sensitive data in a list.

        Args:
            data: List to mask

        Returns:
            Masked list
        """
        masked = []

        for item in data:
            if isinstance(item, str):
                masked.append(self.mask_string(item))
            elif isinstance(item, dict):
                masked.append(self.mask_dict(item))
            elif isinstance(item, list):
                masked.append(self.mask_list(item))
            else:
                masked.append(item)

        return masked

    def mask_any(self, data: Any) -> Any:
        """Mask sensitive data in any data structure.

        Args:
            data: Data to mask

        Returns:
            Masked data
        """
        if isinstance(data, str):
            return self.mask_string(data)
        elif isinstance(data, (bytes, bytearray)):
            # bytes 也脱敏（审计红测试发现）——decode→mask→str 返回
            return self.mask_string(data.decode("utf-8", errors="replace"))
        elif isinstance(data, dict):
            return self.mask_dict(data)
        elif isinstance(data, list):
            return self.mask_list(data)
        else:
            return data

    def is_sensitive(self, text: str) -> bool:
        """Check if text contains sensitive data.

        Args:
            text: Text to check

        Returns:
            True if sensitive data found
        """
        for pattern, _ in self.patterns:
            if re.search(pattern, text, flags=re.IGNORECASE):
                return True

        if re.search(self.EMAIL_PATTERN, text):
            return True

        if re.search(self.IP_PATTERN, text):
            return True

        if re.search(self.PHONE_PATTERN, text):
            return True

        return False


class SecureLogger:
    """Secure logger that masks sensitive data.

    This logger automatically masks sensitive data before
    logging, preventing information leakage.
    """

    def __init__(self, masker: SensitiveDataMasker | None = None) -> None:
        """Initialize secure logger.

        Args:
            masker: Custom masker (uses default if None)
        """
        self.masker = masker or SensitiveDataMasker()

    def log(self, level: str, message: str, **kwargs: Any) -> None:
        """Log a message with sensitive data masked.

        Args:
            level: Log level (DEBUG, INFO, WARNING, ERROR, CRITICAL)
            message: Log message
            **kwargs: Additional data to log

        Raises:
            ValueError: If level is not a valid log level
        """
        valid_levels = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        if level.upper() not in valid_levels:
            raise ValueError(
                f"Invalid log level: {level!r}. "
                f"Must be one of: {', '.join(sorted(valid_levels))}"
            )

        masked_message = self.masker.mask_string(message)
        masked_kwargs = self.masker.mask_dict(kwargs)

        log_level = getattr(logging, level.upper(), logging.INFO)
        if masked_kwargs:
            logger.log(log_level, f"{masked_message}  Data: {masked_kwargs}")
        else:
            logger.log(log_level, masked_message)

    def debug(self, message: str, **kwargs: Any) -> None:
        """Log a debug message.

        Args:
            message: Log message
            **kwargs: Additional data to log
        """
        self.log("DEBUG", message, **kwargs)

    def info(self, message: str, **kwargs: Any) -> None:
        """Log an info message.

        Args:
            message: Log message
            **kwargs: Additional data to log
        """
        self.log("INFO", message, **kwargs)

    def warning(self, message: str, **kwargs: Any) -> None:
        """Log a warning message.

        Args:
            message: Log message
            **kwargs: Additional data to log
        """
        self.log("WARNING", message, **kwargs)

    def error(self, message: str, **kwargs: Any) -> None:
        """Log an error message.

        Args:
            message: Log message
            **kwargs: Additional data to log
        """
        self.log("ERROR", message, **kwargs)

    def critical(self, message: str, **kwargs: Any) -> None:
        """Log a critical message.

        Args:
            message: Log message
            **kwargs: Additional data to log
        """
        self.log("CRITICAL", message, **kwargs)


_global_masker: SensitiveDataMasker | None = None
_global_logger: SecureLogger | None = None
_singleton_lock = threading.Lock()


def get_masker() -> SensitiveDataMasker:
    """Get global sensitive data masker.

    Returns:
        Global masker instance
    """
    global _global_masker
    if _global_masker is None:
        with _singleton_lock:
            if _global_masker is None:
                _global_masker = SensitiveDataMasker()
    return _global_masker


def get_secure_logger() -> SecureLogger:
    """Get global secure logger.

    Returns:
        Global secure logger instance
    """
    global _global_logger
    if _global_logger is None:
        with _singleton_lock:
            if _global_logger is None:
                _global_logger = SecureLogger(get_masker())
    return _global_logger


def mask_sensitive_data(data: Any) -> Any:
    """Mask sensitive data.

    Args:
        data: Data to mask

    Returns:
        Masked data
    """
    return get_masker().mask_any(data)


def log_secure(level: str, message: str, **kwargs: Any) -> None:
    """Log a message securely.

    Args:
        level: Log level
        message: Log message
        **kwargs: Additional data to log
    """
    get_secure_logger().log(level, message, **kwargs)
