"""审计运行器——TUI 和 CLI 共用的后端。

扫描项目 + 跑审计 + 生成测试 + 修 bug。
TUI 和 CLI 都调这个模块，不重复逻辑。
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import sys
import time
from pathlib import Path
from typing import Any, Callable

from trinitycode.core.trinity.audit_flow.dispatch import (
    audit_one,
    choose_strategy,
    pick_execution_tier,
)
from trinitycode.core.trinity.audit_flow.engine import parse_segments
from trinitycode.core.trinity.test_dispatcher import scan_file

logger = logging.getLogger(__name__)


def _rel_path(info: Any, project_path: Path) -> str:
    """获取文件相对于项目根的路径（用于 checkpoint 唯一标识）。"""
    try:
        return str(Path(info.path).relative_to(project_path))
    except (ValueError, TypeError):
        return info.path.split("\\")[-1] if hasattr(info, "path") else str(info)

# 后台运行时 stdout 行缓冲，避免日志丢失
try:
    sys.stdout.reconfigure(line_buffering=True)
except Exception:
    pass

# 支持的代码文件后缀
_CODE_EXTENSIONS = {".py", ".js", ".ts", ".rs", ".go", ".java", ".zig", ".rb", ".cs"}
# 忽略的目录
_IGNORED_DIRS = {"__pycache__", ".git", "node_modules", ".trinitycode", "venv", ".venv", "env", "test_target", ".temp", "archived"}
# 并发数（避免 API 限流）
_MAX_CONCURRENCY = 3
# 单文件审计超时（秒）
_FILE_TIMEOUT = 600


def scan_project(project_path: Path) -> dict[str, Any]:
    """扫描项目，生成静态概况。"""
    total_files = 0
    total_functions = 0
    total_classes = 0
    languages: dict[str, int] = {}
    key_files: list[dict[str, Any]] = []

    for p in project_path.rglob("*"):
        if not p.is_file():
            continue
        if any(part in p.parts for part in _IGNORED_DIRS):
            continue
        if p.suffix not in _CODE_EXTENSIONS:
            continue
        info = scan_file(str(p))
        if not info:
            continue
        total_files += 1
        total_functions += len(info.functions)
        total_classes += len(info.classes)
        languages[info.language] = languages.get(info.language, 0) + 1
        if info.max_complexity > 5:
            key_files.append({
                "name": str(p.name),
                "functions": len(info.functions),
                "complexity": info.max_complexity,
            })

    key_files.sort(key=lambda x: x["complexity"], reverse=True)

    return {
        "total_files": total_files,
        "total_functions": total_functions,
        "total_classes": total_classes,
        "languages": languages,
        "key_files": key_files,
    }


def _persist_checkpoint(
    project_path: Path,
    results: list[dict[str, Any]],
) -> None:
    """每审计完一个文件就落盘——崩溃不丢结果。

    写入 .trinitycode/audit_checkpoint.json（原子写入——先写临时文件再替换）
    """
    config_dir = project_path / ".trinitycode"
    config_dir.mkdir(exist_ok=True)
    checkpoint_path = config_dir / "audit_checkpoint.json"
    try:
        # P2#41: 原子写入——先写临时文件再 os.replace，崩溃时不截断
        tmp_path = checkpoint_path.with_suffix(".json.tmp")
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(results, f, ensure_ascii=False, indent=2)
        os.replace(str(tmp_path), str(checkpoint_path))
    except Exception as e:
        logger.warning("checkpoint 写入失败: %s", e)


def _persist_test_file(test_code: str, project_path: Path, file_name: str) -> None:
    """测试文件立即落盘——不等全部完成。"""
    tests_dir = project_path / "tests"
    tests_dir.mkdir(exist_ok=True)
    test_path = tests_dir / file_name
    try:
        test_path.write_text(test_code, encoding="utf-8")
    except Exception as e:
        logger.warning("测试文件写入失败 %s: %s", file_name, e)


def _recover_done_objects(test_file: str) -> list[str]:
    """从增量落盘的测试文件恢复已完成对象名——超时/崩溃后 resume 跳过。

    段解析复用 engine.parse_segments（段标记正则单一来源，不各写一份）。
    """
    try:
        content = Path(test_file).read_text(encoding="utf-8")
    except Exception:
        return []
    if not content.strip():
        return []
    try:
        return [k for k in parse_segments(content) if k != "__unmarked__"]
    except Exception:
        return []


async def run_audit(
    project_path: Path,
    api_key: str = "",
    api_url: str = "",
    model: str = "",
    depth: str = "quick",
    on_progress: Callable[[dict[str, Any]], None] | None = None,
    resume: bool = False,
    file_timeout: int = 600,
    max_tokens: int = 16000,
    thinking_budget: int | None = 8000,
    intensity: str | None = None,
) -> list[dict[str, Any]]:
    """跑审计，生成测试，修 bug。

    Args:
        project_path: 项目路径
        api_key: API Key
        api_url: 接口地址
        model: 模型名
        depth: quick / full
        on_progress: 进度回调（每个文件审计完调一次）
        resume: 是否从 checkpoint 恢复（跳过已审计的文件）
        file_timeout: 单文件审计超时（秒），超时跳过继续

    Returns:
        审计结果列表 [{file, passed, failed, coverage, error}]
    """
    llm_adapter = None

    if api_key and api_url:
        from trinitycode.infrastructure.llm.curl_adapter import CurlLLMAdapter
        # model 优先级：参数 > 环境变量 > config.json > 空（不硬编码默认模型）
        if not model:
            model = (
                os.environ.get("TRINITYCODE_MODEL")
                or ""
            )
        if not model:
            cfg = load_config(project_path)
            if cfg:
                model = cfg.get("model", "")
        llm_adapter = CurlLLMAdapter(
            key=api_key,
            model=model,
            url=api_url,
            thinking_budget=thinking_budget,
        )

    # 排除的目录/文件模式——vendored、生成代码、配置文件
    _EXCLUDED_PARTS = {
        "vendor", "vendored", "third_party", "node_modules",
        "migrations", "generated", "__pycache__",
        "build", "dist", ".git", ".trinitycode", ".temp",
    }
    _EXCLUDED_FILES = {"conftest.py", "setup.py", "setup.cfg", "tox.ini"}

    # 扫描代码文件——排除测试文件、vendored、生成代码、配置文件
    code_files = []
    for p in project_path.rglob("*"):
        if not p.is_file():
            continue
        if any(part in p.parts for part in _IGNORED_DIRS):
            continue
        # P1#19: 排除 vendored/生成代码目录
        if any(part in p.parts for part in _EXCLUDED_PARTS):
            continue
        if p.suffix not in (".py", ".js", ".ts", ".rs", ".go", ".java", ".zig"):
            continue
        # 排除测试文件——test_ 前缀或 tests/ 目录下的文件
        if p.stem.startswith("test_"):
            continue
        if "tests" in p.parts or "test" in p.parts:
            continue
        # 排除本工具自己生成的多语言测试产物（Go/Zig/Java 的测试落在源码目录，
        # 不排除的话下一轮审计会把它们当源码再审计，递归生成"测试的测试"）
        if p.name.endswith(("_audit_test.go", "_audit_test.zig", "AuditTest.java",
                            ".test.js", ".test.ts")):
            continue
        # P1#23: 排除 conftest.py / setup.py 等配置文件
        if p.name in _EXCLUDED_FILES:
            continue
        info = scan_file(str(p))
        if info and choose_strategy(info) != "skip":
            code_files.append(info)

    # 检测循环导入——标记 is_circular 字段，classify 会返回 "circular" 策略
    python_files = [f for f in code_files if f.language == "python"]
    if python_files:
        try:
            from trinitycode.core.trinity.test_dispatcher import detect_circular_imports
            circular_paths = detect_circular_imports(str(project_path), python_files)
            for f in code_files:
                if f.path in circular_paths:
                    f.is_circular = True
        except Exception:
            pass  # 循环检测失败不阻塞审计

    code_files.sort(key=lambda x: x.max_complexity, reverse=True)
    if depth == "quick":
        code_files = code_files[:10]

    # 初始化 results——resume 时从 checkpoint 恢复，不覆盖旧结果
    results: list[dict[str, Any]] = []

    # 从 checkpoint 恢复（用 rel_path 匹配，避免同名文件误判）
    # 对象级续跑：有 error 的文件不跳过整个文件——加载已审对象集合，resume 时跳过已完成对象
    resume_done_objects: dict[str, set[str]] = {}  # rel_path → 已审完对象名集合
    if resume:
        checkpoint_path = project_path / ".trinitycode" / "audit_checkpoint.json"
        if checkpoint_path.exists():
            try:
                with open(checkpoint_path, "r", encoding="utf-8") as f:
                    results = json.load(f)
                done_paths = {
                    r.get("rel_path", r.get("file", ""))
                    for r in results
                    if not r.get("error")  # 无 error 的文件已完整审计
                }
                # 有 error 的文件——加载 done_objects，对象级续跑（不重审已完成对象）
                for r in results:
                    if r.get("error"):
                        rp = r.get("rel_path", r.get("file", ""))
                        done_objs = r.get("done_objects", [])
                        if done_objs:
                            resume_done_objects[rp] = set(done_objs)
                code_files = [f for f in code_files if _rel_path(f, project_path) not in done_paths]
                logger.info("从 checkpoint 恢复: 已完成 %d 文件，对象级续跑 %d 文件",
                            len(done_paths), len(resume_done_objects))
            except Exception:
                results = []

    # 并发审计（控制并发数避免 API 限流）
    semaphore = asyncio.Semaphore(_MAX_CONCURRENCY)
    # checkpoint 写入锁——防止并发写入竞争
    checkpoint_lock = asyncio.Lock()

    async def _audit_one(info: Any, index: int, total: int) -> dict[str, Any]:
        """审计单个文件，带超时和进度日志。"""
        strategy = choose_strategy(info)
        file_name = info.path.split("\\")[-1]
        # 存相对路径用于 checkpoint 唯一标识（避免同名文件冲突）
        try:
            rel_path = str(Path(info.path).relative_to(project_path))
        except ValueError:
            rel_path = file_name
        logger.info("[%d/%d] 审计 %s (strategy=%s)", index + 1, total, rel_path, strategy)

        # 测试文件路径——超时/异常时从增量落盘恢复已完成对象
        test_abs = str(Path(info.path).parent / f"{Path(info.path).stem}_test.py")

        try:
            # token 归因快照（按文件前后差）——adapter 无 get_usage 时跳过归因
            usage_before = (
                llm_adapter.get_usage() if llm_adapter is not None
                and hasattr(llm_adapter, "get_usage") else None
            )
            # timeout 按工作量放大——它是整文件预算（所有对象 × 多批 × 执行轮次），
            # 不是单次调用。实测教训：WorkflowView（17 方法）下限 1800-3000s、langs.py（15 对象）
            # 900s 超时——每 3 个对象 1 倍预算（//5 阈值太粗）。
            # 2026-12-20 全量 run 再修正：units/rules.py、units/execute.py 函数少但密集，
            # 600s 超时（多轮审计实际 60+ 分钟）；engine.py（mega）同样不够——
            # 对象数公式覆盖不了"函数少、体量大、多轮研磨"的文件。
            # 多轮档（standard/deep/coverage）保底 3600s；quick 单轮不保底（测试用 1s
            # 超时验证记录逻辑），上限 5400s。档位判定与 audit_one 共用 pick_execution_tier。
            obj_count = len(info.functions) + sum(
                len(c.get("methods", [])) for c in info.classes
            )
            base_timeout = file_timeout * max(1, (obj_count + 2) // 3)
            # 超时按审计实际跑的档位（intensity floor 后的——多轮档要长超时；
            # intensity=None 时纯复杂度档位）
            tier = pick_execution_tier(info, intensity)
            if tier != "quick":
                base_timeout = max(base_timeout, 3600)
            effective_timeout = min(base_timeout, 5400)
            if effective_timeout > file_timeout:
                logger.info("%s: %d 个审计对象 → timeout %ds（按工作量放大）",
                            rel_path, obj_count, effective_timeout)
            report = await asyncio.wait_for(
                audit_one(info, llm_adapter, max_tokens=max_tokens,
                         cycle_members=None, intensity=intensity,
                         done_objects=resume_done_objects.get(rel_path)),
                timeout=effective_timeout,
            )
            if hasattr(report, "tests_passed"):
                result = {
                    "file": file_name,
                    "rel_path": rel_path,
                    "strategy": getattr(report, "strategy", ""),
                    "passed": report.tests_passed,
                    "failed": report.tests_failed,
                    "coverage": report.coverage,
                    "error": report.error,
                    "bug_analysis": list(getattr(report, "bug_analysis", []) or []),
                    "done_objects": list(getattr(report, "done_objects", []) or []),
                }
            else:
                result = {
                    "file": file_name,
                    "rel_path": rel_path,
                    "passed": report.get("tests_passed", 0) if isinstance(report, dict) else 0,
                    "failed": report.get("tests_failed", 0) if isinstance(report, dict) else 0,
                    "coverage": report.get("coverage", 0) if isinstance(report, dict) else 0,
                    "error": report.get("error", "") if isinstance(report, dict) else str(report),
                    "done_objects": report.get("done_objects", []) if isinstance(report, dict) else [],
                }
        except asyncio.TimeoutError:
            # 超时——从增量落盘的测试文件恢复已完成对象（resume 时跳过）
            recovered = _recover_done_objects(test_abs)
            result = {
                "file": file_name,
                "rel_path": rel_path,
                "passed": 0,
                "failed": 0,
                "coverage": 0,
                "error": f"审计超时（{effective_timeout}s），跳过",
                "done_objects": recovered,
            }
            logger.warning("%s 审计超时（%ds），跳过（已落盘 %d 对象）",
                          rel_path, effective_timeout, len(recovered))
        except Exception as e:
            recovered = _recover_done_objects(test_abs)
            result = {
                "file": file_name,
                "rel_path": rel_path,
                "passed": 0,
                "failed": 0,
                "coverage": 0,
                "error": str(e)[:100],
                "done_objects": recovered,
            }
            logger.error("%s 审计异常: %s", rel_path, e)

        # token 归因（按文件前后快照差）——超时/异常文件也消耗了 token，如实记
        if usage_before is not None and llm_adapter is not None:
            usage_after = llm_adapter.get_usage()
            result["tokens"] = {
                k: usage_after.get(k, 0) - usage_before.get(k, 0)
                for k in ("prompt_tokens", "completion_tokens", "reasoning_tokens", "calls")
            }
        return result

    async def _audit_with_semaphore(info: Any, index: int, total: int) -> dict[str, Any]:
        async with semaphore:
            result = await _audit_one(info, index, total)
            # 每个文件审计完立即落盘（加锁防并发竞争）
            results.append(result)
            async with checkpoint_lock:
                _persist_checkpoint(project_path, results)
            if on_progress:
                on_progress(result)
            return result

    # 用 asyncio.gather 并发执行所有文件审计
    tasks = [
        _audit_with_semaphore(info, i, len(code_files))
        for i, info in enumerate(code_files)
    ]
    await asyncio.gather(*tasks)

    # 最终落盘
    _persist_checkpoint(project_path, results)

    # 汇总输出
    logger.info(
        "审计完成: %d 文件, %d 通过, %d 失败",
        len(results),
        sum(r.get("passed", 0) for r in results),
        sum(r.get("failed", 0) for r in results),
    )

    return results


def build_summary(results: list[dict[str, Any]]) -> dict[str, Any]:
    """从审计结果生成汇总。

    Returns:
        {
            total_files: 审计文件数
            passed: 测试通过总数
            failed: 测试失败总数（= 发现 bug 数）
            bugs_found: 发现 bug 数（= failed）
            test_files: 有测试产出的文件数
            avg_coverage: 平均覆盖率
        }
    """
    total_files = len(results)
    passed = sum(r.get("passed", 0) for r in results)
    failed = sum(r.get("failed", 0) for r in results)
    test_files = sum(1 for r in results if r.get("passed", 0) > 0 or r.get("failed", 0) > 0)
    avg_coverage = sum(r.get("coverage", 0) for r in results) / len(results) if results else 0
    # token 总量（2026-12-20）——额度消耗可见性；reasoning 占比验证"推理吃额度"猜想
    token_total = sum(
        r.get("tokens", {}).get("prompt_tokens", 0) + r.get("tokens", {}).get("completion_tokens", 0)
        for r in results
    ) if results else 0
    token_reasoning = sum(r.get("tokens", {}).get("reasoning_tokens", 0)
                          for r in results) if results else 0
    token_calls = sum(r.get("tokens", {}).get("calls", 0) for r in results) if results else 0
    return {
        "total_files": total_files,
        "passed": passed,
        "failed": failed,
        "bugs_found": failed,
        "test_files": test_files,
        "avg_coverage": avg_coverage,
        "tokens": {
            "total": token_total,
            "reasoning": token_reasoning,
            "calls": token_calls,
            "reasoning_share": (token_reasoning / token_total) if token_total else 0.0,
        },
    }


def get_pending_decisions(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """获取需要用户决定的 bug（审计产出的失败测试文件清单）。"""
    pending = []
    for r in results:
        if r.get("failed", 0) > 0 and r.get("error"):
            pending.append({
                "file": r["file"],
                "description": r["error"][:100],
            })
    return pending


def persist_decision(project_path: Path, file_path: str) -> None:
    """把一条「用户已决策」写进决策日志（.trinitycode/decisions.json）。

    工具不自动改被审计的源码——修复由人完成，失败的测试会一直红着直到修好。
    这里只记录决策事实，供后续回顾「哪些发现已被人工处理」。
    """
    decisions_path = Path(project_path) / ".trinitycode" / "decisions.json"
    decisions: list[dict[str, Any]] = []
    if decisions_path.exists():
        try:
            decisions = json.loads(decisions_path.read_text(encoding="utf-8"))
        except Exception:
            decisions = []
    decisions.append({
        "file": file_path,
        "decided_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
    })
    tmp = decisions_path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(decisions, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(decisions_path)


def save_config(project_path: Path, api_key: str, api_url: str, model: str) -> None:
    """持久化配置到 .trinitycode/config.json。"""
    config_dir = project_path / ".trinitycode"
    config_dir.mkdir(exist_ok=True)
    config = {
        "api_key": api_key,
        "api_url": api_url,
        "model": model,
    }
    with open(config_dir / "config.json", "w", encoding="utf-8") as f:
        json.dump(config, f, ensure_ascii=False, indent=2)


def load_config(project_path: Path) -> dict[str, Any] | None:
    """读取配置。"""
    config_path = project_path / ".trinitycode" / "config.json"
    if not config_path.exists():
        return None
    try:
        with open(config_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return None  # 顶层非 dict（list/str）不是有效配置
        return data
    except Exception:
        return None
