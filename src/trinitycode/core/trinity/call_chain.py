# -*- coding: utf-8 -*-
"""调用链解析（--chain 入口的数据源）。

链路级审查的价值：组合行为不可分解——F 的测试过、G 的测试过，
F 调 G 的交互仍可能坏（参数契约/返回值假设/异常传播）。
--chain 把入口函数的直接下游（它调用的项目内函数）解析出来，
注入 F 的审计上下文——LLM 看得见调用关系，写得出交互测试。

v1 范围：直接下游一层（depth 1）——深传递闭包会爆炸，
且"我改了 F，下游谁受影响"的直觉场景一层已覆盖。
"""

from __future__ import annotations

import ast
import re
from pathlib import Path
from typing import Any

from trinitycode.core.trinity.audit_scope import collect_files

# 链长度上限——注入上下文的体量护栏（再长 prompt 撑爆）
MAX_CALLEES = 10


def _index_project_functions(project_path: Path) -> dict[str, list[tuple[str, str]]]:
    """项目函数索引：{函数名: [(相对路径, 源码), ...]}。

    跨文件同名不罕见（不同模块的同名工具函数）——保留全部候选，
    解析时优先同文件。
    """
    index: dict[str, list[tuple[str, str]]] = {}
    for p in collect_files(project_path, None, None):
        try:
            rel = "/".join(p.relative_to(project_path).parts)
        except ValueError:
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        try:
            tree = ast.parse(text)
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                src = ast.get_source_segment(text, node) or ""
                index.setdefault(node.name, []).append((rel, src))
    return index


def _entry_source(project_path: Path, entry_rel: str, entry_name: str) -> str | None:
    """入口函数源码（AST 精确提取——与 dispatcher 同款语义）。"""
    p = project_path / entry_rel
    try:
        text = p.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return None
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return None
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == entry_name:
            return ast.get_source_segment(text, node) or ""
    return None


def _callees_from_python(entry_source: str) -> list[str]:
    """入口函数体里的调用名（AST——只看直接子级，不进嵌套 def）。

    - func() → Name 调用
    - self.method() → Attribute(self, method) → 类方法
    - obj.method() → Attribute 调用 → 尽力按方法名匹配
    """
    names: list[str] = []
    try:
        tree = ast.parse(entry_source)
    except SyntaxError:
        return names
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue  # 入口函数本身（walk 顶层即它）
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if isinstance(func, ast.Name):
            names.append(func.id)
        elif isinstance(func, ast.Attribute):
            names.append(func.attr)  # self.method / obj.method 都取方法名
    return names


def _callees_from_regex(entry_source: str) -> list[str]:
    """非 Python 的尽力解析：`name(` 调用名（噪声大——只与项目索引求交）。"""
    return re.findall(r"\b([A-Za-z_]\w*)\s*\(", entry_source)


def resolve_call_chain(
    project_path: str | Path,
    entry_rel: str,
    entry_name: str,
    language: str = "python",
) -> dict[str, Any]:
    """入口函数 → 直接下游链。

    Returns:
        {entry: {...}, callees: [{name, file, source}], unresolved: [...]}
        - callees：项目内解析成功的下游（同文件优先）
        - unresolved：调用名里没匹配上项目函数的（stdlib/三方库/动态调用——如实列出）
    """
    root = Path(project_path)
    index = _index_project_functions(root)
    entry_source = _entry_source(root, entry_rel, entry_name)
    if entry_source is None:
        return {"entry": None, "callees": [], "unresolved": [], "error": "入口函数未找到"}

    raw_names = (
        _callees_from_python(entry_source) if language == "python"
        else _callees_from_regex(entry_source)
    )
    # 去重保序；排除入口自身（自递归 depth 1 天然截断）
    seen: set[str] = set()
    ordered: list[str] = []
    for n in raw_names:
        if n not in seen:
            seen.add(n)
            ordered.append(n)
    ordered = [n for n in ordered if n != entry_name]

    callees: list[dict[str, str]] = []
    unresolved: list[str] = []
    entry_file = root / entry_rel
    for name in ordered[:MAX_CALLEES]:
        cands = index.get(name) or []
        if not cands:
            unresolved.append(name)
            continue
        # 同文件优先
        same = [c for c in cands if (root / c[0]) == entry_file]
        rel, src = (same or cands)[0]
        callees.append({"name": name, "file": rel, "source": src})

    return {
        "entry": {"name": entry_name, "file": entry_rel},
        "callees": callees,
        "unresolved": unresolved,
    }
