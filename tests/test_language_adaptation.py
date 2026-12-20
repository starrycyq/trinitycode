"""多语言适配测试——验证按语言走对应的提示词模板、执行器与风险预过滤。

覆盖：Rust / Python 的提示词与执行器选择、LOW 风险跳过、执行器注册完整性。
"""

import sys
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))


def _mock_function_analyzer(risk="MEDIUM", function_type="CALCULATOR"):
    """Mock FunctionAnalyzer 返回指定风险（否则简单函数会被预过滤跳过）。"""
    from trinitycode.infrastructure.analyzer.function_analyzer import (
        FunctionAnalysis, FunctionType, RiskLevel,
    )

    result = FunctionAnalysis(
        function_name="process",
        function_type=getattr(FunctionType, function_type),
        purpose="process numbers",
        business_rules=[],
        data_flows=[],
        execution_paths=[],
        risk_level=getattr(RiskLevel, risk),
        test_scenarios=[],
        dependencies=[],
        side_effects=[],
        assumptions=[],
    )
    mock_fa = MagicMock()
    mock_fa.analyze = AsyncMock(return_value=result)
    return mock_fa


def _capture_prompts(adapter: MagicMock) -> str:
    """把 adapter 收到过的所有 prompt 拼起来。"""
    chunks = []
    for call in adapter.generate_with_metadata.call_args_list:
        chunks.append(call.kwargs.get("prompt") or (call.args[0] if call.args else ""))
    return "\n".join(chunks)


@pytest.mark.asyncio
async def test_rust_project_generates_rust_tests(tmp_path):
    """Rust 文件应生成 cargo test 风格的测试（#[test]），并用 cargo_test_executor。"""
    from trinitycode.core.trinity.audit_flow import audit_one
    from trinitycode.core.trinity.test_dispatcher import FileInfo

    rust_file = tmp_path / "src" / "main.rs"
    rust_file.parent.mkdir(parents=True)
    rust_file.write_text(
        "fn process(a: i32, b: i32) -> i32 { if a > 0 { a + b } else { b - a } }\n",
        encoding="utf-8",
    )

    info = FileInfo(
        path=str(rust_file),
        language="rust",
        size=100,
        functions=[{
            "name": "process", "line": 1, "params": ["a", "b"], "is_async": False,
            "complexity": 3, "is_public": True,
            "source": "fn process(a: i32, b: i32) -> i32 { if a > 0 { a + b } else { b - a } }",
        }],
    )

    rust_test = (
        "use main::process;\n\n"
        "#[test]\nfn process_bug_scenario() {\n"
        "    // Bug: 负数分支返回 b - a\n"
        "    assert_eq!(process(1, 2), 3);\n}\n"
    )
    mock_adapter = MagicMock()
    mock_adapter.generate_with_metadata = MagicMock(
        return_value=MagicMock(content=rust_test)
    )

    with patch(
        "trinitycode.infrastructure.analyzer.function_analyzer.FunctionAnalyzer",
        return_value=_mock_function_analyzer(),
    ), patch(
        "trinitycode.core.trinity.audit_flow.units.execute.get_executor"
    ) as mock_get_exec:
        mock_executor = MagicMock(return_value={"passed": 1, "failed": 0, "error": "", "success": True})
        mock_get_exec.return_value = mock_executor

        report = await audit_one(info, mock_adapter)

    prompt = _capture_prompts(mock_adapter)
    assert "cargo test" in prompt, f"Rust prompt 应包含 cargo test，实际: {prompt[:300]}"
    assert "#[test]" in prompt, "Rust prompt 应包含 #[test] 模板"
    assert "import pytest" not in prompt, "Rust prompt 不应出现 pytest 模板"

    executor_names = [c.args[0] for c in mock_get_exec.call_args_list if c.args]
    assert "cargo_test_executor" in executor_names, f"应用 cargo_test_executor，实际: {executor_names}"
    assert report.strategy == "unit"


