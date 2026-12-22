import ast

import pytest

from trinitycode.core.trinity.audit_flow.units.info import importable_names_from_code


def _names(code: str) -> list[str]:
    """真实调用公开 API——不再导入内部 _collect（不可导出）。"""
    return importable_names_from_code(code)


def test__collect_loop_variables_not_collected():
    # Bug: ast.For 和 ast.While 的 target/iter 没有被收集，导致循环变量名丢失
    code = """
def func():
    pass

for i in range(10):
    pass

while True:
    break
"""
    result = _names(code)
    # 业务逻辑：循环变量 i 也应该被收集
    assert "i" in result


def test__collect_conditional_variables_not_collected():
    # Bug: ast.If 的 test 表达式中的变量名没有被收集
    code = """
def func():
    pass

if x > 0:
    y = 1
"""
    result = _names(code)
    assert "x" in result or "y" in result  # 条件块内的定义也应被收集


def test__collect_try_exception_variable_not_collected():
    # Bug: ast.Try 的 handlers 中的变量名没有被收集
    code = """
def func():
    pass

try:
    z = 1
except ValueError:
    w = 2
"""
    result = _names(code)
    assert "z" in result or "w" in result


def test__collect_nested_tuple_in_assign():
    # Bug: 嵌套元组解包 a, (b, c) = 1, (2, 3) 中 b 和 c 没有被收集
    code = """
def func():
    pass

a, (b, c) = 1, (2, 3)
"""
    result = _names(code)
    assert "a" in result
    assert "b" in result
    assert "c" in result


def test__collect_class_methods_not_collected():
    # Bug: ast.ClassDef 内的方法名没有被收集
    code = """
class MyClass:
    def method(self):
        pass
"""
    result = _names(code)
    assert "MyClass" in result


def test__collect_with_context_manager_variable():
    # Bug: ast.With 的 context manager 变量名没有被收集
    code = """
def func():
    pass

with open("file") as f:
    data = f.read()
"""
    result = _names(code)
    assert "f" in result or "data" in result


def test__collect_empty_input():
    # 边界：空代码返回空列表
    result = _names("")
    assert result == []


def test__collect_non_string_input():
    # 边界：非字符串输入返回空列表（不崩溃）
    result = _names(None)
    assert result == []


def test__collect_syntax_error_returns_empty():
    # 边界：语法错误返回空列表（不崩溃）
    result = _names("def func(:\n    pass")
    assert result == []
