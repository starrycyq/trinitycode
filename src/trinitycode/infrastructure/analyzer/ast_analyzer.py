"""AST-based code analyzer for TrinityCode v3.2.0.

This module provides AST-based code analysis functionality.
All methods are async and support incremental analysis.
"""

from __future__ import annotations

import ast
import json
import logging
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from trinitycode.domain.models import (
    CodeSegment,
    CoverageReport,
)
from trinitycode.domain.rules import ComplexityCalculator

logger = logging.getLogger(__name__)


class ASTAnalyzer:
    """AST-based code analyzer."""

    def __init__(self, source_paths: list[Path], runtime_service=None) -> None:
        """Initialize analyzer with source paths."""
        self.source_paths = list(source_paths)  # 防御性拷贝
        self.runtime_service = runtime_service
        self.complexity_calculator = ComplexityCalculator()

    async def analyze_source(self) -> list[CodeSegment]:
        """Analyze source files and extract all functions.

        Returns:
            List of CodeSegment objects representing functions/methods
        """
        segments = []
        analyzed_files: set[Path] = set()

        for source_path in self.source_paths:
            if source_path in analyzed_files:
                continue  # 同一文件多次传入只分析一次（不丢段）
            analyzed_files.add(source_path)
            if source_path.is_dir():
                for py_file in source_path.rglob("*.py"):
                    if py_file.name.startswith("_"):
                        continue
                    try:
                        segments.extend(await self._analyze_file(py_file))
                    except Exception as e:
                        logger.warning(f"Failed to analyze {py_file}: {e}")
                        continue
            else:
                if source_path.name.startswith("_"):
                    continue  # 私有模块——直接路径也拒绝（与目录遍历一致）
                try:
                    segments.extend(await self._analyze_file(source_path))
                except Exception as e:
                    logger.warning(f"Failed to analyze {source_path}: {e}")
                    continue

        # 去重——同一文件多次传入只分析一次（analyzed_files 已保证，不丢段）
        segments.sort(key=lambda s: s.difficulty_score, reverse=True)

        if self.runtime_service:
            for segment in segments:
                await self.runtime_service.record(
                    stage="code_analysis",
                    node_type="ast_analyzer",
                    data={
                        "file_path": str(segment.file),
                        "function_name": segment.name,
                        "class_name": segment.class_name,
                        "is_method": segment.is_method,
                        "is_property": segment.is_property,
                        "is_staticmethod": segment.is_staticmethod,
                        "is_classmethod": segment.is_classmethod,
                        "start_line": segment.start_line,
                        "end_line": segment.end_line,
                        "cyclomatic_complexity": segment.cyclomatic_complexity,
                        "cognitive_complexity": segment.cognitive_complexity,
                    },
                    function_name=segment.name,
                )

        return segments

    async def _analyze_file(self, file_path: Path) -> list[CodeSegment]:
        """Analyze a single source file.

        Args:
            file_path: Path to source file

        Returns:
            List of CodeSegment objects from this file
        """
        try:
            content = file_path.read_text(encoding="utf-8")
            tree = ast.parse(content, filename=str(file_path))
        except (SyntaxError, FileNotFoundError, UnicodeDecodeError) as e:
            raise Exception(f"Failed to parse {file_path}: {e}")

        segments = []

        class_context = {}
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                for item in node.body:
                    if isinstance(item, ast.FunctionDef | ast.AsyncFunctionDef):
                        class_context[id(item)] = node.name
                    elif isinstance(item, ast.ClassDef):
                        # 嵌套类的方法——class_name 是直接外层类
                        for sub in item.body:
                            if isinstance(sub, ast.FunctionDef | ast.AsyncFunctionDef):
                                class_context[id(sub)] = item.name


        # 重新遍历：模块级 + 类体（方法），排除 _ 前缀与嵌套
        segments = []
        class_context = {}
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                for item in node.body:
                    if isinstance(item, ast.FunctionDef | ast.AsyncFunctionDef):
                        class_context[id(item)] = node.name
                    elif isinstance(item, ast.ClassDef):
                        # 嵌套类的方法——class_name 是直接外层类
                        for sub in item.body:
                            if isinstance(sub, ast.FunctionDef | ast.AsyncFunctionDef):
                                class_context[id(sub)] = item.name

        top_level = []
        stack = list(tree.body)
        while stack:
            node = stack.pop(0)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                top_level.append(node)
            elif isinstance(node, ast.ClassDef):
                stack.extend(node.body)
            # 模块级条件块内的函数也算模块级
            elif isinstance(node, (ast.If, ast.Try)):
                stack.extend(node.body)

        for node in top_level:
            if node.name.startswith("_"):
                continue  # 私有/dunder 全部排除

            source_code = ast.get_source_segment(content, node)
            if not source_code:
                continue

            cyclomatic = self.complexity_calculator.calculate_cyclomatic_complexity(node)
            cognitive = self.complexity_calculator.calculate_cognitive_complexity(node)

            start_line, end_line = self._get_line_range(node)
            # 装饰器行包含——start 取 decorator 与 def 的最小行号
            if getattr(node, "decorator_list", None):
                dec_start = min(
                    d.lineno for d in node.decorator_list
                    if isinstance(d, ast.AST) and getattr(d, "lineno", None)
                )
                if dec_start:
                    start_line = min(start_line, dec_start)

            class_name = class_context.get(id(node))
            is_method = class_name is not None
            is_property = False
            is_staticmethod = False
            is_classmethod = False

            if is_method:
                for decorator in node.decorator_list:
                    dec_name = None
                    if isinstance(decorator, ast.Name):
                        dec_name = decorator.id
                    elif isinstance(decorator, ast.Attribute):
                        dec_name = decorator.attr
                    if dec_name == "property":
                        is_property = True
                    elif dec_name == "staticmethod":
                        is_staticmethod = True
                    elif dec_name == "classmethod":
                        is_classmethod = True

            segment = CodeSegment(
                file=file_path,
                name=node.name,
                start_line=start_line,
                end_line=end_line,
                node=node,
                source_code=source_code,
                cyclomatic_complexity=cyclomatic,
                cognitive_complexity=cognitive,
                class_name=class_name,
                is_method=is_method,
                is_property=is_property,
                is_staticmethod=is_staticmethod,
                is_classmethod=is_classmethod,
                missing_lines=set(range(start_line, end_line + 1)),
            )
            segments.append(segment)

        return segments

    def _get_line_range(self, node: ast.AST) -> tuple[int, int]:
        """Get line range——缺失/非法回退 (1,1)。真实 AST lineno 从 1 起，0 视为非法。"""
        start = getattr(node, "lineno", None)
        if start is None or not isinstance(start, int) or isinstance(start, bool) or start < 1:
            start = 1
        end = getattr(node, "end_lineno", None)
        if end is None or not isinstance(end, int) or isinstance(end, bool) or end < 1:
            end = start
        if end < start:
            end = start
        return start, end

    async def analyze_incremental(self, changed_files: list[Path]) -> list[CodeSegment]:
        """Analyze only changed files for incremental updates.

        Args:
            changed_files: List of changed file paths

        Returns:
            List of CodeSegment objects from changed files
        """
        segments = []

        for file_path in changed_files:
            # 私有文件（_ 前缀）与 analyze_source 一致——跳过
            if file_path.name.startswith("_"):
                continue
            try:
                segments.extend(await self._analyze_file(file_path))
            except Exception as e:
                logger.warning(f"Failed to analyze {file_path}: {e}")
                continue

        # Sort by difficulty
        segments.sort(key=lambda s: s.difficulty_score, reverse=True)

        if self.runtime_service:
            for segment in segments:
                await self.runtime_service.record(
                    stage="code_analysis",
                    node_type="ast_analyzer",
                    data={
                        "file_path": str(segment.file),
                        "function_name": segment.name,
                        "class_name": segment.class_name,
                        "is_method": segment.is_method,
                        "is_property": segment.is_property,
                        "is_staticmethod": segment.is_staticmethod,
                        "is_classmethod": segment.is_classmethod,
                        "cyclomatic_complexity": segment.cyclomatic_complexity,
                        "cognitive_complexity": segment.cognitive_complexity,
                        "start_line": segment.start_line,
                        "end_line": segment.end_line,
                    },
                    function_name=segment.name,
                )

        return segments


