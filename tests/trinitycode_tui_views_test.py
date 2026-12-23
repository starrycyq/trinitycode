# === WorkflowView.def _update_file_info(self, path: Path) -> bool ===
import pytest
from pathlib import Path
from unittest.mock import MagicMock, patch
from trinitycode.tui.views import WorkflowView


@pytest.fixture
def view():
    engine = MagicMock()
    engine.list_presets.return_value = []
    engine.get_preset.return_value = {}
    return WorkflowView(engine, Path("/tmp/fake"))


def test_update_file_info_rejects_directory(view, tmp_path):
    # Defect: path.exists() returns True for directories, but a directory
    # is not a valid source file. Method should return False to block step advance.
    d = tmp_path / "somedir"
    d.mkdir()
    with patch.object(view, 'query_one') as mock_q:
        mock_q.return_value.update = MagicMock()
        assert view._update_file_info(d) is False


def test_update_file_info_rejects_unreadable_file(view, tmp_path):
    # Defect: file exists but open() fails — inner except swallows the error,
    # method returns True, allowing step advancement despite unreadable file.
    f = tmp_path / "secret.txt"
    f.write_text("hello")
    with patch.object(view, 'query_one') as mock_q:
        mock_q.return_value.update = MagicMock()
        with patch('builtins.open', side_effect=OSError("Permission denied")):
            assert view._update_file_info(f) is False

# === WorkflowView.def go_to_step(self, step: int) -> None ===
import pytest
from unittest.mock import MagicMock
from pathlib import Path
from trinitycode.tui.views import WorkflowView

def test_go_to_step_rejects_advance_without_file(tmp_path):
    # Defect: go_to_step bypasses prerequisite — allows skipping file selection (step 1→2)
    engine = MagicMock()
    view = WorkflowView(engine=engine, project_path=tmp_path)
    view.post_message = MagicMock()
    view.go_to_step(2)
    assert view.current_step == 1

def test_go_to_step_rejects_advance_to_step3_without_preset(tmp_path):
    # Defect: go_to_step bypasses prerequisite — allows skipping preset selection (step 2→3)
    engine = MagicMock()
    view = WorkflowView(engine=engine, project_path=tmp_path)
    view.selected_file = tmp_path / "test.txt"
    view.post_message = MagicMock()
    view.go_to_step(3)
    assert view.current_step == 2

# === WorkflowView.def on_file_tree_file_selected(self, event: FileTree.FileSelected) -> None ===
import pytest
from pathlib import Path
from unittest.mock import MagicMock, patch

from trinitycode.tui.views import WorkflowView


def _make_event(path):
    class _Event:
        def __init__(self, p):
            self.path = p
    return _Event(path)


def test_workflowview_def_on_file_tree_file_selected_self__event__filetree_fileselected_____none_clears_selection(tmp_path):
    # Defect: event.path is None returns early without clearing selected_file
    # Invariant: selecting None should clear the file selection
    engine = MagicMock()
    view = WorkflowView(engine=engine, project_path=tmp_path)
    real = tmp_path / "a.txt"
    real.write_text("hello")
    view.on_file_tree_file_selected(_make_event(str(real)))
    assert view.selected_file == real
    view.on_file_tree_file_selected(_make_event(None))
    assert view.selected_file is None


def test_workflowview_def_on_file_tree_file_selected_self__event__filetree_fileselected_____exception_does_not_set_selected_file(tmp_path):
    # Defect: selected_file is assigned before _update_file_info is called
    # Invariant: selected_file should only be set when info retrieval succeeds
    bad = tmp_path / "missing.txt"
    engine = MagicMock()
    view = WorkflowView(engine=engine, project_path=tmp_path)
    view.current_step = 1
    with patch.object(view, '_update_file_info', side_effect=RuntimeError("boom")):
        view.on_file_tree_file_selected(_make_event(str(bad)))
    assert view.selected_file is None

# === WorkflowView.def reset(self) -> None ===
import pytest
from pathlib import Path
from unittest.mock import MagicMock
from trinitycode.tui.views import WorkflowView

def test_workflowview_def_reset_self_____none_resets_state_fields():
    engine = MagicMock()
    view = WorkflowView(engine, Path('/tmp/test_path'))
    view.current_step = 3
    view.selected_file = Path('/some/file.txt')
    view.selected_preset = 'my_preset'
    view.reset()
    assert view.current_step == 1
    assert view.selected_file is None
    assert view.selected_preset is None

# === ItemSelected ===
import pytest
from trinitycode.tui.views import ItemSelected

def test_ItemSelected_rejects_non_string_view_name():
    # 缺陷：构造函数未校验 view_name 类型，业务上 view_name 必须为 str
    with pytest.raises(TypeError) as exc_info:
        ItemSelected(view_name=123, item_id="item-1", detail={})
    assert "view_name" in str(exc_info.value)

