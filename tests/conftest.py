"""TrinityCode 测试共享夹具。

本模块为 pytest 测试套件提供：
1. sys.path 注入
2. 临时数据库 fixture
3. pytest marker 注册
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

# ============================================================================
# 1. sys.path 注入
# ============================================================================

_PROJECT_ROOT = Path(__file__).parent.parent
_SRC_PATH = _PROJECT_ROOT / "src"

if str(_SRC_PATH) not in sys.path:
    sys.path.insert(0, str(_SRC_PATH))

# ============================================================================
# 2. pytest marker 注册
# ============================================================================


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line("markers", "llm: 标记需要真实 LLM API 调用的测试（默认跳过）")
    config.addinivalue_line("markers", "slow: 标记耗时较长的测试")
    config.addinivalue_line("markers", "integration: 标记集成测试")


def pytest_collection_modifyitems(
    config: pytest.Config, items: list[pytest.Item]
) -> None:
    llm_keys = [
        os.getenv("GLM5_API_KEY"),
        os.getenv("DEEPSEEK_API_KEY"),
        os.getenv("DASHSCOPE_API_KEY"),
    ]
    has_any_key = any(k for k in llm_keys)
    skip_llm = pytest.mark.skipif(
        not has_any_key,
        reason="未设置任何 LLM API_KEY 环境变量",
    )
    for item in items:
        if "llm" in item.keywords:
            item.add_marker(skip_llm)


# ============================================================================
# 3. 临时数据库 fixture
# ============================================================================


@pytest.fixture()
def tmp_db(tmp_path: Path) -> Path:
    return tmp_path / "test_trinity.db"


@pytest.fixture()
def tmp_project(tmp_path: Path) -> Path:
    (tmp_path / "src").mkdir(exist_ok=True)
    (tmp_path / "tests").mkdir(exist_ok=True)
    return tmp_path


@pytest.fixture()
def production_db_path() -> Path:
    return _PROJECT_ROOT / ".trinitycode" / "trinity.db"


@pytest.fixture()
def production_engine(production_db_path: Path):
    from trinitycode.core.trinity.workflow import TrinityEngine

    if not production_db_path.exists():
        pytest.skip(f"生产数据库不存在: {production_db_path}")

    eng = TrinityEngine(db_path=str(production_db_path), auto_inspect=False)
    eng.connect()
    yield eng
    eng.close()
