import pytest

from trinitycode.infrastructure.analyzer.flow_analyzer import ExecutionPath


def test_ExecutionPath_steps_default_isolated_per_instance():
    # 不变量：steps 为可变默认值，必须每个实例独立（default_factory），
    # 一个路径追加步骤不得污染另一个路径。
    p1 = ExecutionPath(name="main")
    p2 = ExecutionPath(name="alt")
    assert p1.steps == []
    assert p1.condition is None
    assert p1.outcome is None
    assert p1.is_exception_path is False
    p1.steps.append("step-1")
    assert p1.steps == ["step-1"]
    assert p2.steps == [], "steps 默认列表在实例间共享（可变默认值缺陷）"
    assert ExecutionPath(name="third").steps == []


def test_ExecutionPath_requires_name():
    # 不变量：name 是必填标识，缺失必须拒绝构造，而不是静默生成无名路径。
    with pytest.raises(TypeError) as excinfo:
        ExecutionPath()
    assert "name" in str(excinfo.value), f"缺失 name 的报错应指明字段 name，实际: {excinfo.value}"


def test_ExecutionPath_rejects_blank_name():
    # 业务不变量：执行路径名用于标识/展示，空串或纯空白是非法输入，应被拒绝。
    with pytest.raises(ValueError) as empty_exc:
        ExecutionPath(name="")
    assert "name" in str(empty_exc.value).lower(), f"空名报错应指明 name，实际: {empty_exc.value}"

    with pytest.raises(ValueError) as blank_exc:
        ExecutionPath(name="   ")
    assert "name" in str(blank_exc.value).lower(), f"空白名报错应指明 name，实际: {blank_exc.value}"

import pytest

from trinitycode.infrastructure.analyzer.flow_analyzer import DataFlow


def test_DataFlow_construct_with_defaults():
    # 不变量：DataFlow 必须是可实例化的数据类，只给 input_name 时其余字段取声明的默认值。
    # 缺陷怀疑：类体使用了 field(default_factory=list) 但缺少 @dataclass 装饰/导入，构造会 TypeError。
    flow = DataFlow(input_name="raw")
    assert flow.input_name == "raw"
    assert flow.input_type is None
    assert flow.transformations == []
    assert flow.output_name is None
    assert flow.output_type is None


def test_DataFlow_transformations_default_is_per_instance():
    # 不变量：transformations 默认列表必须每实例独立（default_factory），不能跨实例共享可变状态。
    a = DataFlow(input_name="a")
    b = DataFlow(input_name="b")
    a.transformations.append("strip")
    assert a.transformations == ["strip"]
    assert b.transformations == []
    assert a.transformations is not b.transformations


def test_DataFlow_requires_input_name():
    # 不变量：input_name 是必填字段（无默认值），缺省构造必须被拒绝且错误信息指向该字段。
    with pytest.raises(TypeError) as excinfo:
        DataFlow()
    assert "input_name" in str(excinfo.value)

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from trinitycode.infrastructure.analyzer.flow_analyzer import BusinessFlowAnalyzer


def _seg(source, name="f"):
    return SimpleNamespace(name=name, source_code=source)


# 缺陷: source_code=None 时 ast.parse(None) 抛 TypeError（未被 SyntaxError 分支捕获），
# 空值输入必须像空源码一样被优雅降级为空分析结果，而不是崩溃。
def test_BusinessFlowAnalyzer_analyze_none_source_code_degrades_gracefully():
    analyzer = BusinessFlowAnalyzer()
    result = asyncio.run(analyzer.analyze(_seg(None, name="broken")))
    assert result == {
        "function_name": "broken",
        "execution_paths": [],
        "data_flows": [],
        "decision_points": [],
    }