def test_ItemSelected_rejects_non_string_item_id():
    # 缺陷：构造函数未校验 item_id 类型，业务上 item_id 必须为 str
    with pytest.raises(TypeError) as exc_info:
        ItemSelected(view_name="list", item_id=None, detail={})
    assert "item_id" in str(exc_info.value)

def test_ItemSelected_detail_is_defensively_copied():
    # 缺陷：detail 以引用存入，外部修改原 dict 会污染消息内部状态；
    # 业务上消息构造后应不可变，detail 应做防御性拷贝
    original = {"name": "test"}
    msg = ItemSelected(view_name="list", item_id="item-1", detail=original)
    original["name"] = "mutated"
    assert msg.detail == {"name": "test"}

# === NodesView ===
import pytest
from unittest.mock import MagicMock, patch
from trinitycode.tui.views import NodesView


def test_nodesview_rejects_invalid_filter_type():
    # Bug: on_node_type_filter_type_changed assigns event.node_type without validation.
    # Business logic: current_type must only be "all" or a known node type;
    # an unrecognized type silently produces an empty list with no feedback.
    engine = MagicMock()
    view = NodesView(engine)
    event = MagicMock()
    event.node_type = "nonexistent_type"
    view.on_node_type_filter_type_changed(event)
    # Expected: invalid type is rejected, current_type stays "all"
    assert view.current_type == "all"


def test_nodesview_refresh_handles_non_string_name():
    # Bug: name[:30] raises TypeError when node["name"] is not a string (e.g., int).
    # Business logic: refresh_list should handle non-string names gracefully,
    # either by coercing to string or appending an error item — not crashing.
    engine = MagicMock()
    engine.list_nodes.return_value = ["node1"]
    engine.get_node.return_value = {"name": 12345}  # non-string name
    view = NodesView(engine)
    with patch("trinitycode.tui.views.classify_node", return_value="llm"):
        with patch.object(view, "query_one") as mock_query:
            lv = MagicMock()
            mock_query.return_value = lv
            view.refresh_list()  # should not raise TypeError
            # Strong assertion: verify exactly one ListItem was appended with correct name
            appended = lv.append.call_args_list
            assert len(appended) == 1
            item = appended[0].args[0]
            assert item.__class__.__name__ == "ListItem"
            assert item.name == "node1"


def test_nodesview_refresh_catches_non_sqlite_engine_errors():
    # Bug: refresh_list only catches sqlite3.Error; engine is typed Any and may raise
    # RuntimeError / ConnectionError / etc. — those propagate and crash on_mount.
    # Business logic: refresh_list should gracefully handle any engine failure
    # by appending an error item to the list.
    engine = MagicMock()
    engine.list_nodes.side_effect = RuntimeError("engine down")
    view = NodesView(engine)
    with patch("trinitycode.tui.views.classify_node", return_value="llm"):
        with patch.object(view, "query_one") as mock_query:
            lv = MagicMock()
            mock_query.return_value = lv
            view.refresh_list()  # should not propagate RuntimeError
            # Strong assertion: verify exactly one error ListItem was appended
            appended = lv.append.call_args_list
            assert len(appended) == 1
            item = appended[0].args[0]
            assert item.__class__.__name__ == "ListItem"
            assert item.name == "__error__"

# === PresetsView ===
import sqlite3
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from trinitycode.tui.views import PresetsView


class _FakeListView:
    """替代 Textual ListView，记录 append/clear 行为。"""

    def __init__(self) -> None:
        self.items = []
        self.highlighted_child = None

    def clear(self) -> None:
        self.items = []

    def append(self, item) -> None:
        self.items.append(item)


class _FakeItem:
    def __init__(self, name: str = "") -> None:
        self.name = name


def _make_engine(list_presets, get_preset, get_preset_spec):
    return SimpleNamespace(
        list_presets=list_presets,
        get_preset=get_preset,
        get_preset_spec=get_preset_spec,
    )


def test_refresh_list_clears_partial_data_on_engine_error():
    # 缺陷：refresh_list 在循环中途遇到引擎异常时，已追加的部分有效项不会被清除，
    # 导致列表同时展示部分有效数据和错误项，误导用户。业务期望：出错时应清空列表，
    # 只保留错误项。
    def list_presets():
        return ["p1", "p2", "p3"]

    def get_preset(preset_id):
        if preset_id == "p2":
            raise sqlite3.OperationalError("boom")
        return {"name": preset_id, "description": "desc"}

    def get_preset_spec(preset_id):
        return {"pipeline": []}

    engine = _make_engine(list_presets, get_preset, get_preset_spec)
    view = PresetsView(engine)
    fake_lv = _FakeListView()

    with patch.object(PresetsView, "query_one", return_value=fake_lv):
        view.refresh_list()

    # 业务期望：出错后列表只含错误项，不含部分有效数据
    assert len(fake_lv.items) == 1
    assert fake_lv.items[0].name == "__error__"


