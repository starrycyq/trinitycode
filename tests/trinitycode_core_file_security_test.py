import pytest

import trinitycode.core.file_security as fs
from trinitycode.core.file_security import SecureFileOperations

SecurityError = fs.SecurityError
FileOperationError = fs.FileOperationError
MAX_FILE_SIZE = getattr(fs, "MAX_FILE_SIZE", 10 * 1024 * 1024)


def test_SecureFileOperations_relative_path_resolved_against_base_dir(tmp_path, monkeypatch):
    # 缺陷: base_dir 文档承诺用于相对路径解析，但 validate_path 用 cwd resolve，
    # 导致合法相对路径被误判越界 / 写到错误位置。
    base = tmp_path / "base"
    base.mkdir()
    cwd = tmp_path / "cwd"
    cwd.mkdir()
    monkeypatch.chdir(cwd)

    SecureFileOperations.safe_write("notes.txt", "hello", base_dir=base)

    assert (base / "notes.txt").read_text(encoding="utf-8") == "hello"
    assert not (cwd / "notes.txt").exists()


def test_SecureFileOperations_write_json_failure_must_not_corrupt_existing_file(tmp_path):
    # 缺陷: safe_write_json 先以 "w" 截断原文件再 json.dump，序列化失败时原内容被破坏。
    # 不变量: 写入失败必须保留原文件内容（原子写）。
    target = tmp_path / "data.json"
    original = '{"a": 1}'
    target.write_text(original, encoding="utf-8")

    with pytest.raises(FileOperationError):
        SecureFileOperations.safe_write_json(target, {"bad": {1, 2}}, base_dir=tmp_path)

    assert target.read_text(encoding="utf-8") == original


def test_SecureFileOperations_safe_write_enforces_size_limit(tmp_path):
    # 缺陷: safe_write 只校验扩展名，不校验内容大小，绕过 MAX_FILE_SIZE 不变量。
    target = tmp_path / "big.txt"
    oversized = "a" * (MAX_FILE_SIZE + 1)

    with pytest.raises(SecurityError):
        SecureFileOperations.safe_write(target, oversized, base_dir=tmp_path)

    assert not target.exists() or target.stat().st_size <= MAX_FILE_SIZE

# === SecureFileOperations.def safe_delete(path: str | Path, base_dir: str | Path | None=None) -> None ===
import pytest
from pathlib import Path
from trinitycode.core.file_security import SecureFileOperations

def test_safe_delete_symlink_deletes_link_not_target(tmp_path):
    target = tmp_path / 'real_file.txt'
    target.write_text('hello')
    link = tmp_path / 'link.txt'
    link.symlink_to(target)
    SecureFileOperations.safe_delete(link)
    assert not link.exists(), 'symlink should be deleted'
    assert target.exists(), 'target file should remain'

def test_safe_delete_regular_file(tmp_path):
    f = tmp_path / 'file.txt'
    f.write_text('data')
    SecureFileOperations.safe_delete(f)
    assert not f.exists()
