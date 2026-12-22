"""File operation security utilities for TrinityCode.

This module provides secure file operations with path validation
and normalization.
"""

from __future__ import annotations

from pathlib import Path
from typing import Final

from trinitycode.core.exceptions import FileOperationError, SecurityError

ALLOWED_EXTENSIONS: Final[set[str]] = {
    ".py",
    ".txt",
    ".md",
    ".yaml",
    ".yml",
    ".json",
    ".toml",
    ".cfg",
    ".ini",
    ".env",  # 配置文件
    ".sql",  # 数据库 schema
    ".tcss",  # Textual 样式
    ".ts",
    ".js",
}

# 无后缀文件白名单（如 .env、Makefile、Dockerfile 等）
ALLOWED_EXTENSIONLESS_NAMES: Final[set[str]] = {
    ".env",
    ".env.example",
    "Makefile",
    "Dockerfile",
}

MAX_FILE_SIZE: Final[int] = 10 * 1024 * 1024

# 跨平台路径长度上限：Windows 旧版 260，POSIX 通常 4096
import sys as _sys

if _sys.platform == "win32":
    MAX_PATH_LENGTH: Final[int] = 260
else:
    MAX_PATH_LENGTH: Final[int] = 4096


class SecureFileOperations:
    """Secure file operations with validation."""

    @staticmethod
    def validate_path(path: str | Path, base_dir: str | Path | None = None) -> Path:
        """Validate and normalize a file path.

        Args:
            path: Path to validate
            base_dir: Base directory for relative path resolution

        Returns:
            Normalized absolute path

        Raises:
            SecurityError: If path is invalid or insecure
        """
        try:
            path_obj = Path(path) if isinstance(path, str) else path

            if len(str(path_obj)) > MAX_PATH_LENGTH:
                raise SecurityError(
                    message=(
                        f"Path exceeds maximum length: "
                        f"{len(str(path_obj))} > {MAX_PATH_LENGTH}"
                    ),
                )

            # 相对路径优先按 base_dir 解析（docstring 契约）——
            # 否则 resolve() 落到 cwd，合法调用会被误判越界
            if base_dir and not path_obj.is_absolute():
                normalized_path = (Path(base_dir) / path_obj).resolve()
            else:
                normalized_path = path_obj.resolve()

            if base_dir:
                base_dir_obj = Path(base_dir).resolve()
                try:
                    normalized_path.relative_to(base_dir_obj)
                except ValueError:
                    raise SecurityError(
                        message=f"Path is outside base directory: {normalized_path}",
                    )

            return normalized_path

        except SecurityError:
            raise
        except Exception as e:
            raise SecurityError(
                message=f"Failed to validate path: {path}",
                cause=e,
            )

    @staticmethod
    def validate_file_extension(path: str | Path) -> None:
        """Validate file extension.

        Args:
            path: File path to validate

        Raises:
            SecurityError: If file extension is not allowed
        """
        path_obj = Path(path) if isinstance(path, str) else path
        extension = path_obj.suffix.lower()
        name = path_obj.name

        # Check extensionless files (e.g., .env, Makefile, Dockerfile)
        if not extension and name in ALLOWED_EXTENSIONLESS_NAMES:
            return

        if extension not in ALLOWED_EXTENSIONS:
            raise SecurityError(
                message=f"File extension not allowed: {extension}",
            )

    @staticmethod
    def validate_file_size(path: str | Path) -> None:
        """Validate file size.

        Args:
            path: File path to validate

        Raises:
            SecurityError: If file size exceeds limit
        """
        path_obj = Path(path) if isinstance(path, str) else path

        if not path_obj.exists():
            raise FileOperationError(
                message=f"File does not exist: {path_obj}",
            )

        file_size = path_obj.stat().st_size

        if file_size > MAX_FILE_SIZE:
            raise SecurityError(
                message=f"File size exceeds limit: {file_size} > {MAX_FILE_SIZE}",
            )

    @staticmethod
    def safe_read(path: str | Path, base_dir: str | Path | None = None) -> str:
        """Safely read a file.

        Args:
            path: File path to read
            base_dir: Base directory for path validation

        Returns:
            File content

        Raises:
            FileOperationError: If file operation fails
            SecurityError: If path is invalid or insecure
        """
        try:
            validated_path = SecureFileOperations.validate_path(path, base_dir)
            SecureFileOperations.validate_file_extension(validated_path)
            SecureFileOperations.validate_file_size(validated_path)

            with open(validated_path, encoding="utf-8") as f:
                return f.read()

        except (SecurityError, FileOperationError):
            raise
        except Exception as e:
            raise FileOperationError(
                message=f"Failed to read file: {path}",
                cause=e,
            )

    @staticmethod
    def safe_write(
        path: str | Path,
        content: str,
        base_dir: str | Path | None = None,
    ) -> None:
        """Safely write to a file.

        Args:
            path: File path to write
            content: Content to write
            base_dir: Base directory for path validation

        Raises:
            FileOperationError: If file operation fails
            SecurityError: If path is invalid or insecure
        """
        try:
            validated_path = SecureFileOperations.validate_path(path, base_dir)
            SecureFileOperations.validate_file_extension(validated_path)

            # 内容大小限制——与读取侧 MAX_FILE_SIZE 不变量一致
            if len(content) > MAX_FILE_SIZE:
                raise SecurityError(
                    message=f"Content size exceeds limit: {len(content)} > {MAX_FILE_SIZE}",
                )

            validated_path.parent.mkdir(parents=True, exist_ok=True)

            with open(validated_path, "w", encoding="utf-8") as f:
                f.write(content)

        except (SecurityError, FileOperationError):
            raise
        except Exception as e:
            raise FileOperationError(
                message=f"Failed to write file: {path}",
                cause=e,
            )

    @staticmethod
    def safe_write_yaml(
        path: str | Path,
        data: dict,
        base_dir: str | Path | None = None,
    ) -> None:
        """Safely write YAML data to a file.

        Args:
            path: File path to write
            data: YAML data to write
            base_dir: Base directory for path validation

        Raises:
            FileOperationError: If file operation fails
            SecurityError: If path is invalid or insecure
        """
        try:
            import yaml

            # data 必须是 dict——None/非 dict 在写盘前拒绝（零副作用）
            if not isinstance(data, dict):
                raise FileOperationError(
                    message=f"YAML data must be a dict, got {type(data).__name__}",
                )

            validated_path = SecureFileOperations.validate_path(path, base_dir)
            SecureFileOperations.validate_file_extension(validated_path)

            # 先序列化到内存——不可序列化数据在打开文件前失败（不截断原文件/不留残file）
            try:
                content = yaml.dump(data, default_flow_style=False, allow_unicode=True)
            except Exception as e:
                raise FileOperationError(
                    message=f"YAML serialization failed: {path}",
                    cause=e,
                )

            validated_path.parent.mkdir(parents=True, exist_ok=True)

            with open(validated_path, "w", encoding="utf-8") as f:
                f.write(content)

        except (SecurityError, FileOperationError):
            raise
        except Exception as e:
            raise FileOperationError(
                message=f"Failed to write YAML file: {path}",
                cause=e,
            )

    @staticmethod
    def safe_write_json(
        path: str | Path,
        data: dict,
        base_dir: str | Path | None = None,
    ) -> None:
        """Safely write JSON data to a file.

        Args:
            path: File path to write
            data: JSON data to write
            base_dir: Base directory for path validation

        Raises:
            FileOperationError: If file operation fails
            SecurityError: If path is invalid or insecure
        """
        try:
            import json

            validated_path = SecureFileOperations.validate_path(path, base_dir)
            SecureFileOperations.validate_file_extension(validated_path)

            # 先序列化到内存——不可序列化数据在打开文件前失败（原子写：不截断原文件/不留残file）
            try:
                content = json.dumps(data, indent=2)
            except TypeError as e:
                raise FileOperationError(
                    message=f"JSON serialization failed: {path}",
                    cause=e,
                )

            validated_path.parent.mkdir(parents=True, exist_ok=True)

            with open(validated_path, "w", encoding="utf-8") as f:
                f.write(content)

        except (SecurityError, FileOperationError):
            raise
        except Exception as e:
            raise FileOperationError(
                message=f"Failed to write JSON file: {path}",
                cause=e,
            )

    @staticmethod
    def safe_delete(path: str | Path, base_dir: str | Path | None = None) -> None:
        """Safely delete a file.

        Args:
            path: File path to delete
            base_dir: Base directory for path validation

        Raises:
            FileOperationError: If file operation fails
            SecurityError: If path is invalid or insecure
        """
        try:
            validated_path = SecureFileOperations.validate_path(path, base_dir)

            if not validated_path.exists():
                raise FileOperationError(
                    message=f"File does not exist: {validated_path}",
                )

            # 目录明确拒绝——unlink() 对目录报误导性的“拒绝访问”
            if validated_path.is_dir():
                raise FileOperationError(
                    message=f"Cannot delete {validated_path}: path is a directory, not a file",
                )

            validated_path.unlink()

        except (SecurityError, FileOperationError):
            raise
        except Exception as e:
            raise FileOperationError(
                message=f"Failed to delete file: {path}",
                cause=e,
            )

    @staticmethod
    def safe_list_dir(
        path: str | Path,
        base_dir: str | Path | None = None,
    ) -> list[Path]:
        """Safely list directory contents.

        Args:
            path: Directory path to list
            base_dir: Base directory for path validation

        Returns:
            List of file paths

        Raises:
            FileOperationError: If file operation fails
            SecurityError: If path is invalid or insecure
        """
        try:
            validated_path = SecureFileOperations.validate_path(path, base_dir)

            if not validated_path.exists():
                raise FileOperationError(
                    message=f"Directory does not exist: {validated_path}",
                )

            if not validated_path.is_dir():
                raise FileOperationError(
                    message=f"Path is not a directory: {validated_path}",
                )

            # 条目防逃逸——符号链接 resolve 后出 base_dir 的条目过滤掉
            base_obj = Path(base_dir).resolve() if base_dir else None
            entries: list[Path] = []
            for entry in validated_path.iterdir():
                if not entry.is_file():
                    continue  # 只返回文件——目录不算"文件路径"
                try:
                    resolved = entry.resolve()
                except OSError:
                    resolved = entry
                if base_obj is None or base_obj == resolved or base_obj in resolved.parents:
                    entries.append(entry)

            return entries

        except (SecurityError, FileOperationError):
            raise
        except Exception as e:
            raise FileOperationError(
                message=f"Failed to list directory: {path}",
                cause=e,
            )
