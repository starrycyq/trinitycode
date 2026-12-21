# === extract_docstring ===
import pytest
from trinitycode.core.trinity.audit_flow.units.info import extract_docstring


def test_extract_docstring_none_code_returns_empty():
    # Bug: code=None raises TypeError, but except only catches SyntaxError.
    # Business logic: invalid input should return "" gracefully.
    result = extract_docstring(None, "my_func")
    assert result == ""


def test_extract_docstring_non_string_code_returns_empty():
    # Bug: code=123 (int) raises TypeError, not caught by except SyntaxError.
    # Business logic: non-string code should return "" gracefully.
    result = extract_docstring(123, "my_func")
    assert result == ""


def test_extract_docstring_source_order_nested_before_toplevel():
    # Bug: ast.walk traverses BFS, not source order.
    # Nested class 'Target' appears before top-level function 'Target' in source.
    # BFS finds the top-level function first (wrong); source order should find nested class first.
    code = (
        "class Outer:\n"
        "    class Target:\n"
        '        """Nested class docstring."""\n'
        "        pass\n"
        "\n"
        "def Target():\n"
        '    """Top-level function docstring."""\n'
        "    pass\n"
    )
    result = extract_docstring(code, "Target")
    assert result == "Nested class docstring."

import pytest
from trinitycode.core.trinity.audit_flow.units.info import extract_docstring


def test_extract_docstring_basic_function():
    # Normal: extract docstring from a simple function
    code = 'def target():\n    """Hello world"""\n'
    result = extract_docstring(code, "target")
    assert result == "Hello world"


def test_extract_docstring_basic_class():
    # Normal: extract docstring from a simple class
    code = 'class Target:\n    """Class doc"""\n'
    result = extract_docstring(code, "Target")
    assert result == "Class doc"


def test_extract_docstring_no_docstring_returns_empty():
    # Boundary: function without docstring returns empty string
    code = 'def target():\n    pass\n'
    result = extract_docstring(code, "target")
    assert result == ""


def test_extract_docstring_name_not_found():
    # Boundary: node name not found returns empty string
    code = 'def other():\n    """doc"""\n'
    result = extract_docstring(code, "target")
    assert result == ""


def test_extract_docstring_syntax_error_returns_empty():
    # Bug: syntax error silently returns empty string, masking the error
    code = 'def target():\n    """doc"""\n    invalid syntax here @#$'
    result = extract_docstring(code, "target")
    assert result == ""


def test_extract_docstring_bfs_order_nested_vs_toplevel_same_name():
    # Bug: ast.walk uses BFS, so top-level node found before nested even if nested appears first in source
    # Business logic: should return first occurrence in source order (nested class)
    code = '''
class Outer:
    class target:
        """Nested class docstring"""
def target():
    """Top-level function docstring"""
'''
    result = extract_docstring(code, "target")
    assert result == "Nested class docstring"


def test_extract_docstring_method_vs_toplevel_same_name():
    # Bug: ast.walk BFS finds top-level function before class method, even if method appears first in source
    # Business logic: should return first occurrence in source order (method)
    code = '''
class Foo:
    def target(self):
        """Method docstring"""
def target():
    """Function docstring"""
'''
    result = extract_docstring(code, "target")
    assert result == "Method docstring"


def test_extract_docstring_empty_node_name():
    # Boundary: empty node_name should not match any real function
    code = 'def real_func():\n    """doc"""\n'
    result = extract_docstring(code, "")
    assert result == ""


def test_extract_docstring_async_function():
    # Normal: async functions should be handled same as sync functions
    code = 'async def target():\n    """Async docstring"""\n'
    result = extract_docstring(code, "target")
    assert result == "Async docstring"


def test_extract_docstring_nested_function():
    # Normal: nested function should be found
    code = '''
def outer():
    def target():
        """Nested function docstring"""
'''
    result = extract_docstring(code, "target")
    assert result == "Nested function docstring"


def test_extract_docstring_empty_code():
    # Boundary: empty code string
    result = extract_docstring("", "target")
    assert result == ""

# === extract_imports ===
import pytest
from trinitycode.core.trinity.audit_flow.units.info import extract_imports


def test_extract_imports_relative_with_module_preserves_level():
    # Bug: from .foo import bar 丢失相对导入层级（node.level 被忽略），
    # 代码输出 "from foo import bar" 而非 "from .foo import bar"
    code = "from .foo import bar"
    result = extract_imports(code)
    assert result == ["from .foo import bar"]


