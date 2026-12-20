"""静态结构报告——纯 AST，零 LLM 调用，秒级产出。

治 agent 写代码的通病：上帝文件（一个文件塞了太多职责）。
数据全部来自 scan_file（tree-sitter 提取），不花 token。

报告内容：
1. 总览：文件数/函数数/类数/语言分布
2. 上帝文件：行数/函数数/类数超标——建议拆分
3. 上帝函数：复杂度超标——建议拆分或简化
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from trinitycode.core.trinity.test_dispatcher import scan_file

logger = logging.getLogger(__name__)

# 阈值（可调；超过即标记）
GOD_FILE_LINES = 500      # 单文件超过 500 行
GOD_FILE_FUNCS = 30       # 单文件超过 30 个函数
GOD_FUNC_COMPLEXITY = 15  # 单函数圈复杂度超过 15
GOD_FILE_CLASSES = 8      # 单文件超过 8 个类

# 与审计扫描一致的排除规则
_EXCLUDED_PARTS = {"tests", "test", "vendor", "vendored", "third_party",
                   "migrations", "generated", "build", "dist", ".git",
                   "__pycache__", ".temp", ".trinitycode", "node_modules",
                   ".venv", "venv", "env"}
_EXCLUDED_NAMES = {"conftest.py", "setup.py", "setup.cfg", "tox.ini"}
_CODE_EXTENSIONS = (".py", ".js", ".ts", ".rs", ".go", ".java", ".zig")
# 本工具生成的测试产物（防递归）


def _is_code_file(p: Path) -> bool:
    if p.suffix not in _CODE_EXTENSIONS:
        return False
    if p.name in _EXCLUDED_NAMES:
        return False
    if any(part in _EXCLUDED_PARTS for part in p.parts):
        return False
    if p.name.endswith(("_audit_test.go", "_audit_test.zig", "AuditTest.java",
                        ".test.js", ".test.ts", "_test.py")):
        return False
    if p.name.startswith("test_"):
        return False
    return True


def scan_structure(project_path: str | Path) -> dict[str, Any]:
    """扫描项目结构——纯 AST，返回结构化结果（不含 LLM）。"""
    root = Path(project_path)
    file_stats: list[dict[str, Any]] = []
    languages: dict[str, int] = {}
    total_funcs = 0
    total_classes = 0

    for p in sorted(root.rglob("*")):
        if not p.is_file() or not _is_code_file(p):
            continue
        info = scan_file(str(p))
        if info is None:
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            text = ""
        lines = text.count("\n") + 1
        func_count = len(info.functions)
        class_count = len(info.classes)
        complexities = [f.get("complexity") or 0 for f in info.functions]
        max_cx = max(complexities) if complexities else 0
        avg_cx = round(sum(complexities) / len(complexities), 1) if complexities else 0
        hot_funcs = [
            {"name": f["name"], "line": f.get("line", 0),
             "complexity": f.get("complexity") or 0}
            for f in info.functions if (f.get("complexity") or 0) > GOD_FUNC_COMPLEXITY
        ]
        file_stats.append({
            "path": str(p),
            "rel": str(p.relative_to(root)).replace("\\", "/"),
            "language": info.language,
            "lines": lines,
            "functions": func_count,
            "classes": class_count,
            "max_complexity": max_cx,
            "avg_complexity": avg_cx,
            "hot_functions": hot_funcs,
        })
        languages[info.language] = languages.get(info.language, 0) + 1
        total_funcs += func_count
        total_classes += class_count

    file_stats.sort(key=lambda s: (-s["lines"], -s["functions"]))

    # 上帝文件：行数/函数数/类数超标
    god_files: list[dict[str, Any]] = []
    for s in file_stats:
        reasons = []
        if s["lines"] > GOD_FILE_LINES:
            reasons.append(f"{s['lines']} 行（>{GOD_FILE_LINES}）")
        if s["functions"] > GOD_FILE_FUNCS:
            reasons.append(f"{s['functions']} 个函数（>{GOD_FILE_FUNCS}）")
        if s["classes"] > GOD_FILE_CLASSES:
            reasons.append(f"{s['classes']} 个类（>{GOD_FILE_CLASSES}）")
        if reasons:
            god_files.append({**s, "reasons": reasons})

    return {
        "project": str(root),
        "total_files": len(file_stats),
        "total_functions": total_funcs,
        "total_classes": total_classes,
        "languages": dict(sorted(languages.items(), key=lambda kv: -kv[1])),
        "god_files": god_files,
        "hot_functions_all": [
            {"rel": s["rel"], "name": f["name"], "line": f["line"], "complexity": f["complexity"]}
            for s in file_stats for f in s["hot_functions"]
        ],
        "god_function_threshold": GOD_FUNC_COMPLEXITY,
    }


def render_structure_report(result: dict[str, Any]) -> str:
    """把 scan_structure 的结果渲染成 markdown（给人和 agent 读）。"""
    out: list[str] = []
    out.append(f"# 结构报告：{Path(result['project']).name}")
    out.append("")
    out.append("> 纯静态分析（AST），零 LLM 调用。阈值：文件 > "
               f"{GOD_FILE_LINES} 行 / >{GOD_FILE_FUNCS} 函数 / >{GOD_FILE_CLASSES} 类；"
               f"函数复杂度 >{GOD_FUNC_COMPLEXITY}。")
    out.append("")
    out.append("## 总览")
    out.append("")
    out.append(f"- 代码文件：{result['total_files']}")
    out.append(f"- 函数总数：{result['total_functions']}")
    out.append(f"- 类总数：{result['total_classes']}")
    if result["languages"]:
        dist = "、".join(f"{lang} {cnt}" for lang, cnt in result["languages"].items())
        out.append(f"- 语言分布：{dist}")
    out.append("")

    god_files = result["god_files"]
    out.append(f"## 上帝文件（{len(god_files)} 个）——建议拆分")
    out.append("")
    if not god_files:
        out.append("没有超过阈值的文件。")
    else:
        out.append("| 文件 | 语言 | 行数 | 函数 | 类 | 超标原因 |")
        out.append("|------|------|------|------|-----|----------|")
        for s in god_files[:30]:
            out.append(
                f"| `{s['rel']}` | {s['language']} | {s['lines']} | "
                f"{s['functions']} | {s['classes']} | {'；'.join(s['reasons'])} |"
            )
        if len(god_files) > 30:
            out.append(f"| … 另有 {len(god_files) - 30} 个 | | | | | |")
        out.append("")
        out.append("**拆分建议**：按职责边界拆成多个文件（UI / 业务逻辑 / 数据访问分层），"
                   "每文件单一职责；拆分后单文件函数数应降到 "
                   f"{GOD_FILE_FUNCS} 以内。")
        out.append("")

    all_hot = result.get("hot_functions_all", [])
    out.append(f"## 上帝函数（复杂度 >{GOD_FUNC_COMPLEXITY}，共 {len(all_hot)} 个）")
    out.append("")
    if not all_hot:
        out.append("上帝文件里没有超过复杂度阈值的函数。")
    else:
        out.append("| 文件 | 函数 | 行号 | 复杂度 |")
        out.append("|------|------|------|--------|")
        for item in all_hot[:30]:
            out.append(f"| `{item['rel']}` | {item['name']} | {item['line']} | {item['complexity']} |")
        if len(all_hot) > 30:
            out.append(f"| … 另有 {len(all_hot) - 30} 个 | | | | |")
        out.append("")
        out.append("**建议**：复杂度高的函数按分支拆分（提取子函数），或用策略模式/多态简化分支。")
        out.append("")

    return "\n".join(out)


def write_structure_report(project_path: str | Path, output: str | Path | None = None) -> Path:
    """扫描并落盘结构报告。返回报告路径。"""
    result = scan_structure(project_path)
    target = Path(output) if output else Path(project_path) / ".trinitycode" / "structure_report.md"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(render_structure_report(result), encoding="utf-8")
    return target
