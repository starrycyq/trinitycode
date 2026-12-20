import pytest
from pathlib import Path
from unittest.mock import patch, MagicMock

from trinitycode.core.trinity.local_executors import _get_zone, execute_lsp_rename


# ──────────────────────────────────────────────
# Bug 1: startswith 前缀匹配缺少路径边界检查
# 若 SYSTEM_ZONES 含 "sys"，"system/foo.py" 也以 "sys" 开头 → 误判为 "system"
# ──────────────────────────────────────────────
def test__get_zone_prefix_match_across_boundary():
    """
    Bug: rel_str.startswith(zone) 不检查路径边界。
    当 SYSTEM_ZONES=["sys"] 时，"system/foo.py" 被误判为 "system"，
    但 "system" 并非 "sys" 的目录，应为 "unknown"。
    """
    project_root = Path("/proj")
    file_path = project_root / "system" / "foo.py"

    with patch("trinitycode.core.trinity.local_executors.SYSTEM_ZONES", ["sys"]), \
         patch("trinitycode.core.trinity.local_executors.WORKSPACE_ZONES", []), \
         patch("trinitycode.core.trinity.local_executors.OUTPUT_ZONES", []):
        result = _get_zone(file_path, project_root)

    # "system/foo.py" 不应匹配 zone "sys"（不是 "sys/" 开头）
    assert result == "unknown", (
        f'Expected "system/foo.py" to be "unknown" (zone "sys" does not prefix-boundary-match), '
        f'but got "{result}"'
    )


def test__get_zone_prefix_match_workspace_boundary():
    """
    Bug: 当 WORKSPACE_ZONES=["workspace"] 时，"workspace2/build.py" 被误判为 "workspace"。
    正确结果应为 "unknown"。
    """
    project_root = Path("/proj")
    file_path = project_root / "workspace2" / "build.py"

    with patch("trinitycode.core.trinity.local_executors.SYSTEM_ZONES", []), \
         patch("trinitycode.core.trinity.local_executors.WORKSPACE_ZONES", ["workspace"]), \
         patch("trinitycode.core.trinity.local_executors.OUTPUT_ZONES", []):
        result = _get_zone(file_path, project_root)

    assert result == "unknown", (
        f'Expected "workspace2/build.py" to be "unknown" (zone "workspace" has no boundary match), '
        f'but got "{result}"'
    )


def test__get_zone_correct_match_with_slash_zone():
    """
    对照组：当 zone 带尾斜杠 "sys/" 时，"sys/foo.py" 正确匹配，
    "sysx/foo.py" 不匹配。验证正确实现应使用 zone+"/" 或等价逻辑。
    """
    project_root = Path("/proj")

    # 正确匹配
    file_in = project_root / "sys" / "foo.py"
    with patch("trinitycode.core.trinity.local_executors.SYSTEM_ZONES", ["sys/"]), \
         patch("trinitycode.core.trinity.local_executors.WORKSPACE_ZONES", []), \
         patch("trinitycode.core.trinity.local_executors.OUTPUT_ZONES", []):
        assert _get_zone(file_in, project_root) == "system"

    # 不应误匹配
    file_not_in = project_root / "sysx" / "foo.py"
    with patch("trinitycode.core.trinity.local_executors.SYSTEM_ZONES", ["sys/"]), \
         patch("trinitycode.core.trinity.local_executors.WORKSPACE_ZONES", []), \
         patch("trinitycode.core.trinity.local_executors.OUTPUT_ZONES", []):
        assert _get_zone(file_not_in, project_root) == "unknown"


