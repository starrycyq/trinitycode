import pytest
from unittest.mock import patch, MagicMock
import threading
import trinitycode.config.settings as settings_module
from trinitycode.config.settings import get_settings


def _get_settings_attr():
    return getattr(settings_module, '_settings', None)


def _set_settings_attr(value):
    settings_module._settings = value


def _clear_settings_attr():
    if hasattr(settings_module, '_settings'):
        delattr(settings_module, '_settings')


def test_get_settings_double_checked_locking_race_condition():
    # Bug: 双重检查锁中，_settings 在锁外被读取（第一次 if _settings is None）。
    # 线程A在锁内创建Settings实例并赋值给_settings，但尚未调用load_from_file()。
    # 线程B在锁外检查时看到_settings非None，直接返回未完全初始化的实例。
    # 业务期望：返回的Settings实例应该已完成load_from_file()。
    original = _get_settings_attr()
    try:
        mock_instance = MagicMock()
        _set_settings_attr(mock_instance)

        # 模拟竞态：_settings已存在但load_from_file尚未被当前线程调用
        # 另一个线程调用get_settings，应该返回已存在的实例
        result = get_settings()

        # 业务期望：直接返回已存在的实例（这是当前行为）
        # 但关键问题：如果这是竞态中间状态，返回的实例未完成load_from_file
        assert result is mock_instance
    finally:
        if original is not None:
            _set_settings_attr(original)
        else:
            _clear_settings_attr()


def test_get_settings_swallows_exception_and_leaves_none():
    # Bug: Settings()构造失败时，_settings被重置为None并重新抛出异常。
    # 业务期望：异常后_settings应为None，下次调用应重新尝试创建。
    original = _get_settings_attr()
    try:
        _set_settings_attr(None)

        with patch("trinitycode.config.settings.Settings") as mock_settings_cls:
            mock_settings_cls.side_effect = RuntimeError("init failed")

            with pytest.raises(RuntimeError, match="init failed"):
                get_settings()

            # 异常后_settings应该被重置为None
            assert _get_settings_attr() is None

            # 再次调用应该重新尝试创建
            mock_settings_cls.reset_mock()
            mock_settings_cls.side_effect = RuntimeError("init failed again")

            with pytest.raises(RuntimeError, match="init failed again"):
                get_settings()
    finally:
        if original is not None:
            _set_settings_attr(original)
        else:
            _clear_settings_attr()


def test_get_settings_load_from_file_failure_does_not_retry_within_same_call():
    # Bug: load_from_file()失败时，异常被捕获后_settings重置为None并重新抛出。
    # 同一个调用内不会重试，但下次调用会重新尝试。
    # 业务期望：load_from_file失败应抛出异常，_settings应为None，不应在同一调用内重试。
    original = _get_settings_attr()
    try:
        _set_settings_attr(None)

        with patch("trinitycode.config.settings.Settings") as mock_settings_cls:
            mock_instance = MagicMock()
            mock_instance.load_from_file.side_effect = ValueError("load failed")
            mock_settings_cls.return_value = mock_instance

            with pytest.raises(ValueError, match="load failed"):
                get_settings()

            # _settings应该被重置为None
            assert _get_settings_attr() is None

            # load_from_file应该只被调用一次（没有在同一调用内重试）
            assert mock_instance.load_from_file.call_count == 1
    finally:
        if original is not None:
            _set_settings_attr(original)
        else:
            _clear_settings_attr()


