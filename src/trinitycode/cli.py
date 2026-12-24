"""Command-line interface for TrinityCode v3.2.0."""

import asyncio
import os
import sys
from pathlib import Path

import click

from trinitycode.config import Settings, get_settings
from trinitycode.config.presets import PresetManager, get_preset_info
from trinitycode.config.simple_wizard import SimpleConfigWizard
from trinitycode.config.smart_detector import SmartDetector
from trinitycode.config.wizard import ConfigWizard
from trinitycode.core import TrinityCodeError

# 后台运行时 stdout 行缓冲，避免日志丢失
try:
    sys.stdout.reconfigure(line_buffering=True)
except Exception:
    pass


@click.group(invoke_without_command=True)
@click.version_option(version="3.2.0")
@click.pass_context
def main(ctx: click.Context) -> None:
    """TrinityCode v3.2 - AI-enhanced automated test generation tool.

    无参数启动 TUI 交互界面，或使用子命令执行具体操作。
    """
    # 在主入口加载 .env，避免模块导入时的副作用
    from dotenv import load_dotenv
    load_dotenv()

    if ctx.invoked_subcommand is None:
        # 无子命令，启动 TUI
        from trinitycode.tui import run_tui
        run_tui()
@main.command()
@click.option("--advanced", is_flag=True, help="Use advanced configuration wizard")
@click.argument("project_path", required=False, type=click.Path(exists=True, path_type=Path))
def init(advanced: bool, project_path: Path | None) -> None:
    """Initialize TrinityCode configuration with interactive wizard.

    By default, uses simplified 3-step wizard for quick setup.
    Use --advanced for detailed configuration options.

    可选 PROJECT_PATH：初始化后看项目的测试套件——套件就是「已审」基线
    （用户北极星指标是套件覆盖率）：无套件 → 告知 audit 从零生成；
    有套件 → 落覆盖率基线，audit 聚焦未覆盖文件。
    """
    if advanced:
        wizard = ConfigWizard()
        wizard.run()
    else:
        wizard = SimpleConfigWizard()
        wizard.run()

    # 初始化后看项目测试套件——套件视作「已审」基线（覆盖率目标）
    if project_path is not None:
        from trinitycode.core.trinity.inventory import refresh as refresh_inventory

        inv = refresh_inventory(project_path)
        existing = inv.get("inventory", {}).get("existing_tests") or {}
        if not existing:
            click.echo("\n未检测到测试套件——audit 将从零生成测试（产物落在项目 tests/）")
        else:
            cov = _ensure_coverage_baseline(project_path, inv).get("inventory", {}).get("coverage") or {}
            if cov.get("total_pct") is not None:
                click.echo(
                    f"\n套件基线: {cov['total_pct']:.1f}%"
                    f"（{cov.get('files_measured', 0)} 文件被测）——视作已审，"
                    f"audit 聚焦未覆盖文件"
                )
            else:
                click.echo(f"\n检测到测试套件（{len(existing)} 个文件有测试）——audit 将聚焦未覆盖文件")


@main.command()
@click.option("--advanced", is_flag=True, help="Use advanced configuration wizard")
def config(advanced: bool) -> None:
    """Run configuration wizard to set up TrinityCode.

    By default, uses simplified 3-step wizard for quick setup.
    Use --advanced for detailed configuration options.
    """
    if advanced:
        wizard = ConfigWizard()
        wizard.run()
    else:
        wizard = SimpleConfigWizard()
        wizard.run()


@main.command()
@click.argument("source_paths", nargs=-1, type=click.Path(exists=True, path_type=Path))
def detect(source_paths: tuple[Path, ...]) -> None:
    """Detect environment and show recommendations.

    SOURCE_PATHS: One or more paths to Python files or directories

    Examples:
      trinitycode detect src/trinitycode/domain/rules.py
      trinitycode detect src/
    """
    if not source_paths:
        click.echo("Error: No source paths provided")
        click.echo("\nUsage: trinitycode detect SOURCE_PATHS")
        click.echo("\nExamples:")
        click.echo("  trinitycode detect src/trinitycode/domain/rules.py")
        click.echo("  trinitycode detect src/")
        raise click.Abort()

    detector = SmartDetector()
    report = detector.get_recommendation_report(list(source_paths))
    click.echo(report)


@main.command()
def presets() -> None:
    """List all available presets."""
    preset_manager = PresetManager()
    preset_names = preset_manager.get_preset_names()

    click.echo("\n" + "=" * 60)
    click.echo("Available Presets")
    click.echo("=" * 60)

    for preset_name in preset_names:
        preset_info = get_preset_info(preset_name)
        if preset_info:
            click.echo(f"\n{preset_name}:")
            click.echo(f"  {preset_info['name']}")
            click.echo(f"  {preset_info['description']}")

    click.echo("\n" + "=" * 60)
    click.echo("\n用法：")
    click.echo("  trinitycode check <project> --preset <preset>")
    click.echo("\n" + "=" * 60 + "\n")


@main.command()
@click.argument("test_file", type=click.Path(exists=True, path_type=Path))
@click.option(
    "--source", "-s", type=click.Path(exists=True, path_type=Path), help="Source file to test"
)
@click.option("--verbose", "-v", is_flag=True, help="Enable verbose output")
def run(test_file: Path, source: Path | None, verbose: bool) -> None:
    """Run tests and generate report.

    TEST_FILE: Path to test file
    """
    click.echo("TrinityCode v3.2")
    click.echo(f"Running tests: {test_file}")

    # Get settings
    settings = get_settings()
    settings.verbose = verbose

    # Run async
    try:
        asyncio.run(_run_run(test_file, source, settings))
    except TrinityCodeError as e:
        click.echo(f"\nError: {e.message}", err=True)
        if e.details:
            click.echo(f"Details: {e.details}", err=True)
        sys.exit(1)
    except KeyboardInterrupt:
        click.echo("\n\nTest execution cancelled by user")
        sys.exit(130)
    except FileNotFoundError as e:
        click.echo(f"\nFile not found: {e.filename}", err=True)
        sys.exit(1)
    except PermissionError as e:
        click.echo(f"\nPermission denied: {e.filename}", err=True)
        sys.exit(1)
    except OSError as e:
        click.echo(f"\nFile system error: {e}", err=True)
        sys.exit(1)
    except RuntimeError as e:
        click.echo(f"\nRuntime error: {e}", err=True)
        sys.exit(1)


