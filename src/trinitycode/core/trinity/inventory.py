# -*- coding: utf-8 -*-
"""项目基线（inventory）——工具记忆的"现状表"。

概念（2026-12-21，产品形态的关键补全）：
本工具是持续伴侣，不是一次性扫码器。用户用工具的第一天，任何命令都会自动完成
初始化——全量体检建立基线：语言归属 → 单元化 → 复杂度 → hash → 静态分布表。
之后每次使用自动 diff 更新（秒级、幂等）：新增文件补入、删除文件移除、
变化文件标 stale。**基线对比即项目级 diff——不依赖 git**。

双表模型：
- inventory（本模块）：项目长什么样——现状·形态
- ledger（ledger.py）：审计做了什么——动作·历史
任何审查需求 = 两表上的查询；status = 两表对比视图。
"""

from __future__ import annotations

import hashlib
import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Any

from trinitycode.core.trinity.test_dispatcher import scan_file

logger = logging.getLogger(__name__)

INVENTORY_FILE = ".trinitycode/inventory.json"
_IGNORED_DIRS = {
    ".git", "__pycache__", ".temp", ".trinitycode", "node_modules",
    ".venv", "venv", "env", "build", "dist", ".pytest_cache", ".ruff_cache",
    "temp_test_dir", "tests", "test",
}
_CODE_EXTENSIONS = {".py", ".js", ".ts", ".jsx", ".tsx", ".rs", ".go", ".java", ".zig"}
_SUFFIX_LANG = {".py": "python", ".js": "javascript", ".jsx": "javascript",
                ".ts": "typescript", ".tsx": "typescript", ".rs": "rust",
                ".go": "go", ".java": "java", ".zig": "zig"}


def inventory_path(project_path: str | Path) -> Path:
    return Path(project_path) / INVENTORY_FILE


def file_hash(path: Path | str) -> str:
    """整文件 hash——基线 diff 的最小比较单位。

    审计裁决（2026-12-21，三轮发现逐项甄别）：
    - str 路径接受（与模块其他函数的 str | Path 约定一致）
    - OSError 不吞：文件不存在/目录/无权限直接传播（异常显式报错，不静默）
    - 保留 [:12] 截断：48bit 前缀在项目规模下碰撞可忽略；换完整 digest 会让
      存量基线 hash 全部失配 → --diff 误报全项目变更。格式稳定性优先。
    """
    return hashlib.md5(Path(path).read_bytes()).hexdigest()[:12]


def _lang_of(p: Path) -> str:
    return _SUFFIX_LANG.get(p.suffix.lower(), "unknown")


def _units_from_info(info: Any) -> list[dict[str, Any]]:
    """FileInfo → 单元清单（build/refresh 共用——两处漂移出过真 bug）。

    classes[].methods 是方法名字符串列表（不是 dict）——
    类单元复杂度拿不到方法级数据，如实记 0，方法数单独记。
    """
    units: list[dict[str, Any]] = []
    for f in (info.functions or []):
        units.append({
            "name": f.get("name", ""), "kind": "function",
            "complexity": f.get("complexity") or 0,
            "is_async": bool(f.get("is_async")),
        })
    for c in (info.classes or []):
        methods = c.get("methods") or []
        units.append({
            "name": c.get("name", ""), "kind": "class",
            "complexity": 0,  # 类单元复杂度待引擎评估（methods 是名字列表）
            "methods": len(methods),
        })
    return units


