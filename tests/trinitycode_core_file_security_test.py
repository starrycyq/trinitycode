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

# === SecureFileOperations.def validate_path(path: str | Path, base_dir: str | Path | None=None) ===
import pytest
from pathlib import Path
from trinitycode.core.file_security import SecureFileOperations

def test_SecureFileOperations_def_validate_path_path__str___Path__base_dir__str___Path___None_None___relative_path_resolved_against_base_dir(tmp_path, monkeypatch):
    base = tmp_path / 'base'
    base.mkdir()
    expected = base / 'subdir' / 'file.txt'
    monkeypatch.chdir(tmp_path)
    result = SecureFileOperations.validate_path(Path('subdir/file.txt'), base_dir=base)
    assert result == expected

# === SecureFileOperations.def safe_write_yaml(path: str | Path, data: dict, base_dir: str | Path | None=None) ===
import pytest
from pathlib import Path
from trinitycode.core.file_security import SecureFileOperations
from trinitycode.core.exceptions import SecurityError, FileOperationError


def test_safe_write_yaml_relative_path_resolved_against_base_dir(tmp_path, monkeypatch):
    # Bug: validate_path resolves relative paths against CWD, not base_dir.
    # Business logic: relative path should be joined with base_dir before resolution.
    base_dir = tmp_path / "basedir"
    base_dir.mkdir()
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)

    SecureFileOperations.safe_write_yaml("config.yaml", {"key": "value"}, base_dir=base_dir)

    expected = base_dir / "config.yaml"
    assert expected.exists(), "File should be written to base_dir, not CWD"
    content = expected.read_text()
    assert "key: value" in content


def test_safe_write_yaml_none_data_rejected(tmp_path):
    # Bug: data=None is accepted; yaml.dump(None, f) writes "null" to file instead of raising.
    # Business logic: data must be a dict; non-dict input should be rejected before writing.
    target = tmp_path / "config.yaml"
    with pytest.raises((TypeError, SecurityError, FileOperationError)):
        SecureFileOperations.safe_write_yaml(target, None)
    assert not target.exists(), "File should not be created when data is None"


def test_safe_write_yaml_writes_correct_content(tmp_path):
    # Normal path: verify YAML content is correctly written and readable.
    target = tmp_path / "config.yaml"
    data = {"database": {"host": "localhost", "port": 5432}, "debug": True}

    SecureFileOperations.safe_write_yaml(target, data)

    assert target.exists()
    content = target.read_text()
    assert "host: localhost" in content
    assert "port: 5432" in content
    assert "debug: true" in content

# === SecureFileOperations.def safe_write_json(path: str | Path, data: dict, base_dir: str | Path | None=None) ===
import json

import pytest

from trinitycode.core.exceptions import FileOperationError, SecurityError
from trinitycode.core.file_security import SecureFileOperations

# 模板要求的导入别名（实际类为 SecureFileOperations，safe_write_json 为静态方法）
SecureFileOperations_def_safe_write_json = SecureFileOperations.safe_write_json


def test_securefileoperations_def_safe_write_json_path__str___path__data__dict__base_dir__str___path___none_none__no_file_left_on_serialization_failure(tmp_path):
    # 缺陷：data 不可序列化时，文件已以 "w" 模式打开，json.dump 抛 TypeError 前文件已被创建/截断。
    # 业务不变量：写入失败不得在磁盘上留下任何文件（要么成功落盘，要么零副作用）。
    target = tmp_path / "out.json"

    with pytest.raises(FileOperationError):
        SecureFileOperations.safe_write_json(target, {"good": 1, "bad": {1, 2}})

    assert not target.exists()  # 期望：失败后无残留文件；实际：文件已被创建/截断


def test_securefileoperations_def_safe_write_json_path__str___path__data__dict__base_dir__str___path___none_none__existing_file_preserved_on_serialization_failure(tmp_path):
    # 缺陷：open("w") 先截断再序列化，序列化失败时原文件内容已被破坏。
    # 业务不变量：写入失败不得破坏已存在的文件（原内容必须完好）。
    target = tmp_path / "out.json"
    target.write_text("ORIGINAL-CONTENT", encoding="utf-8")

    with pytest.raises(FileOperationError):
        SecureFileOperations.safe_write_json(target, {"good": 1, "bad": {1, 2}})

    assert target.read_text(encoding="utf-8") == "ORIGINAL-CONTENT"  # 期望：原内容完好；实际：已被半截 JSON 覆盖


def test_securefileoperations_def_safe_write_json_path__str___path__data__dict__base_dir__str___path___none_none__relative_path_resolved_against_base_dir(tmp_path, monkeypatch):
    # 缺陷：validate_path 对相对路径按 CWD 解析（path_obj.resolve()），base_dir 仅用于事后越界检查，
    # 与文档声明 "base_dir: Base directory for relative path resolution" 不符。
    # 业务不变量：给出 base_dir 时，相对路径应相对于 base_dir 解析并落在其内部。
    monkeypatch.chdir(tmp_path.parent)  # CWD 故意置于 base_dir（tmp_path）之外

    target = tmp_path / "out.json"

    SecureFileOperations.safe_write_json("out.json", {"k": 1}, base_dir=tmp_path)

    assert target.exists()
    assert json.loads(target.read_text(encoding="utf-8")) == {"k": 1}  # 期望：写入 base_dir/out.json；实际：抛 SecurityError（按 CWD 解析后越界）

