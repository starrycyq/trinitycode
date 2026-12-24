import json

import pytest

from trinitycode.config.settings import init_config, get_settings, reset_settings


@pytest.fixture
def isolated_home(monkeypatch, tmp_path):
    monkeypatch.setattr("pathlib.Path.home", classmethod(lambda cls: tmp_path))
    return tmp_path


@pytest.fixture
def clean_settings():
    reset_settings()
    yield
    reset_settings()


def _feed_inputs(monkeypatch, answers):
    iterator = iter(answers)

    def fake_input(_prompt=""):
        try:
            return next(iterator)
        except StopIteration:
            raise EOFError

    monkeypatch.setattr("builtins.input", fake_input)


def test_init_config_summary_shows_entered_api_url(monkeypatch, isolated_home, clean_settings, capsys):
    # Bug: 汇总行打印 settings.llm_provider，但该字段从未被赋值——
    # 用户输入了 API 地址，汇总却显示"（未设置）"。
    api_url = "https://api.example.com/v1"
    _feed_inputs(monkeypatch, [api_url, "gpt-4", "sk-test", "90"])
    init_config()
    captured = capsys.readouterr()
    # 业务期望：汇总应显示用户输入的接口地址
    assert api_url in captured.out


def test_init_config_eof_on_coverage_prompt_is_handled(monkeypatch, isolated_home, clean_settings):
    # Bug: coverage 的 input() 没有 try/except EOFError——
    # 在 coverage 提示处遇到 EOF 会直接抛异常，save_to_file 不会执行。
    _feed_inputs(monkeypatch, ["https://api.example.com/v1", "gpt-4", "sk-test"])
    # 业务期望：EOF 时应优雅降级，使用默认覆盖率并完成保存
    init_config()
    settings = get_settings()
    assert settings.target_coverage == 80.0
    config_path = isolated_home / ".trinitycode" / "config.json"
    assert config_path.exists()


def test_init_config_api_url_persisted_to_saved_config(monkeypatch, isolated_home, clean_settings):
    # Bug: 输入的 API 地址只写进 os.environ["TRINITYCODE_API_URL"]，
    # 从未赋给 settings 的任何字段——save_to_file 保存的 config.json 里
    # 没有接口地址。
    api_url = "https://api.example.com/v1"
    _feed_inputs(monkeypatch, [api_url, "gpt-4", "sk-test", "90"])
    init_config()
    config_path = isolated_home / ".trinitycode" / "config.json"
    data = json.loads(config_path.read_text(encoding="utf-8"))
    assert api_url in json.dumps(data)
    assert "gpt-4" in json.dumps(data)

import pytest
import os
from io import StringIO
from unittest.mock import patch
from trinitycode.config.settings import init_config, get_settings, reset_settings

@pytest.fixture(autouse=True)
def cleanup_env():
    reset_settings()
    yield
    for key in list(os.environ.keys()):
        if key.startswith('TRINITYCODE') or key == 'llm_api_url':
            del os.environ[key]
    reset_settings()

def test_init_config_coverage_eof_error_handled():
    inputs = ['https://api.example.com', 'gpt-4', '', '80']
    call_count = [0]

    def mock_input(*args):
        call_count[0] += 1
        if call_count[0] <= 3:
            return inputs[call_count[0] - 1]
        raise EOFError
    with patch('builtins.input', side_effect=mock_input):
        init_config()
    settings = get_settings()
    assert settings.target_coverage == 80.0

def test_init_config_coverage_out_of_range_resets_to_default():
    inputs = iter(['https://api.example.com', 'gpt-4', '', '150'])
    with patch('builtins.input', side_effect=lambda *a: next(inputs)):
        init_config()
    settings = get_settings()
    assert settings.target_coverage == 80.0

def test_init_config_coverage_invalid_string_resets_to_default():
    inputs = iter(['https://api.example.com', 'gpt-4', '', 'abc'])
    with patch('builtins.input', side_effect=lambda *a: next(inputs)):
        init_config()
    settings = get_settings()
    assert settings.target_coverage == 80.0

def test_init_config_coverage_zero_is_valid():
    inputs = iter(['https://api.example.com', 'gpt-4', '', '0'])
    with patch('builtins.input', side_effect=lambda *a: next(inputs)):
        init_config()
    settings = get_settings()
    assert settings.target_coverage == 0.0

# === init_config ===
import pytest
from unittest.mock import patch
from trinitycode.config.settings import init_config, get_settings, reset_settings


@pytest.fixture(autouse=True)
def reset_settings_fixture():
    reset_settings()
    yield
    reset_settings()