def _scan_existing_tests(project_root: Path) -> dict[str, int]:
    """项目常规套件（tests/test_*.py）→ {源文件相对路径: 覆盖它的测试函数数}。

    初始化要体现已有测试覆盖——"264 待审"不该看起来像从零开始：
    项目很大一部分代码早就有测试（审计的参照系，engine 审计时注入 existing_tests）。
    解析方式：测试文件里的 from trinitycode.a.b import ... → 映射到源文件。
    """
    import re

    root = Path(project_root)
    tests_dir = root / "tests"
    if not tests_dir.is_dir():
        return {}
    counts: dict[str, int] = {}
    for tf in sorted(tests_dir.glob("test_*.py")):
        try:
            text = tf.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        # 每个测试文件数出 test 函数数（粗略——一个测试函数一条覆盖边）
        n_tests = len(re.findall(r"^\s*(?:async )?def test_", text, re.MULTILINE))
        if n_tests == 0:
            continue
        # from trinitycode.a.b.c import X → 源文件 src/trinitycode/a/b/c.py
        for m in re.finditer(r"from (trinitycode[\w.]*) import", text):
            mod = m.group(1)
            rel = "/".join(("src", *mod.split("."))) + ".py"
            counts[rel] = counts.get(rel, 0) + n_tests
    return counts


def build_inventory(project_path: str | Path) -> dict[str, Any]:
    """全量体检——建立基线（语言归属 → 单元化 → 复杂度 → hash → 静态分布）。

    秒级、零 LLM 调用。超大文件（scan_file 返回 None）退化统计：
    行数直读、单元记空——大文件恰是典型上帝文件，不静默丢弃。
    """
    root = Path(project_path)
    files: list[dict[str, Any]] = []
    languages: dict[str, int] = {}

    for p in sorted(root.rglob("*")):
        if not p.is_file():
            continue
        try:
            rel_parts = p.relative_to(root).parts
        except ValueError:
            continue
        if any(part in _IGNORED_DIRS for part in rel_parts[:-1]):
            continue
        if p.suffix.lower() not in _CODE_EXTENSIONS:
            continue
        rel = "/".join(rel_parts)
        fh = file_hash(p)
        info = scan_file(str(p))
        if info is not None:
            units = _units_from_info(info)
            lang = info.language or _lang_of(p)
            lines = len(p.read_text(encoding="utf-8", errors="ignore").splitlines())
            files.append({
                "rel_path": rel, "language": lang, "file_hash": fh,
                "lines": lines, "units": units, "oversize": False,
            })
        else:
            # 超大文件——退化统计（不丢出基线）
            lines = 0
            try:
                lines = len(p.read_text(encoding="utf-8", errors="ignore").splitlines())
            except OSError:
                pass
            files.append({
                "rel_path": rel, "language": _lang_of(p), "file_hash": fh,
                "lines": lines, "units": [], "oversize": True,
            })
        languages[files[-1]["language"]] = languages.get(files[-1]["language"], 0) + 1

    # 静态分布表——体检报告摘要（上帝文件/热点函数/语言分布）
    units_total = sum(len(f["units"]) for f in files)
    total_lines = sum(f["lines"] for f in files)
    god_files = [
        {"rel_path": f["rel_path"], "lines": f["lines"], "units": len(f["units"])}
        for f in files if f["lines"] > 500 or len(f["units"]) > 30
    ]
    hot_functions = []
    for f in files:
        for u in f["units"]:
            if u.get("complexity", 0) > 15:
                hot_functions.append(
                    {"rel_path": f["rel_path"], "name": u["name"], "complexity": u["complexity"]}
                )
    hot_functions.sort(key=lambda x: -x["complexity"])

    return {
        "version": 1,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "updated_at": datetime.now().isoformat(timespec="seconds"),
        "files": files,
        # 已有测试覆盖（项目常规套件——初始化结果要体现，不是从零开始）
        "existing_tests": _scan_existing_tests(root),
        "stats": {
            "total_files": len(files),
            "total_units": units_total,
            "total_lines": total_lines,
            "languages": dict(sorted(languages.items(), key=lambda kv: -kv[1])),
            "god_files": god_files,
            "hot_functions": hot_functions[:30],
        },
    }


def load_inventory(project_path: str | Path) -> dict[str, Any] | None:
    path = inventory_path(project_path)
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return None
    # 非 dict JSON（list/数字/字符串/bool/null）违反 dict | None 契约——视为损坏
    return data if isinstance(data, dict) else None


