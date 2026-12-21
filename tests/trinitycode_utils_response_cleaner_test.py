import pytest
from trinitycode.utils.response_cleaner import clean_llm_response


def test_clean_llm_response_bug_whitespace_language_accepted():
    # Bug: `if not language` 只挡空串/None，纯空白 "   " 被当成合法语言传给 cleaner；
    # 业务上空白语言等价于空，应抛 ValueError。
    with pytest.raises(ValueError) as excinfo:
        clean_llm_response("print('hi')", "   ")
    assert "language cannot be empty" in str(excinfo.value)


def test_clean_llm_response_bug_non_string_language_accepted():
    # Bug: language 没有类型校验，非字符串真值（如 123）绕过 `not language` 直接进入 cleaner；
    # 业务上 language 必须是 str，应抛 TypeError（与 response 的校验对称）。
    with pytest.raises(TypeError) as excinfo:
        clean_llm_response("print('hi')", 123)
    assert "language must be str, got int" in str(excinfo.value)


def test_clean_llm_response_extracts_fenced_code():
    # 核心业务：带 markdown 围栏 + 前后解释文字的响应应只返回围栏内代码本体。
    raw = "Here is the code:\n```python\nprint('hi')\n```\nHope this helps!"
    assert clean_llm_response(raw, "python").strip() == "print('hi')"
