"""段级集成测试：执行段。

真实 _merge_codes 合并逻辑 → mock run_tests（subprocess）→ 验证合并产物。
段间边界：测试执行器 mock（返回假统计），合并逻辑真实执行。
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from trinitycode.core.trinity.audit_flow.units.execute import (
    _merge_codes,
    merge_and_rerun,
    run_tests,
)


class TestMergeCodes:
    """合并段——真实 _merge_codes 拼接多对象测试代码。"""

    def test_merge_python_concatenates(self):
        """Python 合并——多段测试代码直接拼接。"""
        code1 = "def test_a():\n    assert True\n"
        code2 = "def test_b():\n    assert False\n"
        merged = _merge_codes("python", [code1, code2])
        assert "test_a" in merged
        assert "test_b" in merged

    def test_merge_python_preserves_both_functions(self):
        """Python 合并——两段函数都保留（不丢段）。"""
        code1 = "def test_x():\n    pass\n"
        code2 = "def test_y():\n    pass\n"
        merged = _merge_codes("python", [code1, code2])
        assert merged.count("def test_") == 2

    def test_merge_empty_list(self):
        """空列表 → 空字符串。"""
        assert _merge_codes("python", []) == ""

    def test_merge_single_code(self):
        """单段代码——原样返回。"""
        code = "def test_only():\n    pass\n"
        assert _merge_codes("python", [code]) == code


class TestExecutionSegment:
    """执行段——真实 merge_and_rerun + mock run_tests。"""

    def test_merge_and_rerun_merges_and_reruns(self, tmp_path: Path):
        """真实 merge_and_rerun——合并多段 → mock 执行 → 返回统计。"""
        # 准备两个对象的测试代码
        code_a = "def test_a():\n    assert True\n"
        code_b = "def test_b():\n    assert True\n"

        # mock run_tests——返回假统计（真实执行器走 subprocess，这里 mock）
        with patch(
            "trinitycode.core.trinity.audit_flow.units.execute.run_tests",
            new=MagicMock(return_value={"passed": 2, "failed": 0, "error": ""}),
        ):
            merged_code, result = merge_and_rerun(
                layout={
                    "language": "python",
                    "test_abs": str(tmp_path / "merged_test.py"),
                    "executor": "pytest",
                },
                all_test_code=[code_a, code_b],
                file_path=str(tmp_path / "source.py"),
            )

        assert result["passed"] == 2
        assert result["failed"] == 0
        assert "test_a" in merged_code
        assert "test_b" in merged_code

    def test_merge_and_rerun_writes_merged_file(self, tmp_path: Path):
        """真实 merge_and_rerun——合并产物写入文件。"""
        code = "def test_written():\n    assert True\n"
        merged_path = tmp_path / "merged_test.py"

        with patch(
            "trinitycode.core.trinity.audit_flow.units.execute.run_tests",
            new=MagicMock(return_value={"passed": 1, "failed": 0, "error": ""}),
        ):
            merged_code, _ = merge_and_rerun(
                layout={
                    "language": "python",
                    "test_abs": str(merged_path),
                    "executor": "pytest",
                },
                all_test_code=[code],
                file_path=str(tmp_path / "source.py"),
            )

        assert merged_path.exists()
        content = merged_path.read_text(encoding="utf-8")
        assert "test_written" in content

    def test_run_tests_returns_stats(self, tmp_path: Path):
        """真实 run_tests——pytest 执行器返回统计。"""
        # 写一个真实测试文件
        test_file = tmp_path / "real_test.py"
        test_file.write_text("def test_real():\n    assert True\n", encoding="utf-8")

        result = run_tests(
            layout={"language": "python", "test_abs": str(test_file), "executor": "pytest"},
            test_code="def test_real():\n    assert True\n",
            file_path=str(tmp_path / "source.py"),
        )
        assert result["passed"] >= 1
        assert result["failed"] == 0
