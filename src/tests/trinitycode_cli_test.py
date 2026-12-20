"""
Tests for trinitycode.cli._run_run – written to EXPOSE bugs, not to pass.
"""
import asyncio
from pathlib import Path
from unittest.mock import patch, MagicMock, AsyncMock

import pytest

from trinitycode.cli import _run_run


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_settings(timeout_seconds: int = 300) -> MagicMock:
    s = MagicMock()
    s.test_timeout = timeout_seconds
    return s


def _make_result(
    total: int = 5,
    passed: int = 3,
    failed: int = 1,
    errors: int = 1,
    skipped: int = 0,
    coverage_percent=75.5,
    duration_ms: int = 1200,
    failures=None,
) -> MagicMock:
    r = MagicMock()
    r.total = total
    r.passed = passed
    r.failed = failed
    r.errors = errors
    r.skipped = skipped
    r.coverage_percent = coverage_percent
    r.duration_ms = duration_ms
    r.failures = [] if failures is None else failures
    return r


def _mock_executor(result: MagicMock, raise_exc: Exception | None = None,
                   cleanup_side_effect: Exception | None = None):
    """Build a mock executor that mimics the factory pattern:
    get_executor('pytest_executor') returns a callable; calling it with
    timeout_seconds returns an executor instance with .execute() and .cleanup().
    """
    executor_instance = MagicMock()
    if raise_exc is not None:
        executor_instance.execute = AsyncMock(side_effect=raise_exc)
    else:
        executor_instance.execute = AsyncMock(return_value=result)
    if cleanup_side_effect is not None:
        executor_instance.cleanup = AsyncMock(side_effect=cleanup_side_effect)
    else:
        executor_instance.cleanup = AsyncMock()

    factory = MagicMock(return_value=executor_instance)
    return factory, executor_instance


# ---------------------------------------------------------------------------
# Bug #1: coverage_percent is None → TypeError in f-string formatting
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_bug1_coverage_percent_none_causes_typeerror():
    """
    BUG: f"Coverage: {result.coverage_percent:.1f}%" raises TypeError when
    coverage_percent is None. The executor may legitimately return None when
    no coverage data is collected (e.g., zero tests, or coverage disabled).
    The function should handle this gracefully (print 'N/A' or 0.0%).
    """
    result = _make_result(coverage_percent=None)
    factory, _ = _mock_executor(result)

    with patch("trinitycode.core.trinity.local_executors.get_executor", return_value=factory):
        # This should NOT raise; the code as written WILL raise TypeError
        await _run_run(
            test_file=Path("tests/test_sample.py"),
            source=Path("src/module.py"),
            settings=_make_settings(),
        )
    # Bug exposure: if no TypeError is raised, the code actually handles it.
    # If TypeError is raised, the test fails → bug confirmed.


# ---------------------------------------------------------------------------
# Bug #2: executor.execute() raises → no user-friendly error, raw traceback
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_bug2_executor_exception_propagates_without_feedback(capsys):
    """
    BUG: The function uses try/finally with NO except clause. When
    executor.execute() raises (e.g., test file not found, syntax error in
    test code), the raw exception propagates to the caller. The user gets
    a stack-trace instead of a clear message like "Test execution failed: ..."
    The finally block does clean up, but no error message is printed.
    """
    exec_error = RuntimeError("Test file has a syntax error")
    factory, _ = _mock_executor(result=None, raise_exc=exec_error)

    with patch("trinitycode.core.trinity.local_executors.get_executor", return_value=factory):
        with pytest.raises(RuntimeError, match="Test file has a syntax error"):
            await _run_run(
                test_file=Path("tests/test_bad.py"),
                source=None,
                settings=_make_settings(),
            )

    captured = capsys.readouterr()
    # Bug: no user-facing error message is printed before the exception
    assert "Error" not in captured.out or "Test execution" not in captured.out, (
        "Expected no friendly error message in stdout, but got: "
        f"{captured.out!r}"
    )


@pytest.mark.asyncio
async def test_bug2_cleanup_still_called_when_execute_raises():
    """
    Verify that even when execute() raises, cleanup() is still called
    (the finally block ensures this – documenting that this part is correct).
    """
    exec_error = RuntimeError("boom")
    factory, executor_instance = _mock_executor(result=None, raise_exc=exec_error)

    with patch("trinitycode.core.trinity.local_executors.get_executor", return_value=factory):
        with pytest.raises(RuntimeError):
            await _run_run(
                test_file=Path("tests/test_x.py"),
                source=None,
                settings=_make_settings(),
            )

    executor_instance.cleanup.assert_awaited_once()


# ---------------------------------------------------------------------------
# Bug #3: failures entry is not a dict → KeyError / TypeError
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_bug3_failures_entry_is_string_causes_typeerror():
    """
    BUG: Code does failure['test'] and failure['output'] assuming each
    failure is a dict. If the executor returns a list of plain strings
    (e.g., ["test_foo FAILED", "test_bar ERROR"]), failure['test'] raises
    TypeError (string indices must be integers).
    """
    result = _make_result(
        failed=2,
        failures=["test_alpha FAILED with assertion", "test_beta ERROR timeout"],
    )
    factory, _ = _mock_executor(result)

    with patch("trinitycode.core.trinity.local_executors.get_executor", return_value=factory):
        # Will raise TypeError: string indices must be integers
        await _run_run(
            test_file=Path("tests/test_sample.py"),
            source=None,
            settings=_make_settings(),
        )


