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

# === WorkflowView.def __init__(self, engine: Any, project_path: Path, id: str='view-workflow') ===
import pytest
from pathlib import Path
from unittest.mock import MagicMock
from trinitycode.tui.views import WorkflowView


def test_WorkflowView_init_initializes_all_state_fields():
    # 不变量：构造后所有状态字段必须正确初始化为默认值
    engine = MagicMock()
    project_path = Path("/tmp/project")
    view = WorkflowView(engine, project_path)
    assert view.engine is engine
    assert view.project_path == project_path
    assert view.display is False
    assert view.current_step == 1
    assert view.selected_file is None
    assert view.selected_preset is None


def test_WorkflowView_init_custom_id_is_applied():
    # 不变量：自定义 id 必须被原样存储到 widget.id
    view = WorkflowView(MagicMock(), Path("/tmp"), id="custom-workflow-id")
    assert view.id == "custom-workflow-id"


def test_WorkflowView_init_default_id():
    # 不变量：未提供 id 时必须使用默认值 "view-workflow"
    view = WorkflowView(MagicMock(), Path("/tmp"))
    assert view.id == "view-workflow"

# === WorkflowView.def on_mount(self) ===
import pytest
from unittest.mock import MagicMock
from pathlib import Path
from trinitycode.tui.views import WorkflowView


def _setup_view(engine=None):
    """Create WorkflowView with mocked query_one for on_mount testing."""
    if engine is None:
        engine = MagicMock()
    view = WorkflowView(engine, Path("/tmp/project"))

    mock_static = MagicMock()
    mock_step_widgets = {i: MagicMock() for i in range(1, 4)}
    mock_listview = MagicMock()

    def fake_query_one(selector, *args, **kwargs):
        if selector == "#workflow-step-title":
            return mock_static
        if selector.startswith("#wf-step"):
            return mock_step_widgets[int(selector[-1])]
        if selector == "#preset-select-list":
            return mock_listview
        return MagicMock()

    view.query_one = fake_query_one
    return view, mock_static, mock_step_widgets, mock_listview


def test_WorkflowView_def_on_mount_self__loads_presets_successfully():
    # Normal path: on_mount should load presets into ListView
    engine = MagicMock()
    engine.list_presets.return_value = ["preset1", "preset2"]
    engine.get_preset.side_effect = lambda pid: {"name": f"Name {pid}", "description": f"Desc {pid}"}

    view, _, _, mock_listview = _setup_view(engine)
    view.on_mount()

    mock_listview.clear.assert_called_once()
    assert mock_listview.append.call_count == 2


def test_WorkflowView_def_on_mount_self__handles_non_sqlite3_exception():
    # BUG: _load_presets only catches sqlite3.Error/OperationalError.
    # If engine raises RuntimeError (non-sqlite3), on_mount crashes
    # and ListView is left empty (cleared but nothing appended).
    # Business expectation: any exception should show error in ListView.
    engine = MagicMock()
    engine.list_presets.side_effect = RuntimeError("DB connection lost")

    view, _, _, mock_listview = _setup_view(engine)
    view.on_mount()  # should not raise

    mock_listview.clear.assert_called_once()
    assert mock_listview.append.call_count >= 1


def test_WorkflowView_def_on_mount_self__handles_non_dict_preset():
    # BUG: if get_preset returns a non-dict truthy value (e.g. string),
    # preset.get("name") raises AttributeError which is not caught.
    # Business expectation: should handle gracefully, not crash.
    engine = MagicMock()
    engine.list_presets.return_value = ["preset1"]
    engine.get_preset.return_value = "not-a-dict"

    view, _, _, mock_listview = _setup_view(engine)
    view.on_mount()  # should not raise

    mock_listview.clear.assert_called_once()
    assert mock_listview.append.call_count >= 1

# === WorkflowView.def _render_step_title(self) ===
import pytest
from pathlib import Path
from unittest.mock import MagicMock
from trinitycode.tui.views import WorkflowView


def _make_wf_view(current_step=1, selected_file=None, selected_preset=None, **kwargs):
    view = WorkflowView(engine=MagicMock(), project_path=Path("/tmp"))
    view.current_step = current_step
    view.selected_file = selected_file
    view.selected_preset = selected_preset
    return view


