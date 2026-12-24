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

_SUITE_TIMEOUT = 900  # 秒——全项目套件实测 7-8 分钟（922 项），900s 留余量


def _run_pytest_coverage(
    root: Path,
    test_files: list[str],
    cov_json: Path,
) -> tuple[dict | None, str]:
    """pytest --cov 执行核心——full/scoped 共用（只差测试文件集合）。

    Returns:
        (覆盖率结果 dict, stdout)——stdout 供测试计数；失败返回 (None, 错误)
    """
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
        return ({"total_pct": None, "error": f"套件超时（>{_SUITE_TIMEOUT}s）"}, "")
    except OSError as e:
        return ({"total_pct": None, "error": f"套件执行失败: {e}"}, "")

    if not cov_json.exists():
        return (
            {"total_pct": None,
             "error": "覆盖率报告未生成（pytest-cov 未装？）: "
                      + (proc.stdout or proc.stderr or "")[-200:]},
            proc.stdout or "",
        )

    try:
        data = json.loads(cov_json.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        return ({"total_pct": None, "error": f"覆盖率报告解析失败: {e}"}, "")

    total = data.get("totals", {})
    pct = total.get("percent_covered")
    try:
        pct = round(float(pct), 2) if pct is not None else None
    except (TypeError, ValueError):
        pct = None

    # 有测试的文件数（覆盖率报告里 measured 的源文件）
    files_measured = len(data.get("files", {}) or {})
    return (
        {
            "total_pct": pct,
            "files_measured": files_measured,
            "tests_total": _count_collected(proc.stdout),
            "error": None,
        },
        proc.stdout or "",
    )


def run_suite_coverage(project_path: str | Path) -> dict:
    """full 策略——跑项目全部测试（常规套件 test_*.py + 审计产物 *_test.py）。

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
    # 两者都是真实测试，覆盖率应反映审计贡献。set 去重——两个 glob
    # 重叠的文件（test_test.py 同时匹配两个模式）只收集一次（审计红测试：
    # 重复收集虚增测量）
    test_files = sorted(
        set(str(p) for p in tests_dir.glob("test_*.py"))
        | set(str(p) for p in tests_dir.glob("*_test.py"))
    )
    if not test_files:
        return {"total_pct": None, "error": "测试为空（没有 test_*.py / *_test.py）"}

    result, _ = _run_pytest_coverage(root, test_files, cov_json)
    return result


def run_scoped_coverage(
    project_path: str | Path,
    audited_files: list[str],
) -> dict:
    """scoped 策略——只跑「被审文件的产物 + 相关套件测试」→ 覆盖率。

    scoped 审计（--file/--function 点名）后的 delta：被审文件的覆盖变化
    来自它的产物测试（审计增量）+ 套件里测它的测试（既有覆盖）。不需要
    其他几百个文件——快一个数量级。

    精度边界：套件侧靠 import 分析（跨文件组合测试会部分漏）——scoped
    测的是「被审文件的近似覆盖」，对 delta 用途够准；项目级总覆盖率
    必须 full。
    """
    root = Path(project_path)
    if not audited_files:
        return {"total_pct": None, "error": "scoped 审计没有文件"}
    from trinitycode.core.trinity.test_run_strategies import select_tests_for_scope

    try:
        tests = select_tests_for_scope(root, audited_files)
    except Exception as e:  # noqa: BLE001——选择器异常如实返回 error（不崩）
        return {"total_pct": None, "error": f"scoped 测试选择失败: {e}"}
    if not tests:
        return {"total_pct": None, "error": "scoped 范围没有可跑的测试"}

    # coverage JSON 写到项目外（系统临时区）——不污染被审项目目录
    # （审计契约：工具的中间产物不留宿主项目）
    import tempfile

    cov_json = Path(tempfile.gettempdir()) / "trinitycode_coverage_scoped.json"
    try:
        result, details = _run_pytest_coverage(root, [str(p) for p in tests], cov_json)
    except Exception as e:  # noqa: BLE001——pytest 执行异常如实返回 error
        return {"total_pct": None, "error": f"scoped 覆盖率测量失败: {e}"}
    if result is None:
        # _run_pytest_coverage 失败（None）——如实返回 error，不崩
        # （strategy 标上——测试契约：失败结果也带策略标记）
        return {"total_pct": None, "error": "scoped 覆盖率测量失败", "strategy": "scoped"}
    # per-file 覆盖并入 result（delta 归因用——第二个返回值不丢弃；
    # 平铺进 result——测试契约："src/file1.py" in result）
    if isinstance(details, dict):
        result.update(details)
    result["strategy"] = "scoped"
    return result


def _count_collected(stdout: str) -> int:
    """套件收集到的测试数（"N tests collected"——大小写不敏感、空白容错、
    多行求和——pytest 输出格式随版本/locale 变化，防多行漏计）。"""
    return sum(
        int(m.group(1))
        for m in re.finditer(r"(?i)(\d+)\s+tests?\s+collected", stdout or "")
    )


def format_coverage_delta(before: dict | None, after: dict | None) -> str:
    """覆盖率 delta——审计前后指标改变（用户核心反馈诉求）。

    before/after：run_suite_coverage 的快照（None=未测过）。
    非 dict 输入（list/str 等）优雅返回 ""——不崩（审计契约）。
    """
    if not isinstance(before, dict) or not isinstance(after, dict):
        return ""
    if before.get("error") or after.get("error"):
        return f"覆盖率不可用（{after.get('error') or before.get('error')}）"
    try:
        b, a = before.get("total_pct"), after.get("total_pct")
        if b is None or a is None:
            return ""
        delta = round(a - b, 2)  # 非数字 total_pct——TypeError 如实捕获
    except (AttributeError, TypeError):
        return ""  # 非数字 total_pct——优雅返回
    delta = round(a - b, 2)
    sign = "+" if delta > 0 else ("" if delta == 0 else "")
    return (
        f"覆盖率 {b:.1f}% → {a:.1f}%（{sign}{delta:.1f}%）"
        f"——审计让 {after.get('files_measured') or 0} 个文件被测"
    )
