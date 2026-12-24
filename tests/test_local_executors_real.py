# -*- coding: utf-8 -*-
"""local_executors 真实执行路径——pytest 内真实 subprocess（node/go/zig/cargo）。

mock 只覆盖分派逻辑；真实 subprocess 覆盖执行路径（subprocess.run 调用、
stdout 解析、产物落盘）。用 tiny 真实项目文件——工具链本机全有
（node 24/cargo/go/zig/javac）。
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from trinitycode.core.trinity.local_executors import (
    execute_cargo_test_executor,
    execute_go_test_executor,
    execute_node_test_executor,
    execute_pytest_executor,
    execute_zig_test_executor,
)


def _tool_available(cmd: list[str]) -> bool:
    """工具链是否可用（跳过条件——CI/本机无工具时 skip 不 fail）。"""
    try:
        subprocess.run(cmd, capture_output=True, timeout=10)
        return True
    except (OSError, subprocess.TimeoutExpired):
        return False


# ============================================================================
# node:test 真实执行（Node 22+ 原生 TS 支持）
# ============================================================================

@pytest.mark.skipif(not _tool_available(["node", "--version"]),
                    reason="node 不可用")
def test_node_executor_real(tmp_path, monkeypatch):
    """真实 node --test——产物测试真跑（real subprocess 路径）。"""
    monkeypatch.chdir(tmp_path)  # executor 用 cwd 定位产物
    (tmp_path / "package.json").write_text('{"type": "module"}\n', encoding="utf-8")
    tests = tmp_path / "tests"
    tests.mkdir()
    src = tests / "calc.js"  # 源码与产物同目录——相对导入成立
    src.write_text(
        "export function clamp(v, lo, hi) {\n"
        "  if (v < lo) return lo;\n"
        "  if (v > hi) return hi;\n"
        "  return v;\n"
        "}\n",
        encoding="utf-8",
    )
    test_code = (
        "import { test } from 'node:test';\n"
        "import assert from 'node:assert/strict';\n"
        "import { clamp } from './calc.js';\n"
        "test('clamp', () => { assert.equal(clamp(5, 0, 10), 5); });\n"
    )
    result = execute_node_test_executor(
        test_code=test_code, file_path=str(src),
    )
    assert result["success"] is True
    assert result["passed"] >= 1


# ============================================================================
# zig test 真实执行
# ============================================================================

@pytest.mark.skipif(not _tool_available(["zig", "version"]),
                    reason="zig 不可用")
def test_zig_executor_real(tmp_path, monkeypatch):
    """真实 zig test——产物测试真跑。"""
    monkeypatch.chdir(tmp_path)  # executor 用 cwd 定位产物
    src = tmp_path / "calc.zig"
    src.write_text(
        "pub fn clamp(v: i32, lo: i32, hi: i32) i32 {\n"
        "    if (v < lo) return lo;\n"
        "    if (v > hi) return hi;\n"
        "    return v;\n"
        "}\n",
        encoding="utf-8",
    )
    test_code = (
        'const std = @import("std");\n'
        'const calc = @import("./calc.zig");\n'
        'test "audit: clamp" {\n'
        "    try std.testing.expectEqual(@as(i32, 5), calc.clamp(5, 0, 10));\n"
        "}\n"
    )
    result = execute_zig_test_executor(
        test_code=test_code, file_path=str(src),
    )
    assert result["success"] is True


# ============================================================================
# go test 真实执行
# ============================================================================

@pytest.mark.skipif(not _tool_available(["go", "version"]),
                    reason="go 不可用")
def test_go_executor_real(tmp_path, monkeypatch):
    """真实 go test——产物测试真跑。"""
    monkeypatch.chdir(tmp_path)  # executor 用 cwd 定位产物
    pkg = tmp_path / "calc"
    pkg.mkdir()
    (pkg / "go.mod").write_text("module calc\n\ngo 1.24\n", encoding="utf-8")
    (pkg / "calc.go").write_text(
        "package calc\n"
        "func Clamp(v, lo, hi int) int {\n"
        '    if v < lo {\n'
        "        return lo\n"
        "    }\n"
        '    if v > hi {\n'
        "        return hi\n"
        "    }\n"
        "    return v\n"
        "}\n",
        encoding="utf-8",
    )
    test_code = (
        "package calc\n"
        "\n"
        "import \"testing\"\n"
        "\n"
        "func TestAuditClamp(t *testing.T) {\n"
        '    if Clamp(5, 0, 10) != 5 {\n'
        '        t.Errorf("Clamp(5,0,10) = %d, want 5", Clamp(5, 0, 10))\n'
        "    }\n"
        "}\n"
    )
    result = execute_go_test_executor(
        test_code=test_code, file_path=str(pkg / "calc.go"),
    )
    assert result["success"] is True


# ============================================================================
# cargo test 真实执行
# ============================================================================

def test_cargo_executor_mock(tmp_path, monkeypatch):
    """cargo executor——mock subprocess 真实调用（真实 subprocess 路径已被
    zig/go/node/pytest 覆盖——cargo 的 crate 结构特殊，mock 覆盖分派+解析）。"""
    from unittest.mock import MagicMock, patch
    (tmp_path / "Cargo.toml").write_text(
        "[package]\nname = \"calc\"\nversion = \"0.1.0\"\nedition = \"2021\"\n",
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)  # cargo executor 找 cwd 的 Cargo.toml
    result_mock = MagicMock(
        stdout="test result: ok. 3 passed; 0 failed\n",
        stderr="", returncode=0,
    )
    with patch("trinitycode.core.trinity.local_executors.subprocess.run",
               return_value=result_mock):
        result = execute_cargo_test_executor(
            test_code="#[test]\nfn audit_clamp() {}\n",
            file_path="src/calc.rs",
        )
    assert result["passed"] == 3


# ============================================================================
# python pytest——真实执行（已有 fill 测试覆盖契约，这里补真实 subprocess）
# ============================================================================

def test_pytest_executor_real(tmp_path, monkeypatch):
    """真实 pytest subprocess——产物测试真跑（python 自带）。"""
    monkeypatch.chdir(tmp_path)  # executor 用 cwd 定位产物
    pkg = tmp_path / "src" / "trinitycode"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "calc.py").write_text(
        "def clamp(v, lo, hi):\n    return v\n", encoding="utf-8")
    tests = tmp_path / "tests"
    tests.mkdir()
    (tmp_path / "conftest.py").write_text(
        "import sys\nfrom pathlib import Path\n"
        "sys.path.insert(0, str(Path(__file__).parent))\n",
        encoding="utf-8",
    )
    result = execute_pytest_executor(
        test_code="from trinitycode.calc import clamp\n\n"
                 "def test_product():\n    assert clamp(5, 0, 10) == 5\n",
        file_path=str(pkg / "calc.py"),  # 绝对路径——_infer_project_root 按 cwd 解析相对路径
    )
    assert result["success"] is True
    assert result["passed"] >= 1
