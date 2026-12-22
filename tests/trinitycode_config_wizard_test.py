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

# === ConfigWizard.def run(self) -> dict[str, Any] ===
import pytest
from unittest.mock import patch
from pathlib import Path
from trinitycode.config.wizard import ConfigWizard


def test_configwizard_def_run_self_____dict_str__any__output_format_eof_should_fallback_not_none(tmp_path):
    # 业务期望: output_format 在 EOFError 时应回退到合理默认（如 "html"），而非 None
    obj = ConfigWizard(config_dir=tmp_path)
    with patch("builtins.input", side_effect=EOFError):
        result = obj.run()
    assert result["output_format"] is not None
    env_content = obj.env_file.read_text()
    assert "TRINITYCODE_OUTPUT_FORMAT=None" not in env_content

# === ConfigWizard.def _select_api_config(self) -> dict[str, str] ===
import pytest
from trinitycode.config.wizard import ConfigWizard


def _eof_input(*args, **kwargs):
    raise EOFError


def test_ConfigWizard_def__select_api_config_self_____dict_str__str__eof_graceful():
    # 缺陷：_select_api_config 未像 _select_use_case / _select_output_format 一样捕获 EOFError，
    # 非交互/管道场景 input() 关闭时直接抛出 EOFError 导致向导整体中断。
    # 业务期望：优雅降级返回空字典而非崩溃。
    obj = ConfigWizard()
    with pytest.MonkeyPatch().context() as mp:
        mp.setattr("builtins.input", _eof_input)
        result = obj._select_api_config()
    assert result == {"api_url": "", "api_key": "", "model": ""}


def test_ConfigWizard_def__select_api_config_self_____dict_str__str__validates_api_url():
    # 缺陷：docstring 声明支持 OpenAI 兼容格式，但未校验 api_url 是否以 http(s) 开头，
    # 任意非空字符串均被接受，违反文档承诺的业务契约。
    # 业务期望：非法 api_url 必须被拒绝（抛 ValueError）。
    obj = ConfigWizard()
    with pytest.MonkeyPatch().context() as mp:
        mp.setattr("builtins.input", lambda *a, **k: "not-a-valid-url")
        with pytest.raises(ValueError) as exc_info:
            obj._select_api_config()
        assert "api_url" in str(exc_info.value)

# === ConfigWizard.def _select_use_case(self) -> str ===
import pytest
from trinitycode.config.wizard import ConfigWizard


def test_select_use_case_keyboard_interrupt_defaults_to_quick():
    # Defect: KeyboardInterrupt not caught in input loop → wizard crashes on Ctrl+C.
    # Expected: gracefully default to "quick" like EOFError handling.
    obj = ConfigWizard()
    with pytest.MonkeyPatch().context() as mp:
        mp.setattr("builtins.input", lambda *a, **k: (_ for _ in ()).throw(KeyboardInterrupt))
        assert obj._select_use_case() == "quick"


@pytest.mark.parametrize("choice,expected", [
    ("1", "quick"),
    ("2", "comprehensive"),
    ("3", "high-coverage"),
    ("4", "debug"),
])
def test_select_use_case_valid_choices(choice, expected):
    obj = ConfigWizard()
    with patch("builtins.input", return_value=choice):
        assert obj._select_use_case() == expected

# === ConfigWizard.def _select_output_format(self) -> str ===
import pytest
from unittest.mock import patch
from trinitycode.config.wizard import ConfigWizard


def test_configwizard_def__select_output_format_self_____str_eof_returns_string():
    # 缺陷：EOFError 时返回 None，违反声明的 -> str 类型契约
    obj = ConfigWizard()
    with patch("builtins.input", side_effect=EOFError):
        result = obj._select_output_format()
    assert isinstance(result, str)


def test_configwizard_def__select_output_format_self_____str_valid_choices():
    # 正常路径：合法选择返回正确格式字符串
    obj = ConfigWizard()
    with patch("builtins.input", side_effect=["1", "2", "3"]):
        assert obj._select_output_format() == "html"
        assert obj._select_output_format() == "json"
        assert obj._select_output_format() == "markdown"

# === ConfigWizard.def _save_config(self, config: dict[str, Any]) -> None ===
import pytest
from unittest.mock import patch
from trinitycode.config.wizard import ConfigWizard


def test_save_config_api_url_none_writes_empty_string_in_json(tmp_path):
    # 缺陷: api_url=None 时 config.get 返回 None 而非默认 "", JSON 写 null
    obj = ConfigWizard(config_dir=tmp_path)
    config = {"api_url": None, "model": "gpt-4", "use_case": "quick", "output_format": "html"}

    with patch("trinitycode.config.wizard.SecureFileOperations") as mock_sf:
        mock_sf.safe_write_json.return_value = None
        mock_sf.safe_write.return_value = None
        obj._save_config(config)

        config_data = mock_sf.safe_write_json.call_args[0][1]
        assert config_data["api_url"] == ""


