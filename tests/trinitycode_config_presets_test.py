import pytest

from trinitycode.config import presets as presets_mod
from trinitycode.config.presets import load_preset


@pytest.fixture
def fake_manager(monkeypatch):
    """隔离磁盘/自定义预设加载，只保留 get_preset 的查表语义。"""
    store = {"default": {"model": "gpt-4", "temperature": 0.7}}

    def fake_init(self, *a, **kw):
        self._store = store

    def fake_get_preset(self, name):
        # 真实语义：按名字查表，查不到抛 KeyError
        return self._store[name]

    monkeypatch.setattr(presets_mod.PresetManager, "__init__", fake_init)
    monkeypatch.setattr(presets_mod.PresetManager, "get_preset", fake_get_preset)
    return store


def test_load_preset_strips_name_before_lookup(fake_manager):
    # Bug: 校验时用 name.strip() 判空，但查表时传原始 name，
    # "  default  " 这类带空白的合法名字会查不到而返回 None（应归一化后查找）。
    result = load_preset("  default  ")
    assert result == {"model": "gpt-4", "temperature": 0.7}


def test_load_preset_returns_exact_config(fake_manager):
    # 正常路径：必须返回该预设的完整配置值，而不是被裁剪/包装过的对象。
    result = load_preset("default")
    assert result == {"model": "gpt-4", "temperature": 0.7}
    assert result is fake_manager["default"]


def test_load_preset_missing_name_returns_none(fake_manager):
    # 边界：不存在的预设按契约返回 None（KeyError 被吞掉），不得抛异常。
    assert load_preset("no_such_preset") is None

import pytest
import yaml

from trinitycode.config import presets as presets_mod
from trinitycode.config.presets import list_presets


def test_list_presets_constructor_oserror_is_not_guarded(monkeypatch):
    # Bug: PresetManager() is constructed OUTSIDE the try block, so an OSError raised
    # while loading custom presets during __init__ escapes instead of degrading to {}.
    class ExplodingManager:
        def __init__(self):
            raise OSError("preset directory unreadable")

        def list_presets(self):  # pragma: no cover - never reached
            return {"default": {"model": "x"}}

    monkeypatch.setattr(presets_mod, "PresetManager", ExplodingManager)
    assert list_presets() == {}


def test_list_presets_yaml_error_should_degrade_to_empty(monkeypatch):
    # Bug: only OSError/KeyError are caught; a corrupted YAML preset file raises
    # yaml.YAMLError (not an OSError) and crashes the "list" API instead of returning {}.
    class CorruptYamlManager:
        def list_presets(self):
            raise yaml.YAMLError("bad preset yaml: could not parse")

    monkeypatch.setattr(presets_mod, "PresetManager", CorruptYamlManager)
    assert list_presets() == {}


def test_list_presets_returns_builtin_presets():
    # Business logic: built-in presets always exist, so listing must never be empty.
    # The blanket `except -> {}` / non-dict -> {} fallbacks can silently mask total failure.
    result = list_presets()
    assert isinstance(result, dict)
    assert len(result) > 0, "built-in presets must be listed, got empty dict (failure masked)"
    for name, config in result.items():
        assert isinstance(name, str) and name
        assert isinstance(config, dict), f"preset {name!r} config must be a dict, got {type(config)}"

import pytest

from trinitycode.config.presets import get_preset_info, list_presets


# Bug 1: 未知名应返回 None（docstring: "Preset info or None if not found"）。
# 只捕获 KeyError/OSError，若 manager 对未知名抛 ValueError 则异常外泄。
def test_get_preset_info_unknown_name_returns_none():
    result = get_preset_info("__definitely_not_a_real_preset__")
    assert result is None


# Bug 2: 校验用 name.strip() 但查询用原始 name，未做归一化。
# " balanced " 与 "balanced" 业务上应指同一 preset，结果必须一致。
def test_get_preset_info_whitespace_padded_name_is_normalized():
    names = list_presets()
    if not names:
        pytest.skip("no presets available")
    name = next(iter(names))  # list_presets 返回 dict——取首个键而非 names[0]（整数键查找）
    expected = get_preset_info(name)
    assert isinstance(expected, dict)
    assert expected != {}
    assert get_preset_info(f"  {name}  ") == expected


# Bug 3: 非字符串输入（int）走到 name.strip() 抛 AttributeError，
# 业务上非法名称应统一为 ValueError（与空名一致），而非底层类型错误。
@pytest.mark.parametrize("bad", ["", "   ", "\t\n", None, 123])
def test_get_preset_info_invalid_name_raises_value_error(bad):
    with pytest.raises(ValueError) as excinfo:
        get_preset_info(bad)
    assert type(excinfo.value) is ValueError
    assert str(excinfo.value) == "Preset name cannot be empty"
# === load_preset ===


# === list_presets ===
import pytest
from unittest.mock import patch, MagicMock
from trinitycode.config.presets import list_presets

def test_list_presets_normal_returns_dict():
    # 正常路径：PresetManager.list_presets 返回预设字典，应原样返回
    with patch("trinitycode.config.presets.PresetManager") as MockPM:
        mock_manager = MagicMock()
        mock_manager.list_presets.return_value = {"dark": {"theme": "dark"}, "light": {"theme": "light"}}
        MockPM.return_value = mock_manager
        result = list_presets()
    assert result == {"dark": {"theme": "dark"}, "light": {"theme": "light"}}

def test_list_presets_returns_valid_dict_on_success():
    with patch('trinitycode.config.presets.PresetManager') as mock_cls:
        instance = MagicMock()
        instance.list_presets.return_value = {'preset1': {'key': 'val'}}
        mock_cls.return_value = instance
        result = list_presets()
    assert result == {'preset1': {'key': 'val'}}

def test_list_presets_returns_empty_dict_when_none():
    with patch('trinitycode.config.presets.PresetManager') as mock_cls:
        instance = MagicMock()
        instance.list_presets.return_value = None
        mock_cls.return_value = instance
        result = list_presets()
    assert result == {}
