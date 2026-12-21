import errno
import hashlib
import os

import pytest
from pathlib import Path

from trinitycode.core.trinity.inventory import file_hash


def test_file_hash_returns_full_md5_digest(tmp_path):
    # Bug: 返回值被 [:12] 截断为 12 个字符。业务逻辑是"整文件 hash"，
    # 应返回完整 32 字符 hexdigest；48bit 前缀碰撞概率高，基线 diff 会误判。
    p = tmp_path / "a.txt"
    p.write_bytes(b"hello world")
    result = file_hash(p)
    assert result == hashlib.md5(b"hello world").hexdigest()
    assert len(result) == 32


def test_file_hash_accepts_string_path(tmp_path):
    # Bug: 注解声明 path: Path，但业务逻辑上路径既可以是 Path 也可以是 str。
    # 当前 str 路径会抛 AttributeError（str 无 read_bytes），应自动转换。
    p = tmp_path / "a.txt"
    p.write_bytes(b"hello world")
    result = file_hash(str(p))
    assert result == hashlib.md5(b"hello world").hexdigest()


def test_file_hash_missing_file_raises(tmp_path):
    # Bug: 文件不存在时当前返回 ""，业务逻辑应抛 FileNotFoundError 让调用方感知。
    missing = tmp_path / "nope.txt"
    with pytest.raises(FileNotFoundError) as exc_info:
        file_hash(missing)
    assert isinstance(exc_info.value, FileNotFoundError)
    assert exc_info.value.filename is not None


def test_file_hash_directory_raises(tmp_path):
    # Bug: 传入目录时当前返回 ""，业务逻辑应抛 IsADirectoryError。
    with pytest.raises(IsADirectoryError) as exc_info:
        file_hash(tmp_path)
    assert isinstance(exc_info.value, IsADirectoryError)


def test_file_hash_permission_error_propagates(tmp_path, monkeypatch):
    # Bug: PermissionError 被吞掉返回 ""，业务逻辑应向上传播。
    p = tmp_path / "secret.txt"
    p.write_bytes(b"data")

    def _boom(*args, **kwargs):
        raise PermissionError(errno.EACCES, "Permission denied", str(args[0]))

    monkeypatch.setattr(Path, "read_bytes", _boom)
    with pytest.raises(PermissionError) as exc_info:
        file_hash(p)
    assert isinstance(exc_info.value, PermissionError)
    assert exc_info.value.errno == errno.EACCES


def test_file_hash_empty_file(tmp_path):
    # 边界：空文件 hash 应为 md5(b"") 的完整 hexdigest。
    p = tmp_path / "empty.txt"
    p.write_bytes(b"")
    result = file_hash(p)
    assert result == hashlib.md5(b"").hexdigest()
    assert len(result) == 32


def test_file_hash_deterministic_and_content_sensitive(tmp_path):
    # 边界：相同内容相同 hash，不同内容不同 hash。
    a = tmp_path / "a.txt"
    b = tmp_path / "b.txt"
    c = tmp_path / "c.txt"
    a.write_bytes(b"same")
    b.write_bytes(b"same")
    c.write_bytes(b"different")
    assert file_hash(a) == file_hash(b)
    assert file_hash(a) != file_hash(c)


def test_file_hash_binary_and_unicode_content(tmp_path):
    # 边界：二进制与 unicode 内容均按字节 hash。
    bin_p = tmp_path / "bin.bin"
    uni_p = tmp_path / "uni.txt"
    bin_p.write_bytes(bytes(range(256)))
    uni_p.write_text("héllo世界", encoding="utf-8")
    assert file_hash(bin_p) == hashlib.md5(bytes(range(256))).hexdigest()
    assert file_hash(uni_p) == hashlib.md5("héllo世界".encode("utf-8")).hexdigest()


def test_file_hash_large_file(tmp_path):
    # 边界：大文件 hash 必须覆盖全部字节（业务逻辑：整文件 hash）。
    data = os.urandom(1 << 20)
    p = tmp_path / "big.bin"
    p.write_bytes(data)
    assert file_hash(p) == hashlib.md5(data).hexdigest()


def test_file_hash_none_path_raises_type_error():
    # 边界/类型混淆：传入 None 违反 path: Path 注解，业务逻辑应抛 TypeError。
    with pytest.raises(TypeError) as exc_info:
        file_hash(None)
    assert isinstance(exc_info.value, TypeError)

import hashlib
import os
import tempfile
import pytest
from pathlib import Path
from trinitycode.core.trinity.inventory import file_hash


def test_file_hash_known_content():
    # 验证 file_hash 对已知内容返回正确的截断 MD5
    with tempfile.NamedTemporaryFile(delete=False, mode='wb') as f:
        f.write(b"hello world")
        path = Path(f.name)
    expected = hashlib.md5(b"hello world").hexdigest()[:12]
    assert file_hash(path) == expected


def test_file_hash_empty_file():
    # 空文件应返回 d41d8cd98f00（md5 of empty bytes truncated），而非空字符串
    with tempfile.NamedTemporaryFile(delete=False, mode='wb') as f:
        path = Path(f.name)
    expected = hashlib.md5(b"").hexdigest()[:12]
    assert file_hash(path) == expected


def test_file_hash_large_file():
    # 大文件（1MB）整文件 hash，截断前 12 位与 md5 计算一致
    content = b"x" * (1024 * 1024)
    with tempfile.NamedTemporaryFile(delete=False, mode='wb') as f:
        f.write(content)
        path = Path(f.name)
    expected = hashlib.md5(content).hexdigest()[:12]
    assert file_hash(path) == expected


def test_file_hash_missing_file_should_raise():
    # Bug: OSError 被吞掉返回 ""，业务逻辑：文件不存在应抛 FileNotFoundError
    raised = None
    try:
        file_hash(Path("/nonexistent/path/file.txt"))
    except BaseException as e:
        raised = e
    assert isinstance(raised, FileNotFoundError)


def test_file_hash_should_return_full_digest():
    # Bug: 截断到 12 字符（48 bit）大幅增加碰撞概率，基线 diff 会误判相同 hash
    # 业务逻辑：应返回完整 32 字符 MD5 hex digest 保证唯一性
    with tempfile.NamedTemporaryFile(delete=False, mode='wb') as f:
        f.write(b"test content for hash")
        path = Path(f.name)
    result = file_hash(path)
    assert len(result) == 32


def test_file_hash_directory_should_raise():
    # Bug: 传入目录时 read_bytes 抛 IsADirectoryError 被 OSError 捕获后返回 ""
    # 业务逻辑：应抛出 IsADirectoryError 而非静默返回空字符串
    with tempfile.TemporaryDirectory() as tmpdir:
        raised = None
        try:
            file_hash(Path(tmpdir))
        except BaseException as e:
            raised = e
        assert isinstance(raised, IsADirectoryError)


def test_file_hash_accepts_string_path():
    # Bug: 签名仅标注 Path，同模块 inventory_path/build_inventory 等均接受 str | Path；
    # 传 str 时 path.read_bytes 不存在抛 AttributeError，业务逻辑应与模块约定一致接受 str
    with tempfile.NamedTemporaryFile(delete=False, mode='wb') as f:
        f.write(b"string path content")
        p = f.name
    expected = hashlib.md5(b"string path content").hexdigest()
    assert file_hash(p) == expected


