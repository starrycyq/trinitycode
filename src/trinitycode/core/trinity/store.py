"""工程存储层——数据库 schema 与模板/步骤/预设/原子的读取。

测试生成编排已迁到 audit_flow；本文件只保留「工程配置存在哪、怎么读」，
供 CLI（inspect / nodes / node / preset）与工作流执行共用。
"""

from __future__ import annotations

import json
import re
import sqlite3
import time
from pathlib import Path
from typing import Any


# ============================================================================
# 提示词构造原子（模板渲染，DB 读取）
# ============================================================================

class PromptConstructor:
    """提示词构造原子 - 统一的提示词构建器。
    
    功能：
    1. 模板渲染 - 支持变量、条件、循环
    2. 多模板组合 - 系统角色 + 任务模板 + 上下文
    3. 上下文注入 - 历史对话、前序节点输出
    4. 动态构建 - 根据配置动态组装
    """
    
    def __init__(self, db_conn: sqlite3.Connection | None = None):
        self.conn = db_conn
        self._context_history: list[dict] = []  # 上下文历史
        
        # 变量别名映射：统一处理常见变量名
        # key: 规范名称, value: 可接受的别名列表
        self._var_aliases = {
            'code': ['source_code', 'source', 'file_content', 'content'],
            'source_code': ['code', 'source', 'file_content', 'content'],
            'source': ['source_code', 'code', 'file_content', 'content'],
            'file_path': ['filepath', 'path', 'file'],
            'function_name': ['func_name', 'function', 'func'],
            'language': ['lang', 'programming_language'],
            'coverage_data': ['coverage', 'coverage_info'],
        }
        
        # 反向映射：别名 -> 规范名称
        self._alias_to_canonical = {}
        for canonical, aliases in self._var_aliases.items():
            for alias in aliases:
                self._alias_to_canonical[alias] = canonical
    
    def set_connection(self, conn: sqlite3.Connection):
        """设置数据库连接。"""
        self.conn = conn
    
    def extract_template_variables(self, template: str) -> dict[str, list[str]]:
        """从模板中提取所有变量。
        
        返回:
            {
                "simple": ["var1", "var2"],      # 简单变量 {{var}}
                "conditional": ["var3"],          # 条件变量 {{#if var}}
                "loop": ["var4"],                 # 循环变量 {{#each var}}
            }
        """
        result = {
            "simple": [],
            "conditional": [],
            "loop": [],
        }
        
        # 简单变量 {{var}}
        simple_vars = re.findall(r'\{\{(\w+)\}\}', template)
        # 过滤掉保留字
        reserved = {'this', 'else', 'if', 'each', 'end'}
        result["simple"] = list(set(v for v in simple_vars if v not in reserved))
        
        # 条件变量 {{#if var}}
        cond_vars = re.findall(r'\{\{#if\s+(\w+)\}\}', template)
        result["conditional"] = list(set(cond_vars))
        
        # 循环变量 {{#each var}}
        loop_vars = re.findall(r'\{\{#each\s+(\w+)\}\}', template)
        result["loop"] = list(set(loop_vars))
        
        return result
    
    def validate_input(
        self, 
        template: str, 
        variables: dict[str, Any]
    ) -> tuple[bool, list[str], dict[str, Any]]:
        """验证输入变量是否满足模板要求。
        
        返回:
            (是否有效, 缺失变量列表, 规范化后的变量字典)
        """
        extracted = self.extract_template_variables(template)
        required_vars = set(extracted["simple"] + extracted["loop"])
        
        # 规范化变量
        normalized = self._normalize_variables(template, variables)
        
        # 检查缺失变量
        missing = []
        for var in required_vars:
            # 检查变量是否有值（不是 None 且不是空字符串）
            if var not in normalized or normalized[var] is None or normalized[var] == "":
                # 检查是否有别名提供
                has_alias = False
                if var in self._var_aliases:
                    for alias in self._var_aliases[var]:
                        if alias in variables and variables[alias]:
                            has_alias = True
                            break
                if not has_alias:
                    missing.append(var)
        
        return len(missing) == 0, missing, normalized
    
    def _normalize_variables(self, template: str, variables: dict[str, Any]) -> dict[str, Any]:
        """规范化变量，处理别名映射。
        
        如果模板需要 {{code}} 但只提供了 source_code，自动映射。
        """
        # 提取模板需要的变量
        needed_vars = set(re.findall(r'\{\{(\w+)\}\}', template))
        
        result = dict(variables)
        
        for var in needed_vars:
            if var not in result and var in self._var_aliases:
                # 尝试别名
                for alias in self._var_aliases[var]:
                    if alias in variables:
                        result[var] = variables[alias]
                        break
        
        return result
    
    def render(self, template: str, variables: dict[str, Any]) -> str:
        """渲染单个模板。"""
        # 规范化变量
        variables = self._normalize_variables(template, variables)
        
        result = template
        
        # 处理条件块 {{#if var}}...{{/if}}
        pattern_if = r'\{\{#if\s+(\w+)\}\}(.*?)\{\{/if\}\}'
        def replace_if(match):
            var_name = match.group(1)
            content = match.group(2)
            if var_name in variables and variables[var_name]:
                return content
            return ""
        result = re.sub(pattern_if, replace_if, result, flags=re.DOTALL)
        
        # 处理循环 {{#each var}}...{{/each}}
        pattern_each = r'\{\{#each\s+(\w+)\}\}(.*?)\{\{/each\}\}'
        def replace_each(match):
            var_name = match.group(1)
            content = match.group(2)
            if var_name in variables:
                value = variables[var_name]
                # 序列（list/tuple）逐项；标量按单项渲染（内容不丢失）
                if isinstance(value, (list, tuple)):
                    items = value
                elif isinstance(value, (str, int, float, bool)):
                    items = [value]
                else:
                    return ""
                rendered = []
                for item in items:
                    item_content = content.replace("{{this}}", str(item))
                    rendered.append(item_content)
                return "\n".join(rendered)
            return ""
        result = re.sub(pattern_each, replace_each, result, flags=re.DOTALL)
        
        # 处理简单变量 {{var}}（名字 strip——兼容 "{{ name }}" 带空格写法）
        pattern_var = r'\{\{(\s*\w+\s*)\}\}'
        def replace_var(match):
            var_name = match.group(1).strip()
            if var_name in variables:
                value = variables[var_name]
                if value is None:
                    return ""  # None 渲染为空串，不注入字面量 "None"
                if isinstance(value, (dict, list, tuple)):
                    return json.dumps(value, ensure_ascii=False, indent=2)
                return str(value)
            return match.group(0)
        result = re.sub(pattern_var, replace_var, result)
        
        return result
    
    def get_template(self, template_id: str) -> str | None:
        """从数据库获取模板内容。"""
        if not self.conn:
            return None
        cursor = self.conn.execute(
            "SELECT content FROM templates WHERE id = ? AND enabled = 1",
            (template_id,)
        )
        row = cursor.fetchone()
        return row[0] if row else None
    
    def get_system_role(self, role_id: str) -> str | None:
        """获取系统角色模板。"""
        return self.get_template(role_id)
    
    def construct(
        self,
        template_ids: list[str],
        variables: dict[str, Any],
        options: dict[str, Any] | None = None
    ) -> str:
        """构建完整提示词。
        
        Args:
            template_ids: 模板ID列表
            variables: 变量字典
            options: 可选配置
                - system_role: 系统角色模板ID
                - context: 额外上下文
                - history: 是否包含历史
                - separator: 模板分隔符
        
        Returns:
            构建好的提示词
        """
        options = options or {}
        parts = []
        
        # 1. 系统角色（可选）
        system_role_id = options.get("system_role")
        if system_role_id:
            role_template = self.get_system_role(system_role_id)
            if role_template:
                parts.append(self.render(role_template, variables))
        
        # 2. 主要模板
        for template_id in template_ids:
            template = self.get_template(template_id)
            if template:
                parts.append(self.render(template, variables))
        
        # 3. 额外上下文（可选）
        context = options.get("context")
        if context:
            parts.append(f"\n## 上下文\n{context}")
        
        # 4. 历史记录（可选）
        if options.get("history") and self._context_history:
            history_text = self._format_history()
            parts.append(f"\n## 历史\n{history_text}")
        
        # 组合
        separator = options.get("separator", "\n\n")
        return separator.join(parts)
    
    def add_context(self, role: str, content: str, metadata: dict | None = None):
        """添加上下文到历史。"""
        self._context_history.append({
            "role": role,
            "content": content,
            "metadata": metadata or {},
            "timestamp": time.time()
        })

    def clear_history(self):
        """清空上下文历史。"""
        self._context_history = []

    def _format_history(self, max_items: int = 5) -> str:
        """把上下文历史格式化为文本（取最近 max_items 条）。"""
        items = self._context_history[-max_items:]
        return "\n".join(
            f"[{item.get('role', 'user')}] {item.get('content', '')}" for item in items
        )


