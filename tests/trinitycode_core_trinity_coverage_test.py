# === run_suite_coverage ===
import tempfile
from pathlib import Path
from unittest.mock import patch
from trinitycode.core.trinity.coverage import run_suite_coverage


def test_run_suite_coverage_no_duplicate_test_files():
    # Bug: test_*.py and *_test.py globs overlap (e.g. test_test.py matches both),
    # causing the same file to be collected twice, inflating coverage measurement.
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        tests_dir = root / "tests"
        tests_dir.mkdir()
        (tests_dir / "test_test.py").write_text("# test")
        (tests_dir / "normal_test.py").write_text("# test")

        captured = {}
        def fake_run(root, test_files, cov_json):
            captured["test_files"] = list(test_files)
            return {"total_pct": 100.0}, None

        with patch("trinitycode.core.trinity.coverage._run_pytest_coverage", side_effect=fake_run):
            result = run_suite_coverage(root)

        names = [Path(f).name for f in captured["test_files"]]
        assert names.count("test_test.py") == 1
        assert names.count("normal_test.py") == 1


def test_run_suite_coverage_multiple_overlapping_files():
    # Bug variant: multiple files matching both glob patterns should each appear once.
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        tests_dir = root / "tests"
        tests_dir.mkdir()
        for name in ["test_test.py", "test_deep_test.py", "test_a_test.py"]:
            (tests_dir / name).write_text("# test")

        captured = {}
        def fake_run(root, test_files, cov_json):
            captured["test_files"] = list(test_files)
            return {"total_pct": 100.0}, None

        with patch("trinitycode.core.trinity.coverage._run_pytest_coverage", side_effect=fake_run):
            result = run_suite_coverage(root)

        names = [Path(f).name for f in captured["test_files"]]
        for name in ["test_test.py", "test_deep_test.py", "test_a_test.py"]:
            assert names.count(name) == 1


def test_run_suite_coverage_missing_tests_dir():
    # Error path: project has no tests/ directory → return error dict with total_pct=None.
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        result = run_suite_coverage(root)
        assert result["error"] is not None
        assert result["total_pct"] is None

# === run_scoped_coverage ===
import pytest
from unittest.mock import patch
from pathlib import Path
from trinitycode.core.trinity.coverage import run_scoped_coverage


def test_run_scoped_coverage_catches_select_tests_exception():
    # Bug: select_tests_for_scope exceptions propagate instead of being
    # caught and returned as an error dict, breaking the consistent error
    # handling pattern used for empty audited_files.
    with patch("trinitycode.core.trinity.test_run_strategies.select_tests_for_scope", side_effect=RuntimeError("boom")):
        result = run_scoped_coverage("/fake/project", ["file1.py"])
        assert result["error"] is not None
        assert "error" in result


def test_run_scoped_coverage_preserves_second_return_value():
    # Bug: _run_pytest_coverage returns (result, coverage_details) but the
    # second value is discarded with `_`, losing per-file coverage data
    # needed for delta calculation.
    with patch("trinitycode.core.trinity.test_run_strategies.select_tests_for_scope", return_value=[Path("/tmp/t.py")]), \
         patch("trinitycode.core.trinity.coverage._run_pytest_coverage") as mock_run:
        mock_run.return_value = (
            {"total_pct": 85.0},
            {"src/file1.py": 90.0, "src/file2.py": 70.0},
        )
        result = run_scoped_coverage("/fake/project", ["file1.py", "file2.py"])
        assert "src/file1.py" in result
        assert "src/file2.py" in result


def test_run_scoped_coverage_does_not_write_into_project_root():
    # Bug: coverage JSON is written into project root (.trinitycode/coverage_scoped.json),
    # polluting the audited project directory. Coverage data should be written outside
    # the project or to a temp location.
    with patch("trinitycode.core.trinity.test_run_strategies.select_tests_for_scope", return_value=[Path("/tmp/t.py")]), \
         patch("trinitycode.core.trinity.coverage._run_pytest_coverage") as mock_run:
        mock_run.return_value = ({"total_pct": 85.0}, {})
        project_path = Path("/fake/project")
        run_scoped_coverage(project_path, ["file1.py"])
        called_cov_json = mock_run.call_args[0][2]
        project_str = str(project_path)
        assert not str(called_cov_json).startswith(project_str + "/")

import pytest
from pathlib import Path
from unittest.mock import patch
from trinitycode.core.trinity.coverage import run_scoped_coverage


def test_run_scoped_coverage_pytest_returns_none():
    # Bug: _run_pytest_coverage 返回 None 时 result["strategy"] 抛 TypeError
    # 业务期望：函数应优雅处理 None 结果，不崩溃
    with patch("trinitycode.core.trinity.test_run_strategies.select_tests_for_scope") as mock_select, \
         patch("trinitycode.core.trinity.coverage._run_pytest_coverage") as mock_run:
        mock_select.return_value = [Path("/tmp/test.py")]
        mock_run.return_value = (None, "")
        result = run_scoped_coverage("/tmp", ["some_file.py"])
    assert result["strategy"] == "scoped"


