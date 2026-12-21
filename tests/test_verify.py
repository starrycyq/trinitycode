# -*- coding: utf-8 -*-
"""修复验证闭环（verify）测试——红/绿分账 + 账本 verify 行。

不用 mock：产物是真实存在的微型测试文件，verify 真的起 pytest 子进程跑它们；
分类、账本对比、verify 行落盘全部走真实链路。
"""

from pathlib import Path

from trinitycode.core.trinity.ledger import append_record, latest_by_unit, load_ledger
from trinitycode.core.trinity.verify import (
    classify,
    find_products,
    last_audit_failed,
    run_verify,
)


def _mk_project(tmp: Path):
    """小项目：两个已审文件（src 布局，和本仓库同构）。

    a.py 的产物全绿；b.py 的产物有一个故意红的测试。
    产物命名与引擎一致（_unique_test_name：src 前缀剥掉）。
    """
    (tmp / "src").mkdir(parents=True)
    (tmp / "tests").mkdir()
    (tmp / "src" / "a.py").write_text("def add(x, y):\n    return x + y\n", encoding="utf-8")
    (tmp / "src" / "b.py").write_text("def sub(x, y):\n    return x - y\n", encoding="utf-8")
    # 和真实项目同构：tests/conftest.py 注入项目根，产物才能 import src 布局的源码
    (tmp / "tests" / "conftest.py").write_text(
        "import sys\nfrom pathlib import Path\n"
        "sys.path.insert(0, str(Path(__file__).parent.parent))\n",
        encoding="utf-8",
    )
    (tmp / "tests" / "a_test.py").write_text(
        "from src.a import add\n\n\ndef test_add():\n    assert add(1, 2) == 3\n",
        encoding="utf-8",
    )
    (tmp / "tests" / "b_test.py").write_text(
        "from src.b import sub\n\n\ndef test_sub_ok():\n    assert sub(3, 1) == 2\n\n"
        "def test_sub_red():\n    assert sub(3, 1) == 99\n",
        encoding="utf-8",
    )


def _audit_row(tmp: Path, rel: str, failed: int, passed: int = 5):
    """模拟审计账本行（file::* token 行，带红绿计数）。"""
    append_record(tmp, {
        "unit_id": f"{rel}::*", "file": rel, "object": "*", "source_hash": "",
        "status": "token", "passed": passed, "failed": failed,
        "tokens": {"prompt_tokens": 100, "completion_tokens": 50,
                   "reasoning_tokens": 0, "calls": 1},
        "model": "test-model",
    })


# ===========================================================================
# 产物发现（账本驱动——不靠命名猜测）
# ===========================================================================

def test_find_products_ledger_driven(tmp_path: Path):
    _mk_project(tmp_path)
    _audit_row(tmp_path, "src/a.py", 0)
    _audit_row(tmp_path, "src/b.py", 1)
    _audit_row(tmp_path, "src/c.py", 0)  # 审过但产物不存在——不认领
    # 孤儿产物：tests 里有文件但账本没审过对应源文件——不认领（不替别人背锅）
    (tmp_path / "tests" / "orphan_test.py").write_text("def test_o(): pass\n", encoding="utf-8")
    products = find_products(tmp_path)
    assert [rel for rel, _ in products] == ["src/a.py", "src/b.py"]
    assert products[0][1].name == "a_test.py"


def test_find_products_file_filter(tmp_path: Path):
    _mk_project(tmp_path)
    _audit_row(tmp_path, "src/a.py", 0)
    _audit_row(tmp_path, "src/b.py", 1)
    products = find_products(tmp_path, "src/b.py")
    assert [rel for rel, _ in products] == ["src/b.py"]
    # 绝对路径 / 反斜杠也认
    products = find_products(tmp_path, str(tmp_path / "src" / "b.py"))
    assert [rel for rel, _ in products] == ["src/b.py"]


# ===========================================================================
# 红/绿分账
# ===========================================================================

def test_run_verify_classifies_green_and_partial(tmp_path: Path):
    """a 全绿（上次 0 红→保持绿）；b 现在 1 红 < 上次 2 红→部分修复。"""
    _mk_project(tmp_path)
    _audit_row(tmp_path, "src/a.py", 0)
    _audit_row(tmp_path, "src/b.py", 2)
    results = run_verify(tmp_path)
    by_rel = {r["rel_source"]: r for r in results}
    assert by_rel["src/a.py"]["category"] == "green"
    assert by_rel["src/a.py"]["run"]["passed"] == 1
    assert by_rel["src/a.py"]["run"]["failed"] == 0
    assert by_rel["src/b.py"]["category"] == "partial"
    assert by_rel["src/b.py"]["run"]["failed"] == 1
    assert "2 → 1" in by_rel["src/b.py"]["note"]


