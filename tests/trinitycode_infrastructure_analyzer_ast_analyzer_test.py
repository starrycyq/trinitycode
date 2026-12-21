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

# === ASTAnalyzer.def analyze_source(self) ===
import asyncio

import pytest
from unittest.mock import AsyncMock, Mock

from trinitycode.infrastructure.analyzer.ast_analyzer import ASTAnalyzer


def test_astanalyzer_def_analyze_source_self__dunder_methods_are_not_filtered(tmp_path):
    # 缺陷: 过滤条件 `startswith("_") and not startswith("__")` 放行了 __init__ 等 dunder 方法，
    # 与"跳过私有方法"的意图相反。业务期望: 任何以 _ 开头的函数（含 dunder）都应被排除。
    src = tmp_path / "m.py"
    src.write_text(
        "class A:\n"
        "    def __init__(self):\n"
        "        pass\n"
        "    def _private(self):\n"
        "        pass\n"
        "    def public(self):\n"
        "        pass\n"
    )
    analyzer = ASTAnalyzer([src])
    segments = asyncio.run(analyzer.analyze_source())
    names = [s.name for s in segments]
    assert "__init__" not in names  # dunder 应被排除
    assert "_private" not in names  # 私有方法应被排除
    assert "public" in names  # 公开方法保留
    assert len(segments) == 1


def test_astanalyzer_def_analyze_source_self__duplicate_paths_produce_duplicate_segments(tmp_path):
    # 缺陷: source_paths 含重复路径时，同一文件被分析多次，产生重复段。
    # 业务期望: 每个文件只分析一次，segments 不应重复。
    src = tmp_path / "m.py"
    src.write_text("def f():\n    return 1\n")
    analyzer = ASTAnalyzer([src, src])
    segments = asyncio.run(analyzer.analyze_source())
    assert len(segments) == 1  # 期望去重，而非返回 2 个重复段


def test_astanalyzer_def_analyze_source_self__private_module_direct_path_is_still_analyzed(tmp_path):
    # 缺陷: 目录遍历时跳过 _ 前缀文件，但直接传入 _ 前缀文件路径时不跳过，行为不一致。
    # 业务期望: 无论目录还是直接路径，_ 前缀模块都应被拒绝。
    src = tmp_path / "_hidden.py"
    src.write_text("def hidden():\n    return 1\n")
    analyzer = ASTAnalyzer([src])
    segments = asyncio.run(analyzer.analyze_source())
    assert segments == []  # 期望私有模块被拒绝，而非返回 hidden 段


def test_astanalyzer_def_analyze_source_self__records_every_segment_to_runtime_service(tmp_path):
    # 正常路径契约: runtime_service 存在时，每个段都应被 record 一次，且携带正确的阶段/数据。
    src = tmp_path / "m.py"
    src.write_text("def f():\n    return 1\n")
    svc = Mock()
    svc.record = AsyncMock()
    analyzer = ASTAnalyzer([src], runtime_service=svc)
    segments = asyncio.run(analyzer.analyze_source())
    assert len(segments) == 1
    assert svc.record.await_count == 1
    kwargs = svc.record.await_args.kwargs
    assert kwargs["stage"] == "code_analysis"
    assert kwargs["node_type"] == "ast_analyzer"
    assert kwargs["data"]["function_name"] == "f"
    assert kwargs["data"]["file_path"] == str(src)
    assert kwargs["function_name"] == "f"

# === ASTAnalyzer.def _analyze_file(self, file_path: Path) ===
import ast
import asyncio
import textwrap
from pathlib import Path
import pytest
from trinitycode.infrastructure.analyzer.ast_analyzer import ASTAnalyzer

def _write_py(tmp_path: Path, name: str, source: str) -> Path:
    p = tmp_path / name
    p.write_text(textwrap.dedent(source), encoding='utf-8')
    return p

