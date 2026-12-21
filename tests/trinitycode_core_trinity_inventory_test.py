# -*- coding: utf-8 -*-
"""inventory.py 审计产物（回归资产）。

2026-12-21 --diff 审计 63 项发现的逐项甄别后重整：
- 接受的发现：源码已修（裁决记录见 inventory.py 各函数 docstring）
- 驳回的发现：断言按裁决修正或移除，理由见各处注释
- 消除三轮审计追加造成的同名测试互相遮蔽（Python 后定义静默覆盖前定义）
"""

import errno
import hashlib
import json
import sys
import tempfile

import pytest
from pathlib import Path
from unittest.mock import patch

from trinitycode.core.trinity.inventory import (
    baseline_units,
    clear_diff,
    file_hash,
    load_inventory,
)

# --- file_hash ---
# [接受] str 路径应被接受（模块约定 str | Path）；[驳回] 完整 32 位 digest——
# 保留 [:12]：48bit 前缀在项目规模下碰撞可忽略，换格式会让存量基线 hash
# 全部失配 → --diff 误报全项目变更。格式稳定性优先（与 ledger.object_hash 一致）。


def test_file_hash_known_content_truncated():
    with tempfile.NamedTemporaryFile(delete=False, mode="wb") as f:
        f.write(b"hello world")
        path = Path(f.name)
    assert file_hash(path) == hashlib.md5(b"hello world").hexdigest()[:12]


def test_file_hash_accepts_string_path(tmp_path):
    p = tmp_path / "a.txt"
    p.write_bytes(b"hello world")
    assert file_hash(str(p)) == file_hash(p) == hashlib.md5(b"hello world").hexdigest()[:12]


def test_file_hash_missing_file_raises(tmp_path):
    # [接受] 文件不存在不静默——异常显式报错是产品原则
    missing = tmp_path / "nope.txt"
    with pytest.raises(FileNotFoundError) as exc_info:
        file_hash(missing)
    assert exc_info.value.filename is not None


def test_file_hash_raises_on_nonexistent_file_errno(tmp_path):
    with pytest.raises(OSError) as exc_info:
        file_hash(tmp_path / "nonexistent.txt")
    assert exc_info.value.errno == 2  # ENOENT


def test_file_hash_directory_raises(tmp_path):
    # [接受] 目录不静默。平台差异如实记录：Unix 抛 IsADirectoryError，
    # Windows 打开目录抛 PermissionError——同为 OSError 子类，均传播
    if sys.platform == "win32":
        with pytest.raises(PermissionError):
            file_hash(tmp_path)
    else:
        with pytest.raises(IsADirectoryError):
            file_hash(tmp_path)


def test_file_hash_permission_error_propagates(tmp_path, monkeypatch):
    # [接受] PermissionError 传播（monkeypatch 构造——Windows chmod 无效，真 chmod 不可靠）
    p = tmp_path / "secret.txt"
    p.write_bytes(b"data")

    def _boom(*args, **kwargs):
        raise PermissionError(errno.EACCES, "Permission denied", str(args[0]))

    monkeypatch.setattr(Path, "read_bytes", _boom)
    with pytest.raises(PermissionError) as exc_info:
        file_hash(p)
    assert exc_info.value.errno == errno.EACCES


def test_file_hash_none_path_raises_type_error():
    # [接受] None 违反路径类型——TypeError
    with pytest.raises(TypeError):
        file_hash(None)


def test_file_hash_empty_file(tmp_path):
    p = tmp_path / "empty.txt"
    p.write_bytes(b"")
    assert file_hash(p) == hashlib.md5(b"").hexdigest()[:12]


def test_file_hash_deterministic_and_content_sensitive(tmp_path):
    a, b, c = tmp_path / "a.txt", tmp_path / "b.txt", tmp_path / "c.txt"
    a.write_bytes(b"same")
    b.write_bytes(b"same")
    c.write_bytes(b"different")
    assert file_hash(a) == file_hash(b)
    assert file_hash(a) != file_hash(c)


def test_file_hash_binary_and_unicode_content(tmp_path):
    bin_p, uni_p = tmp_path / "bin.bin", tmp_path / "uni.txt"
    bin_p.write_bytes(bytes(range(256)))
    uni_p.write_text("héllo世界", encoding="utf-8")
    assert file_hash(bin_p) == hashlib.md5(bytes(range(256))).hexdigest()[:12]
    assert file_hash(uni_p) == hashlib.md5("héllo世界".encode("utf-8")).hexdigest()[:12]


def test_file_hash_large_file(tmp_path):
    import os
    data = os.urandom(1 << 20)
    p = tmp_path / "big.bin"
    p.write_bytes(data)
    assert file_hash(p) == hashlib.md5(data).hexdigest()[:12]


