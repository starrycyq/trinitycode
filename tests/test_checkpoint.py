"""Checkpoint 落盘机制测试——验证审计结果不丢。"""

import json
import sys
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from trinitycode.core.trinity.audit_runner import (
    _persist_checkpoint,
    run_audit,
    build_summary,
)


def test_persist_checkpoint_writes_valid_json(tmp_path):
    """checkpoint 文件必须是合法 JSON。"""
    results = [
        {"file": "a.py", "rel_path": "src/a.py", "passed": 3, "failed": 1, "coverage": 80.0, "error": "bug found"},
        {"file": "b.py", "rel_path": "src/b.py", "passed": 5, "failed": 0, "coverage": 95.0, "error": ""},
    ]
    _persist_checkpoint(tmp_path, results)

    checkpoint_path = tmp_path / ".trinitycode" / "audit_checkpoint.json"
    assert checkpoint_path.exists(), "checkpoint 文件必须存在"

    with open(checkpoint_path, "r", encoding="utf-8") as f:
        loaded = json.load(f)

    assert len(loaded) == 2
    assert loaded[0]["file"] == "a.py"
    assert loaded[0]["passed"] == 3
    assert loaded[1]["file"] == "b.py"


def test_persist_checkpoint_creates_directory(tmp_path):
    """目录不存在时自动创建。"""
    results = [{"file": "x.py", "passed": 1, "failed": 0, "coverage": 50.0, "error": ""}]
    _persist_checkpoint(tmp_path, results)

    assert (tmp_path / ".trinitycode").is_dir()


def test_persist_checkpoint_empty_results(tmp_path):
    """空结果列表也要落盘（防止崩溃时连空文件都没有）。"""
    _persist_checkpoint(tmp_path, [])

    checkpoint_path = tmp_path / ".trinitycode" / "audit_checkpoint.json"
    assert checkpoint_path.exists()
    with open(checkpoint_path, "r", encoding="utf-8") as f:
        loaded = json.load(f)
    assert loaded == []


def _fake_report(passed=1, failed=0, coverage=80.0, error=""):
    from trinitycode.core.trinity.test_dispatcher import TestReport

    return TestReport(
        file="x.py", language="python", strategy="unit",
        functions_tested=1, tests_passed=passed, tests_failed=failed,
        coverage=coverage, error=error,
    )


@pytest.mark.asyncio
async def test_run_audit_persists_each_file(tmp_path):
    """每个文件审计完立即落盘——不等全部完成。"""
    # 创建假项目
    src_dir = tmp_path / "src"
    src_dir.mkdir()
    (src_dir / "mod_a.py").write_text("def func_a():\n    return 1\n", encoding="utf-8")
    (src_dir / "mod_b.py").write_text("def func_b():\n    return 2\n", encoding="utf-8")

    with patch(
        "trinitycode.core.trinity.audit_runner.audit_one",
        AsyncMock(return_value=_fake_report()),
    ) as mock_audit:
        results = await run_audit(
            project_path=tmp_path,
            api_key="test-key",
            api_url="https://example.com/v1/chat/completions",
            model="test-model",
            depth="quick",
        )

    # 验证结果
    assert mock_audit.call_count == 2
    assert len(results) == 2
    checkpoint_path = tmp_path / ".trinitycode" / "audit_checkpoint.json"
    assert checkpoint_path.exists(), "审计完成后 checkpoint 必须存在"

    with open(checkpoint_path, "r", encoding="utf-8") as f:
        loaded = json.load(f)
    assert len(loaded) == 2


@pytest.mark.asyncio
async def test_run_audit_resume_skips_done_files(tmp_path):
    """resume=True 跳过已审计的文件。"""
    src_dir = tmp_path / "src"
    src_dir.mkdir()
    (src_dir / "mod_a.py").write_text("def func_a():\n    return 1\n", encoding="utf-8")
    (src_dir / "mod_b.py").write_text("def func_b():\n    return 2\n", encoding="utf-8")

    with patch(
        "trinitycode.core.trinity.audit_runner.audit_one",
        AsyncMock(return_value=_fake_report()),
    ):
        await run_audit(
            project_path=tmp_path,
            api_key="test-key",
            api_url="https://example.com/v1/chat/completions",
            model="test-model",
            depth="quick",
        )

    # checkpoint 里已有 mod_a 和 mod_b
    checkpoint_path = tmp_path / ".trinitycode" / "audit_checkpoint.json"
    with open(checkpoint_path, "r", encoding="utf-8") as f:
        first_run = json.load(f)
    assert len(first_run) == 2

    # resume=True——应该跳过已完成的文件，审计函数不被调用
    with patch(
        "trinitycode.core.trinity.audit_runner.audit_one",
        AsyncMock(return_value=_fake_report()),
    ) as mock_audit:
        await run_audit(
            project_path=tmp_path,
            api_key="test-key",
            api_url="https://example.com/v1/chat/completions",
            model="test-model",
            depth="quick",
            resume=True,
        )

    # resume 后不再审计任何文件（都已完成）
    assert mock_audit.call_count == 0, "resume 应跳过所有已审计文件"