def test_analyze_file_nested_function_inside_function_is_not_top_level(tmp_path):
    analyzer = ASTAnalyzer(source_paths=[])
    f = _write_py(tmp_path, 'mod.py', '\n    def outer():\n        def inner():\n            pass\n        return inner\n    ')
    segments = asyncio.run(analyzer._analyze_file(f))
    names = [s.name for s in segments]
    assert 'outer' in names
    assert 'inner' not in names

def test_analyze_file_private_method_excluded_but_dunder_included(tmp_path):
    analyzer = ASTAnalyzer(source_paths=[])
    f = _write_py(tmp_path, 'mod.py', '\n    class Foo:\n        def _private(self):\n            pass\n        def __init__(self):\n            pass\n    ')
    segments = asyncio.run(analyzer._analyze_file(f))
    names = [s.name for s in segments]
    assert '__init__' in names
    assert '_private' not in names

def test_analyze_file_method_decorator_detection(tmp_path):
    analyzer = ASTAnalyzer(source_paths=[])
    f = _write_py(tmp_path, 'mod.py', '\n    class Bar:\n        @property\n        def val(self):\n            return 1\n        @staticmethod\n        def helper():\n            pass\n        @classmethod\n        def cls_method(cls):\n            pass\n    ')
    segments = asyncio.run(analyzer._analyze_file(f))
    by_name = {s.name: s for s in segments}
    assert by_name['val'].is_property is True
    assert by_name['helper'].is_staticmethod is True
    assert by_name['cls_method'].is_classmethod is True

def test_analyze_file_missing_lines_covers_full_range(tmp_path):
    analyzer = ASTAnalyzer(source_paths=[])
    f = _write_py(tmp_path, 'mod.py', '\n    def func(a,\n             b):\n        return a + b\n    ')
    segments = asyncio.run(analyzer._analyze_file(f))
    seg = segments[0]
    assert seg.missing_lines == set(range(seg.start_line, seg.end_line + 1))

def test_analyze_file_class_name_set_for_methods(tmp_path):
    analyzer = ASTAnalyzer(source_paths=[])
    f = _write_py(tmp_path, 'mod.py', '\n    class MyClass:\n        def method(self):\n            pass\n    ')
    segments = asyncio.run(analyzer._analyze_file(f))
    seg = segments[0]
    assert seg.class_name == 'MyClass'
    assert seg.is_method is True

def test_analyze_file_top_level_function_has_no_class(tmp_path):
    analyzer = ASTAnalyzer(source_paths=[])
    f = _write_py(tmp_path, 'mod.py', '\n    def top_level():\n        pass\n    ')
    segments = asyncio.run(analyzer._analyze_file(f))
    seg = segments[0]
    assert seg.class_name is None
    assert seg.is_method is False

def test_analyze_file_nested_class_method_class_name(tmp_path):
    analyzer = ASTAnalyzer(source_paths=[])
    f = _write_py(tmp_path, 'mod.py', '\n    class Outer:\n        class Inner:\n            def deep(self):\n                pass\n    ')
    segments = asyncio.run(analyzer._analyze_file(f))
    by_name = {s.name: s for s in segments}
    assert 'deep' in by_name
    assert by_name['deep'].class_name == 'Inner'
    assert by_name['deep'].is_method is True

# === ASTAnalyzer.def _get_line_range(self, node: ast.AST) ===
import ast
import pytest
from unittest.mock import MagicMock
from trinitycode.infrastructure.analyzer.ast_analyzer import ASTAnalyzer


def test_get_line_range_preserves_zero_lineno():
    # Bug: `getattr(node, "lineno", 1) or 1` — the `or 1` replaces lineno=0 with 1.
    # Business logic: if the attribute exists (even if value is 0), use the actual value.
    analyzer = ASTAnalyzer(source_paths=[])
    node = MagicMock()
    node.lineno = 0
    node.end_lineno = 5
    start, end = analyzer._get_line_range(node)
    assert start == 0  # Should preserve 0, not silently replace with 1


