"""TrinityCode TUI - 终端图形界面。

基于 Textual 框架的 lazygit 风格面板式 TUI，
让用户在项目文件夹中直接打开并管理节点/预设/执行。

Usage:
    trinitycode            # 启动 TUI（无参数）
    trinitycode generate   # 保留原有 CLI 子命令
"""

from trinitycode.tui.app import TrinityTUI, run_tui

__all__ = ["TrinityTUI", "run_tui"]
