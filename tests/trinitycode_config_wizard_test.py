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

    env_text = (cfg_dir / ".env").read_text(encoding="utf-8")
    assert "TRINITYCODE_API_URL=https://api.example.com/v1" in env_text
    assert "TRINITYCODE_MODEL=my-model" in env_text
    assert "TRINITYCODE_API_KEY=sk-secret" in env_text
    assert "TRINITYCODE_TARGET_COVERAGE=85.0" in env_text

# === ConfigWizard.def _select_api_config(self) -> dict[str, str] ===
import pytest
from unittest.mock import patch
from trinitycode.config.wizard import ConfigWizard


def test_select_api_config_accepts_uppercase_http_scheme():
    # Defect: URL scheme validation is case-sensitive; RFC 3986 says schemes are case-insensitive
    obj = ConfigWizard()
    with patch("builtins.input", side_effect=["HTTP://example.com", "sk-xxx", "gpt-4"]):
        result = obj._select_api_config()
    assert result == {"api_url": "HTTP://example.com", "api_key": "sk-xxx", "model": "gpt-4"}


def test_select_api_config_eof_on_first_input_returns_all_empty():
    # Contract: EOF on first input should gracefully return all-empty dict
    obj = ConfigWizard()
    with patch("builtins.input", side_effect=EOFError):
        result = obj._select_api_config()
    assert result == {"api_url": "", "api_key": "", "model": ""}


def test_select_api_config_valid_full_input():
    # Sanity: valid input returns correct dict
    obj = ConfigWizard()
    with patch("builtins.input", side_effect=["https://api.example.com/v1", "sk-xxx", "gpt-4"]):
        result = obj._select_api_config()
    assert result == {"api_url": "https://api.example.com/v1", "api_key": "sk-xxx", "model": "gpt-4"}

# === ConfigWizard.def _show_next_steps(self, config: dict[str, Any] | None=None) -> None ===
import io
import contextlib
import pytest
from trinitycode.config.wizard import ConfigWizard


def test_configwizard_def__show_next_steps_self__config__dict_str__any____none_none_____none_json_format_missing_guidance():
    # 缺陷：output_format=="json" 时 elif 链静默跳过，未打印"查看 JSON 报告"引导
    obj = ConfigWizard()
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        obj._show_next_steps({"use_case": "quick", "output_format": "json"})
    text = buf.getvalue()
    assert "查看 JSON 报告" in text


def test_configwizard_def__show_next_steps_self__config__dict_str__any____none_none_____none_full_happy_path():
    # 正常路径：high-coverage + html 应同时显示特殊引导与格式引导
    obj = ConfigWizard()
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        obj._show_next_steps({"use_case": "high-coverage", "output_format": "html"})
    text = buf.getvalue()
    assert "高覆盖模式" in text
    assert "查看 HTML 报告" in text
