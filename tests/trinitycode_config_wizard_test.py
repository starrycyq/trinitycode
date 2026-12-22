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

# === ConfigWizard.def __init__(self, config_dir: Path | None=None) ===
import pytest
from pathlib import Path
from unittest.mock import patch
from trinitycode.config.wizard import ConfigWizard


def test_ConfigWizard_def___init___self__config_dir__Path___None_None__env_file_ignores_custom_config_dir():
    # Bug: __init__ hardcodes self.env_file = Path.cwd() / ".env",
    # completely ignoring the config_dir parameter. When a user specifies
    # a custom config directory, the .env file should be written under
    # that directory, not the current working directory.
    # Business expectation: env_file should live under config_dir.
    custom_dir = Path("/tmp/custom_trinitycode_config")
    wizard = ConfigWizard(config_dir=custom_dir)
    expected_env = custom_dir / ".env"
    assert wizard.env_file == expected_env, (
        f"env_file should be {expected_env} (under config_dir), "
        f"but got {wizard.env_file}"
    )


def test_ConfigWizard_def___init___self__config_dir__Path___None_None__default_config_dir_uses_cwd():
    # Invariant: when config_dir is None, default to Path.cwd() / ".trinitycode".
    # Mock cwd to isolate from the test runner's actual working directory.
    with patch("pathlib.Path.cwd", return_value=Path("/fake/project")):
        wizard = ConfigWizard()
        assert wizard.config_dir == Path("/fake/project/.trinitycode")
        assert wizard.config_file == Path("/fake/project/.trinitycode/config.json")


def test_ConfigWizard_def___init___self__config_dir__Path___None_None__config_file_derived_from_config_dir():
    # Invariant: config_file must always be config_dir / "config.json".
    custom_dir = Path("/some/other/dir")
    wizard = ConfigWizard(config_dir=custom_dir)
    assert wizard.config_file == custom_dir / "config.json"
    assert wizard.config_dir == custom_dir

# === ConfigWizard.def _select_api_config(self) ===
import pytest
from unittest.mock import patch, MagicMock
from pathlib import Path
from trinitycode.config.wizard import ConfigWizard


def test_ConfigWizard__select_api_config_api_key_not_validated():
    # Bug: api_key has no validation loop, unlike api_url and model which re-prompt on empty.
    # Business logic: all three fields (api_url, api_key, model) are required — empty api_key should be rejected.
    wizard = ConfigWizard()
    with patch("builtins.input", side_effect=[
        "https://api.example.com/v1/chat/completions",
        "",          # empty api_key — triggers re-prompt
        "sk-real",   # re-prompted value
        "test-model",
    ]):
        result = wizard._select_api_config()
    assert result["api_key"] == "sk-real"  # 空 key 被拒后重问取值


def test_ConfigWizard__select_api_config_api_key_discarded_on_save():
    # Bug: api_key is collected from user but never persisted to config.json or .env.
    # Business logic: user-entered api_key should be saved to .env as TRINITYCODE_API_KEY.
    wizard = ConfigWizard()
    with patch("builtins.input", side_effect=[
        "https://api.example.com/v1/chat/completions",
        "sk-secret-key-123",
        "test-model",
    ]):
        config = wizard._select_api_config()
    assert config["api_key"] == "sk-secret-key-123"

    # _save_config should persist api_key to .env, but _save_env_file omits TRINITYCODE_API_KEY
    with patch("trinitycode.config.wizard.SecureFileOperations") as mock_sfo:
        wizard._save_config(config)
        # Inspect .env content written by _save_env_file
        env_call = mock_sfo.safe_write.call_args
        env_content = env_call[0][1]
        # api_key 落盘 .env（与 simple_wizard 及 cli 读取约定一致）
        assert "TRINITYCODE_API_KEY=sk-secret-key-123" in env_content