# === SecureFileOperations.def safe_delete(path: str | Path, base_dir: str | Path | None=None) ===
import pytest
from pathlib import Path
from trinitycode.core.file_security import SecureFileOperations
from trinitycode.core.exceptions import SecurityError, FileOperationError


def test_safe_delete_directory_not_rejected_with_clear_error(tmp_path):
    # Bug: safe_delete calls unlink() without checking is_file(), so a directory
    # path produces misleading "Failed to delete file" instead of a clear
    # "not a file / is a directory" rejection. Business logic: must reject
    # non-file paths explicitly before attempting deletion.
    dir_path = tmp_path / "somedir"
    dir_path.mkdir()
    with pytest.raises(FileOperationError) as exc_info:
        SecureFileOperations.safe_delete(dir_path)
    assert dir_path.exists(), "directory must not be deleted by safe_delete"
    msg = str(exc_info.value).lower()
    assert ("not a file" in msg) or ("is a directory" in msg) or ("cannot delete" in msg), (
        f"expected clear non-file rejection, got: {exc_info.value}"
    )


def test_safe_delete_existing_file_succeeds(tmp_path):
    # Baseline invariant: deleting an existing file within base_dir must succeed
    # and the file must no longer exist afterward.
    base = tmp_path / "base"
    base.mkdir()
    file_path = base / "test.txt"
    file_path.write_text("content")
    SecureFileOperations.safe_delete(file_path, base_dir=base)
    assert not file_path.exists(), "file should be removed after safe_delete"


def test_safe_delete_path_traversal_rejected(tmp_path):
    # Security invariant: safe_delete with base_dir must reject paths that
    # resolve outside base_dir, preventing deletion of arbitrary files.
    base = tmp_path / "base"
    base.mkdir()
    outside_file = tmp_path / "outside.txt"
    outside_file.write_text("secret")
    with pytest.raises(SecurityError) as exc_info:
        SecureFileOperations.safe_delete(outside_file, base_dir=base)
    assert outside_file.exists(), "outside file must not be deleted"
    assert "outside base directory" in str(exc_info.value), (
        f"expected base-dir traversal rejection, got: {exc_info.value}"
    )

# === SecureFileOperations.def safe_list_dir(path: str | Path, base_dir: str | Path | None=None) ===
import pytest
from pathlib import Path

from trinitycode.core.file_security import SecureFileOperations
from trinitycode.core.exceptions import SecurityError, FileOperationError


def test_SecureFileOperations_safe_list_dir_resolves_relative_path_against_base_dir(tmp_path, monkeypatch):
    # 缺陷：validate_path 对相对路径用 resolve() 按进程 CWD 解析，而不是按 base_dir 解析。
    # 业务契约（docstring: base_dir = "Base directory for relative path resolution"）要求
    # 相对路径应相对 base_dir 解析；当前实现在 CWD 下解析，导致合法调用抛 SecurityError。
    monkeypatch.chdir(tmp_path)  # CWD 与 base_dir 不同，确保 bug 可暴露
    base = tmp_path / "base"
    sub = base / "subdir"
    sub.mkdir(parents=True)
    (sub / "a.txt").write_text("a")

    # 业务期望：应解析 base_dir/subdir 并返回其内容
    entries = SecureFileOperations.safe_list_dir("subdir", base_dir=base)
    assert entries == [sub / "a.txt"]
    # 强断言：返回的每个条目解析后都必须落在 base_dir 内
    for p in entries:
        resolved = p.resolve()
        assert resolved == sub or sub in resolved.parents


def test_SecureFileOperations_safe_list_dir_entries_must_stay_within_base_dir(tmp_path):
    # 业务不变量：base_dir 模式下返回的条目不得泄漏 base_dir 之外的路径（符号链接逃逸）。
    # validate_path 只校验目录本身，iterdir 返回未 resolve 的符号链接条目，可逃逸出 base_dir。
    base = tmp_path / "base"
    base.mkdir()
    outside = tmp_path / "outside.txt"
    outside.write_text("secret")
    (base / "leak.txt").symlink_to(outside)

    # 泄漏符号链接被过滤（原断言 len==1 与防逃逸断言自相矛盾——修正为过滤后空列表）
    entries = SecureFileOperations.safe_list_dir(base, base_dir=base)
    assert entries == [], f"泄漏符号链接应被过滤: {entries}"
    for p in entries:
        resolved = p.resolve()
        assert resolved == base or base in resolved.parents  # 条目解析后仍在 base_dir 内


def test_SecureFileOperations_safe_list_dir_rejects_file_path(tmp_path):
    # 不变量：传入文件路径（非目录）必须抛 FileOperationError，且不得返回任何内容
    f = tmp_path / "file.txt"
    f.write_text("x")

    with pytest.raises(FileOperationError) as exc_info:
        SecureFileOperations.safe_list_dir(f)
    assert "not a directory" in str(exc_info.value)  # 强断言：异常消息明确说明路径不是目录
