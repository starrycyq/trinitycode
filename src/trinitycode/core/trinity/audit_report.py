"""审计报告——把审计产出变成 agent 可直接消费的修复清单。

用户看不懂测试文件；agent 拿着报告能一次修完：
每条发现 = 文件 / 函数 / 失败数 / 错误详情（业务期望 vs 实际），
修 source 后跑对应测试，绿了就修好了。

数据来自审计 checkpoint（results 列表），不额外调 LLM。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def render_audit_report(
    results: list[dict[str, Any]],
    project_path: str | Path | None = None,
) -> str:
    """把审计结果渲染成 agent 修复清单 markdown。

    results：run_audit 的 checkpoint 结果（每文件一条 dict）。
    """
    out: list[str] = []
    project_name = Path(project_path).name if project_path else "项目"
    out.append(f"# 审计报告：{project_name}")
    out.append("")
    out.append("> 审计驱动测试：LLM 读源码找 bug → 写暴露 bug 的测试 → 失败即发现。"
                "本报告是修复清单；对应测试文件在项目 tests/ 目录，修完应红转绿。")
    out.append("")

    total_files = len(results)
    passed = sum(r.get("passed", 0) for r in results)
    failed = sum(r.get("failed", 0) for r in results)
    files_with_findings = [r for r in results if r.get("failed", 0) > 0]
    files_with_analysis = [r for r in results if r.get("bug_analysis")]
    out.append("## 汇总")
    out.append("")
    out.append(f"- 审计文件：{total_files}")
    out.append(f"- 测试通过：{passed}")
    out.append(f"- **发现 bug：{failed}**（{len(files_with_findings)} 个文件有失败测试）")
    if files_with_analysis:
        out.append(f"- **收获分析：{len(files_with_analysis)} 个文件**（测试未完成但模型找到了 bug——分析已入清单）")
    tk_total = sum(
        r.get("tokens", {}).get("prompt_tokens", 0) + r.get("tokens", {}).get("completion_tokens", 0)
        for r in results
    )
    tk_reason = sum(r.get("tokens", {}).get("reasoning_tokens", 0) for r in results)
    tk_calls = sum(r.get("tokens", {}).get("calls", 0) for r in results)
    if tk_calls:
        share = f"，推理 {tk_reason:,}（占 {tk_reason / tk_total:.0%}）" if tk_total else ""
        out.append(f"- token 消耗：{tk_total:,}（{tk_calls} 次调用{share}）")
    out.append("")

    out.append("## 修复清单（按文件）")
    out.append("")
    if not files_with_findings and not files_with_analysis:
        out.append("没有发现——所有测试通过，代码没有审计到缺陷。")
        out.append("")
    else:
        out.append("| # | 文件 | 策略 | 失败数 | token | 首个错误（业务期望 vs 实际） |")
        out.append("|---|------|------|--------|-------|------------------------------|")
        shown = files_with_findings + [r for r in files_with_analysis if r not in files_with_findings]
        for i, r in enumerate(shown, 1):
            err = (r.get("error") or "").replace("|", "\\|").replace("\n", " ")[:160]
            tk = r.get("tokens", {})
            tok = f"{tk.get('prompt_tokens', 0) + tk.get('completion_tokens', 0):,}" if tk.get("calls") else "—"
            out.append(
                f"| {i} | `{r.get('rel_path') or r.get('file', '')}` | "
                f"{r.get('strategy', '')} | {r.get('failed', 0)} | {tok} | {err} |"
            )
        out.append("")

    out.append("## 逐文件详情")
    out.append("")
    shown = files_with_findings + [r for r in files_with_analysis if r not in files_with_findings]
    for r in shown:
        out.append(f"### {r.get('rel_path') or r.get('file', '?')}")
        out.append("")
        out.append(f"- 策略：{r.get('strategy', '')}")
        out.append(f"- 失败测试：{r.get('failed', 0)} 个（每个失败测试的注释里写了 bug 分析）")
        tk = r.get("tokens", {})
        if tk.get("calls"):
            out.append(f"- token：{tk.get('prompt_tokens', 0) + tk.get('completion_tokens', 0):,}"
                       f"（{tk.get('calls')} 次调用，推理 {tk.get('reasoning_tokens', 0):,}）")
        err = (r.get("error") or "").strip()
        if err:
            out.append("- 首个错误：")
            out.append("")
            out.append(f"```")
            out.append(err[:800])
            out.append(f"```")
            out.append("")
        analysis = r.get("bug_analysis") or []
        if analysis:
            out.append(f"- **模型收获的 bug 分析（{len(analysis)} 条）**——测试未完成，但这些是模型读源码找到的：")
            out.append("")
            for a in analysis[:12]:
                out.append(f"  - {a[:200]}")
            if len(analysis) > 12:
                out.append(f"  - … 另有 {len(analysis) - 12} 条")
            out.append("")
        cov = r.get("coverage")
        if cov:
            out.append(f"- 覆盖率：{cov:.1f}%")
        out.append(f"- 测试文件：项目 tests/ 目录下对应测试（按源文件名生成）")
        out.append("")

    out.append("## 给修复 agent 的操作指引")
    out.append("")
    out.append("1. 按下表逐条修 source——修法按「首个错误」里的业务期望来，不要抄当前行为")
    out.append("2. 修完跑对应测试文件——全部红转绿即修好；仍有红的回到第 1 步")
    out.append("3. 不要改测试文件本身——它们是防回归的契约（断言=业务正确行为）")
    out.append("4. 修完的条目从清单划掉；报告与测试文件留在项目里作为审计记录")
    out.append("")
    return "\n".join(out)


def write_audit_report(
    results: list[dict[str, Any]],
    project_path: str | Path,
    output: str | Path | None = None,
) -> Path:
    """落盘审计报告。返回报告路径。"""
    target = Path(output) if output else Path(project_path) / ".trinitycode" / "audit_report.md"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(render_audit_report(results, project_path), encoding="utf-8")
    return target


def load_checkpoint(project_path: str | Path) -> list[dict[str, Any]]:
    """读 checkpoint（审计结果的持久化形态）。"""
    path = Path(project_path) / ".trinitycode" / "audit_checkpoint.json"
    if not path.exists():
        return []
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return []
