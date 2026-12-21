# -*- coding: utf-8 -*-
"""账本（ledger）+ 范围选择器（audit_scope）单元测试——产品留存脊柱。"""

from pathlib import Path

from trinitycode.core.trinity.ledger import (
    append_record,
    latest_by_unit,
    ledger_path,
    load_ledger,
    object_hash,
    summarize,
    unit_id,
    unit_status,
)


def _mk_record(rel: str, obj: str, h: str, status: str = "done", **kw):
    return {
        "unit_id": unit_id(rel, obj), "file": rel, "object": obj,
        "source_hash": h, "status": status, **kw,
    }


# ===========================================================================
# 账本：追加 / 读取 / 原子性
# ===========================================================================

def test_append_and_load(tmp_path: Path):
    append_record(tmp_path, _mk_record("src/a.py", "f1", "hash1"))
    append_record(tmp_path, _mk_record("src/a.py", "f2", "hash2"))
    records = load_ledger(tmp_path)
    assert len(records) == 2
    assert records[0]["object"] == "f1"
    assert records[1]["object"] == "f2"
    assert ledger_path(tmp_path).exists()


def test_append_empty_project_no_ledger(tmp_path: Path):
    assert load_ledger(tmp_path) == []
    assert not ledger_path(tmp_path).exists()


def test_load_corrupted_line_skipped(tmp_path: Path):
    p = ledger_path(tmp_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("not json\n" + '{"unit_id": "x::y", "status": "done"}\n', encoding="utf-8")
    records = load_ledger(tmp_path)
    assert len(records) == 1  # 损坏行跳过，好行保留


def test_latest_by_unit_takes_last(tmp_path: Path):
    # 重审同一单元——旧记录不算数，取最新
    append_record(tmp_path, _mk_record("src/a.py", "f1", "old", status="error"))
    append_record(tmp_path, _mk_record("src/a.py", "f1", "new", status="done"))
    latest = latest_by_unit(load_ledger(tmp_path))
    assert latest[unit_id("src/a.py", "f1")]["source_hash"] == "new"
    assert latest[unit_id("src/a.py", "f1")]["status"] == "done"


def test_record_timestamp_auto(tmp_path: Path):
    append_record(tmp_path, _mk_record("a.py", "f", "h"))
    rec = load_ledger(tmp_path)[0]
    assert "ts" in rec  # 自动补时间戳


# ===========================================================================
# 单元状态：pending / done / stale / error / blocked
# ===========================================================================

def test_unit_status_pending():
    assert unit_status({}, "a.py", "f", "h1") == "pending"


def test_unit_status_done():
    latest = {unit_id("a.py", "f"): _mk_record("a.py", "f", "h1")}
    assert unit_status(latest, "a.py", "f", "h1") == "done"


def test_unit_status_stale_on_source_change():
    """源码变更 → stale → 重审（增量审查的基础）。"""
    latest = {unit_id("a.py", "f"): _mk_record("a.py", "f", "h1")}
    assert unit_status(latest, "a.py", "f", "h2") == "stale"


def test_unit_status_error_and_blocked():
    latest = {
        unit_id("a.py", "f1"): _mk_record("a.py", "f1", "h", status="error"),
        unit_id("a.py", "f2"): _mk_record("a.py", "f2", "h", status="blocked"),
    }
    assert unit_status(latest, "a.py", "f1", "h") == "error"
    assert unit_status(latest, "a.py", "f2", "h") == "blocked"


def test_object_hash_stable():
    assert object_hash("x=1") == object_hash("x=1")
    assert object_hash("x=1") != object_hash("x=2")
    assert object_hash("") != ""  # 空源码也有 hash（非空字符串）


def test_unit_id_backslash_normalized():
    """Windows 路径反斜杠归一——同一单元 ID 稳定。"""
    a = unit_id("src\\core\\x.py", "f")
    b = unit_id("src/core/x.py", "f")
    assert a == b


# ===========================================================================
# 汇总
# ===========================================================================

def test_summarize_counts_and_tokens(tmp_path: Path):
    append_record(tmp_path, _mk_record("a.py", "f1", "h", tokens={
        "prompt_tokens": 1000, "completion_tokens": 500, "reasoning_tokens": 200, "calls": 2}))
    append_record(tmp_path, _mk_record("a.py", "f2", "h", model="m2", tokens={
        "prompt_tokens": 2000, "completion_tokens": 1000, "reasoning_tokens": 800, "calls": 3}))
    append_record(tmp_path, _mk_record("a.py", "f3", "h", status="error"))
    s = summarize(tmp_path)
    assert s["units_done"] == 2
    assert s["units_error"] == 1
    assert s["tokens_total"] == 4500
    assert s["tokens_reasoning"] == 1000
    assert s["calls"] == 5
    assert s["by_model"].get("m2") == 1


# ===========================================================================
# 范围选择器：文件收集
# ===========================================================================

def test_collect_files_ignores_tests_and_cache(tmp_path: Path):
    (tmp_path / "src").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / ".git").mkdir()
    (tmp_path / "src" / "a.py").write_text("def f(): pass\n", encoding="utf-8")
    (tmp_path / "tests" / "b_test.py").write_text("def t(): pass\n", encoding="utf-8")
    (tmp_path / ".git" / "c.py").write_text("def g(): pass\n", encoding="utf-8")
    from trinitycode.core.trinity.audit_scope import collect_files
    files = [p.name for p in collect_files(tmp_path, None, None)]
    assert files == ["a.py"]


