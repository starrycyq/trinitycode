"""工程工作流——校验修复与节点/预设执行（不含测试生成编排）。

测试生成已经全部走 audit_flow（策略映射表 + 唯一编排器）；
这里保留的是「按数据库里的节点/预设配置跑 LLM 工作流」这条能力，
供 CLI 的 node / preset 命令与示例使用。
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable

if TYPE_CHECKING:
    from trinitycode.infrastructure.llm.adapters import BaseAdapter

from trinitycode.core.trinity.store import ProjectStore


# ============================================================================
# 执行结果与校验修复原子
# ============================================================================

@dataclass
class ExecutionResult:
    """执行结果。"""
    success: bool
    output: dict[str, Any] | str | None = None
    error: str | None = None
    latency_ms: float = 0.0
    tokens_used: int = 0
    repair_rounds: int = 0
    


class ValidatorRepairer:
    """校验修复原子 - 支持验证 + LLM修复的复合原子。
    
    设计理念：
    1. 工具层：使用 jsonschema/pydantic 进行专业验证
    2. 规则层：配置化的验证规则
    3. 修复层：LLM 智能修复 + 正则快速修复
    """
    
    def __init__(self, llm_adapter: BaseAdapter | None = None, max_repair_attempts: int = 2, max_tokens: int = 4000):
        self.llm_adapter = llm_adapter
        self.max_repair_attempts = max_repair_attempts
        self._max_tokens = max_tokens
        
        # 尝试导入验证库
        try:
            import jsonschema as _js
            self._jsonschema = _js
        except ImportError:
            self._jsonschema = None
            
        try:
            import importlib.util as _ilu

            self._pydantic = _ilu.find_spec("pydantic") is not None
        except Exception:
            self._pydantic = False
    
    def validate_and_repair(
        self, 
        rules: dict, 
        output: str,
        expected_schema: dict | None = None,
        context: str = ""
    ) -> tuple[bool, str | None, str]:
        """验证并修复输出。
        
        返回: (是否成功, 错误信息, 修复后的输出)
        """
        rule_type = rules.get("type", "json")
        
        # 第一轮：尝试直接验证
        is_valid, error, processed = self._validate(rule_type, rules, output, expected_schema)
        if is_valid:
            return True, None, processed
        
        # 第二轮：尝试快速修复（正则）
        repaired = self._quick_repair(output, rule_type)
        is_valid, error, processed = self._validate(rule_type, rules, repaired, expected_schema)
        if is_valid:
            return True, None, processed
        
        # 第三轮：使用LLM修复
        if self.llm_adapter and self.max_repair_attempts > 0:
            for attempt in range(self.max_repair_attempts):
                repaired = self._llm_repair(output, error or "", rule_type, expected_schema, context)
                is_valid, error, processed = self._validate(rule_type, rules, repaired, expected_schema)
                if is_valid:
                    return True, None, processed
                output = repaired  # 下一轮基于修复后的内容继续
        
        return False, error, processed
    
    def _validate(
        self,
        rule_type: str,
        rules: dict,
        output: str,
        expected_schema: dict | None = None
    ) -> tuple[bool, str | None, str]:
        """执行验证。"""
        if rule_type == "json":
            return self._validate_json(output)
        elif rule_type == "json_schema":
            return self._validate_json_schema(rules, output, expected_schema)
        elif rule_type == "python_syntax":
            return self._validate_python_syntax(rules, output)
        elif rule_type == "code_syntax":
            return self._validate_syntax_by_language(rules, output)
        elif rule_type == "code_quality":
            return self._validate_code_quality(rules, output)
        elif rule_type == "markdown_sections":
            return self._validate_markdown_sections(rules, output)
        elif rule_type == "test_result":
            return self._validate_test_result(rules, output)

        # 未知类型默认通过（向后兼容）
        return True, None, output
    
    def _validate_json(self, output: str) -> tuple[bool, str | None, str]:
        """验证JSON格式。"""
        try:
            json_str = self._extract_json(output)
            data = json.loads(json_str)
            return True, None, json.dumps(data, ensure_ascii=False)
        except json.JSONDecodeError as e:
            return False, f"JSON解析失败: {e}", output
    
    def _validate_json_schema(
        self, 
        rules: dict, 
        output: str,
        expected_schema: dict | None = None
    ) -> tuple[bool, str | None, str]:
        """使用 jsonschema 库进行 schema 验证。"""
        try:
            json_str = self._extract_json(output)
            data = json.loads(json_str)
            
            # 获取schema
            schema = expected_schema or rules.get("schema") or rules.get("schemas", {}).get("default")
            
            if schema and self._jsonschema:
                try:
                    self._jsonschema.validate(instance=data, schema=schema)
                except self._jsonschema.ValidationError as e:
                    return False, f"Schema验证失败: {e.message}", json.dumps(data, ensure_ascii=False)
            
            return True, None, json.dumps(data, ensure_ascii=False)
        except json.JSONDecodeError as e:
            return False, f"JSON解析失败: {e}", output
    
    def _validate_python_syntax(self, rules: dict, output: str) -> tuple[bool, str | None, str]:
        """验证Python语法。

        使用 AST 解析进行安全的语法检查，不执行代码。
        支持额外的规则字段：
        - check_imports: 检查是否包含必要的导入（列表）
        - check_pytest: 检查是否包含 pytest 相关内容（bool）
        - min_functions: 最少函数数量（int）
        """
        import ast

        # 提取代码块——LLM 可能返回分析文字 + 代码块，要只取代码部分
        code = output.strip()
        code_match = re.search(r'```(?:python)?\s*\n(.*?)\n```', output, re.DOTALL)
        if code_match:
            code = code_match.group(1).strip()
        else:
            # 没有代码块围栏，尝试找 import 开始的行
            lines = output.strip().split("\n")
            code_lines = []
            in_code = False
            for line in lines:
                stripped = line.strip()
                if stripped.startswith("```"):
                    in_code = not in_code
                    continue
                if in_code:
                    code_lines.append(line)
                    continue
                if stripped.startswith(("import ", "from ", "def ", "class ", "@")):
                    code_lines.append(line)
                elif code_lines and (stripped == "" or line.startswith((" ", "\t"))):
                    # 空行与缩进续行属于函数体，不能在此截断（否则只剩 import 行）
                    code_lines.append(line)
                elif code_lines:
                    # 已经在代码段中，遇到非代码行就停
                    break
            if code_lines:
                code = "\n".join(code_lines)

        try:
            # 使用 ast.parse 替代 compile，更安全且明确只做语法分析
            tree = ast.parse(code)
        except SyntaxError as e:
            return False, f"语法错误: {e}", code

        issues = []

        # 检查必要的导入
        # check_imports 可以是列表（指定具体导入名）或 True（仅检查是否有导入）
        required_imports = rules.get("check_imports", [])
        if required_imports is True:
            # 仅检查是否有任意导入
            has_import = any(
                isinstance(node, (ast.Import, ast.ImportFrom))
                for node in ast.walk(tree)
            )
            if not has_import:
                issues.append("缺少导入语句")
        elif isinstance(required_imports, list) and required_imports:
            imported_names = set()
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        imported_names.add(alias.name.split(".")[0])
                elif isinstance(node, ast.ImportFrom):
                    if node.module:
                        imported_names.add(node.module.split(".")[0])
            for req in required_imports:
                req_root = req.split(".")[0]
                if req_root not in imported_names:
                    issues.append(f"缺少必要导入: {req}")

        # 检查 LLM 幻觉函数名——只检查从源模块导入的名字，不检查标准库/测试工具
        source_names = rules.get("source_importable_names")
        source_module = rules.get("source_module", "")
        if source_names and source_module:
            imported_names = set()
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom) and node.module:
                    # 只检查从源模块导入的名字——跳过 unittest/pytest/pathlib 等
                    if node.module == source_module or node.module.startswith(source_module + "."):
                        for alias in node.names:
                            imported_names.add(alias.name)
            hallucinated = imported_names - set(source_names)
            if hallucinated:
                issues.append(
                    f"测试导入了源文件不存在的名字: {', '.join(sorted(hallucinated)[:5])}"
                )

        # 检查 pytest 相关内容
        if rules.get("check_pytest"):
            has_pytest = any(
                isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                and any(
                    (isinstance(d, ast.Name) and d.id == "pytest")
                    or (isinstance(d, ast.Attribute) and d.attr in {"mark", "fixture", "raises"})
                    for d in [dec for dec in (node.decorator_list or [])]
                )
                for node in ast.walk(tree)
            )
            # 也检查是否导入了 pytest
            has_pytest_import = "pytest" in code
            if not (has_pytest or has_pytest_import):
                issues.append("缺少 pytest 相关内容（装饰器或导入）")

        # 检查最少函数数量
        min_funcs = rules.get("min_functions", 0)
        if min_funcs > 0:
            func_count = sum(
                1 for node in ast.walk(tree)
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            )
            if func_count < min_funcs:
                issues.append(f"函数数量不足: {func_count} < {min_funcs}")

        # 检查测试函数数量（test_* 模式）——拦空壳测试
        # LLM 可能只返回 import 没有实际测试函数
        test_func_count = sum(
            1 for node in ast.walk(tree)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and node.name.startswith("test")
        )
        if test_func_count == 0:
            issues.append("无测试函数（test_*）——疑似空壳测试，只有 import 没有实际测试")

        # 检查最少断言数量（拦空测试）
        min_asserts = rules.get("min_asserts", 0)
        if min_asserts > 0:
            assert_count = sum(
                1 for node in ast.walk(tree)
                if isinstance(node, ast.Assert)
            )
            if assert_count < min_asserts:
                issues.append(f"断言数量不足: {assert_count} < {min_asserts}（疑似空测试）")

        # 检查空断言（assert True / assert 1 等无意义断言）
        if rules.get("no_empty_asserts"):
            empty_asserts = []
            for node in ast.walk(tree):
                if isinstance(node, ast.Assert):
                    test = node.test
                    # assert True / assert False / assert 1 / assert None
                    if isinstance(test, ast.Constant) and test.value in (True, False, 1, 0, None, "ok"):
                        empty_asserts.append(f"第{node.lineno}行: assert {test.value}")
                    elif isinstance(test, ast.Name) and test.id in ("True", "False"):
                        empty_asserts.append(f"第{node.lineno}行: assert {test.id}")
            if empty_asserts:
                issues.append("存在空断言（无意义验证）: " + "; ".join(empty_asserts[:5]))

        # 检查弱断言（assert X is not None / assert X 等不验证值的断言）
        if rules.get("no_weak_asserts"):
            weak_asserts = []
            for node in ast.walk(tree):
                if isinstance(node, ast.Assert):
                    test = node.test
                    # assert X is not None → Compare(IsNot, None)
                    if isinstance(test, ast.Compare):
                        if len(test.ops) == 1 and isinstance(test.ops[0], ast.IsNot):
                            if isinstance(test.comparators[0], ast.Constant) and test.comparators[0].value is None:
                                weak_asserts.append(f"第{node.lineno}行: assert ... is not None（仅检查非空，未验证值）")
                    # assert X → bare Name/Attribute（纯真值检查）
                    elif isinstance(test, (ast.Name, ast.Attribute)):
                        weak_asserts.append(f"第{node.lineno}行: assert {ast.unparse(test) if hasattr(ast, 'unparse') else '...'}（纯真值检查，未验证具体值）")
            if weak_asserts:
                issues.append("存在弱断言（未验证具体值）: " + "; ".join(weak_asserts[:5]))

        if issues:
            return False, "; ".join(issues), code
        return True, None, code

    def _validate_syntax_by_language(self, rules: dict, output: str) -> tuple[bool, str | None, str]:
        """按语言分发语法验证。"""
        language = rules.get("language", "python")
        code = output.strip()
        # 剥 markdown 围栏
        import re as _re
        m = _re.search(r'```(?:python|javascript|typescript|rust|go|java)?\s*\n(.*?)\n```', code, _re.DOTALL)
        if m:
            code = m.group(1).strip()

        if language in ("python", ""):
            return self._validate_python_syntax(rules, output)
        elif language in ("javascript", "typescript"):
            return self._validate_js_ts_syntax(code, language)
        elif language == "rust":
            return self._validate_rust_syntax(code)
        elif language == "go":
            return self._validate_go_syntax(code)
        elif language == "java":
            return self._validate_java_syntax(code)
        else:
            return False, f"不支持的语法验证语言: {language}", code

    def _validate_js_ts_syntax(self, code: str, language: str) -> tuple[bool, str | None, str]:
        """验证 JS/TS 语法——检查基本结构。"""

        issues = []
        # 基本结构检查
        if not code.strip():
            issues.append("代码为空")

        # 检查括号配对
        opens = code.count("{") + code.count("(") + code.count("[")
        closes = code.count("}") + code.count(")") + code.count("]")
        if opens != closes:
            issues.append("括号不配对")

        # 检查 test 函数存在
        import re as _re
        if not _re.search(r'(?:test|describe|it|expect)\s*[\(\.]', code):
            issues.append("缺少测试函数（test/describe/it/expect）")

        # 检查 import/require 存在
        if "import" not in code and "require" not in code and "from" not in code:
            issues.append("缺少 import/require 语句")

        if issues:
            return False, "; ".join(issues), code
        return True, None, code

    def _validate_rust_syntax(self, code: str) -> tuple[bool, str | None, str]:
        """验证 Rust 语法——检查基本结构。"""
        issues = []
        if not code.strip():
            issues.append("代码为空")
        if "#[test]" not in code and "fn test_" not in code and "#[cfg(test)]" not in code:
            issues.append("缺少测试函数（#[test] 或 fn test_）")
        if "use " not in code and "extern crate" not in code:
            issues.append("缺少 use 语句")
        # 检查括号配对
        if code.count("{") != code.count("}"):
            issues.append("大括号不配对")
        if issues:
            return False, "; ".join(issues), code
        return True, None, code

    def _validate_go_syntax(self, code: str) -> tuple[bool, str | None, str]:
        """验证 Go 语法——检查基本结构。"""
        import re as _re
        issues = []
        if not code.strip():
            issues.append("代码为空")
        if not _re.search(r'func\s+Test\w+', code):
            issues.append("缺少测试函数（func TestXxx）")
        if "import" not in code and "package" not in code:
            issues.append("缺少 import/package 语句")
        if code.count("{") != code.count("}"):
            issues.append("大括号不配对")
        if issues:
            return False, "; ".join(issues), code
        return True, None, code

    def _validate_java_syntax(self, code: str) -> tuple[bool, str | None, str]:
        """验证 Java 语法——检查基本结构。"""
        import re as _re
        issues = []
        if not code.strip():
            issues.append("代码为空")
        if not _re.search(r'@Test|@Tested', code):
            issues.append("缺少 @Test 注解")
        if "import " not in code:
            issues.append("缺少 import 语句")
        if code.count("{") != code.count("}"):
            issues.append("大括号不配对")
        if issues:
            return False, "; ".join(issues), code
        return True, None, code

    def _validate_markdown_sections(self, rules: dict, output: str) -> tuple[bool, str | None, str]:
        """验证 Markdown 章节结构。

        支持的规则字段：
        - required_sections: 必须包含的章节标题列表
        - min_length: 最小输出长度
        """
        required_sections = rules.get("required_sections", [])
        min_length = rules.get("min_length", 0)

        issues = []

        # 检查最小长度
        if min_length > 0 and len(output) < min_length:
            issues.append(f"输出长度不足: {len(output)} < {min_length}")

        # 检查必需章节（支持 # / ## / ### 等 Markdown 标题语法）
        if required_sections:
            # 提取所有标题行
            headings = [
                line.strip().lstrip("#").strip()
                for line in output.split("\n")
                if line.strip().startswith("#")
            ]
            for req in required_sections:
                # 模糊匹配：要求章节标题包含 req 或 req 包含章节标题
                if not any(req in h or h in req for h in headings):
                    issues.append(f"缺少必需章节: {req}")

        if issues:
            return False, "; ".join(issues), output
        return True, None, output

    def _validate_test_result(self, rules: dict, output: str) -> tuple[bool, str | None, str]:
        """验证测试执行结果。

        支持的规则字段：
        - require_summary: 是否要求包含通过/失败统计（bool）
        - allow_empty: 是否允许空结果（bool，默认 False）
        """
        allow_empty = rules.get("allow_empty", False)
        require_summary = rules.get("require_summary", True)

        if not output.strip() and not allow_empty:
            return False, "测试结果为空", output

        issues = []
        if require_summary and output.strip():
            # 检查是否包含通过/失败统计（支持多种格式）
            has_passed = bool(re.search(r'(\d+)\s*(passed|通过)', output, re.IGNORECASE))
            has_failed = bool(re.search(r'(\d+)\s*(failed|失败|error)', output, re.IGNORECASE))
            has_total = bool(re.search(r'(\d+)\s*(total|总计)', output, re.IGNORECASE))
            # 至少有一种统计信息
            if not (has_passed or has_failed or has_total):
                issues.append("缺少测试统计信息（passed/failed/total）")

        if issues:
            return False, "; ".join(issues), output
        return True, None, output
    
    def _validate_code_quality(self, rules: dict, output: str) -> tuple[bool, str | None, str]:
        """验证代码质量。
        
        使用 AST 解析进行安全的语法检查，不执行代码。
        """
        import ast
        
        # 简化实现：检查基本代码模式
        checks = rules.get("checks", ["syntax"])
        code_match = re.search(r'```(?:python)?\s*\n(.*?)\n```', output, re.DOTALL)
        code = code_match.group(1) if code_match else output.strip()
        
        issues = []
        if "syntax" in checks:
            try:
                # 使用 ast.parse 替代 compile，更安全且明确只做语法分析
                ast.parse(code)
            except SyntaxError as e:
                issues.append(f"语法错误: {e}")
        
        if issues:
            return False, "; ".join(issues), code
        return True, None, code
    
    def _extract_json(self, output: str) -> str:
        """提取JSON字符串。"""
        # 方法1: markdown代码块
        json_match = re.search(r'```(?:json)?\s*\n(.*?)\n```', output, re.DOTALL)
        if json_match:
            return json_match.group(1).strip()
        
        # 方法2: 大括号之间
        first_brace = output.find('{')
        last_brace = output.rfind('}')
        if first_brace != -1 and last_brace != -1 and last_brace > first_brace:
            return output[first_brace:last_brace + 1]
        
        # 方法3: 方括号（数组）
        first_bracket = output.find('[')
        last_bracket = output.rfind(']')
        if first_bracket != -1 and last_bracket != -1 and last_bracket > first_bracket:
            return output[first_bracket:last_bracket + 1]
        
        return output.strip()
    
    def _quick_repair(self, output: str, rule_type: str) -> str:
        """快速修复 - 使用正则规则和括号补全。"""
        if rule_type in ("json", "json_schema"):
            json_str = self._extract_json(output)
            # 移除控制字符
            json_str = re.sub(r'[\x00-\x1f\x7f-\x9f]', ' ', json_str)
            # 修复末尾多余的逗号
            json_str = re.sub(r',\s*}', '}', json_str)
            json_str = re.sub(r',\s*]', ']', json_str)
            
            # 尝试解析，如果失败则补全括号
            try:
                json.loads(json_str)
            except json.JSONDecodeError:
                # 统计未闭合的括号
                open_braces = json_str.count('{') - json_str.count('}')
                open_brackets = json_str.count('[') - json_str.count(']')
                
                # 补全缺失的闭合括号
                if open_braces > 0 or open_brackets > 0:
                    # 先补全引号内的截断（简单处理：移除最后一个不完整的字符串）
                    # 找到最后一个完整的键值对（修复：原代码有重复的 rfind 调用）
                    last_complete = max(
                        json_str.rfind('"},'),
                        json_str.rfind('"],'),
                        json_str.rfind('"}'),
                        json_str.rfind('"]'),
                        json_str.rfind('",'),
                        json_str.rfind('","'),
                    )
                    
                    if last_complete > 0:
                        # 截断到最后一个完整的位置
                        truncated = json_str[:last_complete + 2]
                        # 重新计算需要补全的括号
                        open_braces = truncated.count('{') - truncated.count('}')
                        open_brackets = truncated.count('[') - truncated.count(']')
                        # 移除末尾多余的逗号
                        truncated = re.sub(r',\s*$', '', truncated)
                        json_str = truncated + ']' * open_brackets + '}' * open_braces
                    else:
                        # 无法定位，直接补全
                        json_str = json_str + ']' * open_brackets + '}' * open_braces
            
            return json_str
        return output
    
    def _llm_repair(
        self, 
        output: str, 
        error: str, 
        rule_type: str,
        expected_schema: dict | None = None,
        context: str = ""
    ) -> str:
        """使用 LLM 进行智能修复。"""
        if not self.llm_adapter:
            return output
        
        repair_prompt = f"""修复以下内容的格式错误。