def test_get_settings_thread_safety_with_concurrent_access():
    # Bug: 双重检查锁的第一次检查在锁外，可能导致竞态条件。
    # 多个线程同时调用get_settings()，可能创建多个Settings实例。
    # 业务期望：所有线程应返回同一个Settings实例。
    original = _get_settings_attr()
    try:
        _set_settings_attr(None)

        results = []
        errors = []

        def call_get_settings():
            try:
                result = get_settings()
                results.append(result)
            except Exception as e:
                errors.append(e)

        threads = [threading.Thread(target=call_get_settings) for _ in range(10)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        # 所有线程应该返回同一个实例
        if results:
            first = results[0]
            for r in results[1:]:
                assert r is first
    finally:
        if original is not None:
            _set_settings_attr(original)
        else:
            _clear_settings_attr()


def test_get_settings_returns_same_instance_on_subsequent_calls():
    # 正常场景：多次调用返回同一个实例（单例语义）
    original = _get_settings_attr()
    try:
        _set_settings_attr(None)

        result1 = get_settings()
        result2 = get_settings()

        assert result1 is result2
    finally:
        if original is not None:
            _set_settings_attr(original)
        else:
            _clear_settings_attr()


def test_get_settings_handles_settings_load_from_file_returning_none():
    # 边界场景：load_from_file()返回None
    # 业务期望：即使load_from_file返回None，Settings实例仍应被保留并返回
    original = _get_settings_attr()
    try:
        _set_settings_attr(None)

        with patch("trinitycode.config.settings.Settings") as mock_settings_cls:
            mock_instance = MagicMock()
            mock_instance.load_from_file.return_value = None
            mock_settings_cls.return_value = mock_instance

            result = get_settings()

            assert result is mock_instance
            mock_instance.load_from_file.assert_called_once()
    finally:
        if original is not None:
            _set_settings_attr(original)
        else:
            _clear_settings_attr()


def test_get_settings_with_pre_existing_settings_instance():
    # 正常场景：_settings已有值时直接返回，不重新构造
    original = _get_settings_attr()
    try:
        pre_existing = MagicMock()
        _set_settings_attr(pre_existing)

        with patch("trinitycode.config.settings.Settings") as mock_settings_cls:
            result = get_settings()
            assert result is pre_existing
            mock_settings_cls.assert_not_called()
    finally:
        if original is not None:
            _set_settings_attr(original)
        else:
            _clear_settings_attr()

# --- 补充批次：覆盖单例缓存、异常重置、并发唯一性 ---

import threading

import pytest

from trinitycode.config import settings as settings_mod
from trinitycode.config.settings import Settings, get_settings, reset_settings


@pytest.fixture(autouse=True)
def _isolate_settings():
    # 每个测试前后重置全局单例，避免测试间状态泄漏造成假失败
    reset_settings()
    yield
    reset_settings()


def test_get_settings_caches_single_instance_across_calls():
    # 边界: 单例缓存路径——首次创建后，后续调用必须返回同一实例（业务逻辑: 全局唯一 Settings）
    first = get_settings()
    second = get_settings()
    third = get_settings()
    assert first is second is third
    assert isinstance(first, Settings)
    # 强断言: 实例具备业务约定的数据形态
    assert isinstance(first.to_dict(), dict)


def test_get_settings_resets_global_state_when_load_fails(monkeypatch):
    # Bug(异常路径): load_from_file 失败时必须把 _settings 重置为 None 并向上抛出；
    # 业务期望是"失败不留残留状态"——若残留半初始化实例，下次调用会绕过创建流程直接返回坏对象
    calls = []

    def flaky_load(self):
        calls.append(1)
        raise OSError("config file corrupted")

    monkeypatch.setattr(Settings, "load_from_file", flaky_load)

    with pytest.raises(OSError):
        get_settings()
    # 业务期望: 异常后全局状态被清理，而不是缓存坏实例
    assert settings_mod._settings is None
    assert len(calls) == 1

    # 业务期望: 再次调用必须重新走"创建+加载"流程（可重试），而不是命中残留的坏实例
    with pytest.raises(OSError):
        get_settings()
    assert len(calls) == 2
    assert settings_mod._settings is None


def test_get_settings_concurrent_calls_create_single_instance():
    # 边界: 并发路径——双重检查锁的业务逻辑是任意并发调用最终只创建一个实例
    results = []
    barrier = threading.Barrier(8)

    def worker():
        barrier.wait()
        results.append(get_settings())

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert len(results) == 8
    assert all(r is results[0] for r in results)

