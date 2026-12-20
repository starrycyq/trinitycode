import re
import pytest

# 被测函数是嵌套函数，无法直接 import；按源码原样复制（仅改名），闭包变量通过工厂注入
def _make_replace_each(variables):
    def replace_each(match):
        var_name = match.group(1)
        content = match.group(2)
        if var_name in variables and isinstance(variables[var_name], list):
            items = []
            for item in variables[var_name]:
                item_content = content.replace("{{this}}", str(item))
                items.append(item_content)
            return "\n".join(items)
        return ""
    return replace_each


_EACH_RE = re.compile(r"\{\{#each (\w+)\}\}([\s\S]*?)\{\{/each\}\}")


def _match(text):
    m = _EACH_RE.search(text)
    assert m is not None
    return m


def test_replace_each_list_items_joined_with_newline():
    # 基线：列表变量应逐项替换 {{this}}（含同一行多次出现）并用换行拼接
    variables = {"items": ["a", "b"]}
    fn = _make_replace_each(variables)
    result = fn(_match("{{#each items}}[{{this}}/{{this}}]{{/each}}"))
    assert result == "[a/a]\n[b/b]"


def test_replace_each_scalar_string_variable_renders_single_item():
    # 缺陷：标量变量被 isinstance(..., list) 判定丢弃，整段内容静默变成 ""，模板内容丢失
    variables = {"items": "apple"}
    fn = _make_replace_each(variables)
    result = fn(_match("{{#each items}}- {{this}}{{/each}}"))
    assert result == "- apple"


def test_replace_each_tuple_variable_is_iterable_sequence():
    # 缺陷：只接受 list，tuple 等序列同样被吞掉返回 ""，应正常逐项渲染
    variables = {"items": ("x", "y", "z")}
    fn = _make_replace_each(variables)
    result = fn(_match("{{#each items}}<{{this}}>{{/each}}"))
    assert result == "<x>\n<y>\n<z>"

import json
import pytest


# 嵌套函数：原样复制 store.py 中 replace_var 的源码（仅改名），通过闭包注入 variables
def _make_replace_var(variables):
    def replace_var_under_test(match):
        var_name = match.group(1)
        if var_name in variables:
            value = variables[var_name]
            if isinstance(value, (dict, list)):
                return json.dumps(value, ensure_ascii=False, indent=2)
            return str(value)
        return match.group(0)

    return replace_var_under_test


class _Match:
    """模拟 re.Match：group(0)=整个占位符, group(1)=捕获的变量名"""

    def __init__(self, full, name):
        self._g = (full, name)

    def group(self, i=0):
        return self._g[i]


def test_replace_var_whitespace_name_not_stripped():
    # 缺陷：var_name 未 strip，"{{ name }}" 这类带空格占位符查不到变量，原样残留未渲染
    fn = _make_replace_var({"name": "Alice"})
    assert fn(_Match("{{ name }}", " name ")) == "Alice"


def test_replace_var_tuple_value_not_json_serialized():
    # 缺陷：只判断 dict/list，tuple 等序列走 str() 输出 Python repr "(1, 2)"，与 JSON 输出契约不一致
    fn = _make_replace_var({"items": (1, 2)})
    assert fn(_Match("{{items}}", "items")) == json.dumps([1, 2], ensure_ascii=False, indent=2)


def test_replace_var_none_value_leaks_python_none():
    # 缺陷：None 值被 str() 成字面量 "None" 注入提示词，业务上应渲染为空串
    fn = _make_replace_var({"ctx": None})
    assert fn(_Match("{{ctx}}", "ctx")) == ""