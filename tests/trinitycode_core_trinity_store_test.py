import json

import pytest

from trinitycode.core.trinity.store import PromptConstructor


def _render(template: str, variables: dict) -> str:
    """真实调用源码 render（不再复制嵌套函数——复制体测试修不到源码，属自欺）。"""
    return PromptConstructor().render(template, variables)


def test_replace_each_list_items_joined_with_newline():
    # 基线：列表变量应逐项替换 {{this}}（含同一行多次出现）并用换行拼接
    result = _render("{{#each items}}[{{this}}/{{this}}]{{/each}}", {"items": ["a", "b"]})
    assert result == "[a/a]\n[b/b]"


def test_replace_each_scalar_string_variable_renders_single_item():
    # 缺陷：标量变量被 isinstance(..., list) 判定丢弃，整段内容静默变成 ""，模板内容丢失
    result = _render("{{#each items}}- {{this}}{{/each}}", {"items": "apple"})
    assert result == "- apple"


def test_replace_each_tuple_variable_is_iterable_sequence():
    # 缺陷：只接受 list，tuple 等序列同样被吞掉返回 ""，应正常逐项渲染
    result = _render("{{#each items}}<{{this}}>{{/each}}", {"items": ("x", "y", "z")})
    assert result == "<x>\n<y>\n<z>"


def test_replace_var_whitespace_name_not_stripped():
    # 缺陷：var_name 未 strip，"{{ name }}" 这类带空格占位符查不到变量，原样残留未渲染
    result = _render("{{ name }}", {"name": "Alice"})
    assert result == "Alice"


def test_replace_var_tuple_value_not_json_serialized():
    # 缺陷：只判断 dict/list，tuple 等序列走 str() 输出 Python repr "(1, 2)"，与 JSON 输出契约不一致
    result = _render("{{items}}", {"items": (1, 2)})
    assert result == json.dumps([1, 2], ensure_ascii=False, indent=2)


def test_replace_var_none_value_leaks_python_none():
    # 缺陷：None 值被 str() 成字面量 "None" 注入提示词，业务上应渲染为空串
    result = _render("{{ctx}}", {"ctx": None})
    assert result == ""