# --- load_inventory ---
def _with_inventory_file(tmp_path, content: bytes | str):
    inv_dir = tmp_path / ".trinitycode"
    inv_dir.mkdir(parents=True, exist_ok=True)
    f = inv_dir / "inventory.json"
    if isinstance(content, bytes):
        f.write_bytes(content)
    else:
        f.write_text(content, encoding="utf-8")
    return f


def test_load_inventory_returns_none_for_non_dict_json_list(tmp_path):
    # [接受] 非 dict JSON 违反 dict | None 契约——视为损坏
    _with_inventory_file(tmp_path, json.dumps([1, 2, 3]))
    assert load_inventory(tmp_path) is None


def test_load_inventory_returns_none_for_non_dict_json_number(tmp_path):
    _with_inventory_file(tmp_path, "42")
    assert load_inventory(tmp_path) is None


def test_load_inventory_returns_none_for_non_dict_json_string(tmp_path):
    _with_inventory_file(tmp_path, '"hello"')
    assert load_inventory(tmp_path) is None


def test_load_inventory_returns_none_for_non_dict_json_boolean(tmp_path):
    _with_inventory_file(tmp_path, "true")
    assert load_inventory(tmp_path) is None


def test_load_inventory_returns_none_for_null_json(tmp_path):
    _with_inventory_file(tmp_path, "null")
    assert load_inventory(tmp_path) is None


def test_load_inventory_handles_invalid_utf8(tmp_path):
    # [接受] UnicodeDecodeError 不是 OSError 子类——原实现会崩
    _with_inventory_file(tmp_path, b"\xff\xfe\x00\x01not-valid-utf8")
    assert load_inventory(tmp_path) is None


def test_load_inventory_returns_none_for_empty_file(tmp_path):
    _with_inventory_file(tmp_path, "")
    assert load_inventory(tmp_path) is None


def test_load_inventory_returns_none_when_file_not_exists(tmp_path):
    assert load_inventory(tmp_path) is None


def test_load_inventory_returns_dict_for_valid_json(tmp_path):
    expected = {"files": ["a.py", "b.py"], "count": 2}
    _with_inventory_file(tmp_path, json.dumps(expected))
    assert load_inventory(tmp_path) == expected


def test_load_inventory_returns_none_for_invalid_json(tmp_path):
    _with_inventory_file(tmp_path, "{invalid json}")
    assert load_inventory(tmp_path) is None


def test_load_inventory_directory_as_file_returns_none(tmp_path):
    (tmp_path / ".trinitycode").mkdir(parents=True, exist_ok=True)
    (tmp_path / ".trinitycode" / "inventory.json").mkdir()
    assert load_inventory(tmp_path) is None


# --- clear_diff ---
# 裁决后的输入规范化契约：
# - rels=None → 空集 no-op；字符串 → 单一路径（不拆字符）；list 与 set 同义
# - diff_files 字段同样规范化：字符串=单一路径，非法类型=空集，均不崩溃


def _with_mocked_inv(monkeypatch, inv):
    monkeypatch.setattr("trinitycode.core.trinity.inventory.load_inventory", lambda p: inv)
    saved = []
    monkeypatch.setattr(
        "trinitycode.core.trinity.inventory.save_inventory",
        lambda p, i: saved.append((p, i)),
    )
    return saved


def test_clear_diff_normal_removal(monkeypatch):
    saved = _with_mocked_inv(monkeypatch, {"diff_files": ["a.py", "b.py"]})
    clear_diff("/fake", {"a.py"})
    assert len(saved) == 1
    assert saved[0][1]["diff_files"] == ["b.py"]


def test_clear_diff_remove_all(monkeypatch):
    saved = _with_mocked_inv(monkeypatch, {"diff_files": ["a.py"]})
    clear_diff("/fake", {"a.py"})
    assert saved[0][1]["diff_files"] == []


def test_clear_diff_superset_clears_all(monkeypatch):
    saved = _with_mocked_inv(monkeypatch, {"diff_files": ["file1.py", "file2.py"]})
    clear_diff("/fake", {"file1.py", "file2.py", "file3.py"})
    assert saved[0][1]["diff_files"] == []


def test_clear_diff_rels_not_in_pending_no_save(monkeypatch):
    saved = _with_mocked_inv(monkeypatch, {"diff_files": ["a.py", "b.py"]})
    clear_diff("/fake", {"x.py", "y.py"})
    assert len(saved) == 0


def test_clear_diff_empty_rels_no_op(monkeypatch):
    saved = _with_mocked_inv(monkeypatch, {"diff_files": ["file1.py", "file2.py"]})
    clear_diff("/fake", set())
    assert len(saved) == 0