def save_inventory(project_path: str | Path, inv: dict[str, Any]) -> Path:
    path = inventory_path(project_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    # 原子写——基线损坏 = 重建，但不留半截文件
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(inv, ensure_ascii=False, indent=1), encoding="utf-8")
    import os
    os.replace(str(tmp), str(path))
    return path


def refresh(project_path: str | Path) -> dict[str, Any]:
    """每次命令入口自动调用——基线不存在则建立，存在则 diff 更新。

    幂等、秒级、零 LLM。返回值：
        {changed: 本次变化文件数, added: 本次新增, removed: 本次移除,
         inventory: 基线, diff_files: 未审 diff 集合（持久——审计消化前不消失）}
    项目适应的核心：新增/删除/修改的文件自动反映进基线。

    diff 语义（关键设计）：diff_files 不是"本次变化"，而是"尚未被审计的变化"——
    任何命令 refresh 基线都不会吃掉它。只有审计真的审过该文件（audit --diff
    或任何形态的 audit）才由 clear_diff 消化。否则用户先跑 status 再跑
    audit --diff 时 diff 已被 status 吃掉——那是坏掉的承诺。
    """
    root = Path(project_path)
    old = load_inventory(root)
    if old is None:
        inv = build_inventory(root)
        inv["diff_files"] = []  # 首日无历史基线可对比——diff 从第二天起才有意义
        save_inventory(root, inv)
        return {"changed": 0, "added": inv["stats"]["total_files"],
                "removed": 0, "inventory": inv, "first_time": True, "diff_files": set()}

    # diff 更新——逐文件 hash 对比，只重扫变化的
    old_by_rel = {f["rel_path"]: f for f in old.get("files", [])}
    new_hashes: dict[str, str] = {}
    for p in sorted(root.rglob("*")):
        if not p.is_file():
            continue
        try:
            rel_parts = p.relative_to(root).parts
        except ValueError:
            continue
        if any(part in _IGNORED_DIRS for part in rel_parts[:-1]):
            continue
        if p.suffix.lower() not in _CODE_EXTENSIONS:
            continue
        new_hashes["/".join(rel_parts)] = file_hash(p)

    added = removed = changed = 0
    pending_diff = _diff_set(old.get("diff_files"))  # 未审 diff——持久，审计消化前不消失
    files = list(old.get("files", []))
    for rel, fh in new_hashes.items():
        prev = old_by_rel.get(rel)
        if prev is None:
            added += 1
            pending_diff.add(rel)
            # 新文件——全量体检单个文件
            info = scan_file(str(root / rel))
            units = []
            lang = _lang_of(root / rel)
            if info is not None:
                lang = info.language or lang
                units = _units_from_info(info)
            lines = len((root / rel).read_text(encoding="utf-8", errors="ignore").splitlines())
            files.append({
                "rel_path": rel, "language": lang, "file_hash": fh,
                "lines": lines, "units": units,
                "oversize": info is None,
            })
        elif prev.get("file_hash") != fh:
            changed += 1
            pending_diff.add(rel)
            # 变化文件——重新扫描，替换条目（单元变化由 ledger 侧对比 hash 发现 stale）
            info = scan_file(str(root / rel))
            if info is not None:
                prev.update({
                    "file_hash": fh,
                    "lines": len((root / rel).read_text(encoding="utf-8", errors="ignore").splitlines()),
                    "units": _units_from_info(info), "oversize": False,
                })
            else:
                # 变化但扫描不出（超大文件）——hash/oversize 更新，lines 也必须
                # 反映当前磁盘内容（基线统计不因 oversize 过期——链路发现）
                prev.update({
                    "file_hash": fh,
                    "lines": len((root / rel).read_text(encoding="utf-8", errors="ignore").splitlines()),
                    "units": [], "oversize": True,
                })
    removed_rels = set(old_by_rel) - set(new_hashes)
    if removed_rels:
        removed = len(removed_rels)
        files = [f for f in files if f["rel_path"] not in removed_rels]
        pending_diff -= removed_rels  # 删除的文件从未审集合移除

    # 统计重算
    languages: dict[str, int] = {}
    for f in files:
        languages[f["language"]] = languages.get(f["language"], 0) + 1
    old["files"] = files
    old["stats"] = {
        "total_files": len(files),
        "total_units": sum(len(f["units"]) for f in files),
        "total_lines": sum(f["lines"] for f in files),
        "languages": dict(sorted(languages.items(), key=lambda kv: -kv[1])),
        "god_files": [
            {"rel_path": f["rel_path"], "lines": f["lines"], "units": len(f["units"])}
            for f in files if f["lines"] > 500 or len(f["units"]) > 30
        ],
        "hot_functions": sorted(
            ({"rel_path": f["rel_path"], "name": u["name"], "complexity": u["complexity"]}
             for f in files for u in f["units"] if u.get("complexity", 0) > 15),
            key=lambda x: -x["complexity"],
        )[:30],
    }
    old["existing_tests"] = _scan_existing_tests(root)  # 已有测试覆盖——每次 refresh 重算（套件会演进）
    old["diff_files"] = sorted(pending_diff)  # 持久化——status 下次命令可见
    old["updated_at"] = datetime.now().isoformat(timespec="seconds")
    save_inventory(root, old)
    return {"changed": changed, "added": added, "removed": removed,
            "inventory": old, "first_time": False, "diff_files": pending_diff}


