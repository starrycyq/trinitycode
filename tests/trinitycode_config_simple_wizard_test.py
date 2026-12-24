import json
import os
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
    env = tmp_path / ".trinitycode" / ".env"
    (tmp_path / ".trinitycode").mkdir()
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

# === SimpleConfigWizard.def __init__(self, config_dir: Path | None=None) -> None ===
import pytest
from pathlib import Path
import tempfile
from trinitycode.config.simple_wizard import SimpleConfigWizard

def test_SimpleConfigWizard_def___init___config_dir_valid_directory():
    with tempfile.TemporaryDirectory() as tmp:
        obj = SimpleConfigWizard(config_dir=Path(tmp))
        assert obj.config_dir == Path(tmp)
        assert obj.config_file == Path(tmp) / 'config.json'
        assert obj.env_file == Path(tmp) / '.env'

# === SimpleConfigWizard.def run(self) -> dict[str, Any] ===


# === SimpleConfigWizard.def _configure_api(self) -> dict[str, str] ===
import pytest
from unittest.mock import patch
from pathlib import Path
from trinitycode.config.simple_wizard import SimpleConfigWizard

def test_simpleconfigwizard_def__configure_api_self_____dict_str__str__existing_api_with_inline_comment_corrupted(tmp_path):
    # 损坏的 .env（行内注释污染）——_get_existing_api 解析失败（patch 模拟 None）
    env_content = 'TRINITYCODE_API_URL=http://localhost:8080 # production endpoint\nTRINITYCODE_API_KEY=sk-xxx\nTRINITYCODE_MODEL=gpt-4\n'
    (tmp_path / ".env").write_text(env_content, encoding="utf-8")
    with patch.object(SimpleConfigWizard, '_get_existing_api', return_value=None), patch('builtins.input', side_effect=['n', 'http://new', 'sk-new', 'gpt-4']):
        obj = SimpleConfigWizard(config_dir=tmp_path)
        result = obj._configure_api()
    assert result['api_url'] == 'http://new'

def test_simpleconfigwizard_def__configure_api_self_____dict_str__str__existing_api_used_when_user_yes():
    bad_env = 'TRINITYCODE_API_URL=http://x # bad\nTRINITYCODE_API_KEY=sk-bad\nTRINITYCODE_MODEL=gpt-4\n'
    with patch.object(SimpleConfigWizard, '_get_existing_api', return_value={'api_url': 'http://x # bad', 'api_key': 'sk-bad', 'model': 'gpt-4'}), patch('builtins.input', return_value='y'):
        obj = SimpleConfigWizard(config_dir=Path('/tmp/tc_test_2'))
        result = obj._configure_api()
    assert result['api_url'] == 'http://x # bad'

# === SimpleConfigWizard.def _get_existing_api(self) -> dict[str, str] | None ===
import pytest
from trinitycode.config.simple_wizard import SimpleConfigWizard


def test_simpleconfigwizard_def__get_existing_api_self_____dict_str__str____none_strips_inline_comment(tmp_path):
    # 缺陷：.env 行内注释（# 后跟空格）未被剥离，解析值包含注释文本
    env_content = "TRINITYCODE_API_URL=http://x # production\nTRINITYCODE_API_KEY=secret\nTRINITYCODE_MODEL=m"
    env_file = tmp_path / ".env"
    env_file.write_text(env_content)
    obj = SimpleConfigWizard(config_dir=tmp_path)
    result = obj._get_existing_api()
    assert result == {"api_url": "http://x", "api_key": "secret", "model": "m"}


def test_simpleconfigwizard_def__get_existing_api_self_____dict_str__str____none_tolerates_spaces_around_equals(tmp_path):
    # 缺陷：等号两侧有空格时（KEY = value）前缀匹配失败，key 被跳过，方法返回 None 而非正确解析
    env_content = "TRINITYCODE_API_URL = http://x\nTRINITYCODE_API_KEY=secret\nTRINITYCODE_MODEL=m"
    env_file = tmp_path / ".env"
    env_file.write_text(env_content)
    obj = SimpleConfigWizard(config_dir=tmp_path)
    result = obj._get_existing_api()
    assert result == {"api_url": "http://x", "api_key": "secret", "model": "m"}

