import threading
import pytest

from trinitycode.config import settings as settings_mod
from trinitycode.config.settings import get_settings


@pytest.fixture(autouse=True)
def _isolate(monkeypatch):
    # 隔离全局单例与环境变量，避免测试间互相污染
    monkeypatch.setenv("API_KEY", "test-key")
    monkeypatch.setenv("TRINITY_API_KEY", "test-key")
    monkeypatch.setenv("TRINITYCODE_API_KEY", "test-key")
    settings_mod.reset_settings()
    yield
    settings_mod.reset_settings()


def test_get_settings_singleton_loads_config_exactly_once(monkeypatch):
    # 边界/缓存：单例应只构造并加载一次，多次调用返回同一实例（不是每次重新 load）
    calls = []

    def fake_load(self):
        calls.append(1)
        self._audit_loaded = True
        return self

    monkeypatch.setattr(settings_mod.Settings, "load_from_file", fake_load, raising=False)

    first = get_settings()
    others = [get_settings() for _ in range(5)]

    assert len(calls) == 1  # 强断言：加载次数必须为 1
    assert all(o is first for o in others)
    assert getattr(first, "_audit_loaded", False) is True


def test_get_settings_never_publishes_partially_initialized_instance(monkeypatch):
    # Bug: 双检锁在锁外读取 _settings，而 _settings 在 load_from_file() 完成前就被赋值，
    # 并发线程会拿到「尚未加载配置」的半成品实例。业务期望：返回的实例必须已完成加载。
    started = threading.Event()
    release = threading.Event()
    results = {}

    def slow_load(self):
        started.set()
        release.wait(5)
        self._audit_loaded = True
        return self

    monkeypatch.setattr(settings_mod.Settings, "load_from_file", slow_load, raising=False)

    def worker(name):
        try:
            results[name] = get_settings()
        except BaseException as exc:  # noqa: BLE001
            results[name] = exc

    t1 = threading.Thread(target=worker, args=("first",), daemon=True)
    t1.start()
    assert started.wait(5), "加载未启动，测试前提不成立"

    t2 = threading.Thread(target=worker, args=("second",), daemon=True)
    t2.start()
    t2.join(1.0)  # 正确实现应阻塞等待加载完成；有 bug 时会立刻返回半成品

    release.set()
    t1.join(5)
    t2.join(5)

    assert not isinstance(results.get("first"), BaseException)
    assert not isinstance(results.get("second"), BaseException)
    assert results["second"] is results["first"]
    # 关键断言：任何线程拿到的实例都必须已加载完毕
    assert getattr(results["second"], "_audit_loaded", False) is True


def test_get_settings_load_failure_propagates_and_allows_clean_retry(monkeypatch):
    # 异常路径：load 失败必须原样抛出，且不能留下半成品缓存；下次调用应能成功加载
    attempts = []

    def flaky_load(self):
        attempts.append(1)
        if len(attempts) == 1:
            raise ValueError("boom")
        self._audit_loaded = True
        return self

    monkeypatch.setattr(settings_mod.Settings, "load_from_file", flaky_load, raising=False)

    with pytest.raises(ValueError, match="boom"):
        get_settings()

    assert settings_mod._settings is None  # 失败后不得缓存未初始化实例

    recovered = get_settings()
    assert len(attempts) == 2
    assert getattr(recovered, "_audit_loaded", False) is True
    assert get_settings() is recovered

import threading
import pytest
import trinitycode.config.settings as settings_module
from trinitycode.config.settings import Settings, get_settings, reset_settings


def test_get_settings_concurrent_reader_gets_fully_loaded_instance(monkeypatch):
    # Bug: _settings 在 load_from_file() 完成前就被发布（先赋值后加载），
    # 锁外快路径会把「未加载完成」的半成品实例返回给其它线程；业务上必须返回已加载实例。
    settings_module._settings = None
    started = threading.Event()
    release = threading.Event()
    finished = threading.Event()
    observed = {}
    errors = []

    def slow_load(self, *args, **kwargs):
        started.set()
        release.wait(3.0)
        finished.set()
        return None

    monkeypatch.setattr(Settings, "load_from_file", slow_load)

    def initializer():
        try:
            get_settings()
        except Exception as exc:  # pragma: no cover - 记录而非吞掉
            errors.append(exc)

    def reader():
        try:
            started.wait(3.0)
            value = get_settings()
            observed["loaded_at_return"] = finished.is_set()
            observed["value"] = value
        except Exception as exc:
            errors.append(exc)

    t1 = threading.Thread(target=initializer)
    t2 = threading.Thread(target=reader)
    try:
        t1.start()
        assert started.wait(3.0), "初始化线程未进入 load_from_file"
        t2.start()
        release.wait(0.3)
        release.set()
        t1.join(5.0)
        t2.join(5.0)

        assert errors == [], f"不应抛异常: {errors!r}"
        assert observed.get("loaded_at_return") is True, "读者拿到了尚未加载完成的半成品实例"
        assert observed.get("value") is settings_module._settings
    finally:
        release.set()
        settings_module._settings = None