def test_clear_diff_rels_none_no_op(monkeypatch):
    # [接受] rels=None 之前 set(None) 抛 TypeError
    inv = {"diff_files": ["file1.py", "file2.py"]}
    saved = _with_mocked_inv(monkeypatch, inv)
    clear_diff("/fake", None)
    assert len(saved) == 0
    assert inv["diff_files"] == ["file1.py", "file2.py"]


def test_clear_diff_rels_is_string(monkeypatch):
    # [接受] 字符串视为单一路径（之前被拆成字符集）
    saved = _with_mocked_inv(monkeypatch, {"diff_files": ["file1.py", "file2.py"]})
    clear_diff("/fake", "file1.py")
    assert saved[0][1]["diff_files"] == ["file2.py"]


def test_clear_diff_rels_as_list(monkeypatch):
    saved = _with_mocked_inv(monkeypatch, {"diff_files": ["a.py", "b.py"]})
    clear_diff("/fake", ["a.py"])
    assert saved[0][1]["diff_files"] == ["b.py"]


def test_clear_diff_duplicate_in_diff_files(monkeypatch):
    saved = _with_mocked_inv(monkeypatch, {"diff_files": ["a.py", "a.py", "b.py"]})
    clear_diff("/fake", {"a.py"})
    assert saved[0][1]["diff_files"] == ["b.py"]


def test_clear_diff_sorted_output(monkeypatch):
    saved = _with_mocked_inv(monkeypatch, {"diff_files": ["z.py", "a.py", "m.py"]})
    clear_diff("/fake", {"z.py"})
    assert saved[0][1]["diff_files"] == ["a.py", "m.py"]


def test_clear_diff_str_project_path(monkeypatch):
    saved = _with_mocked_inv(monkeypatch, {"diff_files": ["a.py"]})
    clear_diff("/fake", {"a.py"})
    assert saved[0][1]["diff_files"] == []


def test_clear_diff_preserves_other_inventory_keys(monkeypatch):
    inv = {"diff_files": ["file1.py"], "baseline_units": {"file1.py": "abc123"},
           "last_scanned": "2024-01-01T00:00:00"}
    saved = _with_mocked_inv(monkeypatch, inv)
    clear_diff("/fake", {"file1.py"})
    assert saved[0][1]["baseline_units"] == {"file1.py": "abc123"}
    assert saved[0][1]["last_scanned"] == "2024-01-01T00:00:00"


def test_clear_diff_diff_files_none_no_op(monkeypatch):
    inv = {"diff_files": None}
    saved = _with_mocked_inv(monkeypatch, inv)
    clear_diff("/fake", {"file1.py"})
    assert len(saved) == 0
    assert inv["diff_files"] is None


def test_clear_diff_no_diff_files_key_no_op(monkeypatch):
    saved = _with_mocked_inv(monkeypatch, {})
    clear_diff("/fake", {"a.py"})
    assert len(saved) == 0


def test_clear_diff_empty_diff_files_no_op(monkeypatch):
    saved = _with_mocked_inv(monkeypatch, {"diff_files": []})
    clear_diff("/fake", {"a.py"})
    assert len(saved) == 0


def test_clear_diff_inv_none_no_save(monkeypatch):
    monkeypatch.setattr("trinitycode.core.trinity.inventory.load_inventory", lambda p: None)
    saved = []
    monkeypatch.setattr(
        "trinitycode.core.trinity.inventory.save_inventory",
        lambda p, i: saved.append((p, i)),
    )
    clear_diff("/fake", {"a.py"})
    assert len(saved) == 0


def test_clear_diff_diff_files_string_single_path(monkeypatch):
    # [接受] diff_files="a.py" 是单一路径：消化它 → []；无关路径 → no-op
    saved = _with_mocked_inv(monkeypatch, {"diff_files": "a.py"})
    clear_diff("/fake", {"a.py"})
    assert saved[0][1]["diff_files"] == []

    saved = _with_mocked_inv(monkeypatch, {"diff_files": "abc"})
    clear_diff("/fake", {"a"})
    assert len(saved) == 0  # "abc" 不因字符拆分被误消化


def test_clear_diff_diff_files_invalid_type_no_crash(monkeypatch):
    # [接受] diff_files=123 之前 set(123) 抛 TypeError——非法类型视为空
    saved = _with_mocked_inv(monkeypatch, {"diff_files": 123})
    clear_diff("/fake", {"a.py"})
    assert len(saved) == 0


# --- baseline_units ---
# 裁决后契约（多轮发现矛盾处统一）：
# - 结构畸形（非 dict 的 inv/条目、非 list 的 files/units）→ 跳过
# - 标量缺键/None → 保留条目给默认值（""/0）——[驳回] "跳过缺键条目"：
#   查询底座不因一个无关紧要字段丢掉整个文件；[驳回] 缺省值 None：统一 ""
# - complexity 必须是数值语义：None/False → 0；其余原样（[驳回] "5"→5 的
#   数字字符串转换——不发明转换规则，与 "high" 原样保留一致）