def _diff_set(raw: Any) -> set[str]:
    """diff_files 字段 → 集合（工具自写字段也可能是手改过/损坏的）。

    字符串视为单一路径（不拆成字符集）；非法类型（int/None…）视为空。
    """
    if isinstance(raw, str):
        return {raw}
    if isinstance(raw, (list, set, tuple)):
        return {str(x) for x in raw}
    return set()


def clear_diff(project_path: str | Path, rels: set[str] | list[str] | str | None) -> None:
    """审计消化 diff——成功审过的文件从未审集合移除（原子写）。

    只有审计真的完成才调用（完成即提交原则）；执行异常/报告带 error 的文件
    留在集合里等下次重试。任何形态的 audit 都消化（不只 --diff）——审过即无 diff。
    """
    inv = load_inventory(project_path)
    if inv is None:
        return
    if rels is None:
        rels = ()  # None = 没有要消化的——no-op
    if isinstance(rels, str):
        rels = {rels}  # 字符串视为单一路径，不拆字符
    pending = _diff_set(inv.get("diff_files"))
    remaining = pending - set(rels)
    if remaining == pending:
        return  # 没有要消化——不写盘
    inv["diff_files"] = sorted(remaining)
    save_inventory(project_path, inv)


def baseline_units(inv: dict[str, Any] | None) -> list[dict[str, Any]]:
    """基线 → 全部单元清单（审查需求的查询底座）。

    每单元：rel_path + name + kind + complexity + file_hash——
    diff/单函数/模块/全项目等一切范围查询都在这份清单上做过滤。

    审计裁决（2026-12-21，多轮发现矛盾处统一）：
    - 结构畸形（非 dict 的 inv/文件/单元条目、非 list 的 files/units）→ 跳过
    - 标量缺键/None → 保留条目，给默认值（"" / 0）——查询底座不给默认值
      就会因一个无关紧要的字段丢掉整个文件
    - complexity 语义必须是数值：None/False → 0；其余原样保留（不发明转换规则）
    """
    out: list[dict[str, Any]] = []
    if not isinstance(inv, dict):
        return out
    files = inv.get("files")
    if not isinstance(files, list):
        return out
    for f in files:
        if not isinstance(f, dict):
            continue
        units = f.get("units")
        if not isinstance(units, list):
            continue
        for u in units:
            if not isinstance(u, dict):
                continue
            out.append({
                "rel_path": f.get("rel_path") or "",
                "name": u.get("name") or "",
                "kind": u.get("kind") or "",
                "complexity": u.get("complexity") or 0,
                "file_hash": f.get("file_hash") or "",
            })
    return out
