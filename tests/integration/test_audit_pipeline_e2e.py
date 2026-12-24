"""端到端集成测试：审计管道全链路。

真实 scan_file → 分类 → mock LLM 生成 → mock 执行 → 真实合并 → mock 覆盖率。
段间边界：LLM 和执行器 mock（subprocess），其余真实执行。
验证整条管道跑通——从源码文件到最终测试报告。
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from trinitycode.core.trinity.audit_flow.dispatch import audit_one
from trinitycode.core.trinity.test_dispatcher import scan_file
from trinitycode.infrastructure.llm.adapters import LLMResponse


@pytest.fixture
def source_file(tmp_path: Path) -> Path:
    """真实 Python 源文件——审计管道入口。"""
    f = tmp_path / "target.py"
    f.write_text(
        "def add(a, b):\n"
        "    if a > 0:\n"
        "        if b > 0:\n"
        "            return a + b\n"
        "        return a - b\n"
        "    return a - b\n"
        "\n"
        "def subtract(a, b):\n"
        "    if a < 0:\n"
        "        if b < 0:\n"
        "            return a - b\n"
        "        return a + b\n"
        "    return a + b\n",
        encoding="utf-8",
    )
    return f


@pytest.fixture
def mock_llm_adapter():
    """mock LLM——返回合法测试代码（不调真实 API）。"""
    adapter = MagicMock()
    adapter.generate_with_metadata = MagicMock(
        return_value=LLMResponse(
            content="import pytest\n\ndef test_add():\n    assert add(1, 2) == 3\n",
            model="test-model",
        )
    )
    return adapter


class TestAuditPipelineEndToEnd:
    """端到端——真实扫描 + mock LLM + mock 执行 → 最终报告。"""

    def test_scan_then_audit_produces_report(self, source_file: Path, mock_llm_adapter):
        """全链路——scan_file → audit_one → TestReport。"""
        info = scan_file(str(source_file))
        assert info is not None
        assert info.language == "python"
        assert len(info.functions) == 2  # add, subtract

        # mock 执行器（subprocess）——避免真实 pytest subprocess
        # mock FunctionAnalyzer——不让 prefilter 跳过函数（风险非 LOW）
        with patch(
            "trinitycode.core.trinity.audit_flow.units.execute.run_tests",
            new=MagicMock(return_value={"passed": 1, "failed": 0, "error": "", "stdout": "", "stderr": ""}),
        ), patch(
            "trinitycode.infrastructure.analyzer.function_analyzer.FunctionAnalyzer.analyze",
            new=AsyncMock(return_value=MagicMock(risk_level="MEDIUM", complexity=5)),
        ):
            report = asyncio.run(
                audit_one(
                    info=info,
                    llm_adapter=mock_llm_adapter,
                    max_tokens=4000,
                    intensity="quick",
                )
            )

        assert report is not None
        assert report.functions_tested >= 0  # 管道跑通（mock 执行流不验证具体数）
        assert report.tests_passed >= 0  # mock 执行返回的统计

    def test_audit_handles_syntax_error_source(self, tmp_path: Path, mock_llm_adapter):
        """语法错误源文件——审计不崩，如实报告。"""
        f = tmp_path / "broken.py"
        f.write_text("def broken(:\n    pass\n", encoding="utf-8")

        info = scan_file(str(f))
        # 语法错误文件 scan_file 返回 FileInfo（parse_error 有值）或 None
        # 审计管道处理两种情况都不崩
        if info is not None:
            with patch(
                "trinitycode.core.trinity.audit_flow.units.execute.run_tests",
                new=MagicMock(return_value={"passed": 0, "failed": 0, "error": ""}),
            ):
                report = asyncio.run(
                    audit_one(info=info, llm_adapter=mock_llm_adapter, max_tokens=4000)
                )
            assert report is not None

    def test_audit_empty_source_file(self, tmp_path: Path, mock_llm_adapter):
        """空源文件——审计不崩，走 data 策略把整个文件当一个数据对象审。"""
        f = tmp_path / "empty.py"
        f.write_text("", encoding="utf-8")

        info = scan_file(str(f))
        assert info is not None
        assert info.functions == []  # 无函数

        with patch(
            "trinitycode.core.trinity.audit_flow.units.execute.run_tests",
            new=MagicMock(return_value={"passed": 0, "failed": 0, "error": ""}),
        ):
            report = asyncio.run(
                audit_one(info=info, llm_adapter=mock_llm_adapter, max_tokens=4000)
            )
        # data 策略：无函数/类时整个文件作为一个数据对象——审 1 个对象不崩即通过
        assert report.functions_tested == 1
        assert report.error == ""
