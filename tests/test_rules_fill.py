# -*- coding: utf-8 -*-
"""rules.py 手写单测——补审计没覆盖到的数学函数分支。

纯确定性逻辑（圈复杂度/认知复杂度/Halstead/可维护性指数/优先级）——
手写比 LLM 审计更准更快。覆盖各函数的边界分支。
"""

from __future__ import annotations

import ast

import pytest

from trinitycode.domain.models import CodeSegment, ComplexityMetrics, Priority
from trinitycode.domain.rules import (
    ComplexityCalculator,
    PriorityCalculator,
)


def _seg(src: str) -> CodeSegment:
    """源码 → CodeSegment（node 是 AST，cyclomatic 由调用方算好传入）。"""
    tree = ast.parse(src)
    func = next(n for n in ast.walk(tree)
                if isinstance(n, ast.FunctionDef))
    # cyclomatic 用 ComplexityCalculator 算好传入（calculate_all_metrics 直接用
    # segment.cyclomatic_complexity——不重算）
    cyclo = ComplexityCalculator().calculate_cyclomatic_complexity(func)
    return CodeSegment(
        file="test.py", name=func.name, start_line=1, end_line=10,
        node=func, source_code=src,
        cyclomatic_complexity=cyclo,
    )


# ============================================================================
# 圈复杂度
# ============================================================================

def test_cyclomatic_simple_function():
    """简单函数——复杂度 1（无决策点）。"""
    calc = ComplexityCalculator()
    seg = _seg("def f():\n    return 1\n")
    assert calc.calculate_cyclomatic_complexity(seg.node) == 1


def test_cyclomatic_if_elif_else():
    """if/elif/else——每个分支 +1。"""
    calc = ComplexityCalculator()
    seg = _seg("def f(x):\n    if x:\n        return 1\n    elif x > 1:\n        return 2\n    else:\n        return 3\n")
    assert calc.calculate_cyclomatic_complexity(seg.node) == 3  # if + elif + else 分支


def test_cyclomatic_loops():
    """for/while——各 +1。"""
    calc = ComplexityCalculator()
    seg = _seg("def f():\n    for i in range(10):\n        pass\n    while True:\n        break\n")
    assert calc.calculate_cyclomatic_complexity(seg.node) == 3  # 1 + for + while


def test_cyclomatic_try_except():
    """try/except——每个 handler +1。"""
    calc = ComplexityCalculator()
    seg = _seg("def f():\n    try:\n        pass\n    except ValueError:\n        pass\n    except KeyError:\n        pass\n")
    assert calc.calculate_cyclomatic_complexity(seg.node) == 3  # 1 + 2 handlers


def test_cyclomatic_boolop_and():
    """and/or——len(values)-1 决策点。"""
    calc = ComplexityCalculator()
    seg = _seg("def f(a, b, c):\n    if a and b and c:\n        return 1\n")
    assert calc.calculate_cyclomatic_complexity(seg.node) == 4  # 1 + if + (3 values -1)


# ============================================================================
# 认知复杂度（嵌套惩罚）
# ============================================================================

def test_cognitive_simple():
    """无嵌套——认知复杂度 = 决策点数。"""
    calc = ComplexityCalculator()
    seg = _seg("def f(x):\n    if x:\n        return 1\n")
    assert calc.calculate_cognitive_complexity(seg.node) == 1


def test_cognitive_nested_penalty():
    """嵌套 if——深度惩罚（1 + depth）。"""
    calc = ComplexityCalculator()
    seg = _seg("def f(x, y):\n    if x:\n        if y:\n            return 1\n")
    # 外层 if（depth 0 → +1）+ 内层 if（depth 1 → +2）= 3
    assert calc.calculate_cognitive_complexity(seg.node) == 3


def test_cognitive_elif_no_penalty():
    """elif 链——不加深（只 +1 无嵌套惩罚）。"""
    calc = ComplexityCalculator()
    seg = _seg("def f(x):\n    if x:\n        return 1\n    elif x > 1:\n        return 2\n")
    # if（+1）+ elif（+1，无惩罚）= 2
    assert calc.calculate_cognitive_complexity(seg.node) == 2


def test_cognitive_comprehension_if():
    """推导式里的 if——+1 + depth。"""
    calc = ComplexityCalculator()
    seg = _seg("def f():\n    return [x for x in range(10) if x > 5]\n")
    assert calc.calculate_cognitive_complexity(seg.node) == 1


# ============================================================================
# Halstead 指标
# ============================================================================

def test_halstead_arithmetic():
    """算术运算——operator/operand 计数 → volume/difficulty/effort。"""
    calc = ComplexityCalculator()
    seg = _seg("def f(a, b):\n    return a + b * 2\n")
    volume, difficulty, effort = calc.calculate_halstead_metrics(seg.node)
    assert volume > 0
    assert difficulty > 0
    assert effort > 0
    assert effort == pytest.approx(difficulty * volume)


def test_halstead_no_operators():
    """无运算符——volume=0（n1=0 分支）。"""
    calc = ComplexityCalculator()
    seg = _seg("def f():\n    return 1\n")
    volume, difficulty, effort = calc.calculate_halstead_metrics(seg.node)
    assert volume == 0.0
    assert difficulty == 0.0


# ============================================================================
# 可维护性指数
# ============================================================================

