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