def test_file_hash_permission_denied_should_raise():
    # Bug: PermissionError（OSError 子类）被吞掉返回 ""，业务逻辑：无权限读取应抛 PermissionError
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        pytest.skip("root 下 chmod 无效，无法构造无权限场景")
    with tempfile.NamedTemporaryFile(delete=False, mode='wb') as f:
        f.write(b"secret content")
        p = Path(f.name)
    os.chmod(p, 0o000)
    try:
        raised = None
        try:
            file_hash(p)
        except BaseException as e:
            raised = e
        assert isinstance(raised, PermissionError)
    finally:
        os.chmod(p, 0o644)


def test_file_hash_same_content_same_hash():
    # 边界：hash 是内容指纹——不同路径、相同内容应得到相同 hash（基线 diff 依赖此语义）
    content = b"deterministic content"
    with tempfile.TemporaryDirectory() as tmpdir:
        p1 = Path(tmpdir) / "a.py"
        p2 = Path(tmpdir) / "b.py"
        p1.write_bytes(content)
        p2.write_bytes(content)
        h1 = file_hash(p1)
        h2 = file_hash(p2)
    assert h1 == h2
    assert h1 == hashlib.md5(content).hexdigest()

import hashlib
import pytest
from pathlib import Path
from trinitycode.core.trinity.inventory import file_hash


def test_file_hash_returns_full_32_char_digest(tmp_path):
    # Bug: 函数将 MD5 hexdigest 截断为前 12 字符，但业务逻辑"整文件 hash"应返回完整 32 字符
    # 截断使碰撞概率从 2^128 升至约 2^48，严重削弱基线 diff 的可靠性
    content = b"audit baseline content for truncation test"
    p = tmp_path / "test.txt"
    p.write_bytes(content)
    result = file_hash(p)
    expected = hashlib.md5(content).hexdigest()  # 32 chars
    assert result == expected  # 业务期望：完整 32 字符，非截断的 12 字符


def test_file_hash_accepts_string_path(tmp_path):
    # Bug: 类型注解为 Path 但未做 str→Path 转换，传入 str 时 read_bytes() 抛 AttributeError
    # 业务逻辑应兼容 str 和 Path 两种输入类型
    content = b"string path compatibility test"
    p = tmp_path / "test.txt"
    p.write_bytes(content)
    result = file_hash(str(p))
    expected = hashlib.md5(content).hexdigest()
    assert result == expected  # 业务期望：str 路径也能正常工作


def test_file_hash_raises_on_nonexistent_file(tmp_path):
    # Bug: 文件不存在时吞掉 OSError 返回空字符串 ""，业务逻辑应让 OSError 传播
    # 空字符串会被基线 diff 误认为"文件未变化"，造成假阴性
    nonexistent = tmp_path / "nonexistent.txt"
    with pytest.raises(OSError) as exc_info:
        file_hash(nonexistent)
    assert exc_info.value.errno == 2  # ENOENT：强断言验证具体错误状态，而非静默返回 ""



import json
import pytest
from pathlib import Path
from unittest.mock import patch
from trinitycode.core.trinity.inventory import load_inventory


def test_load_inventory_returns_none_for_non_dict_json_list(tmp_path):
    # Bug: load_inventory doesn't validate that parsed JSON is a dict.
    # If the file contains a JSON array (valid JSON but not a dict),
    # the function returns the list instead of None, violating the
    # dict[str, Any] | None return type contract.
    inv_file = tmp_path / "inventory.json"
    inv_file.write_text(json.dumps([1, 2, 3]), encoding="utf-8")
    with patch("trinitycode.core.trinity.inventory.inventory_path", return_value=inv_file):
        result = load_inventory(tmp_path)
    assert result is None  # Business logic: non-dict JSON should return None


def test_load_inventory_returns_none_for_non_dict_json_number(tmp_path):
    # Bug: JSON number is valid JSON but not a dict; function returns int
    # instead of None, violating the return type contract.
    inv_file = tmp_path / "inventory.json"
    inv_file.write_text("42", encoding="utf-8")
    with patch("trinitycode.core.trinity.inventory.inventory_path", return_value=inv_file):
        result = load_inventory(tmp_path)
    assert result is None  # Business logic: non-dict JSON should return None


def test_load_inventory_returns_none_for_non_dict_json_string(tmp_path):
    # Bug: JSON string is valid JSON but not a dict; function returns str
    # instead of None, violating the return type contract.
    inv_file = tmp_path / "inventory.json"
    inv_file.write_text('"hello"', encoding="utf-8")
    with patch("trinitycode.core.trinity.inventory.inventory_path", return_value=inv_file):
        result = load_inventory(tmp_path)
    assert result is None  # Business logic: non-dict JSON should return None


def test_load_inventory_returns_none_for_non_dict_json_boolean(tmp_path):
    # Bug: JSON boolean is valid JSON but not a dict; function returns bool
    # instead of None, violating the return type contract.
    inv_file = tmp_path / "inventory.json"
    inv_file.write_text("true", encoding="utf-8")
    with patch("trinitycode.core.trinity.inventory.inventory_path", return_value=inv_file):
        result = load_inventory(tmp_path)
    assert result is None  # Business logic: non-dict JSON should return None


def test_load_inventory_handles_invalid_utf8(tmp_path):
    # Bug: UnicodeDecodeError is not caught by the except clause.
    # UnicodeDecodeError is a subclass of ValueError, not OSError,
    # so invalid UTF-8 bytes cause an unhandled exception instead of
    # returning None as the business logic expects.
    inv_file = tmp_path / "inventory.json"
    inv_file.write_bytes(b"\xff\xfe\x00")  # invalid UTF-8 bytes
    with patch("trinitycode.core.trinity.inventory.inventory_path", return_value=inv_file):
        result = load_inventory(tmp_path)
    assert result is None  # Business logic: encoding errors should return None


def test_load_inventory_returns_none_for_empty_file(tmp_path):
    # Edge case: empty file → JSONDecodeError → None (correct behavior)
    inv_file = tmp_path / "inventory.json"
    inv_file.write_text("", encoding="utf-8")
    with patch("trinitycode.core.trinity.inventory.inventory_path", return_value=inv_file):
        result = load_inventory(tmp_path)
    assert result is None


def test_load_inventory_returns_none_when_file_not_exists(tmp_path):
    # Edge case: file doesn't exist → None (correct behavior)
    inv_file = tmp_path / "nonexistent.json"
    with patch("trinitycode.core.trinity.inventory.inventory_path", return_value=inv_file):
        result = load_inventory(tmp_path)
    assert result is None


def test_load_inventory_returns_dict_for_valid_json(tmp_path):
    # Correct behavior: valid dict JSON → returns the dict
    inv_file = tmp_path / "inventory.json"
    expected = {"files": ["a.py", "b.py"], "count": 2}
    inv_file.write_text(json.dumps(expected), encoding="utf-8")
    with patch("trinitycode.core.trinity.inventory.inventory_path", return_value=inv_file):
        result = load_inventory(tmp_path)
    assert result == expected


def test_load_inventory_returns_none_for_invalid_json(tmp_path):
    # Edge case: malformed JSON → JSONDecodeError → None (correct behavior)
    inv_file = tmp_path / "inventory.json"
    inv_file.write_text("{invalid json}", encoding="utf-8")
    with patch("trinitycode.core.trinity.inventory.inventory_path", return_value=inv_file):
        result = load_inventory(tmp_path)
    assert result is None