class CoverageAnalyzer:
    """Coverage analyzer using pytest-cov."""

    def __init__(self, source_paths: list[Path]) -> None:
        """Initialize analyzer with source paths——防御性拷贝。"""
        self.source_paths = list(source_paths)

    async def measure(self, test_paths: list[Path]) -> CoverageReport:
        """Measure coverage of test suite using pytest-cov.

        Args:
            test_paths: List of test file paths

        Returns:
            CoverageReport with coverage data
        """
        if not test_paths:
            # No tests, return empty report with source stats
            return await self._get_source_stats()

        # Run pytest with coverage
        result = await self._run_pytest_cov(test_paths)
        return self._parse_coverage(result)

    async def _get_source_stats(self) -> CoverageReport:
        """Get basic stats about source files (no tests run).

        Returns:
            CoverageReport with basic source statistics
        """
        report = CoverageReport()

        for file_path in self.source_paths:
            try:
                content = file_path.read_text(encoding="utf-8")
                # 空文件 → 0 行
                if content == "":
                    report.file_coverage[file_path] = {
                        "executed_lines": [],
                        "missing_lines": [],
                    }
                    continue
                lines = content.splitlines()
                report.total_lines += len(lines)
                # missing_lines = 非空（可执行）行的真实行号
                missing_lines = [
                    i + 1 for i, line in enumerate(lines) if line.strip()
                ]
                report.file_coverage[file_path] = {
                    "executed_lines": [],
                    "missing_lines": missing_lines,
                }
            except (OSError, UnicodeDecodeError):
                continue

        return report

    async def _run_pytest_cov(self, test_paths: list[Path]) -> dict[str, Any]:
        """Run pytest with coverage and return JSON report.

        Args:
            test_paths: List of test file paths

        Returns:
            Dictionary with coverage data
        """
        # Detect source root directory——公共祖先（os.path.commonpath）
        if not self.source_paths:
            return {"files": {}}

        abs_paths = [str(p.resolve()) for p in self.source_paths]
        source_root = os.path.commonpath(abs_paths)
        source_root = Path(source_root)

        # Clean up old coverage files
        coverage_files = list(source_root.glob(".coverage*"))
        for cov_file in coverage_files:
            try:
                cov_file.unlink()
            except (OSError, PermissionError):
                pass

        # Create a temporary file for JSON report
        with tempfile.NamedTemporaryFile(suffix=".json", delete=False, mode="w") as f:
            cov_report_file = f.name

        try:
            # Build command
            cmd = [
                sys.executable,
                "-m",
                "pytest",
                f"--cov={str(source_root)}",
                f"--cov-report=json:{cov_report_file}",
                "--cov-branch",
                "--tb=short",
            ]
            cmd.extend([str(p) for p in test_paths])

            # Run pytest with proper working directory
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=120,
                cwd=str(source_root),
            )

            # Try to load coverage JSON
            try:
                with open(cov_report_file) as f:
                    data = json.load(f)
                    return data
            except (FileNotFoundError, json.JSONDecodeError):
                logger.warning(f"Could not parse coverage report: {result.stderr}")
                return {"files": {}}

        finally:
            try:
                Path(cov_report_file).unlink()
            except (OSError, PermissionError):
                pass

    def _normalize_path(self, path: Path) -> str:
        """Normalize path for matching——as_posix（只转换平台分隔符）。"""
        if path is None:
            raise TypeError("path 不能为 None")
        # 根目录 / 当前目录——原样保留（不归一成空串）
        posix = path.as_posix()
        if posix in ("/", ".", ""):
            return posix or "/"
        # 解析 ..——同一文件归一到同一字符串
        parts = path.as_posix().split("/")
        stack = []
        for p in parts:
            if p == "..":
                if stack:
                    stack.pop()
            elif p not in (".", ""):
                stack.append(p)
        return "/".join(stack)

    def _parse_coverage(self, data: dict[str, Any]) -> CoverageReport:
        """Parse pytest-cov JSON output.

        Args:
            data: Raw coverage data from pytest-cov

        Returns:
            CoverageReport with parsed coverage data
        """
        report = CoverageReport()

        # Create a map of normalized paths to source files for matching
        path_mapping = {}
        for src_path in self.source_paths:
            # Add normalized absolute path
            normalized = self._normalize_path(src_path)
            path_mapping[normalized] = src_path

            # Add filename only
            path_mapping[src_path.name] = src_path

            # Add relative path from src directory
            try:
                parts = src_path.parts
                src_idx = -1
                for i, part in enumerate(parts):
                    if part == "src":
                        src_idx = i
                        break

                if src_idx >= 0:
                    rel_parts = parts[src_idx + 1 :]
                    rel_path = "/".join(rel_parts)
                    path_mapping[rel_path] = src_path
            except (OSError, ValueError):
                pass

        for file_path, file_data in data.get("files", {}).items():
            # Normalize coverage file path
            normalized_file_path = file_path.replace("\\", "/")

            # Find matching source file——精确匹配优先（endswith false positive：
            # "tests/utils.py" endswith "utils.py" 误匹配；空 rel path endswith("") 匹配全部）
            matching_source = None
            for mapped_path, src_path in path_mapping.items():
                if not mapped_path:
                    continue  # 空 rel path——跳过（endswith("") 匹配全部）
                if normalized_file_path == mapped_path:
                    matching_source = src_path
                    break
            if matching_source is None:
                # 只在目录层级匹配（覆盖率文件在源文件目录下）
                for mapped_path, src_path in path_mapping.items():
                    if not mapped_path or "/" not in mapped_path:
                        continue
                    if normalized_file_path.endswith("/" + mapped_path) or normalized_file_path.endswith(mapped_path):
                        # endswith 只认目录尾部（mapped_path 前有 / 或行首）
                        idx = normalized_file_path.rfind(mapped_path)
                        if idx > 0 and normalized_file_path[idx - 1] == "/":
                            matching_source = src_path
                            break

            if matching_source:
                report.file_coverage[matching_source] = file_data

                # Count lines
                executed = file_data.get("executed_lines", [])
                missing = file_data.get("missing_lines", [])

                report.covered_lines += len(executed)
                report.total_lines += len(executed) + len(missing)

                # Count branches from summary
                summary = file_data.get("summary", {})
                total_branches = summary.get("num_branches", 0)
                covered_branches = summary.get("covered_branches", 0)

                report.total_branches += total_branches
                report.covered_branches += covered_branches

        return report

    async def get_uncovered_segments(self, coverage: CoverageReport | None) -> list[CodeSegment]:
        """Get uncovered code segments sorted by difficulty.

        Args:
            coverage: CoverageReport from measure()

        Returns:
            List of CodeSegment that have uncovered lines
        """
        if coverage is None:
            return []

        segments = []

        for file_path in self.source_paths:
            try:
                segments.extend(await self._get_uncovered_segments_in_file(file_path, coverage))
            except Exception as e:
                logger.warning(f"Failed to get uncovered segments from {file_path}: {e}")
                continue

        # Sort by difficulty (most complex first)
        return sorted(segments, key=lambda s: s.difficulty_score, reverse=True)

    async def _get_uncovered_segments_in_file(
        self, file_path: Path, coverage: CoverageReport
    ) -> list[CodeSegment]:
        """Get uncovered segments from a single file.

        Args:
            file_path: Path to source file
            coverage: CoverageReport with coverage data

        Returns:
            List of CodeSegment with uncovered lines
        """
        try:
            content = file_path.read_text(encoding="utf-8")
            tree = ast.parse(content, filename=str(file_path))
        except (SyntaxError, FileNotFoundError, UnicodeDecodeError) as e:
            raise Exception(f"Failed to parse {file_path}: {e}")

        # Get coverage for this file
        file_cov = coverage.file_coverage.get(file_path) or {}
        missing_lines = set(file_cov.get("missing_lines") or [])  # None 容错

        segments = []
        complexity_calculator = ComplexityCalculator()

        # 嵌套函数排除——uncovered 行属于嵌套函数时只报嵌套（不报外层）
        nested_ranges = []
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                for child in ast.walk(node):
                    if child is not node and isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        s, e = self._get_line_range(child)
                        nested_ranges.append((s, e))

        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
                if node.name.startswith("_"):
                    continue  # 私有/dunder 全部排除

                start_line, end_line = self._get_line_range(node)
                if getattr(node, "decorator_list", None):
                    dec_start = min(
                        d.lineno for d in node.decorator_list
                        if isinstance(d, ast.AST) and getattr(d, "lineno", None)
                    )
                    if dec_start:
                        start_line = min(start_line, dec_start)

                # Find missing lines within this function——排除属于嵌套函数的行
                node_lines = set(range(start_line, end_line + 1))
                uncovered = missing_lines.intersection(node_lines)
                for ns, ne in nested_ranges:
                    if ns > start_line and ne < end_line:  # 嵌套在此函数内
                        uncovered -= set(range(ns, ne + 1))

                if uncovered:  # Has uncovered lines
                    source_code = ast.get_source_segment(content, node)
                    if not source_code:
                        continue

                    cyclomatic = complexity_calculator.calculate_cyclomatic_complexity(node)
                    cognitive = complexity_calculator.calculate_cognitive_complexity(node)

                    segments.append(
                        CodeSegment(
                            file=file_path,
                            name=node.name,
                            start_line=start_line,
                            end_line=end_line,
                            node=node,
                            missing_lines=uncovered,
                            source_code=source_code,
                            cyclomatic_complexity=cyclomatic,
                            cognitive_complexity=cognitive,
                        )
                    )

        return segments

    def _get_line_range(self, node: ast.AST) -> tuple[int, int]:
        """Get line range——缺失/非法回退 (1,1)。真实 AST lineno 从 1 起，0 视为非法。"""
        start = getattr(node, "lineno", None)
        if start is None or not isinstance(start, int) or isinstance(start, bool) or start < 1:
            start = 1
        end = getattr(node, "end_lineno", None)
        if end is None or not isinstance(end, int) or isinstance(end, bool) or end < 1:
            end = start
        if end < start:
            end = start
        return start, end
