# === _principles_section ===
import pytest
from trinitycode.core.trinity.audit_flow.units.prompts import _principles_section
from trinitycode.core.trinity.audit_flow.spec import StrategySpec


def _make_spec(key_principles: str) -> StrategySpec:
    """Helper: create a StrategySpec with given key_principles."""
    return StrategySpec(key_principles=key_principles)


# ---------------------------------------------------------------------------
# Bug 1: is_python=True 时，key_principles 为 None 会抛 TypeError
# 业务逻辑：is_python=True 应原样返回策略原文，即使 key_principles 为空/None
# 也应优雅处理（返回空原则段），而不是崩溃。
# ---------------------------------------------------------------------------
def test__principles_section_is_python_none_key_principles():
    # Bug: is_python=True 且 key_principles=None 时，f-string 会抛 TypeError
    # 业务期望：返回 "## 关键原则\n\n\n" 或至少不崩溃
    spec = _make_spec(None)
    # 代码实际会抛 TypeError；业务期望是不崩溃
    try:
        result = _principles_section(spec, is_python=True)
        # 如果没崩溃，验证返回值
        assert "## 关键原则" in result
    except TypeError:
        # 确认 bug 存在：代码在 None 时崩溃
        pytest.fail("Bug confirmed: _principles_section crashes when key_principles is None and is_python=True")


# ---------------------------------------------------------------------------
# Bug 2: is_python=False 时，key_principles 为 None 会抛 AttributeError
# 业务逻辑：非 Python 路径应处理 None，不崩溃。
# ---------------------------------------------------------------------------
def test__principles_section_not_python_none_key_principles():
    # Bug: is_python=False 且 key_principles=None 时，split("\n") 抛 AttributeError
    spec = _make_spec(None)
    try:
        result = _principles_section(spec, is_python=False)
        assert "## 关键原则（通用）" in result
    except AttributeError:
        pytest.fail("Bug confirmed: _principles_section crashes when key_principles is None and is_python=False")


# ---------------------------------------------------------------------------
# Bug 3: is_python=False 时，key_principles 为空字符串会走 fallback
# 但 fallback 内容硬编码，与业务逻辑一致——验证 fallback 内容正确性
# ---------------------------------------------------------------------------
def test__principles_section_not_python_empty_key_principles():
    # 边界：key_principles="" 时，所有行被过滤掉，kept 为空，走 fallback
    spec = _make_spec("")
    result = _principles_section(spec, is_python=False)
    expected_fallback = (
        "- 发现缺陷时，断言必须写业务期望的「正确行为」——绝不能断言当前的错误行为\n"
        "- 如果代码有缺陷，测试应该失败——失败就是发现\n"
        "- 断言要验证具体值/状态，不要只检查非空"
    )
    assert result == f"## 关键原则（通用）\n{expected_fallback}\n"


# ---------------------------------------------------------------------------
# Bug 4: is_python=False 时，全是 Python 专属行被过滤后走 fallback
# 验证 fallback 触发条件正确
# ---------------------------------------------------------------------------
def test__principles_section_not_python_all_python_lines():
    # 边界：所有行都含 pytest/monkeypatch 等关键词，kept 为空，走 fallback
    spec = _make_spec(
        "使用 pytest 进行测试\n"
        "用 monkeypatch 隔离环境\n"
        "asyncio 测试异步代码"
    )
    result = _principles_section(spec, is_python=False)
    assert "## 关键原则（通用）" in result
    assert "pytest" not in result
    assert "monkeypatch" not in result
    assert "asyncio" not in result


# ---------------------------------------------------------------------------
# Bug 5: is_python=False 时，部分行被过滤，部分保留——验证保留内容正确
# ---------------------------------------------------------------------------
def test__principles_section_not_python_partial_filter():
    # 正常：混合行，Python 专属行被过滤，通用行保留
    spec = _make_spec(
        "使用 pytest 进行测试\n"
        "断言要验证具体值\n"
        "用 monkeypatch 隔离\n"
        "失败就是发现"
    )
    result = _principles_section(spec, is_python=False)
    expected_kept = "断言要验证具体值\n失败就是发现"
    assert result == f"## 关键原则（通用）\n{expected_kept}\n"


# ---------------------------------------------------------------------------
# Bug 6: is_python=True 时，应原样返回 key_principles，不做任何过滤
# ---------------------------------------------------------------------------
def test__principles_section_is_python_passthrough():
    # 正常：is_python=True 时原样返回，不做过滤
    principles = "使用 pytest 进行测试\n断言要验证具体值\n失败就是发现"
    spec = _make_spec(principles)
    result = _principles_section(spec, is_python=True)
    assert result == f"## 关键原则\n{principles}\n"


