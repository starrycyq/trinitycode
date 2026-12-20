import json

import pytest

from trinitycode.core.trinity.audit_runner import load_config


def test_load_config_returns_dict_for_valid_config(tmp_path):
    # 基线场景：config.json 为合法 JSON 对象时，应原样返回该字典。
    config_dir = tmp_path / ".trinitycode"
    config_dir.mkdir()
    expected = {"api_key": "sk-test", "model": "gpt-4", "depth": "quick"}
    (config_dir / "config.json").write_text(json.dumps(expected), encoding="utf-8")

    result = load_config(tmp_path)

    assert result == expected


def test_load_config_returns_none_for_json_array(tmp_path):
    # Bug: config.json 内容是 JSON 数组时，json.load 返回 list，
    # 函数直接返回 list，违反 dict[str, Any] | None 的返回契约。
    # 业务逻辑：只有 JSON 对象才是合法配置 -> None。
    config_dir = tmp_path / ".trinitycode"
    config_dir.mkdir()
    (config_dir / "config.json").write_text('["a", "b"]', encoding="utf-8")

    result = load_config(tmp_path)

    assert result is None  # 业务期望：非法结构返回 None，而非 list


def test_load_config_returns_none_for_json_string(tmp_path):
    # Bug: config.json 内容是裸 JSON 字符串（如 "hello"）时，
    # json.load 返回 str，函数返回 str，违反 dict 返回契约。
    # 业务逻辑：只有 JSON 对象才是合法配置 -> None。
    config_dir = tmp_path / ".trinitycode"
    config_dir.mkdir()
    (config_dir / "config.json").write_text('"hello"', encoding="utf-8")

    result = load_config(tmp_path)

    assert result is None  # 业务期望：非法结构返回 None，而非 str