def test_run_verify_fixed_after_repair(tmp_path: Path):
    """修复后重跑：b 的红转绿 → 修复确认（对比的基线是审计行，不是上次 verify 行）。"""
    _mk_project(tmp_path)
    _audit_row(tmp_path, "src/b.py", 1)
    # 修复前先 verify 一次（仍红）——账本里已有 verify 行
    run_verify(tmp_path)
    # 修复：把红测试的断言改对
    (tmp_path / "tests" / "b_test.py").write_text(
        "from src.b import sub\n\n\ndef test_sub():\n    assert sub(3, 1) == 2\n",
        encoding="utf-8",
    )
    results = run_verify(tmp_path)
    r = results[0]
    assert r["category"] == "fixed"
    assert "1 红全部转绿" in r["note"]


def test_run_verify_regress(tmp_path: Path):
    """绿转红 → 回归。"""
    _mk_project(tmp_path)
    _audit_row(tmp_path, "src/a.py", 0)
    (tmp_path / "tests" / "a_test.py").write_text(
        "from src.a import add\n\n\ndef test_add():\n    assert add(1, 2) == 99\n",
        encoding="utf-8",
    )
    results = run_verify(tmp_path)
    assert results[0]["category"] == "regress"
    assert "0 → 1" in results[0]["note"]


def test_run_verify_timeout_marks_result(tmp_path: Path):
    """产物超时 → 不炸、如实标注。"""
    import trinitycode.core.trinity.verify as verify_mod
    _mk_project(tmp_path)
    _audit_row(tmp_path, "src/a.py", 0)
    (tmp_path / "tests" / "a_test.py").write_text(
        "import time\n\n\ndef test_slow():\n    time.sleep(5)\n", encoding="utf-8",
    )
    old = verify_mod.TEST_TIMEOUT
    verify_mod.TEST_TIMEOUT = 1
    try:
        results = run_verify(tmp_path)
    finally:
        verify_mod.TEST_TIMEOUT = old
    assert results[0]["run"].get("timeout") is True


# ===========================================================================
# 账本 verify 行（独立 unit_id——不顶掉 token 行）
# ===========================================================================

def test_verify_row_does_not_supersede_token_row(tmp_path: Path):
    """verify 行用 file::verify 独立 unit_id——token 行仍是 file::* 的最新记录，
    status 的 token 统计不被顶掉。"""
    from trinitycode.core.trinity.ledger import summarize
    _mk_project(tmp_path)
    _audit_row(tmp_path, "src/a.py", 0)
    run_verify(tmp_path)
    latest = latest_by_unit(load_ledger(tmp_path))
    assert latest["src/a.py::*"]["status"] == "token"  # token 行还在
    assert latest["src/a.py::verify"]["status"] == "verify"  # verify 行独立
    s = summarize(tmp_path)
    assert s["tokens_total"] == 150  # token 没丢
    assert s["by_model"] == {"test-model": 1}  # verify 行无模型——不进模型分布


def test_last_audit_failed_ignores_verify_rows(tmp_path: Path):
    """对比基线只认审计行——verify 行的 failed 不当作审计结果。"""
    _mk_project(tmp_path)
    _audit_row(tmp_path, "src/a.py", 3)
    run_verify(tmp_path)  # verify 行 failed=0
    assert last_audit_failed(load_ledger(tmp_path), "src/a.py") == 3


def test_last_audit_failed_missing_counts(tmp_path: Path):
    """旧版行无红绿计数 → None（如实说明，不装 0）。"""
    _mk_project(tmp_path)
    append_record(tmp_path, {
        "unit_id": "src/a.py::*", "file": "src/a.py", "object": "*",
        "source_hash": "", "status": "token", "model": "m",
    })
    assert last_audit_failed(load_ledger(tmp_path), "src/a.py") is None


# ===========================================================================
# HOME 沙箱（产物测试不许污染真实 ~/.trinitycode）
# ===========================================================================

def test_sandboxed_env_isolates_home():
    """沙箱环境指向独立临时目录——产物测试写 Path.home() 不会碰真实配置。"""
    import os
    from trinitycode.core.trinity.local_executors import _sandboxed_env
    env = _sandboxed_env()
    real_home = os.path.expanduser("~")
    assert Path(env["USERPROFILE"]) != Path(real_home)
    assert Path(env["USERPROFILE"]).is_dir()
    assert env["HOME"] == env["USERPROFILE"]
    assert "HOMEDRIVE" not in env and "HOMEPATH" not in env


# ===========================================================================
# 分类逻辑（纯函数全分支）
# ===========================================================================

def test_classify_all_branches():
    assert classify(None, 0) == ("green", "全绿（上次审计无红绿计数——旧版行）")
    assert classify(0, 0) == ("green", "保持绿")
    assert classify(4, 0)[0] == "fixed"
    assert classify(None, 2)[0] == "red"
    assert classify(1, 3)[0] == "regress"
    assert classify(3, 1)[0] == "partial"
    assert classify(2, 2)[0] == "red"
