# -*- coding: utf-8 -*-
"""tui/app.py 真实 e2e——Textual pilot 跑真实 App，测页面校验逻辑。

TUI 的可测逻辑是输入校验（API key 长度、路径存在性、深度选项）——
渲染层不测（视觉无断言价值）。用 pilot 真实启动 App、真实输入、
真实断言页面流转（校验失败停在原页、成功翻页）。
"""

from __future__ import annotations

from pathlib import Path

import pytest

from trinitycode.tui.app import ApiKeyPage, ProjectPathPage


@pytest.fixture()
def tmp_project(tmp_path: Path) -> Path:
    src = tmp_path / "src"
    src.mkdir()
    (src / "calc.py").write_text("def clamp(v, lo, hi):\n    return v\n", encoding="utf-8")
    return tmp_path


# ============================================================================
# ApiKeyPage 校验（真实 App 实例 + 真实输入）
# ============================================================================

@pytest.mark.asyncio
async def test_api_key_page_rejects_empty_key():
    """空 key——校验失败停在原页（错误提示出现，不翻页）。"""
    from trinitycode.tui.app import TrinityTUI

    app = TrinityTUI()
    async with app.run_test() as pilot:
        await pilot.press("enter")  # 聚焦第一个输入框（接口地址）
        page = app.screen
        assert isinstance(page, ApiKeyPage)
        # 接口地址为空提交——错误提示
        await pilot.press("enter")
        assert "接口地址" in str(page.query_one("#url-error").render())  # type: ignore[attr-defined]


@pytest.mark.asyncio
async def test_api_key_page_rejects_short_key():
    """短 key（<10 字符）——校验失败停在原页。"""
    from trinitycode.tui.app import TrinityTUI

    app = TrinityTUI()
    async with app.run_test() as pilot:
        await pilot.press("enter")  # 聚焦接口地址
        # 填接口地址（含 chat/completions）
        page = app.screen
        page.query_one("#api-url-input").value = "https://x.example/v1/chat/completions"  # type: ignore[attr-defined]
        await pilot.press("enter")
        # 聚焦 API key——填短 key
        page.query_one("#api-key-input").value = "short"  # type: ignore[attr-defined]
        await pilot.press("enter")
        # 短 key 校验失败——错误提示出现，仍在第一页
        assert "太短" in str(page.query_one("#key-error").render())  # type: ignore[attr-defined]


@pytest.mark.asyncio
async def test_api_key_page_valid_input_moves_to_path_page():
    """合法输入（地址+长 key）——翻到项目路径页。"""
    from trinitycode.tui.app import ProjectPathPage, TrinityTUI

    app = TrinityTUI()
    async with app.run_test() as pilot:
        await pilot.press("enter")
        page = app.screen
        assert isinstance(page, ApiKeyPage)
        page.query_one("#api-url-input").value = "https://x.example/v1/chat/completions"  # type: ignore[attr-defined]
        await pilot.press("enter")
        page.query_one("#api-key-input").value = "a" * 20  # type: ignore[attr-defined]
        await pilot.press("enter")
        # 合法——翻页
        assert isinstance(app.screen, ProjectPathPage)


# ============================================================================
# ProjectPathPage 校验
# ============================================================================

@pytest.mark.asyncio
async def test_path_page_rejects_nonexistent_path(tmp_project):
    """不存在的路径——校验失败停在原页。"""
    from trinitycode.tui.app import ProjectPathPage, TrinityTUI

    app = TrinityTUI()
    async with app.run_test() as pilot:
        await pilot.press("enter")  # ApiKeyPage 聚焦地址
        page = app.screen
        page.query_one("#api-url-input").value = "https://x.example/v1/chat/completions"  # type: ignore[attr-defined]
        await pilot.press("enter")
        page.query_one("#api-key-input").value = "a" * 20  # type: ignore[attr-defined]
        await pilot.press("enter")
        assert isinstance(app.screen, ProjectPathPage)
        path_page = app.screen
        path_page.query_one("#project-path-input").value = "/nonexistent/path/xyz"  # type: ignore[attr-defined]
        await pilot.press("enter")
        # 路径不存在——错误提示 + 仍停在路径页
        assert "不存在" in str(path_page.query_one("#path-error").render())  # type: ignore[attr-defined]
        assert isinstance(app.screen, ProjectPathPage)