def test_get_line_range_preserves_zero_end_lineno():
    # Bug: `getattr(node, "end_lineno", start) or start` — the `or start` replaces end_lineno=0 with start.
    # Business logic: if end_lineno exists (even if 0), use the actual value.
    analyzer = ASTAnalyzer(source_paths=[])
    node = MagicMock()
    node.lineno = 3
    node.end_lineno = 0
    start, end = analyzer._get_line_range(node)
    assert end == 0  # Should preserve 0, not silently replace with start


def test_get_line_range_validates_end_ge_start():
    # Bug: no validation that end_lineno >= lineno; returns invalid range (end < start).
    # Business logic: end_line must never be less than start_line.
    analyzer = ASTAnalyzer(source_paths=[])
    node = MagicMock()
    node.lineno = 10
    node.end_lineno = 5
    start, end = analyzer._get_line_range(node)
    assert end >= start  # Should raise or clamp, not return an inverted range

# === ASTAnalyzer.def analyze_incremental(self, changed_files: list[Path]) ===
import asyncio
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from trinitycode.infrastructure.analyzer.ast_analyzer import ASTAnalyzer


def _make_pkg(tmp_path: Path) -> Path:
    pkg = tmp_path / "pkg"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "mod.py").write_text(
        "def public_fn(a, b):\n"
        "    if a > b:\n"
        "        return a\n"
        "    return b\n",
        encoding="utf-8",
    )
    return pkg


def test_analyze_incremental_file_under_source_dir_is_analyzed(tmp_path):
    # Bug: analyze_incremental uses exact membership (file_path in source_paths),
    # so a changed file under a directory source_path is silently dropped,
    # even though analyze_source supports directory source_paths via rglob.
    pkg = _make_pkg(tmp_path)
    analyzer = ASTAnalyzer(source_paths=[pkg])
    segments = asyncio.run(analyzer.analyze_incremental([pkg / "mod.py"]))
    assert len(segments) == 1
    assert segments[0].name == "public_fn"
    assert segments[0].file == pkg / "mod.py"


def test_analyze_incremental_records_to_runtime_service(tmp_path):
    # Bug: analyze_source records every segment to runtime_service, but
    # analyze_incremental never records — incremental results are lost.
    pkg = _make_pkg(tmp_path)
    runtime = AsyncMock()
    analyzer = ASTAnalyzer(source_paths=[pkg], runtime_service=runtime)
    asyncio.run(analyzer.analyze_incremental([pkg / "mod.py"]))
    runtime.record.assert_awaited_once()
    _, kwargs = runtime.record.call_args
    assert kwargs["stage"] == "code_analysis"
    assert kwargs["node_type"] == "ast_analyzer"
    assert kwargs["function_name"] == "public_fn"


def test_analyze_incremental_analyzes_changed_file_outside_source_paths(tmp_path):
    # Bug: changed files not exactly present in source_paths are silently dropped
    # with no warning or error. Docstring contract: "Analyze only changed files for
    # incremental updates" — the filter silently violates that contract.
    other = tmp_path / "other_mod.py"
    other.write_text("def helper(x):\n    return x + 1\n", encoding="utf-8")
    analyzer = ASTAnalyzer(source_paths=[_make_pkg(tmp_path)])
    segments = asyncio.run(analyzer.analyze_incremental([other]))
    assert len(segments) == 1
    assert segments[0].name == "helper"

# === CoverageAnalyzer.def __init__(self, source_paths: list[Path]) ===
import pytest
from pathlib import Path
from trinitycode.infrastructure.analyzer.ast_analyzer import CoverageAnalyzer

def test_CoverageAnalyzer_def___init___self__source_paths__list_path___defensive_copy():
    original = [Path('src/a.py'), Path('src/b.py')]
    analyzer = CoverageAnalyzer(source_paths=original)
    original.append(Path('src/c.py'))
    assert len(analyzer.source_paths) == 2
    assert analyzer.source_paths == [Path('src/a.py'), Path('src/b.py')]

# === CoverageAnalyzer.def _get_source_stats(self) ===
import asyncio
from pathlib import Path

