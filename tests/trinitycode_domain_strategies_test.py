# === StrategySelector.def _is_simple_accessor(self, func_name: str, source_code: str) -> bool ===
import sys

import pytest
from trinitycode.domain.strategies import StrategySelector


def test_strategyselector_def__is_simple_accessor_self__func_name__str__source_code__str_____bool_rejects_comparison_in_return():
    # Docstring: "含比较算子包装的 '=' 即非简单"——return with == must be rejected
    obj = StrategySelector()
    source = "def get_match(self) -> bool:\n    return self._val == 1\n"
    assert obj._is_simple_accessor("get_match", source) is False


def test_strategyselector_def__is_simple_accessor_self__func_name__str__source_code__str_____bool_accepts_plain_return():
    # Basic case: plain return of attribute access
    obj = StrategySelector()
    source = "def get_value(self) -> int:\n    return self._val\n"
    assert obj._is_simple_accessor("get_value", source) is True


def test_strategyselector_def__is_simple_accessor_self__func_name__str__source_code__str_____bool_rejects_control_flow():
    # Control flow (if) makes it non-simple
    obj = StrategySelector()
    source = "def get_value(self) -> int:\n    if self._val > 0:\n        return self._val\n    return 0\n"
    assert obj._is_simple_accessor("get_value", source) is False

# === StrategySelector.def _has_side_effects(self, source_code: str) -> bool ===
import pytest
from trinitycode.domain.strategies import StrategySelector

def test_strategyselector_def__has_side_effects_self__source_code__str_____bool_detects_del_call():
    # Defect: \bdel\s requires whitespace after 'del', so del(x) is missed
    obj = StrategySelector()
    assert obj._has_side_effects("del(x)") is True

def test_strategyselector_def__has_side_effects_self__source_code__str_____bool_detects_save_file_call():
    # Defect: expects ( immediately after keyword, so save_file(x) is missed
    obj = StrategySelector()
    assert obj._has_side_effects("save_file('out.txt')") is True

def test_strategyselector_def__has_side_effects_self__source_code__str_____bool_pure_function_not_flagged():
    # Normal: pure function with no side effects should return False
    obj = StrategySelector()
    assert obj._has_side_effects("def foo(x):\n    return x + 1") is False

# === StrategySelector.def _has_exception_handling(self, source_code: str) -> bool ===
import pytest
from trinitycode.domain.strategies import StrategySelector

@pytest.mark.skipif(
    sys.version_info < (3, 11), reason="except* 语法 Python 3.11+ 才可解析"
)
def test_strategyselector_def__has_exception_handling_self__source_code__str_____bool_detects_except_star():
    # Defect: _has_exception_handling 只检查 ast.Try，不检查 ast.TryStar（Python 3.11+ except*），导致 except* 代码漏判
    selector = StrategySelector()
    source = "try:\n    pass\nexcept* Exception as e:\n    pass"
    result = selector._has_exception_handling(source)
    assert result is True

def test_strategyselector_def__has_exception_handling_self__source_code__str_____bool_detects_regular_except():
    # Baseline: regular except 已被正确检测
    selector = StrategySelector()
    source = "try:\n    pass\nexcept Exception:\n    pass"
    result = selector._has_exception_handling(source)
    assert result is True

def test_strategyselector_def__has_exception_handling_self__source_code__str_____bool_handles_none_input():
    # Edge: None 输入应返回 False
    selector = StrategySelector()
    result = selector._has_exception_handling(None)
    assert result is False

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
