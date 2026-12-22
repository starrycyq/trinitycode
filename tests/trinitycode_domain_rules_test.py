import ast
import textwrap

import pytest

from trinitycode.domain.rules import ComplexityCalculator


def _cc(source: str) -> int:
    """真实调用源码 calculate_cognitive_complexity（不再复制嵌套函数——复制体修不到源码）。"""
    tree = ast.parse(textwrap.dedent(source))
    return ComplexityCalculator.calculate_cognitive_complexity(tree)


# 缺陷1：elif 在 AST 中是 orelse 里的嵌套 If，被额外加了 nesting 惩罚；
# 认知复杂度规定 elif 只 +1（不带嵌套），if+elif 应为 2。
def test__visit_elif_chain_should_not_add_nesting_penalty():
    src = """
    def f(a, b):
        if a:
            x = 1
        elif b:
            x = 2
    """
    assert _cc(src) == 2


# 缺陷2：else 分支完全未计分（orelse 里的语句被当作普通子节点遍历）；
# if(+1) + else(+1) 应为 2。
def test__visit_else_branch_should_count_one():
    src = """
    def f(a):
        if a:
            x = 1
        else:
            x = 2
    """
    assert _cc(src) == 2


# 缺陷3：ExceptHandler 递归时 depth 未 +1，导致 except 内部的控制结构丢失嵌套惩罚；
# except(+1) + 内部 if(+1+nesting1=2) 应为 3。
def test__visit_except_handler_should_increase_nesting_depth():
    src = """
    def f(a):
        try:
            pass
        except ValueError:
            if a:
                pass
    """
    assert _cc(src) == 3


# 缺陷4：BoolOp 计 len(values)-1 不带深度——嵌套布尔运算低计。
# if(+1) + and×2×(1+depth=2) = 5。
def test__visit_boolop_ignores_depth():
    assert _cc("if a and b and c:\n    pass") == 5


# 缺陷5：ast.IfExp（三元）完全未计分，应为 +1。
def test__visit_ifexp_not_counted():
    assert _cc("x = a if b else c") == 1


# 缺陷6：推导式的 if 过滤是表达式不是 ast.If，完全未计分，应为 +1。
def test__visit_comprehension_if_not_counted():
    assert _cc("[x for x in y if x > 0]") == 1