def test_extract_imports_relative_without_module_not_dropped():
    # Bug: from . import foo 中 node.module 为 None，被 `and node.module` 条件过滤，
    # 整个导入语句被静默丢弃，返回 [] 而非 ["from . import foo"]
    code = "from . import foo"
    result = extract_imports(code)
    assert result == ["from . import foo"]


def test_extract_imports_multi_level_relative_preserves_dots():
    # Bug: from ..foo import bar 同样丢失层级，代码输出 "from foo import bar"
    code = "from ..foo import bar"
    result = extract_imports(code)
    assert result == ["from ..foo import bar"]

import pytest
from trinitycode.core.trinity.audit_flow.units.info import extract_imports


def test_extract_imports_relative_import_level_preserved():
    # Bug: from .foo import bar 丢失相对导入层级，输出 "from foo import bar" 而非 "from .foo import bar"
    # 业务逻辑：应保留相对导入的 dot 前缀，否则 patch 目标检查会误判为绝对导入
    code = "from .foo import bar"
    result = extract_imports(code)
    assert result == ["from .foo import bar"]


def test_extract_imports_from_dot_import_not_skipped():
    # Bug: from . import x 因 node.module 为 None 被整体跳过，漏掉 patch 目标
    # 业务逻辑：from . import x 是合法的相对导入，应被提取为 "from . import x"
    code = "from . import x"
    result = extract_imports(code)
    assert result == ["from . import x"]


def test_extract_imports_handles_non_syntax_errors():
    # Bug: 仅捕获 SyntaxError，null 字节等导致 ValueError 未处理，函数崩溃
    # 业务逻辑：无法解析的代码应返回空列表而非抛出异常
    code = "import os\x00"
    result = extract_imports(code)
    assert result == []

# === importable_names_from_code ===
import pytest
from trinitycode.core.trinity.audit_flow.units.info import importable_names_from_code


def test_importable_names_from_code_annassign():
    # Bug: ast.AnnAssign（带注解的赋值 x: int = 5）未被处理，
    # 业务上它是可导入的顶层常量，但函数返回 [] 漏掉了它。
    code = "x: int = 5\n"
    assert importable_names_from_code(code) == ["x"]


def test_importable_names_from_code_tuple_unpacking():
    # Bug: ast.Assign 的 targets 为 ast.Tuple 时（a, b = 1, 2），
    # 代码只识别 ast.Name 目标，解包出的 a 和 b 都被漏掉。
    code = "a, b = 1, 2\n"
    assert importable_names_from_code(code) == ["a", "b"]


def test_importable_names_from_code_syntax_error():
    # 边界/异常路径：语法错误的代码不应向上抛异常，应优雅返回空列表。
    code = "def f(:\n"
    assert importable_names_from_code(code) == []

import pytest
from trinitycode.core.trinity.audit_flow.units.info import importable_names_from_code


def test_importable_names_from_code_annassign_bug():
    # Bug: AnnAssign（带注解的赋值 `CONST: int = 42`）未被处理，
    # 业务逻辑上顶层带注解的常量同样可导入，应返回 ['CONST']
    code = "CONST: int = 42\n"
    result = importable_names_from_code(code)
    assert result == ["CONST"]


def test_importable_names_from_code_tuple_unpack_bug():
    # Bug: Assign 的 Tuple 目标（`a, b = 1, 2`）未展开，
    # 业务逻辑上 a 和 b 都是模块级可导入名字，应返回 ['a', 'b']
    code = "a, b = 1, 2\n"
    result = importable_names_from_code(code)
    assert result == ["a", "b"]


def test_importable_names_from_code_conditional_def_bug():
    # Bug: 顶层 try/except 块内定义的常量未被收集，
    # 业务逻辑上兜底定义的 X 仍是可导入名字，应返回 ['X']
    code = "try:\n    X = 1\nexcept ImportError:\n    X = 2\n"
    result = importable_names_from_code(code)
    assert result == ["X"]

# === is_nested_function ===
import pytest
from trinitycode.core.trinity.audit_flow.units.info import is_nested_function


def test_is_nested_function_method_in_class_not_nested():
    # Bug: ast.walk 遍历整棵树，会把类方法（定义在 ClassDef 内）误判为嵌套函数。
    # 业务逻辑：嵌套函数 = 直接定义在另一个函数内部；类方法定义在类内部，不是嵌套函数。
    code = """
class MyClass:
    def method(self):
        pass
"""
    assert is_nested_function(code, "method") == False


