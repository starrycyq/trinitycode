import json

import pytest

from trinitycode.infrastructure.analyzer.function_analyzer import FunctionType


# 缺陷: str 混入 Enum 在 Python<3.11 下 str()/f-string 返回 "FunctionType.CALCULATOR" 而非 "calculator"，
# 业务上它被当作字符串类型使用（日志/序列化/拼接），必须产出裸值。
@pytest.mark.parametrize("member", list(FunctionType))
def test_FunctionType_str_serialization_yields_raw_value(member):
    assert str(member) == member.value
    assert f"{member}" == member.value
    assert "%s" % member == member.value
    assert json.dumps({"type": member}) == json.dumps({"type": member.value})


# 不变量: 非法值必须被拒绝（ValueError），绝不能静默降级为 UNKNOWN 或接受大小写/空白变体。
@pytest.mark.parametrize("bad", ["", "Calculator", "CALCULATOR", " calculator ", "calc", None, 0])
def test_FunctionType_rejects_invalid_value(bad):
    # 前置强断言: 该输入确实不属于任何合法分类值
    assert all(m.value != bad for m in FunctionType)
    with pytest.raises(ValueError) as excinfo:
        FunctionType(bad)
    assert excinfo.type is ValueError
    assert "FunctionType" in str(excinfo.value)
    # 拒绝后不得产生任何成员（尤其不能静默落到 UNKNOWN）
    assert all(m.value != bad for m in FunctionType)
    assert FunctionType.UNKNOWN.value == "unknown"


# 不变量: 值集合唯一、全小写标识符，且 value -> member 往返一致（分类标签是稳定契约）。
def test_FunctionType_values_unique_and_roundtrip():
    values = [m.value for m in FunctionType]
    assert len(values) == len(set(values))
    for m in FunctionType:
        assert m.value == m.value.lower()
        assert m.value == m.value.strip()
        assert m.value.replace("_", "").isalnum()
        assert FunctionType(m.value) is m
        assert m == m.value
    assert FunctionType.UNKNOWN.value == "unknown"
    assert set(values) == {
        "calculator", "validator", "transformer", "accessor",
        "crud", "orchestrator", "handler", "utility", "unknown",
    }

import pytest
from trinitycode.infrastructure.analyzer.function_analyzer import RiskLevel


# 不变量：四个风险级别必须齐全、值与名称严格对应，且作为 str 枚举可直接当字符串用（序列化契约）
def test_RiskLevel_members_values_and_str_contract():
    expected = {"LOW": "low", "MEDIUM": "medium", "HIGH": "high", "CRITICAL": "critical"}
    assert {m.name: m.value for m in RiskLevel} == expected
    assert len(list(RiskLevel)) == 4  # 无别名/重复值导致的成员丢失
    for name, value in expected.items():
        member = RiskLevel[name]
        assert isinstance(member, str)
        assert member == value
        assert str(member) == value  # str(Enum) 混入类必须保持原始字符串语义


# 非法输入必须被拒绝：未知字符串 / None / 大小写不匹配都不能静默构造出成员
def test_RiskLevel_rejects_invalid_values():
    for bad in ["unknown", "", "LOW", "High", None, 0]:
        with pytest.raises(ValueError) as excinfo:
            RiskLevel(bad)
        assert excinfo.type is ValueError
        assert str(bad) in str(excinfo.value)
        assert all(m.value != bad for m in RiskLevel)  # 不得为非法输入生成成员


# 值反查必须回到同一单例成员（跨模块比较/字典键使用的不变量）
def test_RiskLevel_value_lookup_identity():
    for member in RiskLevel:
        assert RiskLevel(member.value) is member
        assert RiskLevel(member.value) == member.value

import pytest

from trinitycode.infrastructure.analyzer.function_analyzer import BusinessRule


# 不变量：description 是业务规则的唯一必填语义字段，空串/纯空白必须被拒绝，
# 否则会产生一条“无内容”的业务规则污染分析结果。当前实现无任何校验。
@pytest.mark.parametrize("bad_description", ["", "   ", "\t\n"])
def test_BusinessRule_rejects_empty_description(bad_description):
    rejected = False
    rule = None
    try:
        rule = BusinessRule(description=bad_description)
    except (ValueError, TypeError):
        rejected = True
    assert rejected is True, f"空白 description={bad_description!r} 必须被拒绝，实际构造出 {rule!r}"
    assert rule is None, "非法 description 不应产生 BusinessRule 实例"


# 不变量：location=(start_line, end_line) 必须满足 1 <= start <= end，
# 反向区间 (10, 3) 是区间错乱，必须被拒绝而不是静默接受。
def test_BusinessRule_rejects_reversed_location_range():
    rejected = False
    rule = None
    try:
        rule = BusinessRule(description="金额必须为正", location=(10, 3))
    except (ValueError, TypeError):
        rejected = True
    assert rejected is True, "反向区间 (10, 3) 必须被拒绝"
    assert rule is None or rule.location is None, "非法区间不得被保存为 location"