原始输出:
{output[:2000]}

错误信息:
{error}

期望格式: {rule_type}
{f'期望Schema: {json.dumps(expected_schema, ensure_ascii=False)[:500]}' if expected_schema else ''}

{f'上下文: {context[:200]}' if context else ''}

请只输出修复后的内容，不要解释。"""

        try:
            response = self.llm_adapter.generate_with_metadata(
                prompt=repair_prompt,
                max_tokens=self._max_tokens,
                temperature=0.1  # 低温度，更确定的输出
            )
            return response.content
        except Exception:
            return output


# 兼容性别名
Validator = ValidatorRepairer


class TrinityEngine(ProjectStore):
    """工作流执行引擎：DB 里的步骤/预设 → prompt 渲染 → LLM → 校验修复。

    数据库能力来自 ProjectStore；这里只加 LLM 适配器、校验修复器与执行流程。
    测试生成不走这里（见 audit_flow）。
    """

    def __init__(
        self,
        db_path: str = ".trinitycode/trinity.db",
        auto_inspect: bool = True,
        max_tokens: int = 4000,
    ):
        super().__init__(db_path=db_path, auto_inspect=auto_inspect)
        self.validator = ValidatorRepairer(max_tokens=max_tokens)
        self.llm_adapter: BaseAdapter | None = None
        self._max_tokens = max_tokens

    def set_llm_adapter(self, adapter: BaseAdapter) -> None:
        """设置LLM适配器（同时更新校验修复器的LLM）。"""
        self.llm_adapter = adapter
        # 同步更新校验修复器的LLM，用于修复功能
        if hasattr(self.validator, 'llm_adapter'):
            self.validator.llm_adapter = adapter

    # ========================================================================
    # 执行流程
    # ========================================================================

    async def execute_node(self, node_id: str, variables: dict[str, Any]) -> ExecutionResult:
        """执行节点。

        流程：prompt（模板渲染）→ llm（LLM调用）→ validator（结果验证）

        执行路径：DB 直读——从数据库读取节点/原子配置，
        使用 PromptConstructor/ValidatorRepairer 执行。
        """
        start_time = time.time()

        # === DB 直读路径（step 自包含） ===
        step = self.get_step(node_id)
        if not step:
            return ExecutionResult(
                success=False,
                error=f"Step 不存在: {node_id}",
                latency_ms=(time.time() - start_time) * 1000,
            )
        
        try:
            # === prompt：模板渲染（step.prompt_template 直接内联） ===
            prompt_template = step.get("prompt_template", "") or ""
            prompt_parts = []
            
            # 输入验证
            if prompt_template:
                is_valid, missing_vars, normalized_vars = self.prompt_constructor.validate_input(
                    prompt_template, variables
                )
                if not is_valid:
                    error_msg = self._format_input_error(node_id, missing_vars, variables)
                    return ExecutionResult(
                        success=False,
                        error=error_msg,
                        latency_ms=(time.time() - start_time) * 1000,
                    )
                variables = normalized_vars
            
            if prompt_template:
                rendered = self.renderer.render(prompt_template, variables)
                prompt_parts.append(rendered)
            
            prompt = "\n\n".join(prompt_parts)
            
            # === 执行（step.executor + step.executor_config 直接内联） ===
            executor = step.get("executor", "llm")
            exec_config = step.get("executor_config", {}) or {}
            output = None
            tokens_used = 0
            
            if executor == "processor":
                # 本地执行器
                from trinitycode.core.trinity.local_executors import get_executor
                executor_name = exec_config.get("executor_name")
                exec_params = exec_config.get("exec_params", {}) or {}
                executor_func = get_executor(executor_name) if executor_name else None
                if not executor_func:
                    return ExecutionResult(
                        success=False,
                        error=f"本地执行器不存在: {executor_name}",
                        latency_ms=(time.time() - start_time) * 1000,
                    )
                call_params = {**exec_params, **variables}
                result = executor_func(**call_params)
                if isinstance(result, dict) and not result.get("success", True):
                    return ExecutionResult(
                        success=False,
                        error=result.get("error", "本地执行器返回失败"),
                        output=result,
                        latency_ms=(time.time() - start_time) * 1000,
                    )
                output = result
            
            elif executor == "llm":
                if not self.llm_adapter:
                    return ExecutionResult(
                        success=False,
                        error="缺少 LLM 适配器",
                        latency_ms=(time.time() - start_time) * 1000,
                    )
                response = self.llm_adapter.generate_with_metadata(
                    prompt=prompt,
                    max_tokens=exec_config.get("max_tokens", 4000),
                    temperature=exec_config.get("temperature", 0.3),
                )
                output = response.content
                tokens_used = response.total_tokens if hasattr(response, "total_tokens") else 0
            
            else:
                return ExecutionResult(
                    success=False,
                    error=f"未知执行方式: {executor}",
                    latency_ms=(time.time() - start_time) * 1000,
                )
            
            # === validator：结果验证（step.validator_rules 直接内联） ===
            validator_rules = step.get("validator_rules", {}) or {}
            step.get("max_repair_rounds", 2)
            
            if validator_rules:
                is_valid, error, repaired_output = self.validator.validate_and_repair(
                    rules=validator_rules,
                    output=output,
                    context=prompt[:500]
                )
                if is_valid:
                    output = repaired_output
                else:
                    return ExecutionResult(
                        success=False,
                        error=f"验证失败: {error}",
                        output=output,
                        latency_ms=(time.time() - start_time) * 1000,
                    )
            
            return ExecutionResult(
                success=True,
                output=output,
                latency_ms=(time.time() - start_time) * 1000,
                tokens_used=tokens_used,
            )

        except Exception as e:
            return ExecutionResult(
                success=False,
                error=str(e),
                latency_ms=(time.time() - start_time) * 1000,
            )

    def _format_input_error(
        self, 
        node_id: str, 
        missing_vars: list[str], 
        provided_vars: dict[str, Any]
    ) -> str:
        """格式化输入验证错误信息。
        
        生成对 AI 助手友好的结构化错误信息。
        """
        # 获取节点信息
        node = self.get_node(node_id) or {}
        node_name = node.get("name", node_id)
        
        # 变量别名映射提示
        alias_hints = {
            "code": "source_code 或 code",
            "source_code": "source_code 或 code",
            "file_path": "file_path 或 path",
            "function_name": "function_name 或 func_name",
        }
        
        lines = [
            f"输入验证失败: 节点 [{node_id}] ({node_name})",
            "",
            f"缺少必需变量: {', '.join(missing_vars)}",
            "",
            "已提供的变量:",
            f"  {', '.join(provided_vars.keys()) if provided_vars else '(无)'}",
            "",
            "提示:",
        ]
        
        for var in missing_vars:
            if var in alias_hints:
                lines.append(f"  - {var}: 可使用 {alias_hints[var]}")
            else:
                lines.append(f"  - {var}: 请提供该变量")
        
        # 添加节点用途提示
        if "description" in node:
            lines.append("")
            lines.append(f"节点用途: {node['description']}")
        
        return "\n".join(lines)
    
    async def execute_preset(
        self,
        preset_id: str,
        variables: dict[str, Any],
        on_node_start: Callable[[int, str, int], Any] | None = None,
        on_node_complete: Callable[[int, str, "ExecutionResult", int], Any] | None = None,
    ) -> dict[str, Any]:
        """执行预设。

        管道中每个节点接收合并后的变量 = 用户原始输入 + 前序节点的输出。
        节点输出按 output_key 存入 results，供后续节点引用。
        每步执行前会自动补充可推断的变量（language、module_path、project_path 等）。

        可选回调（用于 TUI/观测端联动进度）：
        - on_node_start(index, node_id, total)：节点开始执行前调用
        - on_node_complete(index, node_id, result, total)：节点执行完成后调用
        """
        start_time = time.time()

        # 获取预设
        preset = self.get_preset(preset_id)
        if not preset:
            return {
                "success": False,
                "error": f"预设不存在: {preset_id}",
            }

        # node_vars: 保留用户原始输入（code, file_path 等业务变量），全管道共享
        # results: 累积各节点输出，按 output_key 索引，供后续节点引用
        node_vars = dict(variables)
        results: dict[str, Any] = {}

        pipeline = preset.get("pipeline", [])
        total = len(pipeline)
        for index, step in enumerate(pipeline):
            node_id = step.get("step")
            # output_key 优先用 step 显式指定的，否则回退到节点自身的 output_key
            output_key = step.get("output_key")
            if not output_key:
                # 查节点规格的 output_key
                nspec = self.get_node_spec(node_id) or {}
                output_key = nspec.get("output_key") or node_id

            # 合并：用户原始输入 + 前序节点输出（前序输出优先级更高，可覆盖同名业务变量）
            merged_vars = {**node_vars, **results}

            # 自动补充可推断的变量（language, module_path, project_path, test_code, error_output 等）
            merged_vars = self._enrich_variables(merged_vars, node_id)

            if on_node_start is not None:
                try:
                    on_node_start(index, node_id, total)
                except Exception:
                    pass

            result = await self.execute_node(node_id, merged_vars)

            if on_node_complete is not None:
                try:
                    on_node_complete(index, node_id, result, total)
                except Exception:
                    pass

            if not result.success:
                results[output_key] = result
                return {
                    "success": False,
                    "error": f"节点 {node_id} 执行失败: {result.error}",
                    "results": results,
                    "latency_ms": (time.time() - start_time) * 1000,
                }

            # 节点输出以 output_key 为键暴露给后续节点
            results[output_key] = result.output if result.output is not None else result

        # 最终输出取最后一个节点的 output_key
        final_output = None
        if pipeline:
            last_step = pipeline[-1]
            last_output_key = last_step.get("output_key")
            if not last_output_key:
                last_nspec = self.get_node_spec(last_step.get("step")) or {}
                last_output_key = last_nspec.get("output_key") or last_step.get("step")
            if last_output_key and last_output_key in results:
                final_output = results[last_output_key]

        return {
            "success": True,
            "results": results,
            "output": final_output,
            "final_output": final_output,
            "latency_ms": (time.time() - start_time) * 1000,
        }
    # 文件后缀 → 语言名映射
    _LANG_MAP = {
        ".py": "python", ".ts": "typescript", ".tsx": "typescript",
        ".js": "javascript", ".jsx": "javascript",
        ".java": "java", ".kt": "kotlin", ".go": "go",
        ".rs": "rust", ".c": "c", ".cpp": "cpp", ".h": "c", ".hpp": "cpp",
        ".cs": "csharp", ".rb": "ruby", ".php": "php", ".swift": "swift",
        ".scala": "scala", ".sh": "bash", ".ps1": "powershell",
        ".sql": "sql", ".html": "html", ".css": "css", ".vue": "vue",
    }
    def _enrich_variables(self, variables: dict[str, Any], node_id: str) -> dict[str, Any]:
        """自动补充可推断的变量，减少预设管道因变量名不一致而失败。

        补充规则（仅在变量缺失时补充，不覆盖用户已提供的值）：
        - source_code ↔ code 互为别名
        - project_path ← project_root
        - language ← 从 file_path 后缀推断
        - module_path ← 从 file_path 推断（去掉 .py，路径分隔符替换为 .）
        - total_chars ← len(code)
        - files / file_contents ← 从 project_root 扫描（限 50 个文件，避免过大）
        - test_code ← 尝试从 file_path 同目录找 test_*.py，或从 test_results 提取
        - error_output / error_message / error_type ← 从 test_results 提取
        """
        v = dict(variables)

        # code ↔ source_code 互为别名
        if "code" not in v and "source_code" in v:
            v["code"] = v["source_code"]
        if "source_code" not in v and "code" in v:
            v["source_code"] = v["code"]

        # project_path ← project_root
        if "project_path" not in v and "project_root" in v:
            v["project_path"] = v["project_root"]

        # language 从 file_path 后缀推断
        if "language" not in v and "file_path" in v:
            suffix = Path(str(v["file_path"])).suffix.lower()
            if suffix in self._LANG_MAP:
                v["language"] = self._LANG_MAP[suffix]

        # module_path 从 file_path 推断（src/trinitycode/config/settings.py → trinitycode.config.settings）
        if "module_path" not in v and "file_path" in v:
            fp = Path(str(v["file_path"]))
            # 尝试从 src/ 后部分开始，去掉 .py，路径分隔符替换为 .
            parts = fp.with_suffix("").parts
            if "src" in parts:
                idx = parts.index("src")
                module_parts = parts[idx + 1:]
            elif "site-packages" in parts:
                idx = parts.index("site-packages")
                module_parts = parts[idx + 1:]
            else:
                module_parts = parts[1:] if len(parts) > 1 else parts
            if module_parts:
                v["module_path"] = ".".join(module_parts)

        # function_analyses → function_analysis（单数映射）
        if "function_analysis" not in v and "function_analyses" in v:
            fa = v["function_analyses"]
            if hasattr(fa, "output") and fa.output is not None:
                fa = fa.output
            if isinstance(fa, str):
                try:
                    import json as _json
                    fa = _json.loads(fa)
                except (ValueError, TypeError):
                    pass
            v["function_analysis"] = fa

        # 测试场景生成默认值
        if "min_scenarios" not in v:
            v["min_scenarios"] = 3
        if "max_scenarios" not in v:
            v["max_scenarios"] = 8
        if "strategy" not in v:
            v["strategy"] = "boundary"

        # total_chars 从 code 长度推断
        if "total_chars" not in v and "code" in v and isinstance(v["code"], str):
            v["total_chars"] = len(v["code"])

        # function_name 从 function_analyses 提取（前序节点输出的是列表/字典结构）
        if "function_name" not in v and "function_analyses" in v:
            fa = v["function_analyses"]
            # ExecutionResult 对象
            if hasattr(fa, "output") and fa.output is not None:
                fa = fa.output
            # 若为 JSON 字符串（LLM 输出），尝试解析
            if isinstance(fa, str):
                try:
                    import json as _json
                    fa = _json.loads(fa)
                except (ValueError, TypeError):
                    pass
            # 列表形式：取第一个函数的 function_name
            if isinstance(fa, list) and fa:
                first = fa[0]
                if isinstance(first, dict) and first.get("function_name"):
                    v["function_name"] = first["function_name"]
            # 字典形式：可能含 functions 列表或直接是 function_name
            elif isinstance(fa, dict):
                if fa.get("function_name"):
                    v["function_name"] = fa["function_name"]
                elif isinstance(fa.get("functions"), list) and fa["functions"]:
                    first_fn = fa["functions"][0]
                    if isinstance(first_fn, dict) and first_fn.get("name"):
                        v["function_name"] = first_fn["name"]
                    elif isinstance(first_fn, dict) and first_fn.get("function_name"):
                        v["function_name"] = first_fn["function_name"]

        # function_name 兜底：从 code 中提取第一个函数定义
        if "function_name" not in v and "code" in v and isinstance(v["code"], str):
            import re as _re
            m = _re.search(r"^\s*(?:async\s+)?def\s+(\w+)\s*\(", v["code"], _re.MULTILINE)
            if m:
                v["function_name"] = m.group(1)

        # coverage_data 从 test_results 提取（覆盖率数据）
        if "coverage_data" not in v and "test_results" in v:
            tr = v["test_results"]
            # ExecutionResult 对象
            if hasattr(tr, "output") and tr.output is not None:
                tr = tr.output
            # 若为 JSON 字符串，尝试解析
            if isinstance(tr, str):
                try:
                    import json as _json
                    tr = _json.loads(tr)
                except (ValueError, TypeError):
                    tr = None
            if isinstance(tr, dict):
                # 直接提取覆盖率字段
                cov = tr.get("coverage_data") or tr.get("coverage") or tr.get("coverage_report")
                if cov:
                    v["coverage_data"] = cov
                else:
                    # 从 test_results 构造一个基础 coverage_data
                    passed = tr.get("passed", 0)
                    failed = tr.get("failed", 0)
                    errors = tr.get("errors", 0)
                    total = tr.get("total", passed + failed + errors)
                    v["coverage_data"] = {
                        "total_tests": total,
                        "passed": passed,
                        "failed": failed,
                        "errors": errors,
                        "success_rate": passed / total if total > 0 else 0.0,
                        "output": tr.get("output", ""),
                    }
            else:
                # test_results 不是 dict（可能是无法解析的字符串），构造默认 coverage_data
                v["coverage_data"] = {
                    "total_tests": 0,
                    "passed": 0,
                    "failed": 0,
                    "errors": 0,
                    "success_rate": 0.0,
                    "output": str(tr) if tr else "",
                }

        # files / file_contents 从 project_root 扫描
        if "project_root" in v:
            pr = v["project_root"]
            try:
                pr_path = Path(str(pr))
                if pr_path.is_dir():
                    # files: 扫描常见代码文件（限 50 个）
                    if "files" not in v:
                        code_exts = {".py", ".ts", ".tsx", ".js", ".jsx", ".java", ".go", ".rs", ".md"}
                        files_list = []
                        for p in sorted(pr_path.rglob("*")):
                            if len(files_list) >= 50:
                                break
                            if p.is_file() and p.suffix.lower() in code_exts:
                                # 排除常见无关目录
                                parts_lower = {part.lower() for part in p.parts}
                                if parts_lower & {"node_modules", ".git", "__pycache__", ".venv", "venv", "dist", "build"}:
                                    continue
                                files_list.append(str(p.relative_to(pr_path)))
                        if files_list:
                            v["files"] = files_list

                    # file_contents: 读取前几个文件内容（限 5 个，每个 8KB）
                    if "file_contents" not in v and "files" in v:
                        contents = {}
                        for rel_path in v["files"][:5]:
                            try:
                                full_path = pr_path / rel_path
                                content = full_path.read_text(encoding="utf-8", errors="ignore")[:8192]
                                contents[rel_path] = content
                            except Exception:
                                continue
                        if contents:
                            v["file_contents"] = contents
            except Exception:
                pass

        # test_code: 尝试从 file_path 推断测试文件路径，或从 test_results 提取
        if "test_code" not in v:
            # 1. 尝试从 file_path 同目录找 test_*.py
            if "file_path" in v:
                fp = Path(str(v["file_path"]))
                candidates = [
                    fp.parent / f"test_{fp.name}",
                    fp.parent / f"{fp.stem}_test.py",
                    fp.parent / "tests" / f"test_{fp.name}",
                ]
                for cand in candidates:
                    try:
                        if cand.is_file():
                            v["test_code"] = cand.read_text(encoding="utf-8", errors="ignore")
                            break
                    except Exception:
                        continue
            # 2. 从 test_results 提取（ExecutionResult 或 dict）
            if "test_code" not in v and "test_results" in v:
                tr = v["test_results"]
                # ExecutionResult 对象
                if hasattr(tr, "output") and isinstance(tr.output, dict):
                    v["test_code"] = tr.output.get("test_code", "") or tr.output.get("generated_test", "")
                elif isinstance(tr, dict):
                    v["test_code"] = tr.get("test_code", "") or tr.get("generated_test", "")

        # error_output / error_message / error_type 从 test_results 提取
        if "test_results" in v:
            tr = v["test_results"]
            output_obj = None
            if hasattr(tr, "output"):
                output_obj = tr.output
            elif isinstance(tr, dict):
                output_obj = tr

            if output_obj and isinstance(output_obj, dict):
                if "error_output" not in v:
                    err_out = output_obj.get("error_output") or output_obj.get("stderr") or output_obj.get("error", "")
                    if err_out:
                        v["error_output"] = err_out
                if "error_message" not in v:
                    err_msg = output_obj.get("error_message") or output_obj.get("message", "")
                    if err_msg:
                        v["error_message"] = err_msg
                if "error_type" not in v:
                    err_type = output_obj.get("error_type") or output_obj.get("type", "")
                    if err_type:
                        v["error_type"] = err_type

        return v

# ============================================================================
# 便捷函数
# ============================================================================


async def run_preset(preset_id: str, variables: dict, llm_adapter=None) -> dict:
    """运行预设的便捷函数。"""
    engine = TrinityEngine()
    if llm_adapter:
        engine.set_llm_adapter(llm_adapter)
    return await engine.execute_preset(preset_id, variables)


async def run_node(node_id: str, variables: dict, llm_adapter=None) -> ExecutionResult:
    """运行节点的便捷函数。"""
    engine = TrinityEngine()
    if llm_adapter:
        engine.set_llm_adapter(llm_adapter)
    return await engine.execute_node(node_id, variables)
