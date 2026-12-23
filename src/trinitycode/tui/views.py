"""TrinityCode TUI 视图组件。

包含 6 个核心视图：
- DashboardView: 主屏，左活动 + 右任务（主次分明）+ 底统计
- WorkflowView: 工作流执行（文件树→选预设→管道进度+日志）
- NodesView: 节点浏览（按类型分组过滤）
- PresetsView: 预设浏览
- HistoryView: 执行历史（含 token/修复轮次）
- ConfigView: 配置查看

颜色方案 Tokyo Night（markup 用 [#hex] 标签，Textual CSS 不支持自定义标签）。
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

from textual.containers import Container, Horizontal, Vertical, VerticalScroll
from textual.message import Message
from textual.widgets import Label, ListItem, ListView, RichLog, Static

from trinitycode.tui.widgets import (
    C,
    NODE_TYPE_META,
    ActivityList,
    DashboardCard,
    FileTree,
    NodeTypeFilter,
    PipelineProgress,
    StatBar,
    TrinityClosureView,
    classify_node,
)


class ItemSelected(Message):
    """列表项被选中时发出的消息（用于更新详情面板）。"""

    def __init__(self, view_name: str, item_id: str, detail: dict[str, Any]) -> None:
        if not isinstance(view_name, str):
            raise TypeError(f"view_name 必须是 str，实际 {type(view_name).__name__}")
        if not isinstance(item_id, str):
            raise TypeError(f"item_id 必须是 str，实际 {type(item_id).__name__}")
        super().__init__()
        self.view_name = view_name
        self.item_id = item_id
        self.detail = dict(detail) if detail else {}  # 防御性拷贝


# =============================================================================
# Dashboard 主屏
# =============================================================================

class DashboardView(Container):
    """Dashboard 主屏视图。

    布局：
    - 顶部状态条：LLM 状态 + 项目路径
    - 中部左右分栏：
      左：最近活动（ActivityList）
      右：快捷任务（生成测试大卡片 + 分析/修复小卡片）
    - 底部统计带：节点/预设/历史/Token/成功率
    """

    def __init__(self, engine: Any, project_path: Path, llm_status: str = "未配置", id: str = "view-dashboard") -> None:
        super().__init__(id=id)
        self.engine = engine
        self.project_path = project_path
        self.llm_status = llm_status
        self.display = False

    def compose(self) -> Any:
        # 顶部状态条
        yield Static(self._render_status_bar(), classes="dash-status-bar", id="dash-status")

        # 中部左右分栏
        with Horizontal(classes="dash-body", id="dash-body"):
            # 左：最近活动
            with Vertical(classes="dash-activity", id="dash-activity-col"):
                yield Static(f"[{C.PURPLE} bold]最近活动[/]", classes="section-header")
                yield ActivityList(self.engine, limit=8)

            # 右：快捷任务
            with Vertical(classes="dash-tasks", id="dash-tasks-col"):
                yield Static(f"[{C.PURPLE} bold]快捷任务[/]", classes="section-header")
                # 主卡片：生成测试（最高频）
                yield DashboardCard(
                    "▶", "生成测试", "选源文件 → 选预设 → 看进度",
                    "generate", "gen", variant="primary",
                )
                # 两个小卡片
                with Horizontal(classes="small-cards-row"):
                    yield DashboardCard(
                        "◈", "分析代码", "复杂度/架构/审查",
                        "analyze", "ana", variant="small",
                    )
                    yield DashboardCard(
                        "✦", "修复测试", "失败闭环自修复",
                        "repair", "fix", variant="small",
                    )
                # 历史入口
                yield DashboardCard(
                    "≡", "执行历史", "复盘 · 重新执行",
                    "history", "his", variant="small",
                )

        # 三元闭包可视化
        yield TrinityClosureView()

        # 底部统计带
        yield StatBar(self.engine)

    def _render_status_bar(self) -> str:
        """渲染顶部状态条。"""
        # LLM 状态颜色：已配置=绿，未配置=黄
        if "未配置" in self.llm_status:
            llm_part = f"[{C.ORANGE}]● {self.llm_status}[/]"
        else:
            llm_part = f"[{C.GREEN}]● {self.llm_status}[/]"
        # 最近成功率（从 DB 算）
        rate = self._recent_success_rate()
        if rate is not None:
            if rate >= 0.8:
                rate_part = f"[{C.GREEN}]成功率 {rate:.0%}[/]"
            elif rate >= 0.5:
                rate_part = f"[{C.ORANGE}]成功率 {rate:.0%}[/]"
            else:
                rate_part = f"[{C.RED}]成功率 {rate:.0%}[/]"
        else:
            rate_part = f"[{C.MUTED}]无历史[/]"
        return (
            f"  {llm_part}  "
            f"[{C.BORDER}]│[/]  "
            f"[{C.MUTED}]项目[/] [{C.CYAN}]{self.project_path.name}[/]  "
            f"[{C.BORDER}]│[/]  "
            f"{rate_part}"
        )

    def _recent_success_rate(self) -> float | None:
        """从 DB 算最近 20 次成功率。"""
        try:
            conn = self.engine.conn
            if conn is None:
                return None
            cursor = conn.cursor()
            cursor.execute(
                "SELECT AVG(CAST(success AS FLOAT)) FROM ("
                "SELECT success FROM execution_history ORDER BY created_at DESC LIMIT 20"
                ")"
            )
            row = cursor.fetchone()
            return row[0] if row and row[0] is not None else None
        except Exception:
            return None

    def refresh_view(self) -> None:
        """刷新 Dashboard。"""
        self.query_one("#dash-status", Static).update(self._render_status_bar())
        self.query_one(ActivityList).refresh_activity()
        self.query_one(StatBar).refresh_stats()

    def on_dashboard_card_selected(self, event: DashboardCard.Selected) -> None:
        """卡片被选中，由 App 监听处理。"""
        pass


# =============================================================================
# 工作流执行视图
# =============================================================================

class WorkflowView(Container):
    """工作流执行视图。

    三步式流程：
    1. 选择源文件（文件树）
    2. 选择预设（含详情：节点数/预期输出/平均耗时）
    3. 执行监控（管道进度 + 实时日志）
    """

    class StepChanged(Message):
        def __init__(self, step: int) -> None:
            super().__init__()
            self.step = step

    def __init__(self, engine: Any, project_path: Path, id: str = "view-workflow") -> None:
        super().__init__(id=id)
        self.engine = engine
        self.project_path = project_path
        self.display = False
        self.current_step = 1
        self.selected_file: Path | None = None
        self.selected_preset: str | None = None

    def compose(self) -> Any:
        # 步骤标题
        yield Static(self._render_step_title(), classes="workflow-step", id="workflow-step-title")

        with Container(id="workflow-content"):
            # 步骤1: 文件树 + 文件信息
            with Horizontal(classes="file-tree-container", id="wf-step1"):
                with Vertical(classes="tree-col"):
                    yield Static(f"[{C.PURPLE} bold]项目文件[/]", classes="section-header")
                    yield FileTree(self.project_path)
                with Vertical(classes="file-info-col", id="file-info-panel"):
                    yield Static(f"[{C.PURPLE} bold]文件信息[/]", classes="section-header")
                    yield Static(f"[{C.MUTED}]选中文件后显示信息[/]", id="file-info-content")

            # 步骤2: 预设选择 + 预设详情
            with Horizontal(classes="preset-list-container", id="wf-step2"):
                with Vertical(classes="preset-list-col"):
                    yield Static(f"[{C.PURPLE} bold]选择预设[/]", classes="section-header")
                    yield ListView(id="preset-select-list")
                with Vertical(classes="preset-detail-col", id="preset-detail-panel"):
                    yield Static(f"[{C.PURPLE} bold]预设详情[/]", classes="section-header")
                    yield Static(f"[{C.MUTED}]选择预设查看详情[/]", id="preset-detail-content")

            # 步骤3: 执行监控
            with Vertical(id="wf-step3"):
                with Container(classes="pipeline-container"):
                    yield Static(f"[{C.PURPLE} bold]管道进度[/]", classes="section-header")
                    yield PipelineProgress()
                with Container(classes="log-container"):
                    yield Static(f"[{C.PURPLE} bold]实时日志[/]", classes="section-header")
                    yield RichLog(id="workflow-log", wrap=True, markup=True)

    def on_mount(self) -> None:
        self._update_step_display()
        self._load_presets()

    def _render_step_title(self) -> str:
        step_desc = {1: "选择源文件", 2: "选择预设", 3: "执行监控"}.get(self.current_step, "")
        # 显示当前选择——文件选了就显示（不限步骤），预设同理
        info = ""
        if self.selected_file:
            info = f"  [{C.MUTED}]文件:[/] [{C.CYAN}]{self.selected_file.name}[/]"
        if self.selected_preset:
            info += f"  [{C.MUTED}]预设:[/] [{C.PURPLE}]{self.selected_preset}[/]"
        return f"[{C.CYAN} bold]步骤 {self.current_step}/3[/]  [{C.TEXT}]{step_desc}[/]{info}"

    def _update_step_display(self) -> None:
        try:
            self.query_one("#workflow-step-title", Static).update(self._render_step_title())
        except Exception:
            pass  # 未挂载（widget 树未建）——不崩
        for i in range(1, 4):
            try:
                widget = self.query_one(f"#wf-step{i}")
                widget.display = (i == self.current_step)
            except Exception:
                pass  # widget 未挂载——跳过

    def _load_presets(self) -> None:
        """加载预设列表（带分类提示）。"""
        try:
            lv = self.query_one("#preset-select-list", ListView)
        except Exception:
            return  # 未挂载——不崩
        lv.clear()
        try:
            presets = []
            has_error = False
            result = self.engine.list_presets()
            if result is None:
                # list_presets 返回 None——引擎异常，不是“暂无预设”
                lv.append(ListItem(Label(f"[{C.RED}]读取失败: list_presets() 返回 None[/]", markup=True), name="__error__"))
                return
            for preset_id in result:
                preset = self.engine.get_preset(preset_id)
                if preset is None:
                    preset = {}
                if not isinstance(preset, dict):
                    lv.append(ListItem(Label(f"[{C.RED}]预设数据异常: {type(preset).__name__}[/]", markup=True), name="__error__"))
                    has_error = True
                    continue
                presets.append((preset_id, preset))

            if not presets:
                if not has_error:
                    lv.append(ListItem(Label(f"[{C.MUTED}]暂无预设[/]", markup=True), name="__empty__"))
                return  # 已报错——不再用“暂无预设”覆盖错误反馈

            for preset_id, preset in presets:
                name = preset.get("name", "")
                desc = (preset.get("description", "") or "")[:50]
                label_text = (
                    f"[{C.PURPLE} bold]{preset_id}[/]  [{C.TEXT}]{name}[/]\n"
                    f"  [{C.MUTED}]{desc}[/]"
                )
                lv.append(ListItem(Label(label_text, markup=True), name=preset_id))
        except Exception as e:  # 非 sqlite 异常也优雅降级
            lv.append(ListItem(Label(f"[{C.RED}]读取失败: {e}[/]", markup=True), name="__error__"))

    def _update_file_info(self, path: Path) -> bool:
        """更新文件信息面板。返回是否成功（供步骤推进判断）。"""
        try:
            if not path.exists():
                content = f"[{C.RED}]读取失败: 文件不存在: {path}[/]"
                self.query_one("#file-info-content", Static).update(content)
                return False
            if path.is_dir():
                content = f"[{C.RED}]不是文件: {path}（目录不可作为源文件）[/]"
                self.query_one("#file-info-content", Static).update(content)
                return False
            size = path.stat().st_size
            lines: int | None = None
            try:
                with open(path, "r", encoding="utf-8", errors="ignore") as f:
                    lines = sum(1 for _ in f)
            except Exception:
                # 不可读——返回 False（不是误导性的 N/A 成功）
                content = f"[{C.RED}]读取失败: 文件不可读: {path}[/]"
                try:
                    self.query_one("#file-info-content", Static).update(content)
                except Exception:
                    pass
                return False
            lines_str = str(lines) if lines is not None else "N/A"
            # 大小格式化：B/KB/MB
            if size < 1024:
                size_str = f"{size} B"
            elif size < 1024 * 1024:
                size_str = f"{size / 1024:.1f} KB"
            else:
                size_str = f"{size / (1024 * 1024):.1f} MB"
            suffix = path.suffix or "无"
            content = (
                f"[{C.MUTED}]文件名:[/] [{C.TEXT}]{path.name}[/]\n"
                f"[{C.MUTED}]路径:[/]  [{C.TEXT}]{str(path.parent)[-40:]}[/]\n"
                f"\n"
                f"[{C.MUTED}]类型:[/]   [{C.CYAN}]{suffix}[/]\n"
                f"[{C.MUTED}]大小:[/]   [{C.TEXT}]{size_str}[/]\n"
                f"[{C.MUTED}]行数:[/]   [{C.TEXT}]{lines_str}[/]\n"
                f"\n"
                f"[{C.MUTED} italic]Enter 进入下一步[/]"
            )
        except Exception as e:
            content = f"[{C.RED}]读取失败: {e}[/]"
            success = False
        else:
            success = True
        try:
            self.query_one("#file-info-content", Static).update(content)
        except Exception:
            pass  # 未挂载——不崩
        return success

    def _update_preset_detail(self, preset_id: str | None) -> None:
        """更新预设详情面板。"""
        engine = getattr(self, "engine", None)
        if not preset_id:
            content = f"[{C.MUTED}]未选择预设[/]"
            try:
                self.query_one("#preset-detail-content", Static).update(content)
            except Exception:
                pass
            return
        try:
            preset = (engine.get_preset(preset_id) if engine else {}) or {}
            spec = (engine.get_preset_spec(preset_id) if engine else {}) or {}
            name = preset.get("name") or spec.get("name") or ""
            desc = preset.get("description") or spec.get("description") or ""
            pipeline = spec.get("pipeline") or preset.get("pipeline") or []

            # 统计该预设历史执行情况
            avg_time, exec_count, success_rate = self._preset_history_stats(preset_id)

            lines = [
                f"[{C.PURPLE} bold]{preset_id}[/]",
                f"[{C.TEXT} bold]{name}[/]",
                "",
                f"[{C.MUTED}]描述:[/]",
                f"  [{C.TEXT}]{desc}[/]",
                "",
                f"[{C.MUTED}]管道节点:[/] [{C.CYAN}]{len(pipeline)}[/] 个",
            ]
            if pipeline:
                lines.append("")
            for i, step in enumerate(pipeline, 1):
                if isinstance(step, dict):
                    nid = step.get("node_id") or step.get("node", "") or ""
                    ok = step.get("output_key", "") or ""
                    lines.append(f"  [{C.CYAN} bold]{i}.[/] [{C.TEXT}]{nid}[/] [{C.MUTED}]→ {ok}[/]")
                else:
                    lines.append(f"  [{C.CYAN} bold]{i}.[/] [{C.TEXT}]{step}[/]")

            if exec_count > 0:
                lines.append("")
                lines.append(f"[{C.MUTED}]执行统计:[/]")
                lines.append(
                    f"  次数 [{C.CYAN}]{exec_count}[/]  "
                    f"耗时 [{C.TEXT}]{avg_time:.0f}ms[/]  "
                    f"成功率 [{C.GREEN}]{success_rate:.0%}[/]"
                )

            lines.append("")
            lines.append(f"[{C.MUTED} italic]Enter 开始执行[/]")
            content = "\n".join(lines)
        except Exception as e:
            content = f"[{C.RED}]读取详情失败: {e}[/]"
        try:
            self.query_one("#preset-detail-content", Static).update(content)
        except Exception:
            pass  # 未挂载——不崩

    def _preset_history_stats(self, preset_id: str) -> tuple[float, int, float]:
        """从 DB 取该预设的历史统计。返回 (平均耗时, 执行次数, 成功率)。"""
        try:
            conn = self.engine.conn
            if conn is None:
                return (0.0, 0, 0.0)
            cursor = conn.cursor()
            cursor.execute(
                "SELECT COUNT(*), AVG(latency_ms), AVG(CAST(success AS FLOAT)) "
                "FROM execution_history WHERE target_id = ?",
                (preset_id,),
            )
            row = cursor.fetchone()
            if row and row[0] and row[0] > 0:
                return (row[1] or 0.0, row[0], row[2] or 0.0)
        except Exception:
            pass
        return (0.0, 0, 0.0)

    def go_to_step(self, step: int) -> None:
        if not isinstance(step, int) or isinstance(step, bool):
            return  # 非整数（float 等）——拒绝，状态不变
        if not (1 <= step <= 3):
            return
        # 前置条件不满足时夹到最高可达步骤（不整个拒绝——跳到能做的那步）
        if step >= 2 and not self.selected_file:
            step = 1
        if step >= 3 and not self.selected_preset:
            step = 2
        if step == self.current_step:
            return  # 不重复发事件
        self.current_step = step
        self._update_step_display()
        self.post_message(self.StepChanged(step))

    def next_step(self) -> None:
        if self.current_step >= 3:
            return  # 已在最后一步——不前进
        # step 1→2 需要已选文件；step 2→3 需要已选预设
        if self.current_step == 1 and not self.selected_file:
            return  # 未选文件——不前进
        if self.current_step == 2 and not self.selected_preset:
            return  # 未选预设——不前进
        self.go_to_step(min(self.current_step + 1, 3))

    def prev_step(self) -> None:
        if self.current_step <= 1:
            return  # 已在 step 1——不后退、不发事件
        self.go_to_step(self.current_step - 1)

    def on_file_tree_file_selected(self, event: FileTree.FileSelected) -> None:
        if event.path is None:
            self.selected_file = None  # 选中 None——清除已选文件
            return
        path = Path(event.path)
        info_ok = True
        try:
            info_ok = self._update_file_info(path)
        except Exception:
            info_ok = False  # 文件信息失败——状态不更新，不崩
        if info_ok:
            self.selected_file = path  # 文件信息成功才更新状态（失败不设置）
            if self.current_step == 1:
                self.next_step()
            elif self.current_step == 2:
                try:
                    self._update_step_display()
                except Exception:
                    pass  # 未挂载——不崩
        # 文件不存在/不可读——不推进步骤，selected_file 保持原状

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        if event.list_view.id == "preset-select-list":
            if self.current_step == 1:
                return  # step 1 未选文件——预设选择无效（不能跳过文件选择步骤）
            if event.item and event.item.name and event.item.name not in ("__error__", "__empty__"):
                self.selected_preset = event.item.name
                self._update_preset_detail(event.item.name)
                if self.current_step == 2:  # step 2 选预设→前进；step 3 不重复前进
                    self.next_step()

    def get_workflow_log(self) -> RichLog:
        return self.query_one("#workflow-log", RichLog)

    def get_pipeline(self) -> PipelineProgress:
        return self.query_one(PipelineProgress)

    def reset(self) -> None:
        self.current_step = 1
        self.selected_file = None
        self.selected_preset = None
        try:
            self._update_step_display()
        except Exception:
            pass  # 未挂载——不崩
        try:
            self.get_pipeline().reset()
        except Exception:
            pass  # 未挂载——不崩
        try:
            self.get_workflow_log().clear()
        except Exception:
            pass  # 未挂载——不崩


# =============================================================================
# 节点浏览视图
# =============================================================================

class NodesView(Container):
    """节点浏览视图（按类型分组过滤）。"""

    def __init__(self, engine: Any, id: str = "view-nodes") -> None:
        super().__init__(id=id)
        self.engine = engine
        self.display = False
        self.current_type = "all"

    def compose(self) -> Any:
        with Horizontal(classes="nodes-browser-container", id="nodes-browser"):
            with Vertical(classes="nodes-sidebar"):
                yield Static(f"[{C.PURPLE} bold]节点类型[/]", classes="section-header")
                yield NodeTypeFilter(id="nodes-type-list")
            with Vertical(classes="nodes-main"):
                yield Static(f"[{C.PURPLE} bold]节点列表[/]", classes="section-header")
                yield ListView(id="nodes-filtered-list")

    def on_mount(self) -> None:
        self.refresh_list()

    def refresh_list(self) -> None:
        lv = self.query_one("#nodes-filtered-list", ListView)
        lv.clear()  # 先清空——引擎错误时不留半截数据
        try:
            for node_id in self.engine.list_nodes():
                ntype = classify_node(node_id)
                if self.current_type != "all" and ntype != self.current_type:
                    continue
                node = self.engine.get_node(node_id) or {}
                name = node.get("name", "")
                if not isinstance(name, str):
                    name = str(name) if name is not None else ""
                meta = NODE_TYPE_META.get(ntype, {})
                tag = meta.get("tag", "[O]")
                tag_color = meta.get("color", C.MUTED)
                # 执行原子类型
                spec = self.engine.get_node_spec(node_id) or {}
                exec_atom = spec.get("execution_atom") or node.get("execution_atom") or ""
                atom_hint = ""
                if exec_atom:
                    if "llm" in exec_atom:
                        atom_hint = f"[{C.PURPLE} bold]LLM[/]"
                    elif "processor" in exec_atom or "atom_" in exec_atom:
                        atom_hint = f"[{C.CYAN} bold]PROC[/]"
                label_text = (
                    f"[{tag_color} bold]{tag}[/] "
                    f"[{C.TEXT}]{node_id}[/]  "
                    f"[{C.MUTED}]{name[:30]}[/]  "
                    f"{atom_hint}"
                )
                lv.append(ListItem(Label(label_text, markup=True), name=node_id))
        except Exception as e:  # 非 sqlite 异常也优雅降级
            lv.append(ListItem(Label(f"[{C.RED}]读取失败: {e}[/]", markup=True), name="__error__"))

    @property
    def selected_id(self) -> str | None:
        lv = self.query_one("#nodes-filtered-list", ListView)
        child = lv.highlighted_child
        # 忽略 __error__ 哨兵——错误条目不算选中
        if child and child.name and child.name != "__error__":
            return child.name
        return None

    def get_detail(self, node_id: str) -> dict[str, Any]:
        node = self.engine.get_node(node_id) or {}
        spec = self.engine.get_node_spec(node_id) or {}
        ntype = classify_node(node_id)
        return {"type": "node", "id": node_id, "node": node, "spec": spec, "node_type": ntype}

    def on_node_type_filter_type_changed(self, event: NodeTypeFilter.TypeChanged) -> None:
        # 校验类型——只认 "all" 或已知节点类型
        valid = {"all"} | set(NODE_TYPE_META.keys())
        t = getattr(event, "node_type", None)
        if t not in valid:
            return  # 未知类型——不刷新（避免空列表无反馈）
        self.current_type = t
        self.refresh_list()

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        if event.list_view.id == "nodes-filtered-list":
            if event.item and event.item.name and event.item.name != "__error__":
                detail = self.get_detail(event.item.name)
                self.post_message(ItemSelected("nodes", event.item.name, detail))


# =============================================================================
# 预设浏览视图
# =============================================================================

class PresetsView(Container):
    """预设浏览视图。"""

    def __init__(self, engine: Any, id: str = "view-presets") -> None:
        super().__init__(id=id)
        self.engine = engine
        self.display = False

    def compose(self) -> Any:
        with Vertical(id="presets-browser"):
            yield Static(f"[{C.PURPLE} bold]预设列表[/]", classes="section-header")
            yield ListView(id="presets-list")

    def on_mount(self) -> None:
        self.refresh_list()

    def refresh_list(self) -> None:
        lv = self.query_one("#presets-list", ListView)
        lv.clear()
        try:
            for preset_id in self.engine.list_presets():
                preset = self.engine.get_preset(preset_id) or {}
                name = preset.get("name", "")
                desc = (preset.get("description", "") or "")[:60]
                # 节点数
                spec = self.engine.get_preset_spec(preset_id) or {}
                pipeline = spec.get("pipeline") or preset.get("pipeline") or []
                node_count = len(pipeline)
                label_text = (
                    f"[{C.PURPLE} bold]{preset_id}[/]  "
                    f"[{C.TEXT}]{name}[/]  "
                    f"[{C.MUTED}]{desc}[/]\n"
                    f"  [{C.MUTED}]节点数:[/] [{C.CYAN}]{node_count}[/]"
                )
                lv.append(ListItem(Label(label_text, markup=True), name=preset_id))
        except Exception as e:  # 非 sqlite 异常也优雅降级
            lv.clear()  # 循环中途出错——清掉半截数据，只留错误项（不误导用户）
            lv.append(ListItem(Label(f"[{C.RED}]读取失败: {e}[/]", markup=True), name="__error__"))

    @property
    def selected_id(self) -> str | None:
        lv = self.query_one("#presets-list", ListView)
        child = lv.highlighted_child
        # 忽略 __error__/__empty__ 哨兵——错误/空项不是可选预设
        if child and child.name and child.name not in ("__error__", "__empty__"):
            return child.name
        return None

    def get_detail(self, preset_id: str) -> dict[str, Any]:
        preset = self.engine.get_preset(preset_id) or {}
        spec = self.engine.get_preset_spec(preset_id) or {}
        return {"type": "preset", "id": preset_id, "preset": preset, "spec": spec}

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        if event.item and event.item.name and event.item.name != "__error__":
            detail = self.get_detail(event.item.name)
            self.post_message(ItemSelected("presets", event.item.name, detail))


# =============================================================================
# 执行历史视图
# =============================================================================

class HistoryView(Container):
    """执行历史视图。"""

    def __init__(self, engine: Any, id: str = "view-history") -> None:
        super().__init__(id=id)
        self.engine = engine
        self.display = False

    def compose(self) -> Any:
        with Vertical(id="history-view"):
            yield Static(f"[{C.PURPLE} bold]执行历史[/]", classes="section-header")
            yield ListView(id="history-list")

    def on_mount(self) -> None:
        self.refresh_list()

    def refresh_list(self) -> None:
        lv = self.query_one("#history-list", ListView)
        lv.clear()
        try:
            conn = self.engine.conn
            if conn is None:
                lv.append(ListItem(Label(f"[{C.MUTED}]数据库未连接[/]", markup=True), name="__error__"))
                return
            cursor = conn.cursor()
            cursor.execute(
                "SELECT id, target_id, exec_type, success, latency_ms, "
                "prompt_tokens, completion_tokens, repair_rounds, created_at "
                "FROM execution_history ORDER BY created_at DESC LIMIT 100"
            )
            rows = cursor.fetchall()
            if not rows:
                lv.append(ListItem(Label(f"[{C.MUTED}]暂无执行历史[/]", markup=True), name="__empty__"))
                return
            for row in rows:
                rec_id, target_id, exec_type, success, latency_ms, prompt_tokens, completion_tokens, repair_rounds, created_at = row
                # 状态图标
                icon = f"[{C.GREEN}]✓[/]" if success else f"[{C.RED}]✗[/]"
                target = (target_id or "?")[:30]
                # 耗时
                time_str = f"{latency_ms:.0f}ms" if latency_ms else "-"
                # token
                total_tok = (prompt_tokens or 0) + (completion_tokens or 0)
                tok_str = f"{total_tok}t" if total_tok else ""
                # 修复轮次
                repair_str = f"修复×{repair_rounds}" if repair_rounds and repair_rounds > 0 else ""
                # 时间
                time_part = str(created_at)[5:16] if created_at and len(str(created_at)) > 15 else str(created_at)

                meta_parts = [p for p in [time_str, tok_str, repair_str] if p]
                meta_str = "  ".join(meta_parts)

                label_text = (
                    f"  {icon} [{C.TEXT}]{target:<30}[/] "
                    f"[{C.MUTED}]{meta_str}[/] "
                    f"[{C.MUTED}]{time_part}[/]"
                )
                lv.append(ListItem(Label(label_text, markup=True), name=str(rec_id)))
        except (sqlite3.Error, sqlite3.OperationalError) as e:
            lv.append(ListItem(Label(f"[{C.RED}]读取失败: {e}[/]", markup=True), name="__error__"))

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        if event.item and event.item.name and event.item.name not in ("__error__", "__empty__"):
            detail = self._get_history_detail(event.item.name)
            self.post_message(ItemSelected("history", event.item.name, detail))

    def _get_history_detail(self, rec_id: str) -> dict[str, Any]:
        try:
            conn = self.engine.conn
            if conn is None:
                return {"type": "history", "id": rec_id, "record": {}}
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM execution_history WHERE id = ?", (int(rec_id),))
            row = cursor.fetchone()
            if row:
                columns = [desc[0] for desc in cursor.description]
                record = dict(zip(columns, row))
            else:
                record = {}
            return {"type": "history", "id": rec_id, "record": record}
        except (sqlite3.Error, sqlite3.OperationalError, ValueError):
            return {"type": "history", "id": rec_id, "record": {}}


# =============================================================================
# 配置视图
# =============================================================================

class ConfigView(Container):
    """配置视图。"""

    def __init__(self, id: str = "view-config") -> None:
        super().__init__(id=id)
        self.display = False

    def compose(self) -> Any:
        with VerticalScroll(id="config-view"):
            yield Static(self._render_config(), id="config-content")

    def on_mount(self) -> None:
        self.refresh_view()

    def _render_config(self) -> str:
        try:
            from trinitycode.config import get_settings

            settings = get_settings()
            api_key_set = bool(settings.api_key)
            api_key_status = f"[{C.GREEN}]已设置[/]" if api_key_set else f"[{C.ORANGE}]未设置[/]"

            # 检查环境变量（通用——不内置供应商）
            import os
            env_hints = []
            for var in ("TRINITYCODE_API_KEY", "TRINITYCODE_API_URL", "TRINITYCODE_MODEL"):
                if os.environ.get(var):
                    env_hints.append(f"[{C.GREEN}]● {var}[/]")
                else:
                    env_hints.append(f"[{C.MUTED}]○ {var}[/]")
            env_str = "  ".join(env_hints)

            return (
                f"[{C.PURPLE} bold]LLM 配置[/]\n"
                f"  [{C.MUTED}]接口地址:[/]     [{C.TEXT}]{settings.llm_provider or '（用户自行配置）'}[/]\n"
                f"  [{C.MUTED}]模型名称:[/]   [{C.TEXT}]{settings.llm_model or '（用户自行配置）'}[/]\n"
                f"  [{C.MUTED}]API Key:[/]    {api_key_status}\n"
                f"  [{C.MUTED}]超时时间:[/]   [{C.TEXT}]{settings.llm_timeout}s[/]\n"
                f"  [{C.MUTED}]最大重试:[/]   [{C.TEXT}]{settings.llm_max_retries}[/]\n"
                f"  [{C.MUTED}]采样温度:[/]   [{C.TEXT}]{settings.llm_temperature}[/]\n"
                f"  [{C.MUTED}]最大Token:[/]  [{C.TEXT}]{settings.llm_max_tokens}[/]\n"
                f"  [{C.MUTED}]全量Token:[/]  [{C.TEXT}]{settings.llm_max_tokens_full}[/]\n"
                f"\n"
                f"[{C.PURPLE} bold]环境变量[/]\n"
                f"  {env_str}\n"
                f"\n"
                f"[{C.PURPLE} bold]测试配置[/]\n"
                f"  [{C.MUTED}]目标覆盖率:[/] [{C.TEXT}]{settings.target_coverage}%[/]\n"
                f"  [{C.MUTED}]最大用例数:[/] [{C.TEXT}]{settings.max_test_cases}[/]\n"
                f"  [{C.MUTED}]验证测试:[/]   [{C.TEXT}]{'是' if settings.validate_tests else '否'}[/]\n"
                f"  [{C.MUTED}]测试超时:[/]   [{C.TEXT}]{settings.test_timeout}s[/]\n"
                f"\n"
                f"[{C.PURPLE} bold]输出配置[/]\n"
                f"  [{C.MUTED}]输出目录:[/]   [{C.TEXT}]{settings.output_dir}[/]\n"
                f"  [{C.MUTED}]报告格式:[/]   [{C.TEXT}]{settings.report_format}[/]\n"
                f"\n"
                f"[{C.MUTED} italic]修改配置请编辑 ~/.trinitycode/config.json 或环境变量[/]"
            )
        except Exception as e:
            return f"[{C.RED}]配置读取失败: {e}[/]"

    def refresh_view(self) -> None:
        try:
            self.query_one("#config-content", Static).update(self._render_config())
        except Exception:
            pass  # 未挂载（query_one 找不到）——不崩