def test_workflowview_render_step_title_shows_file_on_step1():
    # Bug: condition `current_step >= 2` hides file name on step 1 even when file is selected.
    # Business expectation: selected file should always appear in title once set.
    view = _make_wf_view(current_step=1, selected_file=Path("test.py"), selected_preset=None)
    title = view._render_step_title()
    assert "test.py" in title


def test_workflowview_render_step_title_shows_preset_on_step2():
    # Bug: condition `current_step >= 3` hides preset name on step 2 even when preset is selected.
    # Business expectation: selected preset should always appear in title once set.
    view = _make_wf_view(current_step=2, selected_file=Path("test.py"), selected_preset="preset_a")
    title = view._render_step_title()
    assert "preset_a" in title


def test_workflowview_render_step_title_shows_both_on_step3():
    # Normal path: on step 3 both file and preset should appear.
    view = _make_wf_view(current_step=3, selected_file=Path("test.py"), selected_preset="preset_a")
    title = view._render_step_title()
    assert "test.py" in title
    assert "preset_a" in title
    assert "步骤 3/3" in title
    assert "执行监控" in title

# === WorkflowView.def _update_step_display(self) ===
import pytest
from pathlib import Path
from unittest.mock import MagicMock, patch
from trinitycode.tui.views import WorkflowView

def _make_mount_view(current_step=1, selected_file=None, selected_preset=None, **kwargs):
    """构造未挂载的 WorkflowView（compose 不会被消费，query_one 需打桩）。"""
    view = WorkflowView(engine=MagicMock(), project_path=Path('/tmp'))
    view.current_step = current_step
    view.selected_file = selected_file
    view.selected_preset = selected_preset
    return view

def _patch_query_one(view):
    """隔离 Textual DOM：假 widget 替换 query_one，记录 display 赋值。"""
    title = MagicMock(name='title')
    panels = {i: MagicMock(name=f'panel{i}') for i in (1, 2, 3)}

    def fake_query_one(selector, *args, **kwargs):
        if selector == '#workflow-step-title':
            return title
        if selector.startswith('#wf-step'):
            idx = int(selector[-1])
            return panels[idx]
        return MagicMock()
    return (patch.object(view, 'query_one', side_effect=fake_query_one), title, panels)

def test_workflowview_def__update_step_display_self__shows_only_current_step_panel():
    view = _make_mount_view(current_step=2)
    (q, _title, panels) = _patch_query_one(view)
    with q:
        view._update_step_display()
    assert panels[1].display is False
    assert panels[2].display is True
    assert panels[3].display is False

def test_workflowview_def__update_step_display_self__title_reflects_step_and_selections():
    view = _make_mount_view(current_step=3, selected_file=Path('data.csv'), selected_preset='preset-a')
    (q, title, panels) = _patch_query_one(view)
    with q:
        view._update_step_display()
    text = title.update.call_args[0][0]
    assert '步骤 3/3' in text
    assert 'data.csv' in text
    assert 'preset-a' in text
    assert panels[3].display is True
    assert panels[1].display is False
    assert panels[2].display is False

# === WorkflowView.def _load_presets(self) ===
import pytest
from unittest.mock import MagicMock
from trinitycode.tui.views import WorkflowView


def test_load_presets_non_sqlite_exception_shows_error():
    # Bug: except only catches sqlite3.Error/OperationalError; RuntimeError
    # propagates, leaving list cleared with no error feedback.
    # Business: any failure should append an error item with name="__error__".
    view = MagicMock()
    view.engine.list_presets.side_effect = RuntimeError("connection lost")
    mock_lv = MagicMock()
    view.query_one.return_value = mock_lv

    try:
        WorkflowView._load_presets(view)
    except Exception:
        pass  # Bug: exception should be caught internally, not propagated

    assert mock_lv.append.call_count == 1
    appended_item = mock_lv.append.call_args.args[0]
    assert appended_item.name == "__error__"