# ---------------------------------------------------------------------------
# Bug 7: is_python=False 时，大小写不敏感过滤——验证 "PyTest" 也被过滤
# ---------------------------------------------------------------------------
def test__principles_section_not_python_case_insensitive():
    # 边界：关键词大小写混合也应被过滤（_re.I 标志）
    spec = _make_spec("使用 PyTest 测试\n用 MONKEYPATCH 隔离")
    result = _principles_section(spec, is_python=False)
    assert "PyTest" not in result
    assert "MONKEYPATCH" not in result
    assert "## 关键原则（通用）" in result


# ---------------------------------------------------------------------------
# Bug 8: is_python=False 时，"import 源模块" 作为整行匹配 vs 部分匹配
# 正则 r"pytest|monkeypatch|asyncio|import 源模块" 是搜索而非全行匹配，
# 所以只要行中含这些子串就过滤。验证 "import 源模块" 子串匹配行为。
# ---------------------------------------------------------------------------
def test__principles_section_not_python_import_source_partial_match():
    # 边界：行中含 "import 源模块" 子串即被过滤，即使不是完整行
    spec = _make_spec("请 import 源模块后再测试\n断言要验证具体值")
    result = _principles_section(spec, is_python=False)
    expected_kept = "断言要验证具体值"
    assert result == f"## 关键原则（通用）\n{expected_kept}\n"


# ---------------------------------------------------------------------------
# Bug 9: is_python=False 时，kept.strip() 会去除首尾空白——验证行为
# 如果保留的行有前导/尾随空格，strip 会影响内容
# ---------------------------------------------------------------------------
def test__principles_section_not_python_strip_behavior():
    # 边界：保留行有前导空格，strip 只作用于整体 joined 结果
    spec = _make_spec("  断言要验证具体值  \n失败就是发现")
    result = _principles_section(spec, is_python=False)
    # strip 作用于 join 后的整体，所以首行前导空格和尾行尾随空格被去除
    expected_kept = "断言要验证具体值  \n失败就是发现"
    assert result == f"## 关键原则（通用）\n{expected_kept}\n"


# ---------------------------------------------------------------------------
# Bug 10: is_python=False 时，单行保留但行内含 "pytest" 子串——被过滤
# 验证正则搜索是子串匹配而非全行匹配
# ---------------------------------------------------------------------------
def test__principles_section_not_python_substring_in_middle():
    # 边界：行中间含 pytest 也被过滤
    spec = _make_spec("在 pytest 框架中写测试\n断言要验证具体值")
    result = _principles_section(spec, is_python=False)
    expected_kept = "断言要验证具体值"
    assert result == f"## 关键原则（通用）\n{expected_kept}\n"


# ---------------------------------------------------------------------------
# Bug 11: is_python=True 时，key_principles 为空字符串——应返回空原则段
# ---------------------------------------------------------------------------
def test__principles_section_is_python_empty_key_principles():
    # 边界：is_python=True 且 key_principles="" 时原样返回空
    spec = _make_spec("")
    result = _principles_section(spec, is_python=True)
    assert result == "## 关键原则\n\n"


# ---------------------------------------------------------------------------
# Bug 12: is_python=False 时，全是空白行——strip 后 kept 为空，走 fallback
# ---------------------------------------------------------------------------
def test__principles_section_not_python_whitespace_only():
    # 边界：key_principles 全是空白行，strip 后为空，走 fallback
    spec = _make_spec("   \n  \n\t")
    result = _principles_section(spec, is_python=False)
    assert "## 关键原则（通用）" in result
    assert "断言要验证具体值" in result  # fallback 内容


# ---------------------------------------------------------------------------
# Bug 13: is_python=False 时，保留行末尾有换行——验证 join 行为
# split("\n") 会产生空字符串元素，空行不被过滤（不含关键词），保留后 join
# ---------------------------------------------------------------------------
def test__principles_section_not_python_empty_lines_preserved():
    # 边界：空行不含关键词，应被保留
    spec = _make_spec("断言要验证具体值\n\n失败就是发现")
    result = _principles_section(spec, is_python=False)
    # 空行被保留，join 后中间有空行
    expected_kept = "断言要验证具体值\n\n失败就是发现"
    assert result == f"## 关键原则（通用）\n{expected_kept}\n"

import pytest
from types import SimpleNamespace
from trinitycode.core.trinity.audit_flow.units.prompts import _principles_section

def _spec(key_principles):
    return SimpleNamespace(key_principles=key_principles)

