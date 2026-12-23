# === C ===
import pytest
from trinitycode.tui.widgets import C

def test_c_orange_differs_from_amber():
    # Defect: ORANGE was assigned AMBER's hex (#e0af68); they must be distinct
    assert C.ORANGE != C.AMBER

def test_c_all_colors_valid_hex():
    # Every color constant must be a valid #RRGGBB string
    for name in dir(C):
        if name.startswith("_"):
            continue
        val = getattr(C, name)
        assert isinstance(val, str)
        assert val.startswith("#")
        assert len(val) == 7
        int(val[1:], 16)

def test_c_no_duplicate_color_values():
    # Each color constant must map to a unique hex value
    values = [getattr(C, name) for name in dir(C) if not name.startswith("_")]
    assert len(set(values)) == len(values)

# === DashboardCard ===
import pytest
from trinitycode.tui.widgets import DashboardCard

def test_dashboardcard_hint_is_rendered():
    # Defect: hint param stored but never included in render() output
    obj = DashboardCard(tag="t", title="T", desc="D", action="a", hint="use arrow keys")
    result = obj.render()
    assert "use arrow keys" in result

def test_dashboardcard_primary_variant_reflects_action():
    # Defect: primary render hardcodes "Enter 开始" instead of using self.action
    obj = DashboardCard(tag="t", title="T", desc="D", action="launch", variant="primary")
    result = obj.render()
    assert "launch" in result

# === StatBar ===
import pytest
from unittest.mock import MagicMock
from trinitycode.tui.widgets import StatBar


def test_statbar_success_rate_clamped_to_unit_interval():
    # 不变量：成功率必须在 [0, 1] 区间内，否则 .0% 格式化会产生越界百分比
    engine = MagicMock()
    engine.conn = MagicMock()
    cursor = MagicMock()
    engine.conn.cursor.return_value = cursor
    cursor.fetchone.return_value = (5, 1000, 1.5)
    bar = StatBar(engine)
    bar.refresh_stats()
    # 内部状态应被钳制，而非原样传入导致显示 "150%"
    assert bar._last_text is not None
    assert "150%" not in bar._last_text


def test_statbar_handles_none_success_rate_without_crash():
    # 防御性：row 存在但 row[2] 为 None 时不应崩溃（COALESCE 可能失效）
    engine = MagicMock()
    engine.conn = MagicMock()
    cursor = MagicMock()
    engine.conn.cursor.return_value = cursor
    cursor.fetchone.return_value = (5, 1000, None)
    bar = StatBar(engine)
    bar.refresh_stats()
    # 应回退到默认值 0.0 而非抛出 TypeError
    assert bar._last_text is not None
    assert "0%" in bar._last_text

# === PipelineProgress ===
import pytest
from trinitycode.tui.widgets import PipelineProgress

def test_pipelineprogress_failed_node_displays_error(monkeypatch):
    # Defect: node["error"] is stored but _render_pipeline never reads it, so failure messages vanish
    obj = PipelineProgress()
    obj.set_pipeline(["a", "b"])
    obj.start_node(0)
    obj.complete_node(0, success=False, error="boom")
    captured = {}
    monkeypatch.setattr(obj, "update", lambda text: captured.__setitem__("text", text))
    obj._render_pipeline()
    assert "boom" in captured["text"]

def test_pipelineprogress_complete_non_current_node_rejected():
    # Defect: complete_node lacks a guard requiring index == current_index; any node can be completed out of order
    obj = PipelineProgress()
    obj.set_pipeline(["a", "b"])
    obj.start_node(0)
    obj.complete_node(1, success=True)
    assert obj.nodes[1]["status"] == "waiting"

# === classify_node ===
import pytest
from trinitycode.tui.widgets import classify_node


def test_classify_node_substring_match_overlapping_keywords(monkeypatch):
    # Bug: 子串匹配（kw in node_id_lower）使分类结果依赖迭代顺序。
    # 当 "exec" 同时属于 analysis 和 execution 类型时，"execution" 节点
    # 被错误归类为 analysis（迭代靠前先命中）。业务期望：明确标识 execution 的 ID 应返回 "execution"。
    monkeypatch.setattr(
        "trinitycode.tui.widgets.NODE_TYPE_KEYWORDS",
        {
            "analysis": ["exec"],
            "generation": ["gener"],
            "execution": ["exec"],
            "repair": ["repar"],
        },
    )
    assert classify_node("execution") == "execution"


def test_classify_node_empty_string_keyword(monkeypatch):
    # Bug: 空字符串关键词 "" 在任何字符串中都是子串，导致函数对所有输入
    # 返回第一个类型的分类而非 "other"。业务期望：空关键词不应触发匹配。
    monkeypatch.setattr(
        "trinitycode.tui.widgets.NODE_TYPE_KEYWORDS",
        {
            "analysis": [""],
            "generation": ["gener"],
            "execution": ["exec"],
        },
    )
    assert classify_node("anything") == "other"


def test_classify_node_empty_string_input(monkeypatch):
    # 边界测试：空字符串节点 ID 无有效关键词匹配，应返回 "other"
    monkeypatch.setattr(
        "trinitycode.tui.widgets.NODE_TYPE_KEYWORDS",
        {
            "analysis": ["anal"],
            "generation": ["gener"],
            "execution": ["exec"],
            "repair": ["repar"],
        },
    )
    assert classify_node("") == "other"
