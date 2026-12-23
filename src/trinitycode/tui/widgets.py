"""TrinityCode TUI 自定义组件。

包含：
- DashboardCard: Dashboard 快捷操作卡片（主/小两种样式）
- ActivityList: 最近活动列表
- StatBar: 底部统计带
- FileTree: 文件树浏览器
- PipelineProgress: 工作流管道进度
- 节点类型分类工具

颜色方案 Tokyo Night（markup 用 [#hex] 标签，Textual CSS 不支持自定义标签）：
- 紫色品牌 #bb9af7 / 绿色 #9ece6a / 红色 #f7768e / 橙色 #e0af68 / 青色 #7dcfff
- 文字 #c0caf5 / 灰色 #565f89 / 边框 #414868
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from textual.message import Message
from textual.widgets import Label, ListItem, ListView, Static, Tree
from textual.widgets._tree import TreeNode


# =============================================================================
# Tokyo Night 配色常量（markup 用）
# =============================================================================

class C:
    """Tokyo Night 颜色常量。"""
    BG = "#1a1b26"
    SURFACE = "#24283b"
    BORDER = "#414868"
    MUTED = "#565f89"
    TEXT = "#c0caf5"
    PURPLE = "#bb9af7"   # 品牌
    GREEN = "#9ece6a"    # 成功/生成
    RED = "#f7768e"      # 失败/修复
    ORANGE = "#ff9e64"   # 警告/执行
    AMBER = "#e0af68"     # 警告（ORANGE 的姊妹色——两者必须不同）
    CYAN = "#7dcfff"     # 分析/按键


# =============================================================================
# 节点类型分类
# =============================================================================

NODE_TYPE_KEYWORDS = {
    "analysis": ["analyzer", "analysis", "reviewer", "finder", "advisor", "extractor", "selector", "observer"],
    "generation": ["generator", "gen", "writer", "scenario_gen"],
    "execution": ["executor", "execution", "runner"],
    "repair": ["fixer", "repair", "refactor"],
}


def classify_node(node_id: str) -> str:
    """根据节点 ID 分类。返回 analysis/generation/execution/repair/other。"""
    if not isinstance(node_id, str) or not node_id.strip():
        return "other"  # None/空串——非法 ID，归为其他不崩溃
    node_id_lower = node_id.lower()
    # 空关键词不匹配（"" 是任何字符串的子串——会误判）
    candidates = []
    for ntype, keywords in NODE_TYPE_KEYWORDS.items():
        for kw in keywords:
            if kw:
                candidates.append((len(kw), ntype, kw))
    # 精确匹配（kw == node_id）优先于子串匹配
    for _, ntype, kw in sorted(candidates, key=lambda c: c[0], reverse=True):
        if kw == node_id_lower:
            return ntype
    # 子串匹配——长关键词优先；等长关键词按类型优先级（execution/repair/generation 优先于 analysis）
    _type_priority = {"execution": 0, "repair": 1, "generation": 2, "analysis": 3}
    for _, ntype, kw in sorted(
        candidates, key=lambda c: (-c[0], _type_priority.get(c[1], 9))
    ):
        if kw in node_id_lower:
            return ntype
    return "other"


# 节点类型元数据：文字标签 + 颜色
NODE_TYPE_META = {
    "analysis":   {"tag": "[A]", "label": "分析", "color": C.CYAN,   "desc": "理解代码"},
    "generation": {"tag": "[G]", "label": "生成", "color": C.GREEN,  "desc": "产出代码"},
    "execution":  {"tag": "[E]", "label": "执行", "color": C.ORANGE, "desc": "跑代码"},
    "repair":     {"tag": "[R]", "label": "修复", "color": C.RED,    "desc": "修失败"},
    "other":      {"tag": "[O]", "label": "其他", "color": C.MUTED,  "desc": "其他"},
}


# =============================================================================
# Dashboard 卡片
# =============================================================================

class DashboardCard(Static):
    """Dashboard 快捷操作卡片。

    支持两种样式：
    - primary: 大卡片（主操作）
    - small:   小卡片（次要操作）
    """

    class Selected(Message):
        """卡片被选中（Enter）时发出。"""

        def __init__(self, action: str) -> None:
            super().__init__()
            self.action = action

    def __init__(
        self,
        tag: str,
        title: str,
        desc: str,
        action: str,
        card_class: str = "",
        variant: str = "small",
        hint: str = "",
    ) -> None:
        super().__init__()
        self.tag = tag
        self.title_text = title
        self.desc_text = desc
        self.action = action
        self.card_class = card_class
        self.variant = variant
        self.hint = hint
        self.can_focus = True

    def render(self) -> str:
        # 颜色映射
        color_map = {
            "gen": C.GREEN, "ana": C.CYAN,
            "fix": C.RED, "his": C.PURPLE,
        }
        tag_color = color_map.get(self.card_class, C.PURPLE)

        if self.variant == "primary":
            action_hint = self.action or "Enter 开始"
            lines = [
                f"[{tag_color} bold]{self.tag}[/]",
                f"[{C.TEXT} bold]{self.title_text}[/]",
                f"[{C.MUTED}]{self.desc_text}[/]",
                f"[{C.PURPLE} italic]{action_hint}[/]",
            ]
            if self.hint:
                lines.append(f"[{C.MUTED}]{self.hint}[/]")
            return "\n".join(lines)
        lines = [
            f"[{tag_color} bold]{self.tag}[/] "
            f"[{C.TEXT} bold]{self.title_text}[/]\n"
            f"[{C.MUTED}]{self.desc_text}[/]",
        ]
        if self.hint:
            lines.append(f"[{C.MUTED}]{self.hint}[/]")
        return "\n".join(lines)

    def on_click(self) -> None:
        self.post_message(self.Selected(self.action))

    def on_key(self, event: Any) -> None:
        from textual.events import Key
        if isinstance(event, Key) and event.key == "enter":
            self.post_message(self.Selected(self.action))


# =============================================================================
# 最近活动列表
# =============================================================================

class ActivityList(Static):
    """最近活动列表组件。从 execution_history 读取最近 N 条记录。"""

    def __init__(self, engine: Any, limit: int = 8, id: str = "activity-list") -> None:
        super().__init__(id=id)
        self.engine = engine
        self.limit = limit

    def on_mount(self) -> None:
        self.refresh_activity()

    def refresh_activity(self) -> None:
        rows = self._fetch_recent()
        if not rows:
            self.update(f"[{C.MUTED}]  暂无执行记录[/]")
            return

        lines = []
        for row in rows:
            success, target_id, latency_ms, prompt_tokens, completion_tokens, created_at = row
            icon = f"[{C.GREEN}]✓[/]" if success else f"[{C.RED}]✗[/]"
            target = (target_id or "?")[:28]
            time_str = f"{latency_ms:.0f}ms" if latency_ms else "-"
            total_tok = (prompt_tokens or 0) + (completion_tokens or 0)
            tok_str = f"{total_tok}t" if total_tok else ""
            time_part = ""
            if created_at:
                time_part = str(created_at)[11:16] if len(str(created_at)) > 15 else str(created_at)

            lines.append(
                f"  {icon} [{C.TEXT}]{target:<28}[/] "
                f"[{C.MUTED}]{time_str:>7}  {tok_str:>6}  {time_part}[/]"
            )
        self.update("\n".join(lines))

    def _fetch_recent(self) -> list[tuple]:
        try:
            conn = self.engine.conn
            if conn is None:
                return []
            cursor = conn.cursor()
            cursor.execute(
                "SELECT success, target_id, latency_ms, prompt_tokens, completion_tokens, created_at "
                "FROM execution_history ORDER BY created_at DESC LIMIT ?",
                (self.limit,),
            )
            return cursor.fetchall()
        except Exception:
            return []


# =============================================================================
# 统计带
# =============================================================================

class StatBar(Static):
    """底部统计带：节点/预设/历史/Token/成功率。"""

    def __init__(self, engine: Any, id: str = "stat-bar") -> None:
        super().__init__(id=id)
        self.engine = engine
        self._last_text = ""

    def on_mount(self) -> None:
        self.refresh_stats()

    def refresh_stats(self) -> None:
        stats = self._fetch_stats()
        nodes = stats.get("nodes", 0)
        presets = stats.get("presets", 0)
        history = stats.get("history", 0)
        total_tokens = stats.get("total_tokens", 0)
        success_rate = stats.get("success_rate", 0.0)
        # 钳制到 [0, 1]——越界值（如 AVG 返回 >1）会产生越界百分比；None → 0.0
        try:
            sr = float(success_rate)
        except (TypeError, ValueError):
            sr = 0.0
        success_rate = min(max(sr, 0.0), 1.0)

        if total_tokens >= 1_000_000:
            tok_str = f"{total_tokens / 1_000_000:.1f}M"
        elif total_tokens >= 1_000:
            tok_str = f"{total_tokens / 1_000:.1f}K"
        else:
            tok_str = str(total_tokens)

        self._last_text = (
            f"  [{C.TEXT} bold]{nodes}[/] [{C.MUTED}]节点[/]  "
            f"[{C.BORDER}]│[/]  "
            f"[{C.TEXT} bold]{presets}[/] [{C.MUTED}]预设[/]  "
            f"[{C.BORDER}]│[/]  "
            f"[{C.TEXT} bold]{history}[/] [{C.MUTED}]历史[/]  "
            f"[{C.BORDER}]│[/]  "
            f"[{C.TEXT} bold]{tok_str}[/] [{C.MUTED}]Token[/]  "
            f"[{C.BORDER}]│[/]  "
            f"[{C.TEXT} bold]{success_rate:.0%}[/] [{C.MUTED}]成功率[/]"
        )
        self.update(self._last_text)

    def _fetch_stats(self) -> dict[str, Any]:
        result: dict[str, Any] = {
            "nodes": 0, "presets": 0, "history": 0, "total_tokens": 0, "success_rate": 0.0,
        }
        try:
            if self.engine.conn is None:
                return result
            conn = self.engine.conn
            cursor = conn.cursor()
            cursor.execute("SELECT COUNT(*) FROM nodes")
            result["nodes"] = cursor.fetchone()[0]
            cursor.execute("SELECT COUNT(*) FROM presets")
            result["presets"] = cursor.fetchone()[0]
            cursor.execute(
                "SELECT COUNT(*), "
                "COALESCE(SUM(prompt_tokens + completion_tokens), 0), "
                "COALESCE(AVG(CAST(success AS FLOAT)), 0) "
                "FROM execution_history"
            )
            row = cursor.fetchone()
            if row:
                result["history"] = row[0]
                result["total_tokens"] = row[1]
                result["success_rate"] = row[2]
        except Exception:
            pass
        return result


# =============================================================================
# 文件树浏览器
# =============================================================================

class FileTree(Tree):
    """文件树浏览器。文件图标用文字标签 [py]/[js]/[ts] 等。"""

    IGNORED_DIRS = {
        ".git", "__pycache__", "node_modules", ".venv", "venv",
        ".mypy_cache", ".pytest_cache", ".ruff_cache", ".tox",
        "dist", "build", ".eggs", ".trinitycode", ".idea", ".vscode",
    }
    SOURCE_EXTENSIONS = {
        ".py": "py", ".js": "js", ".ts": "ts", ".tsx": "tsx", ".jsx": "jsx",
        ".java": "java", ".go": "go", ".rs": "rs", ".c": "c", ".cpp": "cpp", ".h": "h",
    }

    class FileSelected(Message):
        def __init__(self, path: Path) -> None:
            super().__init__()
            self.path = path

    def __init__(self, root_path: Path, id: str = "file-tree") -> None:
        super().__init__(label=root_path.name, data=root_path, id=id)
        self.root_path = root_path
        self.show_root = True
        self.auto_expand = False

    def on_mount(self) -> None:
        self._load_directory(self.root, self.root_path)

    def _load_directory(self, node: TreeNode, path: Path) -> None:
        try:
            entries = sorted(path.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
        except (PermissionError, OSError):
            return

        for entry in entries:
            if entry.is_dir() and entry.name in self.IGNORED_DIRS:
                continue
            if entry.name.startswith(".") and entry.name != ".":
                continue

            if entry.is_dir():
                child = node.add(entry.name, data=entry, allow_expand=True)
                child.add("")
            elif entry.is_file():
                lang = self.SOURCE_EXTENSIONS.get(entry.suffix)
                if lang:
                    tag = f"[{C.CYAN} bold]{lang:>3}[/]"
                    node.add(f"{tag} {entry.name}", data=entry)

    def on_tree_node_expanded(self, event: Tree.NodeExpanded) -> None:
        node = event.node
        if node.data is None or not isinstance(node.data, Path):
            return
        path = node.data
        # Textual 8.x: TreeNodes 没有 clear()，用 remove_children()
        node.remove_children()
        self._load_directory(node, path)

    def on_tree_node_selected(self, event: Tree.NodeSelected) -> None:
        node = event.node
        if node.data is None or not isinstance(node.data, Path):
            return
        path = node.data
        if path.is_file():
            self.post_message(self.FileSelected(path))


# =============================================================================
# 管道进度展示
# =============================================================================

class PipelineProgress(Static):
    """工作流管道进度展示。"""

    def __init__(self, id: str = "pipeline-progress") -> None:
        super().__init__(id=id)
        self.nodes: list[dict[str, Any]] = []
        self.current_index = -1

    def set_pipeline(self, node_ids: list[str]) -> None:
        self.nodes = [
            {"id": nid, "status": "waiting", "time_ms": None, "error": None}
            for nid in node_ids
        ]
        self.current_index = -1
        self._render_pipeline()

    def start_node(self, index: int) -> None:
        if 0 <= index < len(self.nodes):
            self.current_index = index
            self.nodes[index]["status"] = "running"
            self.nodes[index]["time_ms"] = None
            self._render_pipeline()

    def complete_node(self, index: int, time_ms: float | None = None, success: bool = True, error: str | None = None) -> None:
        # 只能完成当前正在运行的节点——不允许乱序完成
        if 0 <= index < len(self.nodes) and index == self.current_index:
            self.nodes[index]["status"] = "done" if success else "failed"
            self.nodes[index]["time_ms"] = time_ms
            self.nodes[index]["error"] = error
            self._render_pipeline()

    def _render_pipeline(self) -> None:
        if not self.nodes:
            self.update(f"[{C.MUTED}]等待管道配置...[/]")
            return

        lines = []
        for node in self.nodes:
            status = node["status"]
            time_ms = node["time_ms"]

            if status == "done":
                icon = f"[{C.GREEN}]✓[/]"
                time_str = f"{time_ms:.0f}ms" if time_ms else "ok"
                bar = f"[{C.GREEN}]━━━━━━━━━━[/]"
            elif status == "running":
                icon = f"[{C.ORANGE} bold]●[/]"
                time_str = "执行中"
                bar = f"[{C.ORANGE}]━━━━░░░░░░░[/]"
            elif status == "failed":
                icon = f"[{C.RED}]✗[/]"
                time_str = "失败"
                bar = f"[{C.RED}]━━━━━━━━━━[/]"
                # 失败节点显示错误信息（node["error"] 不再丢失）
                if node.get("error"):
                    time_str = f"失败: {node['error']}"[:20]
            else:
                icon = f"[{C.MUTED}]○[/]"
                time_str = ""
                bar = f"[{C.MUTED}]░░░░░░░░░░[/]"

            node_id = node["id"]
            if len(node_id) > 30:
                node_id = node_id[:27] + "..."

            time_col = f"[{C.MUTED}]{time_str:>8}[/]" if time_str else f"[{C.MUTED}]        [/]"
            lines.append(f"  {icon} {bar} [{C.TEXT}]{node_id:<30}[/] {time_col}")

        self.update("\n".join(lines))

    def reset(self) -> None:
        self.nodes = []
        self.current_index = -1
        self.update(f"[{C.MUTED}]等待管道配置...[/]")


# =============================================================================
# 节点类型过滤器
# =============================================================================

class NodeTypeFilter(ListView):
    """节点类型过滤器。"""

    class TypeChanged(Message):
        def __init__(self, node_type: str) -> None:
            super().__init__()
            self.node_type = node_type

    def __init__(self, id: str = "nodes-type-list") -> None:
        super().__init__(id=id)
        self._types = ["all", "analysis", "generation", "execution", "repair", "other"]

    def on_mount(self) -> None:
        for ntype in self._types:
            if ntype == "all":
                label = "[*] 全部"
            else:
                meta = NODE_TYPE_META.get(ntype, {})
                tag = meta.get("tag", "")
                lbl = meta.get("label", ntype)
                color = meta.get("color", C.MUTED)
                label = f"[{color} bold]{tag}[/] {lbl}"
            item = ListItem(Label(label, markup=True), name=ntype)
            self.append(item)

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        if event.item and event.item.name:
            self.post_message(self.TypeChanged(event.item.name))


# =============================================================================
# 三元闭包可视化
# =============================================================================

class TrinityClosureView(Static):
    """三元闭包可视化：prompt → llm → validator + 修复回环。

    设计稿的品牌视觉语言回灌到 TUI：三个发光 orb 用 ● + 品牌色，
    连线用 ──▶，修复回环用 ↻。每个节点的prompt / llm / validator 三原子模式。
    """

    def __init__(self, id: str = "trinity-closure") -> None:
        super().__init__(id=id)

    def render(self) -> str:
        return (
            f"  [{C.PURPLE} bold]●[/] [{C.PURPLE}]prompt[/]      "
            f"[{C.MUTED}]──▶[/]      "
            f"[{C.CYAN} bold]●[/] [{C.CYAN}]llm[/]        "
            f"[{C.MUTED}]──▶[/]      "
            f"[{C.GREEN} bold]●[/] [{C.GREEN}]validator[/]\n"
            f"  [{C.MUTED}]模板渲染[/]              "
            f"[{C.MUTED}]模型执行[/]              "
            f"[{C.MUTED}]结果校验[/]\n"
            f"                        [{C.ORANGE}]↻[/] "
            f"[{C.MUTED}]校验失败 · 反馈回 prompt · 递归自相似[/]"
        )