import pytest

from trinitycode.infrastructure.analyzer.ast_analyzer import CoverageAnalyzer


def test_get_source_stats_missing_lines_use_actual_file_line_numbers(tmp_path):
    # Bug: missing_lines uses sequential count of non-blank lines (1..N)
    # instead of actual file line numbers. A file with blank lines
    # interspersed gets wrong line numbers — e.g. lines 1,2,4,5 become [1,2,3,4].
    src_file = tmp_path / "mod.py"
    src_file.write_text("def foo():\n    pass\n\ndef bar():\n    pass\n", encoding="utf-8")

    analyzer = CoverageAnalyzer([src_file])
    report = asyncio.run(analyzer._get_source_stats())

    # Non-blank lines are at actual file lines 1, 2, 4, 5
    # Bug: code produces [1, 2, 3, 4] instead of [1, 2, 4, 5]
    assert report.file_coverage[src_file]["missing_lines"] == [1, 2, 4, 5]


def test_get_source_stats_empty_file(tmp_path):
    # An empty file should produce zero total_lines and empty missing_lines.
    src_file = tmp_path / "empty.py"
    src_file.write_text("", encoding="utf-8")

    analyzer = CoverageAnalyzer([src_file])
    report = asyncio.run(analyzer._get_source_stats())

    assert report.total_lines == 0
    assert report.file_coverage[src_file]["missing_lines"] == []
    assert report.file_coverage[src_file]["executed_lines"] == []


def test_get_source_stats_skips_unreadable_file_but_processes_valid_ones(tmp_path):
    # A non-existent file (OSError) should be silently skipped,
    # but valid files in the same list must still be processed.
    missing_file = tmp_path / "nonexistent.py"
    valid_file = tmp_path / "valid.py"
    valid_file.write_text("x = 1\n", encoding="utf-8")

    analyzer = CoverageAnalyzer([missing_file, valid_file])
    report = asyncio.run(analyzer._get_source_stats())

    assert missing_file not in report.file_coverage
    assert valid_file in report.file_coverage
    assert report.total_lines == 1
    assert report.file_coverage[valid_file]["missing_lines"] == [1]

# === CoverageAnalyzer.def _normalize_path(self, path: Path) ===
from pathlib import Path, PosixPath

import pytest

from trinitycode.infrastructure.analyzer.ast_analyzer import CoverageAnalyzer


def test_CoverageAnalyzer_def__normalize_path_self__path__Path__converts_backslashes():
    # 正常路径不变量: 平台分隔符应统一转换为 "/"（此用例当前通过，作为基线）
    analyzer = CoverageAnalyzer([])
    result = analyzer._normalize_path(Path("src\\mod.py"))
    assert result == "src/mod.py"


def test_CoverageAnalyzer_def__normalize_path_self__path__Path__rejects_none_input():
    # 缺陷: None 被静默接受，str(None) -> "None" 会作为键污染 path_mapping；
    # 业务逻辑要求非法输入（None）必须被拒绝，而不是返回垃圾字符串
    analyzer = CoverageAnalyzer([])
    with pytest.raises(TypeError):
        analyzer._normalize_path(None)
    # 显式断言：确认 None 不会返回任何字符串（防止静默通过）
    try:
        result = analyzer._normalize_path(None)
        assert result is None or result == "", "None input should be rejected, not returned as string"
    except TypeError:
        pass  # 期望的行为：抛出 TypeError


def test_CoverageAnalyzer_def__normalize_path_self__path__Path__preserves_backslash_in_filename():
    # 缺陷: 无差别 replace("\\", "/") 会篡改 POSIX 下合法包含反斜杠的文件名；
    # 正确行为应等价于 path.as_posix()——只转换平台分隔符，不改文件名本身
    analyzer = CoverageAnalyzer([])
    p = PosixPath("src\\module.py")  # POSIX 下反斜杠是文件名的一部分
    result = analyzer._normalize_path(p)
    assert result == p.as_posix()


