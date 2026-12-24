"""基础单元——信息提取（确定性，无 LLM 参与）。"""

from __future__ import annotations

import ast
import re
from pathlib import Path

from trinitycode.core.trinity.test_dispatcher import FileInfo


def extract_docstring(code: str, node_name: str) -> str:
    """从源码提取指定函数/类的 docstring（按源码顺序——嵌套同名优先）。"""
    if not isinstance(code, str):
        return ""
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return ""
    # 源码顺序遍历（DFS 前序——不是 ast.walk 的 BFS：BFS 会先撞顶层同名节点；
    # 也不是简单 FIFO 栈——嵌套子节点必须排在后续兄弟之前）
    stack = list(reversed(tree.body))
    while stack:
        node = stack.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if node.name == node_name:
                return ast.get_docstring(node) or ""
            stack.extend(reversed(node.body))
    return ""


def extract_imports(code: str) -> list[str]:
    """提取源文件的 import 语句列表（用于 patch 目标检查）。

    相对导入保留层级（from .foo import bar / from .. import baz）——
    丢层级会生成错误的 patch 目标。
    """
    imports: list[str] = []
    if not isinstance(code, str):
        return imports
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError):
        # ValueError：null 字节等无法解析的源码——返回空列表
        return imports
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imports.append(f"import {alias.name}" + (f" as {alias.asname}" if alias.asname else ""))
        elif isinstance(node, ast.ImportFrom):
            # 相对导入层级（node.level 个点）——from .foo import bar / from . import foo
            dots = "." * node.level
            module = node.module or ""
            names = ", ".join(a.name + (f" as {a.asname}" if a.asname else "") for a in node.names)
            if module:
                imports.append(f"from {dots}{module} import {names}")
            else:
                # from . import foo（只有层级没有模块名）
                imports.append(f"from {dots} import {names}")
    return imports


def importable_names_from_code(code: str) -> list[str]:
    """可从源模块导入的名字（模块级类/函数/常量）。

    覆盖：顶层赋值（含 AnnAssign 注解赋值 a: int = 5）、元组解包
    （a, b = 1, 2）、条件块内的定义（if True: def f()——模块级条件定义可导入）。
    """
    names: list[str] = []
    seen: set[str] = set()
    if not isinstance(code, str):
        return names
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError):
        return names

    def _collect_names(target):
        """递归提取赋值目标中的所有 Name——含嵌套元组 a, (b, c) = ..."""
        if isinstance(target, ast.Name):
            if target.id not in seen:
                seen.add(target.id)
                names.append(target.id)
        elif isinstance(target, (ast.Tuple, ast.List)):
            for el in target.elts:
                _collect_names(el)

    def _collect(stmts):
        for node in stmts:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                if node.name not in seen:
                    seen.add(node.name)
                    names.append(node.name)
            elif isinstance(node, ast.Assign):
                for t in node.targets:
                    _collect_names(t)
            elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                if node.target.id not in seen:
                    seen.add(node.target.id)
                    names.append(node.target.id)
            # for/while 循环变量也是模块级可导入名
            elif isinstance(node, (ast.For, ast.AsyncFor)):
                _collect_names(node.target)
                _collect(node.body)
                _collect(getattr(node, "orelse", []))
            # 模块级条件块内的定义也是模块级（条件导入）
            elif isinstance(node, (ast.If, ast.Try, ast.With, ast.While)):
                _collect(node.body)
                _collect(getattr(node, "orelse", []))
                if isinstance(node, ast.Try):
                    for h in node.handlers:
                        _collect(h.body)
                    _collect(node.finalbody)

    _collect(tree.body)
    return names


def is_nested_function(code: str, name: str) -> bool:
    """判断函数是否是嵌套函数（定义在其他函数内部）。

    类方法不算嵌套（定义在 ClassDef 内）——嵌套 = 直接定义在 FunctionDef 内。
    """
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return False

    def _scan(stmts, in_function):
        for node in stmts:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if node.name == name:
                    return in_function  # 在函数内 = 嵌套；在模块/类内 = 不是
                # 深入该函数体——里面的定义算嵌套
                if _scan(node.body, True):
                    return True
            elif isinstance(node, ast.ClassDef):
                # 类方法不是嵌套函数——深入类体但不标记 in_function
                if _scan(node.body, False):
                    return True
        return False

    return _scan(tree.body, False)


def scan_existing_tests(project_root: str) -> list[str]:
    """扫描项目已有测试文件——避免重复生成（递归子目录）。"""
    tests_dir = Path(project_root) / "tests"
    existing = []
    if tests_dir.is_dir():
        # 两种命名都认：pytest 标准 test_*.py 与 *_test.py（审计产物）——
        # 只收真文件（目录同名会被 glob 误匹配）；按文件名排序
        for p in sorted(tests_dir.rglob("test_*.py"), key=lambda p: p.name):
            if p.is_file():
                existing.append(p.name)
        for p in sorted(tests_dir.rglob("*_test.py"), key=lambda p: p.name):
            if p.is_file() and p.name not in existing:
                existing.append(p.name)
    return existing