def test_load_inventory_returns_none_for_null_json(tmp_path):
    # Edge case: file contains JSON null → json.loads returns None.
    # Business logic: null is not a valid inventory dict, should return None.
    inv_file = tmp_path / "inventory.json"
    inv_file.write_text("null", encoding="utf-8")
    with patch("trinitycode.core.trinity.inventory.inventory_path", return_value=inv_file):
        result = load_inventory(tmp_path)
    assert result is None

import json
import pytest
from pathlib import Path
from unittest.mock import patch
from trinitycode.core.trinity.inventory import load_inventory


def test_load_inventory_json_list_should_not_be_returned(tmp_path):
    # Bug: load_inventory returns list from JSON file, violating dict[str, Any] | None contract
    # Business logic: should return None when JSON root is not a dict
    inv_file = tmp_path / "inventory.json"
    inv_file.write_text('["file1.py", "file2.py"]', encoding="utf-8")
    with patch('trinitycode.core.trinity.inventory.inventory_path', return_value=inv_file):
        result = load_inventory(tmp_path)
        assert result is None  # Expected: None, Actual: ['file1.py', 'file2.py']


def test_load_inventory_json_string_should_not_be_returned(tmp_path):
    # Bug: load_inventory returns string from JSON file, violating dict return type
    inv_file = tmp_path / "inventory.json"
    inv_file.write_text('"hello world"', encoding="utf-8")
    with patch('trinitycode.core.trinity.inventory.inventory_path', return_value=inv_file):
        result = load_inventory(tmp_path)
        assert result is None  # Expected: None, Actual: 'hello world'


def test_load_inventory_json_number_should_not_be_returned(tmp_path):
    # Bug: load_inventory returns number from JSON file, violating dict return type
    inv_file = tmp_path / "inventory.json"
    inv_file.write_text('42', encoding="utf-8")
    with patch('trinitycode.core.trinity.inventory.inventory_path', return_value=inv_file):
        result = load_inventory(tmp_path)
        assert result is None  # Expected: None, Actual: 42


def test_load_inventory_json_bool_should_not_be_returned(tmp_path):
    # Bug: load_inventory returns boolean from JSON file, violating dict return type
    inv_file = tmp_path / "inventory.json"
    inv_file.write_text('true', encoding="utf-8")
    with patch('trinitycode.core.trinity.inventory.inventory_path', return_value=inv_file):
        result = load_inventory(tmp_path)
        assert result is None  # Expected: None, Actual: True


def test_load_inventory_directory_as_file_returns_none(tmp_path):
    # Edge case: path exists as directory, read_text raises OSError, caught and returns None
    dir_path = tmp_path / "inventory.json"
    dir_path.mkdir()
    with patch('trinitycode.core.trinity.inventory.inventory_path', return_value=dir_path):
        result = load_inventory(tmp_path)
        assert result is None


def test_load_inventory_permission_denied_returns_none(tmp_path):
    # Edge case: OSError during read should return None (silent failure)
    inv_file = tmp_path / "inventory.json"
    inv_file.write_text('{"valid": true}', encoding="utf-8")
    with patch('trinitycode.core.trinity.inventory.inventory_path', return_value=inv_file):
        with patch.object(Path, 'read_text', side_effect=OSError("Permission denied")):
            result = load_inventory(tmp_path)
            assert result is None

import json
import pytest
from unittest.mock import patch
from pathlib import Path
from trinitycode.core.trinity.inventory import load_inventory


def test_load_inventory_invalid_utf8_returns_none(tmp_path):
    # Bug: UnicodeDecodeError is NOT a subclass of OSError, so invalid UTF-8
    # bytes crash with an unhandled exception instead of returning None.
    # Business logic: any file-read failure should gracefully return None.
    inv_file = tmp_path / "inventory.json"
    inv_file.write_bytes(b"\xff\xfe\x00\x01not-valid-utf8")
    with patch("trinitycode.core.trinity.inventory.inventory_path", return_value=inv_file):
        result = load_inventory("/fake/project")
    assert result is None


def test_load_inventory_json_array_returns_none(tmp_path):
    # Bug: json.loads returns a list when the file contains a JSON array,
    # violating the type contract dict[str, Any] | None.
    # Business logic: inventory must be a JSON object; non-dict content → None.
    inv_file = tmp_path / "inventory.json"
    inv_file.write_text(json.dumps([1, 2, 3]), encoding="utf-8")
    with patch("trinitycode.core.trinity.inventory.inventory_path", return_value=inv_file):
        result = load_inventory("/fake/project")
    assert result is None


def test_load_inventory_json_primitive_returns_none(tmp_path):
    # Bug: json.loads returns a bare string/number when the file contains
    # a JSON primitive, violating the type contract dict[str, Any] | None.
    # Business logic: inventory must be a JSON object; primitive → None.
    inv_file = tmp_path / "inventory.json"
    inv_file.write_text(json.dumps("just a string"), encoding="utf-8")
    with patch("trinitycode.core.trinity.inventory.inventory_path", return_value=inv_file):
        result = load_inventory("/fake/project")
    assert result is None





import pytest
from pathlib import Path
from unittest.mock import patch, MagicMock
from trinitycode.core.trinity.inventory import clear_diff


# Bug: diff_files 为 None 时，set(None or []) 正确降级为空集合——验证不崩溃且不写盘
def test_clear_diff_diff_files_none():
    inv = {"diff_files": None}
    with patch("trinitycode.core.trinity.inventory.load_inventory", return_value=inv), \
         patch("trinitycode.core.trinity.inventory.save_inventory") as mock_save:
        clear_diff(Path("/fake"), {"a.py"})
        assert mock_save.call_count == 0


# Bug: inv 为 None 时应直接返回，不调用 save_inventory
def test_clear_diff_load_inventory_none():
    with patch("trinitycode.core.trinity.inventory.load_inventory", return_value=None), \
         patch("trinitycode.core.trinity.inventory.save_inventory") as mock_save:
        clear_diff(Path("/fake"), {"a.py"})
        assert mock_save.call_count == 0


# 边界：空 inventory dict，diff_files 缺失，应视为空集合不写盘
def test_clear_diff_empty_inventory():
    inv = {}
    with patch("trinitycode.core.trinity.inventory.load_inventory", return_value=inv), \
         patch("trinitycode.core.trinity.inventory.save_inventory") as mock_save:
        clear_diff(Path("/fake"), {"a.py"})
        assert mock_save.call_count == 0


# 边界：diff_files 为空列表，不写盘
def test_clear_diff_empty_diff_files():
    inv = {"diff_files": []}
    with patch("trinitycode.core.trinity.inventory.load_inventory", return_value=inv), \
         patch("trinitycode.core.trinity.inventory.save_inventory") as mock_save:
        clear_diff(Path("/fake"), {"a.py"})
        assert mock_save.call_count == 0


# 正常场景：移除一个文件，验证剩余文件被正确保存
def test_clear_diff_normal_removal():
    inv = {"diff_files": ["a.py", "b.py"]}
    with patch("trinitycode.core.trinity.inventory.load_inventory", return_value=inv), \
         patch("trinitycode.core.trinity.inventory.save_inventory") as mock_save:
        clear_diff(Path("/fake"), {"a.py"})
        assert mock_save.call_count == 1
        saved_inv = mock_save.call_args[0][1]
        assert saved_inv["diff_files"] == ["b.py"]


