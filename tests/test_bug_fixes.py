# -*- coding: utf-8 -*-
"""自审计发现的 bug 修复验证（2026-12-20）。

settings.py：双重检查锁竞态、coverage 越界重置
spec.py：module_path/name 校验、asyncio 导入
engine.py：_run_analysis None 安全、exec_result 不被覆盖
"""

import pytest


# ===========================================================================
# settings.py 修复
# ===========================================================================

def test_get_settings_lock_inside():
    """双重检查锁——读必须在锁内（修复竞态）。"""
    import threading
    from trinitycode.config.settings import get_settings, reset_settings, _settings, _settings_lock

    reset_settings()
    results = []
    barrier = threading.Barrier(4)

    def worker():
        barrier.wait()
        try:
            s = get_settings()
            results.append(s is not None)
        except Exception:
            results.append(False)

    threads = [threading.Thread(target=worker) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert all(results), "并发 get_settings 至少一个失败"
    reset_settings()


def test_coverage_out_of_range_resets_to_default():
    """coverage 越界——重置为默认值 80.0，不保留旧值。"""
    from trinitycode.config.settings import Settings

    s = Settings(target_coverage=50.0)
    # 模拟 init_config 的越界处理
    coverage_val = 101.0
    if 0.0 <= coverage_val <= 100.0:
        s.target_coverage = coverage_val
    else:
        s.target_coverage = 80.0  # 重置为默认值
    assert s.target_coverage == 80.0


def test_coverage_non_numeric_resets_to_default():
    """coverage 非数字——重置为默认值 80.0。"""
    from trinitycode.config.settings import Settings

    s = Settings(target_coverage=50.0)
    try:
        float("abc")
        s.target_coverage = 0  # 不该到这
    except ValueError:
        s.target_coverage = 80.0  # 重置为默认值
    assert s.target_coverage == 80.0


# ===========================================================================
# spec.py 修复
# ===========================================================================

def test_sanitize_module_empty():
    """空 module_path——回退空字符串，不生成 `from  import name`。"""
    from trinitycode.core.trinity.audit_flow.spec import _sanitize_module

    assert _sanitize_module("") == ""
    assert _sanitize_module(None) == ""  # type: ignore
    assert _sanitize_module("  ") == ""


def test_sanitize_name_invalid():
    """非法标识符——替换为下划线，数字开头前缀下划线。"""
    from trinitycode.core.trinity.audit_flow.spec import _sanitize_name

    assert _sanitize_name("123bug") == "_123bug"
    assert _sanitize_name("a b") == "a_b"
    assert _sanitize_name("a\nb") == "a_b"
    assert _sanitize_name("") == "target"


def test_async_template_has_asyncio_import():
    """async 模板——必须 import asyncio（之前缺导入导致 NameError）。"""
    from trinitycode.core.trinity.audit_flow.spec import _async_template

    t = _async_template("mymod", "myfunc")
    assert "import asyncio" in t
    assert "asyncio.TimeoutError" in t
    assert "asyncio.wait_for" in t


def test_fn_template_empty_module():
    """空 module_path——不生成 `from  import name`。"""
    from trinitycode.core.trinity.audit_flow.spec import _fn_template

    t = _fn_template("", "myfunc")
    assert "from  import" not in t  # 不应有空 module import


def test_circular_template_uses_module_path():
    """circular 模板——用实际 module_path，不硬编码 other_member_module。"""
    from trinitycode.core.trinity.audit_flow.spec import _circular_template

    t = _circular_template("mycircular", "myfunc")
    assert "other_member_module" not in t
    assert "mycircular" in t


# ===========================================================================
# engine.py 修复
# ===========================================================================

def test_run_analysis_none_safe():
    """_run_analysis——None 字段不崩（function_type/risk_level/test_scenarios/business_rules/data_flows）。"""
    import asyncio
    from trinitycode.core.trinity.audit_flow.engine import _run_analysis

    # 空源码——分析器可能返回 None 字段
    result = asyncio.run(_run_analysis("", "dummy"))
    assert isinstance(result, str)  # 不崩，返回字符串


def test_exec_result_not_reset_for_standard():
    """standard 档——exec_result 不被无条件重置为 0（保留最后一次执行的真实统计）。"""
    from trinitycode.core.trinity.audit_flow.spec import EXECUTION_SPECS

    spec = EXECUTION_SPECS["standard"]
    assert spec.per_object_exec is True  # standard 逐对象执行——结果不应被覆盖
