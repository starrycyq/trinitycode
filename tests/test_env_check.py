# -*- coding: utf-8 -*-
"""多语言环境冒烟（env_check）测试——按语言分派检查工具链。

不 mock shutil/subprocess 的行为部分——真实 PATH 检查（本机有什么验什么）；
缺失分支用 monkeypatch 模拟。语言覆盖七种：python/js/ts/rust/go/zig/java。
"""

from pathlib import Path

from trinitycode.core.trinity.env_check import (
    check_project_toolchain,
    format_toolchain_report,
    toolchain_status,
)


# ===========================================================================
# 真实环境：本机有的工具链应该报"可用"
# ===========================================================================

def test_python_toolchain_available():
    """本机 pytest 必然可用（测试套件就跑在它上面）。"""
    ok, msg = toolchain_status("python")
    assert ok is True, f"pytest 应可用: {msg}"


def test_all_present_languages_available():
    """项目里有的语言——本机工具链可用的都报可用（缺失的如实报缺失）。"""
    status = check_project_toolchain({"python": 5})
    assert status["python"] == "可用"


def test_unknown_language_not_blocked():
    """未知语言不拦（执行器自己会报错——环境检查不越权）。"""
    ok, msg = toolchain_status("cobol")
    assert ok is True
    assert msg == ""


# ===========================================================================
# 缺失分支（monkeypatch 模拟——验证报告形态，不依赖本机装没装）
# ===========================================================================

def test_missing_toolchain_reported(monkeypatch):
    """工具链缺失——语言、工具名、安装提示都如实报告。"""
    import shutil

    def _no_which(name):
        return None  # PATH 里没有

    monkeypatch.setattr(shutil, "which", _no_which)
    ok, msg = toolchain_status("go")
    assert ok is False
    assert "go 未安装" in msg
    assert "go.dev" in msg  # 安装提示


def test_missing_go_and_rust_report(monkeypatch):
    """多语言缺失——每种缺失语言单独一行；python 保留可用。"""
    import shutil
    import sys

    real_py = sys.executable

    def _fake_which(name):
        # python 走 sys.executable（真实存在）；其余工具链全部缺失
        return real_py if name == real_py else None

    monkeypatch.setattr(shutil, "which", _fake_which)
    status = check_project_toolchain({"python": 3, "go": 2, "rust": 1})
    report = format_toolchain_report(status)
    assert "go" in report and "未安装" in report
    assert "cargo" in report  # rust 的工具名
    assert "pytest" not in report  # python 可用——不在缺失列表


def test_format_all_available():
    status = {"python": "可用", "javascript": "可用"}
    report = format_toolchain_report(status)
    assert "2 种语言工具链全部可用" in report
    assert "python, javascript" in report


def test_format_empty():
    assert format_toolchain_report({}) == ""


def test_typescript_uses_node():
    """TS 检查走 node（与 JS 同工具链——node:test）。"""
    import shutil

    monkeypatch_set = None

    def _fake_which(name):
        return "/usr/bin/node" if name == "node" else None

    import unittest.mock as mock
    with mock.patch.object(shutil, "which", side_effect=_fake_which):
        ok, msg = toolchain_status("typescript")
    assert ok is True