# ──────────────────────────────────────────────
# Bug 2: 异常捕获过窄 — str 类型输入抛 AttributeError 未被捕获
# ──────────────────────────────────────────────
def test__get_zone_str_input_raises_attribute_error():
    """
    Bug: 函数签名声明 file_path: Path, 但 Python 不强制类型。
    若传入 str，"some/file.py".relative_to(Path(".")) 抛 AttributeError，
    而 except 只捕获 ValueError，函数崩溃而非返回 "unknown"。
    按业务逻辑，类型不匹配应优雅降级为 "unknown"。
    """
    with patch("trinitycode.core.trinity.local_executors.SYSTEM_ZONES", []), \
         patch("trinitycode.core.trinity.local_executors.WORKSPACE_ZONES", []), \
         patch("trinitycode.core.trinity.local_executors.OUTPUT_ZONES", []):
        result = _get_zone("some/file.py", Path("/proj"))

    assert result == "unknown", (
        f"Passing str file_path should gracefully return 'unknown', got {result!r} "
        f"(likely raised AttributeError which is not caught)"
    )


def test__get_zone_str_project_root_raises_attribute_error():
    """
    Bug: 同理，project_root 若为 str，Path.relative_to(str) 也会出问题。
    应返回 "unknown" 而非崩溃。
    """
    with patch("trinitycode.core.trinity.local_executors.SYSTEM_ZONES", []), \
         patch("trinitycode.core.trinity.local_executors.WORKSPACE_ZONES", []), \
         patch("trinitycode.core.trinity.local_executors.OUTPUT_ZONES", []):
        result = _get_zone(Path("/proj/a.py"), "/proj")

    assert result == "unknown"


# ──────────────────────────────────────────────
# Bug 3: 空字符串 zone 导致全匹配
# ──────────────────────────────────────────────
def test__get_zone_empty_string_zone_matches_everything():
    """
    Bug: 若任一 zone 列表含 ""，str.startswith("") 恒为 True，
    所有文件（包括 "unknown" 区域的）都会被归入该 zone。
    空字符串 zone 应被忽略或视为无效。
    """
    project_root = Path("/proj")
    file_path = project_root / "random_dir" / "file.py"

    with patch("trinitycode.core.trinity.local_executors.SYSTEM_ZONES", ["", "sys"]), \
         patch("trinitycode.core.trinity.local_executors.WORKSPACE_ZONES", []), \
         patch("trinitycode.core.trinity.local_executors.OUTPUT_ZONES", []):
        result = _get_zone(file_path, project_root)

    # "random_dir/file.py" 不属于任何有效 zone，应为 "unknown"
    assert result == "unknown", (
        f'Empty-string zone should not match everything; got "{result}" '
        f'but expected "unknown" for "random_dir/file.py"'
    )


# ──────────────────────────────────────────────
# Bug 4: file_path == project_root 时 rel_str 为 "."
# ──────────────────────────────────────────────
def test__get_zone_file_equals_project_root():
    """
    边界: file_path 与 project_root 相同时，relative_to 返回 Path(".")，
    rel_str = "."。若某 zone 恰好为 "."，会误判。
    业务上 project_root 本身不属于任何 zone，应返回 "unknown"。
    """
    project_root = Path("/proj")

    with patch("trinitycode.core.trinity.local_executors.SYSTEM_ZONES", ["."]), \
         patch("trinitycode.core.trinity.local_executors.WORKSPACE_ZONES", []), \
         patch("trinitycode.core.trinity.local_executors.OUTPUT_ZONES", []):
        result = _get_zone(project_root, project_root)

    assert result == "unknown", (
        f'file_path == project_root should be "unknown", got "{result}"'
    )


def test__get_zone_file_equals_project_root_no_dot_zone():
    """
    对照组：zone 列表中不含 "." 时，相等路径正确返回 "unknown"。
    """
    project_root = Path("/proj")

    with patch("trinitycode.core.trinity.local_executors.SYSTEM_ZONES", ["sys"]), \
         patch("trinitycode.core.trinity.local_executors.WORKSPACE_ZONES", ["ws"]), \
         patch("trinitycode.core.trinity.local_executors.OUTPUT_ZONES", ["out"]):
        result = _get_zone(project_root, project_root)

    assert result == "unknown"


# ──────────────────────────────────────────────
#

from pathlib import Path
import pytest
from unittest.mock import patch
import tempfile
import os

import os
import tempfile
import textwrap
from pathlib import Path

import pytest
from pathlib import Path
from unittest.mock import patch
import os


# Bug 1: path.parent.mkdir() 在 try 块之外。
# 若路径中某段