def test_baseline_units_flattens_normal_inventory():
    inv = {
        "files": [
            {"rel_path": "a.py", "file_hash": "hash_a", "units": [
                {"name": "func_a", "kind": "function", "complexity": 3},
                {"name": "ClassA", "kind": "class", "complexity": 7},
            ]},
            {"rel_path": "b.py", "file_hash": "hash_b", "units": [
                {"name": "func_b", "kind": "function", "complexity": 1},
            ]},
        ]
    }
    assert baseline_units(inv) == [
        {"rel_path": "a.py", "name": "func_a", "kind": "function",
         "complexity": 3, "file_hash": "hash_a"},
        {"rel_path": "a.py", "name": "ClassA", "kind": "class",
         "complexity": 7, "file_hash": "hash_a"},
        {"rel_path": "b.py", "name": "func_b", "kind": "function",
         "complexity": 1, "file_hash": "hash_b"},
    ]


def test_baseline_units_output_schema_strips_extra_keys_and_keeps_duplicates():
    inv = {
        "files": [
            {"rel_path": "a.py", "file_hash": "ha", "units": [
                {"name": "f", "kind": "function", "complexity": 2,
                 "docstring": "d", "start_line": 1},
                {"name": "f", "kind": "function", "complexity": 2},
            ]},
        ]
    }
    assert baseline_units(inv) == [
        {"rel_path": "a.py", "name": "f", "kind": "function",
         "complexity": 2, "file_hash": "ha"},
        {"rel_path": "a.py", "name": "f", "kind": "function",
         "complexity": 2, "file_hash": "ha"},
    ]


def test_baseline_units_file_hash_shared_between_units():
    inv = {
        "files": [
            {"rel_path": "d.py", "file_hash": "shared_hash", "units": [
                {"name": "u1", "kind": "function"},
                {"name": "u2", "kind": "class"},
            ]},
        ]
    }
    result = baseline_units(inv)
    assert result[0]["file_hash"] == result[1]["file_hash"] == "shared_hash"


def test_baseline_units_missing_scalar_keys_default_empty():
    # 缺键保留 + 默认 ""（[驳回] 跳过条目 / None 默认——理由见文件头）
    inv = {"files": [{"units": [{"kind": "func"}]}]}
    assert baseline_units(inv) == [
        {"rel_path": "", "name": "", "kind": "func", "complexity": 0, "file_hash": ""},
    ]
    inv = {"files": [{"rel_path": "a.py", "units": [{"name": "fn"}]}]}
    assert baseline_units(inv) == [
        {"rel_path": "a.py", "name": "fn", "kind": "", "complexity": 0, "file_hash": ""},
    ]
    inv = {"files": [{"rel_path": "a.py", "units": [{"name": "fn", "kind": "func"}]}]}
    assert baseline_units(inv) == [
        {"rel_path": "a.py", "name": "fn", "kind": "func", "complexity": 0, "file_hash": ""},
    ]
    inv = {"files": [{"rel_path": "a.py", "file_hash": "h1", "units": [{"name": "fn", "kind": "func"}]}]}
    assert baseline_units(inv) == [
        {"rel_path": "a.py", "name": "fn", "kind": "func", "complexity": 0, "file_hash": "h1"},
    ]


def test_baseline_units_complexity_none_defaults_zero():
    inv = {
        "files": [
            {"rel_path": "a.py", "file_hash": "h", "units": [
                {"name": "f", "kind": "function", "complexity": None},
                {"name": "g", "kind": "function", "complexity": 4},
                {"name": "h", "kind": "function"},
            ]},
        ]
    }
    assert baseline_units(inv) == [
        {"rel_path": "a.py", "name": "f", "kind": "function", "complexity": 0, "file_hash": "h"},
        {"rel_path": "a.py", "name": "g", "kind": "function", "complexity": 4, "file_hash": "h"},
        {"rel_path": "a.py", "name": "h", "kind": "function", "complexity": 0, "file_hash": "h"},
    ]


def test_baseline_units_complexity_false_becomes_zero():
    inv = {"files": [{"rel_path": "a.py", "file_hash": "h1", "units": [
        {"name": "fn", "kind": "func", "complexity": False}]}]}
    assert baseline_units(inv)[0]["complexity"] == 0


def test_baseline_units_negative_complexity_preserved():
    inv = {"files": [{"rel_path": "a.py", "file_hash": "h1", "units": [
        {"name": "fn", "kind": "func", "complexity": -5}]}]}
    assert baseline_units(inv)[0]["complexity"] == -5


