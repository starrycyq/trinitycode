"""TrinityCode TUI - 翻页式引导流程。

每个阶段一屏，按 Enter 翻页。
流程：API Key → 项目路径 → 项目概况 → 检查深度 → 审计进度 → 决策 → 完成
"""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Any

from textual import work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Container
from textual.screen import Screen
from textual.widgets import Input, Static

from trinitycode.core.trinity.audit_runner import (
    scan_project as _scan_project,
    run_audit as _run_audit,
    build_summary as _build_summary,
    get_pending_decisions as _get_pending_decisions,
    persist_decision as _persist_decisions,
    save_config as _save_config,
)
from trinitycode.tui.widgets import C

logger = logging.getLogger(__name__)


# ============================================================================
# 翻页屏基类
# ============================================================================

class Page(Screen):
    """翻页屏基类——每阶段一屏，Enter 翻页。"""

    BINDINGS = [Binding("enter", "next_page", "下一步", show=True)]

    def __init__(self, title: str = "") -> None:
        super().__init__()
        self._title = title

    def compose(self) -> ComposeResult:
        with Container(classes="page-container"):
            yield Static(self._title, classes="page-title")
            yield Static("", classes="page-body", id="page-body")
            if not getattr(self, "_hide_hint", False):
                yield Static(f"[{C.CYAN} bold]Enter[/] 下一步", classes="page-hint")

    def on_mount(self) -> None:
        try:
            self._refresh_body()
        except Exception:
            pass

    def _refresh_body(self) -> None:
        try:
            body = self.query_one("#page-body", Static)
            body.update(self._body_text())
        except Exception:
            pass

    def _body_text(self) -> str:
        return ""

    def action_next_page(self) -> None:
        pass


# ============================================================================
# 第1页：API Key 配置
# ============================================================================

class ApiKeyPage(Page):
    """第1页：配置 API Key + 接口地址。"""

    _hide_hint = True

    def __init__(self, tui: "TrinityTUI") -> None:
        super().__init__("配置 API Key")
        self._tui = tui

    def compose(self) -> ComposeResult:
        with Container(classes="page-container"):
            yield Static("配置 API Key", classes="page-title")
            yield Static(
                f"[{C.MUTED}]接口地址（OpenAI 兼容格式）[/]\n"
                f"[{C.MUTED}]例: https://api-inference.modelscope.cn/v1/chat/completions[/]\n"
                f"[{C.MUTED}]     https://apihub.agnes-ai.com/v1/chat/completions[/]",
                classes="page-body",
            )
            yield Input(placeholder="接口地址", id="api-url-input")
            yield Static("", classes="api-key-error", id="url-error")
            yield Static(f"[{C.MUTED}]API Key[/]", classes="key-label")
            yield Input(placeholder="输入 API Key...", id="api-key-input")
            yield Static("", classes="api-key-error", id="key-error")
            yield Static(
                f"[{C.MUTED}]模型名（可选，默认自动推断）[/]",
                classes="model-label",
            )
            yield Input(placeholder="例: agnes-2.5-flash 或 deepseek-ai/DeepSeek-V4-Pro", id="model-input")
            yield Static(f"[{C.CYAN} bold]Enter[/] 保存并继续", classes="page-hint")

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id == "api-url-input":
            url = event.value.strip()
            if not url:
                self.query_one("#url-error", Static).update(
                    f"[{C.RED}]接口地址不能为空[/]"
                )
                return
            if "chat/completions" not in url:
                self.query_one("#url-error", Static).update(
                    f"[{C.RED}]地址需包含 chat/completions[/]"
                )
                return
            self._tui.api_url = url
            self.query_one("#api-url-input", Input).display = False
            self.query_one("#url-error", Static).display = False
            self.query_one("#api-key-input", Input).focus()
        elif event.input.id == "api-key-input":
            key = event.value.strip()
            if not key:
                self.query_one("#key-error", Static).update(
                    f"[{C.RED}]Key 不能为空[/]"
                )
                return
            if len(key) < 10:
                self.query_one("#key-error", Static).update(
                    f"[{C.RED}]Key 太短，至少 10 个字符[/]"
                )
                return
            self._tui.api_key = key
            model = self.query_one("#model-input", Input).value.strip()
            if model:
                self._tui.model = model
            self._save_config()
            self._tui.push_screen(ProjectPathPage(self._tui))

    def _save_config(self) -> None:
        """持久化配置——调 audit_runner.save_config。"""
        _save_config(self._tui.project_path, self._tui.api_key, self._tui.api_url, self._tui.model)


