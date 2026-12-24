# -*- coding: utf-8 -*-
"""指路（next steps）——账本状态 → 下一步建议。

旅程位置（编排层第三根线）：status 不只报告状态，还要**指路**——
用户看完状态知道下一步做什么。优先级按用户旅程排：
1. stale（源码变了，产物过时）→ audit --diff 重审
2. 红产物（修复闭环入口）→ verify 查看，修完转绿
3. pending（增量推进）→ audit 推进，建议先审待审最多的文件
4. 基线 diff 未消化 → audit --diff
5. 全清 → 完成（产物采纳由用户决定）

指路是建议不是命令——用户决定执行哪个。
"""

from __future__ import annotations


def suggest_next_steps(
    stale_files: list[str],
    red_files: list[str],
    pending_by_file: dict[str, int],
    diff_pending_files: list[str],
    covered_files: set[str] | None = None,
) -> list[str]:
    """账本状态 → 下一步建议（按优先级，最多给具体文件名）。

    Args:
        stale_files: 源码已变（stale）的文件——产物过时，需重审
        red_files: 产物里有红测试的文件——修复闭环入口
        pending_by_file: {文件: 待审单元数}——增量推进的主体
        diff_pending_files: 基线 diff 里未审的变化/新增文件
        covered_files: 已有套件覆盖的文件——pending 排序时未覆盖优先
            （审计高价值区：套件没测过的代码先审）

    Returns:
        建议行列表（按优先级；每行具体到文件名——指路要能直接行动）
    """
    suggestions: list[str] = []

    if stale_files:
        names = ", ".join(stale_files[:3])
        more = f" 等 {len(stale_files)} 个" if len(stale_files) > 3 else ""
        suggestions.append(
            f"下一步: {len(stale_files)} 个文件源码已变（产物过时）——"
            f"audit --diff 重审: {names}{more}"
        )

    if red_files:
        names = ", ".join(red_files[:3])
        more = f" 等 {len(red_files)} 个" if len(red_files) > 3 else ""
        suggestions.append(
            f"下一步: {len(red_files)} 个文件产物有红测试——"
            f"verify 查看，修完转绿: {names}{more}"
        )

    if pending_by_file:
        # 未覆盖文件优先（审计高价值区——套件没测过的代码先审），
        # 同组内按待审单元数降序
        covered = covered_files or set()
        ranked = sorted(
            pending_by_file.items(),
            key=lambda kv: (kv[0] in covered, -kv[1]),
        )
        top = ranked[:3]
        top_str = ", ".join(f"{rel}（{n} 单元）" for rel, n in top)
        uncovered_n = sum(n for rel, n in pending_by_file.items() if rel not in covered)
        covered_n = sum(n for rel, n in pending_by_file.items() if rel in covered)
        suggestions.append(
            f"下一步: audit 增量推进 {uncovered_n} 个待审单元"
            f"（未覆盖文件——默认推进，提覆盖率；另有 {covered_n} 个在套件已覆盖文件，"
            f"默认跳过——--audit-covered 可显式审，找 bug 用）"
            f"——建议先审: {top_str}"
        )

    if diff_pending_files and not stale_files:
        # stale 已提示 --diff；diff 未消化且无 stale 时单独提示（新增文件等）
        names = ", ".join(diff_pending_files[:3])
        suggestions.append(
            f"下一步: {len(diff_pending_files)} 个未审变化/新增文件待消化——"
            f"audit --diff: {names}"
        )

    if not suggestions:
        suggestions.append(
            "全部完成——账本已覆盖全部单元；产物是否采纳进你的测试套件由你决定"
        )
    return suggestions
