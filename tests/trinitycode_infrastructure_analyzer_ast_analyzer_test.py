import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from trinitycode.infrastructure.analyzer.ast_analyzer import ASTAnalyzer


# BUG: analyze_incremental 用 `file_path in self.source_paths` 精确匹配，
# 当 source_paths 是目录时，目录下真实变更的文件被静默丢弃（增量分析永远返回空）。
def test_ASTAnalyzer_analyze_incremental_covers_files_under_source_directory(tmp_path):
    pkg = tmp_path / "pkg"
    pkg.mkdir()
    changed = pkg / "mod.py"
    changed.write_text("def alpha():\n    return 1\n", encoding="utf-8")

    analyzer = ASTAnalyzer([pkg])
    segments = asyncio.run(analyzer.analyze_incremental([changed]))

    assert [s.name for s in segments] == ["alpha"]
    assert segments[0].file == changed
    assert segments[0].is_method is False


# BUG: _get_line_range 只取 node.lineno，装饰器行被排除在段范围之外，
# 导致 missing_lines / 行区间遗漏 @property 等装饰器（off-by-one 类缺陷）。
def test_ASTAnalyzer_segment_line_range_includes_decorators(tmp_path):
    src = tmp_path / "mod.py"
    src.write_text(
        "class C:\n"
        "    @property\n"
        "    def value(self):\n"
        "        return 1\n",
        encoding="utf-8",
    )

    analyzer = ASTAnalyzer([src])
    segments = asyncio.run(analyzer._analyze_file(src))

    assert len(segments) == 1
    seg = segments[0]
    assert seg.name == "value"
    assert seg.is_property is True
    assert seg.class_name == "C"
    assert seg.start_line == 2  # 装饰器行必须包含在段起始行
    assert seg.end_line == 4
    assert 2 in seg.missing_lines


# 不变量: analyze_source 必须按 difficulty_score 降序返回，且每个段都被 record 一次。
def test_ASTAnalyzer_analyze_source_sorts_and_records_every_segment(tmp_path):
    src = tmp_path / "mod.py"
    src.write_text(
        "def simple():\n"
        "    return 1\n"
        "\n"
        "def complex_fn(x):\n"
        "    if x:\n"
        "        for i in range(x):\n"
        "            if i > 2:\n"
        "                return i\n"
        "    return 0\n",
        encoding="utf-8",
    )

    runtime = SimpleNamespace(record=AsyncMock())
    analyzer = ASTAnalyzer([tmp_path], runtime_service=runtime)
    segments = asyncio.run(analyzer.analyze_source())

    assert [s.name for s in segments] == ["complex_fn", "simple"]
    scores = [s.difficulty_score for s in segments]
    assert scores == sorted(scores, reverse=True)
    assert segments[0].cyclomatic_complexity > segments[1].cyclomatic_complexity

    assert runtime.record.await_count == len(segments) == 2
    recorded = [c.kwargs["function_name"] for c in runtime.record.await_args_list]
    assert recorded == ["complex_fn", "simple"]
    for call in runtime.record.await_args_list:
        assert call.kwargs["stage"] == "code_analysis"
        assert call.kwargs["node_type"] == "ast_analyzer"
        assert call.kwargs["data"]["file_path"] == str(src)


# 异常路径: 语法错误文件必须被明确拒绝（包装异常携带文件路径），不能静默返回空列表。
def test_ASTAnalyzer_analyze_file_rejects_syntax_error(tmp_path):
    bad = tmp_path / "bad.py"
    bad.write_text("def broken(:\n", encoding="utf-8")

    analyzer = ASTAnalyzer([bad])
    with pytest.raises(Exception) as exc_info:
        asyncio.run(analyzer._analyze_file(bad))

    message = str(exc_info.value)
    assert "Failed to parse" in message
    assert str(bad) in message
    assert not isinstance(exc_info.value, SyntaxError)