def test_get_settings_retries_after_transient_load_failure(monkeypatch):
    # Bug 边界: 加载失败必须清理 _settings 并允许后续重试成功（不能缓存坏实例）。
    settings_module._settings = None
    calls = []

    def flaky_load(self, *args, **kwargs):
        calls.append(self)
        if len(calls) == 1:
            raise RuntimeError("transient io error")
        return None

    monkeypatch.setattr(Settings, "load_from_file", flaky_load)
    try:
        with pytest.raises(RuntimeError) as excinfo:
            get_settings()
        assert excinfo.value.args == ("transient io error",)
        assert settings_module._settings is None, "失败后不得留下半初始化单例"

        value = get_settings()
        assert isinstance(value, Settings)
        assert len(calls) == 2
        assert calls[1] is value
        assert settings_module._settings is value
    finally:
        settings_module._settings = None


def test_get_settings_initializes_exactly_once_under_thread_storm(monkeypatch):
    # 边界: 32 线程同时首次访问，双检锁必须保证只加载一次且返回同一实例。
    settings_module._settings = None
    load_calls = []
    results = []
    errors = []
    result_lock = threading.Lock()
    gate = threading.Barrier(32, timeout=10.0)

    def counting_load(self, *args, **kwargs):
        load_calls.append(self)
        return None

    monkeypatch.setattr(Settings, "load_from_file", counting_load)

    def worker():
        try:
            gate.wait()
            value = get_settings()
        except Exception as exc:
            with result_lock:
                errors.append(exc)
            return
        with result_lock:
            results.append(value)

    try:
        threads = [threading.Thread(target=worker) for _ in range(32)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(15.0)

        assert errors == [], f"并发获取不应抛异常: {errors!r}"
        assert len(results) == 32
        assert len(load_calls) == 1, f"load_from_file 应只执行 1 次，实际 {len(load_calls)} 次"
        first = results[0]
        assert isinstance(first, Settings)
        assert all(r is first for r in results), "所有线程必须拿到同一个单例实例"
        assert settings_module._settings is first
    finally:
        settings_module._settings = None


def test_get_settings_load_failure_propagates_and_releases_lock(monkeypatch):
    # Bug: 异常路径若未正确退出 with 块会留下被占用的锁，导致后续调用永久死锁；
    # 业务上原始异常必须原样抛出，且锁必须可再次获取。
    settings_module._settings = None

    def boom(self, *args, **kwargs):
        raise ValueError("config file corrupted")

    monkeypatch.setattr(Settings, "load_from_file", boom)
    try:
        with pytest.raises(ValueError) as excinfo:
            get_settings()
        assert excinfo.value.args == ("config file corrupted",)
        assert settings_module._settings is None

        lock = settings_module._settings_lock
        acquired = lock.acquire(blocking=False)
        assert acquired is True, "异常后全局锁未释放，后续调用会死锁"
        if acquired:
            lock.release()
    finally:
        settings_module._settings = None


def test_get_settings_loads_the_instance_it_returns_and_caches(monkeypatch):
    # Bug: 加载的目标实例与最终返回/缓存的实例必须是同一个，且第二次调用不得重复加载。
    settings_module._settings = None
    seen = []

    def recording_load(self, *args, **kwargs):
        seen.append(self)
        return None

    monkeypatch.setattr(Settings, "load_from_file", recording_load)
    try:
        first = get_settings()
        second = get_settings()
        assert len(seen) == 1, f"缓存命中时不应重复加载，实际 {len(seen)} 次"
        assert seen[0] is first, "被加载的实例与返回的实例不是同一个"
        assert second is first
        assert settings_module._settings is first
    finally:
        settings_module._settings = None


def test_get_settings_after_reset_rebuilds_and_reloads(monkeypatch):
    # 边界: reset_settings() 之后必须重新构建并重新加载，不能返回旧实例或跳过加载。
    settings_module._settings = None
    loads = []

    def counting_load(self, *args, **kwargs):
        loads.append(self)
        return None

    monkeypatch.setattr(Settings, "load_from_file", counting_load)
    try:
        first = get_settings()
        reset_settings()
        assert settings_module._settings is None, "reset 后全局单例应被清空"

        second = get_settings()
        assert second is not first, "reset 后必须返回新实例"
        assert len(loads) == 2, f"reset 后应重新加载一次，实际加载 {len(loads)} 次"
        assert loads[1] is second
        assert settings_module._settings is second
    finally:
        settings_module._settings = None

import pytest

from trinitycode.config import settings as settings_module
from trinitycode.config.settings import init_config


class _FakeSettings:
    """最小 Settings 替身：只记录字段与落盘调用，避免真实写文件。"""

    def __init__(self):
        self.llm_provider = ""
        self.llm_model = ""
        self.llm_api_key = ""
        self.target_coverage = 80.0
        self.save_calls = 0

    def save_to_file(self):
        self.save_calls += 1


@pytest.fixture
def fake_settings(monkeypatch):
    st = _FakeSettings()
    monkeypatch.setattr(settings_module, "get_settings", lambda: st)
    monkeypatch.delenv("TRINITYCODE_API_URL", raising=False)
    return st


def _feed(monkeypatch, answers):
    it = iter(answers)

    def _input(prompt=""):
        val = next(it)
        if isinstance(val, BaseException):
            raise val
        return val

    monkeypatch.setattr("builtins.input", _input)


def test_init_config_normal_case(fake_settings, monkeypatch):
    # 正常路径：四项输入均有效，覆盖率应精确落为 95.0 且仅落盘一次。
    _feed(monkeypatch, ["https://api.example.com/v1", "gpt-4o-mini", "sk-abc", "95"])
    init_config()
    assert fake_settings.llm_model == "gpt-4o-mini"
    assert fake_settings.llm_api_key == "sk-abc"
    assert fake_settings.target_coverage == 95.0
    assert fake_settings.save_calls == 1


def test_init_config_eof_on_coverage_uses_default(fake_settings, monkeypatch):
    # Bug: 覆盖率 input 未捕获 EOFError（其余三项都捕获了），非交互/管道输入结束时会崩溃，
    # 业务期望：EOF 时沿用默认覆盖率并正常保存配置，不抛异常。
    _feed(monkeypatch, ["https://api.example.com/v1", "gpt-4o-mini", "sk-abc", EOFError()])
    init_config()
    assert fake_settings.target_coverage == 80.0
    assert fake_settings.save_calls == 1


def test_init_config_api_url_not_stored_in_provider_field(fake_settings, monkeypatch):
    # Bug: 接口地址被写进 llm_provider（供应商名）字段，语义污染；
    # 业务期望：URL 只存环境变量/专用地址字段，llm_provider 不应等于 URL。
    url = "https://api.example.com/v1"
    _feed(monkeypatch, [url, "gpt-4o-mini", "", ""])
    init_config()
    assert fake_settings.llm_provider != url
    assert fake_settings.llm_model == "gpt-4o-mini"

import os
import pytest
from trinitycode.config import settings as settings_module
from trinitycode.config.settings import init_config


class _StubSettings:
    """最小 Settings 替身：记录字段与保存调用，避免真实落盘。"""

    def __init__(self, coverage=80.0):
        self.api_url = ""
        self.llm_provider = ""
        self.llm_model = ""
        self.llm_api_key = ""
        self.target_coverage = coverage
        self.save_calls = 0

    def save_to_file(self):
        self.save_calls += 1


def _install(monkeypatch, tmp_path, stub, answers):
    """answers: 字符串列表；元素为 EOF 表示该次 input 抛 EOFError。"""
    seq = iter(answers)

    def fake_input(prompt=""):
        try:
            val = next(seq)
        except StopIteration:
            raise EOFError
        if val is EOF:
            raise EOFError
        return val

    monkeypatch.setattr("builtins.input", fake_input)
    monkeypatch.setattr(settings_module, "get_settings", lambda: stub)
    monkeypatch.setattr(settings_module.Path, "home", lambda: tmp_path)
    # 隔离 os.environ：函数内部直接写 os.environ，替换成副本防止泄漏
    monkeypatch.setattr(os, "environ", dict(os.environ))
    return stub


def test_init_config_coverage_eof_should_fallback_to_default(monkeypatch, tmp_path):
    # Bug: 覆盖率 input 未包 try/except EOFError（前三项都包了），
    # 非交互/管道输入结束时业务上应回退默认值并保存，而不是抛异常中断。
    stub = _install(monkeypatch, tmp_path, _StubSettings(coverage=80.0),
                    ["https://api.example.com/v1", "gpt-4o", "sk-abc", EOF])
    init_config()
    assert stub.target_coverage == 80.0
    assert stub.save_calls == 1


def test_init_config_coverage_out_of_range_keeps_default(monkeypatch, tmp_path):
    # 边界: 101 / -0.5 超出 [0,100]，业务上必须保留默认覆盖率且不写入非法值。
    stub = _install(monkeypatch, tmp_path, _StubSettings(coverage=75.0),
                    ["", "", "", "101"])
    init_config()
    assert stub.target_coverage == 75.0

    stub2 = _install(monkeypatch, tmp_path, _StubSettings(coverage=75.0),
                     ["", "", "", "-0.5"])
    init_config()
    assert stub2.target_coverage == 75.0
    assert stub2.save_calls == 1


def test_init_config_api_url_written_to_wrong_field(monkeypatch, tmp_path):
    # Bug: 接口地址被塞进 llm_provider（注释自称“临时”），
    # 业务上应写入 api_url 字段，llm_provider 不应被 URL 污染。
    url = "https://api.example.com/v1"
    stub = _install(monkeypatch, tmp_path, _StubSettings(), [url, "gpt-4o", "", ""])
    init_config()
    assert stub.api_url == url
    assert stub.llm_provider != url
    assert os.environ.get("TRINITYCODE_API_URL") == url