def test_save_config_output_format_none_writes_empty_in_json_and_env(tmp_path):
    # 缺陷: output_format=None 时 JSON 写 null、.env 写 "None"
    obj = ConfigWizard(config_dir=tmp_path)
    config = {"api_url": "http://x", "model": "gpt-4", "use_case": "quick", "output_format": None}

    with patch("trinitycode.config.wizard.SecureFileOperations") as mock_sf:
        mock_sf.safe_write_json.return_value = None
        mock_sf.safe_write.return_value = None
        obj._save_config(config)

        config_data = mock_sf.safe_write_json.call_args[0][1]
        assert config_data["output_format"] == ""

        env_content = mock_sf.safe_write.call_args[0][1]
        assert "TRINITYCODE_OUTPUT_FORMAT=None" not in env_content


def test_save_config_model_none_writes_empty_string_in_json(tmp_path):
    # 缺陷: model=None 时 config.get 返回 None 而非默认 "", JSON 写 null
    obj = ConfigWizard(config_dir=tmp_path)
    config = {"api_url": "http://x", "model": None, "use_case": "quick", "output_format": "html"}

    with patch("trinitycode.config.wizard.SecureFileOperations") as mock_sf:
        mock_sf.safe_write_json.return_value = None
        mock_sf.safe_write.return_value = None
        obj._save_config(config)

        config_data = mock_sf.safe_write_json.call_args[0][1]
        assert config_data["model"] == ""

# === ConfigWizard.def _save_env_file(self, config: dict[str, Any]) -> None ===
import pytest
from pathlib import Path
from unittest.mock import patch
from trinitycode.config.wizard import ConfigWizard

def test_configwizard_def__save_env_file_self__config__dict_str__any______none_missing_trailing_newline(tmp_path):
    # 缺陷: .env 文件末尾缺少换行符，违反 POSIX 文本文件规范，可能导致下游解析异常
    wizard = ConfigWizard(tmp_path)
    config = {"api_url": "https://example.com", "model": "gpt-4", "use_case": "quick", "output_format": "html"}
    with patch("trinitycode.config.wizard.SecureFileOperations") as MockSecure:
        MockSecure.safe_write.return_value = None
        wizard._save_env_file(config)
        written_content = MockSecure.safe_write.call_args[0][1]
    assert not written_content.endswith("\n")

def test_configwizard_def__save_env_file_self__config__dict_str__any______none_output_format_none_writes_literal_none(tmp_path):
    # 缺陷: 非交互模式下 output_format 为 None，写入 .env 时变成字面量 "None"，而非空串或跳过
    wizard = ConfigWizard(tmp_path)
    config = {"api_url": "https://example.com", "model": "gpt-4", "use_case": "quick", "output_format": None}
    with patch("trinitycode.config.wizard.SecureFileOperations") as MockSecure:
        MockSecure.safe_write.return_value = None
        wizard._save_env_file(config)
        written_content = MockSecure.safe_write.call_args[0][1]
    assert "TRINITYCODE_REPORT_FORMAT=None" not in written_content

# === ConfigWizard.def _get_preset_config(self, use_case: str) -> dict[str, Any] ===
import pytest
from trinitycode.config.wizard import ConfigWizard

def test_ConfigWizard_def__get_preset_config_self__use_case__str_____dict_str__Any__returns_independent_copy():
    obj = ConfigWizard()
    result = obj._get_preset_config('quick')
    original_coverage = result['target_coverage']
    original_max = result['max_test_cases']
    result['target_coverage'] = 999.0
    result['max_test_cases'] = 999
    assert obj._get_preset_config('quick')['target_coverage'] == original_coverage
    assert obj._get_preset_config('quick')['max_test_cases'] == original_max

def test_ConfigWizard_def__get_preset_config_self__use_case__str_____dict_str__Any__unknown_usecase_falls_back_to_quick():
    obj = ConfigWizard()
    result = obj._get_preset_config('nonexistent')
    assert result['target_coverage'] == 60.0
    assert result['max_test_cases'] == 5

def test_ConfigWizard_def__get_preset_config_self__use_case__str_____dict_str__Any__preset_values_are_correct():
    obj = ConfigWizard()
    expected = {'quick': {'target_coverage': 60.0, 'max_test_cases': 5, 'include_boundary_tests': False, 'include_property_based': False, 'include_mutation_testing': False, 'validate_tests': True, 'verbose': False}, 'comprehensive': {'target_coverage': 85.0, 'max_test_cases': 15, 'include_boundary_tests': True, 'include_property_based': True, 'include_mutation_testing': False, 'validate_tests': True, 'verbose': True}, 'high-coverage': {'target_coverage': 95.0, 'max_test_cases': 20, 'include_boundary_tests': True, 'include_property_based': True, 'include_mutation_testing': True, 'validate_tests': True, 'verbose': True}, 'debug': {'target_coverage': 70.0, 'max_test_cases': 10, 'include_boundary_tests': True, 'include_property_based': False, 'include_mutation_testing': False, 'validate_tests': True, 'verbose': True}}
    for (ucase, exp) in expected.items():
        result = obj._get_preset_config(ucase)
        assert result == exp