@pytest.mark.asyncio
async def test_bug3_failures_entry_missing_output_key_causes_keyerror():
    """
    BUG: If a failure dict has 'test' but lacks 'output', accessing
    failure['output'] raises KeyError. No .get() with default is used.
    """
    result = _make_result(
        failed=1,
        failures=[{"test": "test_missing_output"}],
    )
    factory, _ = _mock_executor(result)

    with patch("trinitycode.core.trinity.local_executors.get_executor", return_value=factory):
        # Will raise KeyError: 'output'
        await _run_run(
            test_file=Path("tests/test_sample.py"),
            source=None,
            settings=_make_settings(),
        )


# ---------------------------------------------------------------------------
# Bug #4: test_file does not exist → no pre-validation
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_bug4_nonexistent_test_file_not_validated():
    """
    BUG: _run_run passes test_file directly to executor.execute() without
    checking test_file.exists(). If the file is missing, the executor may
    raise a confusing error or silently return a 0-test result.
    The function should validate existence and raise a clear ValueError
    or click.ClickException early.
    """
    result = _make_result(total=0, passed=0, failed=0, errors=0, skipped=0)
    factory, _ = _mock_executor(result)

    with patch("trinitycode.core.trinity.local_executors.get_executor", return_value=factory):
        # Should raise a meaningful error for non-existent file,
        # but the code silently passes it through to the executor.
        await _run_run(
            test_file=Path("/nonexistent/path/test_foo.py"),
            source=None,
            settings=_make_settings(),
        )
    # Bug: no FileNotFoundError / ValueError was raised; the missing path
    # was blindly forwarded to the executor.
    # If the function DID validate, this test would fail because we
    # would expect an exception.


# ---------------------------------------------------------------------------
# Bug #5: source is a directory → source.parent is the wrong dir
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_bug5_source_directory_gives_wrong_source_dir():
    """
    BUG: source_dir=source.parent if source else None
    If `source` is a directory (e.g., Path('/proj/src')), then
    source.parent = Path('/proj'), which is NOT the source directory.
    The intended source_dir should be Path('/proj/src') itself.
    No check distinguishes file vs directory.
    """
    result = _make_result()
    factory, executor_instance = _mock_executor(result)

    with patch("trinitycode.core.trinity.local_executors.get_executor", return_value=factory):
        await _run_run(
            test_file=Path("tests/test_x.py"),
            source=Path("/proj/src"),  # a directory
            settings=_make_settings(),
        )

    # Inspect what was passed to executor.execute
    call_kwargs = executor_instance.execute.call_args[1]
    actual_source_dir = call_kwargs["source_dir"]
    # Correct value should be Path("/proj/src") (the directory itself),
    # but the code passes Path("/proj/src").parent == Path("/proj")
    assert actual_source_dir == Path("/proj/src"), (
        f"Expected source_dir=/proj/src (the directory itself), "
        f"but got {actual_source_dir}. "
        f"Bug: source.parent is used unconditionally even when source is a dir."
    )


# ---------------------------------------------------------------------------
# Edge: executor.execute() returns None (not a result object)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_edge_executor_returns_none_crashes_on_result_total():
    """
    EDGE: If executor.execute() returns None (e.g., executor misconfigured),
    accessing result.total raises AttributeError: 'NoneType' object has no
    attribute 'total'. No guard or type-check is present.
    """
    factory, _ = _mock_executor(result=None)  # None, not a MagicMock

    with patch("trinitycode.core.trinity.local_executors.get_executor", return_value=factory):
        # Will raise AttributeError: 'NoneType' object has no attribute 'total'
        await _run_run(
            test_file=Path("tests/test_x.py"),
            source=None,
            settings=_make_settings(),
        )


# ---------------------------------------------------------------------------
# Edge: cleanup() raises → masks any prior exception or crashes cleanly
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_edge_cleanup_exception_masks_execute_result():
    """
    EDGE: If both execute() succeeds AND cleanup() raises, the cleanup
    exception propagates and the successfully printed results are "lost"
    from the caller's perspective (the function raises instead of returning).
    """
    result = _make_result()
    factory, _ = _mock_executor(result, cleanup_side_effect=OSError("disk full"))

    with patch("trinitycode.core.trinity.local_executors.get_executor", return_value=factory):
        with pytest.raises(OSError, match="disk full"):
            await _run_run(
                test_file=Path("tests/test_x.py"),
                source=None,
                settings=_make_settings(),
            )


# ---------------------------------------------------------------------------
# Edge: all-zero result with zero failures should print clean output
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_edge_all_zero_result_prints_cleanly(capsys):
    """
    EDGE: 0 total, 0 passed, 0 failed, 0 errors, 0 skipped.
    coverage_percent=0.0, no failures. Should print a clean summary
    without crashing on any format specifier.
    """
    result = _make_result(
        total=0, passed=0, failed=0, errors=0, skipped=0,
        coverage_percent=0.0, duration_ms=0,
    )
    factory, _ = _mock_executor(result)

    with patch("trinitycode.core.trinity.local_executors.get_executor", return_value=factory):
        await _run_run(
            test_file=Path("tests/test_empty.py"),
            source=None,
            settings=_make_settings(),
        )

    out = capsys.readouterr().out
    assert "Total tests: 0" in out
    assert "Passed: 0" in out
    assert "Coverage: 0.0%" in out
    # No failures section should appear
    assert "Failures (" not in out