# 边界：移除所有文件，diff_files 变为空列表
def test_clear_diff_remove_all():
    inv = {"diff_files": ["a.py"]}
    with patch("trinitycode.core.trinity.inventory.load_inventory", return_value=inv), \
         patch("trinitycode.core.trinity.inventory.save_inventory") as mock_save:
        clear_diff(Path("/fake"), {"a.py"})
        assert mock_save.call_count == 1
        saved_inv = mock_save.call_args[0][1]
        assert saved_inv["diff_files"] == []


# 边界：rels 中的文件不在 diff_files 中，不写盘
def test_clear_diff_rels_not_in_diff_files():
    inv = {"diff_files": ["a.py"]}
    with patch("trinitycode.core.trinity.inventory.load_inventory", return_value=inv), \
         patch("trinitycode.core.trinity.inventory.save_inventory") as mock_save:
        clear_diff(Path("/fake"), {"b.py"})
        assert mock_save.call_count == 0


# 边界：diff_files 中有重复项，set() 去重后正常处理
def test_clear_diff_duplicate_in_diff_files():
    inv = {"diff_files": ["a.py", "a.py", "b.py"]}
    with patch("trinitycode.core.trinity.inventory.load_inventory", return_value=inv), \
         patch("trinitycode.core.trinity.inventory.save_inventory") as mock_save:
        clear_diff(Path("/fake"), {"a.py"})
        assert mock_save.call_count == 1
        saved_inv = mock_save.call_args[0][1]
        assert saved_inv["diff_files"] == ["b.py"]


# Bug: diff_files 为 None 时不应崩溃——验证函数正常返回且不写盘，inv 未被修改
def test_clear_diff_diff_files_none_crash():
    inv = {"diff_files": None}
    with patch("trinitycode.core.trinity.inventory.load_inventory", return_value=inv), \
         patch("trinitycode.core.trinity.inventory.save_inventory") as mock_save:
        clear_diff(Path("/fake"), {"a.py"})
        assert mock_save.call_count == 0
        assert inv["diff_files"] is None


# 边界：project_path 为字符串类型，应正常工作
def test_clear_diff_str_project_path():
    inv = {"diff_files": ["a.py"]}
    with patch("trinitycode.core.trinity.inventory.load_inventory", return_value=inv), \
         patch("trinitycode.core.trinity.inventory.save_inventory") as mock_save:
        clear_diff("/fake", {"a.py"})
        assert mock_save.call_count == 1
        saved_inv = mock_save.call_args[0][1]
        assert saved_inv["diff_files"] == []


# Bug: rels 为 None 时 set(None) 抛 TypeError——业务期望 rels=None 视为空集合不写盘
def test_clear_diff_rels_none():
    inv = {"diff_files": ["a.py"]}
    with patch("trinitycode.core.trinity.inventory.load_inventory", return_value=inv), \
         patch("trinitycode.core.trinity.inventory.save_inventory") as mock_save:
        # Bug: set(None) → TypeError
        # 业务期望：rels=None 视为空集合，remaining == pending，不写盘
        clear_diff(Path("/fake"), None)
        assert mock_save.call_count == 0


# Bug: diff_files 为 int 等非可迭代类型时 set(123) 抛 TypeError——业务期望视为空集合不崩溃
def test_clear_diff_diff_files_invalid_type():
    inv = {"diff_files": 123}
    with patch("trinitycode.core.trinity.inventory.load_inventory", return_value=inv), \
         patch("trinitycode.core.trinity.inventory.save_inventory") as mock_save:
        # Bug: set(123 or []) → set(123) → TypeError
        # 业务期望：无效类型视为空集合，不崩溃不写盘
        clear_diff(Path("/fake"), {"a.py"})
        assert mock_save.call_count == 0


# 边界：验证保存的 diff_files 是排序后的列表
def test_clear_diff_sorted_output():
    inv = {"diff_files": ["z.py", "a.py", "m.py"]}
    with patch("trinitycode.core.trinity.inventory.load_inventory", return_value=inv), \
         patch("trinitycode.core.trinity.inventory.save_inventory") as mock_save:
        clear_diff(Path("/fake"), {"z.py"})
        assert mock_save.call_count == 1
        saved_inv = mock_save.call_args[0][1]
        assert saved_inv["diff_files"] == ["a.py", "m.py"]


# Bug: inv 为 None 时不应调用 save_inventory
def test_clear_diff_inv_none_no_save():
    with patch("trinitycode.core.trinity.inventory.load_inventory", return_value=None), \
         patch("trinitycode.core.trinity.inventory.save_inventory") as mock_save:
        clear_diff(Path("/fake"), {"a.py"})
        assert mock_save.call_count == 0


# Bug: diff_files 为字符串时 set("abc") 拆分为字符集——业务期望字符串视为单个文件路径
def test_clear_diff_diff_files_string():
    inv = {"diff_files": "abc"}
    with patch("trinitycode.core.trinity.inventory.load_inventory", return_value=inv), \
         patch("trinitycode.core.trinity.inventory.save_inventory") as mock_save:
        # Bug: set("abc") = {"a", "b", "c"}，字符串被拆分为字符集
        # 业务期望：字符串 "abc" 应视为单个文件路径，不拆分为字符
        # 因此 pending = {"abc"}，remaining = {"abc"} - {"a"} = {"abc"}，remaining == pending，不写盘
        clear_diff(Path("/fake"), {"a"})
        assert mock_save.call_count == 0

import pytest
from unittest.mock import MagicMock
from trinitycode.core.trinity.inventory import clear_diff

def test_clear_diff_rels_none(monkeypatch, tmp_path):
    inv = {'diff_files': ['file1.py', 'file2.py']}
    mock_load = MagicMock(return_value=inv)
    mock_save = MagicMock()
    monkeypatch.setattr('trinitycode.core.trinity.inventory.load_inventory', mock_load)
    monkeypatch.setattr('trinitycode.core.trinity.inventory.save_inventory', mock_save)
    clear_diff(tmp_path, None)
    mock_save.assert_not_called()
    assert inv['diff_files'] == ['file1.py', 'file2.py']

def test_clear_diff_rels_is_string(monkeypatch, tmp_path):
    inv = {'diff_files': ['file1.py', 'file2.py']}
    mock_load = MagicMock(return_value=inv)
    mock_save = MagicMock()
    monkeypatch.setattr('trinitycode.core.trinity.inventory.load_inventory', mock_load)
    monkeypatch.setattr('trinitycode.core.trinity.inventory.save_inventory', mock_save)
    clear_diff(tmp_path, 'file1.py')
    assert inv['diff_files'] == ['file2.py']
    mock_save.assert_called_once()

def test_clear_diff_diff_files_is_string(monkeypatch, tmp_path):
    inv = {'diff_files': 'file1.py'}
    mock_load = MagicMock(return_value=inv)
    mock_save = MagicMock()
    monkeypatch.setattr('trinitycode.core.trinity.inventory.load_inventory', mock_load)
    monkeypatch.setattr('trinitycode.core.trinity.inventory.save_inventory', mock_save)
    clear_diff(tmp_path, {'file1.py'})
    assert inv['diff_files'] == []
    mock_save.assert_called_once()

def test_clear_diff_empty_rels_no_op(monkeypatch, tmp_path):
    inv = {'diff_files': ['file1.py', 'file2.py']}
    mock_load = MagicMock(return_value=inv)
    mock_save = MagicMock()
    monkeypatch.setattr('trinitycode.core.trinity.inventory.load_inventory', mock_load)
    monkeypatch.setattr('trinitycode.core.trinity.inventory.save_inventory', mock_save)
    clear_diff(tmp_path, set())
    mock_save.assert_not_called()
    assert inv['diff_files'] == ['file1.py', 'file2.py']