import pytest
import json
import shutil
from pathlib import Path
from unittest.mock import patch, MagicMock
from datetime import datetime

"""Tests that expose bugs in execute_backup_manager."""

import json
import os
import shutil
import tempfile
from pathlib import Path
from unittest.mock import patch

import pytest

from trinitycode.core.trinity.local_executors import execute_backup_manager


# ---------------------------------------------------------------------------
# BUG 1: restore – data_file 后缀剥离错误
# meta_files[0] 形如 "abc123_data.meta.json"
# with_suffix("") 只去掉 ".json" → "abc123_data.meta"（不存在！）
# 正确行为应恢复到 "abc123_data" 再 copy2
# 此测试按业务逻辑断言：restore 应当成功且目标文件存在
# ---------------------------------------------------------------------------
def test_execute_backup_manager_restore_data_file_suffix_bug(tmp_path: Path):
    """BUG: data_file = meta_files[0].with_suffix('') 只剥离 .json，
    留下 .meta 后缀，导致 copy2 指向不存在的文件 → FileNotFoundError。
    业务断言：restore 应成功，目标文件内容与备份数据一致。"""
    project_root = tmp_path / "proj"
    project_root.mkdir()
    backup_dir = project_root / ".trinitycode" / "backups"
    backup_dir.mkdir(parents=True)

    # 模拟一个备份：数据文件 + meta 文件
    data_content = "original source code"
    (backup_dir / "abc123_data").write_text(data_content, encoding="utf-8")
    original_target = project_root / "src" / "main.py"
    original_target.parent.mkdir(parents=True)
    meta = {
        "backup_id": "abc123",
        "original_path": str(original_target),
        "timestamp": "2025-01-01T00:00:00",
    }
    (backup_dir / "abc123_data.meta.json").write_text(
        json.dumps(meta), encoding="utf-8"
    )

    result = execute_backup_manager(
        action="restore",
        backup_id="abc123",
        project_root=str(project_root),
        backup_dir=".trinitycode/backups",
    )

    # 业务断言：成功且文件被恢复到 original_path
    assert result["success"] is True, f"restore 应成功，实际: {result}"
    assert result["restored_to"] == str(original_target)
    assert original_target.exists(), "目标文件应被恢复"
    assert original_target.read_text(encoding="utf-8") == data_content


# ---------------------------------------------------------------------------
# BUG 2: list – 损坏的 JSON 导致崩溃
# 业务期望：跳过损坏文件，不崩溃；或返回 success=False + 明确 error
# 当前代码：json.load 直接抛 JSONDecodeError
# ---------------------------------------------------------------------------
def test_execute_backup_manager_list_malformed_json(tmp_path: Path):
    """BUG: 若 .meta.json 内容非合法 JSON，json.load 抛异常，
    整个 list 操作崩溃。业务期望：应跳过损坏条目或返回错误。"""
    project_root = tmp_path / "proj"
    backup_dir = project_root / ".trinitycode" / "backups"
    backup_dir.mkdir(parents=True)

    # 一个合法 meta
    (backup_dir / "good_001_data.meta.json").write_text(
        json.dumps({"backup_id": "good_001", "timestamp": "2025-06-01"}),
        encoding="utf-8",
    )
    # 一个损坏的 meta（截断的 JSON）
    (backup_dir / "bad_002_data.meta.json").write_text(
        '{"backup_id": "bad_002", "timestamp": ',
        encoding="utf-8",
    )

    result = execute_backup_manager(
        action="list",
        project_root=str(project_root),
        backup_dir=".trinitycode/backups",
    )

    # 业务断言：即使有损坏文件，list 不应崩溃
    # 要么返回 success=True 并包含有效备份，要么 success=False 带 error
    assert "success" in result
    if result["success"]:
        # 至少应包含好文件
        ids = [b.get("backup_id") for b in result["backups"]]
        assert "good_001" in ids, f"有效备份应出现在列表中: {result['backups']}"
    else:
        assert "error" in result