def test_load_presets_non_dict_preset_shows_error():
    # Bug: get_preset returns truthy non-dict → .get() raises AttributeError,
    # not caught. Business: should append error item with name="__error__".
    view = MagicMock()
    view.engine.list_presets.return_value = ["preset1"]
    view.engine.get_preset.return_value = "not_a_dict"
    mock_lv = MagicMock()
    view.query_one.return_value = mock_lv

    try:
        WorkflowView._load_presets(view)
    except Exception:
        pass  # Bug: exception should be caught internally, not propagated

    assert mock_lv.append.call_count == 1
    appended_item = mock_lv.append.call_args.args[0]
    assert appended_item.name == "__error__"


def test_load_presets_list_presets_returns_none_shows_error():
    # Bug: list_presets() returns None → for-loop raises TypeError,
    # not caught. Business: should append error item with name="__error__".
    view = MagicMock()
    view.engine.list_presets.return_value = None
    mock_lv = MagicMock()
    view.query_one.return_value = mock_lv

    try:
        WorkflowView._load_presets(view)
    except Exception:
        pass  # Bug: exception should be caught internally, not propagated

    assert mock_lv.append.call_count == 1
    appended_item = mock_lv.append.call_args.args[0]
    assert appended_item.name == "__error__"

# === WorkflowView.def _update_file_info(self, path: Path) ===
import pytest
from pathlib import Path
from unittest.mock import MagicMock, patch
from trinitycode.tui.views import WorkflowView


def _make_load_view(**kwargs):
    """Create a mock view with query_one returning a mock Static widget."""
    view = MagicMock()
    view.query_one = MagicMock(return_value=MagicMock())
    return view


def test_update_file_info_size_formatting_mb_file(tmp_path):
    # Bug: size formatting only handles B and KB; files >= 1MB show KB instead of MB
    # Expected: should format as MB for files >= 1MB
    view = _make_load_view()
    file_path = tmp_path / "large.txt"
    file_path.write_bytes(b"x" * (2 * 1024 * 1024))  # 2MB file

    WorkflowView._update_file_info(view, file_path)

    content = view.query_one.return_value.update.call_args[0][0]
    assert "MB" in content  # Expected: "2.0 MB" not "2048.0 KB"


def test_update_file_info_lines_zero_for_unreadable_file(tmp_path):
    # Bug: when file can't be opened, lines shows 0 instead of indicating unavailability
    # Expected: should show N/A or error indicator, not "0"
    view = _make_load_view()
    file_path = tmp_path / "test.txt"
    file_path.write_text("hello\nworld\n")

    with patch('builtins.open', side_effect=PermissionError("denied")):
        WorkflowView._update_file_info(view, file_path)

    content = view.query_one.return_value.update.call_args[0][0]
    lines_part = content.split("行数")[1].split("\n")[0]
    assert "N/A" in lines_part  # 不可读文件显示 N/A，不是误导性的 0


def test_update_file_info_nonexistent_file_shows_error(tmp_path):
    # Invariant: nonexistent file should show error message, not crash
    view = _make_load_view()
    file_path = tmp_path / "nonexistent.txt"

    WorkflowView._update_file_info(view, file_path)

    content = view.query_one.return_value.update.call_args[0][0]
    assert "读取失败" in content

# === WorkflowView.def _update_preset_detail(self, preset_id: str) ===
import pytest
from unittest.mock import MagicMock
from trinitycode.tui.views import WorkflowView


def _make_preset_view(preset=None, spec=None, history=(0.0, 0, 0.0), **kwargs):
    # 不用 spec=WorkflowView——engine 是实例属性（不在类上），spec 会禁止访问
    view = MagicMock()
    view.engine.get_preset.return_value = preset
    view.engine.get_preset_spec.return_value = spec
    view._preset_history_stats.return_value = history
    return view


def test_WorkflowView_def__update_preset_detail_self__preset_id__str__output_key_none():
    # Bug: step.get("output_key", "") returns None (not "") when key exists with None value.
    # f"→ {ok}" renders "→ None" instead of "→ ".
    view = _make_preset_view(
        preset={"name": "ok", "description": "ok"},
        spec={"pipeline": [{"node_id": "n1", "output_key": None}]},
    )
    WorkflowView._update_preset_detail(view, "p1")
    content = view.query_one.return_value.update.call_args[0][0]
    assert "→ None" not in content


