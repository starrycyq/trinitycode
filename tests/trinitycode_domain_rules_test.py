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

# === ComplexityCalculator.def calculate_comment_ratio(source_code: str) -> float ===
import pytest
from trinitycode.domain.rules import ComplexityCalculator

def test_calculate_comment_ratio_pure_comments_returns_zero():
    # Defect: denominator is total_lines (includes comments), so pure-comment
    # code returns 1.0 instead of 0.0 (no code lines to compare against)
    result = ComplexityCalculator.calculate_comment_ratio("# comment1\n# comment2")
    assert result == 0.0

def test_calculate_comment_ratio_mixed_code_and_comments():
    # Defect: denominator is total_lines (includes comments), so the ratio
    # underestimates comment-to-code ratio. Should be comment/code, not comment/total.
    code = "x = 1\n# a comment\ny = 2\n"
    result = ComplexityCalculator.calculate_comment_ratio(code)
    # 1 comment, 2 code lines → correct ratio = 0.5
    assert result == pytest.approx(0.5)

def test_calculate_comment_ratio_non_string_raises_typeerror():
    with pytest.raises(TypeError) as exc_info:
        ComplexityCalculator.calculate_comment_ratio(None)
    assert "str" in str(exc_info.value)

# === ComplexityCalculator.def calculate_parameter_count(node: ast.AST) -> int ===
import ast
import pytest
from trinitycode.domain.rules import ComplexityCalculator


def test_ComplexityCalculator_calculate_parameter_count_multiple_functions():
    # Bug: early return in walk loop means only first FunctionDef counted
    tree = ast.parse("def f(a, b):\n    pass\ndef g(x, y, z):\n    pass")
    assert ComplexityCalculator.calculate_parameter_count(tree) == 5


def test_ComplexityCalculator_calculate_parameter_count_vararg_kwarg():
    # Bug: *args/**kwargs stored in vararg/kwarg, not args.args, so never counted
    tree = ast.parse("def f(*args, **kwargs):\n    pass")
    assert ComplexityCalculator.calculate_parameter_count(tree) == 2


def test_ComplexityCalculator_calculate_parameter_count_posonly_kwonly():
    # Bug: posonlyargs and kwonlyargs are separate from args.args
    tree = ast.parse("def f(a, /, b, *, c):\n    pass")
    assert ComplexityCalculator.calculate_parameter_count(tree) == 3

# === ComplexityCalculator.def analyze_control_flow(node: ast.AST) -> float ===
import ast
import pytest
from trinitycode.domain.rules import ComplexityCalculator


def _parse(source: str) -> ast.AST:
    return ast.parse(source)


def test_analyze_control_flow_try_except_single_handler_no_double_count():
    # Bug: ExceptHandler counted separately AND Try counts len(handlers) → double counting
    # Expected: 1.0 (one control flow point: the except handler)
    node = _parse("try:\n    pass\nexcept ValueError:\n    pass")
    result = ComplexityCalculator.analyze_control_flow(node)
    assert result == 1.0


def test_analyze_control_flow_simple_if_sanity():
    # Sanity: single if = 1 control flow point
    node = _parse("if x:\n    pass")
    result = ComplexityCalculator.analyze_control_flow(node)
    assert result == 1.0