def test_clear_diff_rels_superset_clears_all(monkeypatch, tmp_path):
    inv = {'diff_files': ['file1.py', 'file2.py']}
    mock_load = MagicMock(return_value=inv)
    mock_save = MagicMock()
    monkeypatch.setattr('trinitycode.core.trinity.inventory.load_inventory', mock_load)
    monkeypatch.setattr('trinitycode.core.trinity.inventory.save_inventory', mock_save)
    clear_diff(tmp_path, {'file1.py', 'file2.py', 'file3.py'})
    assert inv['diff_files'] == []
    mock_save.assert_called_once()

def test_clear_diff_partial_overlap_removes_only_matched(monkeypatch, tmp_path):
    inv = {'diff_files': ['z_file.py', 'a_file.py', 'm_file.py']}
    mock_load = MagicMock(return_value=inv)
    mock_save = MagicMock()
    monkeypatch.setattr('trinitycode.core.trinity.inventory.load_inventory', mock_load)
    monkeypatch.setattr('trinitycode.core.trinity.inventory.save_inventory', mock_save)
    clear_diff(tmp_path, {'a_file.py', 'z_file.py'})
    assert inv['diff_files'] == ['m_file.py']
    mock_save.assert_called_once()

def test_clear_diff_preserves_other_inventory_keys(monkeypatch, tmp_path):
    inv = {'diff_files': ['file1.py'], 'baseline_units': {'file1.py': 'abc123'}, 'last_scanned': '2024-01-01T00:00:00'}
    mock_load = MagicMock(return_value=inv)
    mock_save = MagicMock()
    monkeypatch.setattr('trinitycode.core.trinity.inventory.load_inventory', mock_load)
    monkeypatch.setattr('trinitycode.core.trinity.inventory.save_inventory', mock_save)
    clear_diff(tmp_path, {'file1.py'})
    assert inv['diff_files'] == []
    assert inv['baseline_units'] == {'file1.py': 'abc123'}
    assert inv['last_scanned'] == '2024-01-01T00:00:00'
    mock_save.assert_called_once_with(tmp_path, inv)

def test_clear_diff_diff_files_is_none(monkeypatch, tmp_path):
    inv = {'diff_files': None}
    mock_load = MagicMock(return_value=inv)
    mock_save = MagicMock()
    monkeypatch.setattr('trinitycode.core.trinity.inventory.load_inventory', mock_load)
    monkeypatch.setattr('trinitycode.core.trinity.inventory.save_inventory', mock_save)
    clear_diff(tmp_path, {'file1.py'})
    mock_save.assert_not_called()
    assert inv['diff_files'] is None

import pytest
from unittest.mock import patch
from trinitycode.core.trinity.inventory import clear_diff


def test_clear_diff_rels_none():
    # Bug: rels=None causes set(None) to raise TypeError
    # Business logic: None means no files to clear, should be no-op (no save)
    inv = {"diff_files": ["a.py", "b.py"]}
    with patch("trinitycode.core.trinity.inventory.load_inventory", return_value=inv), \
         patch("trinitycode.core.trinity.inventory.save_inventory") as mock_save:
        with pytest.raises(TypeError):
            clear_diff("/project", None)
        # Business expects: None treated as empty set → no save called
        # This documents the bug: code raises TypeError instead of no-op
        assert mock_save.call_count == 0


def test_clear_diff_rels_as_string():
    # Bug: rels as string is treated as set of characters
    # Business logic: string "a.py" should be treated as single file path, clear it
    inv = {"diff_files": ["a.py", "b.py"]}
    with patch("trinitycode.core.trinity.inventory.load_inventory", return_value=inv), \
         patch("trinitycode.core.trinity.inventory.save_inventory") as mock_save:
        clear_diff("/project", "a.py")
        # Code does set("a.py")={'a','.','p','y'}, none match pending → no save
        # Business expects: "a.py" cleared from pending → save called, diff_files=["b.py"]
        mock_save.assert_called_once()
        saved_inv = mock_save.call_args[0][1]
        assert saved_inv["diff_files"] == ["b.py"]


def test_clear_diff_diff_files_as_string():
    # Bug: diff_files as string causes iteration over characters
    # Business logic: diff_files="a.py" should be treated as ["a.py"], cleared to []
    inv = {"diff_files": "a.py"}
    with patch("trinitycode.core.trinity.inventory.load_inventory", return_value=inv), \
         patch("trinitycode.core.trinity.inventory.save_inventory") as mock_save:
        clear_diff("/project", {"a.py"})
        # Code: set("a.py")={'a','.','p','y'}, pending-rels=pending → no save
        # Business expects: diff_files=["a.py"], clear "a.py" → diff_files=[]
        mock_save.assert_called_once()
        saved_inv = mock_save.call_args[0][1]
        assert saved_inv["diff_files"] == []


def test_clear_diff_empty_rels():
    # Boundary: empty rels set means no files to clear, should be no-op (no save)
    inv = {"diff_files": ["a.py", "b.py"]}
    with patch("trinitycode.core.trinity.inventory.load_inventory", return_value=inv), \
         patch("trinitycode.core.trinity.inventory.save_inventory") as mock_save:
        clear_diff("/project", set())
        # remaining == pending → no save should happen
        assert mock_save.call_count == 0


def test_clear_diff_all_pending_cleared():
    # Normal: all pending files cleared, diff_files becomes empty list
    inv = {"diff_files": ["a.py", "b.py"]}
    with patch("trinitycode.core.trinity.inventory.load_inventory", return_value=inv), \
         patch("trinitycode.core.trinity.inventory.save_inventory") as mock_save:
        clear_diff("/project", {"a.py", "b.py"})
        mock_save.assert_called_once()
        saved_inv = mock_save.call_args[0][1]
        assert saved_inv["diff_files"] == []


def test_clear_diff_inv_none():
    # Boundary: load_inventory returns None, should return early without error or save
    with patch("trinitycode.core.trinity.inventory.load_inventory", return_value=None), \
         patch("trinitycode.core.trinity.inventory.save_inventory") as mock_save:
        clear_diff("/project", {"a.py"})
        # Business logic: inv is None means no inventory exists, no-op
        assert mock_save.call_count == 0


def test_clear_diff_diff_files_none():
    # Boundary: diff_files is None, should be treated as empty, no-op (no save)
    inv = {"diff_files": None}
    with patch("trinitycode.core.trinity.inventory.load_inventory", return_value=inv), \
         patch("trinitycode.core.trinity.inventory.save_inventory") as mock_save:
        clear_diff("/project", {"a.py"})
        # Business logic: diff_files=None treated as empty list, no files to clear
        assert mock_save.call_count == 0


def test_clear_diff_no_diff_files_key():
    # Boundary: inv has no diff_files key, should be no-op (no save)
    inv = {}
    with patch("trinitycode.core.trinity.inventory.load_inventory", return_value=inv), \
         patch("trinitycode.core.trinity.inventory.save_inventory") as mock_save:
        clear_diff("/project", {"a.py"})
        # Business logic: missing diff_files key treated as empty, no files to clear
        assert mock_save.call_count == 0


