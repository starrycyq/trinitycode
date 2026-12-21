import ast
import asyncio
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from trinitycode.infrastructure.analyzer.scenario_analyzer import ScenarioAnalyzer


# 缺陷: _analyze_file 用 ast.walk 遍历全树，类内方法既是 FunctionDef 又被 _analyze_class 处理，
# 导致同一方法被重复登记（一次 type=function，一次 type=method）。不变量: 每个方法只应产生一个场景。
def test_ScenarioAnalyzer_class_method_not_duplicated(tmp_path):
    src = tmp_path / "mod.py"
    src.write_text(
        "class Service:\n"
        "    def run(self, x):\n"
        "        print(x)\n"
        "        return x\n",
        encoding="utf-8",
    )
    analyzer = ScenarioAnalyzer()
    scenarios = asyncio.run(analyzer.analyze([src]))

    run_scenarios = [s for s in scenarios if s["name"] == "run"]
    assert len(run_scenarios) == 1, f"方法被重复登记: {run_scenarios}"
    assert run_scenarios[0]["type"] == "method"
    assert run_scenarios[0]["class"] == "Service"


# 缺陷: 只识别 ast.FunctionDef，忽略 ast.AsyncFunctionDef；异步函数/协程是集成测试的核心场景，
# 不变量: 顶层 async def 必须被识别为 function 场景。
def test_ScenarioAnalyzer_async_function_is_analyzed(tmp_path):
    src = tmp_path / "async_mod.py"
    src.write_text(
        "async def fetch(url):\n"
        "    return await load(url)\n",
        encoding="utf-8",
    )
    analyzer = ScenarioAnalyzer()
    scenarios = asyncio.run(analyzer.analyze([src]))

    names = [s["name"] for s in scenarios]
    assert "fetch" in names, f"异步函数被漏掉: {scenarios}"
    fetch = next(s for s in scenarios if s["name"] == "fetch")
    assert fetch["type"] == "function"
    assert fetch["has_return"] is True
    assert "load" in fetch["calls"]


# 正常路径 + 跨方法交互: analyze 必须把真实场景数与路径写入 runtime_service（用 mock 隔离 IO 依赖）。
def test_ScenarioAnalyzer_records_runtime_service_with_actual_count(tmp_path):
    src = tmp_path / "plain.py"
    src.write_text("def helper(a):\n    return compute(a)\n", encoding="utf-8")
    missing = tmp_path / "nope.py"

    service = AsyncMock()
    analyzer = ScenarioAnalyzer(runtime_service=service)
    scenarios = asyncio.run(analyzer.analyze([src, missing]))

    assert [s["name"] for s in scenarios] == ["helper"]
    service.record.assert_awaited_once()
    kwargs = service.record.await_args.kwargs
    assert kwargs["stage"] == "scenario_analysis"
    assert kwargs["data"]["total_scenarios"] == len(scenarios) == 1
    assert kwargs["data"]["source_paths"] == [str(src), str(missing)]

# === ScenarioAnalyzer ===
import ast
import asyncio
import pytest
from pathlib import Path
from trinitycode.infrastructure.analyzer.scenario_analyzer import ScenarioAnalyzer

def test_ScenarioAnalyzer_analyze_async_function_not_analyzed(tmp_path):
    analyzer = ScenarioAnalyzer()
    py_file = tmp_path / 'async_mod.py'
    py_file.write_text('async def fetch_data():\n    return await something()\n', encoding='utf-8')
    scenarios = asyncio.run(analyzer._analyze_file(py_file))
    assert len(scenarios) == 1
    assert scenarios[0]['name'] == 'fetch_data'

def test_ScenarioAnalyzer_analyze_function_filters_simple():
    analyzer = ScenarioAnalyzer()
    source = 'def simple():\n    pass\n'
    tree = ast.parse(source)
    node = tree.body[0]
    result = analyzer._analyze_function(node, source, Path('test.py'))
    assert result is None

def test_ScenarioAnalyzer_analyze_function_with_calls():
    analyzer = ScenarioAnalyzer()
    source = 'def process():\n    helper()\n    validate()\n'
    tree = ast.parse(source)
    node = tree.body[0]
    result = analyzer._analyze_function(node, source, Path('test.py'))
    assert result is not None
    assert result['name'] == 'process'
    assert result['calls'] == ['helper', 'validate']
    assert result['complexity'] == 2

def test_ScenarioAnalyzer_analyze_class_methods():
    analyzer = ScenarioAnalyzer()
    source = 'class Service:\n    def handle(self):\n        self.process()\n'
    tree = ast.parse(source)
    class_node = tree.body[0]
    scenarios = analyzer._analyze_class(class_node, source, Path('test.py'))
    assert len(scenarios) == 1
    assert scenarios[0]['type'] == 'method'
    assert scenarios[0]['class'] == 'Service'
    assert scenarios[0]['name'] == 'handle'

def test_ScenarioAnalyzer_get_call_name_attribute():
    analyzer = ScenarioAnalyzer()
    source = 'x = obj.method()\n'
    tree = ast.parse(source)
    call_node = tree.body[0].value
    name = analyzer._get_call_name(call_node)
    assert name == 'method'

def test_ScenarioAnalyzer_get_call_name_name():
    analyzer = ScenarioAnalyzer()
    source = 'x = func(arg)\n'
    tree = ast.parse(source)
    call_node = tree.body[0].value
    name = analyzer._get_call_name(call_node)
    assert name == 'func'

def test_ScenarioAnalyzer_get_call_name_complex():
    analyzer = ScenarioAnalyzer()
    source = 'x = a.b.c()\n'
    tree = ast.parse(source)
    call_node = tree.body[0].value
    name = analyzer._get_call_name(call_node)
    assert name == 'c'