# ============================================================================
# 第2页：项目路径
# ============================================================================

class ProjectPathPage(Page):
    """第2页：输入项目路径。"""

    _hide_hint = True

    def __init__(self, tui: "TrinityTUI") -> None:
        super().__init__("项目路径")
        self._tui = tui

    def compose(self) -> ComposeResult:
        with Container(classes="page-container"):
            yield Static("输入项目路径", classes="page-title")
            yield Static(
                f"[{C.MUTED}]当前目录: {Path.cwd()}[/]",
                classes="page-body",
            )
            yield Input(
                placeholder="项目路径",
                id="project-path-input",
            )
            yield Static("", classes="path-error", id="path-error")
            yield Static(f"[{C.CYAN} bold]Enter[/] 扫描项目", classes="page-hint")

    def on_input_submitted(self, event: Input.Submitted) -> None:
        path = event.value.strip()
        if not path:
            self.query_one("#path-error", Static).update(
                f"[{C.RED}]路径不能为空[/]"
            )
            return
        p = Path(path)
        if not p.exists():
            self.query_one("#path-error", Static).update(
                f"[{C.RED}]路径不存在: {path}[/]"
            )
            return
        if not p.is_dir():
            self.query_one("#path-error", Static).update(
                f"[{C.RED}]不是目录: {path}[/]"
            )
            return
        self._tui.project_path = p
        self._tui.push_screen(ProjectOverviewPage(self._tui))


# ============================================================================
# 第3页：项目概况
# ============================================================================

class ProjectOverviewPage(Page):
    """第3页：静态项目概况。"""

    def __init__(self, tui: "TrinityTUI") -> None:
        super().__init__("项目概况")
        self._tui = tui

    def on_mount(self) -> None:
        self._tui.scan_project_async()
        # 轮询扫描状态，完成后刷新
        self._poll_scan()

    def _poll_scan(self) -> None:
        """轮询扫描状态，完成后刷新页面。"""
        if self._tui.project_info is not None:
            self._refresh_body()
            return
        # 还没完成，500ms 后再查
        async def _check():
            await asyncio.sleep(0.5)
            if self._tui.project_info is not None:
                self._refresh_body()
            else:
                self._poll_scan()
        self.run_worker(_check)

    def _body_text(self) -> str:
        info = self._tui.project_info
        if info is None:
            return f"[{C.MUTED}]正在扫描项目...[/]"
        total_files = info.get("total_files", 0)
        total_funcs = info.get("total_functions", 0)
        total_classes = info.get("total_classes", 0)
        languages = info.get("languages", {})
        key_files = info.get("key_files", [])

        lines = [
            f"[{C.TEXT} bold]文件数[/]  {total_files}",
            f"[{C.TEXT} bold]函数数[/]  {total_funcs}",
            f"[{C.TEXT} bold]类数[/]    {total_classes}",
            "",
        ]
        if languages:
            lines.append(f"[{C.CYAN} bold]语言分布[/]")
            for lang, count in sorted(languages.items(), key=lambda x: -x[1]):
                pct = count / total_files * 100 if total_files else 0
                lines.append(f"  {lang:<12} {count:>4} ({pct:.0f}%)")
        if key_files:
            lines.append("")
            lines.append(f"[{C.PURPLE} bold]关键文件[/]")
            for f in key_files[:8]:
                lines.append(f"  {f['name']:<30} {f['functions']} 函数 复杂度={f['complexity']}")
        return "\n".join(lines)

    def action_next_page(self) -> None:
        if self._tui.project_info is None:
            return
        self._tui.push_screen(DepthPage(self._tui))


# ============================================================================
# 第4页：检查深度
# ============================================================================