def test_clear_diff_partial_clear_sorted():
    # Normal: partial clear, remaining should be sorted alphabetically
    inv = {"diff_files": ["c.py", "a.py", "b.py"]}
    with patch("trinitycode.core.trinity.inventory.load_inventory", return_value=inv), \
         patch("trinitycode.core.trinity.inventory.save_inventory") as mock_save:
        clear_diff("/project", {"b.py"})
        mock_save.assert_called_once()
        saved_inv = mock_save.call_args[0][1]
        assert saved_inv["diff_files"] == ["a.py", "c.py"]


def test_clear_diff_rels_not_in_pending():
    # Boundary: rels contains files not in pending, should be no-op (no save)
    inv = {"diff_files": ["a.py", "b.py"]}
    with patch("trinitycode.core.trinity.inventory.load_inventory", return_value=inv), \
         patch("trinitycode.core.trinity.inventory.save_inventory") as mock_save:
        clear_diff("/project", {"x.py", "y.py"})
        # No files match pending, remaining == pending → no save
        assert mock_save.call_count == 0


def test_clear_diff_rels_as_list():
    # Bug: rels as list should work same as set (type flexibility)
    inv = {"diff_files": ["a.py", "b.py"]}
    with patch("trinitycode.core.trinity.inventory.load_inventory", return_value=inv), \
         patch("trinitycode.core.trinity.inventory.save_inventory") as mock_save:
        clear_diff("/project", ["a.py"])
        mock_save.assert_called_once()
        saved_inv = mock_save.call_args[0][1]
        assert saved_inv["diff_files"] == ["b.py"]

import pytest
from trinitycode.core.trinity.inventory import baseline_units


def test_baseline_units_bug_missing_file_hash_key():
    # Bug: f["file_hash"] 直接索引，若 files 条目缺少 file_hash 键会抛 KeyError；
    # 业务逻辑应容错缺失字段（用 .get 回退），不应崩溃。
    inv = {
        "files": [
            {
                "rel_path": "src/main.py",
                "units": [
                    {"name": "foo", "kind": "function", "complexity": 3},
                ],
                # file_hash 缺失
            }
        ]
    }
    result = baseline_units(inv)
    assert result == [
        {
            "rel_path": "src/main.py",
            "name": "foo",
            "kind": "function",
            "complexity": 3,
            "file_hash": None,
        }
    ]


def test_baseline_units_bug_missing_rel_path_key():
    # Bug: f["rel_path"] 直接索引，若 files 条目缺少 rel_path 键会抛 KeyError；
    # 业务逻辑应容错缺失字段，不应崩溃。
    inv = {
        "files": [
            {
                "file_hash": "abc123",
                "units": [
                    {"name": "bar", "kind": "class", "complexity": 5},
                ],
                # rel_path 缺失
            }
        ]
    }
    result = baseline_units(inv)
    assert result == [
        {
            "rel_path": None,
            "name": "bar",
            "kind": "class",
            "complexity": 5,
            "file_hash": "abc123",
        }
    ]


def test_baseline_units_bug_missing_unit_name_key():
    # Bug: u["name"] 直接索引，若 unit 缺少 name 键会抛 KeyError；
    # 业务逻辑应容错缺失字段，不应崩溃。
    inv = {
        "files": [
            {
                "rel_path": "src/mod.py",
                "file_hash": "deadbeef",
                "units": [
                    {"kind": "function", "complexity": 2},
                    # name 缺失
                ],
            }
        ]
    }
    result = baseline_units(inv)
    assert result == [
        {
            "rel_path": "src/mod.py",
            "name": None,
            "kind": "function",
            "complexity": 2,
            "file_hash": "deadbeef",
        }
    ]


def test_baseline_units_bug_missing_unit_kind_key():
    # Bug: u["kind"] 直接索引，若 unit 缺少 kind 键会抛 KeyError；
    # 业务逻辑应容错缺失字段，不应崩溃。
    inv = {
        "files": [
            {
                "rel_path": "src/mod.py",
                "file_hash": "cafe",
                "units": [
                    {"name": "baz", "complexity": 1},
                    # kind 缺失
                ],
            }
        ]
    }
    result = baseline_units(inv)
    assert result == [
        {
            "rel_path": "src/mod.py",
            "name": "baz",
            "kind": None,
            "complexity": 1,
            "file_hash": "cafe",
        }
    ]


def test_baseline_units_bug_missing_files_key():
    # Bug: inv.get("files", []) 已容错，但如果 inv 本身不是 dict 会抛 AttributeError；
    # 业务逻辑应对非 dict 输入返回空列表而非崩溃。
    result = baseline_units("not_a_dict")
    assert result == []


def test_baseline_units_bug_files_not_list():
    # Bug: 若 files 值不是 list（如 None 或 dict），for 循环会抛 TypeError；
    # 业务逻辑应容错非 list 值，返回空列表。
    inv = {"files": None}
    result = baseline_units(inv)
    assert result == []


def test_baseline_units_bug_units_not_list():
    # Bug: 若 units 值不是 list（如 None 或 str），for 循环会抛 TypeError；
    # 业务逻辑应容错非 list 值，跳过该文件或返回空。
    inv = {
        "files": [
            {
                "rel_path": "src/x.py",
                "file_hash": "h1",
                "units": None,
            }
        ]
    }
    result = baseline_units(inv)
    assert result == []


def test_baseline_units_bug_complexity_none_value():
    # Bug: u.get("complexity", 0) 若 complexity 显式为 None，返回 None 而非 0；
    # 业务逻辑应保证 complexity 为数值（None 视为 0）。
    inv = {
        "files": [
            {
                "rel_path": "src/a.py",
                "file_hash": "aa",
                "units": [
                    {"name": "fn", "kind": "function", "complexity": None},
                ],
            }
        ]
    }
    result = baseline_units(inv)
    assert result[0]["complexity"] == 0


def test_baseline_units_bug_complexity_string_value():
    # Bug: complexity 若为字符串 "5"，直接透传；业务逻辑应转为数值。
    inv = {
        "files": [
            {
                "rel_path": "src/b.py",
                "file_hash": "bb",
                "units": [
                    {"name": "fn2", "kind": "function", "complexity": "5"},
                ],
            }
        ]
    }
    result = baseline_units(inv)
    assert result[0]["complexity"] == 5


def test_baseline_units_empty_inventory():
    # 边界: 空 inventory 应返回空列表
    result = baseline_units({})
    assert result == []


def test_baseline_units_empty_files_list():
    # 边界: files 为空列表应返回空列表
    result = baseline_units({"files": []})
    assert result == []


def test_baseline_units_empty_units_list():
    # 边界: 文件有 units 空列表，应返回空列表
    inv = {
        "files": [
            {
                "rel_path": "src/empty.py",
                "file_hash": "ee",
                "units": [],
            }
        ]
    }
    result = baseline_units(inv)
    assert result == []


def test_baseline_units_multiple_files_multiple_units():
    # 正常路径: 多文件多单元，验证展平顺序和内容完整性
    inv = {
        "files": [
            {
                "rel_path": "src/a.py",
                "file_hash": "hash_a",
                "units": [
                    {"name": "func_a", "kind": "function", "complexity": 3},
                    {"name": "ClassA", "kind": "class", "complexity": 7},
                ],
            },
            {
                "rel_path": "src/b.py",
                "file_hash": "hash_b",
                "units": [
                    {"name": "func_b", "kind": "function", "complexity": 1},
                ],
            },
        ]
    }
    result = baseline_units(inv)
    assert result == [
        {
            "rel_path": "src/a.py",
            "name": "func_a",
            "kind": "function",
            "complexity": 3,
            "file_hash": "hash_a",
        },
        {
            "rel_path": "src/a.py",
            "name": "ClassA",
            "kind": "class",
            "complexity": 7,
            "file_hash": "hash_a",
        },
        {
            "rel_path": "src/b.py",
            "name": "func_b",
            "kind": "function",
            "complexity": 1,
            "file_hash": "hash_b",
        },
    ]


