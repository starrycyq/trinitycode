# === StrategySelector.def __init__(self, runtime_service=None) ===
import pytest
from unittest.mock import AsyncMock
from types import SimpleNamespace
from enum import Enum

from trinitycode.domain.strategies import StrategySelector


class Priority(Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


def test_StrategySelector_def___init___self__runtime_service_None__is_simple_accessor_false_positive_comparison():
    # Bug: _is_simple_accessor checks "=" in content, which matches "==", ">=", "<=", "!="
    # A setter with comparison logic is incorrectly classified as a simple accessor
    selector = StrategySelector()
    source = (
        "def set_threshold(self, value):\n"
        "    if value >= 0 and value <= 100:\n"
        "        self.threshold = value"
    )
    result = selector._is_simple_accessor("set_threshold", source)
    assert result is False  # Has conditional logic, not a simple accessor


async def test_StrategySelector_def___init___self__runtime_service_None__confidence_ignores_side_effects_for_accessor():
    # Bug: _calculate_confidence sets confidence=0.95 for simple accessors
    # AFTER the side-effects reduction, so side effects are ignored for accessors
    selector = StrategySelector()
    metrics = SimpleNamespace(combined_score=5.0, cyclomatic=1)
    segment = SimpleNamespace(
        name="set_value",
        source_code="def set_value(self, v):\n    open('file.txt', 'w').write(str(v))",
        class_name=None,
    )
    confidence = await selector._calculate_confidence(metrics, Priority.LOW, [], segment)
    assert confidence < 0.95  # Side effects should reduce confidence below 0.95


async def test_StrategySelector_def___init___self__runtime_service_None__select_strategy_records_to_runtime_service():
    # Invariant: when runtime_service is provided, select_strategy must call record()
    selector = StrategySelector(runtime_service=AsyncMock())
    metrics = SimpleNamespace(combined_score=5.0, cyclomatic=1)
    segment = SimpleNamespace(
        name="test_func",
        source_code="def test_func():\n    return 42",
        class_name=None,
    )
    strategy = await selector.select_strategy(segment, metrics, [], Priority.LOW)
    selector.runtime_service.record.assert_awaited_once()
    call_kwargs = selector.runtime_service.record.call_args.kwargs
    assert call_kwargs["stage"] == "strategy_selection"
    assert call_kwargs["node_type"] == "strategy_selector"

# === StrategySelector.def _is_simple_accessor(self, func_name: str, source_code: str) ===
import pytest
from trinitycode.domain.strategies import StrategySelector


def test_strategyselector_def__is_simple_accessor_self__func_name__str__source_code__str__comparison_operator_false_positive():
    # Bug: "=" in content matches ">=", "<=", "==" etc.
    # A getter with conditional logic using >= should NOT be a simple accessor,
    # but the method returns True because ">=" contains "=".
    selector = StrategySelector()
    source = (
        "def get_value(self):\n"
        "    if self._value >= 0:\n"
        "        return self._value\n"
        "    return 0"
    )
    assert selector._is_simple_accessor("get_value", source) is False


def test_strategyselector_def__is_simple_accessor_self__func_name__str__source_code__str__equality_without_return_false_positive():
    # Bug: "=" in content matches "==" even when there is no return or assignment.
    # A getter with only a comparison (no return, no assignment) should NOT be
    # a simple accessor, but the method returns True because "==" contains "=".
    selector = StrategySelector()
    source = (
        "def get_status(self):\n"
        "    if x == y:\n"
        "        pass"
    )
    assert selector._is_simple_accessor("get_status", source) is False


def test_strategyselector_def__is_simple_accessor_self__func_name__str__source_code__str__setter_with_validation_false_positive():
    # Bug: setter with validation logic (raise) is misclassified as simple accessor.
    # The method only checks for "=" (assignment) and "return", but does not
    # detect validation logic like raise/if — a setter with validation is NOT simple.
    selector = StrategySelector()
    source = (
        "def set_value(self, v):\n"
        "    if v < 0:\n"
        "        raise ValueError\n"
        "    self._value = v"
    )
    assert selector._is_simple_accessor("set_value", source) is False

# === StrategySelector.def _has_side_effects(self, source_code: str) ===
import pytest
from trinitycode.domain.strategies import StrategySelector

def test_StrategySelector__has_side_effects_case_insensitive():
    # Bug: _has_side_effects does not lowercase input, so "Open(" / "Print(" etc.
    # are missed. The caller _calculate_confidence lowercases before calling,
    # but the method itself should be robust to mixed-case source code.
    selector = StrategySelector()
    assert selector._has_side_effects("Open('file.txt')") is True

def test_StrategySelector__has_side_effects_no_false_positive_substring():
    # Bug: substring matching causes false positives — "write(" is found inside
    # "rewrite(", so a pure function like rewrite() is incorrectly flagged as
    # having side effects.
    selector = StrategySelector()
    assert selector._has_side_effects("def rewrite(text): return text.replace('a', 'b')") is False

def test_StrategySelector__has_side_effects_handles_none():
    # Bug: passing None raises TypeError instead of being handled gracefully.
    # The method should treat None/empty as "no side effects" (return False).
    selector = StrategySelector()
    assert selector._has_side_effects(None) is False

# === StrategySelector.def _has_exception_handling(self, source_code: str) ===
import pytest
from trinitycode.domain.strategies import StrategySelector


def test_strategyselector_def__has_exception_handling_self__source_code__str__retry_substring_false_positive():
    # 缺陷：裸子串匹配 "try:"，注释/标识符中的 "retry:" 被误判为存在异常处理
    selector = StrategySelector()
    source = "def fetch():\n    # retry: on transient failure\n    return data"
    assert selector._has_exception_handling(source) is False


def test_strategyselector_def__has_exception_handling_self__source_code__str__try_in_string_literal_false_positive():
    # 缺陷：字符串字面量中的 "try:" 文本被误判为异常处理语句
    selector = StrategySelector()
    source = 'msg = "try: reconnecting"\nlog(msg)'
    assert selector._has_exception_handling(source) is False


def test_strategyselector_def__has_exception_handling_self__source_code__str__none_source_returns_false():
    # 缺陷：空值未防御，None 输入抛 TypeError；业务上"无代码"应返回 False 而非崩溃
    selector = StrategySelector()
    assert selector._has_exception_handling(None) is False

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