# Bug: None key_principles crashes in non-Python branch (AttributeError on .split())
# Business logic: should gracefully use fallback text when key_principles is None
def test__principles_section_none_key_principles_non_python():
    spec = _spec(None)
    result = _principles_section(spec, is_python=False)
    assert "## 关键原则（通用）" in result
    assert "断言必须写业务期望的" in result
    assert "失败就是发现" in result

# Bug: None key_principles produces literal "None" string in Python branch
# Business logic: should not produce "None" string; should return clean header
def test__principles_section_none_key_principles_python():
    spec = _spec(None)
    result = _principles_section(spec, is_python=True)
    assert "None" not in result
    assert result.startswith("## 关键原则\n")

# Bug: whitespace-only lines are kept in output, creating unnecessary blank lines
# Business logic: should filter out whitespace-only lines, not just Python-specific ones
def test__principles_section_whitespace_only_lines():
    spec = _spec("line1\n   \nline2")
    result = _principles_section(spec, is_python=False)
    lines = result.split("\n")
    content_lines = [l for l in lines if l and not l.startswith("##")]
    assert all(l.strip() for l in content_lines), f"Found whitespace-only line in: {lines}"

# Normal case: mixed content, some lines filtered
def test__principles_section_mixed_content():
    spec = _spec("使用 pytest 测试\n- 断言要验证具体值\nmonkeypatch 用法")
    result = _principles_section(spec, is_python=False)
    assert "## 关键原则（通用）" in result
    assert "断言要验证具体值" in result
    assert "pytest" not in result
    assert "monkeypatch" not in result

# Normal case: all lines filtered → fallback text
def test__principles_section_all_filtered():
    spec = _spec("pytest\nmonkeypatch\nasyncio\nimport 源模块")
    result = _principles_section(spec, is_python=False)
    assert "## 关键原则（通用）" in result
    assert "断言必须写业务期望的" in result
    assert "失败就是发现" in result
    assert "断言要验证具体值" in result

# Normal case: is_python=True returns original text unchanged
def test__principles_section_is_python():
    spec = _spec("使用 pytest 测试")
    result = _principles_section(spec, is_python=True)
    assert result == "## 关键原则\n使用 pytest 测试\n"

import pytest
from trinitycode.core.trinity.audit_flow.units.prompts import _principles_section
from trinitycode.core.trinity.audit_flow.spec import StrategySpec


def test__principles_section_python_returns_raw():
    # Normal: is_python=True returns principles verbatim with header
    spec = StrategySpec(key_principles="Use pytest\nAssert correct behavior")
    result = _principles_section(spec, is_python=True)
    assert result == "## 关键原则\nUse pytest\nAssert correct behavior\n"


def test__principles_section_non_python_filters_pytest():
    # Non-Python: pytest lines should be filtered out
    spec = StrategySpec(key_principles="Use pytest for testing\nAssert correct behavior")
    result = _principles_section(spec, is_python=False)
    assert result == "## 关键原则（通用）\nAssert correct behavior\n"


def test__principles_section_non_python_filters_monkeypatch():
    # Non-Python: monkeypatch lines should be filtered out
    spec = StrategySpec(key_principles="Use monkeypatch to patch\nAssert correct behavior")
    result = _principles_section(spec, is_python=False)
    assert result == "## 关键原则（通用）\nAssert correct behavior\n"


def test__principles_section_non_python_filters_asyncio():
    # Non-Python: asyncio lines should be filtered out
    spec = StrategySpec(key_principles="Use asyncio for async\nAssert correct behavior")
    result = _principles_section(spec, is_python=False)
    assert result == "## 关键原则（通用）\nAssert correct behavior\n"


def test__principles_section_non_python_filters_import_source_module():
    # Non-Python: 'import 源模块' lines should be filtered out
    spec = StrategySpec(key_principles="import 源模块 for testing\nAssert correct behavior")
    result = _principles_section(spec, is_python=False)
    assert result == "## 关键原则（通用）\nAssert correct behavior\n"


def test__principles_section_non_python_case_insensitive():
    # Non-Python: filtering should be case-insensitive (PYTEST, Monkeypatch, etc.)
    spec = StrategySpec(key_principles="Use PYTEST for testing\nUse Monkeypatch to patch\nAssert correct behavior")
    result = _principles_section(spec, is_python=False)
    assert result == "## 关键原则（通用）\nAssert correct behavior\n"