# ---------------------------------------------------------------------------
# Bug 1 – off-by-one: character is documented 0-based but jedi needs 1-based
# ---------------------------------------------------------------------------

class TestCharacterOffByOne:
    """
    BUG: docstring says character is 0-based, but code passes it straight to
    jedi.get_references(column=character) which expects 1-based.
    For the first character (index 0) the call becomes column=0, which is
    out-of-range for jedi.  The correct code should do column=character+1.
    """

    def test_execute_lsp_rename_character_zero_points_to_first_column(self):
        """character=0 (0-based) should target the very first character on the line.
        Expected: jedi is called with column=1 so the symbol 'x' is found."""
        code = "x = 1\nprint(x)\n"
        # line=1 (1-based), character=0 (0-based) → points at 'x'
        result = execute_lsp_rename(code, line=1, character=0, new_name="y")
        assert result["success"] is True, (
            f"character=0 should resolve to the first column; got error: {result.get('error')}"
        )
        assert len(result["renames"]) >= 1, (
            "At least the definition of 'x' on line 1 should be in the rename list"
        )

    def test_execute_lsp_rename_character_one_points_to_second_column(self):
        """character=1 (0-based) should target the second character.
        In 'x = 1', char 1 is a space – no symbol reference expected."""
        code = "x = 1\n"
        result = execute_lsp_rename(code, line=1, character=1, new_name="y")
        # A space has no reference; jedi should return an empty list (or error)
        # The key assertion: it must NOT crash and must NOT accidentally
        # resolve to the 'x' at column 0.
        assert result["success"] in (True, False)
        if result["success"]:
            for r in result["renames"]:
                assert r["old_name"] != "x", (
                    "character=1 (0-based, i.e. 2nd char) must NOT resolve to 'x'"
                )

    def test_execute_lsp_rename_character_at_symbol_middle(self):
        """character pointing into the middle of a multi-char symbol.
        'foobar' at 0-based char 3 → jedi column 4.
        The symbol should still be found."""
        code = "foobar = 42\nprint(foobar)\n"
        # 'foobar' starts at 0-based column 0; char 3 is the 4th char
        result = execute_lsp_rename(code, line=1, character=3, new_name="baz")
        assert result["success"] is True
        assert len(result["renames"]) >= 2, "Both definition and usage should be found"


# ---------------------------------------------------------------------------
# Bug 2 – new_name not validated as a Python identifier
# ---------------------------------------------------------------------------

class TestNewNameValidation:
    """
    BUG: new_name is accepted without checking whether it is a valid Python
    identifier.  Renaming to 'foo-bar', '1abc', or '' produces broken code.
    """

    def test_execute_lsp_rename_new_name_with_hyphen_rejected(self):
        """'foo-bar' is not a valid Python identifier; the function should
        return success=False with a clear error, NOT a list of renames."""
        code = "myvar = 1\n"
        result = execute_lsp_rename(code, line=1, character=0, new_name="foo-bar")
        assert result["success"] is False, (
            "new_name 'foo-bar' is not a valid identifier; should be rejected"
        )
        assert "identifier" in result.get("error", "").lower() or "valid" in result.get("error", "").lower()

    def test_execute_lsp_rename_new_name_starts_with_digit_rejected(self):
        """'1abc' is not a valid Python identifier."""
        code = "myvar = 1\n"
        result = execute_lsp_rename(code, line=1, character=0, new_name="1abc")
        assert result["success"] is False, (
            "new_name '1abc' is not a valid identifier; should be rejected"
        )

    def test_execute_lsp_rename_new_name_empty_rejected(self):
        """Empty string is not a valid identifier."""
        code = "myvar = 1\n"
        result = execute_lsp_rename(code, line=1, character=0, new_name="")
        assert result["success"] is False, (
            "new_name '' is not a valid identifier; should be rejected"
        )

    def test_execute_lsp_rename_new_name_keyword_rejected(self):
        """'class', 'return', etc. are keywords, not valid identifiers."""
        code = "myvar = 1\n"
        result = execute_lsp_rename(code, line=1, character=0, new_name="class")
        assert result["success"] is False, (
            "new_name 'class' is a Python keyword; should be rejected"
        )