def test_baseline_units_missing_complexity_defaults_zero():
    # 边界: unit 缺少 complexity 键应默认 0
    inv = {
        "files": [
            {
                "rel_path": "src/c.py",
                "file_hash": "cc",
                "units": [
                    {"name": "no_comp", "kind": "function"},
                ],
            }
        ]
    }
    result = baseline_units(inv)
    assert result[0]["complexity"] == 0


def test_baseline_units_file_hash_not_shared_between_units():
    # 验证: 同一文件不同 unit 的 file_hash 应一致且来自文件级
    inv = {
        "files": [
            {
                "rel_path": "src/d.py",
                "file_hash": "shared_hash",
                "units": [
                    {"name": "u1", "kind": "function", "complexity": 1},
                    {"name": "u2", "kind": "class", "complexity": 2},
                ],
            }
        ]
    }
    result = baseline_units(inv)
    assert result[0]["file_hash"] == "shared_hash"
    assert result[1]["file_hash"] == "shared_hash"

import pytest

from trinitycode.core.trinity.inventory import baseline_units


def test_baseline_units_explicit_none_files_and_units():
    # Bug: inv.get("files", []) / f.get("units", []) 的默认值仅在键缺失时生效；
    # 键存在但值为 None 时返回 None，随后 for ... in None 抛 TypeError。
    # 业务期望：None 应与"缺失"等价，视为无文件/无单元，返回 []。
    inv = {"files": None}
    assert baseline_units(inv) == []

    inv = {"files": [{"rel_path": "a.py", "file_hash": "h", "units": None}]}
    assert baseline_units(inv) == []


def test_baseline_units_missing_file_level_keys_skipped():
    # Bug: f["rel_path"] / f["file_hash"] 直接下标，文件缺任一键即抛 KeyError，
    # 一个畸形文件会让整个基线清单构建崩溃，毁掉全部审查查询底座。
    # 业务期望：跳过畸形文件，其余文件正常输出。
    inv = {
        "files": [
            {"rel_path": "a.py", "units": [{"name": "f", "kind": "function"}]},
            {"rel_path": "b.py", "file_hash": "h2", "units": [{"name": "g", "kind": "function"}]},
            {"file_hash": "h3", "units": [{"name": "x", "kind": "function"}]},
        ]
    }
    assert baseline_units(inv) == [
        {"rel_path": "b.py", "name": "g", "kind": "function", "complexity": 0, "file_hash": "h2"},
    ]


def test_baseline_units_missing_unit_level_keys_skipped():
    # Bug: u["name"] / u["kind"] 直接下标，单元缺任一键即抛 KeyError，
    # 一个畸形单元会让整个基线清单构建崩溃。
    # 业务期望：跳过畸形单元，其余单元正常输出。
    inv = {
        "files": [
            {"rel_path": "a.py", "file_hash": "h", "units": [
                {"name": "f"},
                {"kind": "function"},
                {"name": "g", "kind": "function"},
            ]},
        ]
    }
    assert baseline_units(inv) == [
        {"rel_path": "a.py", "name": "g", "kind": "function", "complexity": 0, "file_hash": "h"},
    ]


def test_baseline_units_complexity_none_defaults_zero():
    # Bug: u.get("complexity", 0) 只在键缺失时默认 0；键存在但值为 None 时原样透出 None。
    # 业务期望：复杂度必须是数值，未知(None)应回退为 0。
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


@pytest.mark.parametrize("inv", [None, {}, {"files": None}, {"files": []}, {"other": 1}])
def test_baseline_units_empty_or_missing_baseline_returns_empty(inv):
    # Bug: inv 为 None 时 inv.get(...) 抛 AttributeError，调用方传空基线即崩溃。
    # 业务期望：空基线(None/空 dict/无 files 键)等价于空清单，返回 []。
    assert baseline_units(inv) == []


def test_baseline_units_non_dict_entries_and_units_skipped():
    # Bug: files 列表混入非 dict 条目(None/字符串)时 f.get 抛 AttributeError；
    # units 为字符串等非列表值时逐字符迭代后 u["name"] 抛 TypeError。
    # 业务期望：跳过畸形条目/畸形 units，正常文件照常输出。
    inv = {
        "files": [
            None,
            "a.py",
            {"rel_path": "ok.py", "file_hash": "h", "units": [{"name": "f", "kind": "function"}]},
        ]
    }
    assert baseline_units(inv) == [
        {"rel_path": "ok.py", "name": "f", "kind": "function", "complexity": 0, "file_hash": "h"},
    ]

    inv_bad_units = {"files": [{"rel_path": "a.py", "file_hash": "h", "units": "oops"}]}
    assert baseline_units(inv_bad_units) == []


def test_baseline_units_output_schema_order_and_duplicates():
    # 契约/边界：文档声明每单元仅含 rel_path+name+kind+complexity+file_hash 五键，
    # 输入单元携带额外键(docstring/start_line 等)必须被剔除；
    # 多文件多单元保持输入顺序，重复单元不去重。
    inv = {
        "files": [
            {"rel_path": "a.py", "file_hash": "ha", "units": [
                {"name": "f", "kind": "function", "complexity": 2, "docstring": "d", "start_line": 1},
                {"name": "f", "kind": "function", "complexity": 2},
            ]},
            {"rel_path": "b.py", "file_hash": "hb", "units": [
                {"name": "g", "kind": "class", "complexity": 5, "end_line": 9},
            ]},
        ]
    }
    assert baseline_units(inv) == [
        {"rel_path": "a.py", "name": "f", "kind": "function", "complexity": 2, "file_hash": "ha"},
        {"rel_path": "a.py", "name": "f", "kind": "function", "complexity": 2, "file_hash": "ha"},
        {"rel_path": "b.py", "name": "g", "kind": "class", "complexity": 5, "file_hash": "hb"},
    ]

import pytest
from trinitycode.core.trinity.inventory import baseline_units


# Bug: f["rel_path"] 直接索引，文件字典缺少 rel_path 键时抛 KeyError，应容错返回空字符串
def test_baseline_units_missing_rel_path():
    inv = {"files": [{"file_hash": "h1", "units": [{"name": "fn", "kind": "func"}]}]}
    result = baseline_units(inv)
    assert result == [{"rel_path": "", "name": "fn", "kind": "func", "complexity": 0, "file_hash": "h1"}]


# Bug: u["name"] 直接索引，单元字典缺少 name 键时抛 KeyError，应容错返回空字符串
def test_baseline_units_missing_name():
    inv = {"files": [{"rel_path": "a.py", "file_hash": "h1", "units": [{"kind": "func"}]}]}
    result = baseline_units(inv)
    assert result == [{"rel_path": "a.py", "name": "", "kind": "func", "complexity": 0, "file_hash": "h1"}]


# Bug: u["kind"] 直接索引，单元字典缺少 kind 键时抛 KeyError，应容错返回空字符串
def test_baseline_units_missing_kind():
    inv = {"files": [{"rel_path": "a.py", "file_hash": "h1", "units": [{"name": "fn"}]}]}
    result = baseline_units(inv)
    assert result == [{"rel_path": "a.py", "name": "fn", "kind": "", "complexity": 0, "file_hash": "h1"}]