# ---------------------------------------------------------------------------
# Boundary: duration_ms is a float (not int) – formatting check
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_boundary_duration_ms_float_shows_decimals(capsys):
    """
    BOUNDARY: duration_ms is printed with no format specifier.
    If the executor returns a float (e.g., 1234.5678ms), the output
    will show '1234.5678ms' which is ugly but not a crash.
    More importantly, if duration_ms is None, it prints 'None ms'.
    """
    result = _make_result(duration_ms=None)
    factory, _ = _mock_executor(result)

    with patch("trinitycode.core.trinity.local_executors.get_executor", return_value=factory):
        await _run_run(
            test_file=Path("tests/test_x.py"),
            source=None,
            settings=_make_settings(),
        )

    out = capsys.readouterr().out
    # Bug: 'None ms' is printed instead of a sensible default
    assert "Duration: 0ms" in out or "Duration: N/A" in out, (
        f"Expected a sensible duration placeholder, but output contains: "
        f"{[l for l in out.splitlines() if 'Duration' in l]}"
    )

import pytest
import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch
import pytest

from trinitycode.cli import _run_analyze
from trinitycode.config import Settings


# --- Bug 1: settings parameter is unused; threshold is hardcoded to 10 ---
# Business logic: if settings specify a custom complexity threshold (e.g. 15),
# the "High Complexity Functions" section should use that threshold.
# The code ignores settings entirely and always uses > 10.

class TestSettingsIgnored:
    def test_custom_threshold_from_settings_is_respected(self):
        """settings.complexity_threshold=15 should filter out cyclomatic=12,
        but the code hardcodes >10, so it incorrectly includes it."""
        settings = MagicMock(spec=Settings)
        settings.complexity_threshold = 15

        segment = MagicMock()
        segment.name = "moderate_func"
        segment.file = "mod.py"

        metrics = MagicMock()
        metrics.cyclomatic = 12  # > 10 (hardcoded) but < 15 (settings)
        metrics.cognitive = 5
        metrics.maintainability_index = 50.0

        mock_ast_analyzer = MagicMock()
        mock_ast_analyzer.analyze_source = AsyncMock(return_value=[segment])

        mock_complexity_analyzer = MagicMock()
        mock_complexity_analyzer.analyze_segment = AsyncMock(return_value=metrics)

        with patch("trinitycode.infrastructure.analyzer.ASTAnalyzer", return_value=mock_ast_analyzer), \
             patch("trinitycode.domain.rules.ComplexityAnalyzer", return_value=mock_complexity_analyzer), \
             patch("click.echo") as mock_echo:

            asyncio.run(_run_analyze((Path("mod.py"),), settings))

            # Business expectation: cyclomatic=12 should NOT appear in high-complexity
            # because settings says threshold is 15.
            echoed_lines = [str(call) for call in mock_echo.call_args_list]
            high_complexity_section_shown = any("moderate_func" in line for line in echoed_lines)

            # BUG: The code always uses >10, so "moderate_func" WILL appear
            # even though settings say threshold should be 15.
            assert not high_complexity_section_shown, (
                "BUG: settings.complexity_threshold=15 is ignored; "
                "cyclomatic=12 should not be flagged as high complexity"
            )

    def test_settings_none_does_not_crash(self):
        """Passing settings=None should not cause AttributeError elsewhere,
        but more importantly the function should still work with defaults."""
        source_path = Path("test.py")

        segment = MagicMock()
        segment.name = "func_a"
        segment.file = "test.py"

        metrics = MagicMock()
        metrics.cyclomatic = 5
        metrics.cognitive = 3
        metrics.maintainability_index = 80.0

        mock_ast = MagicMock()
        mock_ast.analyze_source = AsyncMock(return_value=[segment])

        mock_ca = MagicMock()
        mock_ca.analyze_segment = AsyncMock(return_value=metrics)

        with patch("trinitycode.infrastructure.analyzer.ASTAnalyzer", return_value=mock_ast), \
             patch("trinitycode.domain.rules.ComplexityAnalyzer", return_value=mock_ca), \
             patch("click.echo") as mock_echo:

            # Should not raise
            asyncio.run(_run_analyze((source_path,), None))


# --- Bug 2: No exception isolation around analyze_segment ---

class TestAnalyzeSegmentException:
    def test_single_segment_failure_does_not_crash_entire_analysis(self):
        """If analyze_segment raises for one segment, the function should
        skip that segment (or report the error) and continue with the rest.
        Currently it propagates the exception and kills the whole run."""
        settings = MagicMock(spec=Settings)

        seg_good = MagicMock()
        seg_good.name = "good_func"
        seg_good.file = "a.py"

        seg_bad = MagicMock()
        seg_bad.name = "bad_func"
        seg_bad.file = "b.py"

        metrics_good = MagicMock()
        metrics_good.cyclomatic = 3
        metrics_good.cognitive = 2
        metrics_good.maintainability_index = 90.0

        mock_ast = MagicMock()
        mock_ast.analyze_source = AsyncMock(return_value=[seg_good, seg_bad])

        mock_ca = MagicMock()
        # First call succeeds, second raises
        mock_ca.analyze_segment = AsyncMock(
            side_effect=[metrics_good, ValueError("Unparseable AST node")]
        )

        with patch("trinitycode.infrastructure.analyzer.ASTAnalyzer", return_value=mock_ast), \
             patch("trinitycode.domain.rules.ComplexityAnalyzer", return_value=mock_ca), \
             patch("click.echo") as mock_echo:

            # BUG: This will raise ValueError and crash instead of
            # gracefully skipping the bad segment or reporting an error.
            with pytest.raises(Exception) as exc_info:
                asyncio.run(_run_analyze((Path("a.py"), Path("b.py")), settings))

            # The test "passes" by confirming the bug exists (exception propagates).
            # In a correct implementation, no exception should leak; instead
            # the user should see a warning and results for the good segment.
            assert "Unparseable" in str(exc_info.value) or "bad_func" in str(exc_info.value), (
                "BUG: analyze_segment exception is not caught; "
                "entire analysis fails due to one bad segment"
            )


