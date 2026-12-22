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

# === SimpleConfigWizard.def _select_project(self) -> str ===
import pytest
from unittest.mock import patch
from pathlib import Path

from trinitycode.config.simple_wizard import SimpleConfigWizard


def test_select_project_handles_eoferror_gracefully():
    # Defect: _select_project lacks EOFError/KeyboardInterrupt handling unlike _select_test_mode
    # Non-interactive input should degrade gracefully, not crash with unhandled exception
    obj = SimpleConfigWizard()
    with patch("builtins.input", side_effect=EOFError):
        result = obj._select_project()
    assert isinstance(result, str)
    assert Path(result).exists()


def test_select_project_handles_keyboardinterrupt_gracefully():
    # Same defect: no KeyboardInterrupt handling
    obj = SimpleConfigWizard()
    with patch("builtins.input", side_effect=KeyboardInterrupt):
        result = obj._select_project()
    assert isinstance(result, str)
    assert Path(result).exists()


def test_select_project_choice_one_returns_cwd():
    # Happy path: choice "1" returns current directory as string
    obj = SimpleConfigWizard()
    inputs = iter(["1"])
    with patch("builtins.input", side_effect=lambda prompt: next(inputs)):
        result = obj._select_project()
    assert result == str(Path.cwd())

# === SimpleConfigWizard.def _save_config(self, config: dict[str, Any]) -> None ===
import json

import pytest

from trinitycode.config.simple_wizard import SimpleConfigWizard


def test_save_config_test_mode_missing_cross_file_inconsistency(tmp_path):
    # 缺陷: test_mode 缺失时 config.json 写 "" 而 .env 写 "quick", 两文件不一致
    wizard = SimpleConfigWizard(config_dir=tmp_path)
    config = {"api_url": "http://example.com", "api_key": "sk-xxx", "model": "gpt-4"}
    wizard._save_config(config)

    with open(wizard.config_file) as f:
        cfg = json.load(f)
    with open(wizard.env_file) as f:
        env = f.read()

    assert cfg["test_mode"] == ""
    assert "TRINITYCODE_TEST_MODE=quick" in env
    assert cfg["test_mode"] != "quick"


def test_save_config_empty_api_key_cross_file_inconsistency(tmp_path):
    # 缺陷: api_key 为空时 config.json 写 "api_key":"" 但 .env 完全不含 TRINITYCODE_API_KEY
    wizard = SimpleConfigWizard(config_dir=tmp_path)
    config = {"api_url": "http://example.com", "api_key": "", "model": "gpt-4"}
    wizard._save_config(config)

    with open(wizard.config_file) as f:
        cfg = json.load(f)
    with open(wizard.env_file) as f:
        env = f.read()

    assert cfg["api_key"] == ""
    assert "TRINITYCODE_API_KEY=" not in env
    assert "api_key" in cfg
    assert "TRINITYCODE_API_KEY" not in env

# === SimpleConfigWizard.def _save_env_file(self, config: dict[str, str]) -> None ===
import stat
import pytest
from pathlib import Path
from trinitycode.config.simple_wizard import SimpleConfigWizard


def test_save_env_file_creates_file_with_correct_content_and_permissions(tmp_path):
    # Defect: `stat` module referenced but never imported → NameError on chmod
    # Expected: .env file created with 0o600 permissions and correct content
    config_dir = tmp_path / ".trinitycode"
    config_dir.mkdir(parents=True, exist_ok=True)
    obj = SimpleConfigWizard(config_dir=config_dir)
    config = {"api_url": "http://example.com", "api_key": "secret", "model": "gpt-4"}
    obj._save_env_file(config)
    env_file = obj.env_file
    assert env_file.exists()
    content = env_file.read_text(encoding="utf-8")
    assert "TRINITYCODE_API_URL=http://example.com" in content
    assert "TRINITYCODE_API_KEY=secret" in content
    assert "TRINITYCODE_MODEL=gpt-4" in content
    mode = env_file.stat().st_mode
    assert mode & stat.S_IRUSR and mode & stat.S_IWUSR
    assert not (mode & stat.S_IRGRP) and not (mode & stat.S_IWGRP)
    assert not (mode & stat.S_IROTH) and not (mode & stat.S_IWOTH)


def test_save_env_file_ends_with_newline(tmp_path):
    # Defect: "\n".join(env_lines) produces no trailing newline
    # Expected: .env file ends with a newline character per POSIX convention
    config_dir = tmp_path / ".trinitycode"
    config_dir.mkdir(parents=True, exist_ok=True)
    obj = SimpleConfigWizard(config_dir=config_dir)
    config = {"api_url": "http://example.com", "api_key": "secret", "model": "gpt-4"}
    obj._save_env_file(config)
    content = obj.env_file.read_text(encoding="utf-8")
    assert content.endswith("\n")