class DepthPage(Page):
    """第4页：选择检查深度。"""

    _hide_hint = True

    def __init__(self, tui: "TrinityTUI") -> None:
        super().__init__("检查深度")
        self._tui = tui

    def compose(self) -> ComposeResult:
        with Container(classes="page-container"):
            yield Static("检查深度？", classes="page-title")
            yield Static(
                f"  [{C.CYAN} bold]1[/] 快速（关键文件，5分钟）\n"
                f"  [{C.CYAN} bold]2[/] 完整（所有文件，30分钟）\n"
                f"\n"
                f"[{C.MUTED}]输入 1 或 2，Enter 继续[/]",
                classes="page-body",
            )
            yield Input(placeholder="1 或 2", id="depth-input")
            yield Static(f"[{C.CYAN} bold]Enter[/] 开始检查", classes="page-hint")

    def on_input_submitted(self, event: Input.Submitted) -> None:
        val = event.value.strip()
        if val == "1":
            self._tui.depth = "quick"
        elif val == "2":
            self._tui.depth = "full"
        else:
            return
        self._tui.push_screen(AuditProgressPage(self._tui))


# ============================================================================
# 第5页：审计进度
# ============================================================================

class AuditProgressPage(Page):
    """第5页：审计进度（实时更新）。"""

    _hide_hint = True

    def __init__(self, tui: "TrinityTUI") -> None:
        super().__init__("审计进度")
        self._tui = tui

    def compose(self) -> ComposeResult:
        with Container(classes="page-container"):
            yield Static("审计进度", classes="page-title")
            yield Static("", classes="page-body", id="audit-body")
            yield Static(f"[{C.CYAN} bold]Enter[/] 完成后继续", classes="page-hint")

    def on_mount(self) -> None:
        self._tui.run_audit_async()

    def _refresh_body(self) -> None:
        try:
            body = self.query_one("#audit-body", Static)
            body.update(self._body_text())
        except Exception:
            pass

    def _body_text(self) -> str:
        results = self._tui.audit_results
        if not results:
            return f"[{C.MUTED}]正在初始化...[/]"
        lines = []
        total_passed = 0
        total_failed = 0
        for r in results:
            name = r.get("file", "")
            passed = r.get("passed", 0)
            failed = r.get("failed", 0)
            cov = r.get("coverage", 0)
            err = r.get("error", "")
            total_passed += passed
            total_failed += failed
            icon = f"[{C.GREEN}]✓[/]" if failed == 0 else f"[{C.RED}]✗[/]"
            lines.append(f"  {icon} {name:<30} 通过 {passed:<4} 失败 {failed:<4} 覆盖率 {cov:.0f}%")
            if err:
                lines.append(f"    [{C.MUTED}]{err[:60]}[/]")
        lines.append("")
        lines.append(f"[{C.TEXT} bold]合计[/]  通过 {total_passed}  失败 {total_failed}")
        return "\n".join(lines)

    def action_next_page(self) -> None:
        if not self._tui.audit_done:
            return
        self._tui.push_screen(DecisionPage(self._tui))


# ============================================================================
# 第6页：决策
# ============================================================================

class DecisionPage(Page):
    """第6页：需要用户决定的 bug。"""

    _hide_hint = True

    def __init__(self, tui: "TrinityTUI") -> None:
        super().__init__("决策")
        self._tui = tui
        self._pending_index = 0

    def compose(self) -> ComposeResult:
        with Container(classes="page-container"):
            yield Static("需要决定的 bug", classes="page-title")
            yield Static("", classes="page-body", id="decision-body")
            yield Static(
                f"[{C.CYAN} bold]Y[/] 修复  [{C.CYAN} bold]N[/] 跳过  [{C.CYAN} bold]Enter[/] 下一个",
                classes="page-hint",
            )

    def on_mount(self) -> None:
        self._pending = self._tui.get_pending_decisions()
        if not self._pending:
            self._tui.push_screen(CompletionPage(self._tui))
            return
        self._render_pending()

    def _render_pending(self) -> None:
        if self._pending_index >= len(self._pending):
            self._tui.push_screen(CompletionPage(self._tui))
            return
        bug = self._pending[self._pending_index]
        body = self.query_one("#decision-body", Static)
        body.update(
            f"[{C.RED} bold]{bug['file']}[/]\n"
            f"[{C.TEXT}]  {bug['description']}[/]\n"
            f"\n"
            f"[{C.MUTED}]修：修改代码[/]\n"
            f"[{C.MUTED}]不修：保持现状[/]\n"
            f"\n"
            f"[{C.CYAN} bold]Y[/] 修复  [{C.CYAN} bold]N[/] 跳过"
        )

    def action_next_page(self) -> None:
        self._pending_index += 1
        self._render_pending()

    def on_key(self, event) -> None:
        if event.key == "y":
            bug = self._pending[self._pending_index]
            self._tui.apply_fix(bug)
            self._pending_index += 1
            self._render_pending()
            event.prevent_default()
        elif event.key == "n":
            self._pending_index += 1
            self._render_pending()
            event.prevent_default()


