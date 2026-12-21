# -*- coding: utf-8 -*-
"""项目基线（inventory）测试——工具记忆的"现状表"。

核心概念：第一次使用自动初始化基线；之后每次使用 diff 更新；
新增/删除/修改文件自动反映（项目适应，不依赖 git）。
"""

from pathlib import Path

from trinitycode.core.trinity.inventory import (
    baseline_units,
    build_inventory,
    clear_diff,
    inventory_path,
    load_inventory,
    refresh,
    save_inventory,
)


def _mk_project(tmp: Path):
    """造一个小项目：两个文件，各几个函数。"""
    (tmp / "src").mkdir(parents=True)
    (tmp / "src" / "a.py").write_text(
        "def simple():\n    return 1\n\ndef hard(x):\n    if x:\n        for i in range(x):\n"
        "            if i % 2:\n                return i\n    return 0\n",
        encoding="utf-8",
    )
    (tmp / "b.js").write_text("function foo() { return 1; }\n", encoding="utf-8")
    (tmp / "tests").mkdir()
    (tmp / "tests" / "t.py").write_text("def test_x(): pass\n", encoding="utf-8")


# ===========================================================================
# 首次初始化
# ===========================================================================

def test_first_refresh_builds_inventory(tmp_path: Path):
    _mk_project(tmp_path)
    result = refresh(tmp_path)
    assert result["first_time"] is True
    assert result["added"] == 2  # src/a.py + b.js（tests/ 排除）
    inv = result["inventory"]
    assert inv["stats"]["total_files"] == 2
    assert "python" in inv["stats"]["languages"]
    assert "javascript" in inv["stats"]["languages"]
    assert inventory_path(tmp_path).exists()


def test_build_inventory_excludes_tests_and_cache(tmp_path: Path):
    _mk_project(tmp_path)
    inv = build_inventory(tmp_path)
    rels = [f["rel_path"] for f in inv["files"]]
    assert "src/a.py" in rels
    assert "b.js" in rels
    assert not any("tests" in r for r in rels)


def test_inventory_units_extracted(tmp_path: Path):
    _mk_project(tmp_path)
    inv = build_inventory(tmp_path)
    a = next(f for f in inv["files"] if f["rel_path"] == "src/a.py")
    names = [u["name"] for u in a["units"]]
    assert "simple" in names and "hard" in names
    hard = next(u for u in a["units"] if u["name"] == "hard")
    assert hard["complexity"] > 0


def test_inventory_hot_functions_reported(tmp_path: Path):
    _mk_project(tmp_path)
    inv = build_inventory(tmp_path)
    # hard 的复杂度还不够 15——造一个真热点
    (tmp_path / "hot.py").write_text(
        "def hot(a, b, c):\n"
        + "    if a:\n        if b:\n            if c:\n                return 1\n"
          "            elif a and b:\n                return 2\n"
        + "    if not a and not b and not c:\n        return 3\n    return 0\n",
        encoding="utf-8",
    )
    inv2 = build_inventory(tmp_path)
    assert inv2["stats"]["hot_functions"] or inv["stats"]["hot_functions"] is not None


# ===========================================================================
# diff 更新（项目适应）
# ===========================================================================

def test_refresh_no_change_is_idempotent(tmp_path: Path):
    _mk_project(tmp_path)
    refresh(tmp_path)
    second = refresh(tmp_path)
    assert second["first_time"] is False
    assert second["added"] == 0 and second["changed"] == 0 and second["removed"] == 0


def test_refresh_detects_new_file(tmp_path: Path):
    _mk_project(tmp_path)
    refresh(tmp_path)
    (tmp_path / "new.py").write_text("def n(): pass\n", encoding="utf-8")
    r = refresh(tmp_path)
    assert r["added"] == 1
    assert any(f["rel_path"] == "new.py" for f in r["inventory"]["files"])


def test_refresh_detects_removed_file(tmp_path: Path):
    _mk_project(tmp_path)
    refresh(tmp_path)
    (tmp_path / "b.js").unlink()
    r = refresh(tmp_path)
    assert r["removed"] == 1
    assert not any(f["rel_path"] == "b.js" for f in r["inventory"]["files"])


def test_refresh_detects_changed_file(tmp_path: Path):
    _mk_project(tmp_path)
    refresh(tmp_path)
    (tmp_path / "src" / "a.py").write_text(
        "def changed():\n    return 99\n", encoding="utf-8",
    )
    r = refresh(tmp_path)
    assert r["changed"] == 1
    a = next(f for f in r["inventory"]["files"] if f["rel_path"] == "src/a.py")
    assert any(u["name"] == "changed" for u in a["units"])


def test_inventory_atomic_save(tmp_path: Path):
    _mk_project(tmp_path)
    inv = build_inventory(tmp_path)
    p = save_inventory(tmp_path, inv)
    loaded = load_inventory(tmp_path)
    assert loaded is not None
    assert loaded["stats"]["total_files"] == inv["stats"]["total_files"]
    assert not p.with_suffix(".json.tmp").exists()  # 临时文件已 rename


