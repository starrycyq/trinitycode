# -*- coding: utf-8 -*-
"""测试运行策略（第四张映射表）——需求 → 跑什么测试。

审计策略（审什么）→ 执行策略（怎么审）→ 测试运行策略（审完跑什么测）。
需求不同，跑的测试集合不同：
- full：全套件——项目级覆盖率基线/delta（audit 全量推进、status 基线）
- scoped：只跑「被审文件的产物 + 套件里 import 被审模块的测试」——
  scoped 审计（--file/--function 点名）后的 delta，快一个数量级
- products：只跑产物——verify 的红绿验证（形式化）
- smoke：子集冒烟——大项目快速反馈档

精度边界（诚实标注）：scoped 的套件侧靠 import 分析——跨文件组合测试
（测 A 但 import B）会部分漏。scoped 测的是「被审文件的近似覆盖」，
对 delta 用途（我的审计让 X 覆盖涨了吗）够准；项目级总覆盖率必须 full。
"""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Any

from trinitycode.core.trinity.local_executors import _unique_test_name

# 策略注册表（新增需求 = 加一行）
TEST_RUN_STRATEGIES: dict[str, str] = {
    "full": "全套件——项目级覆盖率基线/delta",
    "scoped": "被审文件的产物 + 相关套件测试——scoped 审计 delta",
    "products": "只跑产物——verify 红绿验证",
    "smoke": "子集冒烟——大项目快速反馈",
}


def select_tests_for_scope(
    project_path: Path,
    audited_files: list[str],
) -> list[Path]:
    """scoped 策略——被审文件集合 → 应跑的测试文件列表。

    集合 = 被审文件的产物测试（审计增量）+ 套件里 import 被审模块的测试
    （套件对这些文件的既有覆盖——审计不改源码时这部分不变，但 delta
    需要重跑才能归因）。
    """
    tests_dir = project_path / "tests"
    if not tests_dir.exists():
        return []

    audited_norm = {f.replace("\\", "/") for f in audited_files}
    # 被审文件的产物路径（引擎落盘同一命名规则——精确匹配，不靠 stem 前缀猜）
    product_paths = {
        (project_path / "tests" / _unique_test_name(
            str(project_path / f), str(project_path), "_test.py",
        )) for f in audited_norm
    }
    # 被审模块的 import 前缀（src/trinitycode/core/security.py →
    # "trinitycode.core.security"——模块级精确匹配；包级前缀太粗会匹配包内
    # 所有模块，不做）
    module_prefixes: set[str] = set()
    for f in audited_norm:
        parts = f.split("/")
        if len(parts) >= 2:
            mod = ".".join(parts[1:]).removesuffix(".py")
            module_prefixes.add(mod)

    selected: list[Path] = []
    seen: set[Path] = set()
    for p in sorted(tests_dir.glob("*.py")):
        # 产物测试（审计增量）——精确产物路径匹配（产物名不以 test_ 开头，
        # 不能被下面的套件前缀守卫挡住）
        if p in product_paths and p not in seen:
            selected.append(p)
            seen.add(p)
            continue
        if not p.name.startswith("test_"):
            continue  # 套件测试才做 import 分析
        # 套件测试——import 了被审模块的
        try:
            tree = ast.parse(p.read_text(encoding="utf-8", errors="ignore"))
        except (SyntaxError, OSError):
            continue
        imports_audited = False
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                if any(node.module == pref or node.module.startswith(pref + ".")
                       for pref in module_prefixes):
                    imports_audited = True
                    break
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if any(alias.name == pref or alias.name.startswith(pref + ".")
                           for pref in module_prefixes):
                        imports_audited = True
                        break
                if imports_audited:
                    break
        if imports_audited and p not in seen:
            selected.append(p)
            seen.add(p)
    return selected


def product_files(project_path: Path, audited_files: list[str]) -> list[Path]:
    """products 策略——被审文件 → 产物测试文件（verify 用）。"""
    out: list[Path] = []
    for f in audited_files:
        src = project_path / f
        if not src.exists():
            continue
        out.append(project_path / "tests" / _unique_test_name(
            str(src), str(project_path), "_test.py",
        ))
    return [p for p in out if p.exists()]