@pytest.mark.asyncio
async def test_run_audit_timeout_records_error(tmp_path):
    """超时文件要有错误记录，不静默丢失。"""
    src_dir = tmp_path / "src"
    src_dir.mkdir()
    (src_dir / "slow.py").write_text("def slow_fn():\n    return 1\n", encoding="utf-8")

    import asyncio

    async def hang_forever(*args, **kwargs):
        await asyncio.sleep(9999)

    with patch("trinitycode.core.trinity.audit_runner.audit_one", hang_forever):
        results = await run_audit(
            project_path=tmp_path,
            api_key="test-key",
            api_url="https://example.com/v1/chat/completions",
            model="test-model",
            depth="quick",
            file_timeout=1,  # 1 秒超时
        )

    assert len(results) == 1
    assert results[0]["error"] == "审计超时（1s），跳过"
    assert results[0]["passed"] == 0
    assert results[0]["failed"] == 0

    # checkpoint 也要记录超时
    checkpoint_path = tmp_path / ".trinitycode" / "audit_checkpoint.json"
    with open(checkpoint_path, "r", encoding="utf-8") as f:
        loaded = json.load(f)
    assert loaded[0]["error"] == "审计超时（1s），跳过"


# ===========================================================================
# _unique_test_name 测试——避免同名文件冲突
# ===========================================================================

def test_unique_test_name_top_level_file():
    """顶层文件保持简洁名：src/mod.rs → mod_test.py"""
    from trinitycode.core.trinity.local_executors import _unique_test_name
    name = _unique_test_name("E:/proj/src/mod.rs", "E:/proj", "_test.py")
    assert name == "mod_test.py", f"顶层文件应保持简洁名，实际: {name}"


def test_unique_test_name_nested_file():
    """嵌套文件用路径层级：src/framework/mod.rs → framework_mod_test.py"""
    from trinitycode.core.trinity.local_executors import _unique_test_name
    name = _unique_test_name("E:/proj/src/framework/mod.rs", "E:/proj", "_test.py")
    assert name == "framework_mod_test.py", f"嵌套文件应用路径层级，实际: {name}"


def test_unique_test_name_deeply_nested():
    """深层嵌套：src/ui/widgets/tabs.rs → ui_widgets_tabs_test.py"""
    from trinitycode.core.trinity.local_executors import _unique_test_name
    name = _unique_test_name("E:/proj/src/ui/widgets/tabs.rs", "E:/proj", "_test.py")
    assert name == "ui_widgets_tabs_test.py", f"深层嵌套应用路径层级，实际: {name}"


def test_unique_test_name_multiple_same_stem():
    """多个同名文件生成不同测试文件名——核心场景"""
    from trinitycode.core.trinity.local_executors import _unique_test_name
    n1 = _unique_test_name("E:/proj/src/mod.rs", "E:/proj", "_test.py")
    n2 = _unique_test_name("E:/proj/src/framework/mod.rs", "E:/proj", "_test.py")
    n3 = _unique_test_name("E:/proj/src/ui/mod.rs", "E:/proj", "_test.py")
    n4 = _unique_test_name("E:/proj/src/renderer/mod.rs", "E:/proj", "_test.py")
    n5 = _unique_test_name("E:/proj/src/text/mod.rs", "E:/proj", "_test.py")
    # 5 个 mod.rs 必须生成 5 个不同的测试文件名
    names = {n1, n2, n3, n4, n5}
    assert len(names) == 5, f"5 个 mod.rs 应生成 5 个不同文件名，实际只有 {len(names)} 个: {names}"


def test_unique_test_name_no_project_root():
    """无法推断项目根目录时回退到文件名"""
    from trinitycode.core.trinity.local_executors import _unique_test_name
    name = _unique_test_name("mod.rs", "", "_test.py")
    assert name == "mod_test.py", f"无项目根目录应回退到文件名，实际: {name}"