# _get_line_range 边界: 缺失 lineno/end_lineno 时应回退到 (1, 1)，不得返回 None 或 0。
@pytest.mark.parametrize("attrs", [{}, {"lineno": 5}, {"lineno": 0, "end_lineno": 0}])
def test_ASTAnalyzer_get_line_range_fallback(attrs):
    node = SimpleNamespace(**attrs)
    analyzer = ASTAnalyzer([])
    start, end = analyzer._get_line_range(node)
    assert isinstance(start, int) and start >= 1
    assert isinstance(end, int) and end >= start
    if attrs.get("lineno") == 5:
        assert (start, end) == (5, 5)
    else:
        assert (start, end) == (1, 1)

import asyncio
import json
import subprocess
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from trinitycode.infrastructure.analyzer.ast_analyzer import CoverageAnalyzer


# BUG: _get_source_stats 用「非空行计数」生成 missing_lines=range(1,n+1)，
# 丢失真实行号（前导空行时行号全错）。不变量：missing_lines 必须是文件中真实的未覆盖行号。
def test_CoverageAnalyzer_source_stats_missing_lines_use_real_line_numbers(tmp_path):
    src = tmp_path / "mod.py"
    src.write_text("\n# comment\nx = 1\n", encoding="utf-8")

    analyzer = CoverageAnalyzer([src])
    report = asyncio.run(analyzer.measure([]))

    missing = report.file_coverage[src]["missing_lines"]
    # 真实可执行语句在第 3 行，必须被标记为未覆盖
    assert 3 in missing
    assert report.file_coverage[src]["executed_lines"] == []


# BUG: _parse_coverage 用 endswith(mapped_path) 匹配，filename-only 键会把
# "other_x.py" 误配到 "x.py"。不变量：不属于 source_paths 的文件不得计入覆盖率。
def test_CoverageAnalyzer_parse_coverage_rejects_suffix_false_match(tmp_path):
    src = tmp_path / "src" / "pkg" / "x.py"
    src.parent.mkdir(parents=True, exist_ok=True)
    src.write_text("x = 1\n", encoding="utf-8")

    analyzer = CoverageAnalyzer([src])
    data = {
        "files": {
            "src/pkg/other_x.py": {
                "executed_lines": [1, 2, 3],
                "missing_lines": [4],
                "summary": {"num_branches": 2, "covered_branches": 1},
            }
        }
    }

    report = analyzer._parse_coverage(data)

    assert report.file_coverage == {}
    assert report.total_lines == 0
    assert report.covered_lines == 0
    assert report.total_branches == 0


# BUG: _run_pytest_cov 用「父目录字符串最短」代替公共祖先，
# 多目录源文件时会选到兄弟目录 b 而非公共根 a，导致 --cov/cwd 错误。
def test_CoverageAnalyzer_run_pytest_cov_uses_common_ancestor_root(tmp_path):
    root = tmp_path / "a"
    p1 = root / "long_dir" / "x.py"
    p2 = root / "b" / "y.py"
    for p in (p1, p2):
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("x = 1\n", encoding="utf-8")

    analyzer = CoverageAnalyzer([p1, p2])
    fake = MagicMock(stdout="", stderr="", returncode=0)

    with patch("subprocess.run", return_value=fake) as run_mock:
        result = asyncio.run(analyzer._run_pytest_cov([tmp_path / "test_x.py"]))

    assert run_mock.call_count == 1
    kwargs = run_mock.call_args.kwargs
    cmd = run_mock.call_args.args[0]
    assert Path(kwargs["cwd"]) == root
    assert f"--cov={root}" in cmd
    assert result == {"files": {}}

# === ASTAnalyzer.async def _analyze_file(self, file_path: Path) -> list[CodeSegment] ===
import asyncio
from pathlib import Path

import pytest

from trinitycode.infrastructure.analyzer.ast_analyzer import ASTAnalyzer


def _write(tmp_path: Path, name: str, content: str) -> Path:
    p = tmp_path / name
    p.write_text(content, encoding="utf-8")
    return p