def test_is_nested_function_truly_nested():
    # 正常路径：函数直接定义在另一函数内部，应返回 True。
    code = """
def outer():
    def inner():
        pass
"""
    assert is_nested_function(code, "inner") == True


def test_is_nested_function_top_level_not_nested():
    # 边界：顶层函数不应被判定为嵌套函数。
    code = """
def top_func():
    pass
"""
    assert is_nested_function(code, "top_func") == False

import pytest
from trinitycode.core.trinity.audit_flow.units.info import is_nested_function

# Bug A: 方法定义在类内部而非函数内部，业务逻辑应返回 False，
# 但 top 集合只收集 tree.body 直接子级的 FunctionDef，类中的方法不在其中，
# ast.walk 仍能找到方法节点，导致错误返回 True。
def test_is_nested_function_method_in_class():
    code = """
class MyClass:
    def method(self):
        pass
"""
    assert is_nested_function(code, "method") == False

# Bug B: 模块级条件块中定义的函数不在函数内部，业务逻辑应返回 False，
# 但 top 集合只检查 tree.body 直接子节点，If 块内的函数被遗漏，
# ast.walk 找到后错误返回 True。
def test_is_nested_function_function_in_if_block():
    code = """
if True:
    def foo():
        pass
"""
    assert is_nested_function(code, "foo") == False

# 正常场景：真正嵌套在函数内部的函数应返回 True
def test_is_nested_function_true_nested():
    code = """
def outer():
    def inner():
        pass
"""
    assert is_nested_function(code, "inner") == True

# === scan_existing_tests ===
import pytest
from trinitycode.core.trinity.audit_flow.units.info import scan_existing_tests


def test_scan_existing_tests_recognizes_test_prefix_naming(tmp_path):
    # Bug: glob 模式 "*_test.py" 只匹配下划线后缀命名，漏掉 pytest 标准的 test_*.py 命名，
    # 导致大量已有测试未被识别，重复生成风险。业务逻辑：应同时识别 test_*.py 与 *_test.py。
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_security.py").write_text("def test_a(): pass\n")
    (tmp_path / "tests" / "unit_test.py").write_text("def test_b(): pass\n")

    result = scan_existing_tests(str(tmp_path))

    assert result == ["test_security.py", "unit_test.py"]


def test_scan_existing_tests_scans_subdirectories(tmp_path):
    # Bug: glob("*_test.py") 为非递归匹配，tests 子目录（如 tests/unit/）中的测试文件全部漏掉。
    # 业务逻辑：扫描项目已有测试应递归发现子目录中的测试文件。
    tests = tmp_path / "tests"
    sub = tests / "unit"
    sub.mkdir(parents=True)
    (tests / "top_test.py").write_text("def test_a(): pass\n")
    (sub / "nested_test.py").write_text("def test_b(): pass\n")

    result = scan_existing_tests(str(tmp_path))

    assert result == ["nested_test.py", "top_test.py"]


def test_scan_existing_tests_ignores_directories_matching_pattern(tmp_path):
    # Bug: Path.glob 会匹配目录，tests/ 下恰好存在名为 *_test.py 的目录时，
    # 会被误当作测试文件返回。业务逻辑：只应返回真正的测试文件，而非目录。
    tests = tmp_path / "tests"
    tests.mkdir()
    (tests / "real_test.py").write_text("def test_a(): pass\n")
    (tests / "fake_test.py").mkdir()

    result = scan_existing_tests(str(tmp_path))

    assert result == ["real_test.py"]

import pytest
from pathlib import Path
from trinitycode.core.trinity.audit_flow.units.info import scan_existing_tests

def test_scan_existing_tests_finds_test_prefix_pattern(tmp_path):
    # Bug: 只匹配 *_test.py，遗漏 pytest 标准的 test_*.py 命名约定
    # 业务逻辑：应同时识别 *_test.py 和 test_*.py 两种命名
    tests_dir = tmp_path / "tests"
    tests_dir.mkdir()
    (tests_dir / "test_foo.py").write_text("")
    (tests_dir / "bar_test.py").write_text("")
    result = scan_existing_tests(str(tmp_path))
    assert "test_foo.py" in result  # 业务期望：test_*.py 也应被发现
    assert "bar_test.py" in result

