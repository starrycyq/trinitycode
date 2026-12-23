# === show_help ===
from click.testing import CliRunner
from trinitycode.cli import show_help

runner = CliRunner()


def test_show_help_normalization():
    # 归一化：大小写不敏感 + strip 空白，"AUDIT" 和 " audit " 都应匹配 "audit"
    expected = "范围化审计：trinitycode audit <project> [--diff] [--chain] [--dry] [--file F] [--function N] [--module M] [--limit N] [--budget T] [--skip-covered]\n  --diff 只审未审变化 / --chain 链路审查 / 单函数快审 / 文件 / 模块批量 /\n  无参=账本驱动增量推进；--budget token 预算上限；--skip-covered 跳过套件已覆盖文件"
    r1 = runner.invoke(show_help, ["AUDIT"])
    assert r1.exit_code == 0
    assert r1.output.strip() == expected
    r2 = runner.invoke(show_help, [" audit "])
    assert r2.exit_code == 0
    assert r2.output.strip() == expected


def test_show_help_unknown_command():
    # 未知命令应返回 "未知命令"
    r = runner.invoke(show_help, ["foobar"])
    assert r.exit_code == 0
    assert r.output.strip() == "未知命令"


def test_show_help_none_input():
    # None/空输入应优雅处理而非崩溃——空串经 CliRunner
    r = runner.invoke(show_help, [""])
    assert r.exit_code == 0
    assert "未知命令" in r.output

# === run ===


# === check ===


# === report ===


# === show_help ===

