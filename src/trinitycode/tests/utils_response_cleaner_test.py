"""
Tests for trinitycode.utils.response_cleaner.clean_llm_response
Focus: exposing bugs, boundary conditions, and type-coercion gaps.
"""
import pytest
from trinitycode.utils.response_cleaner import clean_llm_response


# ------------------------------------------------------------------
# BUG 1: language parameter has no type validation
# ------------------------------------------------------------------

def test_language_int_should_raise_type_error():
    """BUG: language=123 (int) passes the `not language` guard and is
    forwarded to _cleaner.clean(). The type hint is str; the docstring
    only documents ValueError for empty/None, but a non-string type
    should raise TypeError for safety.
    """
    with pytest.raises(TypeError, match="language must be str"):
        clean_llm_response("print('hello')", language=123)


def test_language_bytes_should_raise_type_error():
    """BUG: language=b'python' (bytes) is truthy, so `not language`
    is False and it silently passes through. bytes is not str.
    """
    with pytest.raises(TypeError, match="language must be str"):
        clean_llm_response("print('hello')", language=b"python")


def test_language_list_should_raise_type_error():
    """BUG: language=['python'] is truthy and passes the guard.
    A list is not a valid language identifier.
    """
    with pytest.raises(TypeError, match="language must be str"):
        clean_llm_response("print('hello')", language=["python"])


# ------------------------------------------------------------------
# BUG 2: whitespace-only language is not rejected
# ------------------------------------------------------------------

def test_language_whitespace_only_should_raise_value_error():
    """BUG: language='   ' (spaces/tabs) is a non-empty string so
    `not language` is False.  Business logic: a whitespace-only
    string is semantically 'empty' and should raise ValueError.
    """
    with pytest.raises(ValueError, match="language cannot be empty"):
        clean_llm_response("print('hello')", language="   ")


def test_language_single_space_should_raise_value_error():
    """Same bug as above, single-space variant."""
    with pytest.raises(ValueError, match="language cannot be empty"):
        clean_llm_response("print('hello')", language=" ")


# ------------------------------------------------------------------
# CORRECT behaviour: guards that DO work
# ------------------------------------------------------------------

def test_response_int_raises_type_error():
    """response=42 is not str → TypeError (documented & working)."""
    with pytest.raises(TypeError, match="response must be str"):
        clean_llm_response(42)


def test_response_none_raises_type_error():
    """response=None is not str → TypeError (documented & working)."""
    with pytest.raises(TypeError, match="response must be str"):
        clean_llm_response(None)


def test_response_list_raises_type_error():
    """response=['a'] is not str → TypeError."""
    with pytest.raises(TypeError, match="response must be str"):
        clean_llm_response(["a"])


def test_language_empty_string_raises_value_error():
    """language='' is falsy → ValueError (documented & working)."""
    with pytest.raises(ValueError, match="language cannot be empty"):
        clean_llm_response("print('hello')", language="")


def test_language_none_raises_value_error():
    """language=None is falsy → ValueError (documented & working)."""
    with pytest.raises(ValueError, match="language cannot be empty"):
        clean_llm_response("print('hello')", language=None)


# ------------------------------------------------------------------
# BUG 3 / boundary: empty response
# ------------------------------------------------------------------

def test_response_empty_string_returns_empty_or_raises():
    """response='' passes isinstance and the language guard.
    Business expectation: either return '' (idempotent no-op) or
    raise ValueError('response is empty').  Currently the value is
    forwarded to _cleaner.clean which may crash or return garbage.
    This test pins the contract: empty in → empty out.
    """
    result = clean_llm_response("")
    assert result == ""


def test_response_whitespace_only_returns_empty_or_raises():
    """response='   \\n  ' contains no code.  Business expectation:
    return '' or raise ValueError.  Must NOT return the raw
    whitespace string.
    """
    result = clean_llm_response("   \n  ")
    assert result in ("", None) or not result.strip()


# ------------------------------------------------------------------
# Normal / happy-path tests (confirm core extraction works)
# ------------------------------------------------------------------

def test_response_with_python_code_block():
    """A standard LLM response wrapping code in a ```python block
    should have the code extracted."""
    response = (
        "Here is the code you requested:\n"
        "```python\n"
        "def add(a, b):\n"
        "    return a + b\n"
        "```\n"
        "I hope that helps!"
    )
    result = clean_llm_response(response, language="python")
    assert "def add(a, b):" in result
    assert "return a + b" in result
    # The surrounding prose must be stripped
    assert "Here is the code" not in result
    assert "I hope that helps" not in result


def test_response_with_plain_code_no_fences():
    """If the LLM returns raw code without markdown fences, the
    function should still return it (or at least not crash)."""
    code = "x = 1\ny = 2\nprint(x + y)"
    result = clean_llm_response(code, language="python")
    assert "x = 1" in result
    assert "print(x + y)" in result


def test_response_multiple_code_blocks_returns_relevant():
    """When multiple fenced blocks exist, the one matching the
    requested language should be preferred."""
    response = (
        "```javascript\n"
        "console.log('hi');\n"
        "```\n"
        "```python\n"
        "print('hi')\n"
        "```\n"
    )
    result = clean_llm_response(response, language="python")
    assert "print('hi')" in result
    assert "console.log" not in result


def test_default_language_is_python():
    """Omitting language should default to 'python'."""
    code = "```python\nfoo = 42\n```\n"
    result = clean_llm_response(code)
    assert "foo = 42" in result


# ------------------------------------------------------------------
# Additional edge / type-confusion paths
# ------------------------------------------------------------------

def test_response_bool_raises_type_error():
    """bool is not a str subclass in the semantic sense here;
    isinstance(True, str) is False, so TypeError is correct."""
    with pytest.raises(TypeError, match="response must be str"):
        clean_llm_response(True)


def test_response_float_raises_type_error():
    with pytest.raises(TypeError, match="response must be str"):
        clean_llm_response(3.14)


def test_response_dict_raises_type_error():
    with pytest.raises(TypeError, match="response must be str"):
        clean_llm_response({"key": "value"})


def test_language_zero_raises_value_error():
    """language=0 is falsy → `not 0` is True → ValueError.
    This is an unintended side-effect of the truthiness check,
    but it happens to produce the right *exception type* for a
    wrong input.  Pin the behaviour.
    """
    with pytest.raises(ValueError, match="language cannot be empty"):
        clean_llm_response("print(1)", language=0)


def test_language_false_raises_value_error():
    """language=False is falsy → ValueError via the same path."""
    with pytest.raises(ValueError, match="language cannot be empty"):
        clean_llm_response("print(1)", language=False)