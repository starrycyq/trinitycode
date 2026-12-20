import sys
import subprocess
from pathlib import Path

import pytest

from trinitycode.config.smart_detector import SmartDetector


# 缺陷：_analyze_file 只统计 ast.FunctionDef，漏掉 ast.AsyncFunctionDef，
# 异步函数被静默丢弃，导致项目复杂度低估。业务上 async def 也是函数。
def test_SmartDetector_detect_project_size_counts_async_functions(tmp_path):
    f = tmp_path / "a.py"
    f.write_text(
        "async def fetch():\n    return 1\n\ndef sync_fn():\n    return 2\n",
        encoding="utf-8",
    )
    d = SmartDetector()
    info = d.detect_project_size([f])
    assert info["file_count"] == 1
    assert info["total_functions"] == 2


# 缺陷：off-by-one。文档定义 medium 为 1000-10000 行、large 为 >10000 行，
# 但代码用 total_lines < 10000 判定，恰好 10000 行被错划为 large。
def test_SmartDetector_detect_project_size_10000_lines_is_medium(tmp_path):
    f = tmp_path / "big.py"
    f.write_text("x = 1\n" * 10000, encoding="utf-8")
    d = SmartDetector()
    info = d.detect_project_size([f])
    assert info["total_lines"] == 10000
    assert info["size_category"] == "medium"


# 缺陷：Windows 版本号解析对 platform.version() 的空/非数字值无防护，
# int(build) 直接抛 ValueError；环境探测不应因版本串异常而崩溃。
def test_SmartDetector_detect_system_resources_windows_empty_version(monkeypatch):
    for mod in ("psutil", "torch", "GPUtil"):
        monkeypatch.setitem(sys.modules, mod, None)
    monkeypatch.setattr("platform.system", lambda: "Windows")
    monkeypatch.setattr("platform.release", lambda: "10")
    monkeypatch.setattr("platform.version", lambda: "")
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(FileNotFoundError()))

    d = SmartDetector()
    res = d.detect_system_resources()
    assert isinstance(res, dict)
    assert res["gpu_available"] is False