async def _run_run(test_file: Path, source: Path | None, settings: Settings) -> None:
    """Run an existing test file with pytest and print the summary.

    Args:
        test_file: Test file path
        source: Source file path（加进 PYTHONPATH，保证被测模块可导入）
        settings: Settings
    """
    import subprocess

    cmd = [sys.executable, "-m", "pytest", str(test_file), "-v", "--tb=short"]
    env = os.environ.copy()
    if source is not None:
        env["PYTHONPATH"] = str(source.parent) + os.pathsep + env.get("PYTHONPATH", "")

    result = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=settings.test_timeout)
    output = (result.stdout or "") + "\n" + (result.stderr or "")
    click.echo(output[-4000:] if len(output) > 4000 else output)

    passed = output.count("PASSED")
    failed = output.count("FAILED")
    click.echo(f"{'=' * 60}")
    click.echo(f"Passed: {passed}  Failed: {failed}  (exit code {result.returncode})")
    click.echo(f"{'=' * 60}")
    if result.returncode != 0:
        sys.exit(result.returncode)


@main.command()
@click.argument("project_path", type=click.Path(exists=True, path_type=Path))
@click.option("--depth", "-d", type=click.Choice(["quick", "full"]), default="quick", help="检查深度: quick(关键文件) / full(所有文件)")
@click.option("--no-fix", is_flag=True, help="只查不修，看报告再决定")
@click.option("--api-key", "-k", type=str, help="API Key")
@click.option("--api-url", type=str, help="接口地址（OpenAI 兼容格式）")
@click.option("--model", type=str, help="模型名")
@click.option("--json", "output_json", is_flag=True, help="输出 JSON（agent 用）")
@click.option("--timeout", "-t", "file_timeout", type=int, default=600, help="单文件审计超时（秒），超时跳过继续")
@click.option("--max-tokens", type=int, default=16000, help="LLM 最大 token 数（推理模型思考+代码，16000 起步）")
@click.option("--thinking-budget", type=int, default=8000, help="推理预算（审计要推理——保留思考但限长度；0=不限制/关思考）")
@click.option("--intensity", type=click.Choice(["quick", "standard", "deep", "coverage"]), default="standard", help="审计强度：quick 快扫 / standard 标准 / deep 穷尽 / coverage 覆盖率优先（超大函数分块逐块审）")
@click.option("--resume", is_flag=True, help="从 checkpoint 恢复（跳过已审计的文件）")
def check(project_path: Path, depth: str, no_fix: bool, api_key: str, api_url: str, model: str, output_json: bool, file_timeout: int, max_tokens: int, thinking_budget: int, intensity: str, resume: bool) -> None:
    """审计代码：找 bug + 写暴露 bug 的测试 + 修 bug。

    用法：trinitycode check <project_path> [--depth quick|full] [--no-fix]

    产出：tests/ 目录（持久化测试套件）+ 报告（覆盖率 + bug 清单 + 修复状态）
    """
    import asyncio
    import json as _json

    from trinitycode.core.trinity.audit_runner import (
        scan_project as _scan_project,
        run_audit as _run_audit,
        build_summary as _build_summary,
    )

    # 加载 .env（check 命令也需要）
    from dotenv import load_dotenv
    load_dotenv()

    # API key 优先级：--api-key > 环境变量（统一入口见 Settings.api_key）
    if not api_key:
        from trinitycode.config.settings import Settings
        api_key = Settings().api_key
    if not api_key or not api_url:
        click.echo(
            "未提供完整的 API 配置（key/接口地址）——先跑 trinitycode init 配置，"
            "或 export TRINITYCODE_API_KEY / TRINITYCODE_API_URL",
            err=True,
        )
        sys.exit(1)

    # 扫描项目概况（展示用）
    click.echo(f"扫描项目: {project_path}")
    project_info = _scan_project(project_path)
    click.echo(f"  文件: {project_info['total_files']}  函数: {project_info['total_functions']}  类: {project_info['total_classes']}")

    # 跑审计——调 audit_runner
    def _on_progress(result):
        # 有 error（超时/异常/空响应）一律 ✗——之前超时也显示 ✓，误导
        if result.get("error"):
            icon = "✗"
        else:
            icon = "✓" if result.get("failed", 0) == 0 else "✗"
        click.echo(
            f"  [{len(_results_cache):>3}] "
            f"{icon} {result['file']:<30} "
            f"通过 {result.get('passed', 0):<4} 失败 {result.get('failed', 0):<4}"
        )

    _results_cache: list = []
    _total_files = len(project_info.get("key_files", [])) or 10

    results = asyncio.run(_run_audit(
        project_path=project_path,
        api_key=api_key,
        api_url=api_url,
        model=model,
        depth=depth,
        file_timeout=file_timeout,
        max_tokens=max_tokens,
        thinking_budget=thinking_budget if thinking_budget > 0 else None,
        intensity=intensity,
        resume=resume,
        on_progress=lambda r: _results_cache.append(r) or _on_progress(r),
    ))

    # 汇总——调 audit_runner.build_summary
    summary = _build_summary(results)

    # 落盘审计报告（agent 消费的修复清单）
    try:
        from trinitycode.core.trinity.audit_report import write_audit_report

        report_path = write_audit_report(results, project_path)
        click.echo(f"  审计报告: {report_path}")
    except Exception as e:
        click.echo(f"  ⚠ 审计报告落盘失败: {e}", err=True)

    if output_json:
        output = {
            **summary,
            "results": results,
        }
        click.echo(_json.dumps(output, ensure_ascii=False, indent=2))
    else:
        click.echo(f"\n{'=' * 60}")
        click.echo("审计完成")
        click.echo(f"  审计文件: {summary['total_files']}")
        click.echo(f"  测试通过: {summary['passed']}")
        click.echo(f"  测试失败: {summary['failed']}")
        click.echo(f"  发现 bug: {summary['bugs_found']}")
        click.echo(f"  测试套件: {summary['test_files']} 文件")
        click.echo(f"  覆盖率: {summary['avg_coverage']:.1f}%")
        tk = summary.get("tokens", {})
        if tk.get("calls"):
            click.echo(f"  token: {tk['total']:,}（调用 {tk['calls']} 次"
                       f"，推理 {tk['reasoning']:,}，占 {tk['reasoning_share']:.0%}）")
        click.echo(f"{'=' * 60}")
        for r in results:
            icon = "✓" if r["failed"] == 0 else "✗"
            tk = r.get("tokens", {})
            tok_str = f"token {tk.get('prompt_tokens', 0) + tk.get('completion_tokens', 0):,}" if tk.get("calls") else ""
            click.echo(f"  {icon} {r['file']:<30} 通过 {r['passed']:<4} 失败 {r['failed']:<4} 覆盖率 {r['coverage']:.0f}% {tok_str}")


