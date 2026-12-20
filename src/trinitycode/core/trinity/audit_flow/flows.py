"""策略流程兼容出口——旧函数名保持不变，内部全部走映射表 + 引擎。

run_unit_flow(info, llm_adapter, max_tokens) 等签名与迁移前一致。
"""

from __future__ import annotations

from trinitycode.core.trinity.audit_flow.engine import run_strategy
from trinitycode.core.trinity.audit_flow.spec import (
    ASYNC_SPEC,
    CIRCULAR_SPEC,
    CLASS_SPEC,
    MOCK_SPEC,
    MODULE_SPEC,
    UNIT_SPEC,
)
from trinitycode.core.trinity.test_dispatcher import FileInfo, TestReport


async def run_unit_flow(info: FileInfo, llm_adapter, max_tokens: int = 4000) -> TestReport:
    """Python 单元测试（unit 策略）。"""
    return await run_strategy(info, llm_adapter, UNIT_SPEC, max_tokens=max_tokens)


async def run_module_flow(info: FileInfo, llm_adapter, max_tokens: int = 4000) -> TestReport:
    """多函数文件审计（module 策略，逐函数走 unit 提示词）。"""
    return await run_strategy(info, llm_adapter, MODULE_SPEC, max_tokens=max_tokens)


async def run_class_flow(info: FileInfo, llm_adapter, max_tokens: int = 4000) -> TestReport:
    """类审计（class 策略）。"""
    return await run_strategy(info, llm_adapter, CLASS_SPEC, max_tokens=max_tokens)


async def run_mock_flow(info: FileInfo, llm_adapter, max_tokens: int = 4000) -> TestReport:
    """外部依赖隔离审计（mock 策略）。"""
    return await run_strategy(info, llm_adapter, MOCK_SPEC, max_tokens=max_tokens)


async def run_async_flow(info: FileInfo, llm_adapter, max_tokens: int = 4000) -> TestReport:
    """异步代码审计（async 策略）。"""
    return await run_strategy(info, llm_adapter, ASYNC_SPEC, max_tokens=max_tokens)


async def run_circular_flow(
    info: FileInfo,
    llm_adapter,
    max_tokens: int = 4000,
    cycle_members: list[str] | None = None,
) -> TestReport:
    """循环导入审计（circular 策略）。"""
    return await run_strategy(
        info, llm_adapter, CIRCULAR_SPEC, max_tokens=max_tokens, cycle_members=cycle_members,
    )