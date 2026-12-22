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

# === handle_error ===
import pytest
from trinitycode.core.exceptions import handle_error, TrinityCodeError, FileOperationError, TrinityTimeoutError

def test_handle_error_shallow_copy_nested_mutable_shared():
    context = {'items': [1, 2, 3], 'config': {'key': 'val'}}
    original_items = context['items']
    result = handle_error(FileNotFoundError('missing'), context)
    result.details['items'].append(99)
    assert context['items'] == original_items

def test_handle_error_custom_filenotfound_without_filename():
    # FileNotFoundError 手动 raise（无 filename）时保留原始错误文本
    err = FileNotFoundError("fake file not found")  # 无 filename 参数——message 为错误文本
    result = handle_error(err, {'path': '/tmp/x'})
    assert isinstance(result, FileOperationError)
    assert 'File not found' in result.message
    assert result.cause is err

import pytest
from trinitycode.core.exceptions import handle_error


def test_handle_error_preserves_isadirectory_error_type():
    # Bug: IsADirectoryError (OSError subclass) falls to generic else branch
    # and loses its specific type, becoming generic TrinityCodeError.
    err = IsADirectoryError("/some/path")
    result = handle_error(err)
    assert isinstance(result, IsADirectoryError)


def test_handle_error_preserves_notadirectory_error_type():
    # Bug: NotADirectoryError (OSError subclass) falls to generic else branch
    # and loses its specific type, becoming generic TrinityCodeError.
    err = NotADirectoryError("/some/file")
    result = handle_error(err)
    assert isinstance(result, NotADirectoryError)


def test_handle_error_preserves_fileexists_error_type():
    # Bug: FileExistsError (OSError subclass) falls to generic else branch
    # and loses its specific type, becoming generic TrinityCodeError.
    err = FileExistsError("/some/path")
    result = handle_error(err)
    assert isinstance(result, FileExistsError)
