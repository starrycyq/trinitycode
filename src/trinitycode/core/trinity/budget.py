# -*- coding: utf-8 -*-
"""token 预算上限（--budget）——"预算有限"旅程入口。

语义（诚实优先）：预算是**停止信号**不是精确配额——
- 每文件开审前检查本轮已花费；达到预算 → 停止推进，后续文件留待下次
- 最后一个文件可能让实际花费超过预算（单文件成本不可预知）——
  如实报告实际花费与超支，不假装精确
- budget=None / 0 = 不限（默认）

粒度取舍：文件级检查（引擎是已打磨的核心，不侵入对象级钩子）。
mega 文件单文件就可能超预算——报告里如实说明。
"""

from __future__ import annotations


def budget_exhausted(spent: int, budget: int | None) -> bool:
    """本轮已花费是否达到预算（None/0/负数 = 不限）。

    spent >= budget 即停——达到即停，不留"还差一点"的模糊区间。
    """
    if not budget or budget <= 0:
        return False
    return spent >= budget


def format_budget_report(
    spent: int,
    budget: int | None,
    remaining_files: int,
    remaining_units: int,
) -> str:
    """预算停止报告——实际花费 + 超支如实说 + 剩余工作量。"""
    if not budget or budget <= 0:
        return ""
    over = spent > budget
    head = (
        f"预算停止: 预算 {budget:,} token，本轮已用 {spent:,}"
        + (f"（超支 {spent - budget:,}——最后一个文件的代价）" if over else "，未超支）")
    )
    tail = (
        f"剩余 {remaining_files} 个文件 / {remaining_units} 个单元未审——"
        "下次 audit 继续（账本已记已审部分）"
    )
    return f"{head}——{tail}"