def _strip_ext(part: str) -> str:
    """文件名 → 模块名（按后缀剥——.pyi 剥 4 字符不是 3；__init__ 映射为包）。"""
    if part == "__init__.py":
        return ""  # __init__.py 代表包本身——由调用方拼接时跳过空段
    if part.endswith(".pyi"):
        return part[:-4]
    if part.endswith(".py"):
        return part[:-3]
    return part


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
            # __init__.py → 包本身（mypkg/__init__.py → mypkg，不是 mypkg.__init__）
            segs = [_strip_ext(p) for p in parts[i + 1:]]
            segs = [s for s in segs if s]  # 跳过 __init__ 产生的空段
            module_path = ".".join(segs)
            # src 布局的项目根 = src 的父目录（不依赖 pyproject 存在）
            project_root = str(Path(*parts[:i])) if i > 0 else str(fp.parent)
            break
    for parent in [fp.parent, *fp.parents]:
        if (parent / "pyproject.toml").exists():
            project_root = str(parent)
            break
    if not module_path:
        # 无 src/ 布局：相对项目根推导完整点分路径
        try:
            rel = fp.resolve().relative_to(Path(project_root).resolve())
            segs = [_strip_ext(p) for p in rel.parts]
        except ValueError:
            # 项目根是相对路径（proj/x.py）——按 parts 头部对齐去掉根前缀
            root_parts = Path(project_root).parts
            fp_parts = fp.parts
            rel_parts = (
                fp_parts[len(root_parts):]
                if fp_parts[:len(root_parts)] == root_parts else fp_parts
            )
            segs = [_strip_ext(p) for p in rel_parts]
        segs = [s for s in segs if s]
        module_path = ".".join(segs) or _strip_ext(fp.name)
        # __init__.py 兜底：模块 = 它的父目录（proj/pkg/__init__.py → pkg）
        if not module_path or fp.name == "__init__.py":
            if fp.name == "__init__.py" and len(fp.parts) >= 2:
                module_path = fp.parts[-2]
    return module_path, project_root


def extract_classes(code: str, info: FileInfo) -> list[dict]:
    """提取每个类的完整源码、基类、方法签名、docstring。

    Python 用 AST 拿完整源码；其他语言回退到 scan_file 的类信息（只有名字和方法名）。
    """
    classes: list[dict] = []
    if info.language == "python":
        if not isinstance(code, str):
            code = ""
        try:
            tree = ast.parse(code)
        except (SyntaxError, ValueError):
            # 无法解析——回退到 scan_file 的类信息（info.classes）
            tree = None
        if tree is not None:
            # 所有 ClassDef（模块级 + 函数内 + 条件块内 + 类内嵌套）——
            # 每个类都是独立审计单元
            for node in ast.walk(tree):
                if isinstance(node, ast.ClassDef):
                    methods = []
                    for m in node.body:
                        if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef)):
                            # 完整签名——async 前缀 + 返回注解（ast.unparse(args) 两者都丢）
                            prefix = "async " if isinstance(m, ast.AsyncFunctionDef) else ""
                            sig = f"{prefix}def {m.name}({ast.unparse(m.args)})"
                            if m.returns is not None:
                                sig += f" -> {ast.unparse(m.returns)}"
                            methods.append(sig)
                    classes.append({
                        "name": node.name,
                        "bases": ", ".join(ast.unparse(b) for b in node.bases),
                        "methods": methods,
                        "source": ast.get_source_segment(code, node) or "",
                        "docstring": ast.get_docstring(node) or "",
                    })
        if not classes and info.classes:
            # AST 没提取到（语法错误/空代码）——回退 scan_file 的类信息
            for c in info.classes:
                classes.append({
                    "name": c.get("name", ""),
                    "bases": "",
                    "methods": [f"def {m}(...)" for m in (c.get("methods") or [])],
                    "source": code if isinstance(code, str) else "",
                    "docstring": "",
                })
        return classes

    # 非 Python：用 scan_file 的类信息，源码给整文件（过大则截断——
    # 语言中立标记，不用 Python 注释语法——Java 注释是 //）
    whole = code if len(code) <= 20000 else code[:20000] + "\n…（已截断）"
    for c in (info.classes or []):
        if not isinstance(c, dict):
            continue  # None/字符串条目跳过
        classes.append({
            "name": c.get("name", ""),
            "bases": c.get("bases", ""),  # scan_file 的基类信息
            "methods": [f"def {m}(...)" for m in (c.get("methods") or [])],
            "source": whole,
            "docstring": c.get("docstring", ""),  # scan_file 的 docstring 信息
        })
    return classes


def is_entry_unit(func: dict) -> bool:
    """入口/胶水单元识别——CLI 命令处理器（click 装饰器包裹）。

    入口单元无业务逻辑（纯参数绑定+转发），函数级测试无从下手：
    正确测试是通过真实入口的 e2e（测行为不测管道）——责任在用户，
    工具识别后跳过，不烧 LLM 生成注定被剔除的测试。
    """
    src = func.get("source") or ""
    if not src:
        return False
    return bool(re.search(r"@click\.|\b@[\w.]+\.command\b", src))


NESTED_FUNCTION_NOTE = (
    "## 嵌套函数说明\n"
    "该函数定义在另一个函数内部（嵌套函数），不能直接 from 模块 import。\n"
    "测试写法：把函数源码原样复制进测试文件（语义必须一致，只改函数名避免冲突），\n"
    "断言按业务逻辑算；或通过调用父函数间接覆盖该逻辑。\n\n"
)