def test_collect_files_single_file(tmp_path: Path):
    from trinitycode.core.trinity.audit_scope import collect_files
    f = tmp_path / "x.py"
    f.write_text("def f(): pass\n", encoding="utf-8")
    files = collect_files(tmp_path, Path("x.py"), None)
    assert [p.name for p in files] == ["x.py"]


def test_iter_scope_diff_filter(tmp_path: Path):
    """--diff 模式：只处理 diff 集合里的文件，其他文件自然跳过。"""
    from trinitycode.core.trinity.audit_scope import iter_scope
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "a.py").write_text("def f(): pass\n", encoding="utf-8")
    (tmp_path / "src" / "b.py").write_text("def g(): pass\n", encoding="utf-8")
    scope = list(iter_scope(tmp_path, None, None, None, diff_files={"src/b.py"}))
    assert [Path(info.path).name for info, _, _, _ in scope] == ["b.py"]


def test_iter_scope_diff_empty_yields_nothing(tmp_path: Path):
    from trinitycode.core.trinity.audit_scope import iter_scope
    (tmp_path / "a.py").write_text("def f(): pass\n", encoding="utf-8")
    scope = list(iter_scope(tmp_path, None, None, None, diff_files=set()))
    assert scope == []


def test_iter_scope_yields_done_names(tmp_path: Path):
    """done_names 随范围一起产出——引擎产物收敛要据此保留已审对象的段。"""
    from trinitycode.core.trinity.audit_scope import iter_scope
    from trinitycode.core.trinity.ledger import append_record, object_hash
    from trinitycode.core.trinity.test_dispatcher import scan_file
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "a.py").write_text("def f(): pass\ndef g(): pass\n", encoding="utf-8")
    # source_hash 必须与 scan_file 提取的源码一致（不带尾换行）——否则判 stale
    scanned = scan_file(str(tmp_path / "src" / "a.py"))
    f_hash = object_hash(scanned.functions[0]["source"])
    append_record(tmp_path, {"unit_id": "src/a.py::f", "file": "src/a.py",
                            "object": "f", "source_hash": f_hash,
                            "status": "done"})
    scope = list(iter_scope(tmp_path, None, None, None))
    assert len(scope) == 1
    info, pending, done, skip_pref = scope[0]
    assert [o["name"] for o in pending] == ["g"]  # f 已 done——只剩 g 待审
    assert done == {"f"}
    assert skip_pref is False
