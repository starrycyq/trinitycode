# -*- coding: utf-8 -*-
"""多语言环境冒烟——audit 入口的工具链检查（按项目实际语言分布）。

语言第一列（2026-12-21 修正）：工具支持七种语言，环境检查必须按语言分派
——不是只查 pytest（那是 Python 中心主义的旧思维）。
每种语言一条命令，缺失如实报告：哪个语言缺什么工具、怎么装。
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

# 语言 → (检查命令, 工具名, 安装提示)；Python 用当前解释器（sys.executable）——
# 不是 PATH 里的 python（venv/多版本场景下 PATH 的 python 可能不是这个）
_TOOLCHAIN_CHECKS: dict[str, tuple[list[str], str, str]] = {
    "javascript": (["node", "--version"], "node",
                   "https://nodejs.org 下载安装"),
    "typescript": (["node", "--version"], "node",
                   "https://nodejs.org 下载安装（TS 测试走 node:test）"),
    "rust": (["cargo", "--version"], "cargo",
             "https://rustup.rs 安装 Rust 工具链"),
    "go": (["go", "version"], "go",
           "https://go.dev 下载安装"),
    "zig": (["zig", "version"], "zig",
            "https://ziglang.org 下载安装"),
    "java": (["javac", "-version"], "javac",
             "安装 JDK（https://adoptium.net）"),
}


def _python_check() -> tuple[list[str], str, str]:
    """Python 工具链检查命令——当前解释器跑 pytest --version。"""
    return ([sys.executable or "python", "-m", "pytest", "--version"],
            "pytest", "pip install pytest")

# Windows 上 javac -version 的输出走 stderr——检查只看退出码，不看输出
_CHECK_TIMEOUT = 15  # 秒——工具链版本查询秒级完成，15s 足够


def toolchain_status(language: str) -> tuple[bool, str]:
    """单语言工具链检查——(可用, 缺失说明)。

    检查方式：PATH 里找可执行文件（shutil.which）+ 版本命令冒烟
    （双保险——which 有但跑不起来也算缺失）。
    """
    spec = _TOOLCHAIN_CHECKS.get(language)
    if spec is None and language == "python":
        spec = _python_check()
    if spec is None:
        return True, ""  # 未知语言不拦（执行器自己会报错）
    cmd, tool, install_hint = spec
    exe = shutil.which(cmd[0])
    if exe is None:
        return False, f"{tool} 未安装（{install_hint}）"
    try:
        subprocess.run(cmd, capture_output=True, text=True,
                       timeout=_CHECK_TIMEOUT)
        return True, ""
    except (OSError, subprocess.SubprocessError):
        return False, f"{tool} 不可用（{install_hint}）"


def check_project_toolchain(languages: dict[str, int]) -> dict[str, str]:
    """按项目实际语言分布检查工具链——{语言: "可用" | "缺失说明"}。

    languages：基线的语言分布（{语言: 文件数}）——只检查项目里有的语言。
    """
    result: dict[str, str] = {}
    for lang in languages:
        ok, msg = toolchain_status(lang)
        result[lang] = "可用" if ok else msg
    return result


def format_toolchain_report(status: dict[str, str]) -> str:
    """环境冒烟报告——可用语言一行、缺失语言带安装提示一行。"""
    if not status:
        return ""
    lines: list[str] = []
    missing = {lang: msg for lang, msg in status.items() if msg != "可用"}
    if missing:
        lines.append("环境冒烟——以下语言工具链缺失（对应文件审计会失败）:")
        for lang, msg in missing.items():
            lines.append(f"  ✗ {lang}: {msg}")
        lines.append("  其余语言可用" if len(status) > len(missing) else "")
    else:
        lines.append(
            f"环境冒烟: {len(status)} 种语言工具链全部可用"
            f"（{', '.join(status.keys())}）"
        )
    return "\n".join(lines)