def test_WorkflowView_def__update_preset_detail_self__preset_id__str__name_none():
    # Bug: preset.get("name") or spec.get("name", "") yields None when spec["name"] is None.
    # f-string renders "None" instead of empty string.
    view = _make_preset_view(
        preset={"name": None},
        spec={"name": None},
    )
    WorkflowView._update_preset_detail(view, "p1")
    content = view.query_one.return_value.update.call_args[0][0]
    assert "None" not in content


def test_WorkflowView_def__update_preset_detail_self__preset_id__str__desc_none():
    # Bug: same fallback issue — desc can be None and renders "None".
    view = _make_preset_view(
        preset={"name": "ok", "description": None},
        spec={"name": "ok", "description": None, "pipeline": []},
    )
    WorkflowView._update_preset_detail(view, "p1")
    content = view.query_one.return_value.update.call_args[0][0]
    assert "None" not in content

# === WorkflowView.def go_to_step(self, step: int) ===
import pytest
from unittest.mock import MagicMock
from trinitycode.tui.views import WorkflowView


def test_go_to_step_rejects_float_input():
    # Bug: go_to_step(2.5) passes 1 <= 2.5 <= 3, sets current_step=2.5 (non-integer)
    # Expected: step must be int in [1,3]; float should be rejected, state unchanged
    view = WorkflowView.__new__(WorkflowView)
    view.current_step = 1
    view._update_step_display = MagicMock()
    view.post_message = MagicMock()

    view.go_to_step(2.5)

    assert view.current_step == 1  # float must not corrupt step state


def test_go_to_step_ignores_zero_keeps_state():
    # Bug: go_to_step(0) silently ignores invalid step — no exception, no feedback
    # Expected: out-of-range step must not change current_step; state stays at 2
    view = WorkflowView.__new__(WorkflowView)
    view.current_step = 2
    view._update_step_display = MagicMock()
    view.post_message = MagicMock()

    view.go_to_step(0)

    assert view.current_step == 2  # invalid step must not corrupt state
    view._update_step_display.assert_not_called()  # display must not update
    view.post_message.assert_not_called()  # no message posted


def test_go_to_step_ignores_overflow_keeps_state():
    # Bug: go_to_step(4) silently ignores — same silent-failure defect as step=0
    # Expected: out-of-range step must not change current_step; state stays at 2
    view = WorkflowView.__new__(WorkflowView)
    view.current_step = 2
    view._update_step_display = MagicMock()
    view.post_message = MagicMock()

    view.go_to_step(4)

    assert view.current_step == 2  # invalid step must not corrupt state
    view._update_step_display.assert_not_called()  # display must not update
    view.post_message.assert_not_called()  # no message posted

# === WorkflowView.def next_step(self) ===
import pytest
from unittest.mock import patch, MagicMock
from trinitycode.tui.views import WorkflowView


def test_WorkflowView_next_step_no_op_at_step_3():
    # 缺陷：next_step 在已是最后一步(step 3)时应为 no-op，
    # 但当前实现仍调用 go_to_step(3) → 重复 post_message(StepChanged(3)) 和 _update_step_display()。
    # 业务不变量：StepChanged 只在步骤真正变化时才应发出。
    view = WorkflowView.__new__(WorkflowView)
    view.current_step = 3
    view.selected_file = MagicMock()
    view.selected_preset = "preset1"

    with patch.object(view, "_update_step_display") as mock_update, \
         patch.object(view, "post_message") as mock_post:
        view.next_step()

    mock_post.assert_not_called()
    mock_update.assert_not_called()
    assert view.current_step == 3


def test_WorkflowView_next_step_rejects_advance_without_file():
    # 缺陷：next_step 从 step 1 前进时应要求已选择文件，
    # 但当前实现无条件前进，允许跳过文件选择步骤。
    # 业务不变量：未选文件时 current_step 必须仍为 1。
    view = WorkflowView.__new__(WorkflowView)
    view.current_step = 1
    view.selected_file = None
    view.selected_preset = None

    with patch.object(view, "_update_step_display") as mock_update, \
         patch.object(view, "post_message") as mock_post:
        view.next_step()

    assert view.current_step == 1
    mock_post.assert_not_called()
    mock_update.assert_not_called()