def test_CoverageAnalyzer_def__normalize_path_self__path__Path__resolves_dotdot_for_matching():
    # 缺陷: 归一化未消除 ".."，同一文件的两种写法（src/../src/mod.py 与
    # src/mod.py）归一化结果不同，破坏"用于匹配"的核心不变量——
    # 指同一文件的路径必须归一到同一字符串
    analyzer = CoverageAnalyzer([])
    result = analyzer._normalize_path(Path("src/../src/mod.py"))
    assert result == "src/mod.py"

# === CoverageAnalyzer.def _parse_coverage(self, data: dict[str, Any]) ===
import pytest
from pathlib import Path
from trinitycode.infrastructure.analyzer.ast_analyzer import CoverageAnalyzer


def test_parse_coverage_src_directory_empty_rel_path():
    # Bug: When source_path is a directory named "src", rel_path becomes "",
    # and endswith("") matches ALL files in coverage data, causing false matches.
    analyzer = CoverageAnalyzer(source_paths=[Path("/project/src")])

    data = {
        "files": {
            "/project/src/utils.py": {
                "executed_lines": [1, 2, 3],
                "missing_lines": [4, 5],
                "summary": {"num_branches": 2, "covered_branches": 1},
            },
            "/project/src/helpers.py": {
                "executed_lines": [1],
                "missing_lines": [2, 3],
                "summary": {"num_branches": 0, "covered_branches": 0},
            },
            "/project/tests/test_utils.py": {
                "executed_lines": [1],
                "missing_lines": [],
                "summary": {"num_branches": 0, "covered_branches": 0},
            },
        }
    }

    report = analyzer._parse_coverage(data)

    # Source is a directory, not a file — no coverage data should match
    assert len(report.file_coverage) == 0


def test_parse_coverage_endswith_false_positive_filename():
    # Bug: endswith(mapped_path) with filename-only key causes false positives.
    # Source "src/utils.py" maps filename "utils.py".
    # Coverage file "tests/utils.py" incorrectly matches via endswith("utils.py").
    analyzer = CoverageAnalyzer(source_paths=[Path("src/utils.py")])

    data = {
        "files": {
            "tests/utils.py": {
                "executed_lines": [1, 2],
                "missing_lines": [3],
                "summary": {"num_branches": 0, "covered_branches": 0},
            },
        }
    }

    report = analyzer._parse_coverage(data)

    # "tests/utils.py" should NOT match source "src/utils.py"
    assert len(report.file_coverage) == 0


def test_parse_coverage_endswith_false_positive_substring():
    # Bug: endswith can match files that merely end with the source filename.
    # Source "src/utils.py" maps filename "utils.py".
    # Coverage file "src/utils_extra.py" incorrectly matches via endswith("utils.py").
    analyzer = CoverageAnalyzer(source_paths=[Path("src/utils.py")])

    data = {
        "files": {
            "src/utils_extra.py": {
                "executed_lines": [1],
                "missing_lines": [],
                "summary": {"num_branches": 0, "covered_branches": 0},
            },
        }
    }

    report = analyzer._parse_coverage(data)

    # "src/utils_extra.py" should NOT match source "src/utils.py"
    assert len(report.file_coverage) == 0

# === CoverageAnalyzer.def get_uncovered_segments(self, coverage: CoverageReport | None) ===
import asyncio
import ast
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

from trinitycode.infrastructure.analyzer.ast_analyzer import CoverageAnalyzer


class _MockCodeSegment:
    """Minimal CodeSegment stand-in for testing."""

    def __init__(self, **kwargs):
        for k, v in kwargs.items():
            setattr(self, k, v)

    @property
    def difficulty_score(self):
        return self.cyclomatic_complexity + self.cognitive_complexity


class _MockCoverageReport:
    """Minimal CoverageReport stand-in for testing."""

    def __init__(self, file_coverage=None):
        self.file_coverage = file_coverage or {}