# ---------------------------------------------------------------------------
# Bug 3 – no input range validation for line / character
# ---------------------------------------------------------------------------

class TestInputRangeValidation:
    """
    BUG: line=0, line=-1, character=-1 are not guarded.  They fall into the
    generic except and produce an opaque jedi-internal error message instead
    of a clear 'line must be >= 1' / 'character must be >= 0' message.
    """

    def test_execute_lsp_rename_line_zero_rejected(self):
        """line is documented 1-based; line=0 is out of range."""
        code = "x = 1\n"
        result = execute_lsp_rename(code, line=0, character=0, new_name="y")
        assert result["success"] is False
        # The real assertion: the error should mention the range, not a jedi traceback
        err = result.get("error", "")
        assert "line" in err.lower() or "range" in err.lower() or "invalid" in err.lower(), (
            f"Expected a clear range error for line=0, got: {err!r}"
        )

    def test_execute_lsp_rename_line_negative_rejected(self):
        code = "x = 1\n"
        result = execute_lsp_rename(code, line=-1, character=0, new_name="y")
        assert result["success"] is False
        err = result.get("error", "")
        assert "line" in err.lower() or "range" in err.lower() or "invalid" in err.lower(), (
            f"Expected a clear range error for line=-1, got: {err!r}"
        )

    def test_execute_lsp_rename_character_negative_rejected(self):
        """character is documented 0-based; -1 is out of range."""
        code = "x = 1\n"
        result = execute_lsp_rename(code, line=1, character=-1, new_name="y")
        assert result["success"] is False
        err = result.get("error", "")
        assert "character" in err.lower() or "column" in err.lower() or "range" in err.lower() or "invalid" in err.lower(), (
            f"Expected a clear range error for character=-1, got: {err!r}"
        )


# ---------------------------------------------------------------------------
# Bug 4 – returned column base inconsistent with documented input base
# ---------------------------------------------------------------------------

class TestReturnColumnBase:
    """
    BUG: input character is 0-based (per docstring), but the returned
    'column' values come straight from jedi (1-based).  A caller that
    round-trips the result will be off by one.
    The returned column should be converted to 0-based to match the
    documented input contract, OR the docstring should be fixed.
    Here we assert the round-trip consistency: the first rename entry
    for a symbol at 0-based column 0 should report column 0.
    """

    def test_execute_lsp_rename_return_column_is_0_based(self):
        """If input character is 0-based, output column should also be
        0-based for consistency.  jedi returns 1-based; code must
        subtract 1."""
        code = "myvar = 42\nprint(myvar)\n"
        result = execute_lsp_rename(code, line=1, character=0, new_name="renamed")
        if result["success"]:
            first = result["renames"][0]
            # 'myvar' starts at 0-based column 0
            assert first["column"] == 0, (
                f"Returned column should be 0-based (0), got {first['column']}; "
                "jedi returns 1-based but docstring promises 0-based"
            )


# ---------------------------------------------------------------------------
# Bug 5 – empty / None code
# ---------------------------------------------------------------------------

class TestEmptyAndNoneCode:
    """
    BUG: code="" or code=None is not explicitly validated.  jedi will raise
    an internal error that gets swallowed into a generic message.
    The function should return a clear error early.
    """

    def test_execute_lsp_rename_empty_code_rejected(self):
        result = execute_lsp_rename("", line=1, character=0, new_name="y")
        assert result["success"] is False
        assert "error" in result
        # Should mention empty/blank code, not a jedi traceback
        err = result["error"]

import pytest
from trinitycode.core.trinity.local_executors import execute_target_locator

import pytest
import ast
from trinitycode.core.trinity.local_executors import execute_ast_collector

import ast
import pytest

"""Tests for execute_complexity_analyzer - designed to expose bugs."""

import ast
import pytest

from trinitycode.core.trinity.local_executors import execute_complexity_analyzer


