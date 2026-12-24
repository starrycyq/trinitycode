# -*- coding: utf-8 -*-
"""cargo + junit 真实 subprocess 执行——补 zig/go/node/pytest 之外的执行器。

真实工具链：cargo test（crate 结构 src/lib.rs + tests/）、
junit（javac 编译 + junit-platform-console-standalone 运行）。
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from trinitycode.core.trinity.local_executors import (
    execute_cargo_test_executor,
    execute_junit_executor,
)


def _tool_available(cmd: list[str]) -> bool:
    try:
        subprocess.run(cmd, capture_output=True, timeout=10)
        return True
    except (OSError, subprocess.TimeoutExpired):
        return False


# ============================================================================
# cargo test 真实执行（crate 结构：src/lib.rs + tests/）
# ============================================================================

@pytest.mark.skipif(not _tool_available(["cargo", "--version"]),
                    reason="cargo 不可用")
def test_cargo_executor_real(tmp_path):
    """真实 cargo test——src/lib.rs（被测源码）+ tests/audit_test.rs（产物）。"""
    # crate 结构——Cargo.toml 指向 src/lib.rs
    (tmp_path / "Cargo.toml").write_text(
        "[package]\nname = \"calc\"\nversion = \"0.1.0\"\nedition = \"2021\"\n",
        encoding="utf-8",
    )
    src = tmp_path / "src"
    src.mkdir()
    (src / "lib.rs").write_text(
            "pub fn clamp(v: i32, lo: i32, hi: i32) -> i32 {\n"
            "    if v < lo { return lo; }\n"
            "    if v > hi { return hi; }\n"
            "    v\n"
            "}\n",
            encoding="utf-8",
        )
    tests = tmp_path / "tests"
    tests.mkdir()
    (tests / "audit_test.rs").write_text(
            "#[test]\n"
            "fn audit_clamp() {\n"
            "    assert_eq!(clamp(5, 0, 10), 5);\n"
            "}\n",
            encoding="utf-8",
        )
    result = execute_cargo_test_executor(
        test_code="use calc::clamp;\n#[test]\nfn audit_clamp() { assert_eq!(clamp(5,0,10), 5); }\n",
        file_path="src/lib.rs",
        project_root=str(tmp_path),
    )
    assert result["success"] is True
    assert result["passed"] >= 1


# ============================================================================
# junit 真实执行（javac 编译 + junit console 运行）
# ============================================================================

@pytest.mark.skipif(not _tool_available(["javac", "-version"]),
                    reason="javac 不可用")
def test_junit_executor_real(tmp_path):
    """真实 junit——javac 编译被测源码+产物，junit console 运行。"""
    pkg = tmp_path / "calc"
    pkg.mkdir()
    # 被测源码（同 package——package-private 可访问）
    (pkg / "Calc.java").write_text(
            "package calc;\n"
            "public class Calc {\n"
            "    public static int clamp(int v, int lo, int hi) {\n"
            "        if (v < lo) return lo;\n"
            "        if (v > hi) return hi;\n"
            "        return v;\n"
            "    }\n"
            "}\n",
            encoding="utf-8",
        )
    # 产物测试（同 package——package-private 可访问）
    test_code = (
            "package calc;\n"
            "import org.junit.jupiter.api.Test;\n"
            "import static org.junit.jupiter.api.Assertions.assertEquals;\n"
            "\n"
            "public class CalcAuditTest {\n"
            "    @Test\n"
            "    public void testClamp() {\n"
            "        assertEquals(5, Calc.clamp(5, 0, 10));\n"
            "    }\n"
            "}\n"
    )
    result = execute_junit_executor(
        test_code=test_code,
        file_path=str(pkg / "Calc.java"),
    )
    assert result["success"] is True
    assert result["passed"] >= 1