def test_baseline_units_string_complexity_passed_through():
    # [驳回] 复杂度数字字符串转换——不发明转换规则（"high" 与 "5" 同等对待）
    inv = {"files": [{"rel_path": "a.py", "file_hash": "h1", "units": [
        {"name": "fn", "kind": "func", "complexity": "high"}]}]}
    assert baseline_units(inv)[0]["complexity"] == "high"


def test_baseline_units_non_dict_entries_skipped():
    inv = {
        "files": [
            None,
            "a.py",
            {"rel_path": "ok.py", "file_hash": "h",
             "units": [{"name": "f", "kind": "function"}]},
        ]
    }
    assert baseline_units(inv) == [
        {"rel_path": "ok.py", "name": "f", "kind": "function",
         "complexity": 0, "file_hash": "h"},
    ]
    inv = {"files": [{"rel_path": "a.py", "file_hash": "h", "units": [
        None, "not_a_dict", {"name": "fn", "kind": "func"}]}]}
    assert baseline_units(inv) == [
        {"rel_path": "a.py", "name": "fn", "kind": "func",
         "complexity": 0, "file_hash": "h"},
    ]


@pytest.mark.parametrize("inv", [None, {}, {"files": None}, {"files": []}, {"other": 1}])
def test_baseline_units_empty_or_missing_baseline_returns_empty(inv):
    assert baseline_units(inv) == []


def test_baseline_units_non_dict_inv_returns_empty():
    assert baseline_units("not_a_dict") == []
    assert baseline_units(None) == []


def test_baseline_units_non_list_files_returns_empty():
    assert baseline_units({"files": "not_a_list"}) == []
    assert baseline_units({"files": None}) == []


def test_baseline_units_non_list_units_returns_empty():
    inv = {"files": [{"rel_path": "a.py", "file_hash": "h", "units": "not_a_list"}]}
    assert baseline_units(inv) == []
    inv = {"files": [{"rel_path": "a.py", "file_hash": "h", "units": None}]}
    assert baseline_units(inv) == []


def test_baseline_units_file_no_units_key_returns_empty():
    inv = {"files": [{"rel_path": "a.py", "file_hash": "h1"}]}
    assert baseline_units(inv) == []

# === refresh ===
import json
from pathlib import Path
from unittest.mock import patch

import pytest

from trinitycode.core.trinity.inventory import refresh


@pytest.fixture
def tmp_project(tmp_path: Path) -> Path:
    """创建一个临时项目目录，包含一个 Python 文件。"""
    (tmp_path / "src").mkdir(parents=True)
    (tmp_path / "src" / "main.py").write_text("def main():\n    pass\n", encoding="utf-8")
    return tmp_path


def test_refresh_removed_files_dropped_from_diff(tmp_project: Path):
    # [驳回] "删除的文件应留在 diff_files"——设计裁决（2026-12-21）：
    # 删除的文件无法被审计（没有源码可审）——从未审集合移除是正确行为；
    # 删除已记入 removed 计数（账本/基线可见），不进审计工作队列。
    # 若留在 diff_files，--diff 会指向不存在的文件且永远无法消化。
    old_inv = {
        "version": 1,
        "files": [
            {"rel_path": "src/main.py", "language": "python", "file_hash": "h_old",
             "lines": 2, "units": [], "oversize": False},
        ],
        "diff_files": ["src/main.py"],
        "stats": {"total_files": 1, "total_units": 0, "total_lines": 2,
                  "languages": {"python": 1}, "god_files": [], "hot_functions": []},
    }
    # 删除 main.py，添加 util.py
    (tmp_project / "src" / "main.py").unlink()
    (tmp_project / "src" / "util.py").write_text("def helper():\n    pass\n", encoding="utf-8")

    def _hash_for(path_like):
        # main.py 已删——不出现；util.py 用新 hash
        return "h_util"

    with patch("trinitycode.core.trinity.inventory.load_inventory", return_value=old_inv), \
         patch("trinitycode.core.trinity.inventory.file_hash", side_effect=_hash_for), \
         patch("trinitycode.core.trinity.inventory.scan_file", return_value=None), \
         patch("trinitycode.core.trinity.inventory._lang_of", return_value="python"), \
         patch("trinitycode.core.trinity.inventory._units_from_info", return_value=[]), \
         patch("trinitycode.core.trinity.inventory.save_inventory") as mock_save:
        result = refresh(tmp_project)
        saved_inv = mock_save.call_args[0][1]
        # 业务逻辑（裁决后）：删除的文件从未审集合移除；新增的 util.py 进未审集合
        assert "src/main.py" not in saved_inv["diff_files"]
        assert "src/util.py" in saved_inv["diff_files"]
        assert result["removed"] == 1
        assert result["added"] == 1