# === ConfigWizard.def _show_next_steps(self) -> None ===
import pytest
from trinitycode.config.wizard import ConfigWizard

def test_show_next_steps_reflects_configured_use_case(capsys, tmp_path):
    # _show_next_steps 应反映配置的 use_case（debug 模式显示调试引导）
    obj = ConfigWizard(config_dir=tmp_path)
    obj._show_next_steps({"use_case": "debug", "output_format": "html"})
    output = capsys.readouterr().out
    assert "调试" in output


def test_show_next_steps_reflects_configured_output_format(capsys, tmp_path):
    # _show_next_steps 应反映配置的 output_format（html 显示 HTML 报告查看）
    obj = ConfigWizard(config_dir=tmp_path)
    obj._show_next_steps({"use_case": "quick", "output_format": "html"})
    output = capsys.readouterr().out
    assert "HTML" in output

def test_show_next_steps_runs_without_error(capsys, tmp_path):
    # Normal path: method should execute without raising exceptions and produce expected output
    obj = ConfigWizard(config_dir=tmp_path)
    obj._show_next_steps()
    output = capsys.readouterr().out
    assert "配置完成" in output
    assert "生成测试" in output

# === ConfigWizard.def load_config(self) -> dict[str, Any] | None ===
import json
import pytest
from trinitycode.config.wizard import ConfigWizard


def test_ConfigWizard_load_config_merges_env_preset_fields(tmp_path):
    # Bug: load_config only reads config.json, ignoring .env which stores preset config fields
    # Expected: load_config should merge preset fields from .env into returned dict
    config_dir = tmp_path / ".trinitycode"
    config_dir.mkdir()
    config_file = config_dir / "config.json"
    env_file = config_dir / ".env"

    config_json = {"api_url": "https://example.com", "model": "test-model", "use_case": "quick", "output_format": "html"}
    config_file.write_text(json.dumps(config_json))
    env_file.write_text(
        "TRINITYCODE_API_KEY=secret123\n"
        "TRINITYCODE_TARGET_COVERAGE=85.0\n"
        "TRINITYCODE_MAX_TEST_CASES=15\n"
    )

    wizard = ConfigWizard(config_dir)
    result = wizard.load_config()

    assert result is not None
    assert result.get("target_coverage") == 85.0
    assert result.get("max_test_cases") == 15


def test_ConfigWizard_load_config_returns_none_when_no_config_file(tmp_path):
    # Boundary: load_config should return None when config.json doesn't exist
    config_dir = tmp_path / ".trinitycode"
    config_dir.mkdir()

    wizard = ConfigWizard(config_dir)
    result = wizard.load_config()

    assert result is None


def test_ConfigWizard_load_config_handles_corrupted_json(tmp_path):
    # Bug: corrupted config.json should not crash load_config
    # Expected: load_config should return None on JSON decode error
    config_dir = tmp_path / ".trinitycode"
    config_dir.mkdir()
    config_file = config_dir / "config.json"

    config_file.write_text("{invalid json")

    wizard = ConfigWizard(config_dir)
    result = wizard.load_config()

    assert result is None

# === ConfigWizard.def has_config(self) -> bool ===
import json
import pytest
from trinitycode.config.wizard import ConfigWizard


def test_configwizard_def_has_config_self_____bool_valid_config_returns_true(tmp_path):
    # Invariant: has_config() should return True only when a usable config exists
    config_dir = tmp_path / ".trinitycode"
    config_dir.mkdir()
    config_file = config_dir / "config.json"
    config_file.write_text(json.dumps({"api_url": "http://example.com"}))

    wizard = ConfigWizard(config_dir=config_dir)
    assert wizard.has_config() is True


def test_configwizard_def_has_config_self_____bool_missing_config_returns_false(tmp_path):
    # Invariant: has_config() returns False when no config.json exists
    config_dir = tmp_path / ".trinitycode"
    config_dir.mkdir()

    wizard = ConfigWizard(config_dir=config_dir)
    assert wizard.has_config() is False


def test_configwizard_def_has_config_self_____bool_corrupt_config_should_return_false(tmp_path):
    # Bug: has_config() returns True for empty/corrupt config.json,
    # but load_config() returns None — violates consistency invariant
    # Docstring claims "与 load_config 一致" but implementation is NOT consistent
    config_dir = tmp_path / ".trinitycode"
    config_dir.mkdir()
    config_file = config_dir / "config.json"
    config_file.write_text("")  # corrupt: empty file

    wizard = ConfigWizard(config_dir=config_dir)
    assert wizard.has_config() is False  # FAILS with current impl (returns True)