# 缺陷: _extract_data_flows 对每个参数都遍历整个函数收集所有赋值，
# 导致与参数 b 无关的 `x = a + 1` 被记入 b 的 transformations（数据流串味）。
def test_BusinessFlowAnalyzer_data_flows_are_isolated_per_argument():
    src = "def f(a, b):\n    x = a + 1\n    return x\n"
    runtime = SimpleNamespace(record=AsyncMock())
    analyzer = BusinessFlowAnalyzer(runtime_service=runtime)

    results = asyncio.run(analyzer.analyze_segments([_seg(src, name="f")]))

    assert len(results) == 1
    flows = {df["input_name"]: df for df in results[0]["data_flows"]}
    assert flows["a"]["transformations"] == ["assign_to_x"]
    assert flows["b"]["transformations"] == []
    runtime.record.assert_awaited_once()
    assert runtime.record.await_args.kwargs["function_name"] == "f"
    assert runtime.record.await_args.kwargs["data"]["data_flows_count"] == 2


# 缺陷: else 分支只识别 Return 且丢弃返回值表达式，Assign 完全被忽略，
# 与 if-true 路径的提取规则不一致，导致 false 路径步骤丢失。
def test_BusinessFlowAnalyzer_else_path_records_assignment_and_return_value():
    src = (
        "def f(x):\n"
        "    if x:\n"
        "        return 1\n"
        "    else:\n"
        "        y = 2\n"
        "        return y\n"
    )
    analyzer = BusinessFlowAnalyzer()
    result = asyncio.run(analyzer.analyze(_seg(src, name="f")))

    paths = {p["name"]: p for p in result["execution_paths"]}
    assert paths["f_if_true"]["steps"] == ["return 1"]
    assert paths["f_if_false"]["steps"] == ["assignment", "return y"]
    assert paths["f_if_false"]["outcome"] == "return"

# === DataFlow ===
import pytest
from trinitycode.infrastructure.analyzer.flow_analyzer import DataFlow

def test_DataFlow_input_name_required():
    # 不变量：input_name 是数据流的必填标识，缺失时构造必须失败
    with pytest.raises(TypeError):
        DataFlow()
    # 强断言：正常构造后 input_name 必须被正确赋值
    obj = DataFlow(input_name="valid_input")
    assert obj.input_name == "valid_input"

def test_DataFlow_input_name_must_be_nonempty_string():
    # 业务逻辑：数据流必须有非空字符串输入名；代码未做校验，空串/None 被静默接受，属缺陷
    # 期望行为：空串和 None 应被拒绝并抛 ValueError
    with pytest.raises(ValueError):
        DataFlow(input_name="")
    with pytest.raises(ValueError):
        DataFlow(input_name=None)
    # 强断言：正常路径不受影响
    obj = DataFlow(input_name="valid")
    assert obj.input_name == "valid"

def test_DataFlow_transformations_default_not_shared():
    # 不变量：每个实例的 transformations 默认列表必须相互独立，避免可变默认值共享陷阱
    a = DataFlow(input_name="a")
    b = DataFlow(input_name="b")
    a.transformations.append("t1")
    assert b.transformations == []
    assert a.transformations == ["t1"]

# === BusinessFlowAnalyzer.def __init__(self, runtime_service=None) ===
import pytest
from unittest.mock import AsyncMock
from trinitycode.infrastructure.analyzer.flow_analyzer import BusinessFlowAnalyzer

def test_BusinessFlowAnalyzer_def___init___self__runtime_service_none__stores_runtime_service():
    mock_service = AsyncMock()
    analyzer = BusinessFlowAnalyzer(runtime_service=mock_service)
    assert analyzer.runtime_service is mock_service

def test_BusinessFlowAnalyzer_def___init___self__runtime_service_none__default_is_none():
    analyzer = BusinessFlowAnalyzer()
    assert analyzer.runtime_service is None

# === BusinessFlowAnalyzer.def analyze(self, segment: Any) ===
import asyncio
import pytest
from trinitycode.infrastructure.analyzer.flow_analyzer import BusinessFlowAnalyzer