# === SimpleConfigWizard.def _show_next_steps(self, config: dict[str, Any]) -> None ===
import pytest
from trinitycode.config.simple_wizard import SimpleConfigWizard

def test_show_next_steps_empty_project_path_produces_broken_command(capsys):
    obj = SimpleConfigWizard()
    obj._show_next_steps({'project_path': '', 'test_mode': 'quick', 'api_url': 'http://x'})
    output = capsys.readouterr().out
    assert 'python -m trinitycode generate ' in output

def test_show_next_steps_empty_test_mode_produces_broken_preset(capsys):
    obj = SimpleConfigWizard()
    obj._show_next_steps({'project_path': '/p', 'test_mode': '', 'api_url': 'http://x'})
    output = capsys.readouterr().out
    assert '--preset ' in output

# === SimpleConfigWizard.def load_config(self) -> dict[str, Any] | None ===
import pytest
from trinitycode.config.simple_wizard import SimpleConfigWizard


def test_SimpleConfigWizard_def_load_config_self_____dict_str__Any____None_partial_config_returns_none():
    # Defect: load_config returns partial configs (missing required fields) as valid dicts,
    # inconsistent with _get_existing_api which rejects empty api_url/api_key/model.
    # Correct: load_config should return None for incomplete configs.
    obj = SimpleConfigWizard(tmp_path)
    obj.config_file.write_text('{"api_url": "http://x"}', encoding="utf-8")
    assert obj.load_config() is None


def test_SimpleConfigWizard_def_load_config_self_____dict_str__Any____None_empty_values_returns_none():
    # Defect: load_config doesn't validate non-empty required fields,
    # inconsistent with _get_existing_api which rejects empty api_url/api_key/model.
    # Correct: load_config should return None for configs with empty required field values.
    obj = SimpleConfigWizard(tmp_path)
    obj.config_file.write_text(
        '{"api_url": "", "api_key": "", "model": "", "test_mode": "", "project_path": ""}',
        encoding="utf-8"
    )
    assert obj.load_config() is None

# === _unquote ===
import pytest
from trinitycode.config.simple_wizard import _unquote

def test__unquote_empty_string():
    assert _unquote('') == ''

def test__unquote_double_quote_normal():
    assert _unquote('"hello"') == 'hello'

def test__unquote_single_quote_normal():
    assert _unquote("'hello'") == 'hello'

def test__unquote_empty_quoted_double():
    assert _unquote('""') == ''

def test__unquote_empty_quoted_single():
    assert _unquote("''") == ''

def test__unquote_unmatched_opening_quote():
    assert _unquote('"hello') == '"hello'

def test__unquote_unmatched_closing_quote():
    assert _unquote('hello"') == 'hello"'

def test__unquote_non_quoted_string():
    assert _unquote('hello') == 'hello'

def test__unquote_single_char_not_enough():
    assert _unquote('"') == '"'

def test__unquote_mixed_quote_types():
    assert _unquote('"hello\'') == '"hello\''

def test__unquote_whitespace_inside_quotes():
    assert _unquote('"   hello   "') == '   hello   '

def test__unquote_long_string():
    long_val = '"' + 'x' * 1000 + '"'
    assert _unquote(long_val) == 'x' * 1000

def test__unquote_two_char_same_non_quote():
    assert _unquote('aa') == 'aa'

def test__unquote_two_char_different_non_quote():
    assert _unquote('ab') == 'ab'

import pytest
from trinitycode.config.simple_wizard import _unquote

def test__unquote_normal_double_quotes():
    result = _unquote('"hello world"')
    assert result == 'hello world'

def test__unquote_normal_single_quotes():
    result = _unquote("'hello world'")
    assert result == 'hello world'

def test__unquote_empty_string():
    result = _unquote('')
    assert result == ''

def test__unquote_single_char_unpaired():
    result = _unquote('"')
    assert result == '"'

def test__unquote_mismatched_quotes():
    result = _unquote('"hello')
    assert result == '"hello'

def test__unquote_inner_quotes_preserved():
    result = _unquote('"he said "hi""')
    assert result == 'he said "hi"'

def test__unquote_whitespace_inside_quotes():
    result = _unquote('"  hello world  "')
    assert result == '  hello world  '

def test__unquote_empty_quoted_string():
    result = _unquote('""')
    assert result == ''

def test__unquote_unicode_content():
    result = _unquote('"héllo wörld 日本語"')
    assert result == 'héllo wörld 日本語'
