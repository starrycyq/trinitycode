"""校验修复与工程存储的单元测试（真实断言，不打印）。

覆盖：ValidatorRepairer 的 JSON 校验/提取、Python 语法校验；ProjectStore 的库连接与读取。
"""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))


def test_validator_accepts_valid_json():
    from trinitycode.core.trinity.workflow import ValidatorRepairer

    repairer = ValidatorRepairer()
    is_valid, error, normalized = repairer._validate_json('{"answer": 42}')
    assert is_valid is True
    assert error is None
    assert json.loads(normalized) == {"answer": 42}


def test_validator_rejects_invalid_json():
    from trinitycode.core.trinity.workflow import ValidatorRepairer

    repairer = ValidatorRepairer()
    is_valid, error, _ = repairer._validate_json("这不是JSON格式")
    assert is_valid is False
    assert error


def test_validator_extracts_json_from_text():
    from trinitycode.core.trinity.workflow import ValidatorRepairer

    repairer = ValidatorRepairer()
    extracted = repairer._extract_json('前文\n{"answer": "提取的JSON"}\n后文')
    assert json.loads(extracted) == {"answer": "提取的JSON"}


def test_validator_python_syntax_requires_test_functions():
    """校验器要求输出里有 test_* 函数——只有函数体没有测试就不算合格产物。"""
    from trinitycode.core.trinity.workflow import ValidatorRepairer

    repairer = ValidatorRepairer()

    ok, error, _ = repairer._validate_python_syntax(
        {},
        "import pytest\n\n"
        "def test_add():\n    assert 1 + 1 == 2\n",
    )
    assert ok is True
    assert error is None

    empty, empty_error, _ = repairer._validate_python_syntax({}, "def add(a, b): return a + b")
    assert empty is False
    assert "无测试函数" in empty_error


def test_validator_python_syntax_rejects_syntax_error():
    from trinitycode.core.trinity.workflow import ValidatorRepairer

    repairer = ValidatorRepairer()
    ok, error, _ = repairer._validate_python_syntax(
        {},
        "```python\n"
        "import pytest\n\n"
        "def test_add(:\n    assert 1 + 1 == 2\n"
        "```\n",
    )
    assert ok is False
    assert "语法错误" in error


def test_project_store_connects_to_production_db(production_db_path: Path):
    """生产库能连上、schema 表可查——存储层接线坏了这里会直接报错。"""
    from trinitycode.core.trinity.store import ProjectStore

    if not production_db_path.exists():
        pytest.skip(f"生产数据库不存在: {production_db_path}")

    store = ProjectStore(db_path=str(production_db_path), auto_inspect=False)
    store.connect()
    try:
        tables = {
            row["name"]
            for row in store.conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        assert {"templates", "steps", "presets"} <= tables, f"缺表: {tables}"

        nodes = store.list_nodes()
        presets = store.list_presets()
        assert isinstance(nodes, list)
        assert isinstance(presets, list)
        if nodes:
            spec = store.get_node_spec(nodes[0])
            assert spec is not None
            assert spec["id"] == nodes[0]
    finally:
        store.close()
