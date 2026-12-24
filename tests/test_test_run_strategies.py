# -*- coding: utf-8 -*-
"""测试运行策略（第四张映射表）——scoped 范围计算 + products 产物推导。

真实路径：真实项目文件 + 真实 AST import 分析。不 mock——测的是
策略选择的确定性逻辑（哪些测试该跑）。
"""

from __future__ import annotations

from pathlib import Path

import pytest


@pytest.fixture()
def scoped_project(tmp_path: Path) -> Path:
    """真实项目——src/trinitycode 包 + tests 套件（含产物）。"""
    pkg = tmp_path / "src" / "trinitycode"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "calc.py").write_text("def clamp(v, lo, hi):\n    return v\n", encoding="utf-8")
    (pkg / "extra.py").write_text("def dbl(x):\n    return x * 2\n", encoding="utf-8")
    tests = tmp_path / "tests"
    tests.mkdir()
    # 套件测试——测 calc（import trinitycode.calc）
    (tests / "test_calc_suite.py").write_text(
        "from trinitycode.calc import clamp\n\n"
        "def test_suite_calc():\n"
        "    assert clamp(1, 0, 2) == 1\n",
        encoding="utf-8",
    )
    # 套件测试——测 extra（import trinitycode.extra）
    (tests / "test_extra_suite.py").write_text(
        "from trinitycode.extra import dbl\n\n"
        "def test_suite_extra():\n"
        "    assert dbl(2) == 4\n",
        encoding="utf-8",
    )
    # 套件测试——测无关的（不 import 被审模块）
    (tests / "test_unrelated.py").write_text(
        "def test_unrelated():\n"
        "    assert True\n",
        encoding="utf-8",
    )
    # 产物（审计增量——calc 的产物，引擎命名规则 trinitycode_calc_test.py）
    (tests / "trinitycode_calc_test.py").write_text(
        "from trinitycode.calc import clamp\n\n"
        "def test_product_calc():\n"
        "    assert clamp(5, 0, 10) == 5\n",
        encoding="utf-8",
    )
    return tmp_path


def test_select_tests_for_scope_picks_products_and_relevant_suite(scoped_project):
    """scoped——被审 calc.py：它的产物 + import 它模块的套件测试。"""
    from trinitycode.core.trinity.test_run_strategies import select_tests_for_scope

    selected = select_tests_for_scope(scoped_project, ["src/trinitycode/calc.py"])
    names = {p.name for p in selected}
    # 产物（审计增量——引擎命名 trinitycode_calc_test.py）
    assert "trinitycode_calc_test.py" in names
    # 套件里测 calc 的（import trinitycode.calc）
    assert "test_calc_suite.py" in names
    # 无关的套件测试不选（测 extra / 测无关的不在范围）
    assert "test_extra_suite.py" not in names
    assert "test_unrelated.py" not in names


def test_select_tests_for_scope_multiple_files(scoped_project):
    """scoped——多个被审文件：两个的产物 + 各自的套件测试。"""
    from trinitycode.core.trinity.test_run_strategies import select_tests_for_scope

    selected = select_tests_for_scope(
        scoped_project, ["src/trinitycode/calc.py", "src/trinitycode/extra.py"]
    )
    names = {p.name for p in selected}
    assert "trinitycode_calc_test.py" in names  # calc 产物
    assert "test_calc_suite.py" in names  # calc 套件
    assert "test_extra_suite.py" in names  # extra 套件
    assert "test_unrelated.py" not in names


def test_select_tests_for_scope_no_tests(scoped_project):
    """scoped——没有任何相关测试——空列表（如实返回，不崩）。"""
    from trinitycode.core.trinity.test_run_strategies import select_tests_for_scope

    selected = select_tests_for_scope(scoped_project, ["src/trinitycode/nonexistent.py"])
    assert selected == []


def test_product_files_derives_product_paths(scoped_project):
    """products——被审文件 → 产物路径（verify 用）。"""
    from trinitycode.core.trinity.test_run_strategies import product_files

    paths = product_files(scoped_project, ["src/trinitycode/calc.py"])
    assert len(paths) == 1
    assert paths[0].name == "trinitycode_calc_test.py"  # 引擎命名规则


def test_product_files_missing_source_skipped(scoped_project):
    """products——源文件不存在——跳过（如实返回空）。"""
    from trinitycode.core.trinity.test_run_strategies import product_files

    assert product_files(scoped_project, ["src/trinitycode/nope.py"]) == []


def test_strategy_registry_lists_all():
    """策略注册表——四种策略都在（新增需求 = 加一行）。"""
    from trinitycode.core.trinity.test_run_strategies import TEST_RUN_STRATEGIES

    assert set(TEST_RUN_STRATEGIES.keys()) == {"full", "scoped", "products", "smoke"}