def test_WorkflowView_next_step_rejects_advance_without_preset():
    # 缺陷：next_step 从 step 2 前进时应要求已选择预设，
    # 但当前实现无条件前进，允许跳过预设选择步骤。
    # 业务不变量：未选预设时 current_step 必须仍为 2。
    view = WorkflowView.__new__(WorkflowView)
    view.current_step = 2
    view.selected_file = MagicMock()
    view.selected_preset = None

    with patch.object(view, "_update_step_display") as mock_update, \
         patch.object(view, "post_message") as mock_post:
        view.next_step()

    assert view.current_step == 2
    mock_post.assert_not_called()
    mock_update.assert_not_called()

# === WorkflowView.def prev_step(self) ===
import pytest
from unittest.mock import MagicMock, patch
from trinitycode.tui.views import WorkflowView


def _make_step_view(step: int = 1, **kwargs) -> WorkflowView:
    # 绕过 __init__/Container 挂载需求，直接构造状态并 mock 依赖
    view = object.__new__(WorkflowView)
    view.current_step = step
    view.post_message = MagicMock()
    return view


def test_WorkflowView_def_prev_step_self__normal_back_from_step2():
    # 不变量：从步骤2回退应到达步骤1，并广播一次 StepChanged(1)
    view = _make_step_view(step=2)
    with patch.object(WorkflowView, "_update_step_display") as upd:
        view.prev_step()
    assert view.current_step == 1
    # StepChanged 实例无 __eq__——比较 step 属性而非实例相等
    assert view.post_message.call_count == 1
    sent = view.post_message.call_args.args[0]
    assert isinstance(sent, WorkflowView.StepChanged)
    assert sent.step == 1
    upd.assert_called_once()


def test_WorkflowView_def_prev_step_self__clamps_at_step1():
    # 边界：步骤1再回退必须停留在步骤1，不得越界到 0 或负数
    view = _make_step_view(step=1)
    with patch.object(WorkflowView, "_update_step_display"):
        view.prev_step()
    assert view.current_step == 1


def test_WorkflowView_def_prev_step_self__no_op_at_step1_emits_no_event():
    # 缺陷：步骤1调用 prev_step 是无操作，但代码仍走 go_to_step 广播
    # StepChanged(1) 并刷新显示——无操作不应产生事件/刷新。
    # 期望：无操作时 post_message 与 _update_step_display 均不被调用。
    view = _make_step_view(step=1)
    with patch.object(WorkflowView, "_update_step_display") as upd:
        view.prev_step()
    assert view.current_step == 1
    view.post_message.assert_not_called()
    upd.assert_not_called()

# === WorkflowView.def on_file_tree_file_selected(self, event: FileTree.FileSelected) ===
import pytest
from unittest.mock import MagicMock, patch
from pathlib import Path
from trinitycode.tui.views import WorkflowView


def _make_file_view(current_step=1, selected_file=None, **kwargs):
    """Create a WorkflowView without Textual app initialization.

    注意：不设 display——Textual DOM 的 display property setter 需要 styles
    （__new__ 绕过 __init__ 时未初始化会 AttributeError）。
    """
    view = WorkflowView.__new__(WorkflowView)
    view.engine = MagicMock()
    view.project_path = Path("/tmp")
    view.current_step = current_step
    view.selected_file = selected_file
    view.selected_preset = None
    return view


def test_WorkflowView_def_on_file_tree_file_selected_self__event__filetree_fileselected__rejects_none_path():
    # Bug: event.path = None 被接受，selected_file 被覆盖为 None，步骤仍推进
    # 业务逻辑：None 路径应被拒绝，selected_file 不应被覆盖，步骤不应推进
    view = _make_file_view(current_step=1, selected_file=Path("/tmp/existing.py"))
    view.query_one = MagicMock(return_value=MagicMock())
    event = MagicMock()
    event.path = None
    with patch.object(view, '_update_file_info') as mock_update:
        with patch.object(view, 'next_step') as mock_next:
            view.on_file_tree_file_selected(event)
            assert view.selected_file == Path("/tmp/existing.py")  # 不应被 None 覆盖
            assert not mock_next.called  # 不应推进步骤


