# === get_masker ===
import pytest
import threading
from trinitycode.core.security import get_masker
from trinitycode.core.security import SensitiveDataMasker

def test_get_masker_returns_singleton_instance():
    # Bug/边界: get_masker 应返回单例——多次调用返回同一实例
    # 如果实现错误地每次创建新实例，则此测试失败
    masker1 = get_masker()
    masker2 = get_masker()
    assert masker1 is masker2, "get_masker should return the same singleton instance on repeated calls"

def test_get_masker_returns_correct_type():
    # Bug/边界: get_masker 应返回 SensitiveDataMasker 实例
    masker = get_masker()
    assert isinstance(masker, SensitiveDataMasker), "get_masker should return a SensitiveDataMasker instance"

def test_get_masker_thread_safe_singleton():
    # Bug/边界: 多线程并发调用 get_masker 应返回同一实例（双重检查锁正确性）
    results = []
    barrier = threading.Barrier(10)

    def call_get_masker():
        barrier.wait()
        results.append(get_masker())

    threads = [threading.Thread(target=call_get_masker) for _ in range(10)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    first = results[0]
    for r in results[1:]:
        assert r is first, "Concurrent get_masker calls should return the same singleton instance"

# === get_secure_logger ===
import threading
import pytest
from trinitycode.core import security
from trinitycode.core.security import get_secure_logger


def test_get_secure_logger_singleton_identity():
    # 业务逻辑：全局 secure logger 是单例——重复调用必须返回同一实例。
    # 若实现遗漏单例语义（每次调用都新建 SecureLogger），此测试失败。
    first = get_secure_logger()
    second = get_secure_logger()
    assert first is second
    assert isinstance(first, security.SecureLogger)


def test_get_secure_logger_concurrent_single_construction(monkeypatch):
    # 并发边界：N 个线程首次并发调用时，双检锁应保证 SecureLogger 只构造一次，
    # 且所有线程拿到同一实例。若内层判空缺失或锁未生效，会构造出多个实例。
    monkeypatch.setattr(security, "_global_logger", None)
    real_cls = security.SecureLogger
    count = 0
    count_lock = threading.Lock()

    def counting_cls(*args, **kwargs):
        nonlocal count
        with count_lock:
            count += 1
        return real_cls(*args, **kwargs)

    monkeypatch.setattr(security, "SecureLogger", counting_cls)

    results = []

    def worker():
        results.append(get_secure_logger())

    threads = [threading.Thread(target=worker) for _ in range(10)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert count == 1  # 强断言：整个并发过程只构造一次
    assert len({id(r) for r in results}) == 1  # 强断言：所有线程拿到同一实例
    assert isinstance(results[0], real_cls)


def test_get_secure_logger_retry_after_construction_failure(monkeypatch):
    # 异常路径：首次构造（get_masker 抛异常）时 _global_logger 必须保持 None，
    # 异常向上传播；下一次调用应重试并成功拿到实例。
    # 若实现把 None 缓存住、或吞掉异常后返回 None，此测试失败。
    monkeypatch.setattr(security, "_global_logger", None)
    real_masker = security.get_masker
    calls = {"n": 0}

    def flaky_masker():
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("masker init failed")
        return real_masker()

    monkeypatch.setattr(security, "get_masker", flaky_masker)

    with pytest.raises(RuntimeError):
        get_secure_logger()

    # 失败后全局状态未被污染，重试应成功
    logger = get_secure_logger()
    assert isinstance(logger, security.SecureLogger)
    assert calls["n"] == 2  # 强断言：get_masker 被重试调用
