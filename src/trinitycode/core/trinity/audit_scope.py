# -*- coding: utf-8 -*-
"""范围选择器——四种审查形态的入口管道（audit 命令的引擎无关层）。

统一链路：范围（人下命令）→ 文件列表 → 对象级单元选择（账本驱动）→
构造过滤后 FileInfo 交给执行层（audit_one），执行结果回写账本。

四种形态共用同一条管道，只是入口参数不同：
- 单函数快审：--file X --function Y（1 个单元，绕过风险预过滤）
- 模块批量审：--module path（目录下全部文件的待审单元）
- 指定文件审：--file X（该文件待审单元）
- 增量推进：无参数（全部文件的 pending/stale/error 单元——账本驱动）
"""

from __future__ import annotations

import logging
from dataclasses import replace
from pathlib import Path
from typing import Any, Iterator

from trinitycode.core.trinity.ledger import (
    latest_by_unit,
    load_ledger,
    object_hash,
    unit_status,
)
from trinitycode.core.trinity.test_dispatcher import FileInfo, scan_file

logger = logging.getLogger(__name__)

_IGNORED_DIRS = {
    ".git", "__pycache__", ".temp", ".trinitycode", "node_modules",
    ".venv", "venv", "env", "build", "dist", ".pytest_cache", ".ruff_cache",
    "temp_test_dir", "tests", "test",
    ".zig-cache", ".zig-out", ".zig-global", "target",  # Zig/Rust 构建产物——不审
}
_CODE_EXTENSIONS = {".py", ".js", ".ts", ".jsx", ".tsx", ".rs", ".go", ".java", ".zig"}


def collect_files(project_path: Path, file: Path | None, module: Path | None) -> list[Path]:
    """范围 → 文件列表。--file 单文件 / --module 目录 / 默认全项目。"""
    if file is not None:
        return [file if file.is_absolute() else project_path / file]
    root = (project_path / module) if module is not None else project_path
    if not root.exists():
        return []
    out: list[Path] = []
    for p in sorted(root.rglob("*")):
        if not p.is_file():
            continue
        try:
            rel_parts = p.relative_to(project_path).parts
        except ValueError:
            continue
        if any(part in _IGNORED_DIRS for part in rel_parts[:-1]):
            continue
        if p.suffix.lower() not in _CODE_EXTENSIONS:
            continue
        out.append(p)
    return out


def _objects_of(info: FileInfo) -> list[dict[str, Any]]:
    """文件的可审对象清单（函数 + 类）。"""
    objs: list[dict[str, Any]] = []
    objs.extend(info.functions or [])
    objs.extend(info.classes or [])
    return objs


def select_pending(
    project_path: Path,
    info: FileInfo,
    function: str | None,
) -> tuple[FileInfo, list[dict[str, Any]], set[str], bool]:
    """账本驱动的单元选择。

    Returns:
        (filtered_info, pending_objs, done_names, skip_prefilter)
        - done_names：该文件账本里已 done 的对象——引擎产物收敛时保留其段
        - --function 指定时：只带指定对象，skip_prefilter=True（点名的不走 LOW 风险跳过）
        - 无指定时：只带 pending/stale/error/blocked 对象（已 done 且未变的跳过）
    """
    rel_path = str(Path(info.path).relative_to(project_path))
    ledger_latest = latest_by_unit(load_ledger(project_path))

    all_objs = _objects_of(info)
    done_names: set[str] = set()
    if function is not None:
        # 点名匹配：对象名（函数/类名）直接匹配；类的方法名也匹配——
        # 点名类里的方法（mask_string）→ 选中包含它的类（点名对所有策略生效）
        named = [
            o for o in all_objs
            if o.get("name") == function
            or any(m == function for m in (o.get("methods") or []))
        ]
        if not named:
            return info, [], done_names, True
        # 点名 + 账本已 done 且源码未变 → 跳过（重审已审单元是浪费）
        # 点名 + stale/无记录/error → 审（用户点名优先于风险预过滤）
        fresh: list[dict[str, Any]] = []
        for o in named:
            h = object_hash(o.get("source") or "")
            st = unit_status(ledger_latest, rel_path, o.get("name", ""), h)
            if st == "done":
                done_names.add(o["name"])
                logger.info("点名对象 %s 已审且源码未变——跳过（重审浪费）", function)
            else:
                fresh.append(o)
        if not fresh:
            return info, [], done_names, True
        fns = [f for f in (info.functions or []) if f.get("name") == function]
        cls = [
            c for c in (info.classes or [])
            if c.get("name") == function
            or function in (c.get("methods") or [])
        ]
        return replace(info, functions=fns, classes=cls), fresh, done_names, True

    pending: list[dict[str, Any]] = []
    for o in all_objs:
        h = object_hash(o.get("source") or "")
        st = unit_status(ledger_latest, rel_path, o.get("name", ""), h)
        if st == "done" or st == "skipped":
            # skipped（入口单元等工具识别为不可审的）同 done——不再重审
            done_names.add(o["name"])
        else:  # pending / stale / error / blocked 都要（重）审
            pending.append(o)
    # 过滤后的 FileInfo 只带待审对象——已 done 的不进引擎（不重审、不重烧）
    pend_names = {o["name"] for o in pending}
    fns = [f for f in (info.functions or []) if f.get("name") in pend_names]
    cls = [c for c in (info.classes or []) if c.get("name") in pend_names]
    return replace(info, functions=fns, classes=cls), pending, done_names, False


def iter_scope(
    project_path: Path,
    file: Path | None,
    module: Path | None,
    function: str | None,
    diff_files: set[str] | None = None,
) -> Iterator[tuple[FileInfo, list[dict[str, Any]], set[str], bool]]:
    """范围 → 逐文件产出 (FileInfo, 待审对象, done_names, skip_prefilter)。

    扫描失败 / 无待审对象的文件自然跳过（不产出）。
    diff_files：--diff 模式——只处理这些相对路径的文件（基线 diff 检测到的
    变化/新增文件）；配合账本对比取这些文件里的待审单元。
    """
    for p in collect_files(project_path, file, module):
        if diff_files is not None:
            try:
                rel = "/".join(p.relative_to(project_path).parts)
            except ValueError:
                continue
            if rel not in diff_files:
                continue
        info = scan_file(str(p))
        if info is None:
            logger.warning("扫描失败（跳过）: %s", p)
            continue
        filtered, pending, done, skip_pref = select_pending(project_path, info, function)
        if pending:
            yield filtered, pending, done, skip_pref