# 不变量：行号从 1 起算，0 或负数行号非法；当前实现直接放行。
@pytest.mark.parametrize("bad_location", [(0, 5), (-1, 4), (3, -2)])
def test_BusinessRule_rejects_non_positive_line_numbers(bad_location):
    rejected = False
    rule = None
    try:
        rule = BusinessRule(description="路径必须校验", location=bad_location)
    except (ValueError, TypeError):
        rejected = True
    assert rejected is True, f"非正行号 {bad_location!r} 必须被拒绝"
    assert rule is None or rule.location is None, "非法行号不得被保存为 location"

import pytest

from trinitycode.infrastructure.analyzer.function_analyzer import DataFlow


# 不变量：每个实例的 transformations 必须独立（可变默认值不得跨实例共享）
def test_DataFlow_transformations_default_not_shared():
    a = DataFlow(input_name="a")
    b = DataFlow(input_name="b")
    assert a.transformations == []
    assert b.transformations == []
    a.transformations.append("strip")
    assert a.transformations == ["strip"]
    assert b.transformations == [], "默认 list 被多个实例共享，状态互相污染"
    assert DataFlow(input_name="c").transformations == []


# 不变量：input_name 是必填字段，缺失必须拒绝构造，且错误信息需指明缺失字段
def test_DataFlow_requires_input_name():
    with pytest.raises(TypeError) as excinfo:
        DataFlow()
    assert "input_name" in str(excinfo.value), "缺失必填字段的报错必须指明 input_name"


# 不变量：空/空白的 input_name 不是合法数据流标识，构造时必须被拒绝并指明字段
def test_DataFlow_rejects_blank_input_name():
    with pytest.raises(ValueError) as excinfo:
        DataFlow(input_name="   ")
    assert "input_name" in str(excinfo.value), "空白标识被拒绝时必须指明 input_name"

import pytest
from trinitycode.infrastructure.analyzer.function_analyzer import ExecutionPath


def test_ExecutionPath_steps_default_not_shared_between_instances():
    # 不变量：每个实例的 steps 必须独立（可变默认值不得跨实例共享）
    a = ExecutionPath(name="path_a")
    b = ExecutionPath(name="path_b")
    a.steps.append("call foo()")
    assert a.steps == ["call foo()"]
    assert b.steps == [], "steps 默认列表被多个实例共享，属于可变默认值缺陷"
    assert a.steps is not b.steps


def test_ExecutionPath_rejects_empty_name():
    # 缺陷：name 为空串/纯空白时构造未校验，执行路径失去可辨识标识
    with pytest.raises(ValueError) as exc_empty:
        ExecutionPath(name="")
    assert "name" in str(exc_empty.value).lower(), "空 name 必须抛出指明 name 字段的 ValueError"

    with pytest.raises(ValueError) as exc_blank:
        ExecutionPath(name="   ")
    assert "name" in str(exc_blank.value).lower(), "纯空白 name 必须被拒绝"


def test_ExecutionPath_exception_path_requires_outcome():
    # 缺陷：is_exception_path=True 却允许 outcome=None，异常路径语义不完整
    with pytest.raises(ValueError) as exc_info:
        ExecutionPath(name="raise_path", is_exception_path=True, outcome=None)
    assert "outcome" in str(exc_info.value).lower(), "异常路径缺少 outcome 必须抛出指明 outcome 的 ValueError"

    # 合法对照：显式给出 outcome 时应正常构造并保持状态
    ok = ExecutionPath(name="raise_path", is_exception_path=True, outcome="ValueError")
    assert ok.is_exception_path is True
    assert ok.outcome == "ValueError"

import copy
from types import SimpleNamespace

import pytest

from trinitycode.infrastructure.analyzer import function_analyzer as fa
from trinitycode.infrastructure.analyzer.function_analyzer import FunctionAnalysis


def _enum_value(name, default):
    cls = getattr(fa, name, None)
    if cls is not None:
        try:
            return list(cls)[0]
        except TypeError:
            pass
    return SimpleNamespace(value=default)


def _record(cls_name, **kwargs):
    cls = getattr(fa, cls_name, None)
    if cls is not None:
        try:
            return cls(**kwargs)
        except Exception:
            pass
    return SimpleNamespace(**kwargs)


def _analysis(**overrides):
    kwargs = dict(
        function_name="validate_path",
        function_type=_enum_value("FunctionType", "utility"),
        purpose="校验路径是否越界",
        business_rules=[_record("BusinessRule", description="禁止 ../ 穿越", condition="path.startswith('..')")],
        data_flows=[_record("DataFlow", input_name="path", transformations=["normpath", "resolve"])],
        execution_paths=[
            _record("ExecutionPath", name="happy", condition="合法路径", steps=["normalize", "compare"], outcome="返回绝对路径")
        ],
        risk_level=_enum_value("RiskLevel", "high"),
        test_scenarios=["越界路径", "空路径"],
        dependencies=["os.path"],
        side_effects=["读取文件系统"],
        assumptions=["base_dir 已存在", "path 非空"],
    )
    kwargs.update(overrides)
    return FunctionAnalysis(**kwargs)