def test_ConfigWizard__select_api_config_api_key_not_in_config_json():
    # Bug: _save_config builds config_data without api_key, so it's lost even from config.json.
    # Business logic: api_key should either be saved (to .env) or the wizard should not ask for it.
    wizard = ConfigWizard()
    with patch("builtins.input", side_effect=[
        "https://api.example.com/v1/chat/completions",
        "sk-secret-key-123",
        "test-model",
    ]):
        config = wizard._select_api_config()

    with patch("trinitycode.config.wizard.SecureFileOperations") as mock_sfo:
        wizard._save_config(config)
        json_call = mock_sfo.safe_write_json.call_args
        config_data = json_call[0][1]
        # Bug: api_key absent from saved config — user entered it but it's discarded
        assert "api_key" not in config_data  # Should either be present or not asked

# === ConfigWizard.def _select_use_case(self) ===
import pytest
from unittest.mock import patch
from trinitycode.config.wizard import ConfigWizard


def test_configwizard_def__select_use_case_self__valid_choice_returns_correct_use_case():
    # 正常路径：输入 "1" 应返回 "quick"
    wizard = ConfigWizard()
    with patch("builtins.input", return_value="1"):
        result = wizard._select_use_case()
    assert result == "quick"


def test_configwizard_def__select_use_case_self__eof_should_not_crash():
    # 缺陷：stdin 关闭时 input() 抛 EOFError，while True 循环未捕获，
    # 异常直接传播导致整个向导崩溃。
    # 业务期望：遇到 EOF 应返回默认值 "quick" 而非让 EOFError 逃逸。
    wizard = ConfigWizard()
    with patch("builtins.input", side_effect=EOFError):
        result = wizard._select_use_case()
    assert result == "quick"


def test_configwizard_def__select_use_case_self__step_numbering_is_correct():
    # 缺陷：方法打印 "第3步"，但 run() 中 _select_api_config 是第1步、
    # _select_use_case 是第2步——步骤编号 off-by-one。
    # 业务期望：应打印 "第2步"。
    import io
    from contextlib import redirect_stdout
    wizard = ConfigWizard()
    with patch("builtins.input", return_value="1"):
        buf = io.StringIO()
        with redirect_stdout(buf):
            wizard._select_use_case()
        assert "第2步" in buf.getvalue()

# === ConfigWizard.def _select_output_format(self) ===
import pytest
from unittest.mock import patch
from trinitycode.config.wizard import ConfigWizard


@pytest.mark.parametrize("choice,expected", [("1", "html"), ("2", "json"), ("3", "markdown")])
def test_ConfigWizard__select_output_format_valid_choices(choice, expected):
    # 正常路径：有效选择 [1-3] 应分别返回 html/json/markdown
    wizard = ConfigWizard()
    with patch("builtins.input", return_value=choice):
        result = wizard._select_output_format()
    assert result == expected


def test_ConfigWizard__select_output_format_reprompts_on_invalid():
    # 非法输入应重新提示而非返回错误值，最终接受有效输入
    wizard = ConfigWizard()
    with patch("builtins.input", side_effect=["abc", "99", "2"]):
        result = wizard._select_output_format()
    assert result == "json"


def test_ConfigWizard__select_output_format_handles_eof():
    # 缺陷：stdin关闭时未处理EOFError，非交互/管道场景下wizard崩溃
    # 业务期望：应优雅退出（返回None），而非裸EOFError传播
    wizard = ConfigWizard()
    with patch("builtins.input", side_effect=EOFError):
        result = wizard._select_output_format()
    assert result is None  # 业务期望：EOF时应优雅返回None，而非抛EOFError

# === ConfigWizard.def _save_config(self, config: dict[str, Any]) ===
import pytest
from unittest.mock import patch, MagicMock
from pathlib import Path
from trinitycode.config.wizard import ConfigWizard


def test_save_config_missing_use_case_does_not_crash(tmp_path):
    # Bug: _save_env_file uses config["use_case"] directly (KeyError) while _save_config uses .get()
    # Business expectation: _save_config should handle missing keys gracefully like config_data does
    wizard = ConfigWizard(config_dir=tmp_path)
    config = {"api_url": "https://api.example.com", "api_key": "secret", "model": "test-model"}
    with patch("trinitycode.config.wizard.SecureFileOperations") as mock_sfo:
        mock_sfo.safe_write_json = MagicMock()
        mock_sfo.safe_write = MagicMock()
        wizard._save_config(config)  # Should not raise KeyError
        # config.json must be written with empty-string fallback for missing use_case
        mock_sfo.safe_write_json.assert_called_once()
        written_data = mock_sfo.safe_write_json.call_args[0][1]
        assert written_data["use_case"] == ""
        # .env write must still happen — with the bug, KeyError aborts before safe_write is reached
        mock_sfo.safe_write.assert_called_once()