class _Segment:
    """模拟代码段：具备 name / source_code 属性。"""

    def __init__(self, name: str = "func", source_code: str = ""):
        self.name = name
        self.source_code = source_code


def _run(coro):
    """同步包装 async 方法，避免依赖 pytest-asyncio。"""
    return asyncio.run(coro)


def test_BusinessFlowAnalyzer_analyze_syntax_error_keeps_result_schema():
    # 缺陷：SyntaxError 分支返回的 dict 缺少 "decision_points" 键，
    # 而正常分支包含该键——结果 schema 不稳定，消费者按 schema 取键会 KeyError。
    analyzer = BusinessFlowAnalyzer()
    result = _run(analyzer.analyze(_Segment("bad", "def f(:\n    pass")))

    assert set(result.keys()) == {
        "function_name",
        "execution_paths",
        "data_flows",
        "decision_points",
    }
    assert result["function_name"] == "bad"
    assert result["execution_paths"] == []
    assert result["data_flows"] == []
    assert result["decision_points"] == []


def test_BusinessFlowAnalyzer_analyze_non_string_source_does_not_crash():
    # 缺陷：analyze 只捕获 SyntaxError；source_code 为非字符串时 ast.parse
    # 抛 TypeError 直接穿透——业务不变量：analyze 对任意 segment 必须返回
    # 结构化分析结果，而不是让调用方崩溃。
    analyzer = BusinessFlowAnalyzer()
    result = _run(analyzer.analyze(_Segment("weird", 123)))

    assert result["function_name"] == "weird"
    assert result["execution_paths"] == []
    assert result["data_flows"] == []
    assert result["decision_points"] == []


def test_BusinessFlowAnalyzer_analyze_no_silent_path_truncation():
    # 缺陷：execution_paths 被 paths[:5] 静默截断，decision_points 却不截断——
    # 6 个 if 时路径数(5)与决策点数(6)自相矛盾，分析结果静默丢失数据。
    src = "\n".join(f"if x > {i}:\n    y{i} = 1" for i in range(6))
    analyzer = BusinessFlowAnalyzer()
    result = _run(analyzer.analyze(_Segment("many_ifs", src)))

    assert len(result["decision_points"]) == 6
    assert len(result["execution_paths"]) == 6
    assert len(result["data_flows"]) == 0

# === BusinessFlowAnalyzer.def analyze_segments(self, segments: list[Any]) ===
import asyncio
import pytest
from trinitycode.infrastructure.analyzer.flow_analyzer import BusinessFlowAnalyzer


class FakeSegment:
    def __init__(self, name, source_code):
        self.name = name
        self.source_code = source_code


def test_analyze_segments_data_flow_transformations_duplicated_across_args():
    # Bug: _extract_data_flows walks the ENTIRE function body for EACH argument,
    # so every assignment in the function gets appended to every DataFlow's
    # transformations list. Business logic: each argument's flow should only
    # track transformations involving that variable, not all assignments.
    source = "def foo(a, b):\n    x = 1\n    return x\n"
    segment = FakeSegment("foo", source)
    analyzer = BusinessFlowAnalyzer()
    results = asyncio.run(analyzer.analyze_segments([segment]))
    data_flows = results[0]["data_flows"]
    assert len(data_flows) == 2
    # Expected: neither 'a' nor 'b' flow should contain "assign_to_x"
    # (x is unrelated to both arguments)
    assert "assign_to_x" not in data_flows[0]["transformations"]
    assert "assign_to_x" not in data_flows[1]["transformations"]


def test_analyze_segments_silently_truncates_execution_paths():
    # Bug: paths[:5] silently drops execution paths beyond the first 5.
    # Business logic: all execution paths in the code should be analyzed,
    # not arbitrarily truncated.
    source = (
        "def foo():\n"
        "    if True: pass\n"
        "    if True: pass\n"
        "    if True: pass\n"
        "    if True: pass\n"
        "    if True: pass\n"
        "    if True: pass\n"
    )
    segment = FakeSegment("foo", source)
    analyzer = BusinessFlowAnalyzer()
    results = asyncio.run(analyzer.analyze_segments([segment]))
    # Expected: 6 if statements → 6 execution paths
    assert len(results[0]["execution_paths"]) == 6


