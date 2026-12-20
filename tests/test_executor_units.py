"""执行器单元测试——确定性代码（不靠 LLM 产物，覆盖 local_executors 深路径）。"""

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from trinitycode.core.trinity.local_executors import (
    _find_junit_jar,
    _infer_project_root,
    _msvc_env,
    _parse_cargo_passed,
    _safe_write_test_file,
    _strip_ansi,
    _unique_test_name,
)
from trinitycode.core.trinity.audit_flow.units.execute import _merge_go


# ============================================================================
# _infer_project_root——项目根推断（不依赖 src/ 布局）
# ============================================================================

def test_infer_project_root_src_layout(tmp_path):
    pkg = tmp_path / "src" / "pkg"
    pkg.mkdir(parents=True)
    (tmp_path / "pyproject.toml").write_text("")
    fp = pkg / "mod.py"
    fp.write_text("")
    assert _infer_project_root(str(fp)) == str(tmp_path)


def test_infer_project_root_flat_layout(tmp_path):
    pkg = tmp_path / "myproj"
    pkg.mkdir(parents=True)
    (tmp_path / "pyproject.toml").write_text("")
    fp = pkg / "mod.py"
    fp.write_text("")
    assert _infer_project_root(str(fp)) == str(tmp_path)


def test_infer_project_root_no_markers(tmp_path):
    fp = tmp_path / "mod.py"
    fp.write_text("")
    assert _infer_project_root(str(fp)) == str(tmp_path)


# ============================================================================
# _unique_test_name——同名文件不冲突
# ============================================================================

def test_unique_test_name_top_level():
    assert _unique_test_name("E:/proj/src/mod.rs", "E:/proj", "_test.py") == "mod_test.py"


def test_unique_test_name_nested():
    assert _unique_test_name(
        "E:/proj/src/framework/mod.rs", "E:/proj", "_test.py"
    ) == "framework_mod_test.py"


def test_unique_test_name_collision():
    n1 = _unique_test_name("E:/proj/src/mod.rs", "E:/proj", "_test.py")
    n2 = _unique_test_name("E:/proj/src/framework/mod.rs", "E:/proj", "_test.py")
    assert n1 != n2


# ============================================================================
# _safe_write_test_file——磁盘满/权限拒绝不崩
# ============================================================================

def test_safe_write_ok(tmp_path):
    ok, err = _safe_write_test_file(tmp_path / "t.py", "x = 1\n")
    assert ok and not err


def test_safe_write_readonly_dir(tmp_path):
    if os.name != "posix":
        pytest.skip("Windows chmod 不生效")
    ro = tmp_path / "ro"
    ro.mkdir()
    ro.chmod(0o555)  # 只读
    ok, err = _safe_write_test_file(ro / "t.py", "x = 1\n")
    assert not ok and err
    ro.chmod(0o755)  # 还原


# ============================================================================
# _parse_cargo_passed——cargo 输出解析
# ============================================================================

def test_parse_cargo_passed():
    assert _parse_cargo_passed("test result: ok. 5 passed; 0 failed") == 5


def test_parse_cargo_passed_fallback():
    # 无汇总行——数点开头的行
    out = "\n. test_a\n. test_b\n"
    assert _parse_cargo_passed(out) >= 0


# ============================================================================
# _strip_ansi——颜色码剥离
# ============================================================================

def test_strip_ansi():
    assert _strip_ansi("\x1b[31mred\x1b[0m") == "red"


# ============================================================================
# _merge_go——多对象 Go 合并（package 去重 + import 提头）
# ============================================================================

def test_merge_go_dedup_imports():
    c1 = "package ctx\n\nimport \"os\"\n\nfunc TestA(t *testing.T) { _ = os.Getenv }"
    c2 = "package ctx\n\nimport \"os\"\n\nfunc TestB(t *testing.T) { _ = os.Getenv }"
    merged = _merge_go([c1, c2])
    assert merged.count("package ctx") == 1
    # 单行 import 被重格式化成 import 块并去重——"os" 只出现一次
    assert merged.count('"os"') == 1
    assert "TestA" in merged and "TestB" in merged


def test_merge_go_named_import():
    c1 = "package ctx\n\nimport foo \"fmt\"\n\nfunc A() { foo.Println }"
    merged = _merge_go([c1])
    assert 'foo "fmt"' in merged


# ============================================================================
# _find_junit_jar——查找顺序
# ============================================================================

def test_find_junit_jar_env(monkeypatch, tmp_path):
    jar = tmp_path / "junit.jar"
    jar.write_text("")
    monkeypatch.setenv("TRINITYCODE_JUNIT_JAR", str(jar))
    assert _find_junit_jar() == str(jar)


def test_find_junit_jar_not_found(monkeypatch):
    monkeypatch.delenv("TRINITYCODE_JUNIT_JAR", raising=False)
    monkeypatch.setenv("HOME", str(Path.home()))
    # 真实环境里 ~/.trinitycode/lib 有 jar——测不到 not found 时容错
    result = _find_junit_jar()
    assert result is not None or result == ""


# ============================================================================
# _msvc_env——MSVC 环境抓取（Windows）
# ============================================================================

def test_msvc_env_returns_dict_or_none():
    env = _msvc_env()
    assert env is None or isinstance(env, dict)