# === SimpleConfigWizard.def _select_project(self) -> str ===
import pytest
from unittest.mock import patch
from pathlib import Path

from trinitycode.config.simple_wizard import SimpleConfigWizard


def test_simpleconfigwizard_def__select_project_self_____str_handles_eof_gracefully():
    # Defect: _select_project lacks EOFError/KeyboardInterrupt handling that _select_test_mode has;
    # Ctrl+D during input crashes the wizard instead of falling back gracefully
    obj = SimpleConfigWizard()
    with patch("builtins.input", side_effect=EOFError):
        result = obj._select_project()
    assert result == str(Path.cwd())


def test_simpleconfigwizard_def__select_project_self_____str_handles_keyboardinterrupt_gracefully():
    # Defect: _select_project lacks KeyboardInterrupt handling that _select_test_mode has;
    # Ctrl+C during input crashes the wizard instead of falling back gracefully
    obj = SimpleConfigWizard()
    with patch("builtins.input", side_effect=KeyboardInterrupt):
        result = obj._select_project()
    assert result == str(Path.cwd())

# === SimpleConfigWizard.def _select_test_mode(self) -> str ===
import pytest
from unittest.mock import patch
from trinitycode.config.simple_wizard import SimpleConfigWizard


def test_SimpleConfigWizard_def__select_test_mode_self_____str_valid_choice_1_returns_quick():
    # Defect: choice "1" must map to "quick", not silently default to "quick" on EOF.
    obj = SimpleConfigWizard()
    with patch("builtins.input", return_value="1"):
        result = obj._select_test_mode()
    assert result == "quick"


def test_SimpleConfigWizard_def__select_test_mode_self_____str_valid_choice_2_returns_comprehensive():
    # Defect: choice "2" must map to "comprehensive", not silently default.
    obj = SimpleConfigWizard()
    with patch("builtins.input", return_value="2"):
        result = obj._select_test_mode()
    assert result == "comprehensive"


def test_SimpleConfigWizard_def__select_test_mode_self_____str_invalid_input_retries_not_returns():
    # Defect: invalid input must not return prematurely; it must loop and retry.
    obj = SimpleConfigWizard()
    with patch("builtins.input", side_effect=["0", "4", "abc", "1"]):
        result = obj._select_test_mode()
    assert result == "quick"

# === SimpleConfigWizard.def _save_config(self, config: dict[str, Any]) -> None ===


# === SimpleConfigWizard.def _save_env_file(self, config: dict[str, str]) -> None ===
import pytest
from trinitycode.config.simple_wizard import SimpleConfigWizard


def test_simpleconfigwizard_def__save_env_file_self__config__dict_str__str______none_conditional_writes_match_api_key_pattern(tmp_path):
    # 缺陷: api_key 条件写入(if api_key)，但 api_url/model 始终写入(即使为空)——不一致
    # 正确行为: 空值也应条件写入，与 api_key 保持一致
    obj = SimpleConfigWizard(config_dir=tmp_path)
    config = {"api_url": "", "api_key": "", "model": ""}
    obj._save_env_file(config)
    content = obj.env_file.read_text()
    assert "TRINITYCODE_API_URL=" not in content
    assert "TRINITYCODE_API_KEY=" not in content
    assert "TRINITYCODE_MODEL=" not in content


def test_simpleconfigwizard_def__save_env_file_self__config__dict_str__str______none_creates_parent_directory(tmp_path):
    # 缺陷: _save_env_file 未创建父目录，依赖 _save_config 先 mkdir——脆弱
    # 正确行为: _save_env_file 应确保父目录存在
    nested_dir = tmp_path / "a" / "b" / "c"
    obj = SimpleConfigWizard(config_dir=nested_dir)
    config = {"api_url": "http://x", "api_key": "k", "model": "m"}
    obj._save_env_file(config)
    assert nested_dir.exists()
    assert obj.env_file.exists()

# === SimpleConfigWizard.def __init__(self, config_dir: Path | None=None) -> None ===