@main.command()
@click.argument("project_path", type=click.Path(exists=True, path_type=Path), default=".")
@click.option("--file", "file_", type=click.Path(path_type=Path), default=None, help="指定文件（相对项目根或绝对路径）")
@click.option("--function", "function_", type=str, default=None, help="指定函数/类名（配合 --file——单函数快审）")
@click.option("--module", type=click.Path(path_type=Path), default=None, help="指定模块目录（模块批量审）")
@click.option("--diff", "diff_", is_flag=True, help="只审未审 diff 文件（基线对比，不依赖 git；审计消化前持续存在）")
@click.option("--chain", "chain_", is_flag=True, help="链路审查：--function 指定的入口函数 + 其直接下游（注入下游源码到审计上下文）")
@click.option("--dry", "dry_", is_flag=True, help="只解析范围显示将审什么，零 LLM 调用（不烧 token）")
@click.option("--limit", type=int, default=0, help="最多推进 N 个单元（0=不限——推进到清空待审）")
@click.option("--budget", "budget_", type=int, default=0, help="token 预算上限（本轮已花费达到即停止推进；0=不限）")
@click.option("--skip-covered", "skip_covered_", is_flag=True, default=True, help="增量推进时默认跳过套件已覆盖文件（视作套件已审——覆盖率目标）")
@click.option("--audit-covered", "audit_covered_", is_flag=True, help="反向开关：连套件已覆盖文件也审（默认跳过——套件通过≠无 bug，settings.py 30 测试仍被抓出 4 个真 bug）")
@click.option("--api-key", "-k", type=str, help="API Key")
@click.option("--api-url", type=str, help="接口地址（OpenAI 兼容格式）")
@click.option("--model", type=str, help="模型名")
@click.option("--max-tokens", type=int, default=16000, help="LLM 最大 token 数")
@click.option("--thinking-budget", type=int, default=8000, help="推理预算（0=不限制/关思考）")
@click.option("--intensity", type=click.Choice(["quick", "standard", "deep", "coverage"]), default="standard", help="审计强度：quick 快扫 / standard 标准 / deep 穷尽 / coverage 覆盖率优先（超大函数分块逐块审）")
def audit(project_path: Path, file_: Path | None, function_: str | None, module: Path | None,
          diff_: bool, chain_: bool, dry_: bool, limit: int, budget_: int, skip_covered_: bool,
          audit_covered_: bool, api_key: str, api_url: str, model: str,
          max_tokens: int, thinking_budget: int, intensity: str) -> None:
    """范围化审计：diff 快审 / 单函数 / 链路审查 / 指定文件 / 指定模块 / 增量推进（账本驱动）。

    所有形态共用一条管道：范围 → 单元选择（账本对比）→ 执行 → 留存（账本+产物）。

    无选项 = 增量推进：只审账本里没有的 / 源码变了的 / 出错的单元。

    用法：
      trinitycode audit                          # 增量推进：默认跳过套件已覆盖文件（覆盖率目标）
      trinitycode audit --diff                   # 只审未审过的变化/新增（基线对比，不依赖 git）
      trinitycode audit --diff --dry             # 看看 --diff 会审什么，零 token
      trinitycode audit --file src/x.py          # 指定文件
      trinitycode audit --file src/x.py --function run_strategy   # 单函数快审
      trinitycode audit --file src/x.py --function run_strategy --chain   # 链路审查（入口+直接下游）
      trinitycode audit --module src/core        # 模块批量
      trinitycode audit --limit 5                # 只推进 5 个单元（预算节奏控制）
      trinitycode audit --budget 50000          # token 预算上限——达到即停（预算有限）
      trinitycode audit --audit-covered        # 反向：连套件已覆盖文件也审（找 bug 用）
    """
    import asyncio
    import os

    from trinitycode.core.trinity.audit_scope import iter_scope
    from trinitycode.core.trinity.budget import budget_exhausted, format_budget_report
    from trinitycode.core.trinity.ledger import append_record, object_hash, unit_id
    from trinitycode.core.trinity.inventory import refresh as refresh_inventory, clear_diff

    from dotenv import load_dotenv
    load_dotenv()

    # --file 点名文件不存在——明确报错（用户敲错路径不能静默跳过——
    # 静默跳过只留一行日志警告，用户看到的是「没有待审单元」的困惑）
    if file_ is not None:
        resolved = file_ if file_.is_absolute() else project_path / file_
        if not resolved.exists():
            click.echo(f"Error: 文件不存在: {file_}", err=True)
            sys.exit(1)

    # --audit-covered 反向开关：连套件已覆盖文件也审（默认跳过——覆盖率目标）
    skip_covered_ = skip_covered_ and not audit_covered_

    def _read_ledger(pp: Path) -> list[dict]:
        """读账本——返回所有记录（查套件覆盖状态用）。"""
        import json
        from pathlib import Path as _P
        lp = _P(pp) / ".trinitycode" / "ledger.jsonl"
        if not lp.exists():
            return []
        return [json.loads(l) for l in lp.read_text(encoding="utf-8").strip().split("\n") if l.strip()]

    # 基线自动建立/更新（幂等、秒级、零 LLM）——工具记忆的"现状表"
    inv = refresh_inventory(project_path)
    if inv.get("first_time"):
        s = inv["inventory"]["stats"]
        click.echo(f"基线初始化: {s['total_files']} 文件 / {s['total_units']} 单元"
                   f" / {s['total_lines']:,} 行（语言: {', '.join(f'{k} {v}' for k, v in list(s['languages'].items())[:4])}）")
    elif inv.get("changed") or inv.get("added") or inv.get("removed"):
        click.echo(f"基线更新: 新增 {inv['added']} / 变更 {inv['changed']} / 移除 {inv['removed']}")

    # 环境冒烟（零 LLM）——按项目实际语言分布检查工具链（语言第一列）
    from trinitycode.core.trinity.env_check import (
        check_project_toolchain,
        format_toolchain_report,
    )
    toolchain = check_project_toolchain(dict(inv["inventory"]["stats"].get("languages") or {}))
    tc_report = format_toolchain_report(toolchain)
    if tc_report:
        click.echo(tc_report)

    # 范围解析 + 单元选择（不烧 token——纯本地扫描与账本对比）
    # --diff：未审 diff 集合（持久——只有审计消化才消失，status 等命令不会吃掉它）
    diff_set: set[str] | None = None
    if diff_:
        diff_set = set(inv.get("diff_files") or [])
        if not diff_set:
            if inv.get("first_time"):
                click.echo("首次使用：还没有历史基线可对比——直接跑 audit 增量推进即可（--diff 从下一次改动起才有意义）")
            else:
                click.echo("基线 diff：没有未审的变化/新增文件——没有要审的")
            return

    # --chain：链路审查——解析入口函数的直接下游（零 LLM），注入审计上下文
    chain_context: dict[str, dict[str, str]] | None = None
    if chain_:
        if not function_ or not file_:
            click.echo("--chain 需要 --file 和 --function（链路以入口函数为根）", err=True)
            sys.exit(1)
        from trinitycode.core.trinity.call_chain import resolve_call_chain
        from trinitycode.core.trinity.test_dispatcher import scan_file
        entry_rel = "/".join(file_.relative_to(project_path).parts)
        info = scan_file(str(file_))
        language = getattr(info, "language", "") or "python"
        chain = resolve_call_chain(project_path, entry_rel, function_, language=language)
        if chain.get("error"):
            click.echo(chain["error"], err=True)
            sys.exit(1)
        click.echo(f"链路审查: {function_} → 直接下游 {len(chain['callees'])} 个"
                   + (f"（未解析 {len(chain['unresolved'])} 个——stdlib/三方库）" if chain["unresolved"] else ""))
        for c in chain["callees"]:
            click.echo(f"  ↳ {c['name']}（{c['file']}）")
        if not chain["callees"]:
            click.echo("  （入口函数无项目内下游调用——单函数审查即足）")
        chain_context = {
            function_: {c["name"]: c["source"] for c in chain["callees"]}
        }
    scope = list(iter_scope(project_path, file_, module, function_, diff_set))
    # 默认跳过套件已覆盖文件（增量推进模式——覆盖率目标：套件已覆盖的视作已审）；
    # 显式范围（--file/--module/--function/--diff）用户点名了，审点名的不跳过。
    # 注意套件通过≠无 bug——要连已覆盖文件也找 bug，用 --audit-covered
    explicit_scope = file_ is not None or module is not None or function_ is not None or diff_
    if skip_covered_ and not explicit_scope:
        existing = inv.get("inventory", {}).get("existing_tests") or {}
        scope = [
            (info, pending, done, skip_pref)
            for info, pending, done, skip_pref in scope
            if "/".join(Path(info.path).relative_to(project_path).parts) not in existing
        ]
    total_units = sum(len(pending) for _, pending, _, _ in scope)
    if not scope:
        click.echo("没有待审单元（账本已覆盖该范围，或范围无代码对象）——用 trinitycode status 查看进度")
        return
    if function_:
        click.echo(f"单函数快审: {file_}::{function_}")
    elif diff_:
        click.echo(f"diff 审查: {len(diff_set)} 个未审变化/新增文件，其中 {len(scope)} 个有待审单元（共 {total_units} 个）")
    elif file_:
        click.echo(f"指定文件: {file_}")
    elif module:
        click.echo(f"指定模块: {module}")
    else:
        click.echo(f"增量推进: {len(scope)} 个文件有 {total_units} 个待审单元")

    if dry_:
        # 零 LLM 预览——范围解析到此为止，不烧一个 token
        for info, pending, _, _ in scope:
            rel = Path(info.path).relative_to(project_path)
            click.echo(f"  将审 {rel}（{len(pending)} 个待审单元）")
        click.echo(f"\n[dry] 共 {len(scope)} 个文件 / {total_units} 个待审单元——去掉 --dry 开始真实审计")
        return

    if not api_key:
        # 统一入口——与 check 命令、TUI 同一口径（Settings.api_key）
        from trinitycode.config.settings import Settings
        api_key = Settings().api_key
    if not api_key:
        click.echo(
            "未提供 API key——先跑 trinitycode init 配置（接口地址/模型/key），"
            "或 export TRINITYCODE_API_KEY=<你的 key>",
            err=True,
        )
        sys.exit(1)
    if not api_url:
        api_url = os.environ.get("TRINITYCODE_API_URL") or ""
    if not model:
        model = os.environ.get("TRINITYCODE_MODEL") or ""
    if not model:
        # init 保存的配置兜底（与 audit_runner 同一口径）
        from trinitycode.core.trinity.audit_runner import load_config
        cfg = load_config(project_path)
        if cfg:
            model = cfg.get("model", "")
    if not api_key or not api_url or not model:
        click.echo(
            "未提供完整的 API 配置（key/接口地址/模型）——先跑 trinitycode init 配置，"
            "或 export TRINITYCODE_API_KEY / TRINITYCODE_API_URL / TRINITYCODE_MODEL",
            err=True,
        )
        sys.exit(1)

    from trinitycode.infrastructure.llm.curl_adapter import CurlLLMAdapter
    adapter = CurlLLMAdapter(
        key=api_key, model=model, url=api_url,
        thinking_budget=thinking_budget if thinking_budget > 0 else None,
    )

    from trinitycode.core.trinity.audit_flow.dispatch import audit_one

    # 覆盖率基线（一次性——首次 audit 跑套件落盘，与 status 共用）
    inv = _ensure_coverage_baseline(project_path, inv)
    cov_before = inv.get("inventory", {}).get("coverage")  # 审计前快照——delta 对比点

    done_count = 0
    units_run = 0
    spent_total = 0  # 本轮累计 token（预算检查的依据）
    budget_stopped = False
    audited_files: list[str] = []  # 真审过的文件（scoped delta 的范围）
    for idx, (info, pending, done, skip_pref) in enumerate(scope):
        if limit and units_run >= limit:
            break
        # 预算检查（开审前——达到即停，后续文件留待下次）
        if budget_exhausted(spent_total, budget_):
            budget_stopped = True
            remaining_files = len(scope) - idx
            remaining_units = sum(len(p) for _, p, _, _ in scope[idx:])
            click.echo(format_budget_report(
                spent_total, budget_, remaining_files, remaining_units,
            ))
            break
        units_run += len(pending)
        rel_path = str(Path(info.path).relative_to(project_path))
        usage_before = adapter.get_usage()
        # 超时包裹（同 audit_runner 逻辑——CLI audit 原来漏了，LLM 挂起时
        # 整个进程无限等待）：按对象数放大、多轮档保底 3600s、上限 5400s
        obj_count = len(pending)
        base_timeout = 600 * max(1, (obj_count + 2) // 3)
        from trinitycode.core.trinity.audit_flow.dispatch import pick_execution_tier
        tier = pick_execution_tier(info, intensity)
        if tier != "quick":
            base_timeout = max(base_timeout, 3600)
        effective_timeout = min(base_timeout, 5400)
        try:
            report = asyncio.run(asyncio.wait_for(
                audit_one(
                    info, adapter, max_tokens=max_tokens,
                    intensity=intensity,
                    skip_prefilter=skip_pref,  # 点名单对象才绕风险预过滤
                    done_objects=set(done),  # 账本 done 的对象——产物收敛保留其段
                    chain_context=chain_context,  # --chain：入口函数注入直接下游源码
                ),
                timeout=effective_timeout,
            ))
        except asyncio.TimeoutError:
            click.echo(f"  ✗ {rel_path} 审计超时（{effective_timeout}s）——跳过继续", err=True)
            continue
        except Exception as e:  # noqa: BLE001
            click.echo(f"  ✗ {rel_path} 执行异常: {e}", err=True)
            continue
        usage_after = adapter.get_usage()
        spent = {k: usage_after[k] - usage_before[k] for k in usage_after}

        # 账本回写（完成即提交）——对象级 done 记录 + 文件级 token 行
        obj_map = {o["name"]: o for o in pending}
        file_done = 0
        for name in (getattr(report, "done_objects", None) or []):
            obj = obj_map.get(name)
            src = (obj.get("source") or "") if obj else ""
            append_record(project_path, {
                "unit_id": unit_id(rel_path, name),
                "file": rel_path.replace("\\", "/"),
                "object": name,
                "source_hash": object_hash(src),
                "status": "done",
                "model": model,
                "strategy": getattr(report, "strategy", ""),
            })
            done_count += 1
            file_done += 1
        if file_done and not getattr(report, "skipped", False):
            audited_files.append(rel_path.replace("\\", "/"))
        # 文件级 token + 发现数行（object=*）——token 归因与红测试发现记录在文件级，
        # 不均摊到对象（对象级 passed/failed 引擎未分解）
        if spent.get("calls") or getattr(report, "tests_failed", 0):
            append_record(project_path, {
                "unit_id": f"{rel_path.replace(chr(92), '/')}::*",
                "file": rel_path.replace("\\", "/"),
                "object": "*",
                "source_hash": "",
                "status": "token",  # 仅 token 记账，不算单元状态
                "tokens": spent,
                "passed": getattr(report, "tests_passed", 0),
                "failed": getattr(report, "tests_failed", 0),
                "model": model,
            })

        # 入口单元等工具识别为不可审的——落 skipped 账本（不再重审，理由留痕）
        if getattr(report, "skipped", False):
            append_record(project_path, {
                "unit_id": f"{rel_path.replace(chr(92), '/')}::*",
                "file": rel_path.replace("\\", "/"),
                "object": "*",
                "source_hash": "",
                "status": "skipped",
                "skip_reason": getattr(report, "skip_reason", "") or "",
            })

        icon = "✗" if getattr(report, "error", "") or (getattr(report, "tests_failed", 0) > 0) else "✓"
        tok = spent.get("prompt_tokens", 0) + spent.get("completion_tokens", 0)
        spent_total += tok
        if getattr(report, "skipped", False):
            click.echo(f"  [{done_count:>3}] ○ {rel_path:<45} 跳过: "
                       f"{getattr(report, 'skip_reason', '')}")
        else:
            passed_n = getattr(report, "tests_passed", 0)
            failed_n = getattr(report, "tests_failed", 0)
            err = getattr(report, "error", "") or ""
            if err and passed_n == 0 and failed_n == 0:
                # 执行失败（编译/依赖错误）——0 测试跑动。如实告知原因，
                # 不静默（用户看到「通过 0 失败 0」会困惑——实际是执行没跑成）
                click.echo(
                    f"  [{done_count:>3}] {icon} {rel_path:<45} "
                    f"通过 {passed_n:<4} 失败 {failed_n:<4} "
                    f"⚠ 执行失败: {err[:80]}"
                )
            else:
                click.echo(
                    f"  [{done_count:>3}] {icon} {rel_path:<45} "
                    f"通过 {passed_n:<4} 失败 {failed_n:<4} "
                    f"token {tok:,}（推理 {spent.get('reasoning_tokens', 0):,}）"
                )

        # 审计消化 diff（完成即提交）——成功审过的文件从未审集合移除；
        # 执行异常（上面 continue）或报告带 error 的文件留在集合里等下次重试
        if not getattr(report, "error", ""):
            clear_diff(project_path, {rel_path.replace("\\", "/")})

    # 审计后覆盖率 delta——用户核心反馈诉求："每次审计后想看指标的改变"
    # 测试运行策略（第四张映射表）：scoped 审计（--file/--function 点名）→ scoped
    # delta（只跑被审文件的产物+相关套件——快一个数量级）；全量推进 → full
    if done_count and cov_before is not None:
        from trinitycode.core.trinity.coverage import (
            format_coverage_delta, run_scoped_coverage, run_suite_coverage,
        )
        from trinitycode.core.trinity.inventory import save_inventory
        is_scoped = file_ is not None or function_ is not None
        if is_scoped:
            click.echo("覆盖率复测（scoped——被审文件的产物+相关套件，指标改变）...")
            cov_after = run_scoped_coverage(project_path, audited_files)
        else:
            click.echo("覆盖率复测（审计后重跑套件——指标改变）...")
            cov_after = run_suite_coverage(project_path)
        if cov_after.get("total_pct") is None and cov_after.get("error"):
            # 复测失败（超时/套件错）——如实报错，不静默（用户以为没变化，实际没测成）
            click.echo(f"  ⚠ 覆盖率复测失败: {cov_after['error']}", err=True)
        else:
            delta = format_coverage_delta(cov_before, cov_after)
            if delta:
                click.echo(f"  {delta}")
            if cov_after.get("total_pct") is not None:
                inv["inventory"]["coverage"] = cov_after
                save_inventory(project_path, inv["inventory"])
    elif done_count and cov_before is None:
        # 首次审计无基线（项目无 tests/）——产物已落 tests/，下次 audit 基线可用
        click.echo("覆盖率: 首次审计完成——产物测试已落 tests/，下次 audit 将建立 coverage 基线")

    # 套件覆盖落账——常规测试套件覆盖的文件记 suite_covered（工具没审但套件覆盖了）
    # 这样 status 能看到完整覆盖状态（工具审 + 套件覆盖），不用猜
    existing = inv.get("inventory", {}).get("existing_tests") or {}
    if existing:
        from trinitycode.core.trinity.ledger import object_hash as file_hash
        suite_count = 0
        for f, tests in existing.items():
            f_norm = f.replace("\\", "/")
            # 只记套件覆盖但工具没审的文件（工具审的已有 done 记录）
            has_audit = any(
                r.get("file") == f_norm and r.get("status") == "done"
                for r in _read_ledger(project_path)
            )
            if not has_audit and tests:
                append_record(project_path, {
                    "unit_id": f"{f_norm}::*",
                    "file": f_norm,
                    "object": "*",
                    "source_hash": file_hash(f_norm),
                    "status": "suite_covered",
                    "tests": tests,
                })
                suite_count += 1
        if suite_count:
            click.echo(f"  套件覆盖落账: {suite_count} 个文件（工具没审但套件覆盖了）")

    if budget_stopped:
        click.echo(f"\n预算停止: {done_count} 个单元落账本——trinitycode status 查看进度")
    else:
        click.echo(f"\n推进完成: {done_count} 个单元落账本——trinitycode status 查看整体进度")


@main.command()
@click.argument("project_path", type=click.Path(exists=True, path_type=Path))
def structure(project_path: Path) -> None:
    """静态结构报告：上帝文件/复杂度热点（纯 AST，零 LLM）。"""
    from trinitycode.core.trinity.structure_report import write_structure_report

    click.echo(f"扫描结构: {project_path}")
    try:
        path = write_structure_report(project_path)
        click.echo(f"结构报告: {path}")
    except Exception as e:
        click.echo(f"结构扫描失败: {e}", err=True)
        sys.exit(1)


@main.command()
@click.argument("project_path", type=click.Path(exists=True, path_type=Path))
def report(project_path: Path) -> None:
    """从 checkpoint 生成审计报告（agent 修复清单）。"""
    from trinitycode.core.trinity.audit_report import load_checkpoint, write_audit_report

    results = load_checkpoint(project_path)
    if not results:
        click.echo("没有 checkpoint——先跑 trinitycode check <project>", err=True)
        sys.exit(1)
    path = write_audit_report(results, project_path)
    click.echo(f"审计报告: {path}")


def _ensure_coverage_baseline(project_path: Path, inv: dict) -> dict:
    """覆盖率基线（一次性）——初始化没有 coverage 字段时跑一次套件落盘。

    用户旅程：初始化只跑一次套件（几分钟），后面基于基线数值做增量对比。
    inv：refresh 返回的包装 dict（coverage 在 inv["inventory"] 里）。
    """
    inventory = inv.get("inventory") or {}
    if inventory.get("coverage") is not None:
        return inv
    from trinitycode.core.trinity.coverage import run_suite_coverage
    from trinitycode.core.trinity.inventory import save_inventory
    click.echo("覆盖率基线: 首次运行全部测试（常规套件 + 审计产物，一次性，几分钟）...")
    cov = run_suite_coverage(project_path)
    inventory["coverage"] = cov
    save_inventory(project_path, inventory)
    if cov.get("total_pct") is not None:
        click.echo(f"  覆盖率基线: {cov['total_pct']:.1f}%（{cov.get('files_measured', 0)} 文件被测）")
    else:
        # 无 tests/ 目录——如实告知「无测试套件」，audit 将初始化（产物落 tests/，
        # 首次审计后 coverage 基线可用）。不是停住——继续跑审计。
        click.echo(f"  ⚠ 项目无测试套件（{cov.get('error')}）——audit 将从零初始化测试套件")
        click.echo("    （产物落在 tests/，首次审计后 coverage 基线可用）")
        # 基线不可用——清掉 error 字段，审计跑完后重测
        inventory["coverage"] = None
        save_inventory(project_path, inventory)
    return inv


@main.command()
@click.argument("project_path", type=click.Path(exists=True, path_type=Path))
def status(project_path: Path) -> None:
    """审计进度总览——账本（ledger）+ checkpoint 双数据源。

    账本有数据时给项目级视图（done/pending/stale/error 单元计数 + token 汇总）；
    兼容旧 checkpoint（check 命令的文件级结果）。
    """
    from trinitycode.core.trinity.audit_report import load_checkpoint
    from trinitycode.core.trinity.ledger import (
        latest_by_unit,
        load_ledger,
        object_hash,
        summarize,
        unit_status,
    )
    from trinitycode.core.trinity.audit_scope import collect_files
    from trinitycode.core.trinity.inventory import refresh as refresh_inventory
    from trinitycode.core.trinity.test_dispatcher import scan_file

    # 基线自动更新（幂等、秒级）——status 永远反映项目当前真实形态
    inv = refresh_inventory(project_path)
    if inv.get("first_time"):
        s = inv["inventory"]["stats"]
        click.echo(f"基线初始化: {s['total_files']} 文件 / {s['total_units']} 单元")
    elif inv.get("changed") or inv.get("added") or inv.get("removed"):
        click.echo(f"基线更新: 新增 {inv['added']} / 变更 {inv['changed']} / 移除 {inv['removed']}")

    # 覆盖率基线（一次性——首次 status 跑套件落盘，之后增量对比）
    inv = _ensure_coverage_baseline(project_path, inv)

    ledger = load_ledger(project_path)

    if ledger:
        latest = latest_by_unit(ledger)
        # 扫描当前项目对象，与账本对比算 pending/stale（按文件聚合——指路要具体到文件）
        total_units = 0
        pending_units = 0
        stale_units = 0
        stale_files: list[str] = []
        pending_by_file: dict[str, int] = {}
        for p in collect_files(project_path, None, None):
            info = scan_file(str(p))
            if info is None:
                continue
            try:
                rel = str(p.relative_to(project_path))
            except ValueError:
                continue
            file_pending = 0
            file_stale = 0
            for o in list(info.functions or []) + list(info.classes or []):
                total_units += 1
                st = unit_status(latest, rel, o.get("name", ""),
                                 object_hash(o.get("source") or ""))
                if st == "pending":
                    pending_units += 1
                    file_pending += 1
                elif st == "stale":
                    stale_units += 1
                    file_stale += 1
            if file_pending:
                # 统一正斜杠（Windows 反斜杠与基线 existing_tests 的键失配——
                # 同类真 bug：分解/指路全错）
                pending_by_file[rel.replace("\\", "/")] = file_pending
            if file_stale and rel not in stale_files:
                stale_files.append(rel.replace("\\", "/"))
        s = summarize(project_path)
        # 红/绿计数取每文件最新一条（审计 token 行 或 verify 行——后者刷新前者：
        # verify 确认修复后，status 不能继续念旧的"发现 bug 63"）
        latest_acct: dict[str, dict] = {}
        for r in ledger:
            rel = r.get("file") or ""
            if not rel or r.get("object") not in ("*", "verify"):
                continue
            prev = latest_acct.get(rel)
            if prev is None or str(r.get("ts", "")) >= str(prev.get("ts", "")):
                latest_acct[rel] = r
        findings = sum(r.get("failed", 0) for r in latest_acct.values())
        passed_total = sum(r.get("passed", 0) for r in latest_acct.values())
        verified_green = sum(
            1 for r in latest_acct.values()
            if r.get("object") == "verify" and r.get("failed", 0) == 0
        )
        click.echo("项目审计进度（账本驱动——audit 命令的单元级状态）")
        click.echo(f"  单元总数: {total_units}")
        click.echo(f"  已审完成: {s['units_done']}")
        if s.get("units_skipped"):
            click.echo(f"  工具跳过: {s['units_skipped']}（入口单元等——e2e 责任在用户）")
        click.echo(f"  待审:     {pending_units}")
        # 覆盖率主线——套件基线就是「已审」的那部分（用户北极星指标）：
        # 套件覆盖 X% → 视作已审 → audit 聚焦未覆盖文件补覆盖率
        cov = inv.get("inventory", {}).get("coverage") or {}
        if cov.get("total_pct") is not None:
            click.echo(
                f"  套件基线（视作已审）: {cov['total_pct']:.1f}%"
                f"（{cov.get('files_measured', 0)} 文件被测）"
            )
        # 已有测试覆盖——初始化结果要体现项目常规套件（不是从零开始）
        existing = inv.get("inventory", {}).get("existing_tests") or {}
        if existing:
            covered_files = 0
            covered_units = 0
            for f in inv.get("inventory", {}).get("files", []):
                if f.get("rel_path", "") in existing:
                    covered_files += 1
                    covered_units += len(f.get("units", []))
            click.echo(
                f"  已有测试覆盖: {covered_files} 个文件 / {covered_units} 个单元"
                f"（项目常规套件——视作已审的参照系）"
            )
            # 待审分解——回答"为什么还有那么多要测"：
            # 未覆盖文件的待审单元是审计高价值区（套件没测过——audit 默认推进）；
            # 已覆盖文件的待审单元默认跳过（套件已审——--audit-covered 可显式审，找 bug 用）
            pend_covered = sum(
                n for rel, n in pending_by_file.items()
                if rel.replace("\\", "/") in existing
            )
            pend_uncovered = sum(
                n for rel, n in pending_by_file.items()
                if rel.replace("\\", "/") not in existing
            )
            click.echo(
                f"  待审分解: {pend_uncovered} 个单元在未覆盖文件（audit 默认推进——提覆盖率）"
                f" / {pend_covered} 个在已覆盖文件（默认跳过——--audit-covered 显式审，找 bug 用）"
            )
            # 清单视图：已测/未测具体文件（数据现成——用户要看明细）
            tested = sorted(
                f"{rel}（{existing[rel]} 测试）"
                for rel in existing
                if rel in {f.get("rel_path", "").replace("\\", "/") for f in
                          (inv.get("inventory", {}).get("files") or [])}
            )
            untested = sorted(
                f.get("rel_path", "").replace("\\", "/")
                for f in inv.get("inventory", {}).get("files", [])
                if f.get("rel_path", "").replace("\\", "/") not in existing
            )
            click.echo(f"  已测文件（{len(tested)}）:")
            for t in tested[:10]:
                click.echo(f"    ✓ {t}")
            if len(tested) > 10:
                click.echo(f"    … 等 {len(tested)} 个")
            click.echo(f"  未测文件（{len(untested)}）:")
            for u in untested[:10]:
                click.echo(f"    ✗ {u}")
            if len(untested) > 10:
                click.echo(f"    … 等 {len(untested)} 个")
        if findings:
            click.echo(f"  发现 bug: {findings}（红测试在产物文件——修完转绿；产物进不进你的测试套件由你决定）")
        if passed_total:
            note = f"（其中 {verified_green} 个文件的产物经 verify 确认全绿）" if verified_green else ""
            click.echo(f"  当前产物: {passed_total} 项通过测试{note}")
        if stale_units:
            click.echo(f"  源码变更: {stale_units}（stale——audit 会自动重审）")
        if s["units_error"]:
            click.echo(f"  执行出错: {s['units_error']}")
        if s["units_blocked"]:
            click.echo(f"  外部阻塞: {s['units_blocked']}")
        if s["tokens_total"]:
            reason = f"，推理 {s['tokens_reasoning']:,}（占 {s['tokens_reasoning'] / s['tokens_total']:.0%}）" if s["tokens_total"] else ""
            click.echo(f"  token: {s['tokens_total']:,}（{s['calls']} 次调用{reason}）")
        if s["by_model"]:
            click.echo(f"  模型分布: {', '.join(f'{k} ×{v}' for k, v in s['by_model'].items())}")
        click.echo(f"  账本记录: {s['records']} 行（{project_path / '.trinitycode' / 'ledger.jsonl'}）")

        # 指路（编排层第三根线）——账本状态 → 下一步建议（建议非命令）
        from trinitycode.core.trinity.next_steps import suggest_next_steps
        red_files = [rel for rel, r in latest_acct.items() if (r.get("failed") or 0) > 0]
        suggestions = suggest_next_steps(
            stale_files=stale_files,
            red_files=red_files,
            pending_by_file=pending_by_file,
            diff_pending_files=list(inv.get("diff_files") or []),
            covered_files=set(existing),
        )
        click.echo("")
        for line in suggestions:
            click.echo(f"  {line}")
        return

    results = load_checkpoint(project_path)
    if not results:
        click.echo("还没有审计记录——先跑 trinitycode audit 或 check <project>")
        return
    total = len(results)
    passed = sum(r.get("passed", 0) for r in results)
    failed = sum(r.get("failed", 0) for r in results)
    errored = [r for r in results if r.get("error")]
    click.echo(f"审计进度: {total} 文件已审")
    click.echo(f"  测试通过 {passed} / 发现 bug {failed}")
    if errored:
        click.echo(f"  超时/错误 {len(errored)} 个（resume 会重审）:")
        for r in errored:
            click.echo(f"    ✗ {r.get('rel_path') or r.get('file')}: "
                        f"{(r.get('error') or '')[:50]}")
    for r in results:
        icon = "✓" if not r.get("error") and r.get("failed", 0) == 0 else "✗"
        click.echo(f"  {icon} {r.get('rel_path') or r.get('file', ''):<40} "
                    f"通过 {r.get('passed', 0):<4} 失败 {r.get('failed', 0):<4} "
                    f"覆盖 {r.get('coverage', 0):.0f}%")
    click.echo("hint: 跑完跑 trinitycode report <project> 生成修复清单；"
                "断点续跑 trinitycode check <project> --resume")


@main.command()
@click.argument("project_path", type=click.Path(exists=True, path_type=Path), default=".")
@click.option("--file", "file_", type=click.Path(path_type=Path), default=None, help="只验证该源文件的产物")
def verify(project_path: Path, file_: Path | None) -> None:
    """修复验证闭环——重跑审计产物测试，红/绿分账确认修复。

    审计发现 bug 后修完代码，用它确认修复有效：
    红转绿 = 修复确认；仍红 = 未修完；绿转红 = 回归。
    产物测试留在 tests/ 里——全绿即升级为项目回归资产。

    用法：
      trinitycode verify                    # 验证全部审计产物
      trinitycode verify --file src/x.py    # 只验证一个文件的产物
    """
    from trinitycode.core.trinity.inventory import refresh as refresh_inventory
    from trinitycode.core.trinity.verify import run_verify

    refresh_inventory(project_path)

    if file_ is not None and file_.is_absolute():
        try:
            file_ = file_.relative_to(project_path)
        except ValueError:
            pass
    results = run_verify(project_path, str(file_) if file_ else None)
    if not results:
        click.echo("没有可验证的审计产物（账本审过的文件都没有产物测试文件）——先跑 trinitycode audit")
        return

    click.echo("修复验证（重跑审计产物测试——只跑不写）")
    icons = {"fixed": "✓", "green": "✓", "partial": "◐", "red": "✗", "regress": "✗"}
    counts = {"fixed": 0, "green": 0, "partial": 0, "red": 0, "regress": 0}
    for r in results:
        run = r["run"]
        counts[r["category"]] += 1
        click.echo(
            f"  {icons[r['category']]} {r['product'].name}  ←  {r['rel_source']}"
        )
        tok_note = "（超时）" if run.get("timeout") else ""
        click.echo(
            f"      通过 {run['passed']:<4} 失败 {run['failed']:<4} —— {r['note']}{tok_note}"
        )
    click.echo(
        f"\n验证完成: 修复确认 {counts['fixed']} / 保持绿 {counts['green']} / "
        f"部分修复 {counts['partial']} / 仍红 {counts['red']} / 回归 {counts['regress']}"
    )
    if counts["fixed"] or counts["green"]:
        click.echo("产物经真实测试验证，账本已记 verify 行——是否采纳进你的测试套件由你决定")
    if counts["red"] or counts["partial"]:
        click.echo("下一步: 修完剩下的红测试再跑 trinitycode verify 确认")
        sys.exit(1)
    if counts["regress"]:
        click.echo("下一步: 出现回归——检查修复是否改坏了别的行为")
        sys.exit(1)


@main.command()
def commands() -> None:
    """列出所有可用命令（agent 发现用）。"""
    click.echo("TrinityCode v3.2 可用命令：")
    click.echo("")
    click.echo("  audit <project>          范围化审计：--diff 快审 / 单函数 / --chain 链路 / 文件 / 模块 / 增量推进（默认跳套件已覆盖） / --budget 预算 / --audit-covered 连已覆盖也审")
    click.echo("  check <project>          审计代码：找 bug + 写测试 + 修 bug")
    click.echo("  verify <project>         修复验证闭环：重跑审计产物，红/绿分账确认修复")
    click.echo("  structure <project>       静态结构报告：上帝文件/复杂度热点（零 LLM，秒级）")
    click.echo("  report <project>         从 checkpoint 生成审计报告（修复清单）")
    click.echo("  status <project>         查审计进度（账本 + 套件基线）")
    click.echo("  run <test_file>          跑单个测试文件（pytest）")
    click.echo("  init [project]           初始化配置（可带项目路径——看套件基线）")
    click.echo("  config                   运行配置向导")
    click.echo("  detect                   检测环境")
    click.echo("  presets                  列出预设")
    click.echo("  commands                 列出所有命令（本命令）")
    click.echo("  help <command>           查看某命令用法")


@main.command(name="help")
@click.argument("command_name", type=str)
def show_help(command_name: str) -> str:
    """查看某命令的用法——返回帮助文本（直接调用可拿到返回值）。"""
    help_texts = {
        "audit": "范围化审计：trinitycode audit <project> [--diff] [--chain] [--dry] [--file F] [--function N] [--module M] [--limit N] [--budget T] [--audit-covered]\n  --diff 只审未审变化 / --chain 链路审查 / 单函数快审 / 文件 / 模块批量 /\n  无参=账本驱动增量推进（默认跳过套件已覆盖文件——视作套件已审）；--audit-covered 连已覆盖也审（找 bug）",
        "check": "审计代码：trinitycode check <project_path> [--depth quick|full] [--timeout SECONDS] [--max-tokens N] [--api-key KEY] [--json]\n  找 bug + 写暴露 bug 的测试 + 修 bug",
        "verify": "修复验证闭环：trinitycode verify <project> [--file F]\n  重跑审计产物测试，红/绿分账：红转绿=修复确认，绿转红=回归",
        "structure": "结构报告：trinitycode structure <project_path>\n  上帝文件/复杂度热点（纯 AST，零 LLM）",
        "report": "审计报告：trinitycode report <project_path>\n  从 checkpoint 生成 agent 修复清单",
        "status": "查进度：trinitycode status <project_path>\n  后台跑的 check 随时查（每文件通过/失败/覆盖）",
        "run": "跑测试：trinitycode run <test_file> [--source <src>]\n  用 pytest 跑单个已有测试文件",
        "init": "初始化配置：trinitycode init\n  交互式配置向导",
        "config": "配置向导：trinitycode config\n  运行配置向导",
        "detect": "检测环境：trinitycode detect <source_paths>\n  环境检测 + 推荐配置",
        "presets": "列出预设：trinitycode presets\n  可用预设列表",
        "commands": "列出所有命令：trinitycode commands\n  Agent 发现用",
    }
    # 归一化——大小写不敏感 + strip 空白（"AUDIT"/" audit " 均匹配 "audit"）
    key = command_name.strip().lower() if isinstance(command_name, str) else ""
    result = help_texts.get(key, "未知命令")
    click.echo(result)
    return result


if __name__ == "__main__":
    main()
