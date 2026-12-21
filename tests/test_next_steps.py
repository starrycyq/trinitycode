# -*- coding: utf-8 -*-
"""指路（next steps）测试——账本状态 → 下一步建议。

纯函数单测：优先级排序（stale → 红 → pending → diff → 完成）、
top-3 截断、verify 清红、全清态。
"""

from trinitycode.core.trinity.next_steps import suggest_next_steps


# ===========================================================================
# 优先级：stale 最优先（源码变了，产物过时）
# ===========================================================================

def test_stale_first_priority():
    suggestions = suggest_next_steps(
        stale_files=["src/a.py", "src/b.py"],
        red_files=["src/c.py"],
        pending_by_file={"src/d.py": 5},
        diff_pending_files=[],
    )
    assert len(suggestions) == 3  # stale + 红 + pending
    assert suggestions[0].startswith("下一步: 2 个文件源码已变")
    assert "audit --diff 重审" in suggestions[0]
    assert "src/a.py" in suggestions[0] and "src/b.py" in suggestions[0]


def test_stale_top3_truncation():
    stale = [f"src/f{i}.py" for i in range(5)]
    suggestions = suggest_next_steps(stale, [], {}, [])
    assert "等 5 个" in suggestions[0]  # 超 3 个截断 + 总数
    assert "src/f0.py" in suggestions[0] and "src/f3.py" not in suggestions[0]


# ===========================================================================
# 红产物（修复闭环入口）
# ===========================================================================

def test_red_files_second_priority():
    suggestions = suggest_next_steps(
        stale_files=[],
        red_files=["tests/trinitycode_x_test.py"],
        pending_by_file={},
        diff_pending_files=[],
    )
    assert len(suggestions) == 1
    assert "verify 查看，修完转绿" in suggestions[0]


def test_red_cleared_after_verify():
    """verify 确认修复后红消失——账本 verify 行 failed=0 覆盖审计行，
    red_files 为空 → 不出现红建议（红判定与 status 红绿计数同源）。"""
    # 调用方（status）从账本推导 red_files：verify 行 failed=0 → 不在列表
    # 这里直接验证纯函数行为：red_files 空 = 无红建议
    suggestions = suggest_next_steps([], [], {"src/a.py": 3}, [])
    assert not any("红" in s for s in suggestions)


# ===========================================================================
# pending（增量推进主体）
# ===========================================================================

def test_pending_ranked_by_count():
    suggestions = suggest_next_steps(
        stale_files=[],
        red_files=[],
        pending_by_file={
            "src/small.py": 2,
            "src/big.py": 20,
            "src/mid.py": 7,
        },
        diff_pending_files=[],
    )
    assert len(suggestions) == 1
    line = suggestions[0]
    assert "audit 增量推进 29 个待审单元" in line
    assert line.index("src/big.py") < line.index("src/mid.py") < line.index("src/small.py")


def test_pending_uncovered_files_ranked_first():
    """未覆盖文件优先（审计高价值区）——即使单元数少也排在已覆盖文件前。"""
    suggestions = suggest_next_steps(
        stale_files=[],
        red_files=[],
        pending_by_file={
            "src/covered_big.py": 20,   # 已覆盖——套件测过，审计补强
            "src/uncovered_small.py": 2,  # 未覆盖——套件没测过，高优先
        },
        diff_pending_files=[],
        covered_files={"src/covered_big.py"},
    )
    line = suggestions[0]
    assert line.index("src/uncovered_small.py") < line.index("src/covered_big.py")


def test_pending_top3_truncation():
    pending = {f"src/f{i}.py": i + 1 for i in range(5)}
    suggestions = suggest_next_steps([], [], pending, [])
    assert "等" not in suggestions[0] or "src/f4.py" in suggestions[0]
    # 5 个文件全列出（top 3 截断只截断 stale/红/diff——pending 给 top3）
    assert suggestions[0].count("src/") == 3


# ===========================================================================
# diff 未消化（新增文件等）
# ===========================================================================

def test_diff_pending_without_stale():
    """stale 已提示 --diff；无 stale 时 diff 单独提示（新增文件场景）。"""
    suggestions = suggest_next_steps(
        stale_files=[],
        red_files=[],
        pending_by_file={},
        diff_pending_files=["src/new1.py", "src/new2.py"],
    )
    assert len(suggestions) == 1
    assert "2 个未审变化/新增文件待消化" in suggestions[0]


def test_diff_not_shown_when_stale_present():
    """stale 在场时 diff 建议不重复出现（stale 的建议就是 --diff）。"""
    suggestions = suggest_next_steps(
        stale_files=["src/a.py"],
        red_files=[],
        pending_by_file={},
        diff_pending_files=["src/new.py"],
    )
    assert not any("未审变化/新增文件待消化" in s for s in suggestions)


# ===========================================================================
# 全清
# ===========================================================================

def test_all_clear():
    suggestions = suggest_next_steps([], [], {}, [])
    assert len(suggestions) == 1
    assert "全部完成" in suggestions[0]
    assert "采纳" in suggestions[0]


def test_all_priority_order():
    """四级同时在场——顺序稳定：stale → 红 → pending → diff。"""
    suggestions = suggest_next_steps(
        stale_files=["s.py"],
        red_files=["r.py"],
        pending_by_file={"p.py": 1},
        diff_pending_files=["d.py"],
    )
    assert len(suggestions) == 3  # diff 被 stale 抑制
    assert "源码已变" in suggestions[0]
    assert "红测试" in suggestions[1]
    assert "增量推进" in suggestions[2]
