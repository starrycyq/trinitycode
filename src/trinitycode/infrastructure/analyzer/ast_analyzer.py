"""AST-based code analyzer for TrinityCode v3.2.0.

This module provides AST-based code analysis functionality.
All methods are async and support incremental analysis.
"""

from __future__ import annotations

import ast
import json
import logging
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
        """Initialize analyzer with source paths.

        Args:
            source_paths: List of source file paths to analyze
            runtime_service: Runtime context service for recording analysis results
        """
        self.source_paths = source_paths
        self.complexity_calculator = ComplexityCalculator()
        self.runtime_service = runtime_service

    async def analyze_source(self) -> list[CodeSegment]:
        """Analyze source files and extract all functions.

        Returns:
            List of CodeSegment objects representing functions/methods
        """
        segments = []

        for source_path in self.source_paths:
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
                try:
                    segments.extend(await self._analyze_file(source_path))
                except Exception as e:
                    logger.warning(f"Failed to analyze {source_path}: {e}")
                    continue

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

        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
                if node.name.startswith("_") and not node.name.startswith("__"):
                    continue

                source_code = ast.get_source_segment(content, node)
                if not source_code:
                    continue

                cyclomatic = self.complexity_calculator.calculate_cyclomatic_complexity(node)
                cognitive = self.complexity_calculator.calculate_cognitive_complexity(node)

                start_line, end_line = self._get_line_range(node)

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
        """Get line range for an AST node.

        Args:
            node: AST node

        Returns:
            Tuple of (start_line, end_line)
        """
        start = getattr(node, "lineno", 1) or 1
        end = getattr(node, "end_lineno", start) or start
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
            if file_path in self.source_paths:
                try:
                    segments.extend(await self._analyze_file(file_path))
                except Exception as e:
                    logger.warning(f"Failed to analyze {file_path}: {e}")
                    continue

        # Sort by difficulty
        segments.sort(key=lambda s: s.difficulty_score, reverse=True)
        return segments


class CoverageAnalyzer:
    """Coverage analyzer using pytest-cov."""

    def __init__(self, source_paths: list[Path]) -> None:
        """Initialize analyzer with source paths.

        Args:
            source_paths: List of source file paths to measure coverage for
        """
        self.source_paths = source_paths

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
                lines = len([line for line in content.split("\n") if line.strip()])
                report.total_lines += lines
                # All lines are uncovered without tests
                report.file_coverage[file_path] = {
                    "executed_lines": [],
                    "missing_lines": list(range(1, lines + 1)),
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
        # Detect source root directory
        if not self.source_paths:
            return {"files": {}}

        source_root = self.source_paths[0].parent
        for p in self.source_paths:
            if len(str(p.parent)) < len(str(source_root)):
                source_root = p.parent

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
        """Normalize path for matching.

        Args:
            path: Path to normalize

        Returns:
            Normalized path string
        """
        return str(path).replace("\\", "/")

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

            # Find matching source file
            matching_source = None
            for mapped_path, src_path in path_mapping.items():
                if normalized_file_path == mapped_path or normalized_file_path.endswith(
                    mapped_path
                ):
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
        file_cov = coverage.file_coverage.get(file_path, {})
        missing_lines = set(file_cov.get("missing_lines", []))

        segments = []
        complexity_calculator = ComplexityCalculator()

        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
                if node.name.startswith("_") and not node.name.startswith("__"):
                    continue

                # Get line range
                start_line, end_line = self._get_line_range(node)

                # Find missing lines within this function
                node_lines = set(range(start_line, end_line + 1))
                uncovered = missing_lines.intersection(node_lines)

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
        """Get line range for an AST node.

        Args:
            node: AST node

        Returns:
            Tuple of (start_line, end_line)
        """
        start = getattr(node, "lineno", 1) or 1
        end = getattr(node, "end_lineno", start) or start
        return start, end