def test_scan_existing_tests_recursive_subdir(tmp_path):
    # Bug: glob("*_test.py") 非递归，遗漏子目录中的测试文件
    # 业务逻辑：应递归扫描 tests/ 下所有子目录
    tests_dir = tmp_path / "tests"
    sub_dir = tests_dir / "unit"
    sub_dir.mkdir(parents=True)
    (sub_dir / "baz_test.py").write_text("")
    result = scan_existing_tests(str(tmp_path))
    assert "baz_test.py" in result  # 业务期望：子目录文件也应被发现

def test_scan_existing_tests_empty_tests_dir(tmp_path):
    # 边界：tests/ 目录存在但为空时返回空列表
    tests_dir = tmp_path / "tests"
    tests_dir.mkdir()
    result = scan_existing_tests(str(tmp_path))
    assert result == []

# === infer_module_path ===
import pytest
from pathlib import Path
from unittest.mock import patch
from trinitycode.core.trinity.audit_flow.units.info import infer_module_path


def test_infer_module_path_init_py_src_layout(tmp_path):
    # Bug: __init__.py in src layout produces "mypkg.__init__" instead of "mypkg"
    # Business logic: __init__.py represents the package itself, not a submodule
    src_pkg = tmp_path / "src" / "mypkg"
    src_pkg.mkdir(parents=True)
    init_file = src_pkg / "__init__.py"
    init_file.touch()
    (tmp_path / "pyproject.toml").touch()

    module_path, project_root = infer_module_path(str(init_file))
    assert module_path == "mypkg"
    assert project_root == str(tmp_path)


def test_infer_module_path_init_py_flat_layout(tmp_path):
    # Bug: __init__.py in flat layout produces "mypkg.__init__" instead of "mypkg"
    # Business logic: __init__.py represents the package itself, not a submodule
    pkg_dir = tmp_path / "mypkg"
    pkg_dir.mkdir(parents=True)
    init_file = pkg_dir / "__init__.py"
    init_file.touch()
    (tmp_path / "pyproject.toml").touch()

    module_path, project_root = infer_module_path(str(init_file))
    assert module_path == "mypkg"
    assert project_root == str(tmp_path)


def test_infer_module_path_src_layout_no_pyproject(tmp_path):
    # Bug: src layout without pyproject.toml returns fp.parent (src/pkg) as
    # project_root instead of parent of src (tmp_path)
    src_pkg = tmp_path / "src" / "pkg"
    src_pkg.mkdir(parents=True)
    mod_file = src_pkg / "mod.py"
    mod_file.touch()

    with patch.object(Path, "exists", return_value=False):
        module_path, project_root = infer_module_path(str(mod_file))

    assert module_path == "pkg.mod"
    assert project_root == str(tmp_path)


def test_infer_module_path_pyi_extension(tmp_path):
    # Bug: [:-3] blindly strips 3 chars; for .pyi files it strips "ypi"
    # leaving a trailing dot: "pkg.mod." instead of "pkg.mod"
    src_pkg = tmp_path / "src" / "pkg"
    src_pkg.mkdir(parents=True)
    mod_file = src_pkg / "mod.pyi"
    mod_file.touch()
    (tmp_path / "pyproject.toml").touch()

    module_path, project_root = infer_module_path(str(mod_file))
    assert module_path == "pkg.mod"
    assert project_root == str(tmp_path)


def test_infer_module_path_no_extension(tmp_path):
    # Bug: [:-3] strips 3 chars even when file has no .py extension
    # src/pkg/mod -> "pkg.mod"[:-3] = "pkg" (loses "mod")
    src_pkg = tmp_path / "src" / "pkg"
    src_pkg.mkdir(parents=True)
    mod_file = src_pkg / "mod"
    mod_file.touch()
    (tmp_path / "pyproject.toml").touch()

    module_path, project_root = infer_module_path(str(mod_file))
    assert module_path == "pkg.mod"
    assert project_root == str(tmp_path)

import pytest
from unittest.mock import patch
from pathlib import Path
from trinitycode.core.trinity.audit_flow.units.info import infer_module_path

def test_infer_module_path_init_py_src_layout():
    # Bug: __init__.py in src layout → "pkg.__init__" instead of "pkg"
    # Business logic: __init__.py should map to its containing package, not "pkg.__init__"
    with patch("pathlib.Path.exists", return_value=False):
        result = infer_module_path("src/pkg/__init__.py")
        assert result[0] == "pkg"

