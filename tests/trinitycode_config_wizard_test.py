import json
from pathlib import Path

import pytest

from trinitycode.config.wizard import ConfigWizard


def _feed(monkeypatch, answers):
    it = iter(answers)

    def fake_input(prompt=""):
        try:
            return next(it)
        except StopIteration:
            raise AssertionError(f"向导重复追问，输入已耗尽: {prompt}")

    monkeypatch.setattr("builtins.input", fake_input)


# BUG: run() 生成的 config 只有 api_url/api_key/model，而 _save_config 读取 config["llm_provider"]
# → 正常流程必然 KeyError；向导必须能完整跑通并落盘（且密钥不写入 config.json）。
def test_ConfigWizard_run_completes_and_persists_without_keyerror(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    cfg_dir = tmp_path / ".trinitycode"
    wizard = ConfigWizard(config_dir=cfg_dir)
    _feed(monkeypatch, ["https://api.example.com/v1/chat/completions", "sk-secret", "my-model", "1", "2"])

    config = wizard.run()

    assert config["api_url"] == "https://api.example.com/v1/chat/completions"
    assert config["model"] == "my-model"
    assert config["use_case"] == "quick"
    assert config["output_format"] == "json"

    data = json.loads((cfg_dir / "config.json").read_text(encoding="utf-8"))
    assert data["use_case"] == "quick"
    assert data["output_format"] == "json"
    assert "sk-secret" not in (cfg_dir / "config.json").read_text(encoding="utf-8")


# BUG: _select_api_config 对 api_url/model 有非空循环校验，唯独 api_key 直接接受空串；
# 业务不变量：必填的 API Key 为空必须重新追问，不能返回空值。
def test_ConfigWizard_select_api_config_rejects_empty_api_key(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    wizard = ConfigWizard(config_dir=tmp_path / ".trinitycode")
    _feed(monkeypatch, ["https://api.example.com/v1", "", "sk-real", "my-model"])

    result = wizard._select_api_config()

    assert result["api_key"] == "sk-real"
    assert result["model"] == "my-model"


# BUG: _save_config 依赖已废弃的 llm_provider 字段；对当前向导产出的配置结构应能正常保存，
# 且 .env 中必须写入 api_url/model（不含密钥）。
def test_ConfigWizard_save_config_accepts_wizard_config_shape(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    cfg_dir = tmp_path / ".trinitycode"
    wizard = ConfigWizard(config_dir=cfg_dir)
    config = {
        "api_url": "https://api.example.com/v1",
        "api_key": "sk-secret",
        "model": "my-model",
        "use_case": "comprehensive",
        "output_format": "html",
    }

    wizard._save_config(config)

    env_text = (tmp_path / ".env").read_text(encoding="utf-8")
    assert "TRINITYCODE_API_URL=https://api.example.com/v1" in env_text
    assert "TRINITYCODE_MODEL=my-model" in env_text
    assert "sk-secret" not in env_text
    assert "TRINITYCODE_TARGET_COVERAGE=85.0" in env_text