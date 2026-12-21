import ast
import textwrap

import pytest


def _cognitive_complexity(source: str) -> int:
    """复制嵌套函数 _visit 的源码（语义原样，仅改名），通过闭包驱动。"""
    complexity = 0

    def _visit_copy(n: ast.AST, depth: int) -> None:
        nonlocal complexity
        for child in ast.iter_child_nodes(n):
            if isinstance(child, ast.If | ast.While | ast.For | ast.AsyncFor):
                complexity += 1 + depth
                _visit_copy(child, depth + 1)
            elif isinstance(child, ast.ExceptHandler):
                complexity += 1 + depth
                _visit_copy(child, depth)
            elif isinstance(child, ast.BoolOp):
                complexity += len(child.values) - 1
                _visit_copy(child, depth)
            else:
                _visit_copy(child, depth)

    tree = ast.parse(textwrap.dedent(source))
    _visit_copy(tree, 0)
    return complexity


# 缺陷1：elif 在 AST 中是 orelse 里的嵌套 If，被额外加了 nesting 惩罚；
# 认知复杂度规定 elif 只 +1（不带嵌套），if+elif 应为 2，当前算成 3。
def test__visit_elif_chain_should_not_add_nesting_penalty():
    src = """
    def f(a, b):
        if a:
            x = 1
        elif b:
            x = 2
    """
    assert _cognitive_complexity(src) == 2


# 缺陷2：else 分支完全未计分（orelse 里的语句被当作普通子节点遍历）；
# if(+1) + else(+1) 应为 2，当前只算 1。
def test__visit_else_branch_should_count_one():
    src = """
    def f(a):
        if a:
            x = 1
        else:
            x = 2
    """
    assert _cognitive_complexity(src) == 2


# 缺陷3：ExceptHandler 递归时 depth 未 +1，导致 except 内部的控制结构丢失嵌套惩罚；
# except(+1) + 内部 if(+1+nesting1=2) 应为 3，当前只算 2。
def test__visit_except_handler_should_increase_nesting_depth():
    src = """
    def f(a):
        try:
            pass
        except ValueError:
            if a:
                pass
    """
    assert _cognitive_complexity(src) == 3

# === _visit ===
import ast
import pytest


def _make_visit():
    complexity = 0

    def _visit(n, depth):
        nonlocal complexity
        for child in ast.iter_child_nodes(n):
            if isinstance(child, ast.If | ast.While | ast.For | ast.AsyncFor):
                complexity += 1 + depth
                _visit(child, depth + 1)
            elif isinstance(child, ast.ExceptHandler):
                complexity += 1 + depth
                _visit(child, depth)
            elif isinstance(child, ast.BoolOp):
                complexity += len(child.values) - 1
                _visit(child, depth)
            else:
                _visit(child, depth)

    def get_complexity():
        return complexity

    return _visit, get_complexity


def _calc(code):
    visit, get_complexity = _make_visit()
    tree = ast.parse(code)
    visit(tree, 0)
    return get_complexity()


def _calc_complexity(code):
    return _calc(code)


def test__visit_boolop_ignores_depth():
    # Bug: BoolOp adds len(values)-1 without depth, so nested boolean
    # operators are undercounted. Expected: 1 for if + 2 operators * (1+depth=2) = 5.
    code = "if a and b and c:\n    pass"
    result = _calc_complexity(code)
    assert result == 5


def test__visit_ifexp_not_counted():
    # Bug: ast.IfExp (ternary) is not handled, so it adds 0 instead of 1.
    code = "x = a if b else c"
    result = _calc_complexity(code)
    assert result == 1


def test__visit_comprehension_if_not_counted():
    # Bug: comprehension if filters are expressions, not ast.If, so they add 0.
    code = "[x for x in y if x > 0]"
    result = _calc_complexity(code)
    assert result == 1