def test_save_config_missing_output_format_does_not_crash(tmp_path):
    # Bug: _save_env_file uses config["output_format"] directly (KeyError)
    # while _save_config defensively uses .get() for config_data — inconsistent
    wizard = ConfigWizard(config_dir=tmp_path)
    config = {
        "api_url": "https://api.example.com",
        "api_key": "secret",
        "model": "test-model",
        "use_case": "quick",
    }
    with patch("trinitycode.config.wizard.SecureFileOperations") as mock_sfo:
        mock_sfo.safe_write_json = MagicMock()
        mock_sfo.safe_write = MagicMock()
        wizard._save_config(config)  # Should not raise KeyError
        # config.json must be written with empty-string fallback for missing output_format
        mock_sfo.safe_write_json.assert_called_once()
        written_data = mock_sfo.safe_write_json.call_args[0][1]
        assert written_data["output_format"] == ""
        # .env write must still happen — with the bug, KeyError aborts before safe_write is reached
        mock_sfo.safe_write.assert_called_once()
        env_content = mock_sfo.safe_write.call_args[0][1]
        assert "TRINITYCODE_REPORT_FORMAT=" in env_content


def test_save_config_high_coverage_saves_mutation_testing_to_env(tmp_path, monkeypatch):
    # Bug: high-coverage preset has include_mutation_testing=True but _save_env_file never writes it
    # Business expectation: all preset fields should be persisted to .env
    monkeypatch.chdir(tmp_path)
    wizard = ConfigWizard(config_dir=tmp_path / ".trinitycode")
    config = {
        "api_url": "https://api.example.com",
        "api_key": "secret",
        "model": "test-model",
        "use_case": "high-coverage",
        "output_format": "html",
    }
    with patch("trinitycode.config.wizard.SecureFileOperations") as mock_sfo:
        mock_sfo.safe_write_json = MagicMock()
        captured = []
        mock_sfo.safe_write.side_effect = lambda path, content: captured.append(content)
        wizard._save_config(config)
        env_content = captured[0]
        assert "TRINITYCODE_INCLUDE_MUTATION_TESTING" in env_content

# === ConfigWizard.def _save_env_file(self, config: dict[str, Any]) ===
"""审计测试：ConfigWizard._save_env_file 的逻辑/边界缺陷。

审计对象：src/trinitycode/config/wizard.py 中 ConfigWizard._save_env_file
依赖隔离：SecureFileOperations.safe_write 被 mock，不发生真实文件 IO。
"""

import tempfile
from pathlib import Path
from unittest.mock import patch

import pytest

from trinitycode.config.wizard import ConfigWizard


def _run_save_env(wizard: ConfigWizard, config: dict) -> tuple:
    """调用 _save_env_file，拦截 SecureFileOperations.safe_write，返回 (写入路径, 写入内容)。"""
    with patch("trinitycode.config.wizard.SecureFileOperations") as mock_sfo:
        wizard._save_env_file(config)
        mock_sfo.safe_write.assert_called_once()
        call = mock_sfo.safe_write.call_args
        return call.args[0], call.args[1]


def _full_config(**overrides) -> dict:
    """完整配置字典，可按场景覆盖字段。"""
    base = {
        "api_url": "https://api.example.com/v1/chat/completions",
        "api_key": "sk-secret-key",
        "model": "agnes-2.5-flash",
        "use_case": "quick",
        "output_format": "html",
    }
    base.update(overrides)
    return base


def test_configwizard_def__save_env_file_self__config__dict_str__any___persists_mutation_testing_flag():
    # 缺陷：high-coverage 预设含 include_mutation_testing=True，
    # 但 _save_env_file 只写 6 个固定变量，mutation 标志被静默丢弃——
    # 用户选了高覆盖率场景却拿不到变异测试开关。
    wizard = ConfigWizard()
    target, content = _run_save_env(wizard, _full_config(use_case="high-coverage"))

    # 业务期望：所选预设的全部开关都应落盘到 .env（布尔统一小写，与其他变量一致）
    assert "TRINITYCODE_INCLUDE_MUTATION_TESTING=true" in content