def test_maintainability_empty_source():
    """空源码——100（无可维护性问题）。"""
    calc = ComplexityCalculator()
    assert calc.calculate_maintainability_index(1, 0, 0.0) == 100.0


def test_maintainability_high_complexity_low():
    """高复杂度低可维护性——< 50。"""
    calc = ComplexityCalculator()
    mi = calc.calculate_maintainability_index(50, 100, 500.0)
    assert mi < 50


def test_maintainability_with_comments():
    """注释提升可维护性——comment_ratio 越高 MI 越高。"""
    calc = ComplexityCalculator()
    mi_no_comments = calc.calculate_maintainability_index(10, 50, 100.0, 0.0)
    mi_with_comments = calc.calculate_maintainability_index(10, 50, 100.0, 0.5)
    assert mi_with_comments > mi_no_comments


# ============================================================================
# 行数 / 注释比 / 参数
# ============================================================================

def test_lines_of_code_skips_comments():
    """LOC——跳过空行和注释行（def 行也算代码行）。"""
    calc = ComplexityCalculator()
    src = "def f():\n    return 1  # 注释\n    # 纯注释\n\n    x = 2\n"
    assert calc.calculate_lines_of_code(src) == 3  # def + return + x


def test_lines_of_code_empty():
    """空源码——0。"""
    calc = ComplexityCalculator()
    assert calc.calculate_lines_of_code("") == 0


def test_comment_ratio_pure_comments():
    """纯注释——0.0（无代码可比）。"""
    calc = ComplexityCalculator()
    assert calc.calculate_comment_ratio("# only comment\n") == 0.0


def test_comment_ratio_mixed():
    """混合——注释/代码比。"""
    calc = ComplexityCalculator()
    src = "x = 1\n# comment\ny = 2\n"
    assert calc.calculate_comment_ratio(src) == 0.5  # 1 注释 / 2 代码


def test_parameter_count_skips_self():
    """方法参数——self 不计。"""
    calc = ComplexityCalculator()
    seg = _seg("class C:\n    def m(self, a, b):\n        pass\n")
    # 找方法节点
    cls = next(n for n in ast.walk(ast.parse("class C:\n    def m(self, a, b):\n        pass\n"))
                if isinstance(n, ast.ClassDef))
    method = next(n for n in ast.walk(cls) if isinstance(n, ast.FunctionDef))
    assert calc.calculate_parameter_count(method) == 2  # self 不计


def test_parameter_count_varargs():
    """*args/**kwargs——计。"""
    calc = ComplexityCalculator()
    seg = _seg("def f(a, *args, **kwargs):\n    pass\n")
    assert calc.calculate_parameter_count(seg.node) == 3  # a + args + kwargs


# ============================================================================
# 优先级
# ============================================================================

def test_priority_high():
    """combined_score >= 15——HIGH（cyclomatic*1.5 + cognitive*0.8 主导）。"""
    calc = PriorityCalculator()
    metrics = ComplexityMetrics(cyclomatic=5, cognitive=10)  # 7.5 + 8 = 15.5
    assert calc.determine_priority(metrics) == Priority.HIGH


def test_priority_medium():
    """8 <= score < 15——MEDIUM（MI=100 不虚高 combined）。"""
    calc = PriorityCalculator()
    metrics = ComplexityMetrics(cyclomatic=4, cognitive=5, maintainability_index=100.0)  # 6+4=10
    assert calc.determine_priority(metrics) == Priority.MEDIUM


def test_priority_low():
    """score < 8——LOW（MI=100）。"""
    calc = PriorityCalculator()
    metrics = ComplexityMetrics(cyclomatic=1, cognitive=1, maintainability_index=100.0)  # 2.3
    assert calc.determine_priority(metrics) == Priority.LOW


def test_recommend_test_types_high_complexity():
    """高复杂度——path_coverage + unit 推荐。"""
    calc = PriorityCalculator()
    metrics = ComplexityMetrics(cyclomatic=5, cognitive=8, halstead_difficulty=15.0,
                               maintainability_index=40.0)
    recs = calc.recommend_test_types(metrics)
    assert "path_coverage" in recs
    assert "unit_tests" in recs
    assert "integration_tests" in recs  # difficulty >= 10
    assert "functionality" in recs  # 总是


def test_recommend_test_types_low_complexity():
    """低复杂度——只 functionality（maintainability >= 50 不触发 refactoring）。"""
    calc = PriorityCalculator()
    metrics = ComplexityMetrics(cyclomatic=1, cognitive=1, maintainability_index=80.0)
    recs = calc.recommend_test_types(metrics)
    assert recs == ["functionality"]


# ============================================================================
# calculate_all_metrics（集成）
# ============================================================================

def test_calculate_all_metrics():
    """完整度量——所有指标算出来。"""
    calc = ComplexityCalculator()
    seg = _seg("def f(a, b):\n    if a and b:\n        return a + b\n")
    metrics = calc.calculate_all_metrics(seg)
    assert metrics.cyclomatic >= 2  # if + boolop
    assert metrics.cognitive >= 1
    assert metrics.halstead_volume > 0
    assert metrics.lines_of_code >= 3
    assert metrics.priority in (Priority.LOW, Priority.MEDIUM, Priority.HIGH)