def test_infer_module_path_init_py_flat_layout(tmp_path):
    # Bug: __init__.py in flat layout → "pkg.__init__" instead of "pkg"
    # Business logic: __init__.py should map to its containing package
    # （真实 tmp 项目——patch side_effect 收不到 self 的 mock 语义不可靠）
    pkg_dir = tmp_path / "pkg"
    pkg_dir.mkdir()
    (pkg_dir / "__init__.py").touch()
    (tmp_path / "pyproject.toml").touch()

    module_path, project_root = infer_module_path(str(pkg_dir / "__init__.py"))
    assert module_path == "pkg"
    assert project_root == str(tmp_path)

def test_infer_module_path_non_py_extension_src():
    # Bug: [:-3] blindly strips 3 chars assuming .py; .pyi file → "pkg.mod." instead of "pkg.mod"
    with patch("pathlib.Path.exists", return_value=False):
        result = infer_module_path("src/pkg/mod.pyi")
        assert result[0] == "pkg.mod"

# === extract_classes ===
import ast
import pytest
from trinitycode.core.trinity.audit_flow.units.info import extract_classes
from trinitycode.core.trinity.test_dispatcher import FileInfo


# Bug 1: Python 分支只遍历 tree.body（顶层 ClassDef），嵌套在函数/条件/其他类中的类被遗漏。
# 业务逻辑：extract_classes 应提取代码中所有类，包括嵌套在其他结构中的类。
def test_extract_classes_nested_class_in_function():
    code = """
def outer():
    class Inner:
        def method(self):
            pass
"""
    info = FileInfo(path="x.py", language="python", classes=[])
    result = extract_classes(code, info)
    # 业务期望：Inner 类应被提取到
    assert len(result) == 1
    assert result[0]["name"] == "Inner"


def test_extract_classes_nested_class_in_if_block():
    code = """
if True:
    class ConditionalClass:
        def do_something(self):
            pass
"""
    info = FileInfo(path="x.py", language="python", classes=[])
    result = extract_classes(code, info)
    # 业务期望：ConditionalClass 应被提取到
    assert len(result) == 1
    assert result[0]["name"] == "ConditionalClass"


def test_extract_classes_nested_class_in_try_block():
    code = """
try:
    class SafeClass:
        pass
except Exception:
    pass
"""
    info = FileInfo(path="x.py", language="python", classes=[])
    result = extract_classes(code, info)
    # 业务期望：SafeClass 应被提取到
    assert len(result) == 1
    assert result[0]["name"] == "SafeClass"


# Bug 2: 非 Python 分支中 info.classes 为 None 时会崩溃（TypeError）。
# 业务逻辑：info.classes 为 None 时应返回空列表。
def test_extract_classes_non_python_classes_none():
    code = "class Foo {}"
    info = FileInfo(path="x.py", language="java", classes=None)
    result = extract_classes(code, info)
    assert result == []


# Bug 3: 非 Python 分支中 class 条目为 None 时 c.get() 会崩溃。
# 业务逻辑：应跳过 None 条目。
def test_extract_classes_non_python_class_entry_none():
    code = "class Foo {}"
    info = FileInfo(path="x.py", language="java", classes=[None, {"name": "Bar", "methods": []}])
    result = extract_classes(code, info)
    # 业务期望：只提取 Bar，跳过 None
    assert len(result) == 1
    assert result[0]["name"] == "Bar"


# Bug 4: Python 分支语法错误时直接返回空列表，忽略了 info.classes 中的类信息。
# 业务逻辑：语法错误时应回退到 info.classes。
def test_extract_classes_python_syntax_error_ignores_info_classes():
    code = "def foo(:"  # syntax error
    info = FileInfo(path="x.py", language="python", classes=[{"name": "Fallback", "methods": []}])
    result = extract_classes(code, info)
    # 业务期望：应回退到 info.classes
    assert len(result) == 1
    assert result[0]["name"] == "Fallback"


def test_extract_classes_python_empty_code():
    code = ""
    info = FileInfo(path="x.py", language="python", classes=[])
    result = extract_classes(code, info)
    assert result == []