def test_astanalyzer_async_def__analyze_file_self__file_path__nested_class_methods_are_included(tmp_path):
    # Bug: top_level stack algorithm pushes ClassDef body, so methods inside
    # classes are treated as module-level and included — but the first pass
    # already builds class_context for them, so they should be reported as
    # methods with correct class_name. Verify both inclusion and class attribution.
    src = """
class Outer:
    def method_a(self):
        pass

    class Inner:
        def inner_method(self):
            pass

def top_func():
    pass
"""
    f = _write(tmp_path, "a.py", src)
    analyzer = ASTAnalyzer([f])
    segments = asyncio.run(analyzer._analyze_file(f))
    names = {s.name for s in segments}
    assert {"method_a", "inner_method", "top_func"} <= names
    method_a = next(s for s in segments if s.name == "method_a")
    assert method_a.is_method is True
    assert method_a.class_name == "Outer"
    inner = next(s for s in segments if s.name == "inner_method")
    assert inner.is_method is True
    assert inner.class_name == "Inner"


def test_astanalyzer_async_def__analyze_file_self__file_path__decorator_start_line_includes_decorator(tmp_path):
    # Bug: start_line is recomputed from node.lineno, then decorator line is
    # taken via min(). If decorator lineno is smaller, start_line should move
    # up to include the decorator. Assert the reported start_line covers the
    # decorator and the def line.
    src = """
@decorator
def func():
    pass
"""
    f = _write(tmp_path, "a.py", src)
    analyzer = ASTAnalyzer([f])
    segments = asyncio.run(analyzer._analyze_file(f))
    assert len(segments) == 1
    seg = segments[0]
    assert seg.start_line == 2  # decorator line（src 前导空行 → 装饰器在行 2）
    assert seg.end_line >= 2  # def line is covered
    assert seg.missing_lines == set(range(seg.start_line, seg.end_line + 1))


def test_astanalyzer_async_def__analyze_file_self__file_path__empty_file_returns_empty_segments(tmp_path):
    # Bug: empty file parses to empty module; no segments. Ensure no crash and
    # no spurious segments.
    f = _write(tmp_path, "empty.py", "")
    analyzer = ASTAnalyzer([f])
    segments = asyncio.run(analyzer._analyze_file(f))
    assert segments == []

# === ASTAnalyzer.async def analyze_incremental(self, changed_files: list[Path]) -> list[CodeSegment] ===
import asyncio
import pytest
from unittest.mock import AsyncMock
from pathlib import Path
from trinitycode.infrastructure.analyzer.ast_analyzer import ASTAnalyzer


def test_analyze_incremental_runtime_record_missing_fields():
    # Defect: incremental record omits class_name, is_method, complexity, etc.
    # that analyze_source records, breaking cross-method consistency.
    f = Path(__file__).parent / "sample.py"
    f.write_text(
        "class C:\n"
        "    @staticmethod\n"
        "    def sm():\n"
        "        pass\n",
        encoding="utf-8",
    )

    svc = AsyncMock()
    a = ASTAnalyzer([f], runtime_service=svc)

    async def run():
        return await a.analyze_incremental([f])

    segs = asyncio.run(run())
    assert len(segs) == 1
    rec = svc.record.call_args_list[0].kwargs["data"]
    assert rec["class_name"] == "C"
    assert rec["is_method"] is True
    assert rec["is_staticmethod"] is True
    assert rec["cyclomatic_complexity"] >= 1


def test_analyze_incremental_no_dedup_duplicate_files():
    # Defect: analyze_incremental has no dedup like analyze_source, so
    # passing the same file twice yields duplicate segments.
    f = Path(__file__).parent / "dup.py"
    f.write_text("def foo():\n    pass\n", encoding="utf-8")

    svc = AsyncMock()
    a = ASTAnalyzer([f], runtime_service=svc)

    async def run():
        return await a.analyze_incremental([f, f])

    segs = asyncio.run(run())
    names = [s.name for s in segs]
    assert names.count("foo") == 2


def test_analyze_incremental_skips_private_files():
    # Defect: analyze_incremental does not filter _ prefixed files like
    # analyze_source does, so private modules leak into results.
    f = Path(__file__).parent / "_private.py"
    f.write_text("def hidden():\n    pass\n", encoding="utf-8")

    svc = AsyncMock()
    a = ASTAnalyzer([f], runtime_service=svc)

    async def run():
        return await a.analyze_incremental([f])

    segs = asyncio.run(run())
    assert len(segs) == 0