def test_run_scoped_coverage_pytest_raises_uncaught():
    # Bug: _run_pytest_coverage 抛 RuntimeError 未被捕获，异常向上传播
    # 业务期望：应捕获异常并返回错误结果 dict
    with patch("trinitycode.core.trinity.test_run_strategies.select_tests_for_scope") as mock_select, \
         patch("trinitycode.core.trinity.coverage._run_pytest_coverage") as mock_run:
        mock_select.return_value = [Path("/tmp/test.py")]
        mock_run.side_effect = RuntimeError("pytest failed")
        result = run_scoped_coverage("/tmp", ["some_file.py"])
    assert result["total_pct"] is None
    assert "error" in result


def test_run_scoped_coverage_selector_raises_uncaught():
    # Bug: select_tests_for_scope 抛 ValueError 未被捕获
    # 业务期望：应捕获异常并返回错误结果 dict
    with patch("trinitycode.core.trinity.test_run_strategies.select_tests_for_scope") as mock_select, \
         patch("trinitycode.core.trinity.coverage._run_pytest_coverage") as mock_run:
        mock_select.side_effect = ValueError("invalid scope")
        result = run_scoped_coverage("/tmp", ["some_file.py"])
    assert result["total_pct"] is None
    assert "error" in result

# === _count_collected ===
import pytest
from trinitycode.core.trinity.coverage import _count_collected


def test__count_collected_case_sensitivity():
    # Bug: 正则区分大小写，"Tests Collected" 无法匹配，应返回 10
    result = _count_collected("10 Tests Collected")
    assert result == 10


def test__count_collected_whitespace_variation():
    # Bug: 正则要求单词间恰好一个空格，"10  tests collected"（双空格）无法匹配，应返回 10
    result = _count_collected("10  tests collected")
    assert result == 10


def test__count_collected_multiple_matches():
    # Bug: re.search 只取第一个匹配，"10 tests collected\n20 tests collected" 返回 10 而非 30
    result = _count_collected("10 tests collected\n20 tests collected")
    assert result == 30

import pytest
from trinitycode.core.trinity.coverage import _count_collected


def test__count_collected_normal_format():
    # 正常路径：标准 "N tests collected" 应返回 N
    assert _count_collected("123 tests collected") == 123


def test__count_collected_whitespace_variation_bug():
    # Bug: 正则要求单空格，"tests  collected" 双空格、"tests\tcollected" 制表符均不匹配，返回 0 而非 123
    assert _count_collected("123 tests  collected") == 123
    assert _count_collected("123 tests\tcollected") == 123


def test__count_collected_multiple_lines_first_match():
    # 行为：多行 "tests collected" 求和（防漏计——与 multiple_matches 一致；
    # 产物测试原自相矛盾：要求第一个数字与求和方向冲突，取求和）
    assert _count_collected("5 tests collected\n10 tests collected") == 15

# === format_coverage_delta ===
import pytest
from trinitycode.core.trinity.coverage import format_coverage_delta


def test_format_coverage_delta_bug_files_measured_none():
    # Bug: after.get('files_measured') returns None when key exists with None value,
    # but default fallback 0 only applies when key is missing, not when value is None.
    # Renders "None 个文件被测" instead of "0 个文件被测".
    result = format_coverage_delta(
        {"total_pct": 80.0, "files_measured": None},
        {"total_pct": 90.0, "files_measured": None},
    )
    assert result == "覆盖率 80.0% → 90.0%（+10.0%）——审计让 0 个文件被测"


def test_format_coverage_delta_bug_non_numeric_total_pct():
    # Bug: non-numeric total_pct (string) causes uncaught TypeError.
    # Function should handle gracefully (return "" consistent with missing/invalid input pattern).
    result = format_coverage_delta(
        {"total_pct": "80.0", "files_measured": 5},
        {"total_pct": "90.0", "files_measured": 6},
    )
    assert result == ""

import pytest
from trinitycode.core.trinity.coverage import format_coverage_delta


def test_format_coverage_delta_non_numeric_total_pct():
    # Bug: total_pct 为字符串时 a - b 抛 TypeError，应优雅返回 ""
    result = format_coverage_delta(
        {"total_pct": "50"}, {"total_pct": "60"}
    )
    assert result == ""


def test_format_coverage_delta_non_dict_input():
    # Bug: 非 dict 输入（list/str）调用 .get() 抛 AttributeError，应优雅返回 ""
    result = format_coverage_delta(["not", "a", "dict"], {"total_pct": 60})
    assert result == ""
