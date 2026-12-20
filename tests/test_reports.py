"""报告模块测试——结构报告（纯 AST）与审计报告（agent 修复清单）。"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from trinitycode.core.trinity.audit_report import (
    load_checkpoint,
    render_audit_report,
    write_audit_report,
)
from trinitycode.core.trinity.structure_report import (
    render_structure_report,
    scan_structure,
    write_structure_report,
)


# ============================================================================
# 结构报告
# ============================================================================

def _make_project(tmp_path: Path) -> Path:
    (tmp_path / "src" / "pkg").mkdir(parents=True)
    (tmp_path / "pyproject.toml").write_text("[project]\nname = 'p'\n", encoding="utf-8")
    # 普通文件
    (tmp_path / "src" / "pkg" / "small.py").write_text(
        "def add(a, b):\n    return a + b\n", encoding="utf-8")
    # 上帝文件：行数 + 函数数双超标
    (tmp_path / "src" / "pkg" / "god.py").write_text(
        "\n".join(
            f"def func_{i}(x):\n"
            "    if x is None:\n"
            "        return 0\n"
            "    if x < 0:\n"
            "        return x - 1\n"
            "    return x + 1\n"
            for i in range(40)
        ),
        encoding="utf-8",
    )
    # 上帝函数：复杂度 > 15
    (tmp_path / "src" / "pkg" / "hot.py").write_text(
        "def hot(x):\n"
        + "".join(f"    if x == {i}:\n        return {i}\n" for i in range(20))
        + "    return x\n",
        encoding="utf-8",
    )
    # 行数超标：函数少但行多（数据/常量堆积）
    (tmp_path / "src" / "pkg" / "big.py").write_text(
        "\n".join(["# filler line"] * 600), encoding="utf-8")
    # 测试文件不应计入
    (tmp_path / "src" / "pkg" / "small_test.py").write_text(
        "def test_add():\n    assert add(1, 2) == 3\n", encoding="utf-8")
    return tmp_path


def test_structure_scan_stats(tmp_path):
    result = scan_structure(_make_project(tmp_path))
    assert result["total_files"] == 4  # god/small/hot/big（small_test 被排除）
    assert result["total_functions"] >= 42
    assert "python" in result["languages"]


def test_structure_god_file_detection(tmp_path):
    result = scan_structure(_make_project(tmp_path))
    gods = {Path(g["rel"]).name: g for g in result["god_files"]}
    assert "god.py" in gods, "god.py 应被识别为上帝文件"
    assert "big.py" in gods, "big.py 应被识别为行数超标"
    assert "small.py" not in gods, "small.py 不应被标记"
    reasons = gods["god.py"]["reasons"]
    assert any("函数" in r for r in reasons), "应标记函数数超标"
    assert any("行" in r for r in gods["big.py"]["reasons"]), "应标记行数超标"


def test_structure_hot_function_detection(tmp_path):
    result = scan_structure(_make_project(tmp_path))
    names = {f["name"] for f in result["hot_functions_all"]}
    assert "hot" in names, "复杂度 >15 的函数应被标记"


def test_structure_report_markdown(tmp_path):
    result = scan_structure(_make_project(tmp_path))
    md = render_structure_report(result)
    assert "# 结构报告" in md
    assert "上帝文件" in md and "god.py" in md
    assert "上帝函数" in md and "hot" in md
    assert "拆分建议" in md


def test_structure_report_writes_file(tmp_path):
    path = write_structure_report(_make_project(tmp_path))
    assert path.exists()
    content = path.read_text(encoding="utf-8")
    assert "god.py" in content


# ============================================================================
# 审计报告
# ============================================================================

def _fake_results():
    return [
        {"file": "a.py", "rel_path": "src/a.py", "strategy": "unit",
         "passed": 3, "failed": 0, "coverage": 90.0, "error": ""},
        {"file": "b.py", "rel_path": "src/b.py", "strategy": "class",
         "passed": 5, "failed": 2, "coverage": 70.5,
         "error": "AssertionError: 业务期望 clamp(5,0,10)==5，实际返回 10"},
        {"file": "c.py", "rel_path": "src/c.py", "strategy": "mock",
         "passed": 0, "failed": 1, "coverage": 0.0,
         "error": "ImportError: cannot import name fetch"},
    ]


def test_audit_report_summary():
    md = render_audit_report(_fake_results(), project_path="/tmp/proj")
    assert "审计报告" in md
    assert "发现 bug：3" in md
    assert "2 个文件有失败测试" in md


def test_audit_report_findings_table():
    md = render_audit_report(_fake_results())
    assert "src/b.py" in md and "src/c.py" in md
    # a.py 无发现，不应出现在修复清单
    findings_section = md.split("## 修复清单")[1].split("## 逐文件详情")[0]
    assert "a.py" not in findings_section


def test_audit_report_agent_guidance():
    md = render_audit_report(_fake_results())
    assert "给修复 agent 的操作指引" in md
    assert "不要改测试文件本身" in md  # 防回归契约


def test_audit_report_writes_and_loads(tmp_path):
    results = _fake_results()
    path = write_audit_report(results, tmp_path)
    assert path.exists()
    assert "发现 bug：3" in path.read_text(encoding="utf-8")

    # checkpoint 往返
    ckpt = tmp_path / ".trinitycode" / "audit_checkpoint.json"
    ckpt.write_text(
        __import__("json").dumps(results, ensure_ascii=False),
        encoding="utf-8",
    )
    loaded = load_checkpoint(tmp_path)
    assert len(loaded) == 3
    assert loaded[1]["failed"] == 2


def test_audit_report_no_findings(tmp_path):
    md = render_audit_report([{"file": "x.py", "rel_path": "x.py", "passed": 1,
                              "failed": 0, "coverage": 100.0, "error": ""}])
    assert "没有发现" in md


# ============================================================================
# Bug 分析收获（成果不蒸发）
# ============================================================================

def test_harvest_go_analysis():
    """Go 格实测模式：模型找到 7 个 bug 但测试没写完——分析要留得住。"""
    from trinitycode.core.trinity.audit_flow.units.rules import harvest_bug_analysis

    code = (
        "package ctx\n\n"
        "// BUG-1 无条件前置换行：对新建文件也写入前导 \\n，导致首行空行。\n"
        "// BUG-2 分隔符重复：多次追加后出现连续空行。\n"
        "// 普通注释不该被收获\n"
        "func auditNewManager(t *testing.T) *Manager {\n"
        "    return &Manager{contextDir: t.TempDir()}\n"
        "}\n"
    )
    analysis = harvest_bug_analysis(code, "go")
    assert len(analysis) == 2, f"应收获 2 条分析，实际 {len(analysis)}"
    assert "无条件前置换行" in analysis[0]
    assert "分隔符重复" in analysis[1]
    assert "普通注释" not in "".join(analysis)


def test_harvest_empty_and_noise():
    from trinitycode.core.trinity.audit_flow.units.rules import harvest_bug_analysis

    assert harvest_bug_analysis("", "go") == []
    assert harvest_bug_analysis("// 太短", "go") == []  # 太短是噪音
    code = "// bug: 真实缺陷分析，长度足够\n"
    assert len(harvest_bug_analysis(code, "go")) == 1


def test_audit_report_renders_harvested_analysis():
    """收获的分析进报告——即使 0 失败测试（Go 格：测试没写完但 bug 清单留得住）。"""
    md = render_audit_report([
        {"file": "m.go", "rel_path": "src/m.go", "strategy": "module",
         "passed": 0, "failed": 0, "coverage": 0.0,
         "error": "测试代码验证失败 - 括号不配平",
         "bug_analysis": [
             "BUG-1 无条件前置换行：对新建文件也写入前导 \\n",
             "BUG-2 分隔符重复：多次追加后出现连续空行",
         ]},
    ])
    assert "收获分析：1 个文件" in md
    assert "BUG-1 无条件前置换行" in md
    assert "BUG-2 分隔符重复" in md


# ============================================================================
# 合并冲突退化（Go 格实测：helper 重名 + 签名不一致 → 独立文件）
# ============================================================================

def test_name_conflict_detection():
    from trinitycode.core.trinity.audit_flow.units.execute import (
        _has_name_conflict,
        _top_level_names,
    )

    go_code_1 = "package ctx\n\nfunc newTestManager(t *testing.T) *Manager {\n    return &Manager{}\n}\n"
    go_code_2 = "package ctx\n\nfunc newTestManager(t *testing.T) (*Manager, string) {\n    return &Manager{}, \"\"\n}\n"
    assert _has_name_conflict("go", [go_code_1, go_code_2]), "Go helper 重名应检测出冲突"
    assert not _has_name_conflict("go", [go_code_1, "package ctx\n\nfunc other() {}\n"])
    assert "newTestManager" in _top_level_names("go", go_code_1)


def test_merge_conflict_falls_back_to_per_object_files(tmp_path):
    """冲突时退化为每对象独立文件——不再合并出编译炸的单一文件。"""
    from unittest.mock import patch

    from trinitycode.core.trinity.audit_flow.units.execute import merge_and_rerun

    go_code_1 = "package ctx\n\nfunc newTestManager() {}\n"
    go_code_2 = "package ctx\n\nfunc newTestManager(x int) {}\n"
    layout = {
        "language": "go",
        "test_abs": str(tmp_path / "manager_audit_test.go"),
    }
    written: list[str] = []

    def fake_run(layout, code, file_path):
        written.append((Path(layout["test_abs"]).name, code))
        return {"passed": 1, "failed": 0, "error": "", "stdout": "", "stderr": ""}

    with patch("trinitycode.core.trinity.audit_flow.units.execute.run_tests",
                side_effect=fake_run):
        merged, result = merge_and_rerun(
            layout, [go_code_1, go_code_2], "x.go",
            obj_names=["NewManager", "Append"],
        )
    assert result["passed"] == 2  # 两个独立文件各跑一遍
    names = [n for n, _ in written]
    assert len(names) == 2, f"应写 2 个独立文件，实际 {names}"
    assert all(n != "manager_audit_test.go" for n in names), \
        "冲突时不应写合并文件"