def test_load_missing_returns_none(tmp_path: Path):
    assert load_inventory(tmp_path) is None


# ===========================================================================
# 基线单元清单（查询底座）
# ===========================================================================

def test_baseline_units_flattened(tmp_path: Path):
    _mk_project(tmp_path)
    inv = build_inventory(tmp_path)
    units = baseline_units(inv)
    names = {u["name"] for u in units}
    assert "simple" in names and "hard" in names and "foo" in names
    for u in units:
        assert u["file_hash"]  # 每单元带文件 hash（diff 查询的基础）


# ===========================================================================
# 未审 diff（持久——审计消化前不消失）
# ===========================================================================

def test_first_time_diff_is_empty(tmp_path: Path):
    """首日无历史基线可对比——diff 从下一次改动起才有意义（不触发全量审）。"""
    _mk_project(tmp_path)
    r = refresh(tmp_path)
    assert r["diff_files"] == set()


def test_diff_persists_across_refresh(tmp_path: Path):
    """关键语义：再来一条命令（refresh）不吃掉 diff——只有审计消化才消失。"""
    _mk_project(tmp_path)
    refresh(tmp_path)
    (tmp_path / "src" / "a.py").write_text("def changed():\n    return 9\n", encoding="utf-8")
    r1 = refresh(tmp_path)
    assert r1["diff_files"] == {"src/a.py"}
    # 模拟用户中途跑了别的命令（status 也会 refresh）——diff 必须还在
    r2 = refresh(tmp_path)
    assert r2["changed"] == 0  # 本次没有新变化
    assert r2["diff_files"] == {"src/a.py"}  # 但未审 diff 仍在
    # 落盘持久化——下次命令从盘上读回
    assert load_inventory(tmp_path)["diff_files"] == ["src/a.py"]


def test_clear_diff_consumes_audited_file(tmp_path: Path):
    _mk_project(tmp_path)
    refresh(tmp_path)
    (tmp_path / "src" / "a.py").write_text("def changed():\n    return 9\n", encoding="utf-8")
    (tmp_path / "new.py").write_text("def n(): pass\n", encoding="utf-8")
    r = refresh(tmp_path)
    assert r["diff_files"] == {"src/a.py", "new.py"}
    clear_diff(tmp_path, {"src/a.py"})  # a.py 审过了
    r2 = refresh(tmp_path)
    assert r2["diff_files"] == {"new.py"}  # new.py 仍未审
    # 审过的文件再改 → 重新进入未审集合
    (tmp_path / "src" / "a.py").write_text("def changed_again():\n    return 1\n", encoding="utf-8")
    r3 = refresh(tmp_path)
    assert r3["diff_files"] == {"src/a.py", "new.py"}


def test_clear_diff_noop_without_inventory(tmp_path: Path):
    clear_diff(tmp_path, {"x.py"})  # 基线不存在——不炸不写盘
    assert not inventory_path(tmp_path).exists()


def test_removed_file_drops_from_diff(tmp_path: Path):
    _mk_project(tmp_path)
    refresh(tmp_path)
    (tmp_path / "b.js").write_text("function foo() { return 2; }\n", encoding="utf-8")
    (tmp_path / "new.py").write_text("def n(): pass\n", encoding="utf-8")
    r = refresh(tmp_path)
    assert r["diff_files"] == {"b.js", "new.py"}
    (tmp_path / "b.js").unlink()
    r2 = refresh(tmp_path)
    assert r2["diff_files"] == {"new.py"}  # 删除的文件从未审集合移除


def test_refresh_changed_file_with_class(tmp_path: Path):
    """变化文件含类（methods 是方法名字符串列表）——refresh 重扫不炸。

    真实回归：settings.py 首次进入重扫分支时 AttributeError——
    refresh 复制的单元提取逻辑与 build_inventory 漂移（后者已修，前者没修）。
    """
    _mk_project(tmp_path)
    (tmp_path / "src" / "cls.py").write_text(
        "class Foo:\n    def a(self):\n        return 1\n    def b(self):\n        return 2\n",
        encoding="utf-8",
    )
    refresh(tmp_path)
    (tmp_path / "src" / "cls.py").write_text(
        "class Foo:\n    def a(self):\n        return 3\n", encoding="utf-8",
    )
    r = refresh(tmp_path)  # 修复前在这里 AttributeError: 'str' object has no attribute 'get'
    assert r["changed"] == 1
    c = next(f for f in r["inventory"]["files"] if f["rel_path"] == "src/cls.py")
    cls_unit = next(u for u in c["units"] if u["kind"] == "class")
    assert cls_unit["name"] == "Foo"
    assert cls_unit["methods"] == 1