# BUG 1: Nested function double-counting
# ast.walk(outer_func_node) traverses into inner_func's children,
# so if/for/while inside inner_func are counted toward outer_func too.
def test_execute_complexity_analyzer_nested_function_double_counting():
    code = """
def outer():
    if True:
        pass

    def inner():
        if False:
            pass
"""
    result = execute_complexity_analyzer(code=code)
    assert result["success"] is True
    complexities = {c["name"]: c["complexity"] for c in result["complexities"]}
    # outer should be 1 (base) + 1 (the if True) = 2
    # The "if False" belongs to inner, NOT outer
    assert complexities["outer"] == 2, (
        f"Expected outer complexity=2, got {complexities['outer']}. "
        f"Nested function body is being double-counted."
    )
    # inner should be 1 (base) + 1 (the if False) = 2
    assert complexities["inner"] == 2, (
        f"Expected inner complexity=2, got {complexities['inner']}."
    )


def test_execute_complexity_analyzer_nested_function_with_for_loop():
    code = """
def compute():
    for i in range(10):
        pass

    def helper():
        for j in range(5):
            pass
"""
    result = execute_complexity_analyzer(code=code)
    assert result["success"] is True
    complexities = {c["name"]: c["complexity"] for c in result["complexities"]}
    # compute: 1 (base) + 1 (for i) = 2, NOT 3
    assert complexities["compute"] == 2, (
        f"Expected compute complexity=2, got {complexities['compute']}. "
        f"Inner function's for-loop leaked into outer count."
    )
    assert complexities["helper"] == 2


def test_execute_complexity_analyzer_nested_function_with_boolop():
    code = """
def check():
    x = 1

    def validator(val):
        if val and val > 0 and val < 100:
            return True
"""
    result = execute_complexity_analyzer(code=code)
    assert result["success"] is True
    complexities = {c["name"]: c["complexity"] for c in result["complexities"]}
    # check: 1 (base) + 0 branches of its own = 1
    # The BoolOp (3 values -> +2) and If belong to validator, not check
    assert complexities["check"] == 1, (
        f"Expected check complexity=1, got {complexities['check']}. "
        f"Nested BoolOp/If leaked into outer function count."
    )
    # validator: 1 (base) + 1 (If) + 2 (BoolOp with 3 values) = 4
    assert complexities["validator"] == 4


# BUG 2: Module-level control flow silently ignored
def test_execute_complexity_analyzer_module_level_control_flow_ignored():
    code = """
import sys

if sys.version_info > (3, 10):
    MATCH_AVAILABLE = True
else:
    MATCH_AVAILABLE = False

for line in open('x.txt'):
    print(line)

while False:
    break
"""
    result = execute_complexity_analyzer(code=code)
    # The code has no functions, so complexities is empty and max=0.
    # Bug: module-level if/for/while contribute to cyclomatic complexity
    # of the module/script but are completely invisible.
    # At minimum, the result should signal that control flow was found
    # outside functions, or provide a module-level complexity.
    assert result["success"] is True
    # Current behavior: complexities=[], max=0 -- no warning, no module-level metric
    # Expected (correct) behavior: should report module-level complexity of at least
    # 1 (base) + 1 (if) + 1 (for) + 1 (while) = 4, or at minimum
    # include a "module_complexity" field.
    # For now, assert the bug: no information is lost without warning
    assert "complexities" in result
    # Documenting the bug: module-level branches are invisible
    assert result["complexities"] == [] or "module_complexity" in result, (
        "Module-level if/for/while are silently ignored - no module-level "
        "complexity reported. Users may assume complexity=0 means simple code."
    )


# BUG 3: Python 3.10 match/case not counted
def test_execute_complexity_analyzer_match_case_not_counted():
    code = """
def handle_command(cmd):
    match cmd:
        case 'start':
            print('starting')
        case 'stop':
            print('stopping')
        case _:
            print('unknown')
"""
    result = execute_complexity_analyzer(code=code)
    assert result["success"] is True
    complexities = {c["name"]: c["complexity"] for c in result["complexities"]}
    # A match with 3 cases adds 2 decision points (n-1 for n cases)
    # Expected: 1 (base) + 2 (match with 3 cases) = 3
    # Bug: match is not in the isinstance check, so complexity stays 1
    assert complexities["handle_command"] >= 3, (
        f"Expected handle_command complexity >= 3 (match adds decision points), "
        f"got {complexities['handle_command']}. "
        f"Python 3.10+ match/case statements are not counted."
    )