@pytest.mark.asyncio
async def test_python_project_generates_python_tests(tmp_path):
    """Python 文件应生成 pytest 测试，并用 pytest_executor。"""
    from trinitycode.core.trinity.audit_flow import audit_one
    from trinitycode.core.trinity.test_dispatcher import FileInfo

    py_file = tmp_path / "src" / "mod.py"
    py_file.parent.mkdir(parents=True)
    py_file.write_text(
        "def process(a, b):\n    if a > 0:\n        return a + b\n    else:\n        return b - a\n",
        encoding="utf-8",
    )

    info = FileInfo(
        path=str(py_file),
        language="python",
        size=50,
        functions=[{
            "name": "process", "line": 1, "params": ["a", "b"], "is_async": False,
            "complexity": 3,
            "source": "def process(a, b):\n    if a > 0:\n        return a + b\n    else:\n        return b - a",
        }],
    )

    py_test = (
        "import pytest\n"
        "from mod import process\n\n"
        "def test_process_negative_branch():\n"
        "    # Bug: 负数分支返回 b - a\n"
        "    assert process(1, 2) == 3\n"
    )
    mock_adapter = MagicMock()
    mock_adapter.generate_with_metadata = MagicMock(
        return_value=MagicMock(content=py_test)
    )

    with patch(
        "trinitycode.infrastructure.analyzer.function_analyzer.FunctionAnalyzer",
        return_value=_mock_function_analyzer(),
    ), patch(
        "trinitycode.core.trinity.audit_flow.units.execute.get_executor"
    ) as mock_get_exec:
        mock_executor = MagicMock(return_value={"passed": 1, "failed": 0, "error": "", "success": True})
        mock_get_exec.return_value = mock_executor

        report = await audit_one(info, mock_adapter)

    prompt = _capture_prompts(mock_adapter)
    assert "pytest" in prompt, f"Python prompt 应包含 pytest，实际: {prompt[:300]}"

    executor_names = [c.args[0] for c in mock_get_exec.call_args_list if c.args]
    assert "pytest_executor" in executor_names, f"应用 pytest_executor，实际: {executor_names}"
    assert report.strategy == "unit"


@pytest.mark.asyncio
async def test_low_risk_functions_skipped(tmp_path):
    """LOW 风险 + 简单函数应在调度层被预过滤——不浪费 LLM 调用。"""
    from trinitycode.core.trinity.audit_flow import audit_one
    from trinitycode.core.trinity.test_dispatcher import FileInfo

    py_file = tmp_path / "src" / "mod.py"
    py_file.parent.mkdir(parents=True)
    py_file.write_text("def get_value():\n    return 42\n", encoding="utf-8")

    info = FileInfo(
        path=str(py_file),
        language="python",
        size=30,
        functions=[{
            "name": "get_value", "line": 1, "params": [], "is_async": False,
            "complexity": 1, "source": "def get_value():\n    return 42",
        }],
    )

    mock_adapter = MagicMock()
    mock_adapter.generate_with_metadata = MagicMock(
        return_value=MagicMock(content="def test_get_value():\n    assert get_value() == 42\n")
    )

    with patch(
        "trinitycode.infrastructure.analyzer.function_analyzer.FunctionAnalyzer",
        return_value=_mock_function_analyzer(risk="LOW", function_type="ACCESSOR"),
    ):
        report = await audit_one(info, mock_adapter)

    assert mock_adapter.generate_with_metadata.call_count == 0, \
        "LOW 风险函数不应调 LLM——应在调度层被预过滤"
    assert report.skipped is True


def test_all_languages_have_executor():
    """语言映射表里每个语言都指向真实存在的执行器——名称不匹配会让审计必崩。"""
    from trinitycode.core.trinity.audit_flow.langs import LANG_PROFILES
    from trinitycode.core.trinity.local_executors import LOCAL_EXECUTORS

    expected = {
        "python": "pytest_executor",
        "javascript": "node_test_executor",
        "typescript": "node_test_executor",
        "rust": "cargo_test_executor",
        "go": "go_test_executor",
        "java": "junit_executor",
        "zig": "zig_test_executor",
    }
    for lang, executor_name in expected.items():
        profile = LANG_PROFILES.get(lang)
        assert profile is not None, f"LANG_PROFILES 缺语言: {lang}"
        assert profile.executor == executor_name, \
            f"{lang} 应指向 {executor_name}，实际: {profile.executor}"
        assert executor_name in LOCAL_EXECUTORS, \
            f"'{executor_name}' 不在 LOCAL_EXECUTORS 里: {list(LOCAL_EXECUTORS.keys())}"
