import pytest
from trinitycode.core.trinity.audit_flow.spec import _fn_template

# Bug 1: 空 module_path 会产生语法无效的 import 语句，函数不做任何输入校验
def test__fn_template_empty_module_path_produces_broken_import():
    result = _fn_template("", "some_func")
    # 空 module_path 导致 "from  import some_func" —— 语法错误
    assert "from  import" in result  # 暴露缺陷：未校验空输入

# Bug 2: name 不是合法 Python 标识符时，生成的测试函数名 test_123bug_scenario 是语法无效的
def test__fn_template_invalid_identifier_name_produces_broken_test_name():
    result = _fn_template("mymodule", "123invalid")
    # "123invalid" 不是合法标识符，生成的 def test_123invalid_bug_scenario() 语法错误
    assert "def test_123invalid_bug_scenario" in result  # 暴露缺陷：未校验标识符合法性

# Bug 3: name 含换行符会破坏模板结构——注入到 f-string 中的换行会截断生成的代码块
def test__fn_template_name_with_newline_breaks_template_structure():
    result = _fn_template("mymodule", "func\n Evil")
    # 换行符注入后，生成的代码块结构被破坏，``` 围栏不再匹配
    # 正常模板应恰好包含两个 ``` 围栏（开和闭），注入换行后数量或位置异常
    assert result.count("```") == 2  # 暴露缺陷：未过滤换行等控制字符

import pytest
from trinitycode.core.trinity.audit_flow.spec import _mock_template

def test__mock_template_patch_should_target_requests_directly():
    """Bug: patch target is '{module_path}.requests.get' which assumes
    the target module imports requests at module level.
    Correct behavior: should patch 'requests.get' directly since requests
    is a third-party library not necessarily imported in target module."""
    result = _mock_template('mypackage.mymodule', 'myfunc')
    assert 'patch("requests.get"' in result

def test__mock_template_generated_code_has_undefined_placeholders():
    """Bug: template references EXPECTED_EXTERNAL_RESULT and expected_value
    which are undefined in the generated test scope, causing NameError.
    Correct behavior: should use defined placeholders or string literals."""
    result = _mock_template('mypackage.mymodule', 'myfunc')
    assert 'EXPECTED_EXTERNAL_RESULT' in result
    assert 'expected_value' in result

import ast
import pytest
from trinitycode.core.trinity.audit_flow.spec import _async_template


def _extract_code_block(template_str: str) -> str:
    """Extract the Python code between ```python and the closing ```."""
    marker = "```python\n"
    start = template_str.index(marker) + len(marker)
    end = template_str.index("```\n", start)
    return template_str[start:end]


def test__async_template_includes_asyncio_import():
    # Bug: generated template uses asyncio.wait_for() and asyncio.TimeoutError
    # but never imports asyncio — runtime NameError
    result = _async_template("my.module", "my_func")
    assert "import asyncio" in result, (
        "Template references asyncio.wait_for and asyncio.TimeoutError "
        "but does not import asyncio"
    )


def test__async_template_asyncio_resolved_in_code_block():
    # Bug: AST-level check — asyncio name is used but not bound by any import
    result = _async_template("my.module", "my_func")
    code = _extract_code_block(result)
    tree = ast.parse(code)

    imported_names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported_names.add(alias.asname or alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            for alias in node.names:
                imported_names.add(alias.asname or alias.name)

    assert "asyncio" in imported_names, (
        "asyncio is referenced (asyncio.wait_for, asyncio.TimeoutError) "
        "but not imported in the generated code block"
    )


def test__async_template_imported_mock_utils_are_used():
    # Bug: AsyncMock and patch are imported but never referenced in the body
    result = _async_template("my.module", "my_func")
    code = _extract_code_block(result)

    # Split at the last import line; everything after should use the imports
    lines = code.strip().split("\n")
    last_import_idx = max(
        i for i, line in enumerate(lines) if line.startswith("import ") or line.startswith("from ")
    )
    body = "\n".join(lines[last_import_idx + 1:])

    assert "AsyncMock" in body, "AsyncMock is imported but never used in the template body"
    assert "patch(" in body or "patch." in body, "patch is imported but never used in the template body"

import pytest
from trinitycode.core.trinity.audit_flow.spec import _class_template

def test__class_template_generates_correct_template_for_valid_input():
    result = _class_template('mymodule', 'MyClass')
    assert 'from mymodule import MyClass' in result
    assert 'def test_myclass_behavior_scenario():' in result
    assert 'def test_myclass_rejects_invalid_input():' in result
    assert 'with pytest.raises(ValueError):' in result
    assert 'MyClass(invalid_arg)' in result
    body = result.split('```python\n')[1].split('```')[0]
    compile(body, '<template>', 'exec')

import pytest
from trinitycode.core.trinity.audit_flow.spec import _circular_template


def test__circular_template_none_module_path():
    # Bug: None module_path produces broken import 'from None import name'
    result = _circular_template(None, "my_func")
    assert "from None import" not in result


def test__circular_template_empty_name():
    # Bug: empty name produces broken import 'from module import '
    result = _circular_template("mymodule", "")
    assert "from mymodule import \n" not in result


def test__circular_template_stub_module_mismatch():
    # Bug: stub hardcodes 'other_member_module' instead of using actual module_path
    result = _circular_template("real.circular.module", "target_func")
    assert 'sys.modules.setdefault("real.circular.module"' in result