def test_refresh_changed_oversize_updates_lines(tmp_project: Path):
    # Bug: 文件变化后 scan_file 返回 None（oversize），代码只更新 file_hash/units/oversize，
    # 不更新 lines——导致 lines 字段过期。build_inventory 对 oversize 文件会读行数。
    old_inv = {
        "version": 1,
        "files": [
            {"rel_path": "src/main.py", "language": "python", "file_hash": "h_old",
             "lines": 2, "units": [], "oversize": False},
        ],
        "diff_files": [],
        "stats": {"total_files": 1, "total_units": 0, "total_lines": 2,
                  "languages": {"python": 1}, "god_files": [], "hot_functions": []},
    }
    # 修改文件内容（行数增加），但 scan_file 返回 None（模拟 oversize）
    (tmp_project / "src" / "main.py").write_text(
        "def main():\n    pass\n\ndef extra():\n    pass\n\ndef more():\n    pass\n",
        encoding="utf-8",
    )

    with patch("trinitycode.core.trinity.inventory.load_inventory", return_value=old_inv), \
         patch("trinitycode.core.trinity.inventory.file_hash", return_value="h_new"), \
         patch("trinitycode.core.trinity.inventory.scan_file", return_value=None), \
         patch("trinitycode.core.trinity.inventory._lang_of", return_value="python"), \
         patch("trinitycode.core.trinity.inventory._units_from_info", return_value=[]), \
         patch("trinitycode.core.trinity.inventory.save_inventory") as mock_save:
        result = refresh(tmp_project)
        saved_inv = mock_save.call_args[0][1]
        # 业务逻辑：oversize 文件的 lines 应反映当前磁盘行数（splitlines 含空行 = 8），
        # 而非旧的 2 行
        file_entry = next(f for f in saved_inv["files"] if f["rel_path"] == "src/main.py")
        assert file_entry["lines"] == 8
        assert file_entry["oversize"] is True


def test_refresh_first_time_returns_correct_structure(tmp_project: Path):
    # 边界：首次 refresh（无基线）应建立基线，diff_files 为空，first_time=True
    with patch("trinitycode.core.trinity.inventory.build_inventory") as mock_build, \
         patch("trinitycode.core.trinity.inventory.save_inventory") as mock_save:
        mock_build.return_value = {
            "version": 1,
            "files": [
                {"rel_path": "src/main.py", "language": "python", "file_hash": "h1",
                 "lines": 2, "units": [], "oversize": False},
            ],
            "stats": {"total_files": 1, "total_units": 0, "total_lines": 2,
                      "languages": {"python": 1}, "god_files": [], "hot_functions": []},
        }
        result = refresh(tmp_project)
        assert result["first_time"] is True
        assert result["added"] == 1
        assert result["changed"] == 0
        assert result["removed"] == 0
        assert result["diff_files"] == set()
        assert result["inventory"]["diff_files"] == []
        mock_save.assert_called_once()


def test_refresh_preexisting_diff_files_preserved(tmp_project: Path):
    # 边界：已有未审 diff_files，refresh 不应吃掉它们（文档核心承诺）
    old_inv = {
        "version": 1,
        "files": [
            {"rel_path": "src/main.py", "language": "python", "file_hash": "h_old",
             "lines": 2, "units": [], "oversize": False},
        ],
        "diff_files": ["src/main.py", "src/other.py"],
        "stats": {"total_files": 1, "total_units": 0, "total_lines": 2,
                  "languages": {"python": 1}, "god_files": [], "hot_functions": []},
    }

    with patch("trinitycode.core.trinity.inventory.load_inventory", return_value=old_inv), \
         patch("trinitycode.core.trinity.inventory.file_hash", return_value="h_old"), \
         patch("trinitycode.core.trinity.inventory.scan_file", return_value=None), \
         patch("trinitycode.core.trinity.inventory._lang_of", return_value="python"), \
         patch("trinitycode.core.trinity.inventory._units_from_info", return_value=[]), \
         patch("trinitycode.core.trinity.inventory.save_inventory") as mock_save:
        result = refresh(tmp_project)
        saved_inv = mock_save.call_args[0][1]
        # 业务逻辑：未审 diff 应保留——refresh 不吃 diff
        assert "src/main.py" in saved_inv["diff_files"]
        assert "src/other.py" in saved_inv["diff_files"]
        assert result["changed"] == 0


