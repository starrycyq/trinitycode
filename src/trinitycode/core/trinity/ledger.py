# -*- coding: utf-8 -*-
"""审计账本（ledger）——单元级状态记录，产品留存的核心脊柱。

设计原则（从实测坑提炼，2026-12-21）：
- **完成即提交**：每单元（文件×对象）一条记录，任何时刻中断，已完成的工作已在盘上
- **只追加不修改**：历史发现不丢；同一单元重审时追加新记录，查询取最新一条
- **原子写**：临时文件 + os.replace——写一半崩溃不损坏账本
- **hash 失效**：单元带源码 hash，源码变化 → stale → 自动重审（增量审查的基础）
- **账本驱动一切**：执行只是账本的推进器；pending = 扫描结果 - 账本最新 done

账本行（jsonl，每行一个 JSON 对象）：
    {"ts": ..., "unit_id": "src/x.py::func_a", "file": "src/x.py",
     "object": "func_a", "source_hash": "…", "status": "done|error|blocked",
     "passed": N, "failed": N, "tokens": {...}, "model": "...", "strategy": "..."}

状态语义：
- done：单元审计完成（红测试 = 发现，绿测试 = 回归资产）
- error：执行出错（可重试）
- blocked：额度/网络等外部原因暂停（换 key 后 resume）
- pending：不在账本里（扫描结果与账本的差集推导，不落盘）
- stale：账本里 done 但源码 hash 变了（推导态）
"""

from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any

LEDGER_FILE = ".trinitycode/ledger.jsonl"


def ledger_path(project_path: str | Path) -> Path:
    return Path(project_path) / LEDGER_FILE


def object_hash(source: str) -> str:
    """对象源码 hash——stale 检测的依据。"""
    return hashlib.md5((source or "").encode("utf-8", errors="replace")).hexdigest()[:12]


def unit_id(rel_path: str, obj_name: str) -> str:
    """单元 ID——文件 × 对象名，唯一确定一个审计单元。"""
    return f"{rel_path.replace(chr(92), '/')}::{obj_name}"


def append_record(project_path: str | Path, record: dict[str, Any]) -> None:
    """追加一条单元记录（原子写——临时文件 + replace）。

    崩溃安全：append 是 jsonl 追加，逐行完整；写盘用 fsync 后 rename 确保落盘。
    """
    path = ledger_path(project_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    record.setdefault("ts", datetime.now().isoformat(timespec="seconds"))
    line = json.dumps(record, ensure_ascii=False)
    # 追加写——jsonl 的行级完整性靠"一行一次 write + 换行符收尾"
    tmp = path.with_suffix(".jsonl.tmp")
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(line + "\n")
            f.flush()
            os.fsync(f.fileno())
        # 追加：把 tmp 行并入账本（读旧 + 写新 + rename，避免并发追加竞争）
        existing = path.read_text(encoding="utf-8") if path.exists() else ""
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(existing + line + "\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(str(tmp), str(path))
    except OSError:
        # 账本写失败不阻断审计主流程——产物（测试文件）已落盘，下次可从产物恢复
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass


def load_ledger(project_path: str | Path) -> list[dict[str, Any]]:
    """读账本（损坏行跳过——单行损坏不废整个账本）。"""
    path = ledger_path(project_path)
    if not path.exists():
        return []
    records: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            records.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return records


def latest_by_unit(records: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """每个 unit_id 取最新一条（重审后旧记录不再算数）。"""
    latest: dict[str, dict[str, Any]] = {}
    for r in records:
        latest[r.get("unit_id", "")] = r
    return latest


def unit_status(
    ledger_latest: dict[str, dict[str, Any]],
    rel_path: str,
    obj_name: str,
    current_hash: str,
) -> str:
    """单元当前状态：pending / done / stale / error / blocked。

    优先级：无记录 → pending；有记录按最新状态；done 但 hash 不符 → stale。
    """
    uid = unit_id(rel_path, obj_name)
    rec = ledger_latest.get(uid)
    if rec is None:
        return "pending"
    status = rec.get("status", "")
    if status == "done" and rec.get("source_hash") != current_hash:
        return "stale"
    return status or "pending"


def summarize(project_path: str | Path) -> dict[str, Any]:
    """账本汇总——status 命令的数据源。

    Returns:
        {units_done, units_error, units_blocked, units_stale,
         tokens_total, tokens_reasoning, calls, by_model}
    """
    records = load_ledger(project_path)
    latest = latest_by_unit(records)
    done = error = blocked = skipped = stale = 0
    tokens_total = tokens_reasoning = calls = 0
    by_model: dict[str, int] = {}
    seen_stale: set[str] = set()
    # stale 需要当前 hash 对比——汇总里只统计账本内状态；stale 由 status 命令结合扫描算
    for uid, rec in latest.items():
        s = rec.get("status", "")
        if s == "done":
            done += 1
        elif s == "error":
            error += 1
        elif s == "blocked":
            blocked += 1
        elif s == "skipped":
            skipped += 1
        tk = rec.get("tokens") or {}
        tokens_total += int(tk.get("prompt_tokens", 0)) + int(tk.get("completion_tokens", 0))
        tokens_reasoning += int(tk.get("reasoning_tokens", 0))
        calls += int(tk.get("calls", 0))
        model = rec.get("model")
        if model:  # verify 行无模型——不污染模型分布
            by_model[model] = by_model.get(model, 0) + 1
    return {
        "units_done": done,
        "units_skipped": skipped,
        "units_error": error,
        "units_blocked": blocked,
        "units_stale": len(seen_stale),
        "tokens_total": tokens_total,
        "tokens_reasoning": tokens_reasoning,
        "calls": calls,
        "by_model": by_model,
        "records": len(records),
    }