def test__principles_section_non_python_all_filtered_fallback():
    # All lines filtered → fallback text used
    spec = StrategySpec(key_principles="pytest\nmonkeypatch\nasyncio\nimport 源模块")
    result = _principles_section(spec, is_python=False)
    assert result == (
        "## 关键原则（通用）\n"
        "- 发现缺陷时，断言必须写业务期望的「正确行为」——绝不能断言当前的错误行为\n"
        "- 如果代码有缺陷，测试应该失败——失败就是发现\n"
        "- 断言要验证具体值/状态，不要只检查非空\n"
    )


def test__principles_section_non_python_empty_string_fallback():
    # Empty string → fallback text used
    spec = StrategySpec(key_principles="")
    result = _principles_section(spec, is_python=False)
    assert result == (
        "## 关键原则（通用）\n"
        "- 发现缺陷时，断言必须写业务期望的「正确行为」——绝不能断言当前的错误行为\n"
        "- 如果代码有缺陷，测试应该失败——失败就是发现\n"
        "- 断言要验证具体值/状态，不要只检查非空\n"
    )


def test__principles_section_non_python_none_crash():
    # Bug: key_principles=None crashes with AttributeError; business logic should treat None as empty → fallback
    spec = StrategySpec(key_principles=None)
    result = _principles_section(spec, is_python=False)
    assert result == (
        "## 关键原则（通用）\n"
        "- 发现缺陷时，断言必须写业务期望的「正确行为」——绝不能断言当前的错误行为\n"
        "- 如果代码有缺陷，测试应该失败——失败就是发现\n"
        "- 断言要验证具体值/状态，不要只检查非空\n"
    )


def test__principles_section_python_none_string():
    # Bug: key_principles=None with is_python=True crashes; business logic should return header with empty content
    spec = StrategySpec(key_principles=None)
    result = _principles_section(spec, is_python=True)
    assert result == "## 关键原则\n\n"


def test__principles_section_non_python_incomplete_filter_unittest():
    # Bug: 'unittest' not in regex — line not filtered for non-Python
    spec = StrategySpec(key_principles="Use unittest for testing\nAssert correct behavior")
    result = _principles_section(spec, is_python=False)
    assert result == "## 关键原则（通用）\nAssert correct behavior\n"


def test__principles_section_non_python_incomplete_filter_mock():
    # Bug: 'mock' not in regex — line not filtered for non-Python
    spec = StrategySpec(key_principles="Use mock to mock\nAssert correct behavior")
    result = _principles_section(spec, is_python=False)
    assert result == "## 关键原则（通用）\nAssert correct behavior\n"


def test__principles_section_non_python_mixed_kept_and_filtered():
    # Mixed: some lines filtered, some kept, order preserved
    spec = StrategySpec(key_principles="pytest line\nGeneral principle\nmonkeypatch line\nAnother principle")
    result = _principles_section(spec, is_python=False)
    assert result == "## 关键原则（通用）\nGeneral principle\nAnother principle\n"


def test__principles_section_non_python_trailing_newline_stripped():
    # Trailing newline in original is stripped from output
    spec = StrategySpec(key_principles="General principle\n")
    result = _principles_section(spec, is_python=False)
    assert result == "## 关键原则（通用）\nGeneral principle\n"


def test__principles_section_non_python_incomplete_filter_fixture():
    # Bug: 'fixture' (pytest fixture) not in regex — leaks to non-Python output
    spec = StrategySpec(key_principles="Use fixture for setup\nAssert correct behavior")
    result = _principles_section(spec, is_python=False)
    assert result == "## 关键原则（通用）\nAssert correct behavior\n"


def test__principles_section_non_python_incomplete_filter_parametrize():
    # Bug: 'parametrize' (pytest.mark.parametrize) not in regex — leaks to non-Python output
    spec = StrategySpec(key_principles="Use parametrize for cases\nAssert correct behavior")
    result = _principles_section(spec, is_python=False)
    assert result == "## 关键原则（通用）\nAssert correct behavior\n"


def test__principles_section_non_python_import_without_source_module():
    # Bug: 'import module' (without 源模块) not filtered — regex only matches literal 'import 源模块'
    spec = StrategySpec(key_principles="import module for testing\nAssert correct behavior")
    result = _principles_section(spec, is_python=False)
    assert result == "## 关键原则（通用）\nAssert correct behavior\n"


def test__principles_section_non_python_whitespace_only_lines_preserved():
    # Whitespace-only lines are not filtered (regex doesn't match), creating blank lines in output
    spec = StrategySpec(key_principles="pytest\n   \nGeneral principle\n\t\nAnother principle")
    result = _principles_section(spec, is_python=False)
    assert result == "## 关键原则（通用）\n\nGeneral principle\n\nAnother principle\n"