def test_refresh_list_does_not_raise_on_non_sqlite_engine_error():
    # 缺陷：refresh_list 的 except 只捕获 sqlite3.Error，若引擎抛出 RuntimeError
    # 等非 sqlite 异常会直接向上传播导致视图崩溃。业务期望：任何引擎读取失败都
    # 应被捕获并展示为错误项，而非抛出异常。
    def list_presets():
        raise RuntimeError("engine down")

    engine = _make_engine(list_presets, lambda pid: {}, lambda pid: {})
    view = PresetsView(engine)
    fake_lv = _FakeListView()

    with patch.object(PresetsView, "query_one", return_value=fake_lv):
        view.refresh_list()  # 业务期望：不抛出任何异常

    assert len(fake_lv.items) == 1
    assert fake_lv.items[0].name == "__error__"


def test_selected_id_ignores_error_sentinel():
    # 缺陷：错误项的内部哨兵名 "__error__" 会经 selected_id 泄漏到公开 API，
    # 调用方拿到一个并非真实预设的 id。业务期望：错误项不是可选预设，
    # 高亮错误项时 selected_id 应为 None。
    engine = _make_engine(lambda: [], lambda pid: {}, lambda pid: {})
    view = PresetsView(engine)
    fake_lv = _FakeListView()
    fake_lv.highlighted_child = _FakeItem(name="__error__")

    with patch.object(PresetsView, "query_one", return_value=fake_lv):
        assert view.selected_id is None

# === HistoryView ===
import pytest
from unittest.mock import MagicMock, patch
from trinitycode.tui.views import HistoryView

def test_HistoryView_get_history_detail_returns_empty_on_invalid_id():
    view = HistoryView(engine=MagicMock())
    result = view._get_history_detail('not_a_number')
    assert result == {'type': 'history', 'id': 'not_a_number', 'record': {}}

def test_HistoryView_get_history_detail_returns_record_on_valid_id():
    mock_conn = MagicMock()
    mock_cursor = MagicMock()
    mock_cursor.fetchone.return_value = (1, 'target1', 'exec', 1, 100, 50, 50, 0, '2024-01-01')
    mock_cursor.description = [('id',), ('target_id',), ('exec_type',), ('success',), ('latency_ms',), ('prompt_tokens',), ('completion_tokens',), ('repair_rounds',), ('created_at',)]
    mock_conn.cursor.return_value = mock_cursor
    mock_engine = MagicMock()
    mock_engine.conn = mock_conn
    view = HistoryView(engine=mock_engine)
    result = view._get_history_detail('1')
    assert result['type'] == 'history'
    assert result['id'] == '1'
    assert result['record']['id'] == 1
    assert result['record']['target_id'] == 'target1'

def test_HistoryView_init_sets_display_false():
    view = HistoryView(engine=MagicMock())
    assert view.display is False

def test_HistoryView_refresh_list_empty_rows_shows_empty_message():
    mock_conn = MagicMock()
    mock_cursor = MagicMock()
    mock_cursor.fetchall.return_value = []
    mock_conn.cursor.return_value = mock_cursor
    mock_engine = MagicMock()
    mock_engine.conn = mock_conn
    view = HistoryView(engine=mock_engine)
    lv = MagicMock()
    with patch.object(view, 'query_one', return_value=lv):
        view.refresh_list()
        assert lv.append.call_count == 1
        appended_item = lv.append.call_args[0][0]
        assert appended_item.name == '__empty__'

# === ConfigView ===
import pytest
from trinitycode.tui.views import ConfigView

def test_ConfigView_display_default_false():
    # 不变量：构造后 display 应为 False（视图默认隐藏）
    view = ConfigView()
    assert view.display is False

def test_ConfigView_refresh_before_mount_no_crash():
    # 缺陷：refresh_view 在挂载前调用会崩溃（query_one 找不到 #config-content）
    # 正确行为：挂载前调用应安全处理（排队或 no-op），不应抛异常
    view = ConfigView()
    view.refresh_view()  # 当前代码抛 NoMatches
    assert view.display is False  # 调用后视图状态应保持不变

def test_ConfigView_render_config_handles_settings_error(monkeypatch):
    # 缺陷：_render_config 不处理 get_settings() 异常，配置错误时视图崩溃
    # 正确行为：配置读取失败时应返回错误提示字符串而非崩溃
    import trinitycode.config

    def mock_get_settings():
        raise RuntimeError("config not found")

    monkeypatch.setattr(trinitycode.config, "get_settings", mock_get_settings)
    view = ConfigView()
    result = view._render_config()  # 当前代码抛 RuntimeError
    assert isinstance(result, str)
