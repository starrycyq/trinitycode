"""策略映射表——场景差异的全部数据，无逻辑。

引擎（engine.py）只有一份编排代码；本文件定义每个策略的差异：
审计对象粒度、prompt 场景片段、模板、骨架小节开关、覆盖率开关等。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from typing import Callable


def _sanitize_module(module_path: str) -> str:
    """校验 module_path——空/None 回退到空字符串，避免 `from  import name` 语法无效。"""
    if not module_path or not module_path.strip():
        return ""
    return module_path.strip()


def _sanitize_name(name: str) -> str:
    """校验 name——非法标识符/换行注入回退到 safe_name，避免生成的测试函数名语法无效。"""
    if not name:
        return "target"
    # 换行/空格注入——替换为下划线
    name = re.sub(r"[^\w]", "_", name)
    # 数字开头非法——前缀下划线
    if name[0].isdigit():
        name = "_" + name
    return name


def _import_line(module_path: str, name: str) -> str:
    """生成 import 行——module_path 为空时不生成 `from  import name`（语法无效）。"""
    mp = _sanitize_module(module_path)
    nm = _sanitize_name(name)
    if mp:
        return f"from {mp} import {nm}"
    return f"# module_path 为空——请手动 import {nm}"


def _fn_template(module_path: str, name: str) -> str:
    mp = _sanitize_module(module_path)
    nm = _sanitize_name(name)
    import_line = f"from {mp} import {nm}" if mp else f"# module_path 为空——请手动 import {nm}"
    return (
        "## 模板（Python/pytest 示例）\n"
        "```python\n"
        "import pytest\n"
        f"{import_line}\n\n"
        f"def test_{nm}_bug_scenario():\n"
        "    # Bug: 描述发现的 bug\n"
        f"    result = {nm}(...)\n"
        "    assert result == expected_value  # 强断言：验证具体值\n"
        "    # 不要用 assert result is not None（弱断言）\n"
        "```\n\n"
    )


def _mock_template(module_path: str, name: str) -> str:
    mp = _sanitize_module(module_path)
    nm = _sanitize_name(name)
    return (
        "## 模板（Python/pytest 示例）\n"
        "```python\n"
        "import pytest\n"
        "from unittest.mock import patch, MagicMock\n"
        + _import_line(mp, nm) + "\n\n"
        f"def test_{nm}_behavior_with_mock():\n"
        "    mock_dep = MagicMock(return_value=EXPECTED_EXTERNAL_RESULT)\n"
        f"    with patch(\"{mp}.requests.get\", mock_dep):\n"
        f"        result = {nm}(...)\n"
        "    assert result == expected_value          # 强断言：业务结果\n"
        "    mock_dep.assert_called_once_with(...)    # 断言外部调用契约\n\n"
        f"def test_{nm}_handles_external_failure():\n"
        f"    with patch(\"{mp}.requests.get\", side_effect=TimeoutError(\"timeout\")):\n"
        "        with pytest.raises(...):\n"
        f"            {nm}(...)\n"
        "```\n\n"
    )


def _async_template(module_path: str, name: str) -> str:
    mp = _sanitize_module(module_path)
    nm = _sanitize_name(name)
    return (
        "## 模板（Python/pytest 示例）\n"
        "```python\n"
        "import pytest\n"
        "import asyncio\n"
        "from unittest.mock import AsyncMock, patch\n"
        + _import_line(mp, nm) + "\n\n"        "@pytest.mark.asyncio\n"
        f"async def test_{nm}_behavior():\n"
        "    # 描述针对什么缺陷/边界\n"
        f"    result = await {nm}(...)\n"
        "    assert result == expected_value  # 强断言：协程结果的具体值\n\n"
        "@pytest.mark.asyncio\n"
        f"async def test_{nm}_async_dependency_mocked():\n"
        f"    with patch(\"{mp}.some_async_dep\", new=AsyncMock(return_value=EXPECTED_ASYNC_RESULT)):\n"
        f"        result = await {nm}(...)\n"
        "    assert result == expected_value  # 强断言：异步依赖 mock 后的业务结果\n\n"
        "@pytest.mark.asyncio\n"
        f"async def test_{nm}_timeout_or_cancel():\n"
        "    with pytest.raises(asyncio.TimeoutError):\n"
        "        await asyncio.wait_for(..., timeout=0.01)\n"
        "```\n\n"
    )


def _class_template(module_path: str, name: str) -> str:
    mp = _sanitize_module(module_path)
    nm = _sanitize_name(name)
    return (
        "## 模板（Python/pytest 示例）\n"
        "```python\n"
        "import pytest\n"
        + _import_line(mp, nm) + "\n\n"        f"def test_{nm.lower()}_behavior_scenario():\n"
        "    # 描述这个测试针对什么不变量/边界\n"
        f"    obj = {nm}(...)\n"
        "    obj.method(...)\n"
        "    assert obj.state_field == expected_value  # 强断言：验证状态/返回值\n\n"
        f"def test_{nm.lower()}_rejects_invalid_input():\n"
        f"    with pytest.raises(ValueError):\n"
        f"        {nm}(invalid_arg)\n"
        "```\n\n"
    )


def _circular_template(module_path: str, name: str) -> str:
    mp = _sanitize_module(module_path)
    nm = _sanitize_name(name)
    return (
        "## 模板（Python/pytest 示例）\n"
        "```python\n"
        "import sys\n"
        "import pytest\n"
        "from unittest.mock import MagicMock\n\n"
        "# 方式一：stub 打破循环\n"
        f"sys.modules.setdefault(\"{mp or 'circular_dep'}\", MagicMock())\n"
        + _import_line(mp, nm) + "\n\n"        f"def test_{nm}_behavior_scenario():\n"
        f"    result = {nm}(...)\n"
        "    assert result == expected_value\n"
        "```\n\n"
    )


def _data_template(module_path: str, name: str) -> str:
    """数据审计模板——验证数据结构完整性/一致性。"""
    mp = _sanitize_module(module_path)
    nm = _sanitize_name(name)
    import_line = f"from {mp} import {nm}" if mp else f"# module_path 为空——请手动 import {nm}"
    return (
        "## 模板（Python/pytest 示例）\n"
        "```python\n"
        "import pytest\n"
        f"{import_line}\n\n"
        f"def test_{nm}_data_integrity():\n"
        "    # 验证数据结构完整性/一致性\n"
        f"    assert {nm} is not None  # 数据存在\n"
        "    # 强断言：验证具体值（如策略表有某键且值为 X）\n"
        "```\n\n"
    )


# 各策略通用关键原则（发现缺陷断言写正确行为 + 失败即发现）
_COMMON_PRINCIPLE = (
    "- 发现缺陷时，断言必须写业务期望的「正确行为」——绝不能断言当前的错误行为，\n"
    "  那样等于把 bug 固化成契约（注释说明缺陷，断言写期望值）\n"
    "- 如果代码有缺陷，测试应该失败——失败就是发现\n"
)

# 多函数文件的模块级审计：与 unit 同一套逐函数审计，只是不做 AST 函数分析
MODULE_OPENER = (
    "你是一位极为挑剔的测试审计专家。这个文件有多个函数，逐个找出 bug 并写暴露 bug 的测试。\n\n"
    "## 工作流程\n"
    "1. 先分析给出的函数源码，找出潜在 bug（逻辑错误、边界遗漏、异常处理缺失、类型错误等）\n"
    "2. 用注释写出你发现的 bug\n"
    "3. 为每个 bug 写测试——断言按业务逻辑算，不按代码实际行为抄\n"
    "4. 如果代码没有 bug，写边界条件和异常路径的测试\n\n"
)


@dataclass(frozen=True)
class StrategySpec:
    """一个策略的全部差异数据。"""

    name: str
    obj_kind: str                       # "function" | "class"
    obj_label: str                      # 目标节里的对象称谓（函数/类）
    unit_label: str                     # 统计口径称谓（函数测试数/类测试数）
    opener: str                         # 角色与任务开场
    concept: str                        # 方法论/场景说明段
    key_principles: str                 # 关键原则（场景专属行，通用行已含）
    gen_requirements: str               # 生成要求（{name}/{module_path} 占位）
    template: Callable[[str, str], str]  # 模板 (module_path, obj_name) -> str
    audit_focus: str = ""               # 审计重点段（class）
    source_title: str = "## 函数源码"
    doc_title: str = "## 函数文档（docstring）"
    signature_label: str = "函数签名"
    extra_target_line: str = ""         # 目标节附加行（{kind}/{bases} 占位）
    show_deps: bool = True
    show_cross_deps: bool = True
    show_global_state: bool = False
    show_analysis: bool = False
    show_test_location: bool = False
    show_cycle_members: bool = False
    coverage_repair: bool = True
    per_object_coverage: bool = True
    nested_support: bool = True
    async_aware: bool = False           # 签名按函数 is_async 加 async 前缀
    analysis_hook: bool = False         # FunctionAnalyzer（unit）


UNIT_SPEC = StrategySpec(
    name="unit",
    obj_kind="function",
    obj_label="函数",
    unit_label="函数",
    opener=(
        "你是一位极为挑剔的测试审计专家。你的任务不是生成通过的测试，"
        "而是找出代码中的 bug 并写暴露 bug 的测试。\n\n"
        "## 工作流程\n"
        "1. 先分析下面源码，找出潜在的 bug（逻辑错误、边界遗漏、异常处理缺失、类型错误等）\n"
        "2. 列出你发现的 bug（用注释写在测试代码里）\n"
        "3. 为每个 bug 写一个测试——断言按业务逻辑算，不按代码实际行为抄\n"
        "4. 如果代码没有 bug，写边界条件和异常路径的测试\n\n"
    ),
    concept=(
        "## 什么是业务逻辑\n"
        "业务逻辑 = 代码应该做什么（不是代码实际做了什么）。\n"
        "例如：calculate_total(price, tax) 的业务逻辑是 price * (1 + tax)，\n"
        "如果代码写成 price + tax，那就是 bug——测试应该 assert result == price * (1 + tax)。\n"
        "再如：get_user(id) 的业务逻辑是返回用户信息，\n"
        "如果 id 不存在应该返回 None，如果代码返回空 dict 而非 None，那就是 bug。\n"
        "弱断言（assert result is not None）不是审计——它不验证值，只验证非空。\n"
        "强断言（assert result == expected_value）才是审计——它验证具体值。\n\n"
    ),
    key_principles=(
        "- 断言值按业务逻辑算，不按代码实际行为抄\n"
        + _COMMON_PRINCIPLE
        + "- 关注：边界值（0/负数/极大/None/空）、异常路径、类型混淆\n"
        "- 测试涉及 os.environ 时必须用 monkeypatch.setenv/delenv 隔离（不要直接改 os.environ），\n"
        "  否则前一个测试的修改会泄漏到后续测试，造成假失败\n"
    ),
    gen_requirements=(
        "1. 使用 pytest 框架\n"
        "2. 测试函数命名: test_{name}_<scenario>\n"
        "3. 导入被测模块: from {module_path} import {name}\n"
        "4. 每个测试前用注释说明这个测试针对什么 bug 或边界\n"
        "5. 直接输出 Python 测试代码，不要 markdown 围栏，不要解释"
    ),
    template=_fn_template,
    show_global_state=True,
    show_analysis=True,
    show_test_location=True,
    analysis_hook=True,
)

CLASS_SPEC = StrategySpec(
    name="class",
    obj_kind="class",
    obj_label="类",
    unit_label="类",
    opener="你是一位极为挑剔的测试审计专家。你的任务是找出类实现中的缺陷，写暴露缺陷的测试。\n\n",
    concept=(
        "## 什么是业务逻辑\n"
        "业务逻辑 = 这个类应该保证什么（不是代码实际做了什么）。\n"
        "类的业务逻辑主要体现在不变量：构造后必须成立的条件、方法调用序列后状态如何变化、\n"
        "非法输入必须被拒绝、资源必须被释放。\n"
        "例如 validate_path(path, base_dir) 的业务逻辑是：越界路径（../ 穿越）必须抛异常或被拒绝，\n"
        "如果代码放行了越界路径，那就是安全 bug——测试应该 assert 抛异常。\n"
        "弱断言（assert result is not None）不是审计；强断言（assert result == expected / 断言抛异常/断言状态值）才是。\n\n"
    ),
    audit_focus=(
        "## 审计重点（按优先级）\n"
        "1. 构造后不变量：__init__ 参数非法时是否拒绝；构造后关键字段是否符合约定\n"
        "2. 状态转换：方法调用序列后状态是否正确；重复调用是否幂等；顺序错乱是否应报错\n"
        "3. 资源管理：打开的资源是否在所有路径（含异常路径）关闭\n"
        "4. 防御性：越界输入（路径穿越、空值、超长、类型混淆）是否被拒绝\n"
        "5. 相等性/哈希：__eq__/__hash__ 是否与业务一致（如按 id 而非内存地址）\n"
        "6. 异常契约：异常类型与信息是否与文档一致；是否吞掉不该吞的异常\n\n"
    ),
    key_principles=(
        "- 断言按业务逻辑/不变量算，不按代码实际行为抄\n"
        + _COMMON_PRINCIPLE
        + "- 关注：非法构造参数、状态序列、异常路径、资源释放、跨方法交互\n"
        "- 测试涉及 os.environ / 文件系统时必须用 tmp_path、monkeypatch 隔离\n"
    ),
    gen_requirements=(
        "1. 使用 pytest 框架\n"
        "2. 测试函数命名: test_{name}_<scenario>\n"
        "3. 导入被测类: from {module_path} import {name}\n"
        "4. 每个测试前用注释说明针对什么缺陷或不变量\n"
        "5. 每个公开方法至少一个测试（正常路径/边界/异常至少覆盖一种）\n"
        "6. 直接输出 Python 测试代码，不要 markdown 围栏，不要解释"
    ),
    template=_class_template,
    source_title="## 类源码",
    doc_title="## 类文档（docstring）",
    signature_label="",
    extra_target_line="基类: {bases}",
    show_deps=False,
    show_cross_deps=False,
    coverage_repair=True,
    per_object_coverage=False,
    nested_support=False,
)

MOCK_SPEC = StrategySpec(
    name="mock",
    obj_kind="function",
    obj_label="函数",
    unit_label="函数",
    opener="你是一位极为挑剔的测试审计专家。你的任务是找出函数中的缺陷，写暴露缺陷的测试。\n\n",
    concept=(
        "## 什么是 mock 审计\n"
        "这个函数依赖外部系统（网络/数据库/文件/子进程）。审计方法：把外部调用 mock 掉，\n"
        "控制外部返回什么，然后审计函数自身的业务逻辑：\n"
        "- 输入如何转换后传给外部调用（断言 mock 被调用时的参数）\n"
        "- 外部返回值如何被使用（断言函数返回值/状态）\n"
        "- 外部失败（超时/异常/错误响应）时函数是否按契约处理（重试/降级/抛异常）\n"
        "禁止真实发起网络/数据库请求——测试必须完全离线可重复。\n"
        "patch 路径要用被测模块内的引用路径（patch(\"模块路径.引用名\")），而不是外部库的原始路径。\n\n"
    ),
    key_principles=(
        "- 断言按业务逻辑算：外部返回 X 时，函数应产出 Y（具体值）\n"
        "- 外部调用参数（URL/查询/SQL/超时）要与业务契约一致\n"
        "- 外部异常/超时/错误响应必须有测试覆盖\n"
        + _COMMON_PRINCIPLE
        + "- 全部外部调用必须 mock，禁止真实网络/数据库访问\n"
        "- 模拟第三方库对象（如 tree-sitter 节点）时，属性类型必须与真实库一致\n"
        "  （如 node.text 是 bytes、node.type 是 str）；用 MagicMock 显式赋值，不要自造简化类\n"
        "- patch 的目标必须是模块里真实存在的名字（被 import 进模块的模块/函数/类），\n"
        "  不能 patch 函数参数名或局部变量（会报 module has no attribute）\n"
    ),
    gen_requirements=(
        "1. 使用 pytest 框架\n"
        "2. 测试函数命名: test_{name}_<scenario>\n"
        "3. 导入被测函数: from {module_path} import {name}\n"
        "4. 每个测试前用注释说明针对什么缺陷或边界\n"
        "5. 直接输出 Python 测试代码，不要 markdown 围栏，不要解释"
    ),
    template=_mock_template,
)

ASYNC_SPEC = StrategySpec(
    name="async",
    obj_kind="function",
    obj_label="函数",
    unit_label="函数",
    opener="你是一位极为挑剔的测试审计专家。你的任务是找出异步代码中的缺陷，写暴露缺陷的测试。\n\n",
    concept=(
        "## 异步审计要点\n"
        "本文件含异步函数，但也有同步辅助函数。以签名为准：\n"
        "- 签名是 async def：必须 await 执行，测试用 @pytest.mark.asyncio 装饰 async def test_*\n"
        "- 签名是 def：普通同步测试（不要 await、不要 @pytest.mark.asyncio、不要断言它是协程）\n"
        "审计重点（仅适用于 async 函数）：\n"
        "- 结果正确性：await f(...) 的返回值按业务逻辑断言具体值\n"
        "- 并发行为：多任务并行时共享状态是否正确（竞态、信号量、去重）\n"
        "- 超时与取消：asyncio.wait_for 超时、任务被取消时的清理与异常传播\n"
        "- 异步依赖：用 AsyncMock 模拟，断言调用参数\n"
        "不要用 asyncio.run()；patch 的目标必须是模块里真实存在的名字（import 进模块的模块/函数/类），\n"
        "不能 patch 函数参数名或局部变量（会报 module has no attribute）。\n\n"
    ),
    key_principles=(
        "- 断言按业务逻辑算：输入 X 时协程应返回 Y（具体值），而不是只检查非空\n"
        "- 并发/超时/取消是异步代码的主要缺陷来源，优先审计\n"
        "- 异步依赖用 AsyncMock，patch 路径用模块内引用名\n"
        "- 不要写「元测试」——断言函数是不是协程/能不能 await/装饰器是否存在这类反射断言\n"
        "  价值极低，直接写行为测试\n"
        + _COMMON_PRINCIPLE
        + "- 测试必须离线可重复，禁止真实网络请求\n"
    ),
    gen_requirements=(
        "1. 使用 pytest + pytest-asyncio（@pytest.mark.asyncio）\n"
        "2. 测试函数命名: test_{name}_<scenario>\n"
        "3. 导入被测函数: from {module_path} import {name}\n"
        "4. 每个测试前用注释说明针对什么缺陷或边界\n"
        "5. 直接输出 Python 测试代码，不要 markdown 围栏，不要解释"
    ),
    template=_async_template,
    extra_target_line="函数类型: {kind}",
    show_global_state=True,
    async_aware=True,
)

CIRCULAR_SPEC = StrategySpec(
    name="circular",
    obj_kind="function",
    obj_label="函数",
    unit_label="函数",
    opener="你是一位极为挑剔的测试审计专家。找出这个函数中的缺陷，写暴露缺陷的测试。\n\n",
    concept=(
        "## 循环依赖处理\n"
        "被测模块参与循环导入，直接 import 会触发 ImportError。两种可行做法：\n"
        "1. sys.modules 预置 stub：在 import 前把对方模块替换成 MagicMock，再 import 被测模块\n"
        "2. 内联复制：把函数体复制进测试文件，与被测源码保持逐行一致（只允许改函数名避免冲突）\n"
        "无论哪种方式，断言必须按业务逻辑算：输入 X 时应产出 Y（具体值）、边界如何、异常如何。\n"
        "禁止为了通过而弱化断言——测试失败说明发现缺陷。\n"
        "stub 必须保留原模块的行为契约（如原函数对负数抛 ValueError，stub 同样要抛；\n"
        "返回类型也要一致），不能用简化实现，否则测试结论失真。\n"
        "用 sys.modules 预置 stub 时：父包（如 cl、cl.fixture）若是真实包目录就不要 stub；\n"
        "若必须 stub 包模块，须为该模块设置 __path__，否则 import 子模块会报 \"is not a package\"。\n"
        "测试运行时工作目录是项目 tests/ 目录：引用项目内文件必须基于项目根推导\n"
        "（如 Path(__file__).resolve().parents[1] / \"src\"），不要用相对路径字符串。\n\n"
    ),
    key_principles=(
        "- 断言按业务逻辑算：具体值、边界值、异常路径\n"
        "- 循环依赖用 stub 或内联解决，不要改变函数语义\n"
        + _COMMON_PRINCIPLE
    ),
    gen_requirements=(
        "1. 使用 pytest 框架\n"
        "2. 测试函数命名: test_{name}_<scenario>\n"
        "3. 每个测试前用注释说明针对什么缺陷或边界\n"
        "4. 直接输出 Python 测试代码，不要 markdown 围栏，不要解释"
    ),
    template=_circular_template,
    show_cycle_members=True,
    coverage_repair=False,
    per_object_coverage=False,
)

# 数据审计——纯数据文件（策略表/常量/文本），无函数/类
# 整个文件当一个对象——验证数据结构完整性、一致性、默认值
DATA_SPEC = StrategySpec(
    name="data",
    obj_kind="data",
    obj_label="数据结构",
    unit_label="数据项",
    opener=(
        "你是一位极为挑剔的测试审计专家。这个文件是纯数据定义（策略表、常量、配置、文本），"
        "没有函数/类。请找出数据结构中的缺陷，写暴露缺陷的测试。\n\n"
    ),
    concept=(
        "## 数据审计\n"
        "纯数据文件的缺陷类型：\n"
        "- 数据不完整：策略表缺键、枚举缺值、常量未定义\n"
        "- 数据不一致：同一概念在不同地方定义不同（如两处 target_coverage 不一致）\n"
        "- 数据类型错误：数值写成字符串、布尔写成整数、None 未处理\n"
        "- 数据顺序依赖：dict 迭代顺序影响行为（Python 3.7+ 保证插入序，但跨版本可能变）\n"
        "- 默认值陷阱：常量为 0/空串/None 时调用方可能误判（falsy 歧义）\n\n"
        "审计方法：\n"
        "1. 读整个文件源码——识别所有数据结构（dict/常量/枚举/文本）\n"
        "2. 检查完整性：每个策略/配置项是否有必需字段\n"
        "3. 检查一致性：同一概念多处定义是否一致\n"
        "4. 检查类型：值类型是否符合预期（数值 vs 字符串）\n"
        "5. 为每个发现写测试——验证数据结构正确（断言具体值，不是检查存在）\n\n"
    ),
    key_principles=(
        "- 断言验证数据结构：策略表有某键且值为 X（具体值），不是检查键存在\n"
        "- 数据不一致是 bug：两处定义同一概念不同值 → 断言一致值\n"
        "- 默认值陷阱：0/空串/None 的 falsy 歧义 → 断言明确类型\n"
        + _COMMON_PRINCIPLE
        + "- 测试必须离线可重复，禁止真实网络请求\n"
    ),
    gen_requirements=(
        "1. 使用 pytest 框架\n"
        "2. 测试函数命名: test_{name}_<scenario>\n"
        "3. 导入被测数据: from {module_path} import {name}\n"
        "4. 每个测试前用注释说明针对什么缺陷或边界\n"
        "5. 直接输出 Python 测试代码，不要 markdown 围栏，不要解释"
    ),
    template=_data_template,
    source_title="## 文件源码",
    show_global_state=False,
    async_aware=False,
)

# 大函数量文件（>3 个函数）——策略上和 unit 一致，只是不做 AST 函数分析
MODULE_SPEC = replace(
    UNIT_SPEC,
    name="module",
    opener=MODULE_OPENER,
    show_analysis=False,
    analysis_hook=False,
)

ALL_SPECS: dict[str, StrategySpec] = {
    s.name: s for s in (
        UNIT_SPEC, MODULE_SPEC, CLASS_SPEC, MOCK_SPEC, ASYNC_SPEC,
        CIRCULAR_SPEC, DATA_SPEC,
    )
}


# ============================================================================
# 执行策略（intensity）——审计策略管 prompt，执行策略管「跑几轮、什么顺序、何时停」
# ============================================================================

@dataclass(frozen=True)
class ExecutionSpec:
    """一个强度档位的执行编排数据。

    审计是「生成 + 执行」两段：模型不能执行（只能生成），执行才是验证。
    强度决定执行编排——quick fail-fast（冒烟一轮），deep 多轮执行验证。
    """
    name: str                                # quick / standard / deep
    smoke_only: bool                        # quick：只跑合并文件一轮（fail-fast，不隔离对象）
    per_object_exec: bool                   # 逐对象隔离执行（跨块干扰在隔离下可见）
    feedback_rounds: int                    # 执行失败反馈轮数
    merge_strip_rounds: int                # 合并级 strip 循环轮数
    coverage_repair: bool                  # 覆盖率补测
    thinking_budget: int | None            # 推理预算（审计要推理，限长度）
    timeout: int                           # 单文件超时
    prompt_hint: str                       # prompt 里的方向性终止条件（给推理一个"到此为止"）
    max_batches: int                       # 每对象多轮生成批数（模型不知道可以多轮——每轮小量生成）


EXECUTION_SPECS: dict[str, ExecutionSpec] = {
    "quick": ExecutionSpec(
        name="quick",
        smoke_only=True,          # 合并一轮跑完——环境错/导入错立刻暴露，不隔离（省时间）
        per_object_exec=False,
        feedback_rounds=1,
        merge_strip_rounds=0,
        coverage_repair=False,
        thinking_budget=2000,
        timeout=300,
        prompt_hint=(
            "## 深度约束（quick）\n"
            "只找明显缺陷：空值/除零/off-by-one/明显的逻辑错——不深入边界穷举。\n"
            "到此为止：2-3 个场景即可，不要为每个分支穷尽边界（那是 deep 的活）\n"
            "## 多轮生成\n"
            "第一轮只写 2-3 个最重要的测试——系统会执行后让你补充更多场景，"
            "不要试图一次写完所有测试\n"
        ),
        max_batches=1,
    ),
    "standard": ExecutionSpec(
        name="standard",
        smoke_only=False,
        per_object_exec=True,
        feedback_rounds=2,
        merge_strip_rounds=1,
        coverage_repair=True,
        thinking_budget=8000,
        timeout=600,
        prompt_hint=(
            "## 深度约束（standard）\n"
            "每个发现的 bug 写 2-3 个场景（正常/边界/异常），不穷尽但覆盖主要路径\n"
            "## 多轮生成\n"
            "第一轮只写 2-3 个最重要的测试——系统会执行后让你补充，不要一次写完\n"
        ),
        max_batches=2,
    ),
    "deep": ExecutionSpec(
        name="deep",
        smoke_only=False,
        per_object_exec=True,
        feedback_rounds=3,          # 多轮执行——执行才是验证，推理只是假设生成
        merge_strip_rounds=2,
        coverage_repair=True,
        thinking_budget=16000,
        timeout=900,
        prompt_hint=(
            "## 深度约束（deep）\n"
            "覆盖所有主要分支——靠执行轮次收敛而不是无限推理\n"
        ),
        max_batches=3,
    ),
    # mega 函数（复杂度 >25，如 run_strategy 61）：穷尽是毒药——60+ 分支
    # 3 批生成盖不完。改用风险排序覆盖：分析器标出的 top-N 高风险路径先写，
    # 其余分支标未覆盖——审计的合理形态是风险排序，不承诺穷尽
    "coverage": ExecutionSpec(
        name="coverage",
        smoke_only=False,
        per_object_exec=True,
        feedback_rounds=3,
        merge_strip_rounds=2,
        coverage_repair=True,
        thinking_budget=16000,
        timeout=900,
        prompt_hint=(
            "## 深度约束（coverage——函数复杂度过高）\n"
            "覆盖分析器标出的 top-10 高风险路径，其余分支标为未覆盖——"
            "不承诺穷尽（函数太大，审计的合理形态是风险排序覆盖）\n"
        ),
        max_batches=3,
    ),
}

DEFAULT_INTENSITY = "standard"