def test_CoverageAnalyzer_def_get_uncovered_segments_self__coverage__CoverageReport___None__skips_dunder_methods(tmp_path):
    # Bug: condition `startswith("_") and not startswith("__")` skips _private
    # but includes dunder methods like __init__. Business logic: all private
    # (underscore-prefixed) methods should be excluded.
    source = tmp_path / "mod.py"
    source.write_text(
        "class Foo:\n"
        "    def __init__(self):\n"
        "        self.x = 1\n"
        "    def public(self):\n"
        "        return 2\n"
    )
    coverage = _MockCoverageReport({source: {"missing_lines": [2, 3, 4, 5]}})
    analyzer = CoverageAnalyzer([source])
    with patch("trinitycode.infrastructure.analyzer.ast_analyzer.ComplexityCalculator") as mock_calc, \
         patch("trinitycode.infrastructure.analyzer.ast_analyzer.CodeSegment", _MockCodeSegment):
        mock_calc.return_value.calculate_cyclomatic_complexity.return_value = 1
        mock_calc.return_value.calculate_cognitive_complexity.return_value = 1
        segments = asyncio.run(analyzer.get_uncovered_segments(coverage))
    names = [s.name for s in segments]
    assert "__init__" not in names, f"dunder __init__ should be skipped: {names}"
    assert "public" in names


def test_CoverageAnalyzer_def_get_uncovered_segments_self__coverage__CoverageReport___None__nested_no_duplicate(tmp_path):
    # Bug: ast.walk visits both outer and inner functions, producing overlapping
    # segments. Business logic: only innermost function should be reported.
    source = tmp_path / "mod.py"
    source.write_text(
        "def outer():\n"
        "    def inner():\n"
        "        x = 1\n"
        "        y = 2\n"
        "    inner()\n"
    )
    coverage = _MockCoverageReport({source: {"missing_lines": [2, 3, 4, 5]}})
    analyzer = CoverageAnalyzer([source])
    with patch("trinitycode.infrastructure.analyzer.ast_analyzer.ComplexityCalculator") as mock_calc, \
         patch("trinitycode.infrastructure.analyzer.ast_analyzer.CodeSegment", _MockCodeSegment):
        mock_calc.return_value.calculate_cyclomatic_complexity.return_value = 1
        mock_calc.return_value.calculate_cognitive_complexity.return_value = 1
        segments = asyncio.run(analyzer.get_uncovered_segments(coverage))
    names = [s.name for s in segments]
    assert "outer" not in names, f"outer should not be reported when uncovered lines are in nested function: {names}"
    assert "inner" in names


def test_CoverageAnalyzer_def_get_uncovered_segments_self__coverage__CoverageReport___None__returns_empty_for_none():
    # Invariant: None coverage must return empty list, not raise.
    analyzer = CoverageAnalyzer([])
    result = asyncio.run(analyzer.get_uncovered_segments(None))
    assert result == []


def test_CoverageAnalyzer_def_get_uncovered_segments_self__coverage__CoverageReport___None__sorted_descending(tmp_path):
    # Invariant: segments must be sorted by difficulty_score descending.
    source = tmp_path / "mod.py"
    source.write_text(
        "def simple():\n"
        "    return 1\n"
        "def complex_fn(a, b):\n"
        "    if a:\n"
        "        if b:\n"
        "            return 1\n"
        "    return 0\n"
    )
    coverage = _MockCoverageReport({source: {"missing_lines": [1, 2, 3, 4, 5, 6, 7]}})
    analyzer = CoverageAnalyzer([source])
    with patch("trinitycode.infrastructure.analyzer.ast_analyzer.ComplexityCalculator") as mock_calc, \
         patch("trinitycode.infrastructure.analyzer.ast_analyzer.CodeSegment", _MockCodeSegment):
        mock_calc.return_value.calculate_cyclomatic_complexity.side_effect = lambda node: 5
        mock_calc.return_value.calculate_cognitive_complexity.side_effect = lambda node: 3
        segments = asyncio.run(analyzer.get_uncovered_segments(coverage))
    assert len(segments) >= 2
    for i in range(len(segments) - 1):
        assert segments[i].difficulty_score >= segments[i + 1].difficulty_score


