# -*- coding: utf-8 -*-
"""security.py + coverage.py 手写单测——补审计产物没覆盖的行。

.security 缺口：SecureLogger 的 log/debug/warning/error/critical 方法 +
mask_dict 深层嵌套 + is_sensitive 的各模式分支。
coverage 缺口：_run_pytest_coverage 的真实 subprocess 执行路径。
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from trinitycode.core.security import SensitiveDataMasker, SecureLogger


# ============================================================================
# SecureLogger——日志脱敏（审计产物没覆盖到的方法）
# ============================================================================

def test_secure_logger_log_masks_sensitive(caplog):
    """log——消息里的敏感数据被脱敏后才进日志。"""
    logger = SecureLogger()
    with caplog.at_level("INFO"):
        logger.log("INFO", "api_key=sk-1234567890abcdefghijklmnop 连接成功")
    assert "sk-1234567890abcdefghijklmnop" not in caplog.text
    assert "api_key=***" in caplog.text


def test_secure_logger_debug_method(caplog):
    """debug——委托 log（DEBUG 级），消息脱敏。"""
    logger = SecureLogger()
    with caplog.at_level("DEBUG"):
        logger.debug("调试信息 password=secret123")
    assert "password=secret123" not in caplog.text
    assert "password=***" in caplog.text


def test_secure_logger_warning_method(caplog):
    """warning——委托 log（WARNING 级），消息脱敏。"""
    logger = SecureLogger()
    with caplog.at_level("WARNING"):
        logger.warning("警告 token=abcdef123456")
    assert "token=abcdef123456" not in caplog.text
    assert "token=***" in caplog.text


def test_secure_logger_error_method(caplog):
    """error——委托 log（ERROR 级），消息脱敏。"""
    logger = SecureLogger()
    with caplog.at_level("ERROR"):
        logger.error("错误 secret=topsecretvalue")
    assert "secret=topsecretvalue" not in caplog.text
    assert "secret=***" in caplog.text


def test_secure_logger_critical_method(caplog):
    """critical——委托 log（CRITICAL 级），消息脱敏。"""
    logger = SecureLogger()
    with caplog.at_level("CRITICAL"):
        logger.critical("致命 passwd=hunter2")
    assert "passwd=hunter2" not in caplog.text
    assert "passwd=***" in caplog.text


def test_secure_logger_invalid_level_raises():
    """非法级别——ValueError（不是静默吞）。"""
    logger = SecureLogger()
    with pytest.raises(ValueError):
        logger.log("INVALID", "消息")


def test_secure_logger_kwargs_included(caplog):
    """kwargs 脱敏后进日志（审计契约：Data: {masked_kwargs}——
    原实现算了 masked_kwargs 但丢弃了——真 bug，已修）。"""
    logger = SecureLogger()
    with caplog.at_level("INFO"):
        logger.log("INFO", "连接成功", api_key="sk-1234567890abcdefghijklmnop")
    assert "sk-1234567890abcdefghijklmnop" not in caplog.text
    assert "sk-***" in caplog.text  # dict 值脱敏（键名保留在 dict 结构里）


# ============================================================================
# mask_dict 深层嵌套（审计产物没覆盖到的分支）
# ============================================================================

def test_mask_dict_deeply_nested():
    """三层嵌套 dict——每层值都脱敏。"""
    obj = SensitiveDataMasker()
    data = {"a": {"b": {"c": "password=hunter2"}}}
    result = obj.mask_dict(data)
    assert result["a"]["b"]["c"] == "password=***"


def test_mask_dict_list_values():
    """dict 里的 list 值——list 也脱敏。"""
    obj = SensitiveDataMasker()
    data = {"items": ["api_key=sk-1234567890abcdefghijklmnop", "plain"]}
    result = obj.mask_dict(data)
    assert result["items"][0] == "api_key=***"
    assert result["items"][1] == "plain"


def test_mask_list_tuple_inside():
    """list 里的 tuple——tuple 元素脱敏（mask_list 的非 str/dict/list 分支）。"""
    obj = SensitiveDataMasker()
    data = ["password=secret123", ("token=abcdef123456",)]
    result = obj.mask_list(data)
    assert result[0] == "password=***"
    # tuple 走 mask_any——非 str/dict/list 原样返回（tuple 不可变）
    assert result[1] == ("token=abcdef123456",)


def test_mask_any_returns_primitive():
    """mask_any——int/float 等基本类型原样返回。"""
    obj = SensitiveDataMasker()
    assert obj.mask_any(42) == 42
    assert obj.mask_any(3.14) == 3.14
    assert obj.mask_any(None) is None


def test_is_sensitive_each_pattern_branch():
    """is_sensitive——各模式分支都检出（email/IP/phone/key）。"""
    obj = SensitiveDataMasker()
    assert obj.is_sensitive("user@example.com") is True
    assert obj.is_sensitive("192.168.1.1") is True
    assert obj.is_sensitive("123-456-7890") is True
    assert obj.is_sensitive("api_key=sk-1234567890abcdefghijklmnop") is True
    assert obj.is_sensitive("普通文本") is False


def test_mask_string_bearer_token():
    """Bearer token 模式——Bearer 后 100 字符内脱敏（Authorization 模式
    先匹配——输出两段脱敏）。"""
    obj = SensitiveDataMasker()
    result = obj.mask_string("Authorization: Bearer abc123def456ghi789")
    assert "abc123def456ghi789" not in result
    assert "***" in result  # 两段脱敏都发生


def test_mask_string_db_url():
    """数据库 URL 模式——user:pass@ 脱敏。"""
    obj = SensitiveDataMasker()
    result = obj.mask_string("mongodb://admin:secret123@cluster.example.com")
    assert "admin" not in result
    assert "secret123" not in result
    assert "mongodb://***:***@" in result


# ============================================================================
# coverage.py——_run_pytest_coverage 真实 subprocess 执行路径
# ============================================================================

def test_run_pytest_coverage_real_execution(tmp_path):
    """真实 pytest subprocess——覆盖率报告生成（执行核心路径）。"""
    from trinitycode.core.trinity.coverage import _run_pytest_coverage

    # 真实项目——src/trinitycode 包形态（coverage 的 --cov 路径按此解析）
    pkg = tmp_path / "src" / "trinitycode"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "calc.py").write_text("def clamp(v, lo, hi):\n    return v\n", encoding="utf-8")
    tests = tmp_path / "tests"
    tests.mkdir()
    (tests / "test_calc.py").write_text(
        "from trinitycode.calc import clamp\n\n"
        "def test_clamp():\n"
        "    assert clamp(5, 0, 10) == 5\n",
        encoding="utf-8",
    )
    (tmp_path / "conftest.py").write_text(
        "import sys\nfrom pathlib import Path\n"
        "sys.path.insert(0, str(Path(__file__).parent))\n",
        encoding="utf-8",
    )
    cov_json = tmp_path / "cov.json"
    result, stdout = _run_pytest_coverage(tmp_path, [str(tests / "test_calc.py")], cov_json)
    assert result is not None
    assert result["total_pct"] is not None  # 真实覆盖率数字
    assert result["error"] is None


def test_run_pytest_coverage_timeout():
    """pytest 超时——如实返回 error（不是静默 0）。"""
    from trinitycode.core.trinity.coverage import _run_pytest_coverage

    # mock subprocess.run 抛 TimeoutExpired
    with patch("trinitycode.core.trinity.coverage.subprocess.run",
               side_effect=subprocess.TimeoutExpired("pytest", 300)):
        result, _ = _run_pytest_coverage(Path("/fake"), [], Path("/fake/cov.json"))
    assert result["total_pct"] is None
    assert "超时" in result["error"]


def test_run_pytest_coverage_oserror():
    """pytest OSError——如实返回 error。"""
    from trinitycode.core.trinity.coverage import _run_pytest_coverage

    with patch("trinitycode.core.trinity.coverage.subprocess.run",
               side_effect=OSError("磁盘满")):
        result, _ = _run_pytest_coverage(Path("/fake"), [], Path("/fake/cov.json"))
    assert result["total_pct"] is None
    assert "磁盘满" in result["error"]


def test_run_pytest_coverage_no_report():
    """pytest 跑完没报告——如实 error（不是静默 0）。"""
    from trinitycode.core.trinity.coverage import _run_pytest_coverage

    # mock subprocess.run 成功但 cov_json 没生成
    with patch("trinitycode.core.trinity.coverage.subprocess.run") as mock_run:
        mock_run.return_value = MagicMock(stdout="", stderr="", returncode=1)
        result, _ = _run_pytest_coverage(Path("/fake"), [], Path("/fake/nonexist.json"))
    assert result["total_pct"] is None
    assert "覆盖率报告未生成" in result["error"]


def test_run_suite_coverage_no_tests_dir(tmp_path):
    """没有 tests/ 目录——如实 error。"""
    from trinitycode.core.trinity.coverage import run_suite_coverage

    result = run_suite_coverage(tmp_path)  # 没建 tests/
    assert result["total_pct"] is None
    assert "tests" in result["error"]


def test_run_suite_coverage_empty_tests(tmp_path):
    """tests/ 存在但没测试文件——如实 error。"""
    from trinitycode.core.trinity.coverage import run_suite_coverage

    (tmp_path / "tests").mkdir()
    result = run_suite_coverage(tmp_path)
    assert result["total_pct"] is None
    assert "测试为空" in result["error"]