def test_refresh_new_file_added_to_diff(tmp_project: Path):
    # 正常：新增文件应加入 diff_files 并计入 added
    old_inv = {
        "version": 1,
        "files": [
            {"rel_path": "src/main.py", "language": "python", "file_hash": "h_main",
             "lines": 2, "units": [], "oversize": False},
        ],
        "diff_files": [],
        "stats": {"total_files": 1, "total_units": 0, "total_lines": 2,
                  "languages": {"python": 1}, "god_files": [], "hot_functions": []},
    }
    (tmp_project / "src" / "util.py").write_text("def helper():\n    pass\n", encoding="utf-8")

    with patch("trinitycode.core.trinity.inventory.load_inventory", return_value=old_inv), \
         patch("trinitycode.core.trinity.inventory.file_hash", return_value="h_util"), \
         patch("trinitycode.core.trinity.inventory.scan_file", return_value=None), \
         patch("trinitycode.core.trinity.inventory._lang_of", return_value="python"), \
         patch("trinitycode.core.trinity.inventory._units_from_info", return_value=[]), \
         patch("trinitycode.core.trinity.inventory.save_inventory") as mock_save:
        result = refresh(tmp_project)
        saved_inv = mock_save.call_args[0][1]
        assert result["added"] == 1
        assert "src/util.py" in saved_inv["diff_files"]
        assert saved_inv["stats"]["total_files"] == 2


def test_refresh_changed_file_added_to_diff(tmp_project: Path):
    # 正常：文件 hash 变化应计入 changed 并加入 diff_files
    old_inv = {
        "version": 1,
        "files": [
            {"rel_path": "src/main.py", "language": "python", "file_hash": "h_old",
             "lines": 2, "units": [], "oversize": False},
        ],
        "diff_files": [],
        "stats": {"total_files": 1, "total_units": 0, "total_lines": 2,
                  "languages": {"python": 1}, "god_files": [], "hot_functions": []},
    }
    (tmp_project / "src" / "main.py").write_text("def main():\n    return 42\n", encoding="utf-8")

    with patch("trinitycode.core.trinity.inventory.load_inventory", return_value=old_inv), \
         patch("trinitycode.core.trinity.inventory.file_hash", return_value="h_new"), \
         patch("trinitycode.core.trinity.inventory.scan_file", return_value=None), \
         patch("trinitycode.core.trinity.inventory._lang_of", return_value="python"), \
         patch("trinitycode.core.trinity.inventory._units_from_info", return_value=[]), \
         patch("trinitycode.core.trinity.inventory.save_inventory") as mock_save:
        result = refresh(tmp_project)
        saved_inv = mock_save.call_args[0][1]
        assert result["changed"] == 1
        assert "src/main.py" in saved_inv["diff_files"]
        assert saved_inv["files"][0]["file_hash"] == "h_new"


def test_refresh_stats_recomputed_after_changes(tmp_project: Path):
    # 边界：stats 应在 refresh 后正确重算（total_files/units/lines/languages）
    # [驳回原始断言的原因]：原始用例用 blanket patch(file_hash, "h_util")——
    # 一刀切 mock 把 main.py 的 hash 也改成 h_util ≠ h_old → main.py 被误判 changed
    # → units 被清空 → total_units=0 而非 1。夹具缺陷，不是源码缺陷。
    old_inv = {
        "version": 1,
        "files": [
            {"rel_path": "src/main.py", "language": "python", "file_hash": "h_old",
             "lines": 2, "units": [{"name": "main", "complexity": 1}], "oversize": False},
        ],
        "diff_files": [],
        "stats": {"total_files": 1, "total_units": 1, "total_lines": 2,
                  "languages": {"python": 1}, "god_files": [], "hot_functions": []},
    }
    (tmp_project / "src" / "util.py").write_text("def helper():\n    pass\n", encoding="utf-8")

    def _hash_for(path_like):
        # main.py 保持 h_old（未变——units 保留）；util.py 用 h_util（新文件）
        p = str(path_like)
        return "h_old" if p.endswith("main.py") else "h_util"

    with patch("trinitycode.core.trinity.inventory.load_inventory", return_value=old_inv), \
         patch("trinitycode.core.trinity.inventory.file_hash", side_effect=_hash_for), \
         patch("trinitycode.core.trinity.inventory.scan_file", return_value=None), \
         patch("trinitycode.core.trinity.inventory._lang_of", return_value="python"), \
         patch("trinitycode.core.trinity.inventory._units_from_info", return_value=[]), \
         patch("trinitycode.core.trinity.inventory.save_inventory") as mock_save:
        result = refresh(tmp_project)
        saved_inv = mock_save.call_args[0][1]
        assert saved_inv["stats"]["total_files"] == 2
        assert saved_inv["stats"]["total_units"] == 1  # main.py 的 units 保留
        assert saved_inv["stats"]["total_lines"] == 4
        assert saved_inv["stats"]["languages"] == {"python": 2}