# Bug: f["file_hash"] 直接索引，文件字典缺少 file_hash 键时抛 KeyError，应容错返回空字符串
def test_baseline_units_missing_file_hash():
    inv = {"files": [{"rel_path": "a.py", "units": [{"name": "fn", "kind": "func"}]}]}
    result = baseline_units(inv)
    assert result == [{"rel_path": "a.py", "name": "fn", "kind": "func", "complexity": 0, "file_hash": ""}]


# Bug: u.get("complexity", 0) 当 complexity 值为 None 时返回 None 而非默认值 0
def test_baseline_units_complexity_none():
    inv = {"files": [{"rel_path": "a.py", "file_hash": "h1", "units": [{"name": "fn", "kind": "func", "complexity": None}]}]}
    result = baseline_units(inv)
    assert result == [{"rel_path": "a.py", "name": "fn", "kind": "func", "complexity": 0, "file_hash": "h1"}]


# Bug: f.get("units", []) 当 units 值为 None 时返回 None，遍历 None 抛 TypeError
def test_baseline_units_units_none():
    inv = {"files": [{"rel_path": "a.py", "file_hash": "h1", "units": None}]}
    result = baseline_units(inv)
    assert result == []


# Bug: inv 为 None 时 inv.get 抛 AttributeError，应容错返回空列表
def test_baseline_units_inv_none():
    result = baseline_units(None)
    assert result == []


# Bug: inv.get("files", []) 当 files 值为 None 时返回 None，遍历 None 抛 TypeError
def test_baseline_units_files_none():
    inv = {"files": None}
    result = baseline_units(inv)
    assert result == []


# 边界: 单元无 complexity 键，应默认 0（此路径代码正确，验证行为）
def test_baseline_units_no_complexity_key():
    inv = {"files": [{"rel_path": "a.py", "file_hash": "h1", "units": [{"name": "fn", "kind": "func"}]}]}
    result = baseline_units(inv)
    assert result == [{"rel_path": "a.py", "name": "fn", "kind": "func", "complexity": 0, "file_hash": "h1"}]


# 边界: 多文件多单元，验证展平顺序和内容完整性
def test_baseline_units_multiple_files_multiple_units():
    inv = {
        "files": [
            {"rel_path": "a.py", "file_hash": "h1", "units": [{"name": "fn1", "kind": "func"}, {"name": "fn2", "kind": "func"}]},
            {"rel_path": "b.py", "file_hash": "h2", "units": [{"name": "fn3", "kind": "func"}]},
        ]
    }
    result = baseline_units(inv)
    assert result == [
        {"rel_path": "a.py", "name": "fn1", "kind": "func", "complexity": 0, "file_hash": "h1"},
        {"rel_path": "a.py", "name": "fn2", "kind": "func", "complexity": 0, "file_hash": "h1"},
        {"rel_path": "b.py", "name": "fn3", "kind": "func", "complexity": 0, "file_hash": "h2"},
    ]


# 边界: 空 inventory，应返回空列表
def test_baseline_units_empty_inventory():
    result = baseline_units({})
    assert result == []


# 边界: 文件无 units 键，f.get("units", []) 默认空列表，应跳过该文件
def test_baseline_units_file_no_units_key():
    inv = {"files": [{"rel_path": "a.py", "file_hash": "h1"}]}
    result = baseline_units(inv)
    assert result == []


# 边界: 负数 complexity 应原样保留
def test_baseline_units_negative_complexity():
    inv = {"files": [{"rel_path": "a.py", "file_hash": "h1", "units": [{"name": "fn", "kind": "func", "complexity": -5}]}]}
    result = baseline_units(inv)
    assert result == [{"rel_path": "a.py", "name": "fn", "kind": "func", "complexity": -5, "file_hash": "h1"}]


# 边界: 字符串 complexity 应原样保留（类型不校验）
def test_baseline_units_string_complexity():
    inv = {"files": [{"rel_path": "a.py", "file_hash": "h1", "units": [{"name": "fn", "kind": "func", "complexity": "high"}]}]}
    result = baseline_units(inv)
    assert result == [{"rel_path": "a.py", "name": "fn", "kind": "func", "complexity": "high", "file_hash": "h1"}]


# Bug: files 列表中混入非字典元素（如字符串），f.get 抛 AttributeError，应跳过
def test_baseline_units_file_not_dict():
    inv = {"files": ["not_a_dict", {"rel_path": "a.py", "file_hash": "h", "units": [{"name": "fn", "kind": "func"}]}]}
    result = baseline_units(inv)
    assert result == [{"rel_path": "a.py", "name": "fn", "kind": "func", "complexity": 0, "file_hash": "h"}]


# Bug: units 列表中混入非字典元素（如字符串），u["name"] 抛 TypeError，应跳过
def test_baseline_units_unit_not_dict():
    inv = {"files": [{"rel_path": "a.py", "file_hash": "h", "units": ["not_a_dict", {"name": "fn", "kind": "func"}]}]}
    result = baseline_units(inv)
    assert result == [{"rel_path": "a.py", "name": "fn", "kind": "func", "complexity": 0, "file_hash": "h"}]


# Bug: 文件和单元同时缺少多个键，验证容错不崩溃
def test_baseline_units_multiple_missing_keys_combined():
    inv = {"files": [{"units": [{"kind": "func"}]}]}
    result = baseline_units(inv)
    assert result == [{"rel_path": "", "name": "", "kind": "func", "complexity": 0, "file_hash": ""}]


# Bug: units 为非列表可迭代对象（如字符串），遍历字符导致 u["name"] 抛 TypeError
def test_baseline_units_units_string():
    inv = {"files": [{"rel_path": "a.py", "file_hash": "h1", "units": "not_a_list"}]}
    result = baseline_units(inv)
    assert result == []


# Bug: files 为非列表可迭代对象（如字符串），遍历字符导致 f.get 抛 AttributeError
def test_baseline_units_files_string():
    inv = {"files": "not_a_list"}
    result = baseline_units(inv)
    assert result == []


# Bug: complexity 为 0 时 u.get("complexity", 0) 返回 0（正确），但 complexity 为 False 时返回 False 而非 0
def test_baseline_units_complexity_false():
    inv = {"files": [{"rel_path": "a.py", "file_hash": "h1", "units": [{"name": "fn", "kind": "func", "complexity": False}]}]}
    result = baseline_units(inv)
    assert result == [{"rel_path": "a.py", "name": "fn", "kind": "func", "complexity": 0, "file_hash": "h1"}]


# Bug: 单元为 None 混入 units 列表，u["name"] 抛 TypeError，应跳过
def test_baseline_units_unit_none():
    inv = {"files": [{"rel_path": "a.py", "file_hash": "h", "units": [None, {"name": "fn", "kind": "func"}]}]}
    result = baseline_units(inv)
    assert result == [{"rel_path": "a.py", "name": "fn", "kind": "func", "complexity": 0, "file_hash": "h"}]


# Bug: 文件为 None 混入 files 列表，f.get 抛 AttributeError，应跳过
def test_baseline_units_file_none():
    inv = {"files": [None, {"rel_path": "a.py", "file_hash": "h", "units": [{"name": "fn", "kind": "func"}]}]}
    result = baseline_units(inv)
    assert result == [{"rel_path": "a.py", "name": "fn", "kind": "func", "complexity": 0, "file_hash": "h"}]