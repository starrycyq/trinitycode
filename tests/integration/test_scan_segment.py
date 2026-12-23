"""段级集成测试：扫描段。

真实执行 scan_file → classify → choose_strategy——验证 FileInfo 字段与策略判定。
不 mock 扫描器本身（真实读文件、真实 AST 解析）。
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from trinitycode.core.trinity.test_dispatcher import (
    FileInfo,
    classify,
    scan_file,
)
from trinitycode.core.trinity.audit_flow.dispatch import choose_strategy


@pytest.fixture
def sample_python_file(tmp_path: Path) -> Path:
    """真实 Python 源文件——含函数/类/外部依赖/异步。"""
    f = tmp_path / "sample.py"
    f.write_text(
        "import os\n"
        "import requests\n"
        "\n"
        "def simple_fn(a, b):\n"
        "    return a + b\n"
        "\n"
        "async def fetch_data(url):\n"
        "    resp = requests.get(url)\n"
        "    return resp.json()\n"
        "\n"
        "class Calculator:\n"
        "    def add(self, x, y):\n"
        "        return x + y\n",
        encoding="utf-8",
    )
    return f


class TestScanSegment:
    """扫描段——真实 scan_file 读文件 + AST 提取。"""

    def test_scan_file_extracts_functions(self, sample_python_file: Path):
        info = scan_file(str(sample_python_file))
        assert info is not None
        assert info.language == "python"
        assert len(info.functions) >= 2  # simple_fn, fetch_data（类方法不提取）
        names = {f["name"] for f in info.functions}
        assert "simple_fn" in names
        assert "fetch_data" in names

    def test_scan_file_detects_external_deps(self, sample_python_file: Path):
        """真实检测 import requests → has_external_deps=True。"""
        info = scan_file(str(sample_python_file))
        assert info.has_external_deps is True  # requests 是外部依赖

    def test_scan_file_detects_async(self, sample_python_file: Path):
        """真实检测 async def → is_async=True。"""
        info = scan_file(str(sample_python_file))
        assert info.is_async is True

    def test_classify_python_with_external_deps(self, sample_python_file: Path):
        """真实 classify——有外部依赖 → mock 策略。"""
        info = scan_file(str(sample_python_file))
        assert classify(info) == "mock"  # has_external_deps → mock

    def test_choose_strategy_mock_for_external_deps(self, sample_python_file: Path):
        """真实 choose_strategy——外部依赖文件走 mock 路径。"""
        info = scan_file(str(sample_python_file))
        assert choose_strategy(info) == "mock"

    def test_classify_simple_python_unit(self, tmp_path: Path):
        """无外部依赖的简单 Python → unit 策略。"""
        f = tmp_path / "simple.py"
        f.write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
        info = scan_file(str(f))
        assert classify(info) == "unit"

    def test_scan_nonexistent_file_returns_none(self, tmp_path: Path):
        """不存在的文件 → None（不崩）。"""
        assert scan_file(str(tmp_path / "nope.py")) is None

    def test_scan_empty_file(self, tmp_path: Path):
        """空文件 → FileInfo 但无函数。"""
        f = tmp_path / "empty.py"
        f.write_text("", encoding="utf-8")
        info = scan_file(str(f))
        assert info is not None
        assert info.functions == []

    def test_scan_syntax_error_file(self, tmp_path: Path):
        """语法错误文件 → FileInfo（函数列表空，不崩）。"""
        f = tmp_path / "broken.py"
        f.write_text("def func(:\n    pass\n", encoding="utf-8")
        info = scan_file(str(f))
        assert info is not None
        assert info.functions == []  # 语法错误——无函数提取