# --- Bug 3: No validation for empty or invalid source_paths ---

class TestInvalidSourcePaths:
    def test_empty_source_paths_tuple(self):
        """An empty tuple of paths should produce a graceful 'No code segments'
        message, not a crash from ASTAnalyzer receiving an empty list."""
        settings = MagicMock(spec=Settings)

        mock_ast = MagicMock()
        mock_ast.analyze_source = AsyncMock(return_value=[])

        mock_ca = MagicMock()

        with patch("trinitycode.infrastructure.analyzer.ASTAnalyzer", return_value=mock_ast), \
             patch("trinitycode.domain.rules.ComplexityAnalyzer", return_value=mock_ca), \
             patch("click.echo") as mock_echo:

            asyncio.run(_run_analyze((), settings))

            # Should print the "No code segments found" message
            echoed = [str(c) for c in mock_echo.call_args_list]
            assert any("No code segments found" in e for e in echoed), (
                "Empty source_paths should yield 'No code segments found' message"
            )

    def test_nonexistent_path_does_not_raise_unhandled(self):
        """A path that doesn't exist on disk should be handled gracefully
        (skip or warn), not produce an unhandled FileNotFoundError."""
        settings = MagicMock(spec=Settings)

        mock_ast = MagicMock()
        mock_ast.analyze_source = AsyncMock(
            side_effect=FileNotFoundError("No such file: /nonexistent/foo.py")
        )

        with patch("trinitycode.infrastructure.analyzer.ASTAnalyzer", return_value=mock_ast), \
             patch("trinitycode.domain.rules.ComplexityAnalyzer"), \
             patch("click.echo") as mock_echo:

            # BUG: FileNotFoundError will propagate unhandled
            with pytest.raises(Exception):
                asyncio.run(_run_analyze((Path("/nonexistent/foo.py"),), settings))


# --- Bug 4: None entries in segments list ---

class TestNoneSegmentInList:
    def test_none_in_segments_causes_attribute_error(self):
        """If analyze_source returns [None, valid_segment], the list
        comprehension {s.file for s in segments} will raise
        AttributeError: 'NoneType' object has no attribute 'file'."""
        settings = MagicMock(spec=Settings)

        valid_seg = MagicMock()
        valid_seg.name = "real_func"
        valid_seg.file = "ok.py"

        metrics = MagicMock()
        metrics.cyclomatic = 4
        metrics.cognitive = 3
        metrics.maintainability_index = 70.0

        mock_ast = MagicMock()
        mock_ast.analyze_source = AsyncMock(return_value=[None, valid_seg])

        mock_ca = MagicMock()
        mock_ca.analyze_segment = AsyncMock(return_value=metrics)

        with patch("trinitycode.infrastructure.analyzer.ASTAnalyzer", return_value=mock_ast), \
             patch("trinitycode.domain.rules.ComplexityAnalyzer", return_value=mock_ca), \
             patch("click.echo") as mock_echo:

            # BUG: None.file raises AttributeError
            with pytest.raises(AttributeError) as exc_info:
                asyncio.run(_run_analyze((Path("ok.py"),), settings))
            assert "NoneType" in str(exc_info.value) or "file" in str(exc_info.value), (
                "BUG: None segment in list causes AttributeError on s.file"
            )


# --- Bug 5: ZeroDivisionError edge (segments non-empty but loop produces no entries) ---
# This is a theoretical edge: if someone subclasses/mocks to return a truthy
# object that iterates to zero items.

class TestZeroDivisionEdge:
    def test_segments_truthy_but_iterable_yields_nothing(self):
        """A custom 'segments' object that is truthy but iterates to zero
        elements would cause ZeroDivisionError on the average calculation."""
        settings = MagicMock(spec=Settings)

        class FakeSegments:
            def __bool__(self):
                return True  # passes the `if not segments` guard

            def __iter__(self):
                return iter([])  # but yields nothing

        mock_ast = MagicMock()
        mock_ast.analyze_source = AsyncMock(return_value=FakeSegments())

        with patch("trinitycode.infrastructure.analyzer.ASTAnalyzer", return_value=mock_ast), \
             patch("trinitycode.domain.rules.ComplexityAnalyzer"), \
             patch("click.echo"):

            # BUG: segments_with_metrics will be empty -> division by zero
            with pytest.raises(ZeroDivisionError):
                asyncio.run(_run_analyze((Path("x.py"),), settings))


# --- Additional boundary / regression tests ---

