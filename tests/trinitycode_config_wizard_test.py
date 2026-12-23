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

# === ConfigWizard.def __init__(self, config_dir: Path | None=None) -> None ===
import pytest
from pathlib import Path
from trinitycode.config.wizard import ConfigWizard


def test_configwizard_def___init___self__config_dir__path___none_none_____none_rejects_non_path_input():
    # Defect: config_dir typed as Path|None but no runtime validation; string stored as-is, violates Path invariant
    obj = ConfigWizard(config_dir="/some/path")
    assert isinstance(obj.config_dir, Path)


def test_configwizard_def___init___self__config_dir__path___none_none_____none_empty_path_becomes_cwd():
    # Defect: empty Path() falls back to cwd/.trinitycode silently, losing caller intent
    obj = ConfigWizard(config_dir=Path())
    assert obj.config_dir == Path.cwd() / ".trinitycode"


def test_configwizard_def___init___self__config_dir__path___none_none_____none_explicit_dir_preserved():
    # Invariant: explicit config_dir must be preserved exactly, not coerced to cwd fallback
    custom = Path("/tmp/my_trinitycode")
    obj = ConfigWizard(config_dir=custom)
    assert obj.config_dir == custom
    assert obj.config_file == custom / "config.json"
    assert obj.env_file == custom / ".env"

# === ConfigWizard.def _select_use_case(self) -> str ===
import pytest
from unittest.mock import patch
from trinitycode.config.wizard import ConfigWizard


def test_select_use_case_valid_choices_map_correctly():
    # choice→return 映射必须正确；若映射错则此测试暴露
    obj = ConfigWizard()
    with patch("builtins.input", side_effect=["1", "2", "3", "4"]):
        assert obj._select_use_case() == "quick"
        assert obj._select_use_case() == "comprehensive"
        assert obj._select_use_case() == "high-coverage"
        assert obj._select_use_case() == "debug"


def test_select_use_case_invalid_input_rejected():
    # 非法输入必须循环重试，不能静默返回；若 else 分支缺失则此测试暴露
    obj = ConfigWizard()
    with patch("builtins.input", side_effect=["abc", "2"]):
        assert obj._select_use_case() == "comprehensive"


def test_select_use_case_eof_returns_quick_default():
    # EOFError 应返回默认 "quick"；若默认值被篡改则此测试暴露
    obj = ConfigWizard()
    with patch("builtins.input", side_effect=EOFError):
        assert obj._select_use_case() == "quick"

# === ConfigWizard.def _select_output_format(self) -> str ===
import pytest
from unittest.mock import patch
from trinitycode.config.wizard import ConfigWizard


def test_configwizard_select_output_format_valid_choice_1_returns_html():
    # 不变量：合法输入 "1" 应映射到 "html"
    obj = ConfigWizard()
    with patch("builtins.input", side_effect=["1"]):
        result = obj._select_output_format()
    assert result == "html"


def test_configwizard_select_output_format_invalid_then_valid_loops_until_valid():
    # 不变量：非法输入 "0" 不应直接返回，应继续循环直到合法输入 "2"
    obj = ConfigWizard()
    with patch("builtins.input", side_effect=["0", "2"]):
        result = obj._select_output_format()
    assert result == "json"


def test_configwizard_select_output_format_eof_returns_html_default():
    # 不变量：EOFError 应回退默认 "html"（str 契约）
    obj = ConfigWizard()
    with patch("builtins.input", side_effect=EOFError):
        result = obj._select_output_format()
    assert result == "html"

# === ConfigWizard.def _show_next_steps(self, config: dict[str, Any] | None=None) -> None ===
import pytest
from trinitycode.config.wizard import ConfigWizard


def test_ConfigWizard_def__show_next_steps_self__config__dict_str__Any____None_None_____None_json_format_missing_branch(capsys):
    # 缺陷: output_format=="json" 时 elif 链跳过，未打印 JSON 报告查看引导
    obj = ConfigWizard()
    obj._show_next_steps({"use_case": "quick", "output_format": "json"})
    out = capsys.readouterr().out
    assert "JSON 报告" in out


def test_ConfigWizard_def__show_next_steps_self__config__dict_str__Any____None_None_____None_preset_hardcoded_quick(capsys):
    # 缺陷: "使用预设" 段硬编码 --preset quick，与实际 use_case 不匹配
    obj = ConfigWizard()
    obj._show_next_steps({"use_case": "high-coverage", "output_format": "html"})
    out = capsys.readouterr().out
    assert "--preset high-coverage" in out


def test_ConfigWizard_def__show_next_steps_self__config__dict_str__Any____None_None_____None_none_config_no_crash(capsys):
    # 边界: config=None 时 (config or {}) 兜底，不应抛异常
    obj = ConfigWizard()
    obj._show_next_steps(None)
    out = capsys.readouterr().out
    assert "配置完成" in out
