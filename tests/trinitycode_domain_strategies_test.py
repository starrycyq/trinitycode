# === StrategySelector.def __init__(self, runtime_service=None) -> None ===
import pytest
from unittest.mock import AsyncMock
from trinitycode.domain.strategies import StrategySelector

def test_strategyselector_def___init___self__runtime_service_none_____none_default():
    obj = StrategySelector()
    assert obj.runtime_service is None

def test_strategyselector_def___init___self__runtime_service_none_____none_custom():
    mock_svc = AsyncMock()
    obj = StrategySelector(runtime_service=mock_svc)
    assert obj.runtime_service is mock_svc

# === StrategySelector.def _is_simple_accessor(self, func_name: str, source_code: str) -> bool ===
import pytest
from trinitycode.domain.strategies import StrategySelector


def test_strategyselector_def__is_simple_accessor_checks_all_functions():
    # 缺陷：_is_simple_accessor 只遍历 funcs[0]，多函数时第二个访问器被漏检
    obj = StrategySelector()
    src = """
def helper():
    if x:
        return 1
    return 2

def get_name(self):
    return self._name
"""
    assert obj._is_simple_accessor("get_name", src) is True


def test_strategyselector_def__is_simple_accessor_first_non_accessor_false_positive():
    # 缺陷：只检查第一个函数，第一个虽简单却非访问器时错误返回 True
    obj = StrategySelector()
    src = """
def helper():
    return 1

def complex_func():
    if x:
        return 1
    return 2
"""
    assert obj._is_simple_accessor("complex_func", src) is False

# === StrategySelector.def _has_side_effects(self, source_code: str) -> bool ===
import pytest
from trinitycode.domain.strategies import StrategySelector

def test_strategyselector_def__has_side_effects_self__source_code__str_____bool_detects_del_as_side_effect():
    # 缺陷：正则缺少 del 关键字，del obj 是明显副作用（删除对象）
    obj = StrategySelector()
    assert obj._has_side_effects("del obj") is True

def test_strategyselector_def__has_side_effects_self__source_code__str_____bool_detects_requests_dot():
    # 基本功能：requests.xxx 应被检测为副作用
    obj = StrategySelector()
    assert obj._has_side_effects("requests.get('http://example.com')") is True

def test_strategyselector_def__has_side_effects_self__source_code__str_____bool_handles_none_and_empty():
    # 空值容错：None 和空字符串应返回 False
    obj = StrategySelector()
    assert obj._has_side_effects(None) is False
    assert obj._has_side_effects("") is False

# === StrategyAnalyzer ===
import asyncio
import pytest
from types import SimpleNamespace
import trinitycode.domain.strategies as strategies_module
from trinitycode.domain.strategies import StrategyAnalyzer
Priority = getattr(strategies_module, 'Priority')

def _fake_strategy(strategy_type='unit', priority=None, confidence=0.87):
    if priority is None:
        priority = Priority.HIGH
    return SimpleNamespace(strategy_type=SimpleNamespace(value=strategy_type), priority=SimpleNamespace(value=priority.value), confidence=confidence, include_boundary_tests=True, include_property_based=False, include_mutation_testing=False, max_test_cases=10, temperature=0.5)

def _segment(name):
    return SimpleNamespace(name=name, file=f'/path/to/{name}.py')

def _install_selector(analyzer, strategy_map=None):
    if strategy_map is None:
        strategy_map = {}
    default_strategy = _fake_strategy()

    async def fake_select(segment, metrics, test_types, priority):
        return strategy_map.get(segment.name, default_strategy)
    analyzer.selector = SimpleNamespace(select_strategy=fake_select)
    return analyzer

def test_StrategyAnalyzer_analyze_segment_maps_all_strategy_fields():
    analyzer = _install_selector(StrategyAnalyzer(), {'foo': _fake_strategy(strategy_type='integration', priority=Priority.LOW)})
    result = asyncio.run(analyzer.analyze_segment(_segment('foo'), SimpleNamespace(), ['unit'], Priority.HIGH))
    assert result['segment_name'] == 'foo'
    assert result['file_path'] == '/path/to/foo.py'
    assert result['strategy_confidence'] == 0.87
    assert result['strategy_details']['strategy_type'] == 'integration'
    assert result['strategy_details']['priority'] == Priority.LOW.value
    assert result['strategy_details']['include_boundary_tests'] is True
    assert result['strategy_details']['include_property_based'] is False
    assert result['strategy_details']['include_mutation_testing'] is False
    assert result['strategy_details']['max_test_cases'] == 10
    assert result['strategy_details']['temperature'] == 0.5

def test_StrategyAnalyzer_analyze_segments_summary_counts_and_high_priority():
    analyzer = _install_selector(StrategyAnalyzer(), {'a': _fake_strategy(strategy_type='unit', priority=Priority.HIGH), 'b': _fake_strategy(strategy_type='integration', priority=Priority.LOW), 'c': _fake_strategy(strategy_type='unit', priority=Priority.HIGH)})
    result = asyncio.run(analyzer.analyze_segments([_segment('a'), _segment('b'), _segment('c')], [SimpleNamespace() for _ in range(3)], [['unit'] for _ in range(3)], [Priority.HIGH, Priority.LOW, Priority.HIGH]))
    assert [s['segment_name'] for s in result['strategy_selections']] == ['a', 'b', 'c']
    summary = result['summary']
    assert summary['total_segments'] == 3
    assert summary['strategy_distribution'] == {'unit': 2, 'integration': 1}
    assert [s['segment_name'] for s in summary['high_priority_segments']] == ['a', 'c']
    assert all((s['strategy_details']['priority'] == Priority.HIGH.value for s in summary['high_priority_segments']))