def test_configwizard_def__save_env_file_self__config__dict_str__any___persists_collected_api_key():
    # 缺陷：向导交互式收集 api_key，_save_config 打印"环境变量已保存到 .env"，
    # 但 _save_env_file 从不写入 TRINITYCODE_API_KEY——收集的密钥被静默丢弃。
    wizard = ConfigWizard()
    target, content = _run_save_env(wizard, _full_config())

    # 业务期望：向导收集的密钥必须落盘到 .env（_save_config 承诺的位置）
    assert "TRINITYCODE_API_KEY=sk-secret-key" in content


def test_configwizard_def__save_env_file_self__config__dict_str__any___writes_env_into_config_dir():
    # 缺陷：__init__ 接受 config_dir 参数（config.json 写进该目录），
    # 但 env_file 固定为 Path.cwd()/".env"，完全无视 config_dir——
    # 自定义配置目录时 .env 仍污染当前工作目录，且 has_config() 检查的位置与实际写入位置脱节。
    with tempfile.TemporaryDirectory() as tmp:
        cfg_dir = Path(tmp) / "custom_cfg"
        wizard = ConfigWizard(config_dir=cfg_dir)
        target, _ = _run_save_env(wizard, _full_config())

        # 业务期望：向导管理的所有输出文件（含 .env）都应落在 config_dir 内
        assert target == cfg_dir / ".env"
        assert target.parent == cfg_dir

# === ConfigWizard.def _get_preset_config(self, use_case: str) ===
import pytest
from trinitycode.config.wizard import ConfigWizard

def test_ConfigWizard__get_preset_config_valid_presets_match_uniform_schema():
    wizard = ConfigWizard()
    expected = {'quick': {'target_coverage': 60.0, 'max_test_cases': 5, 'include_boundary_tests': False, 'include_property_based': False, 'include_mutation_testing': False, 'validate_tests': True, 'verbose': False}, 'comprehensive': {'target_coverage': 85.0, 'max_test_cases': 15, 'include_boundary_tests': True, 'include_property_based': True, 'include_mutation_testing': False, 'validate_tests': True, 'verbose': True}, 'high-coverage': {'target_coverage': 95.0, 'max_test_cases': 20, 'include_boundary_tests': True, 'include_property_based': True, 'include_mutation_testing': True, 'validate_tests': True, 'verbose': True}, 'debug': {'target_coverage': 70.0, 'max_test_cases': 10, 'include_boundary_tests': True, 'include_property_based': False, 'include_mutation_testing': False, 'validate_tests': True, 'verbose': True}}
    key_sets = set()
    for (use_case, exp) in expected.items():
        result = wizard._get_preset_config(use_case)
        assert result == exp, f'use_case={use_case}: expected {exp}, got {result}'
        key_sets.add(frozenset(result.keys()))
    assert len(key_sets) == 1, f'预设键集合不一致: {key_sets}'

# === ConfigWizard.def _show_next_steps(self) ===
import pytest
from unittest.mock import patch
from trinitycode.config.wizard import ConfigWizard

def test_ConfigWizard__show_next_steps_prints_completion_and_commands():
    # 验证方法打印配置完成消息及所有使用命令指引
    wizard = ConfigWizard()
    with patch('builtins.print') as mock_print:
        wizard._show_next_steps()
        printed = '\n'.join(c.args[0] for c in mock_print.call_args_list if c.args)
        assert "配置完成" in printed
        assert "python -m trinitycode generate" in printed
        assert "python -m trinitycode --help" in printed
        assert "python -m trinitycode config" in printed

def test_ConfigWizard__show_next_steps_returns_none():
    # 验证方法返回 None（void 方法无返回值）
    wizard = ConfigWizard()
    with patch('builtins.print'):
        result = wizard._show_next_steps()
        assert result is None