def test_WorkflowView_def_on_file_tree_file_selected_self__event__filetree_fileselected__updates_state_on_step2():
    # 不变量：步骤2选择文件后，selected_file 更新，文件信息刷新，不推进步骤
    view = _make_file_view(current_step=2)
    mock_widget = MagicMock()
    view.query_one = MagicMock(return_value=mock_widget)
    event = MagicMock()
    event.path = Path("/tmp/new_file.py")
    with patch.object(view, '_update_file_info') as mock_update:
        view.on_file_tree_file_selected(event)
        assert view.selected_file == Path("/tmp/new_file.py")
        mock_update.assert_called_once_with(Path("/tmp/new_file.py"))
        assert view.current_step == 2  # 步骤2不推进


def test_WorkflowView_def_on_file_tree_file_selected_self__event__filetree_fileselected__does_not_advance_when_file_info_fails():
    # Bug: 文件不存在时 _update_file_info 内部捕获异常显示错误，但 next_step 仍被调用
    # 业务逻辑：文件信息加载失败时不应推进到步骤2
    view = _make_file_view(current_step=1)
    mock_widget = MagicMock()
    view.query_one = MagicMock(return_value=mock_widget)
    event = MagicMock()
    event.path = Path("/tmp/nonexistent_file_12345.py")
    with patch.object(view, 'next_step') as mock_next:
        view.on_file_tree_file_selected(event)
        assert not mock_next.called

# === WorkflowView.def on_list_view_selected(self, event: ListView.Selected) ===
import pytest
from unittest.mock import MagicMock, patch
from pathlib import Path
from trinitycode.tui.views import WorkflowView


def _make_event(item_name="preset-1", list_id="preset-select-list", item="auto", no_item=False):
    # item 默认构造（auto）——原默认 None 会让所有选中事件变成空事件
    event = MagicMock()
    event.list_view.id = list_id
    if no_item:
        event.item = None
    elif item == "auto":
        event.item = MagicMock()
        event.item.name = item_name
    else:
        event.item = item
        event.item.name = item_name
    return event


def test_on_list_view_selected_step1_should_not_process_preset():
    # Bug: no current_step guard — on step 1 the method sets selected_preset and
    # calls next_step(), bypassing the required file-selection step.
    # Business logic: preset selection must only work on step 2.
    view = WorkflowView(engine=MagicMock(), project_path=Path("/tmp"))
    view.current_step = 1
    with patch.object(view, '_update_preset_detail') as mock_detail, \
         patch.object(view, 'next_step') as mock_next:
        event = _make_event(item_name="preset-1")
        view.on_list_view_selected(event)
        assert view.selected_preset is None
        mock_detail.assert_not_called()
        mock_next.assert_not_called()


def test_on_list_view_selected_step3_should_not_call_next_step():
    # Bug: on step 3 next_step() is called unconditionally; go_to_step(3) posts a
    # redundant StepChanged(3) message and re-renders the title.
    # Business logic: on step 3 re-selecting a preset should update detail only,
    # not trigger a step transition.
    view = WorkflowView(engine=MagicMock(), project_path=Path("/tmp"))
    view.current_step = 3
    with patch.object(view, '_update_preset_detail') as mock_detail, \
         patch.object(view, 'next_step') as mock_next:
        event = _make_event(item_name="preset-1")
        view.on_list_view_selected(event)
        assert view.selected_preset == "preset-1"
        mock_detail.assert_called_once_with("preset-1")
        mock_next.assert_not_called()


def test_on_list_view_selected_none_item_does_not_crash():
    # Bug: event.item is None — the guard `event.item and event.item.name` handles
    # it, but we verify state is unchanged and no crash occurs.
    view = WorkflowView(engine=MagicMock(), project_path=Path("/tmp"))
    view.current_step = 2
    with patch.object(view, '_update_preset_detail') as mock_detail, \
         patch.object(view, 'next_step') as mock_next:
        event = _make_event(item=None, no_item=True)
        view.on_list_view_selected(event)
        assert view.selected_preset is None
        mock_detail.assert_not_called()
        mock_next.assert_not_called()