def test_init_config_bug_hardcoded_reset_on_invalid_string():
    # Bug: 覆盖率输入非数字字符串时，代码硬编码重置为 80.0，
    # 而非重置为原始默认覆盖率。业务逻辑：应保留/恢复用户之前设置的默认值。
    settings = get_settings()
    settings.target_coverage = 90.0  # 模拟用户已设置的非默认覆盖率

    inputs = iter(["https://api.example.com", "gpt-4", "sk-key", "abc"])

    with patch("builtins.input", side_effect=lambda _: next(inputs)):
        init_config()

    assert settings.target_coverage == 90.0, \
        f"无效覆盖率应重置为原始默认值 90.0，实际为 {settings.target_coverage}"


def test_init_config_bug_hardcoded_reset_on_out_of_range():
    # Bug: 覆盖率超出 [0,100] 范围时，代码硬编码重置为 80.0，
    # 而非重置为原始默认覆盖率。业务逻辑：应恢复用户之前设置的默认值。
    settings = get_settings()
    settings.target_coverage = 75.0  # 模拟用户已设置的非默认覆盖率

    inputs = iter(["https://api.example.com", "gpt-4", "sk-key", "150"])

    with patch("builtins.input", side_effect=lambda _: next(inputs)):
        init_config()

    assert settings.target_coverage == 75.0, \
        f"超出范围覆盖率应重置为原始默认值 75.0，实际为 {settings.target_coverage}"


def test_init_config_bug_no_url_validation():
    # Bug: api_url 接受任意字符串，无 URL 格式验证。
    # 业务逻辑：应验证 URL 格式（以 http:// 或 https:// 开头），拒绝无效格式。
    reset_settings()  # 单例跨测试残留——先重置
    settings = get_settings()
    settings.llm_api_url = ""  # 确保干净起点

    inputs = iter(["not-a-valid-url", "gpt-4", "sk-key", "80"])

    with patch("builtins.input", side_effect=lambda _: next(inputs)):
        init_config()

    assert settings.llm_api_url == "", \
        f"无效 URL 应被拒绝，实际被设置为 '{settings.llm_api_url}'"

# === get_settings ===
import threading
import pytest
from unittest.mock import patch
from trinitycode.config.settings import get_settings
import trinitycode.config.settings as settings_module

def test_get_settings_normal_case():
    # Bug: 异常处理中重置全局状态可能导致每次调用都重新创建实例，破坏单例语义
    settings_module._settings = None
    settings_module._settings_lock = threading.Lock()
    
    with patch('trinitycode.config.settings.Settings') as MockSettings:
        mock_instance = MockSettings.return_value
        mock_instance.load_from_file.return_value = None
        
        s1 = get_settings()
        s2 = get_settings()
        
        assert s1 is s2  # 单例缓存生效
        MockSettings.assert_called_once()  # 只创建一次

def test_get_settings_exception_resets_state():
    # Bug: 异常时重置 _settings 为 None，导致后续调用每次都重新创建实例
    settings_module._settings = None
    settings_module._settings_lock = threading.Lock()
    
    with patch('trinitycode.config.settings.Settings') as MockSettings:
        mock_instance = MockSettings.return_value
        mock_instance.load_from_file.side_effect = Exception("Load failed")
        
        with pytest.raises(Exception, match="Load failed"):
            get_settings()
        
        assert settings_module._settings is None  # 状态被重置

def test_get_settings_thread_safe_singleton():
    # Bug: 双重检查锁的读必须在锁内，否则可能读到未完成的实例
    settings_module._settings = None
    settings_module._settings_lock = threading.Lock()
    
    with patch('trinitycode.config.settings.Settings') as MockSettings:
        mock_instance = MockSettings.return_value
        mock_instance.load_from_file.return_value = None
        
        results = []
        threads = []
        
        def worker():
            results.append(get_settings())
        
        for _ in range(10):
            t = threading.Thread(target=worker)
            threads.append(t)
            t.start()
        
        for t in threads:
            t.join()
        
        assert all(r is results[0] for r in results)  # 所有线程获得同一实例
        MockSettings.assert_called_once()  # 只创建一次

def test_get_settings_constructor_failure():
    # Bug: 构造函数异常也应重置状态，使后续调用能重试
    settings_module._settings = None
    settings_module._settings_lock = threading.Lock()
    
    with patch('trinitycode.config.settings.Settings') as MockSettings:
        MockSettings.side_effect = Exception("Constructor failed")
        
        with pytest.raises(Exception, match="Constructor failed"):
            get_settings()
        
        assert settings_module._settings is None