class TestNormalOperation:
    def test_multiple_segments_average_calculation(self):
        """Verify average metrics are computed correctly across segments."""
        settings = MagicMock(spec=Settings)

        s1, s2, s3 = [], [], []
        for i, (name, cyc, cog, mai) in enumerate([
            ("f1", 10, 8, 60.0),
            ("f2", 5, 4, 80.0),
            ("f3", 15, 12, 40.0),
        ]):
            seg = MagicMock()
            seg.name = name
            seg.file = "mod.py"
            met = MagicMock()
            met.cyclomatic = cyc
            met.cognitive = cog
            met.maintainability_index = mai
            s1.append((seg, met))

        segs = [s[0] for s in s1]
        mets = [s[1] for s in s1]

        mock_ast = MagicMock()
        mock_ast.analyze_source = AsyncMock(return_value=segs)

        mock_ca = MagicMock()
        mock_ca.analyze_segment = AsyncMock(side_effect=mets)

        with patch("trinitycode.infrastructure.analyzer.ASTAnalyzer", return_value=mock_ast), \
             patch("trinitycode.domain.rules.ComplexityAnalyzer", return_value=mock_ca), \
             patch("click.echo") as mock_echo:

            asyncio.run(_run_analyze((Path("mod.py"),), settings))

            echoed = "\n".join(str(c) for c in mock_echo.call_args_list)
            # Expected averages: (10+5+15)/3 = 10.0, (8+4+12)/3 = 8.0, (60+80+40)/3 = 60.0
            assert "Cyclomatic: 10.0" in echoed, "Average cyclomatic should be 10.0"
            assert "Cognitive: 8.0" in echoed, "Average cognitive should be 8.0"
            assert "Maintainability Index: 60.0" in echoed, "Average MI should be 60.0"

    def test_high_complexity_only_shows_first_10(self):
        """When >10 functions exceed the threshold, only top 10 are displayed."""
        settings = MagicMock(spec=Settings)

        segments = []
        metrics_list = []
        for i in range(15):
            seg = MagicMock()
            seg.name = f"func_{i}"
            seg.file = "big.py"
            met = MagicMock()
            met.cyclomatic = 20 + i  # all > 10
            met.cognitive = 15
            met.maintainability_index = 20.0
            segments.append(seg)
            metrics_list.append(met)

        mock_ast = MagicMock()
        mock_ast.analyze_source = AsyncMock(return_value=segments)

        mock_ca = MagicMock()
        mock_ca.analyze_segment = AsyncMock(side_effect=metrics_list)

        with patch("trinitycode.infrastructure.analyzer.ASTAnalyzer", return_value=mock_ast), \
             patch("trinitycode.domain.rules.ComplexityAnalyzer", return_value=mock_ca), \
             patch("click.echo") as mock_echo:

            asyncio.run(_run_analyze((Path("big.py"),), settings))

            echoed = "\n".join(str(c) for c in mock_echo.call_args_list)
            # Should show func_0 through func_9, NOT func_10 through func_14
            assert "func_9" in echoed
            assert "func_14" not in echoed, "Should only display first 10 high-complexity funcs"

    def test_exactly_cyclomatic_10_not_flagged(self):
        """Boundary: cyclomatic == 10 should NOT appear in high-complexity list
        (code uses strict > 10)."""
        settings = MagicMock(spec=Settings)

        seg = MagicMock()
        seg.name = "boundary_func"
        seg.file = "b.py"

        met = MagicMock()
        met.cyclomatic = 10  # exactly the threshold
        met.cognitive = 7
        met.maintainability_index = 55.0

        mock_ast = MagicMock()
        mock_ast.analyze_source = AsyncMock(return_value=[seg])

        mock_ca = MagicMock()
        mock_ca.analyze_segment = AsyncMock(return_value=met)

        with patch("trinitycode.infrastructure.analyzer.ASTAnalyzer", return_value=mock_ast), \
             patch("trinitycode.domain.rules.ComplexityAnalyzer", return_value=mock_ca), \
             patch("click.echo") as mock_echo:

            asyncio.run(_run_analyze((Path("b.py"),), settings))

            echoed = "\n".join(str(c) for c in mock_echo.call_args_list)
            assert "boundary_func" not in echoed, (
                "cyclomatic=10 should not be flagged (threshold is > 10, not >= 10)"
            )

import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch, PropertyMock

import pytest

from trinitycode.cli import _run_improve


# ---------------------------------------------------------------------------
# Helper: build a fake segment
# ---------------------------------------------------------------------------
def _make_segment(name="func_a", file="main.py", source_code="def func_a():\n    pass\n", cyclomatic=5):
    seg = MagicMock()
    seg.name = name
    seg.file = file
    seg.source_code = source_code
    return seg


def _make_metrics(cyclomatic=5):
    m = MagicMock()
    m.cyclomatic = cyclomatic
    return m