# Bug 5: 非 Python 分支截断标记 "# ...（已截断）" 是 Python 注释语法，
# 对 Java/C 等语言无效。业务逻辑：应使用语言无关的截断标记。
def test_extract_classes_non_python_truncation_marker_invalid_for_java():
    code = "x" * 20001
    info = FileInfo(path="x.py", language="java", classes=[{"name": "BigClass", "methods": []}])
    result = extract_classes(code, info)
    assert len(result) == 1
    source = result[0]["source"]
    # 业务期望：截断标记不应是 Python 注释语法
    assert "# ...（已截断）" not in source


def test_extract_classes_non_python_truncation_boundary():
    # 恰好 20000 字符，不应截断
    code = "x" * 20000
    info = FileInfo(path="x.py", language="java", classes=[{"name": "BoundaryClass", "methods": []}])
    result = extract_classes(code, info)
    assert len(result) == 1
    assert result[0]["source"] == code
    assert "截断" not in result[0]["source"]


# Bug 6: Python 分支方法签名格式对 async 方法缺少 "async" 前缀。
# 业务逻辑：async 方法应格式化为 "async def name(args)"。
def test_extract_classes_python_async_method():
    code = """
class AsyncClass:
    async def fetch(self, url):
        pass
"""
    info = FileInfo(path="x.py", language="python", classes=[])
    result = extract_classes(code, info)
    assert len(result) == 1
    methods = result[0]["methods"]
    assert len(methods) == 1
    # 业务期望：async 方法应有 "async def" 前缀
    assert methods[0].startswith("async def fetch")


def test_extract_classes_python_method_signature_format():
    code = """
class MyClass:
    def method(self, x, y=10, *args, **kwargs):
        pass
"""
    info = FileInfo(path="x.py", language="python", classes=[])
    result = extract_classes(code, info)
    assert len(result) == 1
    methods = result[0]["methods"]
    assert len(methods) == 1
    # 业务期望：方法签名应包含完整参数
    assert "self" in methods[0]
    assert "x" in methods[0]
    assert "y=10" in methods[0]
    assert "*args" in methods[0]
    assert "**kwargs" in methods[0]


def test_extract_classes_python_nested_function_in_method():
    code = """
class Outer:
    def outer_method(self):
        def inner_helper():
            pass
        return inner_helper
"""
    info = FileInfo(path="x.py", language="python", classes=[])
    result = extract_classes(code, info)
    assert len(result) == 1
    methods = result[0]["methods"]
    # 业务期望：只提取直接方法，不提取嵌套函数
    assert len(methods) == 1
    assert "outer_method" in methods[0]
    assert "inner_helper" not in methods[0]


# Bug 7: 非 Python 分支 bases 始终为空字符串，但 info.classes 条目可能包含 bases 信息。
# 业务逻辑：应使用 info.classes 中的 bases 信息。
def test_extract_classes_non_python_missing_bases():
    code = "class Foo extends Bar {}"
    info = FileInfo(path="x.py", language="java", classes=[{"name": "Foo", "bases": "Bar", "methods": []}])
    result = extract_classes(code, info)
    assert len(result) == 1
    # 业务期望：bases 应从 info.classes 中提取
    assert result[0]["bases"] == "Bar"


# Bug 8: 非 Python 分支 docstring 始终为空字符串，但 info.classes 条目可能包含 docstring。
# 业务逻辑：应使用 info.classes 中的 docstring 信息。
def test_extract_classes_non_python_docstring_missing():
    code = "class Foo {}"
    info = FileInfo(path="x.py", language="java", classes=[{"name": "Foo", "methods": [], "docstring": "A foo class"}])
    result = extract_classes(code, info)
    assert len(result) == 1
    # 业务期望：docstring 应从 info.classes 中提取
    assert result[0]["docstring"] == "A foo class"


# Bug 9: 非 Python 分支中 class 条目缺少 "name" 键时，仍添加空名称的类。
# 业务逻辑：应跳过没有 name 的类条目。
def test_extract_classes_non_python_missing_name_skipped():
    code = "class Foo {}"
    info = FileInfo(path="x.py", language="java", classes=[{"methods": []}, {"name": "Valid", "methods": []}])
    result = extract_classes(code, info)
    # 裁决（2026-12-22）：与 missing_name_key 矛盾——定容错语义：缺 name
    # 生成空串条目（回退路径容错），不跳过
    assert len(result) == 2
    assert result[0]["name"] == ""
    assert result[1]["name"] == "Valid"


def test_extract_classes_non_python_empty_classes():
    code = "class Foo {}"
    info = FileInfo(path="x.py", language="java", classes=[])
    result = extract_classes(code, info)
    assert result == []