# ============================================================================
# 第7页：完成
# ============================================================================

class CompletionPage(Page):
    """第7页：完成。"""

    def __init__(self, tui: "TrinityTUI") -> None:
        super().__init__("完成")
        self._tui = tui

    def _body_text(self) -> str:
        summary = self._tui.audit_summary
        if not summary:
            return f"[{C.MUTED}]无数据[/]"
        lines = [
            f"[{C.GREEN} bold]审计完成[/]\n",
            f"[{C.TEXT} bold]审计文件[/]  {summary.get('total_files', 0)}",
            f"[{C.TEXT} bold]发现 bug[/]  {summary.get('bugs_found', 0)}",
            f"[{C.GREEN} bold]自动修[/]    {summary.get('auto_fixed', 0)}",
            f"[{C.AMBER} bold]你决定[/]    {summary.get('user_decided', 0)}",
            f"[{C.TEXT} bold]测试套件[/]  {summary.get('test_files', 0)} 文件",
            f"[{C.CYAN} bold]覆盖率[/]      {summary.get('avg_coverage', 0):.1f}%",
            "",
            f"[{C.MUTED}]测试: tests/  报告: report.html[/]",
        ]
        return "\n".join(lines)

    def action_next_page(self) -> None:
        self._tui.exit()


# ============================================================================
# 主应用
# ============================================================================

class TrinityTUI(App):
    """TrinityCode 翻页式引导 TUI。"""

    CSS_PATH = "styles.tcss"

    TITLE = "TrinityCode v3.0"

    BINDINGS = [
        Binding("q", "quit", "退出", show=True),
    ]

    def __init__(self) -> None:
        super().__init__()
        self.api_key = ""
        self.api_url = ""
        self.model = ""
        self.project_path = Path.cwd()
        self.project_info: dict[str, Any] | None = None
        self.depth = "quick"
        self.audit_results: list[dict[str, Any]] = []
        self.audit_done = False
        self._pending_decisions: list[dict[str, Any]] = []
        self.audit_summary: dict[str, Any] = {}
        self.thinking_budget = 8000

    def on_mount(self) -> None:
        self.push_screen(ApiKeyPage(self))

    # ========================================================================
    # 项目扫描
    # ========================================================================

    @work(thread=True)
    def scan_project_async(self) -> None:
        """扫描项目，生成静态概况——调 audit_runner。"""
        self.project_info = _scan_project(self.project_path)

    # ========================================================================
    # 审计执行
    # ========================================================================

    @work
    async def run_audit_async(self) -> None:
        """跑审计——调 audit_runner.run_audit。"""
        self.audit_results = await _run_audit(
            project_path=self.project_path,
            api_key=self.api_key,
            api_url=self.api_url,
            model=self.model,
            depth=self.depth,
            thinking_budget=self.thinking_budget,
            on_progress=self._on_audit_progress,
        )
        self.audit_done = True

    def _on_audit_progress(self, result: dict[str, Any]) -> None:
        """审计进度回调——刷新进度页。"""
        self.call_from_thread(self._refresh_progress)

    def _refresh_progress(self) -> None:
        try:
            page = self.screen
            if hasattr(page, "_refresh_body"):
                page._refresh_body()
        except Exception:
            pass

    # ========================================================================
    # 决策
    # ========================================================================

    def get_pending_decisions(self) -> list[dict[str, Any]]:
        return _get_pending_decisions(self.audit_results)

    def apply_fix(self, bug: dict[str, Any]) -> None:
        """把决策写回 checkpoint——修复本身靠生成的失败测试驱动，工具不自动改源码。

        标记 fixed 后，下一轮 checkpoint 汇总里会区分「已决策/未决策」。
        """
        for r in self.audit_results:
            if r["file"] == bug["file"]:
                r["fixed"] = True
                break
        _persist_decisions(self.project_path, bug["file"])

    def _build_summary(self) -> dict[str, Any]:
        return _build_summary(self.audit_results)


def run_tui() -> None:
    """启动 TUI。"""
    app = TrinityTUI()
    app.run()
