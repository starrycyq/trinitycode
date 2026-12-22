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

# === C ===
import pytest
import re
from trinitycode.tui.widgets import C

HEX_RE = re.compile(r'^#[0-9a-fA-F]{6}$')

def test_c_all_color_constants_are_valid_hex():
    # 不变量：所有颜色常量必须是合法 6 位 hex 字符串，不能为空/None
    for name, value in vars(C).items():
        if name.startswith('_'):
            continue
        assert isinstance(value, str) and value, f"{name} 为空或非字符串"
        assert HEX_RE.match(value), f"{name}={value} 不是合法 hex 格式"

def test_c_color_constants_are_unique():
    # 不变量：所有颜色常量值必须唯一，避免视觉混淆
    values = [getattr(C, n) for n in dir(C) if not n.startswith('_')]
    duplicates = [v for v in set(values) if values.count(v) > 1]
    assert not duplicates, f"存在重复颜色值: {duplicates}"

def test_c_contains_core_tokyo_night_colors():
    # 业务逻辑：必须包含 Tokyo Night 主题核心色 BG/SURFACE/BORDER/MUTED/TEXT
    required = {'BG', 'SURFACE', 'BORDER', 'MUTED', 'TEXT'}
    present = {n for n in dir(C) if not n.startswith('_')}
    missing = required - present
    assert not missing, f"缺少核心颜色常量: {missing}"

# === DashboardCard ===
import pytest
from trinitycode.tui.widgets import DashboardCard

def test_dashboardcard_hint_displayed_in_render():
    obj = DashboardCard(tag='t', title='T', desc='D', action='a', hint='点击查看')
    result = obj.render()
    assert '点击查看' in result

def test_dashboardcard_on_click_posts_selected_message():
    obj = DashboardCard(tag='t', title='T', desc='D', action='run')
    posted = []
    obj.post_message = lambda msg: posted.append(msg)
    obj.on_click()
    assert len(posted) == 1
    assert isinstance(posted[0], DashboardCard.Selected)
    assert posted[0].action == 'run'

# === ActivityList ===
import pytest
from unittest.mock import MagicMock
from trinitycode.tui.widgets import ActivityList

def test_activitylist_handles_non_numeric_latency():
    engine = MagicMock()
    engine.conn = MagicMock()
    engine.conn.cursor.return_value.fetchall.return_value = [(True, 'task-1', 'not-a-number', 10, 20, '2024-01-15 10:30:00')]
    obj = ActivityList(engine, limit=8)
    obj.refresh_activity()
    rendered = obj.update.call_args[0][0]
    assert '暂无' not in rendered
    assert '-' in rendered

def test_activitylist_handles_none_latency():
    engine = MagicMock()
    engine.conn = MagicMock()
    engine.conn.cursor.return_value.fetchall.return_value = [(True, 'task-1', None, 10, 20, '2024-01-15 10:30:00')]
    obj = ActivityList(engine, limit=8)
    obj.refresh_activity()
    rendered = obj.update.call_args[0][0]
    assert '暂无' not in rendered
    assert '10:30' in rendered

def test_activitylist_empty_history_shows_placeholder():
    engine = MagicMock()
    engine.conn = MagicMock()
    engine.conn.cursor.return_value.fetchall.return_value = []
    obj = ActivityList(engine, limit=8)
    obj.refresh_activity()
    rendered = obj.update.call_args[0][0]
    assert '暂无执行记录' in rendered

# === StatBar ===


# === C ===
import re
import pytest
from trinitycode.tui.widgets import C

HEX_RE = re.compile(r'^#[0-9a-fA-F]{6}$')

def test_all_constants_are_valid_hex():
    # 不变量：所有颜色常量必须是合法 6 位 hex 字符串，否则下游渲染会崩溃
    for name, val in C.__dict__.items():
        assert HEX_RE.match(str(val)), f"{name}={val!r} 不是合法 hex 颜色"

def test_required_tokyo_night_colors_present():
    # 不变量：标准 Tokyo Night 调色板的所有颜色常量必须存在
    required = {'BG', 'SURFACE', 'BORDER', 'MUTED', 'TEXT',
                'PURPLE', 'GREEN', 'RED', 'ORANGE', 'CYAN'}
    missing = required - set(C.__dict__)
    assert not missing, f"缺少颜色常量: {missing}"

def test_known_correct_values():
    # 不变量：颜色常量值与官方 Tokyo Night 调色板逐项一致
    expected = {
        'BG': '#1a1b26', 'SURFACE': '#24283b', 'BORDER': '#414868',
        'MUTED': '#565f89', 'TEXT': '#c0caf5', 'PURPLE': '#bb9af7',
        'GREEN': '#9ece6a', 'RED': '#f7768e', 'ORANGE': '#e0af68',
        'CYAN': '#7dcfff',
    }
    for name, exp in expected.items():
        assert getattr(C, name) == exp, f"{name}: 期望 {exp}, 实际 {getattr(C, name)}"