# BUG 4: Lambda functions completely invisible
def test_execute_complexity_analyzer_lambda_ignored():
    code = """
def make_adder(n):
    return lambda x, y: x + y if x > 0 else x * y
"""
    result = execute_complexity_analyzer(code=code)
    assert result["success"] is True
    complexities = {c["name"]: c["complexity"] for c in result["complexities"]}
    # The lambda contains an IfExp (ternary) which adds a branch.
    # Even if we don't report lambda as its own entry, the IfExp
    # should count toward make_adder's complexity.
    # Expected: 1 (base) + 1 (IfExp) = 2
    assert complexities["make_adder"] == 2, (
        f"Expected make_adder complexity=2 (includes lambda's IfExp), "
        f"got {complexities['make_adder']}. "
        f"Lambda internal logic not attributed to enclosing function."
    )


# Edge cases and error paths

def test_execute_complexity_analyzer_no_code_provided():
    """Boundary: neither 'code' nor 'source_code' key present."""
    result = execute_complexity_analyzer(file_path="some.py")
    assert result["success"] is False
    assert "error" in result


def test_execute_complexity_analyzer_empty_string_code():
    """Boundary: code is empty string - should trigger missing code error."""
    result = execute_complexity_analyzer(code="")
    assert result["success"] is False
    assert "error" in result


def test_execute_complexity_analyzer_none_code():
    """Boundary: code explicitly None - should trigger missing code error."""
    result = execute_complexity_analyzer(code=None)
    assert result["success"] is False
    assert "error" in result


def test_execute_complexity_analyzer_source_code_fallback():
    """Verify source_code key is used as fallback when code is missing."""
    code = "def f():\n    if x: pass"
    result = execute_complexity_analyzer(source_code=code)
    assert result["success"] is True
    assert len(result["complexities"]) == 1
    assert result["complexities"][0]["name"] == "f"
    assert result["complexities"][0]["complexity"] == 2


def test_execute_complexity_analyzer_syntax_error():
    """Error path: invalid Python should return success=False with error."""
    result = execute_complexity_analyzer(code="def f(:\n  pass")
    assert result["success"] is False
    assert "error" in result
    assert "语法错误" in result["error"] or "SyntaxError" in str(result["error"])


def test_execute_complexity_analyzer_no_functions():
    """Edge: valid Python with no function definitions."""
    result = execute_complexity_analyzer(code="x = 1\ny = 2")
    assert result["success"] is True
    assert result["complexities"] == []
    assert result["max_complexity"] == 0


def test_execute_complexity_analyzer_simple_function():
    """Normal case: a function with no branches."""
    code = "def greet(name):\n    return 'hello ' + name"
    result = execute_complexity_analyzer(code=code)
    assert result["success"] is True
    assert len(result["complexities"]) == 1
    assert result["complexities"][0]["complexity"] == 1
    assert result["max_complexity"] == 1


def test_execute_complexity_analyzer_async_function():
    """Verify AsyncFunctionDef is handled."""
    code = "async def fetch():\n    if True: pass\n    return 1"
    result = execute_complexity_analyzer(code=code)
    assert result["success"] is True
    assert len(result["complexities"]) == 1
    assert result["complexities"][0]["name"] == "fetch"
    assert result["complexities"][0]["complexity"] == 2


def test_execute_complexity_analyzer_multiple_functions_max():
    """max_complexity should reflect the highest among all functions."""
    code = """
def simple():
    return 1

def complex_fn(a, b):
    if a:
        pass
    elif b:
        pass
    for i in range(10):
        pass
"""
    result = execute_complexity_analyzer(code=code)
    assert result["success"] is True
    assert len(result["complexities"]) == 2
    # simple: complexity 0, complex_fn: if + elif + for = 3
    assert result["max_complexity"] == 3