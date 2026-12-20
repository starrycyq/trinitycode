"""Tests that expose bugs in trinitycode.core.exceptions.handle_error."""

import pytest

from trinitycode.core.exceptions import (
    FileOperationError,
    TrinityCodeError,
    TrinityTimeoutError,
    handle_error,
)


# ──────────────────────────────────────────────
# Bug 1: FileNotFoundError with filename=None
# 业务逻辑：当 filename 为 None 时，不应产出 "File not found: None"，
# 而应回退到 str(error) 或明确标注文件未知。
# ──────────────────────────────────────────────
def test_filenotfound_error_with_none_filename_produces_meaningful_message():
    """BUG: filename=None → message 变成 'File not found: None'，丢失 errno/strerror。"""
    err = FileNotFoundError(2, "No such file or directory")
    # filename 默认为 None
    assert err.filename is None

    result = handle_error(err)

    assert isinstance(result, FileOperationError)
    # 正确行为：不应出现字面量 "None"，应包含原始错误描述
    assert "None" not in result.message, (
        f"message 不应包含字面 'None'，实际为: {result.message!r}"
    )
    # 应包含 errno 或 strerror 的某一种
    assert "No such file" in result.message or "2" in result.message, (
        f"message 应包含原始错误信息, 实际为: {result.message!r}"
    )


# ──────────────────────────────────────────────
# Bug 2: PermissionError with filename=None
# 同上，"Permission denied: None" 无意义。
# ──────────────────────────────────────────────
def test_permission_error_with_none_filename_produces_meaningful_message():
    """BUG: PermissionError() 无参时 filename=None → 'Permission denied: None'。"""
    err = PermissionError(13, "Permission denied")
    assert err.filename is None

    result = handle_error(err)

    assert isinstance(result, FileOperationError)
    assert "None" not in result.message, (
        f"message 不应包含字面 'None'，实际为: {result.message!r}"
    )
    assert "Permission denied" in result.message, (
        f"message 应包含 strerror，实际为: {result.message!r}"
    )


# ──────────────────────────────────────────────
# Bug 3: 裸 TimeoutError() 产生空消息
# 业务逻辑：超时错误应有默认描述，如 "Operation timed out"。
# ──────────────────────────────────────────────
def test_bare_timeout_error_does_not_produce_empty_message():
    """BUG: str(TimeoutError()) == ''，导致 TrinityTimeoutError.message 为空字符串。"""
    err = TimeoutError()  # 无参数
    assert str(err) == ""

    result = handle_error(err)

    assert isinstance(result, TrinityTimeoutError)
    # 正确行为：即使原始 error 无描述，也应提供有意义的默认消息
    assert result.message.strip() != "", (
        "空 TimeoutError 不应产生空消息，应有默认描述如 'Operation timed out'"
    )


# ──────────────────────────────────────────────
# Bug 4: 传入 None 不报错，静默生成无意义错误
# 业务逻辑：参数类型为 Exception，传入 None 应抛 TypeError/ValueError。
# ──────────────────────────────────────────────
def test_handle_error_rejects_none_input():
    """BUG: handle_error(None) 不抛异常，静默返回 TrinityCodeError(message='None')。"""
    with pytest.raises((TypeError, ValueError)):
        handle_error(None)


# ──────────────────────────────────────────────
# Bug 5: TrinityTimeoutError 分支为死代码（若它是 TrinityCodeError 子类）
# 验证：传入 TrinityTimeoutError 时，应被第一个 isinstance 拦截直接返回，
# 而不是走 elif 分支重新包装。若走 elif 分支则 cause 被设置为自身，逻辑矛盾。
# ──────────────────────────────────────────────
def test_trinity_timeout_error_returned_as_is_not_rewrapped():
    """BUG: 若 TrinityTimeoutError 是 TrinityCodeError 子类，
    elif 分支中 isinstance(error, TrinityTimeoutError) 永远不可达（死代码）。
    验证实际行为：应被首个 if 拦截，原样返回同一对象。"""
    original = TrinityTimeoutError(message="original timeout", cause=ValueError("root"))
    result = handle_error(original)

    # 正确行为：同一个对象被返回（不重新包装）
    assert result is original, (
        "TrinityTimeoutError 是 TrinityCodeError 子类，应原样返回而非重新包装"
    )