def test_CoverageAnalyzer_def_get_uncovered_segments_self__coverage__CoverageReport___None__file_not_in_coverage_skipped(tmp_path):
    # Invariant: files with no coverage entry should produce no segments.
    source = tmp_path / "mod.py"
    source.write_text(
        "def foo():\n"
        "    return 1\n"
    )
    coverage = _MockCoverageReport({})  # no entry for this file
    analyzer = CoverageAnalyzer([source])
    with patch("trinitycode.infrastructure.analyzer.ast_analyzer.ComplexityCalculator") as mock_calc, \
         patch("trinitycode.infrastructure.analyzer.ast_analyzer.CodeSegment", _MockCodeSegment):
        mock_calc.return_value.calculate_cyclomatic_complexity.return_value = 1
        mock_calc.return_value.calculate_cognitive_complexity.return_value = 1
        segments = asyncio.run(analyzer.get_uncovered_segments(coverage))
    assert segments == []


def test_CoverageAnalyzer_def_get_uncovered_segments_self__coverage__CoverageReport___None__syntax_error_skipped(tmp_path):
    # Invariant: unparseable files should be skipped, not crash the whole run.
    source = tmp_path / "bad.py"
    source.write_text("def broken(:\n    pass\n")
    good = tmp_path / "good.py"
    good.write_text("def ok():\n    return 1\n")
    coverage = _MockCoverageReport({
        source: {"missing_lines": [1, 2]},
        good: {"missing_lines": [1, 2]},
    })
    analyzer = CoverageAnalyzer([source, good])
    with patch("trinitycode.infrastructure.analyzer.ast_analyzer.ComplexityCalculator") as mock_calc, \
         patch("trinitycode.infrastructure.analyzer.ast_analyzer.CodeSegment", _MockCodeSegment):
        mock_calc.return_value.calculate_cyclomatic_complexity.return_value = 1
        mock_calc.return_value.calculate_cognitive_complexity.return_value = 1
        segments = asyncio.run(analyzer.get_uncovered_segments(coverage))
    names = [s.name for s in segments]
    assert "ok" in names
    assert len(segments) == 1

# === CoverageAnalyzer.def _get_uncovered_segments_in_file(self, file_path: Path, coverage: CoverageReport) ===
import asyncio
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from trinitycode.infrastructure.analyzer.ast_analyzer import CoverageAnalyzer


@patch("trinitycode.infrastructure.analyzer.ast_analyzer.CodeSegment")
@patch("trinitycode.infrastructure.analyzer.ast_analyzer.ComplexityCalculator")
def test_decorator_lines_excluded_from_segment_range(mock_calc, mock_seg, tmp_path):
    # Defect: _get_line_range uses node.lineno, which for a decorated function
    # points at the 'def' line, not the decorator. Coverage tools attribute
    # decorator lines to the function, so uncovered decorator lines are silently
    # dropped. Business expectation: segment must span decorators too.
    src = tmp_path / "mod.py"
    src.write_text(
        "def deco(func):\n"
        "    return func\n"
        "\n"
        "@deco\n"
        "def target():\n"
        "    return 1\n",
        encoding="utf-8",
    )
    analyzer = CoverageAnalyzer([src])
    coverage = SimpleNamespace(file_coverage={src: {"missing_lines": [4]}})

    segments = asyncio.run(analyzer._get_uncovered_segments_in_file(src, coverage))

    assert len(segments) == 1
    seg = segments[0]
    assert seg.start_line == 4  # decorator line, not the 'def' on line 5
    assert 4 in seg.missing_lines


