"""
针对 trinitycode.tui.widgets.classify_node 的审计测试。
目标：暴露 bug，断言按业务逻辑计算，而非抄代码行为。
"""

import pytest
from unittest.mock import patch

from trinitycode.tui.widgets import classify_node


# ---------------------------------------------------------------------------
# Bug 1: None 输入 — 业务上应返回 "other" 或抛出 ValueError，而非 AttributeError
# ---------------------------------------------------------------------------
def test_classify_node_none_returns_other():
    """传入 None 应返回 'other'（或抛出带说明的 ValueError），而非崩溃。"""
    result = classify_node(None)
    assert result == "other"


# ---------------------------------------------------------------------------
# Bug 2: 非字符串输入（int）— 应返回 "other" 或抛出 TypeError
# ---------------------------------------------------------------------------
def test_classify_node_int_returns_other():
    """传入 int 不应崩溃，应返回 'other' 或抛出 TypeError。"""
    result = classify_node(42)
    assert result in ("other",) or result is None  # 至少不能是 AttributeError


def test_classify_node_bytes_input():
    """传入 bytes 不应崩溃。"""
    result = classify_node(b"analysis_node")
    assert result in ("analysis", "other")


# ---------------------------------------------------------------------------
# Bug 3: 关键词大小写 — 若 NODE_TYPE_KEYWORDS 含大写关键词，匹配会失败
# 模拟一个含大写关键词的字典，验证逻辑缺陷
# ---------------------------------------------------------------------------
def test_classify_node_keyword_case_mismatch():
    """
    若关键词字典中存了 'Analysis'（首字母大写），
    而 node_id 为 'analysis_report'（全小写），
    node_id_lower='analysis_report'，'Analysis' in 'analysis_report' → False。
    业务上 'analysis_report' 应被分类为 'analysis'。
    """
    mock_keywords = {
        "analysis": ["Analysis", "Review"],   # 故意用大写开头
        "generation": ["gen"],
        "execution": ["run"],
        "repair": ["fix"],
    }
    with patch(
        "trinitycode.tui.widgets.NODE_TYPE_KEYWORDS", mock_keywords
    ):
        result = classify_node("analysis_report")
    assert result == "analysis"


# ---------------------------------------------------------------------------
# Bug 4: 子串误匹配 — 短关键词 "a" 会命中几乎所有字符串
# ---------------------------------------------------------------------------
def test_classify_node_substring_false_positive():
    """
    若某类别关键词含单字符 'a'，则 'execution_node' 中不含 'a' 但
    其他类别若含 'e' 就会误命中。
    更实际场景：关键词 'gen' 会命中 'engine'（本应属于 execution）。
    这里模拟：'generation' 关键词为 ['gen']，'execution' 关键词为 ['engine']。
    node_id='engine_pipeline' 应归为 'execution'，但 'gen' 先匹配到 'engine' 中的 'gen'。
    """
    mock_keywords = {
        "analysis": ["ana"],
        "generation": ["gen"],       # 'gen' 是 'engine' 的子串
        "execution": ["engine"],
        "repair": ["rep"],
    }
    with patch(
        "trinitycode.tui.widgets.NODE_TYPE_KEYWORDS", mock_keywords
    ):
        result = classify_node("engine_pipeline")
    # 业务上 'engine_pipeline' 应归为 execution，而非 generation
    assert result == "execution"


# ---------------------------------------------------------------------------
# Bug 5: 多类别命中 — 结果取决于字典插入顺序，缺乏明确优先级
# ---------------------------------------------------------------------------
def test_classify_node_multiple_match_priority():
    """
    若 node_id 同时命中 analysis 和 execution 的关键词，
    业务上应有确定的优先级（如更具体的类别优先），
    而非依赖 dict 插入顺序。
    这里验证：无论字典怎么排，'deploy_analysis' 应归为 'analysis'（更具体）。
    """
    mock_keywords = {
        "execution": ["deploy"],
        "analysis": ["analysis"],
    }
    with patch(
        "trinitycode.tui.widgets.NODE_TYPE_KEYWORDS", mock_keywords
    ):
        result = classify_node("deploy_analysis")
    # 业务期望：'analysis' 比 'deploy' 更具体，应归 analysis
    # 但代码按 dict 顺序先查 execution，'deploy' 先命中 → 返回 'execution'
    assert result == "analysis"


# ---------------------------------------------------------------------------
# 边界：空字符串应返回 "other"
# ---------------------------------------------------------------------------
def test_classify_node_empty_string():
    """空字符串不含任何关键词，应返回 'other'。"""
    result = classify_node("")
    assert result == "other"


# ---------------------------------------------------------------------------
# 边界：纯空格字符串
# ---------------------------------------------------------------------------
def test_classify_node_whitespace_only():
    """纯空格不应匹配任何关键词，应返回 'other'。"""
    result = classify_node("   ")
    assert result == "other"


# ---------------------------------------------------------------------------
# 边界：node_id 全部大写 — 验证 .lower() 后能正确匹配
# ---------------------------------------------------------------------------
def test_classify_node_all_uppercase():
    """'ANALYSIS_REPORT' 经 .lower() 后应能匹配 'analysis' 关键词。"""
    mock_keywords = {
        "analysis": ["analysis"],
        "generation": ["generation"],
        "execution": ["execution"],
        "repair": ["repair"],
    }
    with patch(
        "trinitycode.tui.widgets.NODE_TYPE_KEYWORDS", mock_keywords
    ):
        result = classify_node("ANALYSIS_REPORT")
    assert result == "analysis"


# ---------------------------------------------------------------------------
# 返回值域：确保返回值始终在合法集合内
# ---------------------------------------------------------------------------
def test_classify_node_return_value_in_valid_set():
    """无论输入什么（字符串），返回值必须在合法集合中。"""
    mock_keywords = {
        "analysis": ["ana"],
        "generation": ["gen"],
        "execution": ["exec"],
        "repair": ["rep"],
    }
    test_inputs = ["", "   ", "xyz", "A", "exec_node", "unknown", "repair_fix"]
    with patch(
        "trinitycode.tui.widgets.NODE_TYPE_KEYWORDS", mock_keywords
    ):
        for nid in test_inputs:
            result = classify_node(nid)
            assert result in {"analysis", "generation", "execution", "repair", "other"}, (
                f"node_id={nid!r} returned {result!r}, not in valid set"
            )


# ---------------------------------------------------------------------------
# 异常路径：传入非 hashable 对象如 list
# ---------------------------------------------------------------------------
def test_classify_node_list_input():
    """传入 list 不应静默返回结果，应抛出 TypeError 或返回 'other'。"""
    try:
        result = classify_node(["analysis"])
        # 如果没抛异常，至少返回值应在合法集合
        assert result in {"analysis", "generation", "execution", "repair", "other"}
    except TypeError:
        pass  # 可接受
    except AttributeError:
        pytest.fail("传入 list 时不应抛出 AttributeError，应抛出 TypeError 或返回 'other'")