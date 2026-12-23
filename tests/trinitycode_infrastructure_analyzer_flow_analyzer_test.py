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

# === _step_name ===
import ast
import pytest
from trinitycode.infrastructure.analyzer.flow_analyzer import _step_name

def test__step_name_expr_none_value():
    # Bug: ast.Expr(value=None) calls ast.unparse(None) → TypeError;
    # Return case guards None but Expr branch does not — inconsistent null handling
    node = ast.Expr(value=None)
    result = _step_name(node)
    assert result == "expr:"

def test__step_name_augassign_returns_assignment():
    # Bug: ast.AugAssign falls through to generic ast.unparse(child),
    # returning "x += 1" instead of "assignment" like ast.Assign
    node = ast.AugAssign(target=ast.Name(id='x'), op=ast.Add(), value=ast.Constant(value=1))
    result = _step_name(node)
    assert result == "assignment"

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
