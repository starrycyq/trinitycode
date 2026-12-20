"""基础单元——信息提取（确定性，无 LLM 参与）。"""

from __future__ import annotations

import ast
from pathlib import Path

from trinitycode.core.trinity.test_dispatcher import FileInfo


def extract_docstring(code: str, node_name: str) -> str:
    """从源码提取指定函数/类的 docstring。"""
    try:
        tree = ast.parse(code)
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.name == node_name:
                return ast.get_docstring(node) or ""
    except SyntaxError:
        pass
    return ""


def extract_imports(code: str) -> list[str]:
    """提取源文件的 import 语句列表（用于 patch 目标检查）。"""
    imports: list[str] = []
    try:
        tree = ast.parse(code)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imports.append(f"import {alias.name}" + (f" as {alias.asname}" if alias.asname else ""))
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = ", ".join(a.name + (f" as {a.asname}" if a.asname else "") for a in node.names)
                imports.append(f"from {node.module} import {names}")
    except SyntaxError:
        pass
    return imports


def importable_names_from_code(code: str) -> list[str]:
    """可从源模块导入的名字（顶层类/函数/常量）。"""
    names: list[str] = []
    try:
        tree = ast.parse(code)
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                names.append(node.name)
            elif isinstance(node, ast.Assign):
                for t in node.targets:
                    if isinstance(t, ast.Name):
                        names.append(t.id)
    except SyntaxError:
        pass
    return names


def is_nested_function(code: str, name: str) -> bool:
    """判断函数是否是嵌套函数（定义在其他函数内部）。"""
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return False
    top = {
        n.name for n in tree.body
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    if name in top:
        return False
    return any(
        isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == name
        for n in ast.walk(tree)
    )


def scan_existing_tests(project_root: str) -> list[str]:
    """扫描项目已有测试文件——避免重复生成。"""
    tests_dir = Path(project_root) / "tests"
    existing = []
    if tests_dir.is_dir():
        for p in sorted(tests_dir.glob("*_test.py")):
            existing.append(p.name)
    return existing


def infer_module_path(file_path: str) -> tuple[str, str]:
    """从文件路径推断模块路径和项目根目录。

    src/ 布局：src/pkg/sub/mod.py → pkg.sub.mod，项目根 = src 的父目录。
    扁平布局：proj/myproj/mod.py（pyproject 在 proj）→ myproj.mod——
    只取文件名会生成 `from mod import X`，被测模块内部的包内导入必然失败。
    """
    fp = Path(file_path)
    parts = fp.parts
    module_path = ""
    project_root = str(fp.parent)
    for i, p in enumerate(parts):
        if p == "src" and i + 1 < len(parts):
            module_path = ".".join(parts[i + 1:])[:-3]
            break
    for parent in [fp.parent, *fp.parents]:
        if (parent / "pyproject.toml").exists():
            project_root = str(parent)
            break
    if not module_path:
        # 无 src/ 布局：相对项目根推导完整点分路径
        try:
            rel = fp.resolve().relative_to(Path(project_root).resolve())
            module_path = ".".join(rel.parts)[:-3]
        except ValueError:
            module_path = fp.stem
    return module_path, project_root


def extract_classes(code: str, info: FileInfo) -> list[dict]:
    """提取每个类的完整源码、基类、方法签名、docstring。

    Python 用 AST 拿完整源码；其他语言回退到 scan_file 的类信息（只有名字和方法名）。
    """
    classes: list[dict] = []
    if info.language == "python":
        try:
            tree = ast.parse(code)
        except SyntaxError:
            return classes
        for node in tree.body:
            if not isinstance(node, ast.ClassDef):
                continue
            methods = [
                f"def {m.name}({ast.unparse(m.args)})"
                for m in node.body
                if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef))
            ]
            classes.append({
                "name": node.name,
                "bases": ", ".join(ast.unparse(b) for b in node.bases),
                "methods": methods,
                "source": ast.get_source_segment(code, node) or "",
                "docstring": ast.get_docstring(node) or "",
            })
        return classes

    # 非 Python：用 scan_file 的类信息，源码给整文件（过大则截断）
    whole = code if len(code) <= 20000 else code[:20000] + "\n# ...（已截断）"
    for c in info.classes:
        classes.append({
            "name": c.get("name", ""),
            "bases": "",
            "methods": [f"def {m}(...)" for m in c.get("methods", [])],
            "source": whole,
            "docstring": "",
        })
    return classes


NESTED_FUNCTION_NOTE = (
    "## 嵌套函数说明\n"
    "该函数定义在另一个函数内部（嵌套函数），不能直接 from 模块 import。\n"
    "测试写法：把函数源码原样复制进测试文件（语义必须一致，只改函数名避免冲突），\n"
    "断言按业务逻辑算；或通过调用父函数间接覆盖该逻辑。\n\n"
)