def test_on_list_view_selected_error_item_is_filtered():
    # Bug: __error__ sentinel item must be filtered — should not set preset or advance.
    view = WorkflowView(engine=MagicMock(), project_path=Path("/tmp"))
    view.current_step = 2
    with patch.object(view, '_update_preset_detail') as mock_detail, \
         patch.object(view, 'next_step') as mock_next:
        event = _make_event(item_name="__error__")
        view.on_list_view_selected(event)
        assert view.selected_preset is None
        mock_detail.assert_not_called()
        mock_next.assert_not_called()


def test_on_list_view_selected_empty_item_is_filtered():
    # Bug: __empty__ sentinel item must be filtered — should not set preset or advance.
    view = WorkflowView(engine=MagicMock(), project_path=Path("/tmp"))
    view.current_step = 2
    with patch.object(view, '_update_preset_detail') as mock_detail, \
         patch.object(view, 'next_step') as mock_next:
        event = _make_event(item_name="__empty__")
        view.on_list_view_selected(event)
        assert view.selected_preset is None
        mock_detail.assert_not_called()
        mock_next.assert_not_called()


def test_on_list_view_selected_wrong_list_view_ignored():
    # Bug: event from a different list_view id must be ignored entirely.
    view = WorkflowView(engine=MagicMock(), project_path=Path("/tmp"))
    view.current_step = 2
    with patch.object(view, '_update_preset_detail') as mock_detail, \
         patch.object(view, 'next_step') as mock_next:
        event = _make_event(item_name="preset-1", list_id="other-list")
        view.on_list_view_selected(event)
        assert view.selected_preset is None
        mock_detail.assert_not_called()
        mock_next.assert_not_called()


def test_on_list_view_selected_step2_valid_preset_advances():
    # Normal path: on step 2, a valid preset selection sets selected_preset,
    # updates detail, and advances to step 3 via go_to_step(3).
    view = WorkflowView(engine=MagicMock(), project_path=Path("/tmp"))
    view.current_step = 2
    with patch.object(view, '_update_preset_detail') as mock_detail, \
         patch.object(view, 'go_to_step') as mock_go_to:
        event = _make_event(item_name="preset-1")
        view.on_list_view_selected(event)
        assert view.selected_preset == "preset-1"
        mock_detail.assert_called_once_with("preset-1")
        mock_go_to.assert_called_once_with(3)

# === WorkflowView.def get_workflow_log(self) ===
import pytest
from pathlib import Path
from unittest.mock import MagicMock, patch
from textual.widgets import RichLog
from trinitycode.tui.views import WorkflowView

def _make_nodes_view(**kwargs):
    return WorkflowView(MagicMock(), Path('/tmp/project'))

def test_workflowview_def_get_workflow_log_self__returns_richlog_widget():
    view = _make_nodes_view()
    fake_log = MagicMock(spec=RichLog)
    with patch.object(view, 'query_one', return_value=fake_log) as query:
        result = view.get_workflow_log()
    assert result is fake_log
    query.assert_called_once_with('#workflow-log', RichLog)

def test_workflowview_def_get_workflow_log_self__returns_same_instance_across_calls():
    view = _make_nodes_view()
    fake_log = MagicMock(spec=RichLog)
    with patch.object(view, 'query_one', return_value=fake_log):
        first = view.get_workflow_log()
        second = view.get_workflow_log()
    assert first is second
    assert first is fake_log

# === WorkflowView.def reset(self) ===
import pytest
from unittest.mock import MagicMock
from trinitycode.tui.views import WorkflowView

def _make_config_view(**kwargs):
    view = WorkflowView.__new__(WorkflowView)
    view.current_step = 3
    view.selected_file = MagicMock()
    view.selected_preset = 'some_preset'
    view._update_step_display = MagicMock()
    mock_pipeline = MagicMock()
    mock_log = MagicMock()
    view.get_pipeline = MagicMock(return_value=mock_pipeline)
    view.get_workflow_log = MagicMock(return_value=mock_log)
    return (view, mock_pipeline, mock_log)

def test_WorkflowView_def_reset_self__resets_state_fields():
    (view, _, _) = _make_config_view()
    view.reset()
    assert view.current_step == 1
    assert view.selected_file is None
    assert view.selected_preset is None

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
