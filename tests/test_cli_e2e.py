# -*- coding: utf-8 -*-
"""cli.py 真实 e2e——测行为不测管道（入口层的正确测试方式）。

入口单元（CLI 命令）没有可测的函数级逻辑，正确测试是通过真实命令调用
断言可观察行为：退出码、stdout、副作用。这些测试走真实 click 派发
（CliRunner），不 mock cli 内部——补的是套件对 cli.py 的真实路径覆盖。

check 命令的编排路径用 stub LLM（外部依赖隔离），但管道全真：
真实扫描 → 真实策略分派 → 真实验证 → 真实 pytest subprocess 执行 →
真实 checkpoint 落盘。测的是命令行为，不是 mock 内部。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from click.testing import CliRunner

from trinitycode.cli import main as cli_main


@pytest.fixture()
def runner():
    return CliRunner()


@pytest.fixture()
def project(tmp_path: Path) -> Path:
    """最小项目——src 里有真代码，tests 空（模拟无套件项目）。"""
    src = tmp_path / "src"
    src.mkdir()
    (src / "calc.py").write_text(
        "def clamp(v, lo, hi):\n"
        "    if v < lo:\n"
        "        return lo\n"
        "    if v > hi:\n"
        "        return hi\n"
        "    return v\n",
        encoding="utf-8",
    )
    return tmp_path


# ============================================================================
# 命令发现与帮助（真实派发）
# ============================================================================

def test_audit_help_shows_intensity_choices(runner):
    """audit --help——强度档位含 coverage（覆盖率优先）。"""
    r = runner.invoke(cli_main, ["audit", "--help"])
    assert r.exit_code == 0
    assert "quick" in r.output and "standard" in r.output and "deep" in r.output
    assert "coverage" in r.output


def test_show_help_unknown_command(runner):
    """未知命令——如实告知，不崩。"""
    r = runner.invoke(cli_main, ["help", "foobar"])
    assert r.exit_code == 0
    assert "未知命令" in r.output


def test_commands_lists_real_commands(runner):
    """commands 清单——只列真实存在的命令（第一代切除后无 attach/inspect/node）。"""
    r = runner.invoke(cli_main, ["commands"])
    assert r.exit_code == 0
    for cmd in ("audit", "check", "verify", "status", "report", "run"):
        assert cmd in r.output
    # 死代码命令不应再出现
    for dead in ("attach", "inspect", "node", "chat"):
        assert dead not in r.output


# ============================================================================
# 审计命令的真实行为
# ============================================================================

def test_audit_without_api_key_exits_with_hint(runner, project):
    """无 API key——明确提示怎么配，退出码 1（不静默烧调用）。"""
    r = runner.invoke(cli_main, ["audit", str(project)])
    assert r.exit_code == 1
    assert "API key" in r.output or "API 配置" in r.output


def test_audit_dry_lists_pending_units_zero_llm(runner, project):
    """--dry 预览——真实范围解析（扫描+账本对比），零 LLM。"""
    r = runner.invoke(cli_main, ["audit", str(project), "--dry"])
    assert r.exit_code == 0
    assert "[dry]" in r.output
    assert "calc.py" in r.output  # 范围解析真实跑通——src/calc.py 在清单里


def test_audit_dry_with_existing_suite(runner, project):
    """项目有套件时 --dry 仍正常工作（范围解析含套件对比）。"""
    (project / "tests").mkdir()
    (project / "tests" / "test_calc.py").write_text(
        "def test_placeholder():\n"
        "    assert True\n",
        encoding="utf-8",
    )
    r = runner.invoke(cli_main, ["audit", str(project), "--dry"])
    assert r.exit_code == 0
    assert "[dry]" in r.output


def test_status_on_fresh_project_is_graceful(runner, project):
    """全新项目 status——不崩，给出下一步指引。"""
    r = runner.invoke(cli_main, ["status", str(project)])
    assert r.exit_code == 0
    assert "审计进度" in r.output or "还没有审计记录" in r.output or "套件基线" in r.output


def test_verify_without_products_is_graceful(runner, project):
    """没有审计产物时 verify——如实告知，不崩。"""
    r = runner.invoke(cli_main, ["verify", str(project)])
    assert r.exit_code == 0
    assert "没有可验证的审计产物" in r.output


# ============================================================================
# 入口单元跳过（工具识别胶水代码——真实 dispatch 路径）
# ============================================================================

def test_entry_units_are_skipped_not_audited(tmp_path):
    """入口单元（click 命令）——工具跳过并写明理由，不烧 LLM。"""
    import asyncio

    from trinitycode.core.trinity.audit_flow.dispatch import audit_one
    from trinitycode.core.trinity.test_dispatcher import scan_file

    src = tmp_path / "src"
    src.mkdir()
    f = src / "cmds.py"
    f.write_text(
        "import click\n\n"
        "@click.command()\n"
        "@click.option('--n', type=int, default=1)\n"
        "def hello(n):\n"
        "    click.echo(f'hello {n}')\n",
        encoding="utf-8",
    )
    info = scan_file(str(f))
    assert info is not None
    report = asyncio.run(audit_one(info, llm_adapter=None, max_tokens=100))
    assert report.skipped is True
    assert "入口单元" in report.skip_reason
    assert "e2e" in report.skip_reason


def test_skipped_ledger_record_prevents_reaudit(tmp_path):
    """skipped 账本记录——select_pending 视同 done，不再重审（死循环修复核心）。"""
    from trinitycode.core.trinity.audit_scope import select_pending
    from trinitycode.core.trinity.ledger import append_record, object_hash
    from trinitycode.core.trinity.test_dispatcher import scan_file

    src = tmp_path / "src"
    src.mkdir()
    f = src / "c.py"
    f.write_text("def f():\n    pass\n", encoding="utf-8")
    info = scan_file(str(f))
    append_record(tmp_path, {
        "unit_id": "src/c.py::f", "file": "src/c.py", "object": "f",
        "source_hash": object_hash("def f():\n    pass\n"),
        "status": "skipped", "skip_reason": "入口单元",
    })
    filtered, pending, done, _ = select_pending(tmp_path, info, None)
    assert pending == []
    assert "f" in done


def test_business_functions_still_audited_with_entry_units(tmp_path, monkeypatch):
    """同一文件里入口+业务混合——只跳过入口，业务函数照审。"""
    import asyncio

    from trinitycode.core.trinity.audit_flow.dispatch import audit_one
    from trinitycode.core.trinity.test_dispatcher import scan_file

    src = tmp_path / "src"
    src.mkdir()
    f = src / "mixed.py"
    f.write_text(
        "import click\n\n"
        "@click.command()\n"
        "def cmd():\n"
        "    pass\n\n"
        "def business(a, b):\n"
        "    if a > b:\n"
        "        return a - b\n"
        "    return b - a\n",
        encoding="utf-8",
    )
    info = scan_file(str(f))

    class _Recorder:
        def __init__(self):
            self.prompts: list[str] = []

        def generate_with_metadata(self, prompt, system_prompt=None, **kwargs):
            self.prompts.append(prompt)

            class _R:
                content = ""

            return _R()

    adapter = _Recorder()

    async def no_prefilter(info, strategy):
        return info

    monkeypatch.setattr(
        "trinitycode.core.trinity.audit_flow.dispatch.prefilter_low_risk",
        no_prefilter,
    )
    report = asyncio.run(audit_one(info, adapter, max_tokens=100))
    # 业务函数进入审计（prompt 装配了），入口函数被剔除
    assert report.skipped is False
    assert len(adapter.prompts) >= 1
    assert any("business" in p for p in adapter.prompts)


# ============================================================================
# check 命令全链路（stub LLM + 真实管道 + 真实 pytest 执行）
# ============================================================================

class _StubLLMAdapter:
    """stub LLM——返回针对 clamp 的预置测试代码（真实 pytest 会跑它）。

    用量记账（calls>0）——让 --budget 分支可测（spent 累计触发预算停止）。
    """

    def __init__(self, **kwargs):
        self._calls = 0

    def generate_with_metadata(self, prompt, system_prompt=None, **kwargs):
        self._calls += 1
        class _R:
            content = (
                "import pytest\n"
                "from src.calc import clamp\n\n"
                "def test_clamp_low():\n"
                "    assert clamp(-5, 0, 10) == 0\n\n"
                "def test_clamp_high():\n"
                "    assert clamp(15, 0, 10) == 10\n\n"
                "def test_clamp_mid():\n"
                "    assert clamp(5, 0, 10) == 5\n"
            )

        return _R()

    def generate(self, prompt, system_prompt=None):
        return self.generate_with_metadata(prompt).content

    def get_usage(self):
        return {"prompt_tokens": 100 * self._calls, "completion_tokens": 50 * self._calls,
                "reasoning_tokens": 0, "calls": self._calls}


def test_check_command_full_pipeline(tmp_path, monkeypatch):
    """check 全链路——真实命令派发 + 真实管道（扫描/策略/验证/pytest 执行/
    checkpoint 落盘），只有 LLM 是 stub。断言可观察行为：产物落盘、汇总输出。"""
    src = tmp_path / "src"
    src.mkdir()
    (src / "calc.py").write_text(
        "def clamp(v, lo, hi):\n"
        "    if v < lo:\n"
        "        return lo\n"
        "    if v > hi:\n"
        "        return hi\n"
        "    return v\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "trinitycode.infrastructure.llm.curl_adapter.CurlLLMAdapter",
        _StubLLMAdapter,
    )
    # prefilter 的风险分析是 LLM 调用（外部依赖边界）——stub 为直通，
    # 本测试验证的是 check 编排行为（扫描/生成/验证/执行/落盘），不是风险评估
    async def _no_prefilter(info, strategy):
        return info

    monkeypatch.setattr(
        "trinitycode.core.trinity.audit_flow.dispatch.prefilter_low_risk",
        _no_prefilter,
    )
    r = CliRunner().invoke(
        cli_main,
        ["check", str(tmp_path), "--depth", "quick", "--max-tokens", "2000",
         "--api-key", "stub-key", "--api-url", "http://stub.local/v1/chat/completions"],
    )
    assert r.exit_code == 0, r.output
    # 行为断言：审计真跑了（进度行）——不是静默跳过
    assert "calc.py" in r.output
    # 行为断言：产物测试落盘（真实 pytest 跑过才会留下）
    products = list((tmp_path / "tests").glob("*calc*_test.py"))
    assert products, "审计产物应落盘到 tests/"
    # 行为断言：checkpoint 落盘（命令的持久化副作用）
    assert (tmp_path / ".trinitycode" / "audit_checkpoint.json").exists()
    # 行为断言：汇总输出
    assert "审计完成" in r.output or "通过" in r.output


def test_report_command_renders_from_checkpoint(tmp_path, monkeypatch):
    """report——从 checkpoint 生成修复清单（行为：文件产出 + 内容）。"""
    src = tmp_path / "src"
    src.mkdir()
    (src / "calc.py").write_text("def clamp(v, lo, hi):\n    return v\n", encoding="utf-8")
    (tmp_path / ".trinitycode").mkdir()
    (tmp_path / ".trinitycode" / "audit_checkpoint.json").write_text(json.dumps([
        {"file": "src/calc.py", "rel_path": "src/calc.py", "passed": 2, "failed": 1,
         "error": "AssertionError: assert clamp(-1, 0, 1) == 0",
         "strategy": "unit", "coverage": 50.0, "tokens": {}},
    ]), encoding="utf-8")
    r = CliRunner().invoke(cli_main, ["report", str(tmp_path)])
    assert r.exit_code == 0, r.output
    report = (tmp_path / ".trinitycode" / "audit_report.md").read_text(encoding="utf-8")
    assert "审计报告" in report
    assert "src/calc.py" in report
    assert "AssertionError" in report  # 修复清单含首个错误


def test_structure_command_reports_hotspots(tmp_path):
    """structure——零 LLM 静态报告（真实 AST 分析，行为：输出热点）。"""
    src = tmp_path / "src"
    src.mkdir()
    (src / "big.py").write_text(
        "\n\ndef f0():\n    pass\n" * 80 + "\n\ndef f1(a, b):\n"
        "    if a:\n        if b:\n            return 1\n    return 0\n",
        encoding="utf-8",
    )
    r = CliRunner().invoke(cli_main, ["structure", str(tmp_path)])
    assert r.exit_code == 0, r.output
    # 行为断言：报告落盘且点名上帝文件（structure 的交付物是报告文件）
    report = (tmp_path / ".trinitycode" / "structure_report.md").read_text(encoding="utf-8")
    assert "big.py" in report


def test_run_command_executes_real_pytest(tmp_path):
    """run——真实 pytest 执行单文件（行为：退出码透传 + 通过数）。"""
    (tmp_path / "test_calc.py").write_text(
        "def test_ok():\n    assert 1 + 1 == 2\n",
        encoding="utf-8",
    )
    r = CliRunner().invoke(cli_main, ["run", str(tmp_path / "test_calc.py")])
    assert r.exit_code == 0, r.output
    assert "Passed: 1" in r.output


def test_status_shows_ledger_progress(tmp_path):
    """status 有账本数据时——显示进度主线（套件基线 + 待审分解）。"""
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "calc.py").write_text("def clamp(v, lo, hi):\n    return v\n", encoding="utf-8")
    (tmp_path / ".trinitycode").mkdir()
    (tmp_path / ".trinitycode" / "ledger.jsonl").write_text(
        json.dumps({
            "unit_id": "src/calc.py::clamp", "file": "src/calc.py", "object": "clamp",
            "source_hash": "x", "status": "done", "model": "m",
        }) + "\n", encoding="utf-8")
    r = CliRunner().invoke(cli_main, ["status", str(tmp_path)])
    assert r.exit_code == 0, r.output
    assert "已审完成" in r.output  # 账本驱动视图（项目无 tests/ 套件——基线行不适用）
    assert "账本记录" in r.output


def test_verify_runs_product_tests(tmp_path, monkeypatch):
    """verify——账本驱动产物发现 + 真实 pytest 重跑（红/绿分账行为）。"""
    src = tmp_path / "src"
    src.mkdir()
    (src / "calc.py").write_text("def clamp(v, lo, hi):\n    return v\n", encoding="utf-8")
    tests = tmp_path / "tests"
    tests.mkdir()
    (tests / "calc_test.py").write_text(
        "from src.calc import clamp\n\n"
        "def test_clamp():\n"
        "    assert clamp(5, 0, 10) == 5\n",
        encoding="utf-8",
    )
    (tmp_path / ".trinitycode").mkdir()
    (tmp_path / ".trinitycode" / "ledger.jsonl").write_text(
        json.dumps({
            "unit_id": "src/calc.py::*", "file": "src/calc.py", "object": "*",
            "status": "token", "passed": 0, "failed": 1,
        }) + "\n", encoding="utf-8",
    )
    r = CliRunner().invoke(cli_main, ["verify", str(tmp_path)])
    assert r.exit_code == 0, r.output
    assert "修复确认" in r.output or "保持绿" in r.output  # 红测试转绿=修复确认


# ============================================================================
# status 套件分支 + detect + presets + init 向导路径
# ============================================================================

def test_status_with_test_suite_shows_coverage_mainline(tmp_path):
    """status「已有套件」分支——项目有 tests/ 时显示覆盖率主线
    （已有测试覆盖/待审分解/已测未测清单——用户看覆盖率的主路径）。

    fixture 按 trinitycode 形态搭（src/trinitycode 包）——工具覆盖率基线
    的 --cov 路径是自举场景的 src/trinitycode。
    """
    pkg = tmp_path / "src" / "trinitycode"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "calc.py").write_text("def clamp(v, lo, hi):\n    return v\n", encoding="utf-8")
    tests = tmp_path / "tests"
    tests.mkdir()
    # conftest 注入 sys.path——真实项目也这么干（子进程 pytest 从项目根跑）
    (tmp_path / "conftest.py").write_text(
        "import sys\nfrom pathlib import Path\n"
        "sys.path.insert(0, str(Path(__file__).parent))\n",
        encoding="utf-8",
    )
    (tests / "test_calc.py").write_text(
        "from trinitycode.calc import clamp\n\n"
        "def test_clamp():\n"
        "    assert clamp(5, 0, 10) == 5\n",
        encoding="utf-8",
    )
    (tmp_path / ".trinitycode").mkdir()
    (tmp_path / ".trinitycode" / "ledger.jsonl").write_text(
        json.dumps({
            "unit_id": "src/trinitycode/calc.py::clamp", "file": "src/trinitycode/calc.py",
            "object": "clamp", "source_hash": "x", "status": "done",
        }) + "\n", encoding="utf-8",
    )
    r = CliRunner().invoke(cli_main, ["status", str(tmp_path)])
    assert r.exit_code == 0, r.output
    # 覆盖率主线三件套（套件分支的行为断言）
    assert "已有测试覆盖" in r.output
    assert "待审分解" in r.output
    assert "已测文件" in r.output
    assert "套件基线" in r.output  # 基线测量走完整路径


def test_detect_command_recommends_config(tmp_path):
    """detect——真实 SmartDetector 分析源文件，给推荐配置（行为：输出报告）。"""
    src = tmp_path / "calc.py"
    src.write_text(
        "def clamp(v, lo, hi):\n"
        "    if v < lo:\n"
        "        return lo\n"
        "    return hi if v > hi else v\n",
        encoding="utf-8",
    )
    r = CliRunner().invoke(cli_main, ["detect", str(src)])
    assert r.exit_code == 0, r.output
    assert "TrinityCode" in r.output or "推荐" in r.output or "配置" in r.output


def test_presets_command_lists_available(tmp_path):
    """presets——列出可用预设（行为：非空清单）。"""
    r = CliRunner().invoke(cli_main, ["presets"])
    assert r.exit_code == 0, r.output
    assert "Available Presets" in r.output or "预设" in r.output
    # 清单非空
    assert "quick" in r.output or "comprehensive" in r.output or "high-coverage" in r.output


def test_init_with_project_path_shows_suite_baseline(tmp_path, monkeypatch):
    """init <project>——向导完成后看项目套件基线（无套件→告知从零生成）。"""
    # 向导是 input() 交互——CliRunner 喂输入（地址/key/模型/项目/模式）
    src = tmp_path / "src"
    src.mkdir()
    (src / "calc.py").write_text("def clamp(v, lo, hi):\n    return v\n", encoding="utf-8")
    r = CliRunner().invoke(
        cli_main,
        ["init", str(tmp_path)],
        input=("\n".join([
            "http://stub.local/v1/chat/completions",  # 接口地址
            "stub-key",                                # API Key
            "stub-model",                             # 模型名
            "2",                                      # 项目选择：手动
            str(tmp_path),                            # 项目路径
            "1",                                      # 测试模式：快速
        ]) + "\n"),
    )
    assert r.exit_code == 0, r.output
    # init 完成后的套件基线分支——项目无 tests/ → 告知从零生成
    assert "未检测到测试套件" in r.output


# ============================================================================
# 错误分支（用户敲错的防线——清晰报错不崩）
# ============================================================================

def test_check_without_api_config_exits_with_hint(tmp_path):
    """check 无 API 配置——拒绝退出（不是静默假审计）。"""
    src = tmp_path / "src"
    src.mkdir()
    (src / "calc.py").write_text("def clamp(v, lo, hi):\n    return v\n", encoding="utf-8")
    r = CliRunner().invoke(cli_main, ["check", str(tmp_path)])
    assert r.exit_code == 1
    assert "API" in r.output  # 明确指引怎么配


def test_run_nonexistent_test_file_reports_error(tmp_path):
    """run 不存在的测试文件——click 参数校验拒绝（exit 2，用法错误）。"""
    r = CliRunner().invoke(cli_main, ["run", str(tmp_path / "nope_test.py")])
    assert r.exit_code != 0  # 路径不存在——拒绝而非静默
    assert "not found" in r.output.lower() or "不存在" in r.output or "nope" in r.output


def test_audit_file_not_found_is_rejected(tmp_path):
    """audit --file 指定不存在的文件——click 校验拒绝（用户敲错路径）。"""
    r = CliRunner().invoke(
        cli_main,
        ["audit", str(tmp_path), "--file", "src/nonexistent.py"],
    )
    assert r.exit_code != 0  # 路径不存在——拒绝而非静默


def test_audit_function_not_found_graceful(tmp_path, monkeypatch):
    """audit --function 点名不存在的函数——如实告知，不烧 LLM。"""
    src = tmp_path / "src"
    src.mkdir()
    (src / "calc.py").write_text("def clamp(v, lo, hi):\n    return v\n", encoding="utf-8")
    monkeypatch.setattr(
        "trinitycode.infrastructure.llm.curl_adapter.CurlLLMAdapter",
        _StubLLMAdapter,
    )
    r = CliRunner().invoke(
        cli_main,
        ["audit", str(tmp_path), "--file", "src/calc.py",
         "--function", "nonexistent_fn", "--api-key", "stub-key",
         "--api-url", "http://stub.local/v1/chat/completions",
         "--model", "stub-model"],
    )
    assert r.exit_code == 0, r.output
    # 点名的函数不存在——没有待审单元（如实告知）
    assert "没有待审单元" in r.output or "没有" in r.output


def test_report_without_checkpoint_is_graceful(tmp_path):
    """report 无 checkpoint——如实告知，退出非 0（无数据可报）。"""
    (tmp_path / "src").mkdir()
    r = CliRunner().invoke(cli_main, ["report", str(tmp_path)])
    assert r.exit_code != 0
    assert "还没有审计记录" in r.output or "没有 checkpoint" in r.output


def test_structure_on_empty_project_is_graceful(tmp_path):
    """structure 空项目——如实报告（没有上帝文件），不崩。"""
    (tmp_path / "src").mkdir()
    r = CliRunner().invoke(cli_main, ["structure", str(tmp_path)])
    assert r.exit_code == 0, r.output
    # 报告落盘（空项目也有结构报告——如实说没有热点）


def test_detect_without_args_shows_usage(tmp_path):
    """detect 无参数——用法提示（用户不知道要传路径）。"""
    r = CliRunner().invoke(cli_main, ["detect"])
    assert r.exit_code != 0
    assert "Usage" in r.output or "用法" in r.output or "detect" in r.output


def test_audit_dry_on_fully_covered_project(tmp_path, monkeypatch):
    """audit --dry 全被套件覆盖——如实说没有待审单元（不是空跑）。"""
    pkg = tmp_path / "src" / "trinitycode"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "calc.py").write_text("def clamp(v, lo, hi):\n    return v\n", encoding="utf-8")
    tests = tmp_path / "tests"
    tests.mkdir()
    (tmp_path / "conftest.py").write_text(
        "import sys\nfrom pathlib import Path\n"
        "sys.path.insert(0, str(Path(__file__).parent))\n",
        encoding="utf-8",
    )
    (tests / "test_calc.py").write_text(
        "from trinitycode.calc import clamp\n\n"
        "def test_clamp():\n"
        "    assert clamp(5, 0, 10) == 5\n",
        encoding="utf-8",
    )
    r = CliRunner().invoke(cli_main, ["audit", str(tmp_path), "--dry"])
    assert r.exit_code == 0, r.output
    # 套件已覆盖——默认跳过 → 没有待审单元（如实告知）
    assert "没有待审单元" in r.output


def test_status_nonexistent_project_is_rejected(tmp_path):
    """status 路径不存在——click 校验拒绝（用户敲错路径不静默）。"""
    r = CliRunner().invoke(cli_main, ["status", str(tmp_path / "nope_dir")])
    assert r.exit_code != 0


# ============================================================================
# 深层分支（status 旧 checkpoint / run 异常 / init 套件 / audit budget / verify 回归）
# ============================================================================

def test_status_with_old_checkpoint_no_ledger(tmp_path):
    """status 无账本但有旧 checkpoint——旧格式分支（兼容 check 命令的结果）。"""
    src = tmp_path / "src"
    src.mkdir()
    (src / "calc.py").write_text("def clamp(v, lo, hi):\n    return v\n", encoding="utf-8")
    (tmp_path / ".trinitycode").mkdir()
    (tmp_path / ".trinitycode" / "audit_checkpoint.json").write_text(json.dumps([
        {"file": "calc.py", "rel_path": "src/calc.py", "passed": 2, "failed": 1,
         "error": "", "strategy": "unit", "coverage": 50.0},
        {"file": "other.py", "rel_path": "src/other.py", "passed": 0, "failed": 0,
         "error": "超时（600s）", "strategy": "unit", "coverage": 0.0},
    ]), encoding="utf-8")
    r = CliRunner().invoke(cli_main, ["status", str(tmp_path)])
    assert r.exit_code == 0, r.output
    # 旧 checkpoint 格式：文件级结果 + 超时/错误标注
    assert "2 文件已审" in r.output
    assert "超时/错误" in r.output


def test_run_command_trinity_code_error_branch(tmp_path, monkeypatch):
    """run 的 TrinityCodeError 分支——真实异常被捕获清晰报错（不是裸栈）。"""
    from trinitycode.core.exceptions import TrinityCodeError

    async def _raise(test_file, source, settings):
        raise TrinityCodeError("管道内部错误", details={"file": "x"})

    monkeypatch.setattr("trinitycode.cli._run_run", _raise)
    (tmp_path / "test_ok.py").write_text("def test_ok():\n    assert True\n", encoding="utf-8")
    r = CliRunner().invoke(cli_main, ["run", str(tmp_path / "test_ok.py")])
    assert r.exit_code == 1
    assert "管道内部错误" in r.output  # 错误消息透出
    assert "Details" in r.output  # 详情分支


def test_run_command_oserror_branch(tmp_path, monkeypatch):
    """run 的 OSError 分支——文件系统错误清晰报错。"""
    async def _raise(test_file, source, settings):
        raise OSError("磁盘满")

    monkeypatch.setattr("trinitycode.cli._run_run", _raise)
    (tmp_path / "test_ok.py").write_text("def test_ok():\n    assert True\n", encoding="utf-8")
    r = CliRunner().invoke(cli_main, ["run", str(tmp_path / "test_ok.py")])
    assert r.exit_code == 1
    assert "磁盘满" in r.output


def test_init_with_existing_suite_reports_baseline(tmp_path, monkeypatch):
    """init <project> 项目有套件——告知套件基线（视作已审）。"""
    src = tmp_path / "src"
    src.mkdir()
    (src / "calc.py").write_text("def clamp(v, lo, hi):\n    return v\n", encoding="utf-8")
    tests = tmp_path / "tests"
    tests.mkdir()
    (tests / "test_calc.py").write_text(
        "from src.calc import clamp\n\n"
        "def test_clamp():\n"
        "    assert clamp(5, 0, 10) == 5\n",
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)  # 向导写配置到 cwd——隔离
    r = CliRunner().invoke(
        cli_main,
        ["init", str(tmp_path)],
        input=("\n".join([
            "http://stub.local/v1/chat/completions", "stub-key", "stub-model",
            "2", str(tmp_path), "1",
        ]) + "\n"),
    )
    assert r.exit_code == 0, r.output
    assert "检测到测试套件" in r.output or "套件基线" in r.output


def test_audit_dry_lists_pending_files(tmp_path, monkeypatch):
    """audit --dry 多文件——清单输出（将审 N 个文件）。"""
    src = tmp_path / "src"
    src.mkdir()
    (src / "a.py").write_text("def fa():\n    return 1\n", encoding="utf-8")
    (src / "b.py").write_text("def fb():\n    return 2\n", encoding="utf-8")
    r = CliRunner().invoke(cli_main, ["audit", str(tmp_path), "--dry"])
    assert r.exit_code == 0, r.output
    assert "[dry]" in r.output
    assert "a.py" in r.output and "b.py" in r.output  # 两个文件都在清单


def test_audit_budget_stops_immediately(tmp_path, monkeypatch):
    """audit --budget 1——预算立即耗尽（预算停止报告分支）。"""
    _setup_audit_project(tmp_path, monkeypatch)
    r = CliRunner().invoke(
        cli_main,
        ["audit", str(tmp_path), "--budget", "1", "--api-key", "stub-key",
         "--api-url", "http://stub.local/v1/chat/completions",
         "--model", "stub-model"],
    )
    assert r.exit_code == 0, r.output
    assert "预算停止" in r.output  # 预算报告分支


def test_verify_regression_category(tmp_path):
    """verify 回归分支——产物上次全绿现在红（绿转红=回归，退出 1）。"""
    src = tmp_path / "src"
    src.mkdir()
    # 源码改了（clamp 不再返回 v）——产物测试现在会红
    (src / "calc.py").write_text("def clamp(v, lo, hi):\n    return 999\n", encoding="utf-8")
    tests = tmp_path / "tests"
    tests.mkdir()
    (tests / "calc_test.py").write_text(
        "from src.calc import clamp\n\n"
        "def test_clamp():\n"
        "    assert clamp(5, 0, 10) == 5\n",
        encoding="utf-8",
    )
    (tmp_path / ".trinitycode").mkdir()
    (tmp_path / ".trinitycode" / "ledger.jsonl").write_text(
        json.dumps({
            "unit_id": "src/calc.py::*", "file": "src/calc.py", "object": "*",
            "status": "token", "passed": 1, "failed": 0,  # 上次全绿
        }) + "\n", encoding="utf-8",
    )
    r = CliRunner().invoke(cli_main, ["verify", str(tmp_path)])
    assert r.exit_code == 1  # 回归——退出 1
    assert "回归" in r.output


# ============================================================================
# cli.py 更深分支（--json / verbose / init 已有配置 / detect 多路径）
# ============================================================================

def test_check_json_output_branch(tmp_path, monkeypatch):
    """check --json——机器可读输出（agent 用的分支）。"""
    src = tmp_path / "src"
    src.mkdir()
    (src / "calc.py").write_text(
        "def clamp(v, lo, hi):\n"
        "    if v < lo:\n"
        "        return lo\n"
        "    if v > hi:\n"
        "        return hi\n"
        "    return v\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "trinitycode.infrastructure.llm.curl_adapter.CurlLLMAdapter",
        _StubLLMAdapter,
    )
    async def _no_prefilter(info, strategy):
        return info

    monkeypatch.setattr(
        "trinitycode.core.trinity.audit_flow.dispatch.prefilter_low_risk",
        _no_prefilter,
    )
    r = CliRunner().invoke(
        cli_main,
        ["check", str(tmp_path), "--depth", "quick", "--max-tokens", "2000",
         "--api-key", "stub-key", "--api-url", "http://stub.local/v1/chat/completions",
         "--json"],
    )
    assert r.exit_code == 0, r.output
    # JSON 分支——输出含可解析的 JSON 对象（前缀行在前，从首个 { 解析）
    idx = r.output.index("{")
    data = json.loads(r.output[idx:])
    assert "results" in data
    assert "total_files" in data


def test_run_verbose_flag(tmp_path, monkeypatch):
    """run --verbose——settings.verbose 分支（verbose 输出路径）。"""
    (tmp_path / "test_ok.py").write_text(
        "def test_ok():\n    assert True\n", encoding="utf-8",
    )
    r = CliRunner().invoke(cli_main, ["run", str(tmp_path / "test_ok.py"), "--verbose"])
    assert r.exit_code == 0, r.output
    assert "Passed: 1" in r.output  # verbose 路径正常执行


def test_detect_multiple_paths(tmp_path):
    """detect 多路径——多个源文件一起分析（组合分支）。"""
    (tmp_path / "a.py").write_text(
        "def fa(x):\n    return x + 1\n", encoding="utf-8",
    )
    (tmp_path / "b.py").write_text(
        "def fb(x):\n    return x * 2\n", encoding="utf-8",
    )
    r = CliRunner().invoke(cli_main, ["detect", str(tmp_path / "a.py"), str(tmp_path / "b.py")])
    assert r.exit_code == 0, r.output
    assert "推荐" in r.output or "配置" in r.output or "TrinityCode" in r.output


def test_audit_records_suite_covered_files(tmp_path, monkeypatch):
    """audit 跑完——套件覆盖但工具没审的文件落 suite_covered 账本行。

    覆盖率主线数据流：套件覆盖的文件记 suite_covered（status 能看到
    完整覆盖状态——工具审 + 套件覆盖，不用猜）。
    """
    pkg = tmp_path / "src" / "trinitycode"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "calc.py").write_text("def clamp(v, lo, hi):\n    return v\n", encoding="utf-8")
    # extra.py 无套件覆盖——audit 会真审它（done）
    (pkg / "extra.py").write_text("def dbl(x):\n    return x * 2\n", encoding="utf-8")
    tests = tmp_path / "tests"
    tests.mkdir()
    (tmp_path / "conftest.py").write_text(
        "import sys\nfrom pathlib import Path\n"
        "sys.path.insert(0, str(Path(__file__).parent))\n",
        encoding="utf-8",
    )
    (tests / "test_calc.py").write_text(
        "from trinitycode.calc import clamp\n\n"
        "def test_clamp():\n"
        "    assert clamp(5, 0, 10) == 5\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "trinitycode.infrastructure.llm.curl_adapter.CurlLLMAdapter",
        _StubLLMAdapter,
    )
    async def _no_prefilter(info, strategy):
        return info

    monkeypatch.setattr(
        "trinitycode.core.trinity.audit_flow.dispatch.prefilter_low_risk",
        _no_prefilter,
    )
    r = CliRunner().invoke(
        cli_main,
        ["audit", str(tmp_path), "--api-key", "stub-key",
         "--api-url", "http://stub.local/v1/chat/completions",
         "--model", "stub-model"],
    )
    assert r.exit_code == 0, r.output
    ledger = (tmp_path / ".trinitycode" / "ledger.jsonl").read_text(encoding="utf-8")
    # extra.py 没被套件覆盖——真审（done）
    assert '"status": "done"' in ledger
    # calc.py 被套件覆盖且工具没审——落 suite_covered（覆盖率主线数据流）
    suite_rows = [l for l in ledger.splitlines() if '"suite_covered"' in l]
    assert any("calc.py" in l for l in suite_rows)


# ============================================================================
# audit 命令全链路（账本驱动——落账/产物/diff 消化/跳过逻辑）
# ============================================================================

def _setup_audit_project(tmp_path, monkeypatch):
    """stub LLM + 真实项目（两个源文件）。"""
    src = tmp_path / "src"
    src.mkdir()
    (src / "calc.py").write_text(
        "def clamp(v, lo, hi):\n"
        "    if v < lo:\n"
        "        return lo\n"
        "    if v > hi:\n"
        "        return hi\n"
        "    return v\n",
        encoding="utf-8",
    )
    (src / "extra.py").write_text(
        "def double(x):\n"
        "    return x * 2\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "trinitycode.infrastructure.llm.curl_adapter.CurlLLMAdapter",
        _StubLLMAdapter,
    )
    async def _no_prefilter(info, strategy):
        return info

    monkeypatch.setattr(
        "trinitycode.core.trinity.audit_flow.dispatch.prefilter_low_risk",
        _no_prefilter,
    )
    return src


def test_audit_full_run_writes_ledger_and_products(tmp_path, monkeypatch):
    """audit 全链路——真实落账（done+token 行）+ 产物落盘 + diff 消化。"""
    _setup_audit_project(tmp_path, monkeypatch)
    r = CliRunner().invoke(
        cli_main,
        ["audit", str(tmp_path), "--api-key", "stub-key",
         "--api-url", "http://stub.local/v1/chat/completions",
         "--model", "stub-model"],
    )
    assert r.exit_code == 0, r.output
    assert "calc.py" in r.output  # 审计跑过
    # 行为断言：账本落 done 行（完成即提交）
    ledger = (tmp_path / ".trinitycode" / "ledger.jsonl").read_text(encoding="utf-8")
    assert '"status": "done"' in ledger
    # 行为断言：产物测试落盘
    assert (tmp_path / "tests" / "calc_test.py").exists()


def test_audit_limit_caps_units(tmp_path, monkeypatch):
    """--limit 1——只推进 1 个单元（预算节奏控制）。"""
    _setup_audit_project(tmp_path, monkeypatch)
    r = CliRunner().invoke(
        cli_main,
        ["audit", str(tmp_path), "--limit", "1", "--api-key", "stub-key",
         "--api-url", "http://stub.local/v1/chat/completions",
         "--model", "stub-model"],
    )
    assert r.exit_code == 0, r.output
    ledger = (tmp_path / ".trinitycode" / "ledger.jsonl").read_text(encoding="utf-8")
    # 只有一个文件被审（limit 1 = 1 个单元）
    assert '"status": "done"' in ledger
    assert ledger.count('"status": "done"') == 1


def test_audit_file_scope_single_file(tmp_path, monkeypatch):
    """--file——只审指定文件（点名范围不走套件跳过）。"""
    _setup_audit_project(tmp_path, monkeypatch)
    r = CliRunner().invoke(
        cli_main,
        ["audit", str(tmp_path), "--file", "src/extra.py", "--api-key", "stub-key",
         "--api-url", "http://stub.local/v1/chat/completions",
         "--model", "stub-model"],
    )
    assert r.exit_code == 0, r.output
    assert "指定文件" in r.output
    ledger = (tmp_path / ".trinitycode" / "ledger.jsonl").read_text(encoding="utf-8")
    # 只有 extra.py 被审（calc.py 不在范围）
    assert "extra" in ledger
    assert "calc" not in ledger


def test_audit_skips_entry_units_without_burning_llm(tmp_path, monkeypatch):
    """入口单元（click 命令）——跳过并落 skipped 账本，不烧 LLM。"""
    # 项目里放一个纯 click 命令文件
    src = tmp_path / "src"
    src.mkdir()
    (src / "cmds.py").write_text(
        "import click\n\n"
        "@click.command()\n"
        "@click.option('--n', type=int, default=1)\n"
        "def hello(n):\n"
        "    click.echo(f'hello {n}')\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "trinitycode.infrastructure.llm.curl_adapter.CurlLLMAdapter",
        _StubLLMAdapter,
    )
    async def _no_prefilter(info, strategy):
        return info

    monkeypatch.setattr(
        "trinitycode.core.trinity.audit_flow.dispatch.prefilter_low_risk",
        _no_prefilter,
    )
    r = CliRunner().invoke(
        cli_main,
        ["audit", str(tmp_path), "--api-key", "stub-key",
         "--api-url", "http://stub.local/v1/chat/completions",
         "--model", "stub-model"],
    )
    assert r.exit_code == 0, r.output
    assert "入口单元" in r.output  # 跳过理由输出
    ledger = (tmp_path / ".trinitycode" / "ledger.jsonl").read_text(encoding="utf-8")
    assert '"status": "skipped"' in ledger  # skipped 落账（不再重审）
