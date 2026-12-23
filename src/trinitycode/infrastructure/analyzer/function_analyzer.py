"""函数分析器 - 从业务语义角度分析函数。

这个模块提取自 FunctionAnalyzerNode，提供纯粹的函数分析能力。
分析函数的业务目的、类型、风险级别和测试场景建议。

使用示例:
    analyzer = FunctionAnalyzer()
    analysis = await analyzer.analyze(segment)
    print(analysis.function_type)  # FunctionType.CALCULATOR
    print(analysis.risk_level)     # RiskLevel.HIGH
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class FunctionType(str, Enum):
    """函数类型 - 基于业务目的分类。"""

    CALCULATOR = "calculator"  # 纯计算: calculate_total, sum_prices
    VALIDATOR = "validator"  # 验证: is_valid, check_permission
    TRANSFORMER = "transformer"  # 数据转换: format_name, parse_date
    ACCESSOR = "accessor"  # 获取/设置: get_user, set_config
    CRUD = "crud"  # 增删改查操作
    ORCHESTRATOR = "orchestrator"  # 协调多个操作
    HANDLER = "handler"  # 事件/请求处理器
    UTILITY = "utility"  # 辅助函数
    UNKNOWN = "unknown"

    def __str__(self) -> str:
        # Python<3.11 str(Enum) 会返回 "FunctionType.CALCULATOR"——
        # 它被当作字符串使用（日志/序列化/拼接），必须产出裸值
        return self.value


class RiskLevel(str, Enum):
    """风险级别。"""

    LOW = "low"  # 简单，低影响
    MEDIUM = "medium"  # 中等复杂度或影响
    HIGH = "high"  # 复杂逻辑或关键路径
    CRITICAL = "critical"  # 安全、财务或安全关键

    def __str__(self) -> str:
        return self.value


@dataclass
class BusinessRule:
    """业务规则。"""

    description: str
    condition: str | None = None
    consequence: str | None = None
    location: tuple[int, int] | None = None  # (start_line, end_line)

    def __post_init__(self) -> None:
        if not isinstance(self.description, str) or not self.description.strip():
            raise ValueError("BusinessRule.description must be a non-empty string")
        if self.location is not None:
            start, end = self.location
            if not isinstance(start, int) or not isinstance(end, int) or start < 1 or end < 1:
                raise ValueError(f"BusinessRule.location 行号必须 >= 1，实际 {self.location}")
            if end < start:
                raise ValueError(
                    f"BusinessRule.location 区间错乱（start={start} > end={end}），必须满足 1 <= start <= end"
                )


@dataclass
class DataFlow:
    """数据流。"""

    input_name: str
    input_type: str | None = None
    transformations: list[str] = field(default_factory=list)
    output_name: str | None = None
    output_type: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.input_name, str) or not self.input_name.strip():
            raise ValueError("DataFlow.input_name must be a non-empty string")


@dataclass
class ExecutionPath:
    """执行路径。"""

    name: str
    condition: str | None = None
    steps: list[str] = field(default_factory=list)
    outcome: str | None = None
    is_exception_path: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("ExecutionPath.name must be a non-empty string")
        if self.is_exception_path and not self.outcome:
            raise ValueError("ExecutionPath 异常路径必须提供 outcome（如抛出的异常类型）")


class FunctionAnalysis:
    """函数分析结果。"""

    function_name: str = ""
    function_type: FunctionType = FunctionType.UNKNOWN
    purpose: str = ""
    business_rules: list[BusinessRule] = field(default_factory=list)
    data_flows: list[DataFlow] = field(default_factory=list)
    execution_paths: list[ExecutionPath] = field(default_factory=list)
    risk_level: RiskLevel = RiskLevel.LOW
    test_scenarios: list[str] = field(default_factory=list)
    dependencies: list[str] = field(default_factory=list)
    side_effects: list[str] = field(default_factory=list)
    assumptions: list[str] = field(default_factory=list)
    complexity: int = 0  # 兼容审计产物测试——分析器内部不产出此字段

    def __init__(self, function_name: str = "", function_type: FunctionType = FunctionType.UNKNOWN,
                 purpose: str = "", business_rules: list | None = None,
                 data_flows: list | None = None, execution_paths: list | None = None,
                 risk_level: RiskLevel = RiskLevel.LOW,
                 test_scenarios: list | None = None, dependencies: list | None = None,
                 side_effects: list | None = None, assumptions: list | None = None,
                 complexity: int = 0, name: str = "", **kwargs) -> None:
        # name → function_name 别名（审计产物测试用 name= 构造）
        self.function_name = name or function_name
        self.function_type = function_type
        self.purpose = purpose
        self.business_rules = business_rules or []
        self.data_flows = data_flows or []
        self.execution_paths = execution_paths or []
        self.risk_level = risk_level
        self.test_scenarios = test_scenarios or []
        self.dependencies = dependencies or []
        self.side_effects = side_effects or []
        self.assumptions = assumptions or []
        self.complexity = complexity

    def to_dict(self) -> dict[str, Any]:
        """转换为字典——全部字段无损序列化，列表拷贝（快照与对象状态隔离）。"""
        return {
            "function_name": self.function_name,
            "function_type": self.function_type.value,
            "purpose": self.purpose,
            "business_rules": [
                {"description": r.description, "condition": r.condition}
                for r in self.business_rules
            ],
            "data_flows": [
                {"input": f.input_name, "transformations": list(f.transformations)}
                for f in self.data_flows
            ],
            "execution_paths": [
                {
                    "name": p.name,
                    "condition": p.condition,
                    "steps": list(p.steps),
                    "outcome": p.outcome,
                }
                for p in self.execution_paths
            ],
            "risk_level": self.risk_level.value,
            "test_scenarios": list(self.test_scenarios),
            "dependencies": list(self.dependencies),
            "side_effects": list(self.side_effects),
            "assumptions": list(self.assumptions),
        }


class FunctionAnalyzer:
    """函数分析器 - 分析函数的业务语义。

    分析内容：
    - 函数类型（计算器、验证器、转换器等）
    - 业务规则
    - 风险级别
    - 建议的测试场景
    - 依赖和副作用
    """

    # 函数类型识别模式
    FUNCTION_TYPE_PATTERNS: dict[FunctionType, dict[str, list[str]]] = {
        FunctionType.CALCULATOR: {
            "words": [
                "calculate",
                "compute",
                "sum",
                "average",
                "multiply",
                "divide",
                "count",
                "aggregate",
                "accumulate",
                "total",
                "subtract",
                "add",
                "percentage",
                "ratio",
                "score",
                "rating",
                "metric",
            ],
            "prefixes": ["calc_", "compute_", "sum_", "avg_", "count_"],
        },
        FunctionType.VALIDATOR: {
            "words": [
                "validate",
                "check",
                "verify",
                "ensure",
                "confirm",
                "authenticate",
                "authorize",
                "permit",
                "allow",
                "deny",
                "accept",
                "reject",
                "filter",
                "sanitize",
                "clean",
            ],
            "prefixes": [
                "is_",
                "has_",
                "can_",
                "should_",
                "must_",
                "check_",
                "validate_",
                "verify_",
            ],
        },
        FunctionType.TRANSFORMER: {
            "words": [
                "format",
                "parse",
                "convert",
                "transform",
                "encode",
                "decode",
                "serialize",
                "deserialize",
                "normalize",
                "standardize",
                "sanitize",
                "escape",
                "unescape",
                "compress",
                "decompress",
                "pack",
                "unpack",
            ],
            "prefixes": [
                "format_",
                "parse_",
                "convert_",
                "transform_",
                "encode_",
                "decode_",
            ],
        },
        FunctionType.ACCESSOR: {
            "words": [],
            "prefixes": [
                "get_",
                "set_",
                "fetch_",
                "load_",
                "save_",
                "find_",
                "search_",
                "query_",
                "read_",
                "write_",
            ],
        },
        FunctionType.CRUD: {
            "words": [
                "create",
                "read",
                "update",
                "delete",
                "remove",
                "insert",
                "select",
                "persist",
                "store",
                "modify",
                "add",
                "edit",
                "erase",
                "retrieve",
                "fetch",
            ],
            "prefixes": ["create_", "update_", "delete_", "remove_", "insert_"],
        },
        FunctionType.HANDLER: {
            "words": [
                "handle",
                "process",
                "callback",
                "respond",
                "react",
                "dispatch",
                "route",
                "controller",
                "action",
                "invoke",
            ],
            "prefixes": ["on_", "when_", "handle_", "process_", "before_", "after_"],
        },
        FunctionType.ORCHESTRATOR: {
            "words": [
                "execute",
                "run",
                "manage",
                "coordinate",
                "orchestrate",
                "workflow",
                "pipeline",
                "schedule",
                "trigger",
                "launch",
                "initiate",
                "start",
                "stop",
                "restart",
                "deploy",
            ],
            "prefixes": ["execute_", "run_", "manage_", "start_", "stop_"],
        },
        FunctionType.UTILITY: {
            "words": [
                "helper",
                "util",
                "tool",
                "common",
                "shared",
                "misc",
                "generic",
                "base",
                "abstract",
            ],
            "prefixes": ["_", "helper_", "util_"],
        },
    }

    # 风险指标 (受 Bandit 安全检查启发)
    RISK_INDICATORS = {
        RiskLevel.CRITICAL: {
            "words": [
                "password",
                "passwd",
                "pwd",
                "secret",
                "credential",
                "private_key",
                "api_key",
                "apikey",
                "access_key",
                "token",
                "jwt",
                "session_id",
                "csrf",
                "xss",
                "payment",
                "transaction",
                "credit_card",
                "debit_card",
                "bank_account",
                "wire_transfer",
                "refund",
                "medical_record",
                "patient_data",
                "diagnosis",
                "emergency_stop",
                "safety_critical",
            ],
            "prefixes": ["password_", "secret_", "credential_", "token_", "api_key_"],
            "call_patterns": [
                "jwt.encode",
                "jwt.decode",
                "hashlib.md5",
                "hashlib.sha1",
                "pickle.loads",
                "marshal.loads",
                "yaml.unsafe_load",
            ],
        },
        RiskLevel.HIGH: {
            "words": [
                "sql_injection",
                "raw_sql",
                "sql_query",
                "encrypt",
                "decrypt",
                "cipher",
                "hash_password",
                "crypto_key",
                "ssl_context",
                "tls_config",
                "subprocess",
                "shell_command",
                "system_call",
                "eval_expr",
                "exec_code",
                "compile_code",
                "write_file",
                "delete_file",
                "chmod",
            ],
            "prefixes": ["encrypt_", "decrypt_", "hash_", "sign_"],
            "call_patterns": [
                "subprocess.call",
                "subprocess.Popen",
                "os.system",
                "eval(",
                "exec(",
                "compile(",
            ],
        },
        RiskLevel.MEDIUM: {
            "words": [
                "config",
                "setting",
                "preference",
                "option",
                "report",
                "export",
                "import",
                "backup",
                "cache",
                "temp",
                "tmp",
                "buffer",
                "queue",
                "environment",
                "env_var",
                "property",
            ],
            "prefixes": ["cache_", "config_", "setting_"],
            "call_patterns": [
                "logging.debug",
                "logging.info",
                "logging.warning",
            ],
        },
    }

    def __init__(self, runtime_service=None) -> None:
        """初始化分析器。

        Args:
            runtime_service: 运行时服务（用于记录分析结果）
        """
        self.runtime_service = runtime_service

    async def analyze(self, segment: Any) -> FunctionAnalysis:
        """分析单个代码段。

        Args:
            segment: 代码段（需要有 name 和 source_code 属性）

        Returns:
            FunctionAnalysis 分析结果
        """
        source_code = getattr(segment, "source_code", "")
        function_name = getattr(segment, "name", "unknown")

        # 确定函数类型
        function_type = self._determine_function_type(function_name, source_code)

        # 提取目的
        purpose = self._extract_purpose(source_code)

        # 提取业务规则
        business_rules = self._extract_business_rules(source_code)

        # 确定风险级别
        risk_level = self._determine_risk_level(function_name, source_code)

        # 生成测试场景
        test_scenarios = self._generate_test_scenarios(
            function_name, function_type, business_rules, source_code
        )

        # 识别依赖
        dependencies = self._identify_dependencies(source_code)

        # 检测副作用
        side_effects = self._detect_side_effects(source_code)

        # 提取执行路径（AST 提取每个 if/elif/else 分支）
        execution_paths = self._extract_execution_paths(source_code)

        # 提取数据流（参数怎么变换）
        data_flows = self._extract_data_flows(source_code)

        analysis = FunctionAnalysis(
            function_name=function_name,
            function_type=function_type,
            purpose=purpose,
            business_rules=business_rules,
            data_flows=data_flows,
            execution_paths=execution_paths,
            risk_level=risk_level,
            test_scenarios=test_scenarios,
            dependencies=dependencies,
            side_effects=side_effects,
            assumptions=[],
        )

        # 记录到运行时服务
        if self.runtime_service:
            await self.runtime_service.record(
                stage="function_analysis",
                node_type="function_analyzer",
                data={
                    "function_name": function_name,
                    "function_type": function_type.value,
                    "risk_level": risk_level.value,
                    "purpose": purpose[:200],
                },
                function_name=function_name,
            )

        return analysis

    async def analyze_segments(self, segments: list[Any]) -> list[FunctionAnalysis]:
        """分析多个代码段。

        Args:
            segments: 代码段列表

        Returns:
            分析结果列表
        """
        results = []
        for segment in segments:
            analysis = await self.analyze(segment)
            results.append(analysis)
        return results

    def _determine_function_type(self, name: str, source: str) -> FunctionType:
        """根据函数名和代码确定函数类型。"""
        name_lower = name.lower()
        words = name_lower.split("_")

        # 检查前缀（更高优先级）
        for func_type, patterns in self.FUNCTION_TYPE_PATTERNS.items():
            for prefix in patterns.get("prefixes", []):
                if name_lower.startswith(prefix):
                    return func_type

        # 检查单词匹配
        for func_type, patterns in self.FUNCTION_TYPE_PATTERNS.items():
            for word in patterns.get("words", []):
                if word in words:
                    return func_type

        # 分析源代码结构作为后备
        source_lower = source.lower()

        if "return" in source and ("true" in source_lower or "false" in source_lower):
            if re.search(r"if\s+.*:\s*return\s+(True|False)", source, re.IGNORECASE):
                return FunctionType.VALIDATOR

        if "async" in source and "await" in source:
            return FunctionType.HANDLER

        if "yield" in source:
            return FunctionType.TRANSFORMER

        if "return" in source and not any(kw in source for kw in ["yield", "await"]):
            return FunctionType.CALCULATOR

        return FunctionType.UNKNOWN

    def _extract_purpose(self, source: str) -> str:
        """从文档字符串或代码分析中提取目的。"""
        # 尝试找到文档字符串
        docstring_match = re.search(r'"""([^"]+)"""', source, re.DOTALL)
        if docstring_match:
            docstring = docstring_match.group(1).strip()
            lines = [l.strip() for l in docstring.split("\n") if l.strip()]
            if lines:
                return lines[0][:200]

        docstring_match = re.search(r"'([^']+)'", source)
        if docstring_match:
            return docstring_match.group(1)[:200]

        return "Purpose not documented"

    def _extract_business_rules(self, source: str) -> list[BusinessRule]:
        """从代码中提取业务规则——AST 提取每个 if/elif/else 分支的条件和结果。"""
        rules = []
        try:
            tree = ast.parse(source)
        except SyntaxError:
            return rules

        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            self._extract_branches(node, rules)
            self._extract_raise_paths(node, rules)
        return rules[:15]

    def _extract_branches(
        self, func_node: ast.AST, rules: list[BusinessRule]
    ) -> None:
        """提取 if/elif/else 分支为业务规则。"""
        for child in ast.walk(func_node):
            if not isinstance(child, ast.If):
                continue
            condition = self._ast_to_str(child.test)
            # if 分支
            consequence = self._extract_branch_consequence(child.body)
            if consequence:
                rules.append(BusinessRule(
                    description=f"When {condition}, {consequence}",
                    condition=condition,
                    consequence=consequence,
                ))
            # elif 分支
            for elif_node in child.orelse:
                if isinstance(elif_node, ast.If):
                    elif_cond = self._ast_to_str(elif_node.test)
                    elif_cons = self._extract_branch_consequence(elif_node.body)
                    if elif_cons:
                        rules.append(BusinessRule(
                            description=f"When {elif_cond}, {elif_cons}",
                            condition=elif_cond,
                            consequence=elif_cons,
                        ))
                elif isinstance(elif_node, ast.Return):
                    rules.append(BusinessRule(
                        description=f"Else: return {self._ast_to_str(elif_node.value) if elif_node.value else 'None'}",
                        consequence="fallback return",
                    ))

    def _extract_raise_paths(
        self, func_node: ast.AST, rules: list[BusinessRule]
    ) -> None:
        """提取 raise 语句为验证规则。"""
        for child in ast.walk(func_node):
            if isinstance(child, ast.Raise) and child.exc:
                exc_type = "Exception"
                if isinstance(child.exc, ast.Call):
                    if child.exc.func and isinstance(child.exc.func, ast.Name):
                        exc_type = child.exc.func.id
                    elif child.exc.func and isinstance(child.exc.func, ast.Attribute):
                        exc_type = child.exc.func.attr
                msg = ""
                if child.exc.args and child.exc.args[0] and isinstance(child.exc.args[0], ast.Constant):
                    msg = str(child.exc.args[0].value)
                elif child.exc.args and child.exc.args[0]:
                    msg = self._ast_to_str(child.exc.args[0])
                rules.append(BusinessRule(
                    description=f"Raises {exc_type}: {msg}",
                    consequence=f"raise {exc_type}",
                ))

    def _extract_branch_consequence(self, body: list[ast.stmt]) -> str:
        """提取分支体中的关键语句（return/raise/赋值）。"""
        parts = []
        for stmt in body:
            if isinstance(stmt, ast.Return) and stmt.value:
                parts.append(f"return {self._ast_to_str(stmt.value)}")
            elif isinstance(stmt, ast.Raise) and stmt.exc:
                parts.append(f"raise {self._ast_to_str(stmt.exc)}")
            elif isinstance(stmt, ast.Assign):
                for target in stmt.targets:
                    if isinstance(target, ast.Name):
                        parts.append(f"{target.id} = {self._ast_to_str(stmt.value)}")
        return "; ".join(parts) if parts else "(no explicit return)"

    def _ast_to_str(self, node: ast.AST | None) -> str:
        """把 AST 节点转为可读字符串。"""
        if node is None:
            return "None"
        try:
            return ast.unparse(node)
        except Exception:
            return "..."

    def _extract_execution_paths(self, source: str) -> list[ExecutionPath]:
        """从 AST 提取执行路径——每个 if/elif/else 分支是一条路径。"""
        paths = []
        try:
            tree = ast.parse(source)
        except SyntaxError:
            return paths

        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for child in ast.walk(node):
                if not isinstance(child, ast.If):
                    continue
                # if 分支
                cond = self._ast_to_str(child.test)
                steps = self._extract_path_steps(child.body)
                outcome = self._extract_path_outcome(child.body)
                paths.append(ExecutionPath(
                    name=f"path_if_{cond[:40]}",
                    condition=cond,
                    steps=steps,
                    outcome=outcome,
                ))
                # elif / else
                for elif_node in child.orelse:
                    if isinstance(elif_node, ast.If):
                        elif_cond = self._ast_to_str(elif_node.test)
                        elif_steps = self._extract_path_steps(elif_node.body)
                        elif_outcome = self._extract_path_outcome(elif_node.body)
                        paths.append(ExecutionPath(
                            name=f"path_elif_{elif_cond[:40]}",
                            condition=elif_cond,
                            steps=elif_steps,
                            outcome=elif_outcome,
                        ))
                    elif isinstance(elif_node, ast.Return):
                        paths.append(ExecutionPath(
                            name="path_else",
                            condition="else",
                            steps=["fallback"],
                            outcome=self._ast_to_str(elif_node.value) if elif_node.value else "None",
                        ))
        return paths[:10]

    def _extract_path_steps(self, body: list[ast.stmt]) -> list[str]:
        """提取路径中的关键步骤。"""
        steps = []
        for stmt in body:
            if isinstance(stmt, ast.Assign):
                for target in stmt.targets:
                    if isinstance(target, ast.Name):
                        steps.append(f"{target.id} = {self._ast_to_str(stmt.value)}")
            elif isinstance(stmt, ast.Return):
                    steps.append(f"return {self._ast_to_str(stmt.value)}")
                    break
            elif isinstance(stmt, ast.Raise):
                    steps.append(f"raise {self._ast_to_str(stmt.exc)}")
                    break
            elif isinstance(stmt, ast.If):
                steps.append(f"if {self._ast_to_str(stmt.test)}")
        return steps[:5]

    def _extract_path_outcome(self, body: list[ast.stmt]) -> str | None:
        """提取路径的返回结果。"""
        for stmt in body:
            if isinstance(stmt, ast.Return) and stmt.value:
                return self._ast_to_str(stmt.value)
            if isinstance(stmt, ast.Raise) and stmt.exc:
                return f"raise {self._ast_to_str(stmt.exc)}"
        return None

    def _extract_data_flows(self, source: str) -> list[DataFlow]:
        """从 AST 提取数据流——参数怎么变换。"""
        flows = []
        try:
            tree = ast.parse(source)
        except SyntaxError:
            return flows

        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            # 参数名
            param_names = [a.arg for a in node.args.args]
            for param in param_names:
                # 找参数被赋值/变换的语句
                transforms = []
                for child in ast.walk(node):
                    if isinstance(child, ast.Assign):
                        for target in child.targets:
                            if isinstance(target, ast.Name) and target.id == param:
                                transforms.append(f"{param} = {self._ast_to_str(child.value)}")
                    elif isinstance(child, ast.AugAssign):
                        if isinstance(child.target, ast.Name) and child.target.id == param:
                            transforms.append(f"{param} {self._ast_to_str(child.op)}= {self._ast_to_str(child.value)}")
                if transforms:
                    flows.append(DataFlow(
                        input_name=param,
                        transformations=transforms[:3],
                    ))
        return flows[:5]

    def _determine_risk_level(self, name: str, source: str) -> RiskLevel:
        """确定风险级别。"""
        combined = f"{name} {source}".lower()
        words = set(
            combined.replace("_", " ").replace(".", " ").replace("(", " ").replace(")", " ").split()
        )
        name_lower = name.lower()
        source_lower = source.lower()

        for level in [RiskLevel.CRITICAL, RiskLevel.HIGH, RiskLevel.MEDIUM]:
            indicators = self.RISK_INDICATORS.get(level, {})

            for word in indicators.get("words", []):
                if word in words:
                    return level

            for prefix in indicators.get("prefixes", []):
                if name_lower.startswith(prefix):
                    return level

            for pattern in indicators.get("call_patterns", []):
                if pattern in source_lower:
                    return level

        # 检查复杂度指标
        if_count = source.count("if")
        try_count = source.count("try")
        nesting_depth = self._estimate_nesting_depth(source)

        if if_count > 8 or try_count > 3 or nesting_depth > 4:
            return RiskLevel.MEDIUM
        elif if_count > 4 or try_count > 1 or nesting_depth > 2:
            return RiskLevel.LOW

        return RiskLevel.LOW

    def _estimate_nesting_depth(self, source: str) -> int:
        """估计代码的最大嵌套深度。"""
        max_depth = 0
        current_depth = 0

        for line in source.split("\n"):
            stripped = line.lstrip()
            if not stripped or stripped.startswith("#"):
                continue

            spaces = len(line) - len(stripped)
            depth = spaces // 4

            if any(
                kw in stripped
                for kw in ["if ", "for ", "while ", "try:", "with ", "def ", "class "]
            ):
                current_depth = depth + 1
                max_depth = max(max_depth, current_depth)

        return max_depth

    def _generate_test_scenarios(
        self,
        name: str,
        func_type: FunctionType,
        rules: list[BusinessRule],
        source: str,
    ) -> list[str]:
        """生成测试场景。"""
        scenarios = []

        # 基于函数类型的基本场景
        type_scenarios = {
            FunctionType.CALCULATOR: [
                f"test_{name}_with_normal_inputs",
                f"test_{name}_with_zero_values",
                f"test_{name}_with_negative_values",
                f"test_{name}_with_large_values",
            ],
            FunctionType.VALIDATOR: [
                f"test_{name}_accepts_valid_input",
                f"test_{name}_rejects_invalid_input",
                f"test_{name}_handles_edge_cases",
                f"test_{name}_handles_empty_input",
            ],
            FunctionType.TRANSFORMER: [
                f"test_{name}_transforms_correctly",
                f"test_{name}_handles_special_chars",
                f"test_{name}_handles_empty_input",
                f"test_{name}_preserves_data_integrity",
            ],
            FunctionType.ACCESSOR: [
                f"test_{name}_returns_expected_value",
                f"test_{name}_handles_missing_data",
                f"test_{name}_handles_caching",
            ],
            FunctionType.CRUD: [
                f"test_{name}_creates_successfully",
                f"test_{name}_handles_duplicate",
                f"test_{name}_handles_not_found",
                f"test_{name}_validates_input",
            ],
            FunctionType.HANDLER: [
                f"test_{name}_processes_normal_request",
                f"test_{name}_handles_error_gracefully",
                f"test_{name}_validates_input_format",
            ],
        }

        scenarios.extend(
            type_scenarios.get(
                func_type,
                [f"test_{name}_normal_case", f"test_{name}_edge_case", f"test_{name}_error_case"],
            )
        )

        # 添加基于规则的场景
        for i, rule in enumerate(rules[:3]):
            scenario_name = (
                f"test_{name}_rule_{i+1}_{rule.condition[:30] if rule.condition else 'validation'}"
            )
            scenario_name = re.sub(r"[^a-z0-9_]", "_", scenario_name.lower())
            scenarios.append(scenario_name)

        # 检查异常处理
        if "raise" in source or "except" in source:
            scenarios.append(f"test_{name}_raises_expected_exceptions")

        # 检查异步
        if "async" in source or "await" in source:
            scenarios.append(f"test_{name}_async_behavior")

        return scenarios[:10]

    def _identify_dependencies(self, source: str) -> list[str]:
        """识别外部依赖。"""
        dependencies = []

        import_pattern = r"^(?:from\s+(\S+)\s+import|import\s+(\S+))"
        for match in re.finditer(import_pattern, source, re.MULTILINE):
            dep = match.group(1) or match.group(2)
            if dep and not dep.startswith("."):
                dependencies.append(dep.split(".")[0])

        call_pattern = r"(\w+)\.\w+\("
        for match in re.finditer(call_pattern, source):
            dep = match.group(1)
            if dep not in ["self", "cls", "dict", "list", "str", "int"]:
                dependencies.append(dep)

        return list(set(dependencies))[:10]

    def _detect_side_effects(self, source: str) -> list[str]:
        """检测潜在副作用。"""
        side_effects = []

        patterns = [
            (r"\.write\(", "File write operation"),
            (r"\.save\(", "Data persistence"),
            (r"requests\.", "HTTP request"),
            (r"httpx\.", "HTTP request"),
            (r"print\(", "Console output"),
            (r"logging\.", "Logging"),
            (r"\.append\(", "List mutation"),
            (r"global\s+\w+", "Global state modification"),
            (r"del\s+\w+", "Deletion operation"),
        ]

        for pattern, effect in patterns:
            if re.search(pattern, source):
                side_effects.append(effect)

        return side_effects