def test_extract_classes_python_mixed_class_body():
    code = """
class Mixed:
    class_var = 42

    def method_a(self):
        pass

    CONSTANT = "hello"
"""
    info = FileInfo(path="x.py", language="python", classes=[])
    result = extract_classes(code, info)
    assert len(result) == 1
    methods = result[0]["methods"]
    assert len(methods) == 1
    assert "method_a" in methods[0]

import ast
import pytest
from types import SimpleNamespace

from trinitycode.core.trinity.audit_flow.units.info import extract_classes


def test_extract_classes_null_byte_source_returns_empty():
    # Bug: 只捕获 SyntaxError；含 null 字节的源码 ast.parse 抛 ValueError，
    # 未捕获直接向上传播。业务逻辑：无法解析的源码应优雅返回 []。
    code = "class C:\n\x00    pass\n"
    info = SimpleNamespace(language="python", classes=[])
    result = extract_classes(code, info)
    assert result == []


def test_extract_classes_nested_class_inside_class_extracted():
    # Bug: 只遍历 tree.body，类体内嵌套的类既不进外层 methods 也不单独成条目。
    # 业务逻辑：应提取"每个类"，Inner 应作为独立条目返回。
    code = "class Outer:\n    class Inner:\n        pass\n"
    info = SimpleNamespace(language="python", classes=[])
    result = extract_classes(code, info)
    assert result == [
        {
            "name": "Outer",
            "bases": "",
            "methods": [],
            "source": "class Outer:\n    class Inner:\n        pass",
            "docstring": "",
        },
        {
            "name": "Inner",
            "bases": "",
            "methods": [],
            "source": "class Inner:\n        pass",
            "docstring": "",
        },
    ]


def test_extract_classes_non_python_methods_none():
    # Bug: c.get("methods", []) 在 key 存在但值为 None 时返回 None，
    # 列表推导迭代 None 抛 TypeError。业务逻辑：methods 为 None 应视为空列表。
    info = SimpleNamespace(language="java", classes=[{"name": "Foo", "methods": None}])
    code = "class Foo {}"
    result = extract_classes(code, info)
    assert result == [
        {
            "name": "Foo",
            "bases": "",
            "methods": [],
            "source": "class Foo {}",
            "docstring": "",
        }
    ]


def test_extract_classes_non_python_missing_name_key():
    # 边界：scan_file 结果缺 name 键时，c.get("name", "") 兜底为空串，
    # 类条目仍应生成（回退路径容错）。
    info = SimpleNamespace(language="java", classes=[{"methods": ["a"]}])
    code = "class Foo {}"
    result = extract_classes(code, info)
    assert result == [
        {
            "name": "",
            "bases": "",
            "methods": ["def a(...)"],
            "source": "class Foo {}",
            "docstring": "",
        }
    ]


def test_extract_classes_non_python_truncation_marker():
    # 边界：源码超 20000 字符应截断并追加标记；恰好 20000 字符不截断。
    long_code = "x = 1\n" * 4000  # 24000 字符
    info = SimpleNamespace(language="java", classes=[{"name": "Big", "methods": []}])
    result = extract_classes(long_code, info)
    # 截断标记是语言中立的（不是 Python 注释语法——Java 是 //）
    expected_source = long_code[:20000] + "\n…（已截断）"
    assert result == [
        {
            "name": "Big",
            "bases": "",
            "methods": [],
            "source": expected_source,
            "docstring": "",
        }
    ]

    # 恰好 20000 字符：不截断
    exact_code = "a" * 20000
    result2 = extract_classes(exact_code, info)
    assert result2[0]["source"] == exact_code


def test_extract_classes_python_async_method_signature():
    # Bug: methods 签名用 ast.unparse(m.args) 生成，丢失 async 前缀和返回注解，
    # async 方法与 def 方法签名无法区分。业务逻辑：完整签名应含 async 与 -> 注解。
    code = "class C:\n    async def fetch(self, url: str) -> dict:\n        pass\n"
    info = SimpleNamespace(language="python", classes=[])
    result = extract_classes(code, info)
    assert result == [
        {
            "name": "C",
            "bases": "",
            "methods": ["async def fetch(self, url: str) -> dict"],
            "source": "class C:\n    async def fetch(self, url: str) -> dict:\n        pass",
            "docstring": "",
        }
    ]