# === DashboardCard ===
import pytest
from unittest.mock import MagicMock, patch
from trinitycode.tui.widgets import DashboardCard
from textual.events import Key

def test_dashboardcard_hint_is_rendered():
    obj = DashboardCard(tag='t', title='T', desc='D', action='a', hint='h')
    assert 'h' in obj.render()

def test_dashboardcard_primary_variant_renders_enter_label():
    obj = DashboardCard(tag='t', title='T', desc='D', action='a', variant='primary')
    out = obj.render()
    assert 'Enter 开始' in out

# === ActivityList ===
import pytest
from unittest.mock import MagicMock
from trinitycode.tui.widgets import ActivityList


def test_activitylist_rejects_negative_limit():
    # limit 必须为正整数，负数违反"最近 N 条记录"契约
    with pytest.raises(ValueError):
        ActivityList(engine=MagicMock(), limit=-1)
    # 正常构造应能正确存储 limit
    obj = ActivityList(engine=MagicMock(), limit=5)
    assert obj.limit == 5


def test_activitylist_closes_cursor_in_fetch():
    # _fetch_recent 创建 cursor 后未调用 close，造成资源泄漏
    engine = MagicMock()
    cursor = MagicMock()
    engine.conn.cursor.return_value = cursor
    obj = ActivityList(engine=engine, limit=5)
    obj._fetch_recent()
    assert cursor.close.called
    assert cursor.close.call_count == 1


def test_activitylist_propagates_db_errors():
    # _fetch_recent 应传播数据库异常，不应静默吞掉
    engine = MagicMock()
    engine.conn.cursor.side_effect = RuntimeError("db down")
    obj = ActivityList(engine=engine, limit=5)
    with pytest.raises(RuntimeError):
        obj._fetch_recent()
    assert obj.limit == 5

# === StatBar ===
import pytest
from unittest.mock import MagicMock
from trinitycode.tui.widgets import StatBar


def test_statbar_normal_path():
    # 正常路径: 标准 dict 输入, 验证格式化正确
    obj = StatBar(engine=MagicMock())
    captured = {}
    obj.update = lambda text: captured.__setitem__("text", text)
    obj._fetch_stats = lambda: {"nodes": 5, "presets": 3, "history": 10, "total_tokens": 1500, "success_rate": 0.95}
    obj.refresh_stats()
    assert "5" in captured["text"]
    assert "3" in captured["text"]
    assert "1.5K" in captured["text"]
    assert "95%" in captured["text"]


def test_statbar_handles_none_success_rate():
    # 缺陷: success_rate 为 None 时 None:.0% 触发 TypeError
    obj = StatBar(engine=MagicMock())
    captured = {}
    obj.update = lambda text: captured.__setitem__("text", text)
    obj._fetch_stats = lambda: {"success_rate": None, "nodes": 0, "presets": 0, "history": 0, "total_tokens": 0}
    obj.refresh_stats()
    assert "0%" in captured["text"]


def test_statbar_handles_none_total_tokens():
    # 缺陷: total_tokens 为 None 时 None >= 1_000_000 触发 TypeError
    obj = StatBar(engine=MagicMock())
    captured = {}
    obj.update = lambda text: captured.__setitem__("text", text)
    obj._fetch_stats = lambda: {"total_tokens": None, "nodes": 0, "presets": 0, "history": 0, "success_rate": 0.0}
    obj.refresh_stats()
    assert "0" in captured["text"]

# === FileTree ===
import pytest
from pathlib import Path
from unittest.mock import MagicMock
from trinitycode.tui.widgets import FileTree

def test_filetree_no_empty_string_children(tmp_path):
    # Defect: _load_directory calls child.add("") for directories, creating spurious empty children
    (tmp_path / "subdir").mkdir()
    
    node = MagicMock()
    child_mock = MagicMock()
    node.add.return_value = child_mock
    
    obj = FileTree(tmp_path)
    obj._load_directory(node, tmp_path / "subdir")
    
    for call in child_mock.add.call_args_list:
        assert call.args[0] != "", f"Empty string child found: {call.args[0]!r}"

def test_filetree_posts_file_selected_on_file_selection(tmp_path):
    # Validates: selecting a file posts FileSelected message
    (tmp_path / "test.py").write_text("print('hi')")
    
    obj = FileTree(tmp_path)
    posted = []
    obj.post_message = lambda msg: posted.append(msg)
    
    node = MagicMock()
    node.data = tmp_path / "test.py"
    event = MagicMock()
    event.node = node
    obj.on_tree_node_selected(event)
    
    assert len(posted) == 1
    assert isinstance(posted[0], FileTree.FileSelected)
    assert posted[0].path == tmp_path / "test.py"

# === PipelineProgress ===

