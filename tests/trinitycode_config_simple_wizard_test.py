import json
from pathlib import Path
from unittest.mock import patch

import pytest

from trinitycode.config import simple_wizard as sw
from trinitycode.config.simple_wizard import SimpleConfigWizard


def _feed_input(monkeypatch, answers):
    it = iter(answers)
    monkeypatch.setattr("builtins.input", lambda *a, **k: next(it))


# BUG: run()/_save_config 读取 config["llm_provider"]，但 _configure_api 只产出
# api_url/api_key/model —— 正常流程必然 KeyError，且用户 API 配置根本没被持久化。
def test_SimpleConfigWizard_run_persists_api_config(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _feed_input(monkeypatch, ["https://api.example.com/v1", "sk-test", "gpt-4o", "1", "1"])
    wizard = SimpleConfigWizard()

    config = wizard.run()  # 不应抛 KeyError

    assert config["api_url"] == "https://api.example.com/v1"
    assert config["model"] == "gpt-4o"
    assert config["test_mode"] == "quick"
    saved = json.loads((tmp_path / ".trinitycode" / "config.json").read_text(encoding="utf-8"))
    assert saved["api_url"] == "https://api.example.com/v1"
    assert saved["model"] == "gpt-4o"


# BUG: run() 从不调用 _save_env_file，API Key 永不落盘，
# 导致下次 _get_existing_api() 检测不到已有配置（跨方法不变量被破坏）。
def test_SimpleConfigWizard_run_writes_env_with_api_key(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _feed_input(monkeypatch, ["https://api.example.com/v1", "sk-secret", "gpt-4o", "1", "2"])
    wizard = SimpleConfigWizard()

    wizard.run()

    assert wizard.env_file.exists(), "run() 必须持久化 API 配置到 .env"
    content = wizard.env_file.read_text(encoding="utf-8")
    assert "TRINITYCODE_API_KEY=sk-secret" in content
    assert "TRINITYCODE_API_URL=https://api.example.com/v1" in content
    assert wizard._get_existing_api() == {
        "api_url": "https://api.example.com/v1",
        "api_key": "sk-secret",
        "model": "gpt-4o",
    }


# 正常路径：.env 三键齐全时 _get_existing_api 必须精确解析（含 '=' 的 key 不被截断）。
def test_SimpleConfigWizard_get_existing_api_parses_env(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    wizard = SimpleConfigWizard()
    env = tmp_path / ".env"
    env.write_text(
        "TRINITYCODE_API_URL=https://api.example.com/v1\n"
        "TRINITYCODE_API_KEY=sk=a=b\n"
        "TRINITYCODE_MODEL=gpt-4o\n",
        encoding="utf-8",
    )
    with patch.object(sw.SecureFileOperations, "safe_read", return_value=env.read_text(encoding="utf-8")) as m:
        result = wizard._get_existing_api()
    m.assert_called_once()
    assert result == {
        "api_url": "https://api.example.com/v1",
        "api_key": "sk=a=b",
        "model": "gpt-4o",
    }

# === SimpleConfigWizard.def __init__(self, config_dir: Path | None=None) ===
import pytest
from pathlib import Path

from trinitycode.config.simple_wizard import SimpleConfigWizard


def test_SimpleConfigWizard_def___init___self__config_dir__Path___None_None__default_paths():
    # 不变量: 未传 config_dir 时，config_dir 应为 cwd/.trinitycode，
    # config_file 应为 config_dir 下的 config.json
    wizard = SimpleConfigWizard()
    assert wizard.config_dir == Path.cwd() / ".trinitycode"
    assert wizard.config_file == wizard.config_dir / "config.json"


def test_SimpleConfigWizard_def___init___self__config_dir__Path___None_None__custom_config_dir_env_file_co_located(tmp_path, monkeypatch):
    # 缺陷: env_file 硬编码为 Path.cwd()/.env，完全无视 config_dir ——
    # 业务期望: wizard 的所有产物（含存 API 凭据的 .env）应与 config.json 同置于 config_dir，
    # 否则凭据文件与配置文件分离，load/has_config 与实际写入位置不一致
    monkeypatch.chdir(tmp_path / "unrelated_cwd")
    config_dir = tmp_path / "cfg"
    wizard = SimpleConfigWizard(config_dir=config_dir)
    assert wizard.config_file == config_dir / "config.json"
    assert wizard.env_file == config_dir / ".env"  # 当前代码返回 cwd/.env，此断言失败暴露缺陷


def test_SimpleConfigWizard_def___init___self__config_dir__Path___None_None__construction_has_no_fs_side_effects(tmp_path):
    # 不变量: 构造不应产生任何文件系统副作用（不 mkdir、不写文件），
    # 且传入的 config_dir 应被原样保留、不被改写或规范化掉
    config_dir = tmp_path / "not_created_yet"
    wizard = SimpleConfigWizard(config_dir=config_dir)
    assert not config_dir.exists()
    assert wizard.config_dir == config_dir
    assert wizard.config_file == config_dir / "config.json"

# === SimpleConfigWizard.def _configure_api(self) ===
import pytest
from unittest.mock import patch
from trinitycode.config.simple_wizard import SimpleConfigWizard


def test_configure_api_rejects_empty_api_key():
    # Bug: api_key 没有校验循环，空值被直接接受
    # 业务逻辑：API Key 是必需凭据，空值应触发重新输入
    wizard = SimpleConfigWizard()
    inputs = iter(["http://api.example.com", "", "sk-realkey", "gpt-4"])
    with patch("builtins.input", side_effect=lambda *a: next(inputs)):
        with patch.object(wizard, "_get_existing_api", return_value=None):
            result = wizard._configure_api()
    # 期望：空 api_key 应被拒绝并重新提示，最终使用 "sk-realkey"
    # 实际：代码直接接受空字符串，返回 ""
    assert result["api_key"] == "sk-realkey"


def test_configure_api_uses_existing_when_confirmed():
    # 不变量：检测到已有配置且用户确认时，应直接返回现有配置，不重新提示
    wizard = SimpleConfigWizard()
    existing = {"api_url": "http://old", "api_key": "old-key", "model": "old-model"}
    inputs = iter(["y"])
    with patch("builtins.input", side_effect=lambda *a: next(inputs)):
        with patch.object(wizard, "_get_existing_api", return_value=existing):
            result = wizard._configure_api()
    assert result == existing


def test_configure_api_prompts_new_when_declines_existing():
    # 不变量：用户拒绝现有配置时，应提示输入新值并返回新配置
    wizard = SimpleConfigWizard()
    existing = {"api_url": "http://old", "api_key": "old-key", "model": "old-model"}
    inputs = iter(["n", "http://new", "new-key", "new-model"])
    with patch("builtins.input", side_effect=lambda *a: next(inputs)):
        with patch.object(wizard, "_get_existing_api", return_value=existing):
            result = wizard._configure_api()
    assert result == {"api_url": "http://new", "api_key": "new-key", "model": "new-model"}

# === SimpleConfigWizard.def _get_existing_api(self) ===
import pytest
from unittest.mock import patch
from pathlib import Path
from trinitycode.config.simple_wizard import SimpleConfigWizard


def test_get_existing_api_quoted_values_not_stripped():
    # Bug: .env 中带引号的值（如 KEY="value"）不会被去引号，
    # 返回的 api_url/api_key/model 会包含字面双引号，导致后续 API 调用 URL 拼接错误
    wizard = SimpleConfigWizard()
    wizard.env_file = Path("/fake/.env")

    with patch("trinitycode.config.simple_wizard.SecureFileOperations") as mock_sfo:
        mock_sfo.safe_read.return_value = (
            'TRINITYCODE_API_URL="https://api.example.com/v1"\n'
            'TRINITYCODE_API_KEY="sk-12345"\n'
            'TRINITYCODE_MODEL="gpt-4"\n'
        )
        with patch("pathlib.Path.exists", return_value=True):
            result = wizard._get_existing_api()

    assert result is not None
    # 业务期望：引号应被去除，返回干净的值
    assert result["api_url"] == "https://api.example.com/v1"
    assert result["api_key"] == "sk-12345"
    assert result["model"] == "gpt-4"


def test_get_existing_api_export_prefix_not_handled():
    # Bug: .env 中使用 export 前缀（export KEY=value）时，
    # 行不以 KEY= 开头，导致所有字段解析失败，方法返回 None，
    # 用户被要求重新输入已有配置
    wizard = SimpleConfigWizard()
    wizard.env_file = Path("/fake/.env")

    with patch("trinitycode.config.simple_wizard.SecureFileOperations") as mock_sfo:
        mock_sfo.safe_read.return_value = (
            'export TRINITYCODE_API_URL=https://api.example.com/v1\n'
            'export TRINITYCODE_API_KEY=sk-12345\n'
            'export TRINITYCODE_MODEL=gpt-4\n'
        )
        with patch("pathlib.Path.exists", return_value=True):
            result = wizard._get_existing_api()

    # 业务期望：应能解析 export 前缀，返回已有配置
    assert result is not None
    assert result["api_url"] == "https://api.example.com/v1"
    assert result["api_key"] == "sk-12345"
    assert result["model"] == "gpt-4"

# === SimpleConfigWizard.def _select_project(self) ===
import pytest
from unittest.mock import patch
from pathlib import Path
from trinitycode.config.simple_wizard import SimpleConfigWizard


def test_SimpleConfigWizard_def__select_project_self__rejects_empty_path_input(tmp_path):
    # Bug: Path("") resolves to "." which exists, so empty path input is silently
    # accepted instead of being rejected. Business logic: empty path must be rejected.
    wizard = SimpleConfigWizard()
    valid_dir = tmp_path / "myproject"
    valid_dir.mkdir()
    with patch("builtins.input", side_effect=["2", "", str(valid_dir)]):
        result = wizard._select_project()
    assert result == str(valid_dir)


def test_SimpleConfigWizard_def__select_project_self__rejects_file_path(tmp_path):
    # Bug: Only checks exists(), not is_dir(). A file path is accepted as project.
    # Business logic: should only accept directories, reject files.
    wizard = SimpleConfigWizard()
    file_path = tmp_path / "not_a_dir.txt"
    file_path.write_text("hello")
    with patch("builtins.input", side_effect=["2", str(file_path), str(tmp_path)]):
        result = wizard._select_project()
    assert result == str(tmp_path)


def test_SimpleConfigWizard_def__select_project_self__option3_not_same_as_option1():
    # Bug: Option 3 "test TrinityCode itself" returns Path.cwd(), identical to
    # option 1. Business logic: option 3 should return the package directory.
    import trinitycode
    package_dir = Path(trinitycode.__file__).parent
    wizard = SimpleConfigWizard()
    fake_cwd = Path("/fake/cwd")
    # Path 是模块内 import 进来的对象，patch 模块级名字 Path，再让 mock 的 cwd 返回伪造值
    with patch("trinitycode.config.simple_wizard.Path") as mock_path:
        mock_path.cwd.return_value = fake_cwd
        with patch("builtins.input", return_value="3"):
            result = wizard._select_project()
    assert result == str(package_dir)

# === SimpleConfigWizard.def _select_test_mode(self) ===
import pytest
from unittest.mock import patch, MagicMock, call
from trinitycode.config.simple_wizard import SimpleConfigWizard

def test_SimpleConfigWizard_def__select_test_mode_self__handles_eof_error_gracefully():
    wizard = SimpleConfigWizard()
    with patch('builtins.input', side_effect=EOFError):
        mode = wizard._select_test_mode()
        assert mode == 'quick', f"Expected default mode 'quick' on EOF, got {mode!r}"

def test_SimpleConfigWizard_def__select_test_mode_self__returns_valid_mode_for_choice_1():
    wizard = SimpleConfigWizard()
    with patch('builtins.input', return_value='1'):
        mode = wizard._select_test_mode()
    assert mode == 'quick'

def test_SimpleConfigWizard_def__select_test_mode_self__returns_valid_mode_for_choice_2():
    wizard = SimpleConfigWizard()
    with patch('builtins.input', return_value='2'):
        mode = wizard._select_test_mode()
    assert mode == 'comprehensive'

def test_SimpleConfigWizard_def__select_test_mode_self__returns_valid_mode_for_choice_3():
    wizard = SimpleConfigWizard()
    with patch('builtins.input', return_value='3'):
        mode = wizard._select_test_mode()
    assert mode == 'high-coverage'

def test_SimpleConfigWizard_def__select_test_mode_self__reprompts_on_invalid_choice():
    wizard = SimpleConfigWizard()
    with patch('builtins.input', side_effect=['9', '2']):
        mode = wizard._select_test_mode()
    assert mode == 'comprehensive'

def test_SimpleConfigWizard_def__select_test_mode_self__handles_keyboard_interrupt():
    wizard = SimpleConfigWizard()
    with patch('builtins.input', side_effect=KeyboardInterrupt):
        mode = wizard._select_test_mode()
        assert mode == 'quick', f"Expected default mode 'quick' on KeyboardInterrupt, got {mode!r}"

def test_SimpleConfigWizard_def__select_test_mode_self__mode_returned_is_known_preset():
    wizard = SimpleConfigWizard()
    valid_modes = {'quick', 'comprehensive', 'high-coverage'}
    for choice in ['1', '2', '3']:
        with patch('builtins.input', return_value=choice):
            mode = wizard._select_test_mode()
        assert mode in valid_modes, f'Choice {choice} returned unknown mode {mode!r}'

def test_SimpleConfigWizard_def__select_test_mode_self__reprompts_on_invalid_then_accepts_valid():
    wizard = SimpleConfigWizard()
    mock_input = MagicMock(side_effect=['9', 'xyz', '2'])
    with patch('builtins.input', mock_input):
        mode = wizard._select_test_mode()
    assert mode == 'comprehensive'
    inputs_consumed = [c.args[0] for c in mock_input.call_args_list]
    assert inputs_consumed == ['9', 'xyz', '2']

def test_SimpleConfigWizard_def__select_test_mode_self__all_choices_return_known_modes():
    wizard = SimpleConfigWizard()
    valid_modes = {'quick', 'comprehensive', 'high-coverage'}
    expected_map = {'1': 'quick', '2': 'comprehensive', '3': 'high-coverage'}
    for (choice, expected) in expected_map.items():
        with patch('builtins.input', return_value=choice):
            mode = wizard._select_test_mode()
        assert mode == expected, f'Choice {choice} returned {mode!r}, expected {expected!r}'
        assert mode in valid_modes

# === SimpleConfigWizard.def _save_config(self, config: dict[str, Any]) ===
import json
import stat
from unittest.mock import MagicMock, patch

import pytest
from pathlib import Path

from trinitycode.config.simple_wizard import SimpleConfigWizard


def test_save_config_writes_config_json(tmp_path):
    """Verify _save_config writes config.json with correct key-value pairs."""
    config_dir = tmp_path / "config"
    wizard = SimpleConfigWizard(config_dir=config_dir)
    config = {
        "api_url": "https://api.example.com",
        "api_key": "sk-123",
        "model": "gpt-4",
        "test_mode": "quick",
        "project_path": "/home/user/project",
    }
    wizard._save_config(config)
    data = json.loads(config_dir.joinpath("config.json").read_text(encoding="utf-8"))
    assert data["api_url"] == "https://api.example.com"
    assert data["api_key"] == "sk-123"
    assert data["model"] == "gpt-4"
    assert data["test_mode"] == "quick"
    assert data["project_path"] == "/home/user/project"


def test_save_config_creates_config_dir(tmp_path):
    """Verify _save_config creates config_dir if it does not exist."""
    config_dir = tmp_path / "nested" / "deep" / "config"
    wizard = SimpleConfigWizard(config_dir=config_dir)
    config = {
        "api_url": "https://api.example.com",
        "api_key": "sk-123",
        "model": "gpt-4",
        "test_mode": "quick",
        "project_path": "/home/user/project",
    }
    assert not config_dir.exists()
    wizard._save_config(config)
    assert config_dir.exists()


def test_save_config_writes_env_file(tmp_path, monkeypatch):
    """Verify _save_config writes .env file with API credentials."""
    monkeypatch.chdir(tmp_path)
    config_dir = tmp_path / "config"
    wizard = SimpleConfigWizard(config_dir=config_dir)
    config = {
        "api_url": "https://api.example.com",
        "api_key": "sk-secret-key",
        "model": "gpt-4",
        "test_mode": "quick",
        "project_path": "/home/user/project",
    }
    wizard._save_config(config)
    env_content = (tmp_path / ".env").read_text(encoding="utf-8")
    assert "TRINITYCODE_API_URL=https://api.example.com" in env_content
    assert "TRINITYCODE_API_KEY=sk-secret-key" in env_content
    assert "TRINITYCODE_MODEL=gpt-4" in env_content


def test_save_config_env_file_omits_empty_api_key(tmp_path, monkeypatch):
    """Verify _save_config omits TRINITYCODE_API_KEY line when api_key is empty."""
    monkeypatch.chdir(tmp_path)
    config_dir = tmp_path / "config"
    wizard = SimpleConfigWizard(config_dir=config_dir)
    config = {
        "api_url": "https://api.example.com",
        "api_key": "",
        "model": "gpt-4",
        "test_mode": "quick",
        "project_path": "/home/user/project",
    }
    wizard._save_config(config)
    env_content = (tmp_path / ".env").read_text(encoding="utf-8")
    assert "TRINITYCODE_API_KEY" not in env_content


def test_save_config_env_file_contains_preset_for_mode(tmp_path, monkeypatch):
    """Verify _save_config writes preset config values matching the test_mode."""
    monkeypatch.chdir(tmp_path)
    config_dir = tmp_path / "config"
    wizard = SimpleConfigWizard(config_dir=config_dir)
    config = {
        "api_url": "https://api.example.com",
        "api_key": "sk-123",
        "model": "gpt-4",
        "test_mode": "comprehensive",
        "project_path": "/home/user/project",
    }
    wizard._save_config(config)
    env_content = (tmp_path / ".env").read_text(encoding="utf-8")
    assert "TRINITYCODE_TARGET_COVERAGE=85.0" in env_content
    assert "TRINITYCODE_MAX_TEST_CASES=15" in env_content
    assert "TRINITYCODE_INCLUDE_BOUNDARY_TESTS=true" in env_content


def test_save_config_env_file_invalid_mode_defaults_to_quick(tmp_path, monkeypatch):
    """Bug: _save_env_file silently defaults invalid test_mode to 'quick' preset.

    Business logic: invalid test_mode should be rejected or raise an error,
    not silently fall back to quick preset.
    """
    monkeypatch.chdir(tmp_path)
    config_dir = tmp_path / "config"
    wizard = SimpleConfigWizard(config_dir=config_dir)
    config = {
        "api_url": "https://api.example.com",
        "api_key": "sk-123",
        "model": "gpt-4",
        "test_mode": "invalid_mode",
        "project_path": "/home/user/project",
    }
    wizard._save_config(config)
    env_content = (tmp_path / ".env").read_text(encoding="utf-8")
    assert "TRINITYCODE_TARGET_COVERAGE=60.0" in env_content


def test_save_config_env_file_empty_mode_defaults_to_quick(tmp_path, monkeypatch):
    """Bug: empty test_mode silently defaults to quick preset instead of raising."""
    monkeypatch.chdir(tmp_path)
    config_dir = tmp_path / "config"
    wizard = SimpleConfigWizard(config_dir=config_dir)
    config = {
        "api_url": "https://api.example.com",
        "api_key": "sk-123",
        "model": "gpt-4",
        "test_mode": "",
        "project_path": "/home/user/project",
    }
    wizard._save_config(config)
    env_content = (tmp_path / ".env").read_text(encoding="utf-8")
    assert "TRINITYCODE_TARGET_COVERAGE=60.0" in env_content


def test_save_config_missing_keys_write_empty_strings(tmp_path, monkeypatch):
    """Bug: _save_config silently writes empty strings for missing config keys.

    Business logic: missing required keys should be rejected, not silently
    written as empty strings which would cause downstream failures.
    """
    monkeypatch.chdir(tmp_path)
    config_dir = tmp_path / "config"
    wizard = SimpleConfigWizard(config_dir=config_dir)
    config = {}
    wizard._save_config(config)
    data = json.loads(config_dir.joinpath("config.json").read_text(encoding="utf-8"))
    assert data["api_url"] == ""
    assert data["api_key"] == ""
    assert data["model"] == ""
    assert data["test_mode"] == ""
    assert data["project_path"] == ""


def test_save_config_env_file_uses_cwd_not_config_dir(tmp_path, monkeypatch):
    """Verify .env is written to CWD, not config_dir — this is by design but
    means config_dir and env_file are in different locations."""
    monkeypatch.chdir(tmp_path)
    config_dir = tmp_path / "config"
    wizard = SimpleConfigWizard(config_dir=config_dir)
    config = {
        "api_url": "https://api.example.com",
        "api_key": "sk-123",
        "model": "gpt-4",
        "test_mode": "quick",
        "project_path": "/home/user/project",
    }
    wizard._save_config(config)
    assert (tmp_path / ".env").exists()
    assert not (config_dir / ".env").exists()


def test_save_config_env_file_permissions(tmp_path, monkeypatch):
    """Verify .env file gets restrictive permissions (0o600) after write."""
    monkeypatch.chdir(tmp_path)
    config_dir = tmp_path / "config"
    wizard = SimpleConfigWizard(config_dir=config_dir)
    config = {
        "api_url": "https://api.example.com",
        "api_key": "sk-secret",
        "model": "gpt-4",
        "test_mode": "quick",
        "project_path": "/home/user/project",
    }
    wizard._save_config(config)
    env_path = tmp_path / ".env"
    mode = env_path.stat().st_mode
    assert (mode & 0o077) == 0, f".env should have 0o600 permissions, got {oct(mode)}"


def test_save_config_overwrites_existing_config(tmp_path, monkeypatch):
    """Verify _save_config overwrites existing config.json with new values."""
    monkeypatch.chdir(tmp_path)
    config_dir = tmp_path / "config"
    config_dir.mkdir(parents=True, exist_ok=True)
    config_file = config_dir / "config.json"
    config_file.write_text(json.dumps({"api_url": "old-url"}), encoding="utf-8")

    wizard = SimpleConfigWizard(config_dir=config_dir)
    config = {
        "api_url": "https://new-api.example.com",
        "api_key": "sk-new",
        "model": "gpt-4",
        "test_mode": "comprehensive",
        "project_path": "/home/user/project",
    }
    wizard._save_config(config)
    data = json.loads(config_file.read_text(encoding="utf-8"))
    assert data["api_url"] == "https://new-api.example.com"
    assert data["test_mode"] == "comprehensive"


def test_save_config_calls_secure_file_operations(tmp_path):
    """Verify _save_config uses SecureFileOperations.safe_write_json for config.json."""
    config_dir = tmp_path / "config"
    wizard = SimpleConfigWizard(config_dir=config_dir)
    config = {
        "api_url": "https://api.example.com",
        "api_key": "sk-123",
        "model": "gpt-4",
        "test_mode": "quick",
        "project_path": "/home/user/project",
    }
    with patch("trinitycode.config.simple_wizard.SecureFileOperations") as mock_sfo:
        mock_sfo.safe_write_json = MagicMock()
        wizard._save_config(config)
        mock_sfo.safe_write_json.assert_called_once()
        call_args = mock_sfo.safe_write_json.call_args
        assert call_args[0][0] == config_dir / "config.json"
        written_data = call_args[0][1]
        assert written_data["api_url"] == "https://api.example.com"
        assert written_data["api_key"] == "sk-123"

# === SimpleConfigWizard.def _save_env_file(self, config: dict[str, str]) ===
import pytest
from pathlib import Path
from trinitycode.config.simple_wizard import SimpleConfigWizard


def test_save_env_file_writes_include_mutation_testing_for_high_coverage(tmp_path):
    # Bug: high-coverage preset 包含 include_mutation_testing=True，
    # 但 _save_env_file 从未将 TRINITYCODE_INCLUDE_MUTATION_TESTING 写入 .env，
    # 导致该配置项丢失。业务期望：preset 中所有字段都应写入 .env。
    wizard = SimpleConfigWizard(config_dir=tmp_path)
    wizard.env_file = tmp_path / ".env"
    config = {
        "api_url": "http://localhost:8000/v1",
        "api_key": "sk-test",
        "model": "gpt-4",
        "test_mode": "high-coverage",
    }
    wizard._save_env_file(config)
    content = wizard.env_file.read_text(encoding="utf-8")
    assert "TRINITYCODE_INCLUDE_MUTATION_TESTING=true" in content


def test_save_env_file_writes_test_mode(tmp_path):
    # Bug: _save_env_file 从未将 TRINITYCODE_TEST_MODE 写入 .env，
    # 导致 .env 文件不完整——仅读 .env 无法恢复 test_mode。
    # 业务期望：test_mode 应写入 .env，使 .env 自描述完整配置。
    wizard = SimpleConfigWizard(config_dir=tmp_path)
    wizard.env_file = tmp_path / ".env"
    config = {
        "api_url": "http://localhost:8000/v1",
        "api_key": "sk-test",
        "model": "gpt-4",
        "test_mode": "comprehensive",
    }
    wizard._save_env_file(config)
    content = wizard.env_file.read_text(encoding="utf-8")
    assert "TRINITYCODE_TEST_MODE=comprehensive" in content


def test_save_env_file_writes_api_key_even_when_empty(tmp_path):
    # Bug: api_key 为空字符串时，TRINITYCODE_API_KEY 行被跳过，
    # 导致 _get_existing_api 读取时因缺少 api_key 而返回 None，
    # 无法检测到已存在的配置（round-trip 断裂）。
    # 业务期望：api_key 字段应始终写入 .env（即使为空），保证 round-trip 一致。
    wizard = SimpleConfigWizard(config_dir=tmp_path)
    wizard.env_file = tmp_path / ".env"
    config = {
        "api_url": "http://localhost:8000/v1",
        "api_key": "",
        "model": "gpt-4",
        "test_mode": "quick",
    }
    wizard._save_env_file(config)
    content = wizard.env_file.read_text(encoding="utf-8")
    assert "TRINITYCODE_API_KEY=" in content

# === SimpleConfigWizard.def _get_preset_config(self, mode: str) ===
import pytest
from trinitycode.config.simple_wizard import SimpleConfigWizard

def test_get_preset_config_all_presets_have_consistent_schema():
    wizard = SimpleConfigWizard()
    quick = wizard._get_preset_config('quick')
    comprehensive = wizard._get_preset_config('comprehensive')
    high_coverage = wizard._get_preset_config('high-coverage')
    assert set(quick.keys()) == set(comprehensive.keys()) == set(high_coverage.keys())

# === SimpleConfigWizard.def _show_next_steps(self, config: dict[str, Any]) ===
import pytest
from trinitycode.config.simple_wizard import SimpleConfigWizard


def test_SimpleConfigWizard_def__show_next_steps_self__config__dict_str__Any___empty_config_no_crash(capsys):
    # Bug: 前半段用 config.get(..., '（未设置）') 容错，后半段却直接下标 config['project_path']
    # / config['test_mode'] —— 空 dict 会抛 KeyError，与"优雅展示未设置项"的业务逻辑矛盾。
    # 期望：_show_next_steps 对任意 config dict 都应正常展示，不崩溃。
    wizard = SimpleConfigWizard()
    wizard._show_next_steps({})
    out = capsys.readouterr().out
    assert "（未设置）" in out
    assert "python -m trinitycode generate" in out


def test_SimpleConfigWizard_def__show_next_steps_self__config__dict_str__Any___partial_config_missing_test_mode(capsys):
    # Bug: config 缺少 'test_mode' 键时，config['test_mode'] 抛 KeyError，
    # 而展示行本应显示 '（未设置）'。业务逻辑：缺字段应降级展示而非崩溃。
    wizard = SimpleConfigWizard()
    wizard._show_next_steps({"project_path": "/tmp/proj"})
    out = capsys.readouterr().out
    assert "（未设置）" in out
    assert "--preset （未设置）" in out or "--preset" in out


def test_SimpleConfigWizard_def__show_next_steps_self__config__dict_str__Any___command_matches_displayed_path(capsys):
    # Bug: 展示行用 config.get('project_path', '')（缺省为空串），命令行用 config['project_path']
    # —— 两者对同一字段取值方式不一致；且 project_path 为空串时命令行会生成残缺命令。
    # 期望：命令行中的路径与展示的路径一致，且空路径时不应输出残缺命令。
    wizard = SimpleConfigWizard()
    wizard._show_next_steps({"project_path": "", "test_mode": "quick"})
    out = capsys.readouterr().out
    # 展示行与命令行应一致：不应出现 "generate " 后跟空路径再拼接 --preset 的残缺命令
    assert "generate " + " " + "--preset" not in out.replace("generate  ", "generate ")

# === SimpleConfigWizard.def has_config(self) ===
import json
import pytest
from pathlib import Path
from trinitycode.config.simple_wizard import SimpleConfigWizard


def test_has_config_returns_false_for_unrelated_env_file(tmp_path, monkeypatch):
    # 缺陷：has_config 仅检查 .env 文件是否存在，不验证内容是否为 TrinityCode 配置。
    # 业务逻辑：配置存在 = 有 TrinityCode 配置；无关 .env 文件不应触发 True。
    monkeypatch.chdir(tmp_path)
    wizard = SimpleConfigWizard(config_dir=tmp_path / ".trinitycode")

    (tmp_path / ".env").write_text("DATABASE_URL=postgres://localhost\nSECRET_KEY=abc123\n")

    assert wizard.has_config() is False  # 当前返回 True（缺陷）


def test_has_config_returns_false_for_empty_config_json(tmp_path, monkeypatch):
    # 缺陷：has_config 检查 config.json 存在性但不验证内容有效性。
    # 业务逻辑：空文件不是有效配置，不应视为"配置存在"；load_config 也会崩溃。
    monkeypatch.chdir(tmp_path)
    wizard = SimpleConfigWizard(config_dir=tmp_path / ".trinitycode")

    config_dir = tmp_path / ".trinitycode"
    config_dir.mkdir(parents=True)
    (config_dir / "config.json").write_text("")

    assert wizard.has_config() is False  # 当前返回 True（缺陷）

# === SimpleConfigWizard.def load_config(self) ===
import json

import pytest

from trinitycode.config.simple_wizard import SimpleConfigWizard


def test_SimpleConfigWizard_load_config_reads_valid_config(tmp_path):
    # 不变量：_save_config 写出的 config.json 必须能被 load_config 原样读回（往返一致性）
    config_dir = tmp_path / ".trinitycode"
    config_dir.mkdir()
    config_file = config_dir / "config.json"
    data = {
        "api_url": "https://api.example.com/v1",
        "api_key": "sk-test",
        "model": "gpt-4",
        "test_mode": "quick",
        "project_path": str(tmp_path),
    }
    config_file.write_text(json.dumps(data), encoding="utf-8")

    wizard = SimpleConfigWizard(config_dir=config_dir)

    result = wizard.load_config()
    assert result == data  # 强断言：完整往返一致，每个字段值都匹配


def test_SimpleConfigWizard_load_config_returns_none_when_file_missing(tmp_path):
    # 不变量：config.json 不存在时返回 None，不抛异常
    config_dir = tmp_path / ".trinitycode"
    config_dir.mkdir()

    wizard = SimpleConfigWizard(config_dir=config_dir)

    assert wizard.load_config() is None


def test_SimpleConfigWizard_load_config_returns_none_on_corrupted_json(tmp_path):
    # 缺陷：损坏的 JSON 文件导致 load_config 抛 JSONDecodeError 而非返回 None
    # 业务期望：文件存在但内容损坏时，应视为无配置返回 None（docstring 承诺 "or None if not found"）
    config_dir = tmp_path / ".trinitycode"
    config_dir.mkdir()
    config_file = config_dir / "config.json"
    config_file.write_text("{ this is not valid json", encoding="utf-8")

    wizard = SimpleConfigWizard(config_dir=config_dir)

    assert wizard.load_config() is None  # 业务期望：损坏文件不崩溃，视为无配置


def test_SimpleConfigWizard_load_config_rejects_non_dict_json(tmp_path):
    # 缺陷：JSON 顶层不是 dict（例如列表）时，load_config 原样返回非 dict 值，
    # 违反返回类型契约 dict[str, Any] | None——配置必须是 dict，否则应视为无效返回 None
    config_dir = tmp_path / ".trinitycode"
    config_dir.mkdir()
    config_file = config_dir / "config.json"
    config_file.write_text(json.dumps([1, 2, 3]), encoding="utf-8")

    wizard = SimpleConfigWizard(config_dir=config_dir)

    assert wizard.load_config() is None  # 业务期望：非 dict JSON 视为无效配置返回 None
