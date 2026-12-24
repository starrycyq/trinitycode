"""多语言测试调度器——扫描、分类、上下文裁剪、按策略调度。

不是"一个 pipeline 跑完"，是"扫描分类 → 按类别选深度 → 按需裁剪上下文 → 出报告"。
支持 Python / JS / TS / Rust / Go。
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# ============================================================================
# 1. 语言识别 + 函数提取
# ============================================================================

LANG_BY_EXT = {
    ".py": "python",
    ".js": "javascript", ".jsx": "javascript",
    ".ts": "typescript", ".tsx": "typescript",
    ".rs": "rust",
    ".go": "go",
    ".java": "java",
    ".zig": "zig",
    ".rb": "ruby",
    ".cs": "csharp",
    ".c": "c", ".cpp": "cpp", ".h": "c", ".hpp": "cpp",
}

# 每种语言的测试框架（描述性数据；实际执行器注册在 local_executors.LOCAL_EXECUTORS）
TEST_FRAMEWORK = {
    "python": "pytest",
    "javascript": "node:test",
    "typescript": "node:test",
    "rust": "cargo test",
    "go": "go test",
    "java": "junit 5",
    "zig": "zig test",
}


@dataclass
class FileInfo:
    """扫描到的文件信息。"""
    path: str
    language: str = "python"
    size: int = 0
    functions: list[dict] = field(default_factory=list)
    classes: list[dict] = field(default_factory=list)
    has_imports: bool = False
    is_async: bool = False
    max_complexity: int = 0  # 最高圈复杂度
    has_external_deps: bool = False  # 调了外部 API/DB/网络
    has_classes_no_funcs: bool = False  # 有类无函数——测类方法
    is_circular: bool = False  # 参与循环导入——覆盖率分析器处理不了，需特殊策略
    parse_error: str = ""  # 语法错误原因（空=无错误）


def _mask_strings_and_comments(code: str) -> str:
    """把字符串字面量和注释的内容替换为等量空格（保持偏移不变）。

    用于关键字检测/正则提取前排除字符串和注释的干扰，
    例如 'const s = "import x";' 不应触发 import 检测。
    """
    out = list(code)
    i = 0
    n = len(code)
    in_line_comment = False
    in_block_comment = False
    in_string = False
    quote = ""
    while i < n:
        c = code[i]
        if in_line_comment:
            if c == "\n":
                in_line_comment = False
            else:
                out[i] = " "
            i += 1
            continue
        if in_block_comment:
            if code.startswith("*/", i):
                in_block_comment = False
                i += 2
                continue
            out[i] = " "
            i += 1
            continue
        if in_string:
            if c == "\\" and i + 1 < n:
                out[i] = " "
                out[i + 1] = " "
                i += 2
                continue
            if c == quote:
                in_string = False
            else:
                out[i] = " "
            i += 1
            continue
        if code.startswith("//", i):
            in_line_comment = True
            i += 2
            continue
        if code.startswith("/*", i):
            in_block_comment = True
            i += 2
            continue
        if c in ('"', "'", "`"):
            in_string = True
            quote = c
            i += 1
            continue
        i += 1
    return "".join(out)


def _keyword_outside_strings(code: str, keyword: str) -> bool:
    """检查关键字是否作为独立词出现在字符串字面量或注释之外。"""
    masked = _mask_strings_and_comments(code)
    return bool(re.search(rf'\b{keyword}\b', masked))


def _source_with_decorators(code: str, node: ast.AST) -> str:
    """函数源码——含装饰器行（AST 提取默认从 def 行起，装饰器会丢；
    click 命令的 @click.option 就在装饰器里——丢了既识别不了入口单元，
    LLM 也看不到命令签名）。"""
    start = node.lineno
    end = getattr(node, "end_lineno", None) or start
    for d in getattr(node, "decorator_list", None) or []:
        ln = getattr(d, "lineno", None)
        if isinstance(ln, int) and ln < start:
            start = ln
    lines = code.splitlines()
    return "\n".join(lines[start - 1:end])


def _extract_python(code: str) -> tuple[list[dict], list[dict], bool, bool, int, bool, bool]:
    """Python AST 提取函数/类 + 检测 import/async + 圈复杂度 + 外部依赖 + 有类无函数。"""
    functions = []
    classes = []
    has_imports = False
    is_async = False
    max_complexity = 0
    has_external_deps = False
    has_classes_no_funcs = False
    # 外部依赖调用模式
    external_deps = [
        'requests.get', 'requests.post', 'requests.put', 'requests.delete',
        'urllib.request', 'urllib.urlopen',
        'httpx.get', 'httpx.post',
        'sqlite3.connect', 'psycopg2.connect',
        'sqlalchemy', 'pymongo',
    ]
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return functions, classes, has_imports, is_async, max_complexity, has_external_deps, has_classes_no_funcs

    # 先收集类方法（不算顶层函数）
    class_methods: dict[str, list[str]] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            methods = [
                n.name for n in node.body
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
            ]
            class_methods[node.name] = methods
            classes.append({
                "name": node.name,
                "line": node.lineno,
                "methods": methods,
            })
        elif isinstance(node, ast.AsyncFunctionDef):
            # 类内 async 方法也算异步（全局标志覆盖所有异步定义）
            is_async = True

    # 再收集顶层函数（非类方法）
    top_level_names = set()
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            top_level_names.add(node.name)
            # 圈复杂度（显式栈遍历：嵌套函数/类的控制流不计入外层）
            complexity = 1
            stack = list(node.body)
            while stack:
                n = stack.pop()
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    continue
                if isinstance(n, (ast.If, ast.IfExp)):
                    complexity += 1
                    if (
                        isinstance(n, ast.If)
                        and len(n.orelse) == 1
                        and isinstance(n.orelse[0], ast.If)
                    ):
                        # elif 链尾：if + elif 整体算 1 个决策点
                        stack.extend(n.body)
                        continue
                elif isinstance(n, (ast.For, ast.While)):
                    complexity += 1
                elif isinstance(n, ast.BoolOp):
                    complexity += len(n.values) - 1
                elif isinstance(n, ast.ExceptHandler):
                    complexity += 1
                stack.extend(ast.iter_child_nodes(n))
            if complexity > max_complexity:
                max_complexity = complexity

            # 函数源码（含装饰器——按作用域检测外部依赖，不做全局字符串匹配）
            source = _source_with_decorators(code, node)

            # 检测外部依赖调用：只查本函数源码
            func_has_deps = False
            for dep in external_deps:
                if dep in source:
                    func_has_deps = True
                    break

            # 完整参数签名：位置参数 + *args + 仅关键字参数 + **kwargs
            params = [a.arg for a in node.args.args]
            if node.args.vararg:
                params.append(f"*{node.args.vararg.arg}")
            params.extend(a.arg for a in node.args.kwonlyargs)
            if node.args.kwarg:
                params.append(f"**{node.args.kwarg.arg}")

            functions.append({
                "name": node.name,
                "line": node.lineno,
                "end_line": node.end_lineno,
                "params": params,
                "is_async": isinstance(node, ast.AsyncFunctionDef),
                "complexity": complexity,
                "has_external_deps": func_has_deps,
                "source": source,
            })
            if func_has_deps:
                has_external_deps = True
            if isinstance(node, ast.AsyncFunctionDef):
                is_async = True

    # 递归收集嵌套函数和类方法——顶层遍历遗漏的
    # 构建父节点映射
    parent_map: dict[int, ast.AST] = {}
    for parent in ast.walk(tree):
        for child in ast.iter_child_nodes(parent):
            parent_map[id(child)] = parent

    collected_lines = {f["line"] for f in functions}
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            # 跳过已收集的顶层函数
            if node.lineno in collected_lines:
                continue
            # 跳过类方法（父节点是 ClassDef）——已在 classes[].methods 里
            parent = parent_map.get(id(node))
            if isinstance(parent, ast.ClassDef):
                    continue
            # 收集嵌套函数
            source = _source_with_decorators(code, node)
            params = [a.arg for a in node.args.args]
            if node.args.vararg:
                params.append(f"*{node.args.vararg.arg}")
            params.extend(a.arg for a in node.args.kwonlyargs)
            if node.args.kwarg:
                params.append(f"**{node.args.kwarg.arg}")
            functions.append({
                "name": node.name,
                "line": node.lineno,
                "end_line": node.end_lineno,
                "params": params,
                "is_async": isinstance(node, ast.AsyncFunctionDef),
                "complexity": 1,
                "has_external_deps": False,
                "source": source,
            })
            collected_lines.add(node.lineno)

    # 检测 import
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            has_imports = True

    if classes and not functions:
        has_classes_no_funcs = True
    return functions, classes, has_imports, is_async, max_complexity, has_external_deps, has_classes_no_funcs


# ============================================================================
# Tree-sitter 多语言 AST 提取
# ============================================================================

# 每种语言的函数/类节点类型
_TS_FUNCTION_NODES = {
    "python": {"function_definition", "async_function_definition"},
    "javascript": {"function_declaration", "method_definition", "arrow_function"},
    "typescript": {"function_declaration", "method_definition"},
    "rust": {"function_item"},
    "go": {"function_declaration", "method_declaration"},
    "java": {"method_declaration", "constructor_declaration"},
    "zig": {"FnProto"},
}

_TS_CLASS_NODES = {
    "python": {"class_definition"},
    "javascript": {"class_declaration"},
    "typescript": {"class_declaration"},
    "rust": {"struct_item", "enum_item", "trait_item", "impl_item"},
    "go": {"type_declaration"},
    "java": {"class_declaration", "interface_declaration", "record_declaration"},
    "zig": {"ContainerDecl"},
}

# tree-sitter 语言名映射
_TS_LANG_MAP = {
    "python": "python",
    "javascript": "javascript",
    "typescript": "typescript",
    "rust": "rust",
    "go": "go",
    "java": "java",
    "zig": "zig",
}


def _ts_is_public(node, name: str, language: str, code: str = "") -> bool:
    """函数是否可从测试文件访问（pub / export / 首字母大写 / public）。

    集成测试只能看到导出的符号；非导出函数无法从外部测试文件调用，
    审计时需要跳过或改用内联复制。

    JS/TS 的导出有三种形态：
    1. export function f() —— 前缀（node.text 以 export 开头）
    2. export { f } —— 声明块（函数名出现在 export_clause 的文本里，函数节点
       的 parent 链不含它，必须去整树找 export_statement 的文本）
    3. export default —— 同 2
    """
    if language == "rust":
        return any(c.type == "visibility_modifier" for c in node.children)
    if language in ("javascript", "typescript"):
        parent = node.parent
        while parent is not None:
            if parent.type in ("export_statement", "export_clause"):
                return True
            parent = parent.parent
        if (node.text or b"").lstrip().startswith(b"export"):
            return True
        # 形态 2：export { f } 声明块——回退扫全文的 export 块文本
        if code:
            import re as _re

            for m in _re.finditer(r"export\s*\{([^}]*)\}", code):
                if _re.search(rf"\b{_re.escape(name)}\b", m.group(1)):
                    return True
        return False
    if language == "go":
        return bool(name) and name[0].isupper()
    if language == "java":
        return "public" in (node.text or b"")[:120].decode("utf-8", "ignore")
    return True


def _extract_ts(code: str, language: str) -> tuple[list[dict], list[dict], bool, bool, int, bool, bool]:
    """用 tree-sitter 提取函数/类。"""
    functions = []
    classes = []
    has_imports = False
    is_async = False
    max_complexity = 0
    has_external_deps = False
    has_classes_no_funcs = False

    try:
        from tree_sitter_language_pack import get_parser
        ts_lang = _TS_LANG_MAP.get(language)
        if not ts_lang:
            return functions, classes, has_imports, is_async, max_complexity, has_external_deps, has_classes_no_funcs

        parser = get_parser(ts_lang)
        tree = parser.parse(code.encode("utf-8"))
        func_nodes = _TS_FUNCTION_NODES.get(language, set())
        class_nodes = _TS_CLASS_NODES.get(language, set())

        # 查找函数节点
        func_node_types = set()
        for node_type in func_nodes:
            func_node_types.add(node_type)

        # 遍历 AST
        def _walk(node):
            nonlocal has_imports, is_async, max_complexity
            if node.type in func_node_types:
                # 提取函数名
                name = _get_ts_function_name(node, language)
                if name:
                    # 提取参数
                    params = _get_ts_params(node, language)
                    # 提取源码
                    func_src = node.text.decode("utf-8") if node.text else ""
                    # 检查 async
                    async_flag = "async" in func_src[:50] or node.type in ("async_function_definition",)
                    if async_flag:
                        is_async = True
                    # 简单圈复杂度——先 masked（去字符串/注释）再词边界计数，
                    # 与 Python 侧 AST 口径一致（字符串里的 "if" 不算决策点）
                    masked_src = _mask_strings_and_comments(func_src)
                    complexity = 1 + len(re.findall(r"\b(?:if|for|while|and|or)\b", masked_src))
                    if complexity > max_complexity:
                        max_complexity = complexity
                    functions.append({
                        "name": name,
                        "line": node.start_point[0] + 1,
                        "end_line": node.end_point[0] + 1,
                        "params": params,
                        "is_async": async_flag,
                        "complexity": complexity,
                        "has_external_deps": has_external_deps,
                        "is_public": _ts_is_public(node, name, language, code),
                        "source": func_src,
                    })
            elif node.type in class_nodes:
                # 提取类名
                class_name = _get_ts_class_name(node, language)
                if class_name:
                    # 提取方法（递归遍历类体——method_definition 嵌在 class_body 里）
                    methods = []
                    for desc in _ts_descendants(node):
                        if desc.type in func_node_types and desc is not node:
                            mname = _get_ts_function_name(desc, language)
                            if mname:
                                methods.append(mname)
                    classes.append({
                        "name": class_name,
                        "line": node.start_point[0] + 1,
                        "methods": methods,
                    })
            # 递归遍历
            for child in node.children:
                _walk(child)

        _walk(tree.root_node)

        # 检测 import（masked：排除字符串字面量和注释的干扰）
        masked = _mask_strings_and_comments(code)
        if language == "python":
            has_imports = bool(re.search(r'^\s*(import |from )', masked, re.MULTILINE))
        elif language in ("javascript", "typescript"):
            has_imports = bool(re.search(r'(import |require\()', masked))
        elif language == "rust":
            has_imports = bool(re.search(r'\buse\b', masked))
        elif language == "go":
            has_imports = bool(re.search(r'\bimport\b|\bpackage\b', masked))
        elif language == "java":
            has_imports = bool(re.search(r'\bimport\b', masked))

    except ImportError:
        pass  # tree-sitter 不可用时回退到正则
    except Exception:
        pass

    if classes and not functions:
        has_classes_no_funcs = True

    return functions, classes, has_imports, is_async, max_complexity, has_external_deps, has_classes_no_funcs


def _ts_descendants(node):
    """深度优先遍历节点的所有后代。"""
    for child in node.children:
        yield child
        yield from _ts_descendants(child)


def _get_ts_function_name(node, language: str) -> str | None:
    """从 AST 节点提取函数名。"""
    # arrow_function（const fn = (a, b) => {}）：名字在父级 variable_declarator 里
    if node.type == "arrow_function":
        parent = node.parent
        while parent is not None:
            for child in parent.children:
                if child.type == "identifier":
                    return child.text.decode("utf-8") if child.text else None
            parent = parent.parent
        return None
    for child in node.children:
        if child.type in ("name", "identifier", "property_identifier", "field_identifier"):
            base = child.text.decode("utf-8") if child.text else None
            if base:
                # Go 泛型：func Get[T any](...)——名字拼上泛型参数列表
                if language == "go":
                    for gc in node.children:
                        if gc.type == "type_parameter_list" and gc.text:
                            return f"{base}{gc.text.decode('utf-8')}"
                return base
    return None


def _get_ts_class_name(node, language: str) -> str | None:
    """从 AST 节点提取类名。"""
    for child in node.children:
        if child.type in ("name", "identifier", "type_identifier", "property_identifier"):
            return child.text.decode("utf-8") if child.text else None
    # Go type_declaration：类名在 type_spec 子节点里
    for child in node.children:
        if child.type == "type_spec":
            return _get_ts_class_name(child, language)
    return None


def _get_ts_params(node, language: str) -> list[str]:
    """从 AST 节点提取参数名。"""
    params = []
    # 不同语言的参数节点类型不同
    param_types = {
        "python": {"parameters"},
        "javascript": {"parameters", "formal_parameters"},
        "typescript": {"parameters", "formal_parameters"},
        "rust": {"parameters", "parameter_list"},
        "go": {"parameter_list", "parameters"},
        "java": {"parameters"},
    }
    # Go method_declaration：第一个 parameter_list 是接收者，不是参数
    param_lists = [child for child in node.children if child.type in param_types.get(language, set())]
    if language == "go" and node.type == "method_declaration" and len(param_lists) > 1:
        param_lists = param_lists[1:]

    def _first_identifier(n) -> str:
        """参数节点里的第一个标识符（typing 标注/默认值都在其后）。"""
        for sub in n.children:
            if sub.type in ("identifier", "identifier_pattern"):
                return sub.text.decode("utf-8") if sub.text else ""
            found = _first_identifier(sub) if sub.children else ""
            if found:
                return found
        return ""

    for child in param_lists:
        for param in child.children:
            if param.type in ("(", ")", ",", ":", ";"):
                continue
            # Python: 参数是 required_parameter / optional_parameter
            if language == "python" and param.type in ("required_parameter", "optional_parameter"):
                name = _first_identifier(param)
                if name:
                    params.append(name)
            # JS/TS: 裸 identifier / 带类型标注的 required_parameter / 解构 / 默认值
            elif language in ("javascript", "typescript"):
                if param.type == "identifier":
                    params.append(param.text.decode("utf-8") if param.text else "")
                elif param.type in (
                    "required_parameter", "optional_parameter",
                    "assignment_pattern", "rest_pattern", "object_pattern", "array_pattern",
                ):
                    name = _first_identifier(param)
                    if name:
                        params.append(name)
            # Rust: 参数节点是 parameter / self_parameter（括号与逗号是 token，跳过）
            elif language == "rust":
                if param.type == "self_parameter":
                    params.append("self")
                elif param.type == "parameter":
                    name = _first_identifier(param)
                    if name:
                        params.append(name)
            # Go: 参数是 parameter_declaration（identifier + type）或裸 identifier
            elif language == "go":
                if param.type == "identifier":
                    params.append(param.text.decode("utf-8") if param.text else "")
                elif param.type == "parameter_declaration":
                    for sub in param.children:
                        if sub.type == "identifier":
                            params.append(sub.text.decode("utf-8") if sub.text else "")
            # Java: 参数是 formal_parameter
            elif language == "java":
                if param.type == "formal_parameter":
                    for sub in param.children:
                        if sub.type == "identifier":
                            params.append(sub.text.decode("utf-8") if sub.text else "")
    return params


def _extract_js_ts(code: str) -> tuple[list[dict], list[dict], bool, bool, int, bool, bool]:
    """JS tree-sitter 提取。"""
    return _extract_ts(code, "javascript")


def _extract_typescript(code: str) -> tuple[list[dict], list[dict], bool, bool, int, bool, bool]:
    """TS tree-sitter 提取——必须用 typescript 语法解析器（含类型标注）。"""
    return _extract_ts(code, "typescript")


def _extract_rust(code: str) -> tuple[list[dict], list[dict], bool, bool, int, bool, bool]:
    """Rust tree-sitter 提取。"""
    return _extract_ts(code, "rust")


def _extract_go(code: str) -> tuple[list[dict], list[dict], bool, bool, int, bool, bool]:
    """Go tree-sitter 提取。"""
    return _extract_ts(code, "go")


def _extract_java(code: str) -> tuple[list[dict], list[dict], bool, bool, int, bool, bool]:
    """Java tree-sitter 提取。"""
    return _extract_ts(code, "java")


def _zig_container_name(container_node) -> str:
    """zig 容器名：ContainerDecl 前一个兄弟 VarDecl 的常量名（const X = enum {...}）。"""
    parent = container_node.parent
    if parent is not None:
        for child in parent.children:
            if child.type == "IDENTIFIER":
                return child.text.decode("utf-8") if child.text else ""
    return ""


def _zig_is_public(fn_node) -> bool:
    """zig: 声明前有独立的 pub token 即为 pub fn。"""
    decl = fn_node.parent
    if decl is None or decl.parent is None:
        return False
    siblings = decl.parent.children
    try:
        idx = siblings.index(decl)
    except ValueError:
        return False
    for sib in siblings[:idx]:
        if sib.type == "pub":
            # pub token 与声明之间不能夹着另一个声明
            between = siblings[siblings.index(sib) + 1:idx]
            if all(b.type in ("pub", "line_comment") for b in between):
                return True
    return False


def _extract_zig(code: str) -> tuple[list[dict], list[dict], bool, bool, int, bool, bool]:
    """Zig tree-sitter 提取——函数是 FnProto，容器是 enum/struct/union。"""
    functions: list[dict] = []
    classes: list[dict] = []
    is_async = False
    max_complexity = 0

    try:
        from tree_sitter_language_pack import get_parser

        parser = get_parser("zig")
        tree = parser.parse(code.encode("utf-8"))

        def _params(fn_node) -> list[str]:
            names: list[str] = []
            for child in fn_node.children:
                if child.type != "ParamDeclList":
                    continue
                for param in child.children:
                    if param.type != "ParamDecl":
                        continue
                    for sub in param.children:
                        if sub.type == "IDENTIFIER":
                            names.append(sub.text.decode("utf-8") if sub.text else "")
                            break
            return names

        def _walk(node):
            nonlocal is_async, max_complexity
            if node.type == "FnProto":
                name = ""
                for child in node.children:
                    if child.type == "IDENTIFIER":
                        name = child.text.decode("utf-8") if child.text else ""
                        break
                if name:
                    decl = node.parent
                    is_pub = _zig_is_public(node)
                    func_src = (decl.text.decode("utf-8") if decl is not None and decl.text else "")
                    # pub 是独立 token，不在 decl.text 里——带回去，否则
                    # prompt 里的源码与真实源码不一致（LLM 看到的签名缺 pub）
                    if is_pub and func_src and not func_src.lstrip().startswith("pub"):
                        func_src = "pub " + func_src
                    complexity = (
                        1 + func_src.count("if ") + func_src.count("for ")
                        + func_src.count("while ") + func_src.count("switch (")
                    )
                    max_complexity = max(max_complexity, complexity)
                    functions.append({
                        "name": name,
                        "line": node.start_point[0] + 1,
                        "end_line": node.end_point[0] + 1,
                        "params": _params(node),
                        "is_async": False,
                        "complexity": complexity,
                        "has_external_deps": False,
                        "is_public": is_pub,
                        "source": func_src,
                    })
            elif node.type == "ContainerDecl":
                container_name = _zig_container_name(node)
                if container_name:
                    methods: list[str] = []
                    for desc in _ts_descendants(node):
                        if desc.type == "FnProto":
                            for child in desc.children:
                                if child.type == "IDENTIFIER":
                                    methods.append(child.text.decode("utf-8") if child.text else "")
                                    break
                    classes.append({
                        "name": container_name,
                        "line": node.start_point[0] + 1,
                        "methods": methods,
                    })
            for child in node.children:
                _walk(child)

        _walk(tree.root_node)

        masked = _mask_strings_and_comments(code)
        has_imports = bool(re.search(r"@import\(", masked))
    except ImportError:
        return functions, classes, False, is_async, max_complexity, False, bool(classes) and not functions
    except Exception:
        return functions, classes, False, is_async, max_complexity, False, bool(classes) and not functions

    return (
        functions, classes, has_imports, is_async,
        max_complexity, False, bool(classes) and not functions,
    )


_EXTRACTORS = {
    "python": _extract_python,
    "javascript": _extract_js_ts,
    "typescript": _extract_typescript,
    "rust": _extract_rust,
    "go": _extract_go,
    "java": _extract_java,
    "zig": _extract_zig,
}


def scan_file(path: str) -> FileInfo | None:
    """扫描单个文件——识别语言、提取函数/类、检测 import/async。"""
    p = Path(path)
    if not p.exists() or not p.is_file():
        return None

    # 超过大小限制的文件直接跳过（防止大文件 OOM）
    if p.stat().st_size > 500_000:
        return None  # >500KB 的病态大文件仍跳过（防 OOM）；50KB-500KB 交给 classify 走 chunk

    ext = p.suffix.lower()
    language = LANG_BY_EXT.get(ext)
    if not language:
        return None  # 非代码文件，跳过

    try:
        code = p.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return None

    # P1#17: 二进制文件伪装 .py 后缀——检测 null bytes
    if "\x00" in code[:1024]:
        return None  # 二进制文件，跳过

    extractor = _EXTRACTORS.get(language)
    if not extractor:
        return None

    try:
        functions, classes, has_imports, is_async, max_complexity, has_external_deps, has_classes_no_funcs = extractor(code)
    except Exception:
        return None  # 解析器异常不应中断整个扫描流程

    return FileInfo(
        path=str(p),
        language=language,
        size=p.stat().st_size,  # 字节数，不是字符数
        functions=functions,
        classes=classes,
        has_imports=has_imports,
        is_async=is_async,
        max_complexity=max_complexity,
        has_external_deps=has_external_deps,
        has_classes_no_funcs=has_classes_no_funcs,
    )


# ============================================================================
# 2. 分类器
# ============================================================================

# 阈值
MAX_FILE_SIZE = 50000       # 50KB 以上分块
CHUNK_FUNC_THRESHOLD = 10    # 函数 >10 个 → 按函数组拆（中大小但密集的文件——langs.py 15 函数 20KB 不触发字节阈值但超单轮能力）
UNIT_FUNC_THRESHOLD = 3     # 1-3 个函数 → 单元测试
CHUNK_SIZE = 8000          # 分块大小
COMPLEXITY_THRESHOLD = 7   # 单函数复杂度 >7 → module


def classify(info: FileInfo) -> str:
    """分类：skip / unit / module / chunk / async / mock / circular / class。

    维度：
    1. 循环导入 → circular（覆盖率分析器在循环导入下失效，最先处理）
    2. 无可测内容 → skip
    3. 大文件 → chunk
    4. 有类无函数 → class（测类方法）
    5. 外部依赖 → mock（隔离是更基础的需求，先于 async）
    6. 异步代码 → async
    7. 单函数但复杂度高（>7）→ module
    8. 函数数量 → unit / module
    """
    if getattr(info, "is_circular", False):
        return "circular"  # 循环导入：覆盖率分析器找不到模块
    if not info.functions and not info.classes:
        return "data"  # 纯数据文件（策略表/常量/文本）——数据审计
    if info.size > MAX_FILE_SIZE:
        return "chunk"  # 大文件分块
    if not info.functions and info.classes:
        return "class"  # 有类无函数——测类方法（不依赖布尔标志）
    if info.has_external_deps:
        return "mock"  # 外部依赖——必须先 Mock 隔离
    if info.is_async:
        return "async"  # 异步代码
    max_complexity = info.max_complexity or 0  # None 视为 0
    if len(info.functions) == 1 and max_complexity > COMPLEXITY_THRESHOLD:
        return "module"  # 复杂度高的单函数
    if len(info.functions) <= UNIT_FUNC_THRESHOLD:
        return "unit"  # 单元测试
    return "module"  # 模块测试


def detect_circular_imports(
    project_root: str,
    file_infos: list[FileInfo],
) -> set[str]:
    """检测循环导入——A 导 B，B 导 A。

    扫描所有 Python 文件的 from/import 语句，构建模块依赖图，
    用 DFS 检测环。返回参与循环导入的文件路径集合。

    循环导入的模块覆盖率分析器找不到模块（import 时触发环），
    需要特殊处理（mock 或跳过覆盖率）。
    """
    import ast as _ast

    # 1. 构建文件路径 → 模块名 映射
    path_to_module: dict[str, str] = {}
    module_to_paths: dict[str, list[str]] = {}

    for info in file_infos:
        if info.language != "python":
            continue
        p = Path(info.path)
        parts = p.parts
        module = ""
        for i, part in enumerate(parts):
            if part == "src" and i + 1 < len(parts):
                module = ".".join(parts[i + 1:])[:-3]
                break
        if not module:
            module = p.stem
        path_to_module[info.path] = module
        module_to_paths.setdefault(module, []).append(info.path)

    if not path_to_module:
        return set()

    # 2. 解析每个文件的 import 语句，构建依赖图
    graph: dict[str, set[str]] = {}  # module → 依赖的模块集合
    for info in file_infos:
        if info.language != "python":
            continue
        try:
            code = Path(info.path).read_text(encoding="utf-8", errors="ignore")
            tree = _ast.parse(code)
        except (SyntaxError, OSError):
            continue

        # 仅当父目录恰好是 src/ 目录时才算项目内依赖（精确匹配，不用子串）
        parent_parts = Path(info.path).parts[:-1]
        is_in_src = "src" in parent_parts

        deps = set()
        for node in _ast.walk(tree):
            if isinstance(node, _ast.ImportFrom) and node.module:
                # from trinitycode.core.trinity.atom import ...
                if node.module.startswith("trinitycode") or is_in_src:
                    deps.add(node.module)
            elif isinstance(node, _ast.Import):
                for alias in node.names:
                    if alias.name.startswith("trinitycode"):
                        deps.add(alias.name)
        # 同名模块（如 src/main.py 与 tests/main.py 都映射 "main"）依赖聚合，
        # 而不是后者覆盖前者
        module = path_to_module.get(info.path, "")
        graph[module] = graph.get(module, set()) | deps

    if not graph:
        return set()

    # 3. DFS 检测环（路径栈记录当前 DFS 路径，环上所有节点都标记）
    WHITE, GRAY, BLACK = 0, 1, 2
    color = {m: WHITE for m in graph}
    circular_modules: set[str] = set()

    def dfs(module: str, path: list[str]):
        color[module] = GRAY
        path.append(module)
        for dep in graph.get(module, set()):
            if dep not in color:
                continue  # 外部模块，不检测
            if color[dep] == GRAY:
                # 回边：path 中从 dep 到当前的所有节点都在环上
                idx = path.index(dep)
                circular_modules.update(path[idx:])
            elif color[dep] == WHITE:
                dfs(dep, path)
        path.pop()
        color[module] = BLACK

    for module in graph:
        if color[module] == WHITE:
            dfs(module, [])

    # 4. 转回文件路径
    circular_paths: set[str] = set()
    for module in circular_modules:
        for path in module_to_paths.get(module, []):
            circular_paths.add(path)

    return circular_paths


def chunk_file(info: FileInfo) -> list[FileInfo]:
    """大文件分块——按对象边界（类或函数）切，每块独立测试。

    类整体进块不丢（此前 classes=[] 丢类——类密集文件到 50KB 会丢巨型类）；
    对象级拆（巨型对象按方法拆）在 run_strategy 内做——两层顺序叠加。
    """
    code = Path(info.path).read_text(encoding="utf-8", errors="ignore")
    lines = code.split("\n")

    # 对象边界行号：函数 + 类（顶层）
    boundaries = sorted(
        {f["line"] for f in info.functions} | {c["line"] for c in info.classes}
    )
    if not boundaries:
        return [info]

    chunks: list[FileInfo] = []
    start_line = 0
    for bl in boundaries:
        b0 = bl - 1  # 行号 1-based → 0-indexed（对象定义行归对象自己的块）
        if start_line < b0:
            chunk_code = "\n".join(lines[start_line:b0])
            chunk_funcs, chunk_classes, _, _, _, _, _ = _EXTRACTORS[info.language](chunk_code)
            chunks.append(FileInfo(
                path=info.path,
                language=info.language,
                size=len(chunk_code),
                functions=chunk_funcs,
                classes=chunk_classes,
            ))
        start_line = b0

    # 最后一个块（文件尾部内容不丢）
    if start_line < len(lines):
        chunk_code = "\n".join(lines[start_line:])
        chunk_funcs, chunk_classes, _, _, _, _, _ = _EXTRACTORS[info.language](chunk_code)
        chunks.append(FileInfo(
            path=info.path,
            language=info.language,
            size=len(chunk_code),
            functions=chunk_funcs,
            classes=chunk_classes,
        ))

    return chunks


# ============================================================================
# 3. 上下文裁剪
# ============================================================================

# 标准库模块前缀（这些不是项目内依赖）
_STDLIB_PREFIXES = {
    "os", "sys", "re", "json", "time", "datetime", "pathlib", "typing",
    "abc", "enum", "dataclasses", "collections", "functools", "itertools",
    "asyncio", "logging", "math", "random", "io", "copy", "hashlib",
    "sqlite3", "unittest", "argparse", "subprocess", "threading",
    "multiprocessing", "queue", "socket", "struct", "base64", "binascii",
    "textwrap", "string", "pprint", "inspect", "dis", "pickle", "csv",
    "xml", "html", "urllib", "http", "email", "decimal", "fractions",
    "statistics", "heapq", "bisect", "array", "struct", "ctypes",
    "typing", "contextlib", "inspect", "importlib", "warnings", "traceback",
    "gc", "weakref", "operator", "types", "codecs", "unicodedata",
    "stringprep", "readline", "rlcompleter", "shlex", "glob", "fnmatch",
    "linecache", "tempfile", "errno", "signal", "posixpath", "ntpath",
    "genericpath", "stat", "filecmp", "fileinput", "locale", "gettext",
    "configparser", "tomllib", "uuid", "secrets", "hashlib", "hmac",
    "secrets", "math", "cmath", "decimal", "fractions", "statistics",
}


def _resolve_project_root(file_path: str) -> Path | None:
    """从文件路径推断项目根目录。

    策略：向上找包含 src/ 或 pyproject.toml 的目录。
    """
    try:
        p = Path(file_path).resolve()
    except (OSError, PermissionError):
        # 路径不可解析（无权限/不存在）时优雅降级
        return None
    for parent in [p.parent, *p.parents]:
        try:
            if (parent / "pyproject.toml").exists():
                return parent
            if (parent / "src").is_dir():
                return parent
        except (OSError, PermissionError):
            continue  # 该目录无权限访问，跳过继续向上找
    return None


def _module_to_path(module: str, project_root: Path) -> Path | None:
    """把模块路径转为文件路径。

    from trinitycode.core.trinity.base import Trinity
    → <root>/src/trinitycode/core/trinity/base.py
    或 <root>/trinitycode/core/trinity/base.py
    """
    # 安全校验：空模块名/路径遍历一律拒绝
    if not module or ".." in module or module.startswith("/") or "\\" in module:
        return None

    # 包目录（__init__.py）优先——import pkg 语义指向 __init__.py
    candidate = project_root / "src" / Path(module.replace(".", "/") + "/__init__.py")
    if candidate.exists():
        return candidate
    candidate = project_root / Path(module.replace(".", "/") + "/__init__.py")
    if candidate.exists():
        return candidate
    # 尝试 src/ 子目录
    candidate = project_root / "src" / (module.replace(".", "/") + ".py")
    if candidate.exists():
        return candidate
    # 尝试项目根目录
    candidate = project_root / (module.replace(".", "/") + ".py")
    if candidate.exists():
        return candidate
    return None


def _extract_cross_file_deps(
    info: FileInfo,
    code: str,
    max_deps: int = 10,
) -> list[str]:
    """提取跨文件依赖签名——从 import 语句解析项目内模块，读取被 import 的名字的函数/类签名。

    Returns:
        跨文件依赖签名列表，如：
        ["from trinitycode.core.trinity.base import Trinity(config) -> TrinityContext",
         "from trinitycode.core.trinity.base import TrinityState(Enum)"]
    """
    deps = []
    if max_deps <= 0:
        return deps
    project_root = _resolve_project_root(info.path)
    if not project_root:
        return deps

    try:
        tree = ast.parse(code)
    except SyntaxError:
        return deps

    # 收集所有 from X import Y 语句
    for node in ast.walk(tree):
        if not isinstance(node, ast.ImportFrom):
            continue
        if not node.module:
            continue
        # 跳过标准库
        root_mod = node.module.split(".")[0]
        if root_mod in _STDLIB_PREFIXES:
            continue
        # 跳过相对导入（from . import X）
        if node.level > 0:
            continue

        # 解析模块路径为文件
        mod_path = _module_to_path(node.module, project_root)
        if not mod_path:
            continue  # 第三方库或找不到文件

        # 读取依赖文件，提取被 import 的名字签名
        try:
            dep_code = mod_path.read_text(encoding="utf-8", errors="ignore")
            dep_tree = ast.parse(dep_code)
        except (SyntaxError, OSError):
            continue

        for alias in node.names:
            name = alias.name
            # 在依赖文件中找这个名字的函数/类定义
            found_sig = None
            for dnode in ast.walk(dep_tree):
                if isinstance(dnode, (ast.FunctionDef, ast.AsyncFunctionDef)) and dnode.name == name:
                    try:
                        sig = ast.unparse(dnode.args)
                    except Exception:
                        sig = "..."
                    # 返回类型注解（def name(args) -> ReturnType）
                    ret = ""
                    try:
                        if dnode.returns:
                            ret = ast.unparse(dnode.returns)
                    except Exception:
                        ret = ""
                    found_sig = f"def {name}({sig}) -> {ret}" if ret else f"def {name}({sig})"
                    break
                elif isinstance(dnode, ast.ClassDef) and dnode.name == name:
                    # 类签名：括号里是继承的基类，不是方法名
                    bases = []
                    for base in dnode.bases:
                        try:
                            bases.append(ast.unparse(base))
                        except Exception:
                            bases.append("...")
                    found_sig = f"class {name}({', '.join(bases)})" if bases else f"class {name}"
                    break
            if found_sig:
                node.module + "." + name if node.module else name
                deps.append(f"from {node.module} import {name}: {found_sig}")

        if len(deps) >= max_deps:
            break

    return deps


def trim_context(
    info: FileInfo,
    strategy: str,
    function_index: int = 0,
) -> dict[str, Any]:
    """根据策略裁剪上下文——只给 LLM 需要的信息。

    unit: 单个函数源码 + 分析
    module: 函数列表 + 每个函数摘要（不贴全部代码）
    chunk: 单块函数源码
    """
    code = Path(info.path).read_text(encoding="utf-8", errors="ignore")

    if strategy == "unit":
        # 函数索引越界/无函数时优雅降级
        if not info.functions or function_index >= len(info.functions):
            return {"code": code, "file_path": info.path, "language": info.language}
        # 给单函数完整源码 + 同文件依赖签名 + import 列表（够用，不多不少）
        func = info.functions[function_index]
        start = func.get("line", 1) - 1
        end = func.get("end_line", start + 20)

        # 所有语言用 tree-sitter 提取完整函数源码
        # _extract_ts 已经在 func["source"] 里存了完整函数文本
        func_code = func.get("source", "")
        if not func_code:
            # 回退：按行号提取
            func_code = "\n".join(code.split("\n")[start:end])

        # P1#28: 超长函数源码截断——防止 LLM prompt 超长
        if len(func_code) > 8000:
            func_code = func_code[:8000] + "\n# ... (函数源码已截断，原始长度 %d 字符)" % len(func_code)

        # Python 额外用 AST 提取（含 docstring、类型注解、装饰器）
        if info.language == "python":
            try:
                tree = ast.parse(code)
                for node in ast.walk(tree):
                    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == func["name"]:
                        full_src = ast.get_source_segment(code, node)
                        if full_src:
                            func_code = full_src
                        break
            except SyntaxError:
                pass

        # 提取同文件 import 列表
        imports = []
        if info.language == "python":
            try:
                tree = ast.parse(code)
                for node in ast.walk(tree):
                    if isinstance(node, ast.Import):
                        for alias in node.names:
                            imports.append(f"import {alias.name}")
                    elif isinstance(node, ast.ImportFrom):
                        names = ", ".join(a.name for a in node.names)
                        imports.append(f"from {node.module} import {names}")
            except SyntaxError:
                pass
        else:
            # 非 Python：用 tree-sitter 提取 import 语句
            try:
                from tree_sitter_language_pack import get_parser
                ts_lang = _TS_LANG_MAP.get(info.language)
                if ts_lang:
                    parser = get_parser(ts_lang)
                    tree = parser.parse(code.encode("utf-8"))
                    import_node_types = {
                        "javascript": {"import_statement", "import"},
                        "typescript": {"import_statement", "import"},
                        "rust": {"use_declaration"},
                        "go": {"import_declaration", "import_spec"},
                        "java": {"import_declaration"},
                    }
                    for node in tree.root_node.children:
                        if node.type in import_node_types.get(info.language, set()):
                            if node.text:
                                imports.append(node.text.decode("utf-8").strip())
            except Exception:
                # 回退到正则
                for m in re.finditer(r'(?:import|require|use|extern crate|package)\s+[\w.{}\s,]+', code):
                    imports.append(m.group(0).strip())

        # 提取同文件其他顶层函数签名（依赖）
        deps = []
        importable_names = []  # 可从本文件导入的名字
        if info.language == "python":
            try:
                tree = ast.parse(code)
                for node in tree.body:
                    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        if node.name != func["name"]:
                            try:
                                sig = ast.unparse(node.args)
                            except Exception:
                                sig = "..."
                            deps.append(f"def {node.name}({sig})")
                        importable_names.append(node.name)
                    elif isinstance(node, ast.ClassDef):
                        methods = [n.name for n in node.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
                        deps.append(f"class {node.name}({', '.join(methods) if methods else ''})")
                        importable_names.append(node.name)
                    elif isinstance(node, ast.Assign):
                        for target in node.targets:
                            if isinstance(target, ast.Name):
                                importable_names.append(target.id)
            except SyntaxError:
                pass
        else:
            # 非 Python：用 tree-sitter 提取依赖签名
            try:
                from tree_sitter_language_pack import get_parser
                ts_lang = _TS_LANG_MAP.get(info.language)
                if ts_lang:
                    parser = get_parser(ts_lang)
                    tree_ts = parser.parse(code.encode("utf-8"))
                    func_node_types = _TS_FUNCTION_NODES.get(info.language, set())
                    class_node_types = _TS_CLASS_NODES.get(info.language, set())
                    for node in tree_ts.root_node.children:
                        if node.type in func_node_types:
                            name = _get_ts_function_name(node, info.language)
                            if name and name != func["name"]:
                                params = _get_ts_params(node, info.language)
                                deps.append(f"def {name}({', '.join(params)})")
                            if name:
                                importable_names.append(name)
                        elif node.type in class_node_types:
                            cname = _get_ts_class_name(node, info.language)
                            if cname:
                                methods = []
                                for child in node.children:
                                    if child.type in func_node_types:
                                        mname = _get_ts_function_name(child, info.language)
                                        if mname:
                                            methods.append(mname)
                                deps.append(f"class {cname}({', '.join(methods) if methods else ''})")
                                importable_names.append(cname)
            except Exception:
                pass

        # 提取跨文件依赖签名（项目内 import 的函数/类）
        cross_deps = _extract_cross_file_deps(info, code)

        # P1#48: 检测模块级全局状态——测试间可能相互干扰
        global_state = []
        if info.language == "python":
            try:
                _tree = ast.parse(code)
                for _node in _tree.body:
                    if isinstance(_node, ast.Assign):
                        for _t in _node.targets:
                            if isinstance(_t, ast.Name) and not _t.id.startswith("_"):
                                global_state.append(_t.id)
            except SyntaxError:
                pass

        return {
            "code": func_code,
            "function_name": func["name"],
            "file_path": info.path,
            "language": info.language,
            "imports": imports,
            "dependencies": deps,
            "importable_names": importable_names,
            "cross_file_deps": cross_deps,
            "global_state": global_state,
        }

    elif strategy == "module":
        # 函数列表 + 摘要（不贴全部代码）
        func_summaries = []
        for f in info.functions:
            start = f.get("line", 1) - 1
            end = f.get("end_line", start + 10)
            func_code = "\n".join(code.split("\n")[start:end])
            func_summaries.append({
                "name": f["name"],
                "params": f.get("params", []),
                "signature": func_code.split("\n")[0] if func_code else "",
                "code": func_code[:500],  # 只贴前 500 字符
            })
        return {
            "file_path": info.path,
            "language": info.language,
            "functions": func_summaries,
            "classes": getattr(info, "classes", []),
            "has_imports": getattr(info, "has_imports", False),
            "is_async": getattr(info, "is_async", False),
        }

    return {"code": code, "file_path": info.path}


# ============================================================================
# 4. 报告
# ============================================================================

@dataclass
class TestReport:
    __test__ = False  # pytest 收集抑制：数据类非测试
    """单个文件的测试报告。"""
    file: str
    language: str
    strategy: str
    functions_tested: int = 0
    tests_passed: int = 0
    tests_failed: int = 0
    coverage: float = 0.0
    skipped: bool = False
    skip_reason: str = ""
    error: str = ""
    bug_analysis: list[str] = field(default_factory=list)  # 验证失败时收获的 bug 分析（成果不蒸发）
    done_objects: list[str] = field(default_factory=list)  # 已审完的对象名（增量落盘 + resume 跳过）