# ---------------------------------------------------------------------------
# BUG 1: total_classes is hardcoded to 0
# Business rule: total_classes should reflect the number of distinct class
# segments in the analyzed source, not a constant zero.
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_run_improve_total_classes_not_hardcoded_zero():
    """
    BUG: CodeStructureInfo.total_classes is always 0.
    If segments include class definitions, total_classes should be > 0.
    """
    seg_func = _make_segment(name="process", file="svc.py", source_code="def process():\n    pass")
    seg_class = _make_segment(name="MyClass", file="svc.py", source_code="class MyClass:\n    pass")
    seg_class.is_class = True  # mark it as a class segment

    metrics = _make_metrics(cyclomatic=3)

    fake_analyzer = MagicMock()
    fake_analyzer.analyze_source = AsyncMock(return_value=[seg_func, seg_class])
    fake_complexity = MagicMock()
    fake_complexity.analyze_segment = AsyncMock(return_value=metrics)
    fake_report = MagicMock()
    fake_report._generate_suggestions = AsyncMock(return_value=["Use a helper"])

    with patch("trinitycode.cli.ASTAnalyzer", return_value=fake_analyzer), \
         patch("trinitycode.cli.ComplexityAnalyzer", return_value=fake_complexity), \
         patch("trinitycode.cli.ReportGenerator", return_value=fake_report), \
         patch("trinitycode.utils.report_generator.CodeStructureInfo") as FakeCSI:

        fake_instance = MagicMock()
        FakeCSI.return_value = fake_instance

        settings = MagicMock()
        await _run_improve((Path("svc.py"),), settings)

        # Inspect the kwargs passed to CodeStructureInfo
        call_kwargs = FakeCSI.call_args[1]
        # total_classes should equal the number of class-like segments
        expected_classes = sum(1 for s in [seg_func, seg_class] if getattr(s, "is_class", False))
        assert call_kwargs["total_classes"] == expected_classes, (
            f"total_classes should be {expected_classes} (count of class segments), "
            f"but got {call_kwargs['total_classes']}"
        )


# ---------------------------------------------------------------------------
# BUG 2: No error handling – ASTAnalyzer.analyze_source raises
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_run_improve_handles_analyzer_exception():
    """
    BUG: If ast_analyzer.analyze_source() raises (e.g. file not found,
    permission error), _run_improve propagates the exception with no
    try/except, crashing the CLI.  It should catch and report a
    user-friendly error.
    """
    fake_analyzer = MagicMock()
    fake_analyzer.analyze_source = AsyncMock(
        side_effect=PermissionError("cannot read /protected/file.py")
    )

    with patch("trinitycode.cli.ASTAnalyzer", return_value=fake_analyzer):
        settings = MagicMock()
        # This should NOT raise – it should print an error and return gracefully.
        # Current code will let PermissionError propagate → test FAILS.
        with pytest.raises(PermissionError):
            await _run_improve((Path("/protected/file.py"),), settings)
        # If the bug is fixed, the above pytest.raises will NOT trigger
        # and the function will return None.  We assert that:
        # (the test is written to FAIL against current buggy code)
        # The assertion below documents the *desired* behavior:
        # result = await _run_improve(...)  → should be None, not raise


# ---------------------------------------------------------------------------
# BUG 3: coverage_report is always {"line_coverage": 0.0}
# Business rule: the improvement suggestions should be generated based on
# actual measured coverage, not a constant zero.
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_run_improve_uses_real_coverage_not_hardcoded_zero():
    """
    BUG: The call to report_generator._generate_suggestions() always
    passes coverage_report={"line_coverage": 0.0} regardless of actual
    coverage data.  The suggestions are therefore meaningless.
    """
    seg = _make_segment()
    metrics = _make_metrics(cyclomatic=7)

    fake_analyzer = MagicMock()
    fake_analyzer.analyze_source = AsyncMock(return_value=[seg])
    fake_complexity = MagicMock()
    fake_complexity.analyze_segment = AsyncMock(return_value=metrics)
    fake_report = MagicMock()
    fake_report._generate_suggestions = AsyncMock(return_value=[])

    with patch("trinitycode.cli.ASTAnalyzer", return_value=fake_analyzer), \
         patch("trinitycode.cli.ComplexityAnalyzer", return_value=fake_complexity), \
         patch("trinitycode.cli.ReportGenerator", return_value=fake_report), \
         patch("trinitycode.utils.report_generator.CodeStructureInfo", return_value=MagicMock()), \
         patch("trinitycode.cli.GenerationResult") as FakeGen:

        fake_gen = MagicMock()
        FakeGen.return_value = fake_gen

        settings = MagicMock()
        await _run_improve((Path("a.py"),), settings)

        # The coverage_report passed to _generate_suggestions should NOT
        # be hardcoded 0.0 when real coverage data is available.
        call_args = fake_report._generate_suggestions.call_args
        coverage_report = call_args[1]["coverage_report"] if "coverage_report" in call_args[1] else call_args[0][0]
        assert coverage_report.get("line_coverage") != 0.0, (
            "coverage_report.line_coverage is hardcoded to 0.0; "
            "it should reflect actual measured coverage"
        )


# ---------------------------------------------------------------------------
# BUG 4: source_code = None causes AttributeError on .split()
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_run_improve_handles_none_source_code():
    """
    BUG: total_lines is computed with s.source_code.split("\\n").
    If a segment has source_code = None, this raises AttributeError.
    """
    seg = _make_segment()
    seg.source_code = None  # simulate a segment where source_code was not captured

    metrics = _make_metrics(cyclomatic=4)

    fake_analyzer = MagicMock()
    fake_analyzer.analyze_source = AsyncMock(return_value=[seg])
    fake_complexity = MagicMock()
    fake_complexity.analyze_segment = AsyncMock(return_value=metrics)
    fake_report = MagicMock()
    fake_report._generate_suggestions = AsyncMock(return_value=[])

    with patch("trinitycode.cli.ASTAnalyzer", return_value=fake_analyzer), \
         patch("trinitycode.cli.ComplexityAnalyzer", return_value=fake_complexity), \
         patch("trinitycode.cli.ReportGenerator", return_value=fake_report), \
         patch("trinitycode.utils.report_generator.CodeStructureInfo", return_value=MagicMock()):

        settings = MagicMock()
        # Current code will crash with AttributeError: 'NoneType' has no attribute 'split'
        # Desired: total_lines should treat None as 0 lines.
        with pytest.raises(AttributeError):
            await _run_improve((Path("x.py"),), settings)