@patch("trinitycode.infrastructure.analyzer.ast_analyzer.CodeSegment")
@patch("trinitycode.infrastructure.analyzer.ast_analyzer.ComplexityCalculator")
def test_nested_function_double_counts_uncovered_lines(mock_calc, mock_seg, tmp_path):
    # Defect: ast.walk visits nested functions; the outer function's line range
    # includes the inner function's lines, so an uncovered inner line is reported
    # in BOTH the outer and inner segments (double counting). Business expectation:
    # uncovered lines belong to the innermost enclosing function only.
    src = tmp_path / "mod.py"
    src.write_text(
        "def outer():\n"
        "    def inner():\n"
        "        return 1\n"
        "    return inner()\n",
        encoding="utf-8",
    )
    analyzer = CoverageAnalyzer([src])
    coverage = SimpleNamespace(file_coverage={src: {"missing_lines": [3]}})

    segments = asyncio.run(analyzer._get_uncovered_segments_in_file(src, coverage))

    inner = [s for s in segments if s.name == "inner"]
    outer = [s for s in segments if s.name == "outer"]
    assert len(inner) == 1
    assert 3 in inner[0].missing_lines
    # outer must not duplicate the inner function's uncovered line
    assert not outer or 3 not in outer[0].missing_lines


@patch("trinitycode.infrastructure.analyzer.ast_analyzer.CodeSegment")
@patch("trinitycode.infrastructure.analyzer.ast_analyzer.ComplexityCalculator")
def test_missing_lines_none_does_not_crash(mock_calc, mock_seg, tmp_path):
    # Defect: file_cov.get("missing_lines", []) returns None (not the default)
    # when the key exists with a None value; set(None) raises TypeError.
    # Business expectation: a null missing_lines must be treated as empty.
    src = tmp_path / "mod.py"
    src.write_text("def f():\n    return 1\n", encoding="utf-8")
    analyzer = CoverageAnalyzer([src])
    coverage = SimpleNamespace(file_coverage={src: {"missing_lines": None}})

    segments = asyncio.run(analyzer._get_uncovered_segments_in_file(src, coverage))
    assert segments == []

# === CoverageAnalyzer.def _get_line_range(self, node: ast.AST) ===
import ast
import pytest
from trinitycode.infrastructure.analyzer.ast_analyzer import CoverageAnalyzer


def _make_function_node(lineno=1, end_lineno=2):
    """Create a FunctionDef AST node from source, then override line numbers."""
    source = "def test_func():\n    pass\n"
    tree = ast.parse(source)
    node = tree.body[0]
    node.lineno = lineno
    node.end_lineno = end_lineno
    return node


def test_coverage_analyzer_get_line_range_normal():
    # 不变量: 正常 AST 节点应返回正确的 (start, end) 行号范围
    analyzer = CoverageAnalyzer(source_paths=[])
    node = _make_function_node(lineno=1, end_lineno=2)
    start, end = analyzer._get_line_range(node)
    assert start == 1
    assert end == 2


def test_coverage_analyzer_get_line_range_lineno_zero():
    # 缺陷: getattr(node, "lineno", 1) or 1 将 lineno=0 视为 falsy 并覆盖为 1
    # 业务逻辑: lineno=0 是有效数据，应原样返回，不应被 or 1 覆盖
    analyzer = CoverageAnalyzer(source_paths=[])
    node = _make_function_node(lineno=0, end_lineno=2)
    start, end = analyzer._get_line_range(node)
    assert start == 0  # 期望 0，实际返回 1（bug: `or 1` 把 falsy 的 0 当成缺失）


def test_coverage_analyzer_get_line_range_end_lineno_zero():
    # 缺陷: getattr(node, "end_lineno", start) or start 将 end_lineno=0 视为 falsy 并覆盖为 start
    # 业务逻辑: end_lineno=0 是有效数据，应原样返回，不应被 or start 覆盖
    analyzer = CoverageAnalyzer(source_paths=[])
    node = _make_function_node(lineno=1, end_lineno=0)
    start, end = analyzer._get_line_range(node)
    assert end == 0  # 期望 0，实际返回 1（bug: `or start` 把 falsy 的 0 当成缺失）