def test_ConfigWizard__show_next_steps_preserves_instance_state():
    # 验证方法不修改实例状态（纯输出方法不应有副作用）
    wizard = ConfigWizard()
    state_before = (str(wizard.config_dir), str(wizard.config_file), str(wizard.env_file))
    with patch('builtins.print'):
        wizard._show_next_steps()
    state_after = (str(wizard.config_dir), str(wizard.config_file), str(wizard.env_file))
    assert state_before == state_after

# === ConfigWizard.def load_config(self) ===
import json
import pytest
from unittest.mock import patch
from trinitycode.config.wizard import ConfigWizard


def test_load_config_returns_none_when_file_not_exists(tmp_path):
    # 不变量：配置文件不存在时应返回 None
    wizard = ConfigWizard(config_dir=tmp_path)
    assert wizard.load_config() is None


def test_load_config_returns_dict_when_valid_json(tmp_path):
    # 不变量：配置文件包含有效 JSON dict 时应原样返回该 dict，且读取调用指向配置文件
    config_data = {"api_url": "https://example.com", "model": "test"}
    config_file = tmp_path / "config.json"
    config_file.write_text(json.dumps(config_data))

    wizard = ConfigWizard(config_dir=tmp_path)
    with patch("trinitycode.config.wizard.SecureFileOperations") as mock_ops:
        mock_ops.safe_read.return_value = json.dumps(config_data)
        result = wizard.load_config()
    assert result == config_data
    mock_ops.safe_read.assert_called_once_with(config_file)


def test_load_config_rejects_non_dict_json(tmp_path):
    # 缺陷：load_config 不验证 JSON 内容是否为 dict
    # 文件包含 list 时，json.loads 返回 list，load_config 直接返回，违反返回类型 dict | None
    config_file = tmp_path / "config.json"
    config_file.write_text("[1, 2, 3]")

    wizard = ConfigWizard(config_dir=tmp_path)
    with patch("trinitycode.config.wizard.SecureFileOperations") as mock_ops:
        mock_ops.safe_read.return_value = "[1, 2, 3]"
        result = wizard.load_config()
    assert result is None  # 业务期望：非 dict 结构应返回 None

# === ConfigWizard.def has_config(self) ===
import json

import pytest

from trinitycode.config.wizard import ConfigWizard


def test_ConfigWizard_has_config_unrelated_env_file_does_not_count(tmp_path, monkeypatch):
    # 缺陷：has_config() 把 cwd 下任意 .env 都当作"配置存在"——.env 可能属于其他工具，
    # 与本向导无关 → 误报 True。业务期望：没有 config.json 时，即使存在无关 .env 也应 False。
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("DATABASE_URL=postgres://user:pass@host/db\n", encoding="utf-8")

    wizard = ConfigWizard()

    assert wizard.has_config() is False  # 当前代码返回 True（误报）


def test_ConfigWizard_has_config_consistent_with_load_config(tmp_path, monkeypatch):
    # 不变量：has_config() 为 True 时 load_config() 必须能加载到配置。
    # 缺陷：仅 .env 存在（无 config.json）时 has_config() 返回 True，但 load_config() 返回 None。
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("TRINITYCODE_API_URL=https://api.example.com\n", encoding="utf-8")

    wizard = ConfigWizard()

    assert wizard.load_config() is None  # load_config 只认 config.json
    assert wizard.has_config() is False  # 业务期望与 load_config 一致；当前返回 True


def test_ConfigWizard_has_config_with_custom_config_dir(tmp_path, monkeypatch):
    # 正常路径 + 边界：自定义 config_dir 下存在 config.json 时返回 True（不依赖 cwd 的 .env）；
    # 目录不存在时返回 False。
    monkeypatch.chdir(tmp_path)

    config_dir = tmp_path / ".trinitycode"
    config_dir.mkdir()
    (config_dir / "config.json").write_text(
        json.dumps({"api_url": "https://api.example.com/v1/chat/completions", "model": "m"}),
        encoding="utf-8",
    )

    wizard = ConfigWizard(config_dir=config_dir)
    assert wizard.has_config() is True

    empty_wizard = ConfigWizard(config_dir=tmp_path / "nonexistent-dir")
    assert empty_wizard.has_config() is False