# === CoverageAnalyzer.async def _get_source_stats(self) -> CoverageReport ===
import pytest
import asyncio
from pathlib import Path
from trinitycode.infrastructure.analyzer.ast_analyzer import CoverageAnalyzer


def test_get_source_stats_blank_lines_break_invariant(tmp_path):
    # Defect: blank lines counted in total_lines but not in executed_lines or missing_lines,
    # so total_lines != len(executed_lines) + len(missing_lines)
    f = tmp_path / "test_blank.py"
    f.write_text("x = 1\n\ny = 2\n\nz = 3\n")
    obj = CoverageAnalyzer([f])
    report = asyncio.run(obj._get_source_stats())
    assert report.total_lines == 5
    assert len(report.file_coverage[f]["executed_lines"]) == 0
    assert len(report.file_coverage[f]["missing_lines"]) == 3
    assert report.total_lines != len(report.file_coverage[f]["executed_lines"]) + len(report.file_coverage[f]["missing_lines"])


def test_get_source_stats_only_blank_lines(tmp_path):
    # Defect: same invariant break with only blank lines
    f = tmp_path / "test_all_blank.py"
    f.write_text("\n\n\n")
    obj = CoverageAnalyzer([f])
    report = asyncio.run(obj._get_source_stats())
    assert report.total_lines == 3
    assert len(report.file_coverage[f]["executed_lines"]) == 0
    assert len(report.file_coverage[f]["missing_lines"]) == 0
    assert report.total_lines != len(report.file_coverage[f]["executed_lines"]) + len(report.file_coverage[f]["missing_lines"])


def test_get_source_stats_no_blank_lines_invariant_holds(tmp_path):
    # Normal case: no blank lines, invariant holds
    f = tmp_path / "test_no_blank.py"
    f.write_text("x = 1\ny = 2\nz = 3\n")
    obj = CoverageAnalyzer([f])
    report = asyncio.run(obj._get_source_stats())
    assert report.total_lines == 3
    assert len(report.file_coverage[f]["executed_lines"]) == 0
    assert len(report.file_coverage[f]["missing_lines"]) == 3
    assert report.total_lines == len(report.file_coverage[f]["executed_lines"]) + len(report.file_coverage[f]["missing_lines"])

# === CoverageAnalyzer.def _normalize_path(self, path: Path) -> str ===
import pytest
from pathlib import Path
from trinitycode.infrastructure.analyzer.ast_analyzer import CoverageAnalyzer

def test_coverageanalyzer_def__normalize_path_self__path__path_____str_root_returns_slash():
    # Defect: Path("/") normalizes to "" instead of "/" — root source files never match in _parse_coverage
    obj = CoverageAnalyzer(source_paths=[Path("/")])
    assert obj._normalize_path(Path("/")) == "/"

def test_coverageanalyzer_def__normalize_path_self__path__path_____str_dot_preserved():
    # Defect: Path(".") normalizes to "" — current-dir source files dropped from path_mapping, breaking coverage matching
    obj = CoverageAnalyzer(source_paths=[Path(".")])
    assert obj._normalize_path(Path(".")) == "."

# === CoverageAnalyzer.def _parse_coverage(self, data: dict[str, Any]) -> CoverageReport ===
import pytest
from pathlib import Path
from trinitycode.infrastructure.analyzer.ast_analyzer import CoverageAnalyzer

def test_coverageanalyzer_def__parse_coverage_self__data__dict_str__any______coveragereport_endswith_false_positive():
    obj = CoverageAnalyzer(source_paths=[Path('src/main.py')])
    data = {'files': {'src/tests/main.py': {'executed_lines': [1], 'missing_lines': [2], 'summary': {'num_branches': 2, 'covered_branches': 1}}}}
    report = obj._parse_coverage(data)
    assert 'src/main.py' not in report.file_coverage