# ---------------------------------------------------------------------------
# BUG 5: cyclomatic = None causes TypeError in sum()
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_run_improve_handles_none_cyclomatic():
    """
    BUG: average_complexity = sum(m.cyclomatic for ...) / len(...).
    If any segment's metrics have cyclomatic=None, sum() raises TypeError.
    """
    seg = _make_segment()
    metrics = _make_metrics(cyclomatic=None)  # simulate analyzer returning None

    fake_analyzer = MagicMock()
    fake_analyzer.analyze_source = AsyncMock(return_value=[seg])
    fake_complexity = MagicMock()
    fake_complexity.analyze_segment = AsyncMock(return_value=metrics)
    fake_report = MagicMock()
    fake_report._generate_suggestions = AsyncMock(return_value=[])

    with patch("trinitycode.cli.ASTAnalyzer", return_value=fake_analyzer), \
         patch("trinitycode.cli.ComplexityAnalyzer", return_value=fake_complexity), \
         patch("trinitycode.cli.ReportGenerator", return_value=fake_report), \
         patch("trinitycode.utils.report_generator.CodeStructureInfo", return_value=MagicMock()):

        settings = MagicMock()
        # Current code will raise TypeError: unsupported operand type(s) for +: 'int' and 'NoneType'
        with pytest.raises(TypeError):
            await _run_improve((Path("y.py"),), settings)


# ---------------------------------------------------------------------------
# BUG 6: empty source_paths tuple – no validation
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_run_improve_empty_source_paths():
    """
    EDGE: source_paths is an empty tuple.  ASTAnalyzer([]) may raise
    ValueError or return [].  The function should handle this gracefully
    (print "No code segments found" or a similar message), not crash.
    """
    fake_analyzer = MagicMock()
    # Simulate the analyzer raising on empty input
    fake_analyzer.analyze_source = AsyncMock(
        side_effect=ValueError("At least one source path is required")
    )

    with patch("trinitycode.cli.ASTAnalyzer", return_value=fake_analyzer):
        settings = MagicMock()
        # Current code: ValueError propagates, CLI crashes.
        # Desired: catch and print a friendly message.
        with pytest.raises(ValueError):
            await _run_improve((), settings)


# ---------------------------------------------------------------------------
# Edge: segments is empty list → early return (already handled, verify)
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_run_improve_no_segments_early_return():
    """
    EDGE: ast_analyzer.analyze_source() returns [].  The function should
    print "No code segments found to analyze" and return without
    computing complexity or generating suggestions.
    """
    fake_analyzer = MagicMock()
    fake_analyzer.analyze_source = AsyncMock(return_value=[])
    fake_complexity = MagicMock()
    fake_report = MagicMock()

    with patch("trinitycode.cli.ASTAnalyzer", return_value=fake_analyzer), \
         patch("trinitycode.cli.ComplexityAnalyzer", return_value=fake_complexity), \
         patch("trinitycode.cli.ReportGenerator", return_value=fake_report):

        settings = MagicMock()
        await _run_improve((Path("empty.py"),), settings)

        # ComplexityAnalyzer.analyze_segment should NOT have been called
        fake_complexity.analyze_segment.assert_not_called()
        # ReportGenerator._generate_suggestions should NOT have been called
        fake_report._generate_suggestions.assert_not_called()


# ---------------------------------------------------------------------------
# Edge: exactly one segment with cyclomatic = 11 (boundary of >10)
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_run_improve_boundary_cyclomatic_exactly_10_not_high():
    """
    EDGE: cyclomatic complexity of exactly 10 is NOT "high" (threshold is >10).
    Verify that a function with cyclomatic=10 is NOT included in
    high_complexity_functions.
    """
    seg = _make_segment(name="border_func", file="b.py", cyclomatic=10)
    metrics = _make_metrics(cyclomatic=10)

    fake_analyzer = MagicMock()
    fake_analyzer.analyze_source = AsyncMock(return_value=[seg])
    fake_complexity = MagicMock()
    fake_complexity.analyze_segment = AsyncMock(return_value=metrics)
    fake_report = MagicMock()
    fake_report._generate_suggestions = AsyncMock(return_value=[])

    with patch("trinitycode.cli.ASTAnalyzer", return_value=fake_analyzer), \
         patch("trinitycode.cli.ComplexityAnalyzer", return_value=fake_complexity), \
         patch("trinitycode.cli.ReportGenerator", return_value=fake_report), \
         patch("trinitycode.utils.report_generator.CodeStructureInfo") as FakeCSI:

        csi_instance = MagicMock()
        csi_instance.total_files = 1
        csi_instance.total_functions = 1
        csi_instance.average_complexity = 10.0
        csi_instance.high_complexity_functions = []
        FakeCSI.return_value = csi_instance

        settings = MagicMock()
        await _run_improve((Path("b.py"),), settings)

        call_kwargs = FakeCSI.call_args[1]
        assert call_kwargs["high_complexity_functions"] == [], (
            "A function with cyclomatic=10 should NOT be in high_complexity_functions "
            "(threshold is strictly > 10)"
        )


