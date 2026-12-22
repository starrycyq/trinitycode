# === main ===
import pytest
from unittest.mock import MagicMock, patch
import sys
from io import StringIO


def _run_main_with_capture(mock_cls):
    """Helper: run main() with stdout captured, return output string."""
    captured = StringIO()
    old_stdout = sys.stdout
    sys.stdout = captured
    try:
        from examples.advanced import _02_ai_workflow as mod
        mod.main()
    finally:
        sys.stdout = old_stdout
    return captured.getvalue()


@patch('examples.advanced._02_ai_workflow.AIAssistant')
def test_main_security_result_is_displayed(mock_cls):
    # Bug: check_security 返回值被丢弃，只打印"检查完成"，
    # 用户无法看到安全检查的具体结果（是否有漏洞）。
    # 业务逻辑：应展示安全检查结果摘要。
    mock_assistant = MagicMock()
    mock_assistant.check_security.return_value = {"issues": ["SQL注入风险"]}
    mock_cls.return_value = mock_assistant

    output = _run_main_with_capture(mock_cls)

    assert "SQL注入风险" in output  # FAIL: security result silently discarded


@patch('examples.advanced._02_ai_workflow.AIAssistant')
def test_main_generated_tests_are_displayed(mock_cls):
    # Bug: generate_tests 返回值被丢弃，只打印"测试生成完成"，
    # 用户无法看到生成的测试内容。
    # 业务逻辑：应展示生成的测试代码或摘要。
    mock_assistant = MagicMock()
    mock_assistant.generate_tests.return_value = "def test_process_payment(): ..."
    mock_cls.return_value = mock_assistant

    output = _run_main_with_capture(mock_cls)

    assert "def test_process_payment" in output  # FAIL: generated tests silently discarded


@patch('examples.advanced._02_ai_workflow.AIAssistant')
def test_main_close_called_on_exception(mock_cls):
    # Bug: main() 中 analyze_code 抛异常时，assistant.close() 不会被调用
    #（无 try/finally），导致资源泄漏。
    # 业务逻辑：无论是否异常，close() 都应被调用（资源清理）。
    mock_assistant = MagicMock()
    mock_assistant.analyze_code.side_effect = RuntimeError("AI服务不可用")
    mock_cls.return_value = mock_assistant

    with pytest.raises(RuntimeError):
        from examples.advanced import _02_ai_workflow as mod
        mod.main()

    assert mock_assistant.close.call_count == 1  # FAIL: close never called on exception


@patch('examples.advanced._02_ai_workflow.AIAssistant')
def test_main_analysis_result_always_printed(mock_cls):
    # Bug: if analysis 为 None/空，if analysis: 分支跳过，分析结果被静默忽略，
    # 用户不知道分析是否成功。
    # 业务逻辑：应始终展示分析结果，即使为空也应提示。
    mock_assistant = MagicMock()
    mock_assistant.analyze_code.return_value = None
    mock_cls.return_value = mock_assistant

    output = _run_main_with_capture(mock_cls)

    assert "分析结果" in output  # FAIL: analysis result silently skipped when falsy

# === main ===

