# -*- coding: utf-8 -*-
"""覆盖率基线（初始化跑一次套件）——"审计前后指标改变"的参照点。

用户旅程洞察：每次审计后总想看到指标的改变——覆盖率 +X%、待审 -N。
初始化（一次性）跑常规套件出覆盖率基线落盘；audit 完成后重跑出
新值 → delta 显示。后面都是增量对比，不重复全量花销。

注意：跑的是项目自己的常规套件（tests/test_*.py，不是审计产物）——
真实测试的真实覆盖率。
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

_SUITE_TIMEOUT = 300  # 秒——常规套件 246 项实测 30-60s，300s 余量足


def run_suite_coverage(project_path: str | Path) -> dict:
    """跑项目全部测试（常规套件 test_*.py + 审计产物 *_test.py）→ 覆盖率快照。

    产物测试是审计的交付物——覆盖率测量必须包含它们，否则审计贡献
    不可见（实测：只跑常规套件 40.7%，含产物 44.8%——差 4pp）。
    收集容错：单个文件收集失败（依赖缺失等）不毁掉整次测量。

    pytest --cov 全项目（src/ 布局）——json 报告解析 totals。
    套件跑不起来（缺依赖等）→ 如实返回 error，不装 0 假装。
    """
    root = Path(project_path)
    tests_dir = root / "tests"
    if not tests_dir.is_dir():
        return {"total_pct": None, "error": "项目没有 tests/ 目录"}

    cov_json = root / ".trinitycode" / "coverage_suite.json"
    cov_json.parent.mkdir(parents=True, exist_ok=True)
    # 全部测试：常规套件（test_*.py）+ 审计产物（*_test.py）——
    # 两者都是真实测试，覆盖率应反映审计贡献
    test_files = sorted(
        str(p) for p in tests_dir.glob("test_*.py")
    ) + sorted(
        str(p) for p in tests_dir.glob("*_test.py")
    )
    if not test_files:
        return {"total_pct": None, "error": "测试为空（没有 test_*.py / *_test.py）"}
    cmd = [
        sys.executable, "-m", "pytest", *test_files,
        "--cov=src/trinitycode",
        f"--cov-report=json:{cov_json}",
        "--continue-on-collection-errors",  # 单文件收集失败不毁整次测量
        "-q", "--no-header",
    ]

    try:
        proc = subprocess.run(
            cmd, capture_output=True, text=True,
            timeout=_SUITE_TIMEOUT, cwd=str(root),
        )
    except subprocess.TimeoutExpired:
        return {"total_pct": None, "error": f"套件超时（>{_SUITE_TIMEOUT}s）"}
    except OSError as e:
        return {"total_pct": None, "error": f"套件执行失败: {e}"}

    if not cov_json.exists():
        return {"total_pct": None,
                "error": "覆盖率报告未生成（pytest-cov 未装？）: "
                         + (proc.stderr or proc.stdout or "")[-200:]}

    try:
        data = json.loads(cov_json.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        return {"total_pct": None, "error": f"覆盖率报告解析失败: {e}"}

    total = data.get("totals", {})
    pct = total.get("percent_covered")
    try:
        pct = round(float(pct), 2) if pct is not None else None
    except (TypeError, ValueError):
        pct = None

    # 有测试的文件数（覆盖率报告里 measured 的源文件）
    files_measured = len(data.get("files", {}) or {})
    return {
        "total_pct": pct,
        "files_measured": files_measured,
        "tests_total": _count_collected(proc.stdout),
        "error": None,
    }


def _count_collected(stdout: str) -> int:
    """套件收集到的测试数（"N tests collected" 行）。"""
    m = re.search(r"(\d+) tests? collected", stdout or "")
    return int(m.group(1)) if m else 0


def format_coverage_delta(before: dict | None, after: dict | None) -> str:
    """覆盖率 delta——审计前后指标改变（用户核心反馈诉求）。

    before/after：run_suite_coverage 的快照（None=未测过）。
    """
    if before is None or after is None:
        return ""
    if before.get("error") or after.get("error"):
        return f"覆盖率不可用（{after.get('error') or before.get('error')}）"
    b, a = before.get("total_pct"), after.get("total_pct")
    if b is None or a is None:
        return ""
    delta = round(a - b, 2)
    sign = "+" if delta > 0 else ("" if delta == 0 else "")
    return (
        f"覆盖率 {b:.1f}% → {a:.1f}%（{sign}{delta:.1f}%）"
        f"——审计让 {after.get('files_measured', 0)} 个文件被测"
    )