def test_analyze_segments_drops_non_assign_return_from_steps():
    # Bug: _extract_execution_paths only captures ast.Return and ast.Assign
    # in steps, silently dropping ast.Expr (function calls like print()),
    # ast.For, ast.While, nested ast.If, etc.
    # Business logic: steps should represent the full execution path.
    source = "def foo():\n    if True:\n        print('hello')\n        return 1\n"
    segment = FakeSegment("foo", source)
    analyzer = BusinessFlowAnalyzer()
    results = asyncio.run(analyzer.analyze_segments([segment]))
    true_path = results[0]["execution_paths"][0]
    # Expected: steps should include a representation of the print('hello') call
    assert any("print" in s for s in true_path["steps"])

# === BusinessFlowAnalyzer.def _extract_execution_paths(self, tree: ast.AST, func_name: str) ===
import ast
import pytest
from trinitycode.infrastructure.analyzer.flow_analyzer import BusinessFlowAnalyzer


def test_BusinessFlowAnalyzer__extract_execution_paths_else_ignores_assignments():
    # Bug: false path (else) only captures ast.Return, ignoring ast.Assign
    # while true path captures both. Inconsistent data extraction.
    source = """
def foo(x):
    if x > 0:
        y = 1
        return y
    else:
        z = 2
        return z
"""
    tree = ast.parse(source)
    analyzer = BusinessFlowAnalyzer()
    paths = analyzer._extract_execution_paths(tree, "foo")

    false_path = next(p for p in paths if p.name == "foo_if_false")
    assert "assignment" in false_path.steps, "else path should capture assignments like true path does"


def test_BusinessFlowAnalyzer__extract_execution_paths_duplicate_names_for_nested_if():
    # Bug: nested if/elif produces paths with duplicate names ({func_name}_if_true)
    # because both outer and inner ifs use the same name template
    source = """
def foo(x):
    if x > 0:
        return 1
    elif x < 0:
        return -1
"""
    tree = ast.parse(source)
    analyzer = BusinessFlowAnalyzer()
    paths = analyzer._extract_execution_paths(tree, "foo")

    names = [p.name for p in paths]
    assert len(names) == len(set(names)), "path names should be unique for nested if/elif"


def test_BusinessFlowAnalyzer__extract_execution_paths_try_tuple_exception_loses_type():
    # Bug: except (ValueError, TypeError) - handler.type is ast.Tuple without .id
    # falls back to generic "Exception", losing actual exception types
    source = """
def foo():
    try:
        pass
    except (ValueError, TypeError):
        pass
"""
    tree = ast.parse(source)
    analyzer = BusinessFlowAnalyzer()
    paths = analyzer._extract_execution_paths(tree, "foo")

    exc_path = next(p for p in paths if p.is_exception_path)
    assert exc_path.name != "foo_except_Exception", "tuple exception types should not be lost as generic Exception"

# === BusinessFlowAnalyzer.def _extract_data_flows(self, tree: ast.AST) ===
import ast
import pytest
from trinitycode.infrastructure.analyzer.flow_analyzer import BusinessFlowAnalyzer


def test_BusinessFlowAnalyzer__extract_data_flows__keyword_only_args_not_tracked():
    # Bug: node.args.args only covers positional args, missing kwonlyargs
    # Business logic: all function parameters (including keyword-only) should be tracked
    source = """
def foo(x, *, y, z):
    pass
"""
    tree = ast.parse(source)
    analyzer = BusinessFlowAnalyzer()
    flows = analyzer._extract_data_flows(tree)
    input_names = [f.input_name for f in flows]
    assert "y" in input_names, "keyword-only arg 'y' should be tracked as data flow"
    assert "z" in input_names, "keyword-only arg 'z' should be tracked as data flow"