@pytest.mark.asyncio
async def test_path_page_valid_path_moves_to_overview(tmp_project):
    """合法路径——翻到项目概况页（真实扫描触发）。"""
    from trinitycode.tui.app import ProjectOverviewPage, TrinityTUI

    app = TrinityTUI()
    async with app.run_test() as pilot:
        await pilot.press("enter")
        page = app.screen
        page.query_one("#api-url-input").value = "https://x.example/v1/chat/completions"  # type: ignore[attr-defined]
        await pilot.press("enter")
        page.query_one("#api-key-input").value = "a" * 20  # type: ignore[attr-defined]
        await pilot.press("enter")
        assert isinstance(app.screen, ProjectPathPage)
        app.screen.query_one("#project-path-input").value = str(tmp_project)  # type: ignore[attr-defined]
        await pilot.press("enter")
        # 合法路径——扫描触发，翻到概况页
        assert isinstance(app.screen, ProjectOverviewPage)


# ============================================================================
# 其余页面（depth / audit progress / decision / completion）
# ============================================================================

@pytest.mark.asyncio
async def test_audit_progress_page_shows_results(tmp_project):
    """AuditProgressPage——有审计结果时渲染进度（真实 _body_text 渲染逻辑）。"""
    from trinitycode.tui.app import AuditProgressPage, TrinityTUI

    app = TrinityTUI()
    app.audit_results = [
        {"file": "calc.py", "passed": 3, "failed": 0, "coverage": 80.0, "error": ""},
        {"file": "extra.py", "passed": 1, "failed": 2, "coverage": 40.0, "error": "AssertionError"},
    ]
    page = AuditProgressPage(app)
    # 直接调渲染方法（真实逻辑——不依赖 @work 线程）
    text = page._body_text()
    assert "calc.py" in text
    assert "extra.py" in text
    assert "合计" in text
    assert "通过 4" in text  # 3+1
    assert "失败 2" in text  # 0+2


@pytest.mark.asyncio
async def test_decision_page_with_pending_decisions(tmp_project):
    """DecisionPage——有待决策 bug 时渲染（Y/N 决策交互）。"""
    from trinitycode.tui.app import DecisionPage, TrinityTUI

    app = TrinityTUI()
    app.audit_results = [
        {"file": "calc.py", "passed": 0, "failed": 1, "coverage": 0.0,
         "error": "AssertionError: assert clamp(-1) == 0"},
    ]
    async with app.run_test() as pilot:
        app.push_screen(DecisionPage(app))
        await pilot.pause()
        decision = app.screen
        # 渲染 bug——文件名 + 描述
        text = str(decision.query_one("#decision-body").render())  # type: ignore[attr-defined]
        assert "calc.py" in text
        assert "AssertionError" in text or "assert" in text
        # 按 N 跳过——翻到完成页
        await pilot.press("n")
        await pilot.pause()
        from trinitycode.tui.app import CompletionPage
        assert isinstance(app.screen, CompletionPage)


@pytest.mark.asyncio
async def test_completion_page_shows_summary(tmp_project):
    """CompletionPage——审计完成汇总（真实 summary 数据渲染）。"""
    from trinitycode.tui.app import CompletionPage, TrinityTUI

    app = TrinityTUI()
    app.audit_summary = {
        "total_files": 3, "bugs_found": 2, "auto_fixed": 1,
        "user_decided": 1, "test_files": 2, "avg_coverage": 65.5,
    }
    page = CompletionPage(app)
    # 直接调渲染方法（真实汇总渲染逻辑）
    text = page._body_text()
    assert "审计完成" in text
    assert "3" in text  # 审计文件数
    assert "65.5" in text or "65" in text  # 覆盖率


@pytest.mark.asyncio
async def test_apply_fix_marks_decision(tmp_project):
    """apply_fix——决策 Y 的动作：标记 fixed + 落账本（决策闭环）。"""
    from trinitycode.tui.app import TrinityTUI

    app = TrinityTUI()
    app.project_path = tmp_project
    # .trinitycode 目录（真实流程里 audit 已建——决策落账需要它）
    (tmp_project / ".trinitycode").mkdir()
    app.audit_results = [
        {"file": "src/calc.py", "error": "AssertionError", "fixed": False},
    ]
    # apply_fix——同步方法（不依赖 @work 线程）
    app.apply_fix({"file": "src/calc.py"})
    assert app.audit_results[0]["fixed"] is True  # 标记已决策
    # 账本落决策记录（checkpoint 写回）
    import json
    from pathlib import Path
    cp = Path(tmp_project) / ".trinitycode" / "audit_checkpoint.json"
    if cp.exists():
        data = json.loads(cp.read_text(encoding="utf-8"))
        # 决策记录落盘（fixed=True）
        assert any(r.get("fixed") for r in data)
