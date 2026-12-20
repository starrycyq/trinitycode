"""TrinityCode 审计驱动测试生成——映射表架构。

架构：策略差异全部在 spec.py（映射表），语言差异在 langs.py，
基础单元在 units/，唯一编排器在 engine.py，调度判断在 dispatch.py。
本包对外暴露 flows.py 的兼容出口与 dispatch.audit_one。
"""

from trinitycode.core.trinity.audit_flow.dispatch import audit_one, choose_strategy
from trinitycode.core.trinity.audit_flow.flows import (
    run_async_flow,
    run_circular_flow,
    run_class_flow,
    run_mock_flow,
    run_module_flow,
    run_unit_flow,
)
from trinitycode.core.trinity.audit_flow.spec import ALL_SPECS
from trinitycode.core.trinity.audit_flow.langs import LANG_PROFILES

__all__ = [
    "audit_one",
    "choose_strategy",
    "run_unit_flow",
    "run_module_flow",
    "run_class_flow",
    "run_mock_flow",
    "run_async_flow",
    "run_circular_flow",
    "ALL_SPECS",
    "LANG_PROFILES",
]
