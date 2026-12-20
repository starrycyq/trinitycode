"""迁移脚本：把旧 nodes+atoms+templates 三元闭包数据迁移到新 steps 表（自包含格式）。

用法：python scripts/migrate_to_steps.py
"""
import sqlite3
import json
import os
import sys

DB_PATH = os.path.join(".trinitycode", "trinity.db")
SCHEMA_PATH = os.path.join("config", "trinity_schema.sql")


def migrate():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row

    # 1. 应用新 schema（创建 steps 表）
    with open(SCHEMA_PATH, "r", encoding="utf-8") as f:
        conn.executescript(f.read())
    conn.commit()
    print("[1] 新 schema 已应用（steps 表已创建）")

    # 2. 读取旧节点
    nodes = conn.execute("SELECT * FROM nodes WHERE enabled = 1").fetchall()
    print(f"[2] 读取 {len(nodes)} 个旧节点")

    migrated = 0
    for node in nodes:
        # --- prompt: 收集 intention_atoms 的模板内容 ---
        prompt_template = ""
        intention_atoms = json.loads(node["intention_atoms"] or "[]")
        for atom_id in intention_atoms:
            # 先从 atoms 表的 template 字段读
            atom = conn.execute("SELECT * FROM atoms WHERE id = ?", (atom_id,)).fetchone()
            template_content = ""
            if atom and atom["template"]:
                template_content = atom["template"]
            # atoms 表 template 字段为空时，从 templates 表读
            if not template_content:
                tpl = conn.execute("SELECT * FROM templates WHERE id = ?", (atom_id,)).fetchone()
                if tpl and tpl["content"]:
                    template_content = tpl["content"]
            if template_content:
                prompt_template += template_content + "\n\n"
        prompt_template = prompt_template.strip()

        # --- executor: 从 execution_atom 或 config 推断 ---
        executor = "llm"
        executor_config = {}
        execution_atom_id = node["execution_atom"]
        config = json.loads(node["config"] or "{}") if node["config"] else {}

        if execution_atom_id:
            atom = conn.execute("SELECT * FROM atoms WHERE id = ?", (execution_atom_id,)).fetchone()
            if atom:
                if atom["type"] == "processor":
                    executor = "processor"
                    llm_config = json.loads(atom["llm_config"] or "{}") if atom["llm_config"] else {}
                    executor_config = {
                        "executor_name": llm_config.get("executor_name"),
                        "exec_params": llm_config.get("exec_params", {}),
                    }
                elif atom["type"] == "llm":
                    executor = "llm"
                    executor_config = json.loads(atom["llm_config"] or "{}") if atom["llm_config"] else {}
        else:
            # 从 config 推断 processor
            if config.get("type") == "processor":
                executor = "processor"
                executor_config = {
                    "executor_name": config.get("processor"),
                    "exec_params": {},
                }

        # --- validator: 收集 material_atoms 的规则 ---
        validator_rules = {}
        material_atoms = json.loads(node["material_atoms"] or "[]")
        for atom_id in material_atoms:
            atom = conn.execute("SELECT * FROM atoms WHERE id = ?", (atom_id,)).fetchone()
            if atom and atom["rules"]:
                try:
                    rules = json.loads(atom["rules"])
                    validator_rules.update(rules)
                except:
                    pass

        # --- 插入 steps 表 ---
        conn.execute(
            """INSERT OR REPLACE INTO steps
               (id, name, description, prompt_template, executor, executor_config,
                validator_rules, max_repair_rounds, timeout, config, version, enabled)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                node["id"],
                node["name"],
                node["description"] or "",
                prompt_template,
                executor,
                json.dumps(executor_config, ensure_ascii=False),
                json.dumps(validator_rules, ensure_ascii=False),
                node["max_repair_rounds"] or 2,
                node["timeout"] or 300.0,
                json.dumps(config, ensure_ascii=False),
                node["version"] or "1.0.0",
                1,
            ),
        )
        migrated += 1

    conn.commit()
    print(f"[3] 已迁移 {migrated} 个节点到 steps 表")

    # 3. 迁移预设（node → step 字段名）
    presets = conn.execute("SELECT * FROM presets WHERE enabled = 1").fetchall()
    preset_count = 0
    for preset in presets:
        pipeline = json.loads(preset["pipeline"] or "[]")
        new_pipeline = []
        for step in pipeline:
            new_step = dict(step)
            if "node" in new_step:
                new_step["step"] = new_step.pop("node")
            new_pipeline.append(new_step)
        conn.execute(
            "UPDATE presets SET pipeline = ? WHERE id = ?",
            (json.dumps(new_pipeline, ensure_ascii=False), preset["id"]),
        )
        preset_count += 1
    conn.commit()
    print(f"[4] 已迁移 {preset_count} 个预设（node → step）")

    # 验证
    steps = conn.execute("SELECT COUNT(*) FROM steps WHERE enabled = 1").fetchone()[0]
    llm_steps = conn.execute(
        "SELECT COUNT(*) FROM steps WHERE executor = 'llm' AND enabled = 1"
    ).fetchone()[0]
    proc_steps = conn.execute(
        "SELECT COUNT(*) FROM steps WHERE executor = 'processor' AND enabled = 1"
    ).fetchone()[0]
    print(f"\n=== 迁移完成 ===")
    print(f"steps 总数: {steps}")
    print(f"  LLM steps: {llm_steps}")
    print(f"  Processor steps: {proc_steps}")

    conn.close()


if __name__ == "__main__":
    migrate()
