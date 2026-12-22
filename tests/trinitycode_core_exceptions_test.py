import pytest

from trinitycode.core.exceptions import (
    handle_error,
    FileOperationError,
    TrinityCodeError,
    TrinityTimeoutError,
)


def test_handle_error_file_not_found_without_filename_keeps_message():
    # Bug: message 只拼 error.filename；手动 raise 的 FileNotFoundError 没有 filename
    # → 生成 "File not found: None"，原始错误信息被完全丢弃。
    err = FileNotFoundError("No such file or directory: 'missing.txt'")
    result = handle_error(err, {"op": "read"})

    assert isinstance(result, FileOperationError)
    assert result.cause is err
    assert result.details == {"op": "read"}
    assert "None" not in str(result)
    assert "missing.txt" in str(result)


def test_handle_error_permission_error_without_filename_keeps_message():
    # Bug: 同上，PermissionError 无 filename 时 message 变成 "Permission denied: None"，
    # 业务上应保留原始 strerror/描述。
    err = PermissionError("operation not permitted by sandbox policy")
    result = handle_error(err)

    assert isinstance(result, FileOperationError)
    assert result.cause is err
    assert "None" not in str(result)
    assert "sandbox policy" in str(result)


def test_handle_error_does_not_alias_caller_context():
    # Bug: details = context or {} 直接复用调用方 dict，错误对象后续写入 details
    # 会污染调用方的 context（共享可变状态）；应做拷贝。
    context = {"node": "n1"}
    result = handle_error(ValueError("boom"), context)

    assert result.details == {"node": "n1"}
    result.details["injected"] = True
    assert context == {"node": "n1"}
