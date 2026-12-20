# -*- coding: utf-8 -*-
"""增量落盘 + 对象级续跑测试（2026-12-20）。

核心诉求：超时/崩溃不丢已审成果——每个对象审完立即落盘，
checkpoint 记对象级完成状态，resume 跳过已完成对象。
"""

import re

from trinitycode.core.trinity.audit_runner import _recover_done_objects


# ===========================================================================
# _recover_done_objects——从增量落盘的测试文件恢复已完成对象
# ===========================================================================

def test_recover_done_objects_basic(tmp_path):
    """基本恢复——`# === obj_name ===` 标记解析。"""
    f = tmp_path / "mod_test.py"
    f.write_text(
        "# === func_a ===\n"
        "def test_a():\n"
        "    assert True\n"
        "\n"
        "# === func_b ===\n"
        "def test_b():\n"
        "    assert True\n",
        encoding="utf-8",
    )
    assert _recover_done_objects(str(f)) == ["func_a", "func_b"]


def test_recover_done_objects_empty_file(tmp_path):
    """空文件——无已完成对象。"""
    f = tmp_path / "empty_test.py"
    f.write_text("", encoding="utf-8")
    assert _recover_done_objects(str(f)) == []


def test_recover_done_objects_no_file(tmp_path):
    """文件不存在——回空列表，不炸。"""
    assert _recover_done_objects(str(tmp_path / "nonexistent_test.py")) == []


def test_recover_done_objects_partial(tmp_path):
    """部分落盘——只有已审完的对象有标记。"""
    f = tmp_path / "partial_test.py"
    f.write_text(
        "# === func_a ===\n"
        "def test_a():\n"
        "    assert True\n"
        "# 这行不是标记\n"
        "some_code()\n",
        encoding="utf-8",
    )
    assert _recover_done_objects(str(f)) == ["func_a"]


def test_recover_done_objects_malformed(tmp_path):
    """畸形标记——不匹配的不提取。"""
    f = tmp_path / "bad_test.py"
    f.write_text(
        "# === func_a ===\n"
        "# === no close\n"
        "# === \n"
        "# === func_b extra ===\n",
        encoding="utf-8",
    )
    result = _recover_done_objects(str(f))
    assert "func_a" in result
    assert "func_b" not in result  # extra text after === 不匹配


# ===========================================================================
# TestReport.done_objects 字段
# ===========================================================================

def test_test_report_has_done_objects():
    """TestReport 带 done_objects——checkpoint 记录 + resume 跳过。"""
    from trinitycode.core.trinity.test_dispatcher import TestReport

    r = TestReport(file="x.py", language="python", strategy="unit",
                   done_objects=["func_a", "func_b"])
    assert r.done_objects == ["func_a", "func_b"]


def test_test_report_done_objects_default():
    """默认空——旧 checkpoint 兼容。"""
    from trinitycode.core.trinity.test_dispatcher import TestReport

    r = TestReport(file="x.py", language="python", strategy="unit")
    assert r.done_objects == []