# ──────────────────────────────────────────────
# 边界：context=None 应等价于 context={}
# ──────────────────────────────────────────────
def test_context_none_treated_as_empty_dict():
    """边界：context=None 时 details 应为 {}，不应为 None。"""
    err = ValueError("something went wrong")
    result = handle_error(err, context=None)

    assert isinstance(result, TrinityCodeError)
    assert result.details == {}


# ──────────────────────────────────────────────
# 边界：context 为实际 dict 时应透传到 details
# ──────────────────────────────────────────────
def test_context_dict_is_preserved_in_details():
    """边界：传入的 context dict 应完整保留在 details 中。"""
    ctx = {"stage": "parsing", "line": 42}
    err = ValueError("bad input")
    result = handle_error(err, context=ctx)

    assert result.details == ctx
    assert result.details["stage"] == "parsing"
    assert result.details["line"] == 42


# ──────────────────────────────────────────────
# 正常路径：普通 Exception 应被包装为 TrinityCodeError
# ──────────────────────────────────────────────
def test_generic_exception_wrapped_as_trinity_code_error():
    """正常路径：非特殊 Exception 应生成 TrinityCodeError，cause 保留原始异常。"""
    original = RuntimeError("unexpected state")
    result = handle_error(original, context={"retry": False})

    assert isinstance(result, TrinityCodeError)
    assert not isinstance(result, FileOperationError)
    assert not isinstance(result, TrinityTimeoutError)
    assert result.message == "unexpected state"
    assert result.cause is original
    assert result.details == {"retry": False}


# ──────────────────────────────────────────────
# 正常路径：TrinityCodeError 子类应原样返回
# ──────────────────────────────────────────────
def test_existing_trinity_code_error_returned_as_is():
    """正常路径：已是 TrinityCodeError 的实例应直接返回，不重新包装。"""
    original = TrinityCodeError(message="known error", details={"x": 1})
    result = handle_error(original)

    assert result is original


# ──────────────────────────────────────────────
# 正常路径：带 filename 的 FileNotFoundError
# ──────────────────────────────────────────────
def test_filenotfound_with_filename_included_in_message():
    """正常路径：filename 非 None 时消息应包含文件名。"""
    err = FileNotFoundError(2, "No such file", filename="/etc/passwd")
    result = handle_error(err)

    assert isinstance(result, FileOperationError)
    assert "/etc/passwd" in result.message
    assert result.cause is err


# ──────────────────────────────────────────────
# 正常路径：带 filename 的 PermissionError
# ──────────────────────────────────────────────
def test_permission_error_with_filename_included_in_message():
    """正常路径：filename 非 None 时消息应包含文件名。"""
    err = PermissionError(13, "Permission denied", filename="/root/.ssh/id_rsa")
    result = handle_error(err)

    assert isinstance(result, FileOperationError)
    assert "/root/.ssh/id_rsa" in result.message
    assert result.cause is err


# ──────────────────────────────────────────────
# 边界：TimeoutError 带消息
# ──────────────────────────────────────────────
def test_timeout_error_with_message_preserved():
    """边界：有描述的 TimeoutError 消息应保留。"""
    err = TimeoutError("LLM call timed out after 30s")
    result = handle_error(err, context={"endpoint": "/v1/chat"})

    assert isinstance(result, TrinityTimeoutError)
    assert result.message == "LLM call timed out after 30s"
    assert result.cause is err
    assert result.details == {"endpoint": "/v1/chat"}


# ──────────────────────────────────────────────
# 边界：传入非 Exception 的普通对象（如 str）
# 业务逻辑：类型标注为 Exception，传入 str 应报错而非静默处理。
# ──────────────────────────────────────────────
def test_handle_error_rejects_non_exception_input():
    """边界：传入 str/int 等非 Exception 对象应抛 TypeError。"""
    with pytest.raises(TypeError):
        handle_error("just a string")
    with pytest.raises(TypeError):
        handle_error(42)