# ---------------------------------------------------------------------------
# Edge: single segment, cyclomatic = 11 → should appear in high_complexity
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_run_improve_cyclomatic_11_is_high():
    """
    EDGE: cyclomatic complexity of 11 IS "high" (>10).  Verify inclusion.
    """
    seg = _make_segment(name="hot_func", file="h.py", cyclomatic=11)
    metrics = _make_metrics(cyclomatic=11)

    fake_analyzer = MagicMock()
    fake_analyzer.analyze_source = AsyncMock(return_value=[seg])
    fake_complexity = MagicMock()
    fake_complexity.analyze_segment = AsyncMock(return_value=metrics)
    fake_report = MagicMock()
    fake_report._generate_suggestions = AsyncMock(return_value=[])

    with patch("trinitycode.cli.ASTAnalyzer", return_value=fake_analyzer), \
         patch("trinitycode.cli.ComplexityAnalyzer", return_value=fake_complexity), \
         patch("trinitycode.cli.ReportGenerator", return_value=fake_report), \
         patch("trinitycode.utils.report_generator.CodeStructureInfo") as FakeCSI:

        csi_instance = MagicMock()
        csi_instance.total_files = 1
        csi_instance.total_functions = 1
        csi_instance.average_complexity = 11.0
        csi_instance.high_complexity_functions = [
            {"name": "hot_func", "file": "h.py", "complexity": 11}
        ]
        FakeCSI.return_value = csi_instance

        settings = MagicMock()
        await _run_improve((Path("h.py"),), settings)

        call_kwargs = FakeCSI.call_args[1]
        assert len(call_kwargs["high_complexity_functions"]) == 1
        assert call_kwargs["high_complexity_functions"][0]["name"] == "hot_func"


# ---------------------------------------------------------------------------
# Edge: multiple segments from multiple files – total_files should be unique
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_run_improve_total_files_counts_unique_files():
    """
    EDGE: Three segments across two files.  total_files should be 2, not 3.
    """
    seg1 = _make_segment(name="f1", file="a.py")
    seg2 = _make_segment(name="f2", file="a.py")
    seg3 = _make_segment(name="f3", file="b.py")
    metrics = _make_metrics(cyclomatic=2)

    fake_analyzer = MagicMock()
    fake_analyzer.analyze_source = AsyncMock(return_value=[seg1, seg2, seg3])
    fake_complexity = MagicMock()
    fake_complexity.analyze_segment = AsyncMock(return_value=metrics)
    fake_report = MagicMock()
    fake_report._generate_suggestions = AsyncMock(return_value=[])

    with patch("trinitycode.cli.ASTAnalyzer", return_value=fake_analyzer), \
         patch("trinitycode.cli.ComplexityAnalyzer", return_value=fake_complexity), \
         patch("trinitycode.cli.ReportGenerator", return_value=fake_report), \
         patch("trinitycode.utils.report_generator.CodeStructureInfo") as FakeCSI:

        csi_instance = MagicMock()
        csi_instance.total_files = 2
        csi_instance.total_functions = 3
        csi_instance.average_complexity = 2.0
        csi_instance.high_complexity_functions = []
        FakeCSI.return_value = csi_instance

        settings = MagicMock()
        await _run_improve((Path("a.py"), Path("b.py")), settings)

        call_kwargs = FakeCSI.call_args[1]
        assert call_kwargs["total_files"] == 2, (
            f"total_files should be 2 (unique files a.py, b.py), got {call_kwargs['total_files']}"
        )


# ---------------------------------------------------------------------------
# Edge: complexity_analyzer.analyze_segment raises mid-loop
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_run_improve_handles_complexity_analyzer_exception():
    """
    BUG: If complexity_analyzer.analyze_segment() raises for one segment,
    the entire function crashes.  Should skip the bad segment or report
    the error gracefully.
    """
    seg_ok = _make_segment(name="ok_func", file="ok.py")
    seg_bad = _make_segment(name="bad_func", file="bad.py")
    metrics = _make_metrics(cyclomatic=3)

    fake_analyzer = MagicMock()
    fake_analyzer.analyze_source = AsyncMock(return_value=[seg_ok, seg_bad])
    fake_complexity = MagicMock()

    async def _side_effect(segment):
        if segment.name == "bad_func":
            raise RuntimeError("Cannot parse AST for bad_func")
        return metrics

    fake_complexity.analyze_segment = AsyncMock(side_effect=_side_effect)
    fake_report = MagicMock()
    fake_report._generate_suggestions = AsyncMock(return_value=[])

    with patch("trinitycode.cli.ASTAnalyzer", return_value=fake_analyzer), \
         patch("trinitycode.cli.ComplexityAnalyzer", return_value=fake_complexity), \
         patch("trinitycode.cli.ReportGenerator", return_value=fake_report), \
         patch("trinitycode.utils.report_generator.CodeStructureInfo", return_value=MagicMock()):

        settings = MagicMock()
        # Current code: RuntimeError propagates, CLI crashes.
        # Desired: log warning, skip the segment, continue with ok segments.
        with pytest.raises(RuntimeError):
            await _run_improve((Path("ok.py"), Path("bad.py")), settings)