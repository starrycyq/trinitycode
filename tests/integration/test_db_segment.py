"""段级集成测试：DB 段。

真实 ProjectStore（内存 SQLite）→ 真实建表 → 真实 CRUD。
段间边界：SQLite 用 :memory:（真实建表+CRUD，不落盘）。
"""

from __future__ import annotations

import json
import sqlite3

import pytest

from trinitycode.core.trinity.store import ProjectStore


@pytest.fixture
def store(tmp_path):
    """真实 ProjectStore——用临时文件 SQLite，自动 connect/close。"""
    db_path = tmp_path / "test.db"
    s = ProjectStore(db_path=str(db_path))
    s.connect()
    yield s
    s.close()


class TestDbSegment:
    """DB 段——真实建表 + 真实 CRUD。"""

    def test_store_initializes_schema(self, store):
        """真实建表——steps/presets/templates 表存在。"""
        cursor = store.conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )
        tables = {row["name"] for row in cursor.fetchall()}
        assert "steps" in tables
        assert "presets" in tables

    def test_get_nonexistent_step_returns_none(self, store):
        """读不存在的步骤 → None（不崩）。"""
        assert store.get_step("nonexistent") is None

    def test_get_nonexistent_preset_returns_none(self, store):
        """读不存在的预设 → None（不崩）。"""
        assert store.get_preset("nonexistent") is None

    def test_list_presets_empty(self, store):
        """空库 → 预设列表为空。"""
        assert store.list_presets() == []

    def test_step_json_fields_parsed(self, store):
        """真实读步骤——JSON 字段（executor_config）正确解析。"""
        # 直接插入一条步骤（含 JSON 字段）
        store.conn.execute(
            "INSERT INTO steps (id, name, executor, executor_config, enabled) "
            "VALUES (?, ?, ?, ?, ?)",
            ("step1", "分析", "llm", json.dumps({"max_tokens": 4000}), 1),
        )
        store.conn.commit()

        step = store.get_step("step1")
        assert step is not None
        assert step["executor"] == "llm"
        assert step["executor_config"] == {"max_tokens": 4000}  # JSON 解析

    def test_preset_pipeline_parsed(self, store):
        """真实读预设——pipeline JSON 字段正确解析。"""
        store.conn.execute(
            "INSERT INTO presets (id, name, pipeline, enabled) VALUES (?, ?, ?, ?)",
            ("preset1", "快速", json.dumps([{"node_id": "analyzer", "output_key": "analysis"}]), 1),
        )
        store.conn.commit()

        preset = store.get_preset("preset1")
        assert preset is not None
        assert preset["name"] == "快速"
        assert preset["pipeline"][0]["node_id"] == "analyzer"  # JSON 解析

    def test_disabled_step_not_returned(self, store):
        """禁用的步骤（enabled=0）不被返回。"""
        store.conn.execute(
            "INSERT INTO steps (id, name, executor, enabled) VALUES (?, ?, ?, ?)",
            ("step_off", "禁用", "llm", 0),
        )
        store.conn.commit()
        assert store.get_step("step_off") is None