# BUG: to_dict 丢弃了 assumptions 字段——序列化必须无损保留全部声明字段，否则下游丢失代码假设。
def test_FunctionAnalysis_to_dict_preserves_assumptions():
    obj = _analysis(assumptions=["base_dir 已存在", "path 非空"])
    data = obj.to_dict()
    assert "assumptions" in data, "to_dict 必须包含 assumptions 字段"
    assert data["assumptions"] == ["base_dir 已存在", "path 非空"]


# 正常路径：嵌套结构必须逐字段精确序列化（枚举取 .value，列表保序）。
def test_FunctionAnalysis_to_dict_serializes_all_nested_fields_exactly():
    obj = _analysis()
    data = obj.to_dict()
    assert data["function_name"] == "validate_path"
    assert data["function_type"] == obj.function_type.value
    assert data["risk_level"] == obj.risk_level.value
    assert data["purpose"] == "校验路径是否越界"
    assert data["business_rules"] == [{"description": "禁止 ../ 穿越", "condition": "path.startswith('..')"}]
    assert data["data_flows"] == [{"input": "path", "transformations": ["normpath", "resolve"]}]
    assert data["execution_paths"] == [
        {"name": "happy", "condition": "合法路径", "steps": ["normalize", "compare"], "outcome": "返回绝对路径"}
    ]
    assert data["test_scenarios"] == ["越界路径", "空路径"]
    assert data["dependencies"] == ["os.path"]
    assert data["side_effects"] == ["读取文件系统"]


# BUG: to_dict 直接返回内部 list 引用，调用方修改字典即污染分析结果——快照必须与对象状态隔离。
def test_FunctionAnalysis_to_dict_returns_isolated_snapshot():
    obj = _analysis()
    before = copy.deepcopy(obj.test_scenarios), copy.deepcopy(obj.dependencies), copy.deepcopy(obj.side_effects)
    data = obj.to_dict()
    data["test_scenarios"].append("注入")
    data["dependencies"].append("注入")
    data["side_effects"].append("注入")
    assert (obj.test_scenarios, obj.dependencies, obj.side_effects) == before

import asyncio
import inspect
from types import SimpleNamespace

import pytest

from trinitycode.infrastructure.analyzer.function_analyzer import FunctionAnalyzer


def _run(coro_or_value):
    if inspect.isawaitable(coro_or_value):
        return asyncio.run(coro_or_value)
    return coro_or_value


def _field(obj, *names):
    for n in names:
        if hasattr(obj, n):
            return getattr(obj, n)
    raise AssertionError(f"analysis result missing any of {names}: {obj!r}")


def _seg(name, source):
    return SimpleNamespace(name=name, source_code=source)


# 缺陷：函数类型识别用子串匹配，"address" 里的 "add" 会命中 CALCULATOR，
# 导致 format_address 被误判为计算器；业务上 format_ 前缀必须是 TRANSFORMER。
def test_FunctionAnalyzer_function_type_requires_word_boundary():
    analyzer = FunctionAnalyzer()
    seg = _seg("format_address", "def format_address(addr):\n    return addr.strip()\n")
    result = _run(analyzer.analyze(seg))
    ftype = _field(result, "function_type", "func_type", "type")
    assert getattr(ftype, "name", str(ftype)).upper().endswith("TRANSFORMER"), (
        f"format_address 应为 TRANSFORMER，实际 {ftype}"
    )


# 缺陷：风险词子串匹配，"tokenize" 含 "token" 被判 CRITICAL；
# 纯字符串切分函数没有任何安全语义，风险必须是最低级。
def test_FunctionAnalyzer_risk_level_no_substring_false_positive():
    analyzer = FunctionAnalyzer()
    seg = _seg("tokenize", "def tokenize(text):\n    return text.split()\n")
    result = _run(analyzer.analyze(seg))
    risk = _field(result, "risk_level", "risk")
    label = getattr(risk, "name", str(risk)).upper()
    assert "CRITICAL" not in label and "HIGH" not in label, (
        f"tokenize 无安全语义，不应为高风险，实际 {risk}"
    )


# 不变量：analyze_segments 必须对每个输入段产出一个结果且保持顺序，
# 不能丢段/去重/错位（off-by-one 或过滤空源码都属于缺陷）。
def test_FunctionAnalyzer_analyze_segments_preserves_count_and_order():
    analyzer = FunctionAnalyzer()
    segs = [
        _seg("calculate_total", "def calculate_total(a, b):\n    return a + b\n"),
        _seg("is_valid", "def is_valid(x):\n    return x > 0\n"),
        _seg("empty_one", ""),
    ]
    results = _run(analyzer.analyze_segments(segs))
    assert len(results) == 3
    names = [_field(r, "function_name", "name") for r in results]
    assert names == ["calculate_total", "is_valid", "empty_one"]