# 兼容性别名
TemplateRenderer = PromptConstructor


# ============================================================================
# 工程存储层：DB 连接 + 模板/步骤/预设/原子的读取
# ============================================================================


class ProjectStore:
    """工程配置存储层：一个 sqlite 库 + 模板/步骤/预设/原子的读取接口。

    只做存储与读取，不调用 LLM、不做校验修复（那些在 workflow.py）。
    """

    def __init__(
        self,
        db_path: str = ".trinitycode/trinity.db",
        auto_inspect: bool = True,
    ):
        self.db_path = Path(db_path)
        self.conn: sqlite3.Connection | None = None
        self.prompt_constructor = PromptConstructor()
        # auto_inspect 参数保留以兼容旧调用方（cli inspect / conftest）；
        # 检修器（inspector）模块已随旧引擎移除，存储层不再做启动自检。
        self.auto_inspect = auto_inspect

    def __enter__(self) -> "ProjectStore":
        """上下文管理器入口。"""
        self.connect()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        """上下文管理器退出。"""
        self.close()

    async def __aenter__(self) -> "ProjectStore":
        """异步上下文管理器入口。"""
        self.connect()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        """异步上下文管理器退出。"""
        self.close()

    def connect(self):
        """连接数据库。"""
        if self.conn is None:
            self.conn = sqlite3.connect(str(self.db_path))
            self.conn.row_factory = sqlite3.Row
            # 首次连接确保 schema 存在（幂等）：避免空库/旧库缺表导致
            # "no such table: nodes" 这类运行期错误（此前依赖手工跑 migrate_nodes.py）。
            self._ensure_schema()
            # 同步更新提示词构造器的数据库连接
            self.prompt_constructor.set_connection(self.conn)

    def _ensure_schema(self):
        """应用 config/trinity_schema.sql（幂等）；表已存在则跳过。"""
        cur = self.conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='nodes'"
        )
        if cur.fetchone() is not None:
            return
        # 与 migrate_nodes.py 一致的定位方式：从包路径回溯到项目根 config/
        schema_path = (
            Path(__file__).resolve().parent.parent.parent.parent.parent
            / "config" / "trinity_schema.sql"
        )
        if not schema_path.exists():
            raise FileNotFoundError(f"Schema 文件不存在: {schema_path}")
        self.conn.executescript(schema_path.read_text(encoding="utf-8"))
        self.conn.commit()
    
    def close(self):
        """关闭连接。"""
        if self.conn:
            self.conn.close()
            self.conn = None

    # 兼容性属性
    @property
    def renderer(self):
        """兼容旧代码的别名。"""
        return self.prompt_constructor
    
    # ========================================================================
    # 数据库查询
    # ========================================================================
    
    def get_template(self, template_id: str) -> dict | None:
        """获取模板。"""
        self.connect()
        cursor = self.conn.execute(
            "SELECT * FROM templates WHERE id = ? AND enabled = 1",
            (template_id,)
        )
        row = cursor.fetchone()
        if row:
            return dict(row)
        return None
    
    def get_step(self, step_id: str) -> dict | None:
        """获取 step（自包含的工作单元）。"""
        self.connect()
        cursor = self.conn.execute(
            "SELECT * FROM steps WHERE id = ? AND enabled = 1",
            (step_id,)
        )
        row = cursor.fetchone()
        if row:
            result = dict(row)
            result["executor_config"] = json.loads(result["executor_config"] or "{}")
            result["validator_rules"] = json.loads(result["validator_rules"] or "{}")
            result["config"] = json.loads(result["config"] or "{}")
            return result
        return None
    
    def get_node(self, step_id: str) -> dict | None:
        """向后兼容别名。"""
        return self.get_step(step_id)
    
    def get_preset(self, preset_id: str) -> dict | None:
        """获取预设。"""
        self.connect()
        cursor = self.conn.execute(
            "SELECT * FROM presets WHERE id = ? AND enabled = 1",
            (preset_id,)
        )
        row = cursor.fetchone()
        if row:
            result = dict(row)
            result["pipeline"] = json.loads(result["pipeline"] or "[]")
            return result
        return None
    
    def get_atom(self, atom_id: str) -> dict | None:
        """获取原子配置。"""
        self.connect()
        cursor = self.conn.execute(
            "SELECT * FROM atoms WHERE id = ? AND enabled = 1",
            (atom_id,)
        )
        row = cursor.fetchone()
        if row:
            result = dict(row)
            if result.get("llm_config"):
                result["llm_config"] = json.loads(result["llm_config"])
            if result.get("rules"):
                result["rules"] = json.loads(result["rules"])
            return result
        return None
    # ========================================================================
    # 列表查询
    # ========================================================================
    
    def list_templates(self) -> list[str]:
        """列出所有模板ID。"""
        self.connect()
        cursor = self.conn.execute(
            "SELECT id FROM templates WHERE enabled = 1"
        )
        return [row[0] for row in cursor.fetchall()]
    
    def list_nodes(self) -> list[str]:
        """列出所有 step ID。"""
        self.connect()
        cursor = self.conn.execute(
            "SELECT id FROM steps WHERE enabled = 1"
        )
        return [row[0] for row in cursor.fetchall()]
    
    def list_presets(self) -> list[str]:
        """列出所有预设ID。"""
        self.connect()
        cursor = self.conn.execute(
            "SELECT id FROM presets WHERE enabled = 1"
        )
        return [row[0] for row in cursor.fetchall()]
    
    # ========================================================================
    # 规格查询（供检修和调试使用）
    # ========================================================================
    
    def get_node_spec(self, node_id: str) -> dict | None:
        """获取节点规格（包括所需输入和输出）。
        
        返回:
            {
                "id": "node_xxx",
                "name": "节点名称",
                "description": "描述",
                "required_inputs": ["source_code", "function_name"],
                "optional_inputs": ["options"],
                "output_description": "输出说明",
                "intention_atoms": [...],
                "execution_atom": "llm_xxx",
                "material_atoms": [...],
            }
        """
        node = self.get_node(node_id)
        if not node:
            return None
        
        config = node.get("config", {})
        input_spec = config.get("input_spec", {})
        output_spec = config.get("output_spec", {})
        
        # 优先使用预计算的 input_spec，否则从模板推断
        if input_spec.get("required") or input_spec.get("optional"):
            required_inputs = input_spec.get("required", [])
            optional_inputs = input_spec.get("optional", [])
            var_descriptions = input_spec.get("var_descriptions", {})
        else:
            # 从模板变量中推断所需输入
            required_inputs = []
            optional_inputs = []
            var_descriptions = {}
            
            for template_id in node.get("intention_atoms", []):
                template = self.get_template(template_id)
                if template and template.get("content"):
                    import re
                    vars_found = re.findall(r'\{\{(\w+)\}\}', template["content"])
                    for var in vars_found:
                        if var not in required_inputs and var not in optional_inputs:
                            required_inputs.append(var)
        
        return {
            "id": node["id"],
            "name": node["name"],
            "description": node.get("description"),
            "required_inputs": required_inputs,
            "optional_inputs": optional_inputs,
            "var_descriptions": var_descriptions,
            "output_key": output_spec.get("output_key", "output"),
            "output_type": output_spec.get("type", "json"),
            "intention_atoms": node.get("intention_atoms", []),
            "execution_atom": node.get("execution_atom"),
            "material_atoms": node.get("material_atoms", []),
            "config": config,
            "max_repair_rounds": node.get("max_repair_rounds", 2),
            "timeout": node.get("timeout"),
        }
    
    def get_preset_spec(self, preset_id: str) -> dict | None:
        """获取预设规格。
        
        返回:
            {
                "id": "preset_xxx",
                "name": "预设名称",
                "description": "描述",
                "pipeline": [
                    {"node": "node_xxx", "output_key": "xxx"},
                    ...
                ],
                "nodes": ["node_xxx", ...],
                "required_inputs": [...],  # 第一个节点所需输入
            }
        """
        preset = self.get_preset(preset_id)
        if not preset:
            return None
        
        pipeline = preset.get("pipeline", [])
        nodes = [step.get("step") for step in pipeline if step.get("step")]
        
        # 获取第一个节点的所需输入
        required_inputs = []
        if nodes:
            first_node_spec = self.get_node_spec(nodes[0])
            if first_node_spec:
                required_inputs = first_node_spec.get("required_inputs", [])
        
        return {
            "id": preset["id"],
            "name": preset["name"],
            "description": preset.get("description"),
            "pipeline": pipeline,
            "nodes": nodes,
            "required_inputs": required_inputs,
            "mode": preset.get("mode"),
            "config": preset.get("config", {}),
        }