import pytest
from pathlib import Path
from unittest.mock import patch
from trinitycode.core.trinity.inventory import refresh


def test_refresh_changed_file_becoming_oversize_updates_lines():
    # Bug: 当文件变化后 scan_file 返回 None（超大文件），changed 分支只更新
    # file_hash/units/oversize，却漏更新 lines——保留旧基线的行数。
    # 业务逻辑：lines 必须反映当前磁盘内容，与文件是否可扫描无关。
    project = Path("/tmp/proj_oversize")
    project.mkdir(parents=True, exist_ok=True)
    a_py = project / "a.py"
    a_py.write_text("\n".join(f"line{i}" for i in range(20)) + "\n", encoding="utf-8")

    old_inv = {
        "version": 1,
        "files": [{
            "rel_path": "a.py", "language": "python", "file_hash": "oldhash",
            "lines": 5, "units": [{"name": "f", "complexity": 1}], "oversize": False,
        }],
        "stats": {"total_files": 1, "total_units": 1, "total_lines": 5,
                  "languages": {"python": 1}},
        "diff_files": [],
    }

    with patch("trinitycode.core.trinity.inventory.load_inventory", return_value=old_inv), \
         patch("trinitycode.core.trinity.inventory.file_hash", return_value="newhash"), \
         patch("trinitycode.core.trinity.inventory.scan_file", return_value=None), \
         patch("trinitycode.core.trinity.inventory._lang_of", return_value="python"), \
         patch("trinitycode.core.trinity.inventory._units_from_info", return_value=[]), \
         patch("trinitycode.core.trinity.inventory.save_inventory") as mock_save:
        result = refresh(project)

    # 业务期望：行数应反映 20 行的当前内容，而非旧基线的 5
    assert result["inventory"]["files"][0]["lines"] == 20
    assert result["inventory"]["files"][0]["oversize"] is True
    assert result["inventory"]["files"][0]["units"] == []
    assert result["changed"] == 1
    mock_save.assert_called_once()


def test_refresh_first_time_empty_project():
    # 边界：首日建立基线时项目无任何代码文件——added=0、diff_files 空、
    # first_time=True，且 inventory 内 diff_files 落盘为 []。
    project = Path("/tmp/proj_empty")
    project.mkdir(parents=True, exist_ok=True)

    empty_inv = {
        "version": 1, "files": [],
        "stats": {"total_files": 0, "total_units": 0, "total_lines": 0,
                  "languages": {}, "god_files": [], "hot_functions": []},
    }

    with patch("trinitycode.core.trinity.inventory.load_inventory", return_value=None), \
         patch("trinitycode.core.trinity.inventory.build_inventory", return_value=empty_inv), \
         patch("trinitycode.core.trinity.inventory.save_inventory") as mock_save:
        result = refresh(project)

    assert result["first_time"] is True
    assert result["added"] == 0
    assert result["changed"] == 0
    assert result["removed"] == 0
    assert result["diff_files"] == set()
    assert result["inventory"]["diff_files"] == []
    mock_save.assert_called_once()


def test_refresh_preserves_pending_diff_across_refresh():
    # 设计承诺：diff_files = "尚未被审计的变化"，refresh 不得吃掉已存在的
    # 未审 diff。a.py 已在 diff_files 中且本次 hash 未变——refresh 后必须
    # 仍在 diff_files 中，否则 status→audit --diff 链路断裂。
    project = Path("/tmp/proj_diff")
    project.mkdir(parents=True, exist_ok=True)
    a_py = project / "a.py"
    a_py.write_text("x = 1\n", encoding="utf-8")

    old_inv = {
        "version": 1,
        "files": [{
            "rel_path": "a.py", "language": "python", "file_hash": "samehash",
            "lines": 1, "units": [], "oversize": False,
        }],
        "stats": {"total_files": 1, "total_units": 0, "total_lines": 1,
                  "languages": {"python": 1}},
        "diff_files": ["a.py"],  # 未审计的待消化变化
    }

    with patch("trinitycode.core.trinity.inventory.load_inventory", return_value=old_inv), \
         patch("trinitycode.core.trinity.inventory.file_hash", return_value="samehash"), \
         patch("trinitycode.core.trinity.inventory._lang_of", return_value="python"), \
         patch("trinitycode.core.trinity.inventory._units_from_info", return_value=[]), \
         patch("trinitycode.core.trinity.inventory.save_inventory") as mock_save:
        result = refresh(project)

    # hash 未变 → 不算 changed/added/removed，但 a.py 仍须留在未审集合
    assert "a.py" in result["diff_files"]
    assert result["changed"] == 0
    assert result["added"] == 0
    assert result["removed"] == 0
    assert result["inventory"]["diff_files"] == ["a.py"]
    mock_save.assert_called_once()
