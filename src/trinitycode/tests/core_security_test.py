"""Tests for trinitycode.core.security.get_masker"""
import threading
from unittest.mock import patch, MagicMock

import pytest

from trinitycode.core.security import get_masker
from trinitycode.core.security import SensitiveDataMasker


# ---------------------------------------------------------------------------
# 单例一致性：两次调用必须返回同一个对象
# 如果实现错误（例如每次 new 一个），此测试会失败
# ---------------------------------------------------------------------------
def test_get_masker_returns_same_instance():
    first = get_masker()
    second = get_masker()
    assert first is second, "get_masker must return the same singleton instance"
    assert isinstance(first, SensitiveDataMasker)


# ---------------------------------------------------------------------------
# 返回值类型：必须是 SensitiveDataMasker 实例
# ---------------------------------------------------------------------------
def test_get_masker_returns_sensitivedatamasker_instance():
    result = get_masker()
    assert type(result) is SensitiveDataMasker, (
        f"Expected exact SensitiveDataMasker type, got {type(result).__name__}"
    )


# ---------------------------------------------------------------------------
# 线程安全：并发调用 get_masker 后，所有线程拿到的必须是同一个对象
# 如果 double-checked locking 写错（例如锁内未做二次检查），可能产生多个实例
# ---------------------------------------------------------------------------
def test_get_masker_thread_safety():
    with patch(
        "trinitycode.core.security._global_masker", None
    ):
        results = []
        errors = []

        def worker():
            try:
                results.append(get_masker())
            except Exception as e:
                errors.append(e)

        threads = [threading.Thread(target=worker) for _ in range(200)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert not errors, f"Unexpected errors in threads: {errors}"
        unique = set(id(r) for r in results)
        assert len(unique) == 1, (
            f"Thread safety violated: {len(unique)} distinct instances created"
        )


# ---------------------------------------------------------------------------
# 构造器异常传播：如果 SensitiveDataMasker() 抛出异常，
# get_masker 应让异常向上传播，且 _global_masker 应保持 None（下次可重试）
# ---------------------------------------------------------------------------
def test_get_masker_propagates_constructor_exception():
    with patch(
        "trinitycode.core.security._global_masker", None
    ), patch(
        "trinitycode.core.security.SensitiveDataMasker",
        side_effect=RuntimeError("boom"),
    ):
        with pytest.raises(RuntimeError, match="boom"):
            get_masker()

        # 异常后 _global_masker 不应被污染
        import trinitycode.core.security as sec
        assert sec._global_masker is None, (
            "_global_masker should remain None after constructor failure"
        )

        # 下次调用应重新尝试构造
        with patch(
            "trinitycode.core.security.SensitiveDataMasker"
        ) as mock_cls:
            mock_cls.return_value = MagicMock(spec=SensitiveDataMasker)
            result = get_masker()
            assert result is mock_cls.return_value


# ---------------------------------------------------------------------------
# 外部将 _global_masker 预置为非 None 值时，get_masker 应直接返回它，
# 不应重新构造
# ---------------------------------------------------------------------------
def test_get_masker_respects_pre_set_value():
    sentinel = object()
    with patch("trinitycode.core.security._global_masker", sentinel):
        result = get_masker()
        assert result is sentinel, (
            "When _global_masker is already set, get_masker must return it as-is"
        )


# ---------------------------------------------------------------------------
# 边界：_singleton_lock 不存在或损坏时，行为应可预期
# 如果锁对象被替换为非 Lock 对象，with 语句会抛 AttributeError/TypeError
# ---------------------------------------------------------------------------
def test_get_masker_with_broken_lock():
    with patch(
        "trinitycode.core.security._global_masker", None
    ), patch(
        "trinitycode.core.security._singleton_lock", "not-a-lock"
    ):
        with pytest.raises((AttributeError, TypeError)):
            get_masker()


# ---------------------------------------------------------------------------
# 重置后再次调用：模拟测试间清理，确认每次 reset 后行为一致
# ---------------------------------------------------------------------------
def test_get_masker_after_reset():
    with patch("trinitycode.core.security._global_masker", None) as mock_global:
        a = get_masker()
        assert isinstance(a, SensitiveDataMasker)

        # 模拟外部重置
        mock_global.__set__(None) if hasattr(mock_global, '__set__') else None
        # 直接操作模块属性更可靠
        import trinitycode.core.security as sec
        sec._global_masker = None

        b = get_masker()
        assert isinstance(b, SensitiveDataMasker)
        # 重置后应是新实例
        assert a is not b, "After reset, a new instance should be created"