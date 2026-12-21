# -*- coding: utf-8 -*-
"""产物收敛（段级替换）测试——产物 = 当前审计输出的自洽形态。

2026-12-21 产品边界修正后的引擎行为：
- 每对象审完照样增量落盘（超时保险）
- 本轮结束时收敛：重审对象段级替换、resume/未变对象保留、源码中
  已消失的对象丢段、无标记历史内容保留为前导
- 采纳语义（产物进不进用户测试套件）完全留给用户——工具只管产物自洽

红测试先行：parse_segments / consolidate_product 尚不存在。
"""

import pytest

# ===========================================================================
# parse_segments——产物代码 → {对象名: 段代码}
# ===========================================================================


def test_parse_segments_basic():
    from trinitycode.core.trinity.audit_flow.engine import parse_segments
    code = (
        "# === func_a ===\n"
        "def test_a():\n"
        "    assert True\n"
        "\n"
        "# === func_b ===\n"
        "def test_b():\n"
        "    assert True\n"
    )
    segs = parse_segments(code)
    assert set(segs) == {"func_a", "func_b"}
    assert "def test_a():" in segs["func_a"]
    assert "def test_b():" in segs["func_b"]


def test_parse_segments_unmarked_preamble_preserved():
    """无标记的历史内容（旧版产物/手工前导）不丢——归入前导键。"""
    from trinitycode.core.trinity.audit_flow.engine import parse_segments
    code = (
        "import os\n"
        "\n"
        "# === func_a ===\n"
        "def test_a():\n"
        "    assert True\n"
    )
    segs = parse_segments(code)
    assert "__unmarked__" in segs
    assert "import os" in segs["__unmarked__"]
    assert "func_a" in segs


def test_parse_segments_empty():
    from trinitycode.core.trinity.audit_flow.engine import parse_segments
    assert parse_segments("") == {}
    assert parse_segments("no markers at all\n") == {"__unmarked__": "no markers at all\n"}


def test_parse_segments_malformed_markers():
    """畸形标记行如实处理（与 _recover_done_objects 同款正则）。

    - 无闭合 === 的行不是标记 → 归入当前段内容
    - 段名允许空格（"func_b extra" 是合法段名——与恢复解析器一致）
    """
    from trinitycode.core.trinity.audit_flow.engine import parse_segments
    code = (
        "# === func_a ===\n"
        "def test_a():\n"
        "    assert True\n"
        "# === no close\n"
        "# === \n"
        "# === func_b extra ===\n"
        "def test_b():\n"
        "    assert True\n"
    )
    segs = parse_segments(code)
    assert set(segs) == {"func_a", "func_b extra"}
    assert "no close" in segs["func_a"]  # 畸形行归入所在段，不丢


# ===========================================================================
# consolidate_product——段级替换 + 保留 + 丢弃
# ===========================================================================


def test_consolidate_replaces_reaudited_segments():
    """本轮重审的对象 → 新代码替换旧段（不再盲追加同名遮蔽）。"""
    from trinitycode.core.trinity.audit_flow.engine import consolidate_product
    existing = (
        "# === func_a ===\n"
        "def test_a_v1():\n"
        "    assert True\n"
    )
    out = consolidate_product(
        existing,
        new_segments={"func_a": "def test_a_v2():\n    assert True\n"},
        keep={"func_a"},
    )
    assert "test_a_v1" not in out  # 旧段被替换
    assert out.count("# === func_a ===") == 1  # 只有一段
    assert "test_a_v2" in out


def test_consolidate_keeps_untouched_segments():
    """resume/未变对象的段保留（增量推进不抹掉已审对象产物）。"""
    from trinitycode.core.trinity.audit_flow.engine import consolidate_product
    existing = (
        "# === func_a ===\n"
        "def test_a():\n"
        "    assert True\n"
        "\n"
        "# === func_b ===\n"
        "def test_b():\n"
        "    assert True\n"
    )
    out = consolidate_product(existing, new_segments={}, keep={"func_a", "func_b"})
    assert "test_a" in out and "test_b" in out
    assert out.count("# === func_a ===") == 1


def test_consolidate_drops_dead_segments():
    """源码中已消失的对象（旧轮次产物）→ 丢段。"""
    from trinitycode.core.trinity.audit_flow.engine import consolidate_product
    existing = (
        "# === func_a ===\n"
        "def test_a():\n"
        "    assert True\n"
        "\n"
        "# === func_gone ===\n"
        "def test_gone():\n"
        "    assert True\n"
    )
    out = consolidate_product(existing, new_segments={}, keep={"func_a"})
    assert "func_gone" not in out
    assert "test_gone" not in out
    assert "func_a" in out


def test_consolidate_mixed_round():
    """真实的增量推进场景：审 2 个新对象 + 保留 3 个旧对象 + 丢 1 个死对象。"""
    from trinitycode.core.trinity.audit_flow.engine import consolidate_product
    existing = (
        "# === old_1 ===\n"
        "def test_old_1():\n    assert True\n"
        "\n"
        "# === old_2 ===\n"
        "def test_old_2():\n    assert True\n"
        "\n"
        "# === dead ===\n"
        "def test_dead():\n    assert True\n"
    )
    out = consolidate_product(
        existing,
        new_segments={
            "new_1": "def test_new_1():\n    assert True\n",
            "new_2": "def test_new_2():\n    assert True\n",
        },
        keep={"old_1", "old_2", "new_1", "new_2"},
    )
    for name in ("old_1", "old_2", "new_1", "new_2"):
        assert f"# === {name} ===" in out
    assert "dead" not in out
    # 新对象在前（本轮审审顺序），保留对象在后
    assert out.index("# === new_1 ===") < out.index("# === old_1 ===")


def test_consolidate_preserves_unmarked_preamble():
    from trinitycode.core.trinity.audit_flow.engine import consolidate_product
    existing = (
        "import os\n"
        "\n"
        "# === func_a ===\n"
        "def test_a():\n    assert True\n"
    )
    out = consolidate_product(
        existing,
        new_segments={"func_a": "def test_a_v2():\n    assert True\n"},
        keep={"func_a"},
    )
    assert "import os" in out  # 前导保留
    assert "test_a_v2" in out


def test_consolidate_empty_existing_starts_fresh():
    from trinitycode.core.trinity.audit_flow.engine import consolidate_product
    out = consolidate_product(
        "",
        new_segments={"func_a": "def test_a():\n    assert True\n"},
        keep={"func_a"},
    )
    assert out.startswith("# === func_a ===")
    assert "test_a" in out


def test_consolidate_new_segment_overrides_keep():
    """同名对象既在本轮重审又在 keep 集合 → 新代码赢（替换语义）。"""
    from trinitycode.core.trinity.audit_flow.engine import consolidate_product
    existing = "# === func_a ===\ndef test_a_v1():\n    assert True\n"
    out = consolidate_product(
        existing,
        new_segments={"func_a": "def test_a_v2():\n    assert True\n"},
        keep={"func_a"},
    )
    assert "v1" not in out and "v2" in out


def test_consolidate_blank_segments_dropped():
    """空段（模型生成了空测试）→ 不写空段标记。"""
    from trinitycode.core.trinity.audit_flow.engine import consolidate_product
    existing = "# === func_a ===\ndef test_a():\n    assert True\n"
    out = consolidate_product(
        existing,
        new_segments={"func_b": "   \n"},
        keep={"func_a"},
    )
    assert "func_b" not in out  # 空段不落盘
    assert "func_a" in out