def test_BusinessFlowAnalyzer__extract_data_flows__truncation_drops_args():
    # Bug: flows[:5] silently drops data flows for functions with >5 args
    # Business logic: all arguments should be tracked, not silently truncated
    source = """
def foo(a, b, c, d, e, f, g):
    pass
"""
    tree = ast.parse(source)
    analyzer = BusinessFlowAnalyzer()
    flows = analyzer._extract_data_flows(tree)
    assert len(flows) == 7, f"Expected 7 data flows, got {len(flows)}"
    input_names = [f.input_name for f in flows]
    assert "g" in input_names, "arg 'g' should be tracked"


def test_BusinessFlowAnalyzer__extract_data_flows__transformations_not_scoped_to_arg():
    # Bug: all assignments in function body are attributed to every arg
    # Business logic: transformations should only track assignments related to the arg
    source = """
def foo(x):
    y = 1
    z = 2
"""
    tree = ast.parse(source)
    analyzer = BusinessFlowAnalyzer()
    flows = analyzer._extract_data_flows(tree)
    x_flow = next(f for f in flows if f.input_name == "x")
    assert "assign_to_y" not in x_flow.transformations, \
        "transformations should not include assignments to unrelated variable 'y'"
    assert "assign_to_z" not in x_flow.transformations, \
        "transformations should not include assignments to unrelated variable 'z'"

# === BusinessFlowAnalyzer.def _identify_decision_points(self, tree: ast.AST) ===
import ast
import pytest
from trinitycode.infrastructure.analyzer.flow_analyzer import BusinessFlowAnalyzer


def test_BusinessFlowAnalyzer_identify_decision_points_for_loop_has_condition():
    # Bug: For loop decision points are missing the "condition" field that If and While have.
    # A for loop is a decision point (iterate or stop), and should expose what it iterates over.
    code = "for x in items:\n    pass\n"
    tree = ast.parse(code)
    analyzer = BusinessFlowAnalyzer()
    points = analyzer._identify_decision_points(tree)
    assert len(points) == 1
    assert points[0]["type"] == "iteration"
    assert "condition" in points[0], "For loop decision point must include a condition/iterable field"


def test_BusinessFlowAnalyzer_identify_decision_points_while_has_complexity():
    # Bug: While loop decision points are missing the "complexity" field that If has.
    # Both are conditional decision points and should report complexity consistently.
    code = "while x:\n    pass\n"
    tree = ast.parse(code)
    analyzer = BusinessFlowAnalyzer()
    points = analyzer._identify_decision_points(tree)
    assert len(points) == 1
    assert points[0]["type"] == "loop"
    assert "complexity" in points[0], "While loop decision point must include a complexity field"


def test_BusinessFlowAnalyzer_identify_decision_points_complexity_reflects_condition():
    # Bug: complexity = len(list(ast.walk(node))) // 10 + 1 walks the entire If subtree
    # (including body), so a simple condition with a large body scores higher than
    # a complex condition with a small body. Complexity should reflect condition complexity.
    code_simple_cond = (
        "if x:\n"
        "    a = 1\n    b = 2\n    c = 3\n    d = 4\n    e = 5\n"
        "    f = 6\n    g = 7\n    h = 8\n    i = 9\n    j = 10\n"
    )
    code_complex_cond = (
        "if a and b and c and d and e and f and g and h and i and j:\n"
        "    pass\n"
    )
    tree_simple = ast.parse(code_simple_cond)
    tree_complex = ast.parse(code_complex_cond)
    analyzer = BusinessFlowAnalyzer()
    points_simple = analyzer._identify_decision_points(tree_simple)
    points_complex = analyzer._identify_decision_points(tree_complex)
    assert points_complex[0]["complexity"] > points_simple[0]["complexity"], (
        "Complexity should reflect condition complexity, not body size"
    )
