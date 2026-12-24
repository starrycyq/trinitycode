# -*- coding: utf-8 -*-
"""修复验证闭环（verify）——审计发现 → 修复 → 验证 → 产物状态确认。

旅程位置（编排层第二根线）：audit 发现 bug（红测试 = 发现）→ 用户修完代码 →
verify 重跑该文件的全部审计产物测试：
- 红转绿 = 修复确认；仍红 = 未修完；绿转红 = 回归。
- 产物测试留在 tests/——工具只管产物自洽与验证；是否采纳进用户的
  测试套件由用户决定（工具不代决，2026-12-21 产品边界修正）。

设计原则：
- **账本驱动的产物发现**：只认账本里真实审过的源文件（不靠命名猜测——
  用户自己的测试也叫 *_test.py，认领错了就是替别人背锅）。
- **只跑不写**：产物文件已在盘上，verify 不重新生成、不改动它——
  验证的对象就是当初审计留下的那一份。
- **闭环反馈**：结果追加账本 verify 行（unit_id = file::verify，
  不占 file::* 的位——token 行是 status 汇总的数据源，不能被顶掉）。
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path
from typing import Any

from trinitycode.core.trinity.ledger import append_record, load_ledger

TEST_TIMEOUT = 600  # 单产物文件执行上限（秒）——产物是单文件级，10 分钟足够


def product_path(project_path: Path, rel_source: str) -> Path:
    """源文件 → 审计产物测试文件路径（products 策略——与引擎落盘同一命名来源）。"""
    from trinitycode.core.trinity.test_run_strategies import product_files

    paths = product_files(project_path, [rel_source])
    return paths[0] if paths else project_path / "tests" / "missing_test.py"


def find_products(project_path: Path, file_filter: str | None = None) -> list[tuple[str, Path]]:
    """账本驱动的产物发现。

    账本里审过的每个源文件 → 推导产物路径 → 存在才认领。
    file_filter：只验证该源文件（相对路径，分隔符不敏感）。
    """
    records = load_ledger(project_path)
    wanted: str | None = None
    if file_filter:
        wf = Path(str(file_filter))
        if wf.is_absolute():
            try:
                wf = wf.relative_to(project_path)
            except ValueError:
                pass  # 不在项目根下——按原字符串匹配（必然不命中，如实返回空）
        wanted = str(wf).replace("\\", "/").lstrip("/")

    out: list[tuple[str, Path]] = []
    seen: set[str] = set()
    for r in records:
        rel = (r.get("file") or "").replace("\\", "/")
        if not rel or rel in seen:
            continue
        seen.add(rel)
        if wanted and rel != wanted and not rel.endswith("/" + wanted):
            continue
        p = product_path(project_path, rel)
        if p.exists():
            out.append((rel, p))
    return out


def run_product(project_path: Path, product: Path) -> dict[str, Any]:
    """真实 pytest 跑产物文件（cwd=项目根——conftest 的 sys.path 注入才生效）。

    Returns: {passed, failed, errors, returncode, summary}
    """
    cmd = [sys.executable, "-m", "pytest", str(product), "-q", "--no-header"]
    from trinitycode.core.trinity.local_executors import _sandboxed_env
    proc = subprocess.run(
        cmd, capture_output=True, text=True,
        timeout=TEST_TIMEOUT, cwd=str(project_path), env=_sandboxed_env(),
    )
    passed = failed = errors = 0
    summary = ""
    lines = (proc.stdout or "").splitlines()
    for line in lines:
        # -v 末尾汇总行以 = 开头；-q 末尾是 "N passed, M failed in X.XXs"（无 = 前缀）
        if line.startswith("=") and ("passed" in line or "failed" in line or "error" in line):
            summary = line
    if not summary:
        # -q 兜底：从后往前找第一条带计数的行
        for line in reversed(lines):
            s = line.strip()
            if re.search(r"\d+ (passed|failed|error)", s):
                summary = s
                break
    if summary:
        m = re.search(r"(\d+) passed", summary)
        passed = int(m.group(1)) if m else 0
        m = re.search(r"(\d+) failed", summary)
        failed = int(m.group(1)) if m else 0
        m = re.search(r"(\d+) error", summary)
        errors = int(m.group(1)) if m else 0
    return {
        "passed": passed, "failed": failed, "errors": errors,
        "returncode": proc.returncode, "summary": summary.strip(),
    }


def last_audit_failed(records: list[dict[str, Any]], rel_source: str) -> int | None:
    """该源文件最近一次审计的红测试数（账本 file::* 行；无计数返回 None）。"""
    rel = rel_source.replace("\\", "/")
    best: dict[str, Any] | None = None
    for r in records:
        if (r.get("file") or "").replace("\\", "/") != rel:
            continue
        if r.get("object") != "*" or r.get("status") == "verify":
            continue
        if "failed" not in r and "passed" not in r:
            continue
        best = r  # 顺序遍历，后面的覆盖前面的（账本只追加，末尾最新）
    if best is None:
        return None
    return int(best.get("failed", 0))


def classify(prev_failed: int | None, now_failed: int) -> tuple[str, str]:
    """红/绿分账 → (类别, 说明)。

    类别：fixed（修复确认）/ green（保持绿）/ partial（部分修复）/
    red（仍红/首次红）/ regress（回归）
    """
    if now_failed == 0:
        if prev_failed is None:
            return "green", "全绿（上次审计无红绿计数——旧版行）"
        if prev_failed == 0:
            return "green", "保持绿"
        return "fixed", f"修复确认（{prev_failed} 红全部转绿）"
    if prev_failed is None:
        return "red", f"仍有 {now_failed} 红（上次审计无红绿计数——旧版行）"
    if now_failed > prev_failed:
        return "regress", f"回归（{prev_failed} → {now_failed} 红）"
    if now_failed < prev_failed:
        return "partial", f"部分修复（{prev_failed} → {now_failed} 红）"
    return "red", f"未变化（仍 {now_failed} 红）"


def run_verify(project_path: Path, file_filter: str | None = None) -> list[dict[str, Any]]:
    """验证全部（或指定文件的）审计产物——红/绿分账 + 账本 verify 行。

    Returns: 逐文件结果列表（rel_source, product, run, prev_failed, category, note）
    """
    records = load_ledger(project_path)
    results: list[dict[str, Any]] = []
    for rel, product in find_products(project_path, file_filter):
        prev_failed = last_audit_failed(records, rel)
        try:
            run = run_product(project_path, product)
        except subprocess.TimeoutExpired:
            run = {"passed": 0, "failed": 0, "errors": 0, "timeout": True}
        category, note = classify(prev_failed, run["failed"])
        # 闭环反馈：verify 行落账本（独立 unit_id——不顶掉 file::* 的 token 行）
        append_record(project_path, {
            "unit_id": f"{rel}::verify",
            "file": rel,
            "object": "verify",
            "source_hash": "",
            "status": "verify",
            "passed": run["passed"],
            "failed": run["failed"],
            "prev_failed": prev_failed,
            "category": category,
        })
        results.append({
            "rel_source": rel, "product": product,
            "run": run, "prev_failed": prev_failed,
            "category": category, "note": note,
        })
    return results
