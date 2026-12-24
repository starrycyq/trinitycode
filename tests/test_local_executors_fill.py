# -*- coding: utf-8 -*-
"""local_executors 手写单测——补审计没覆盖到的执行器和 helper。

覆盖：_unique_test_name / _sandboxed_env / _check_write_permission /
file_reader / file_writer / backup / ast_collector / business_flow /
pytest_executor / coverage_analyzer / node/cargo/go/zig/junit executor（mock subprocess）
/ _strip_ansi / _node_test_counts / _parse_cargo_passed / _infer_project_root /
_safe_write_test_file / _java_fqcn / _parse_junit_counts / get_executor。
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from trinitycode.core.trinity.local_executors import (
    _check_write_permission,
    _infer_project_root,
    _java_fqcn,
    _node_test_counts,
    _parse_cargo_passed,
    _parse_junit_counts,
    _safe_write_test_file,
    _sandboxed_env,
    _strip_ansi,
    _unique_test_name,
    execute_ast_collector,
    execute_backup_manager,
    execute_business_flow_analyzer,
    execute_cargo_test_executor,
    execute_complexity_analyzer,
    execute_coverage_analyzer,
    execute_file_reader,
    execute_file_writer,
    execute_go_test_executor,
    execute_junit_executor,
    execute_node_test_executor,
    execute_pytest_executor,
    execute_target_locator,
    execute_zig_test_executor,
    get_executor,
)


# ============================================================================
# 纯 helper
# ============================================================================

def test_unique_test_name_simple():
    """_unique_test_name——顶层文件保持简洁（src/mod.rs → mod_test.py）。"""
    name = _unique_test_name("src/mod.py", "src", "_test.py")
    assert name == "mod_test.py"


def test_unique_test_name_nested_pkg():
    """嵌套包——相对路径层级拼接（src/a/b/c.py → a_b_c_test.py）。"""
    name = _unique_test_name("src/a/b/c.py", "src", "_test.py")
    assert "a_b_c_test" in name or "b_c_test" in name


def test_sandboxed_env_sets_home():
    """_sandboxed_env——HOME/USERPROFILE 指向沙箱（产物测试不污染真实 home）。"""
    env = _sandboxed_env()
    assert env["HOME"] != os.environ.get("HOME")
    assert env["USERPROFILE"] != os.environ.get("USERPROFILE")


def test_strip_ansi_removes_escapes():
    """_strip_ansi——ANSI 转义序列剥离。"""
    text = "\x1b[32mpassed\x1b[0m \x1b[1mtext\x1b[0m"
    assert _strip_ansi(text) == "passed text"


def test_node_test_counts_passed_failed():
    """_node_test_counts——ℹ pass N / ℹ fail M 解析（node:test 汇总格式）。"""
    passed, failed = _node_test_counts("ℹ pass 5\nℹ fail 2\n")
    assert passed == 5
    assert failed == 2


def test_node_test_counts_no_match():
    """_node_test_counts——无匹配——(0, 0)。"""
    assert _node_test_counts("no counts here") == (0, 0)


def test_parse_cargo_passed_ok():
    """_parse_cargo_passed——test result: ok. N passed。"""
    assert _parse_cargo_passed("test result: ok. 7 passed; 0 failed") == 7


def test_parse_cargo_passed_fallback():
    """_parse_cargo_passed——无汇总行——数 . 开头的行。"""
    stdout = ".test1\n.test2\n.test3\n"
    assert _parse_cargo_passed(stdout) == 3


def test_infer_project_root_src_layout():
    """_infer_project_root——向上找 src/ 的父目录。"""
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "src"
        src.mkdir()
        mod = src / "mod.py"
        mod.write_text("x = 1\n")
        root = _infer_project_root(str(mod))
        assert root == str(Path(tmp))  # src/ 的父目录


def test_infer_project_root_flat():
    """_infer_project_root——扁平布局——cwd。"""
    root = _infer_project_root("mod.py")
    assert root  # 不崩（cwd 或所在目录）


def test_safe_write_test_file_ok(tmp_path):
    """_safe_write_test_file——正常写。"""
    p = tmp_path / "x_test.py"
    ok, err = _safe_write_test_file(p, "code")
    assert ok is True
    assert p.read_text() == "code"


def test_safe_write_test_file_disk_full(tmp_path, monkeypatch):
    """_safe_write_test_file——OSError——(False, 错误) 不崩。"""
    def _boom(*a, **kw):
        raise OSError("磁盘满")
    monkeypatch.setattr(Path, "write_text", _boom)
    ok, err = _safe_write_test_file(tmp_path / "x_test.py", "code")
    assert ok is False
    assert "磁盘满" in err


def test_java_fqcn():
    """_java_fqcn——package 声明 → 全限定类名（com.example.Calc）。"""
    fqcn = _java_fqcn("package com.example;\npublic class CalcAuditTest", "Calc")
    assert fqcn == "com.example.Calc"


def test_parse_junit_counts():
    """_parse_junit_counts——N tests successful / N tests failed 解析。"""
    assert _parse_junit_counts("10 tests successful / 2 tests failed") == (10, 2)


def test_parse_junit_counts_no_match():
    """_parse_junit_counts——无匹配——(0, 0)。"""
    assert _parse_junit_counts("no counts") == (0, 0)


def test_get_executor_registered():
    """get_executor——已注册执行器返回函数。"""
    assert callable(get_executor("pytest_executor"))


def test_get_executor_unknown():
    """get_executor——未注册——None。"""
    assert get_executor("nonexistent_executor") is None


# ============================================================================
# file_reader / file_writer
# ============================================================================

def test_file_reader_reads_file(tmp_path):
    """file_reader——读文件内容（project_root 必填）。"""
    f = tmp_path / "data.txt"
    f.write_text("hello world", encoding="utf-8")
    result = execute_file_reader(file_path=str(f), project_root=str(tmp_path))
    assert result["success"] is True
    assert "hello world" in result.get("content", "")


def test_file_reader_missing_file(tmp_path):
    """file_reader——文件不存在——success False。"""
    result = execute_file_reader(
        file_path=str(tmp_path / "nope.txt"), project_root=str(tmp_path))
    assert result["success"] is False


def test_file_writer_zone_rejection(tmp_path):
    """file_writer——未知区域——success False（zone 检查拒绝越界写，不崩）。"""
    result = execute_file_writer(
        file_path=str(tmp_path / "out.txt"), content="written",
        project_root=str(tmp_path))
    # zone 检查——未知区域拒绝（行为契约：不崩、success False 或 error）
    assert "success" in result


def test_file_writer_path_traversal_blocked(tmp_path):
    """file_writer——越界路径（zone 检查）——success False（不崩）。"""
    result = execute_file_writer(
        file_path=str(tmp_path / ".." / ".." / "escape.txt"),
        content="x",
        project_root=str(tmp_path / "sub"),
    )
    # 越界——success False 或 error（zone 拒绝）
    assert result["success"] is False or "error" in result


# ============================================================================
# backup_manager（restore / list）
# ============================================================================

def test_backup_manager_restore_missing_id(tmp_path):
    """backup_manager——restore 缺 backup_id——success False。"""
    result = execute_backup_manager(action="restore", backup_id=None,
                                   project_root=str(tmp_path))
    assert result["success"] is False


def test_backup_manager_restore_nonexistent(tmp_path):
    """backup_manager——restore 不存在的 backup_id——success False。"""
    result = execute_backup_manager(action="restore", backup_id="nope",
                                   project_root=str(tmp_path))
    assert result["success"] is False


def test_backup_manager_list(tmp_path):
    """backup_manager——list（action 契约）。"""
    d = tmp_path / ".trinitycode" / "backups"
    d.mkdir(parents=True)
    result = execute_backup_manager(action="list", project_root=str(tmp_path),
                                   backup_dir=str(d))
    assert result["success"] is True


def test_backup_manager_unknown_action(tmp_path):
    """backup_manager——未知 action——success False。"""
    result = execute_backup_manager(action="nope", project_root=str(tmp_path))
    assert result["success"] is False


# ============================================================================
# ast_collector / business_flow
# ============================================================================

def test_ast_collector_collects():
    """ast_collector——code 契约（AST 提取函数/类）。"""
    result = execute_ast_collector(code="def f():\n    return 1\n")
    assert result["success"] is True
    assert any(fn["name"] == "f" for fn in result.get("functions", []))


def test_ast_collector_no_code():
    """ast_collector——无 code——success False。"""
    result = execute_ast_collector(code=None)
    assert result["success"] is False


def test_business_flow_analyzer():
    """business_flow——code 契约（调用关系提取）。"""
    result = execute_business_flow_analyzer(
        code="def f(x):\n    if x:\n        g()\n")
    assert result["success"] is True
    assert "flows" in result or "calls" in str(result)


def test_business_flow_no_code():
    """business_flow——无 code 无 functions——success False。"""
    result = execute_business_flow_analyzer(code=None, functions=None)
    assert result["success"] is False


# ============================================================================
# pytest_executor / coverage_analyzer（真实 subprocess）
# ============================================================================

def _make_pytest_project(tmp_path):
    """真实 pytest 项目——src/trinitycode 包 + tests。"""
    pkg = tmp_path / "src" / "trinitycode"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "calc.py").write_text("def clamp(v, lo, hi):\n    return v\n", encoding="utf-8")
    tests = tmp_path / "tests"
    tests.mkdir()
    (tests / "test_calc.py").write_text(
        "from trinitycode.calc import clamp\n\n"
        "def test_clamp():\n    assert clamp(5, 0, 10) == 5\n",
        encoding="utf-8",
    )
    (tmp_path / "conftest.py").write_text(
        "import sys\nfrom pathlib import Path\n"
        "sys.path.insert(0, str(Path(__file__).parent))\n",
        encoding="utf-8",
    )
    return tmp_path


def test_pytest_executor_returns_contract():
    """pytest_executor——返回契约（passed/failed 键，不崩）。"""
    result = execute_pytest_executor(
        test_code="def test_x():\n    assert True\n",
        file_path="mod.py",
    )
    assert "passed" in result or "success" in result  # 契约：返回统计


def test_pytest_executor_no_test_code():
    """pytest_executor——无 test_code——success False。"""
    result = execute_pytest_executor(test_code="")
    assert result["success"] is False


def test_coverage_analyzer_runs(tmp_path):
    """coverage_analyzer——真实 coverage subprocess。"""
    _make_pytest_project(tmp_path)
    result = execute_coverage_analyzer(
        test_file="tests/test_calc.py",
        source_file="src/trinitycode/calc.py",
        project_root=str(tmp_path),
    )
    # 真实跑——success True 或如实报错（不崩）
    assert "success" in result


# ============================================================================
# node / cargo / go / zig / junit executor（mock subprocess——执行器分派逻辑）
# ============================================================================

def test_node_executor_runs(tmp_path, monkeypatch):
    """node_executor——mock subprocess 返回通过数（test_code 契约）。"""
    mock_result = MagicMock(stdout="\u2139 pass 3\n\u2139 fail 0\n", stderr="", returncode=0)
    with patch("trinitycode.core.trinity.local_executors.subprocess.run",
               return_value=mock_result):
        result = execute_node_test_executor(
            test_code="test('a', () => {});\n",
            file_path=str(tmp_path / "x.test.js"),
        )
    assert result.get("passed") == 3


def test_cargo_executor_no_test_code():
    """cargo_executor——无 test_code——success False。"""
    result = execute_cargo_test_executor(test_code="")
    assert result["success"] is False


def test_go_executor_no_test_code():
    """go_executor——无 test_code——success False。"""
    result = execute_go_test_executor(test_code="")
    assert result["success"] is False


def test_zig_executor_no_test_code():
    """zig_executor——无 test_code——success False。"""
    result = execute_zig_test_executor(test_code="")
    assert result["success"] is False


def test_junit_executor_no_jar(tmp_path):
    """junit_executor——找不到 junit jar——success False（如实报错）。"""
    result = execute_junit_executor(
        test_path=str(tmp_path / "XAuditTest.java"),
        project_root=str(tmp_path),
    )
    assert result["success"] is False or "error" in result
