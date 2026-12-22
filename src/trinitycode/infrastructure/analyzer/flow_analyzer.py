"""业务流分析器 - 分析执行路径和数据流。

这个模块提取自 BusinessFlowAnalyzerNode，提供纯粹的业务流分析能力。
分析函数的执行路径、数据转换和决策点。

使用示例:
    analyzer = BusinessFlowAnalyzer()
    flow = await analyzer.analyze(segment)
    print(flow["execution_paths"])  # 执行路径列表
    print(flow["data_flows"])      # 数据流列表
"""

from __future__ import annotations

import ast
from dataclasses import dataclass, field
from typing import Any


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


class BusinessFlowAnalyzer:
    """业务流分析器 - 分析执行路径和数据流。

    分析内容：
    - 执行路径（if/else, try/except）
    - 数据转换流程
    - 决策点
    - 异常处理路径
    """

    def __init__(self, runtime_service=None) -> None:
        """初始化分析器。

        Args:
            runtime_service: 运行时服务（用于记录分析结果）
        """
        self.runtime_service = runtime_service

    async def analyze(self, segment: Any) -> dict[str, Any]:
        """分析单个代码段。

        Args:
            segment: 代码段（需要有 name 和 source_code 属性）

        Returns:
            分析结果字典
        """
        source = getattr(segment, "source_code", "")
        name = getattr(segment, "name", "unknown")

        # 非字符串/空值源码优雅降级（与语法错误一致），不崩溃
        if not isinstance(source, str):
            return {
                "function_name": name,
                "execution_paths": [],
                "data_flows": [],
                "decision_points": [],
            }

        # 解析 AST
        try:
            tree = ast.parse(source)
        except SyntaxError:
            return {
                "function_name": name,
                "execution_paths": [],
                "data_flows": [],
                "decision_points": [],
            }

        # 提取执行路径
        execution_paths = self._extract_execution_paths(tree, name)

        # 提取数据流
        data_flows = self._extract_data_flows(tree)

        # 识别决策点
        decision_points = self._identify_decision_points(tree)

        result = {
            "function_name": name,
            "execution_paths": [
                {
                    "name": p.name,
                    "condition": p.condition,
                    "steps": p.steps,
                    "outcome": p.outcome,
                    "is_exception_path": p.is_exception_path,
                }
                for p in execution_paths
            ],
            "data_flows": [
                {
                    "input_name": df.input_name,
                    "input_type": df.input_type,
                    "transformations": df.transformations,
                    "output_name": df.output_name,
                }
                for df in data_flows
            ],
            "decision_points": decision_points,
        }

        # 记录到运行时服务
        if self.runtime_service:
            await self.runtime_service.record(
                stage="flow_analysis",
                node_type="flow_analyzer",
                data={
                    "function_name": name,
                    "execution_paths_count": len(execution_paths),
                    "data_flows_count": len(data_flows),
                    "decision_points_count": len(decision_points),
                },
                function_name=name,
            )

        return result

    async def analyze_segments(self, segments: list[Any]) -> list[dict[str, Any]]:
        """分析多个代码段。

        Args:
            segments: 代码段列表

        Returns:
            分析结果列表
        """
        results = []
        for segment in segments:
            flow = await self.analyze(segment)
            results.append(flow)
        return results

    def _extract_execution_paths(self, tree: ast.AST, func_name: str) -> list[ExecutionPath]:
        """从 AST 中提取执行路径。"""
        paths: list[ExecutionPath] = []
        seen_names: set[str] = set()

        def _unique_name(base: str) -> str:
            # 首个用原名，重名时追加序号（嵌套 if/elif 不重名）
            if base not in seen_names:
                seen_names.add(base)
                return base
            n = 2
            while f"{base}_{n}" in seen_names:
                n += 1
            seen_names.add(f"{base}_{n}")
            return f"{base}_{n}"

        def _step_name(child: ast.AST) -> str:
            if isinstance(child, ast.Return):
                val = ast.unparse(child.value) if child.value is not None else ""
                return f"return {val}" if val else "return"
            if isinstance(child, ast.Assign):
                return "assignment"
            if isinstance(child, ast.Expr):
                return f"expr:{ast.unparse(child.value)}"
            if isinstance(child, ast.If):
                return "if"
            if isinstance(child, (ast.For, ast.While)):
                return "loop"
            if isinstance(child, ast.Try):
                return "try"
            if hasattr(ast, "unparse"):
                return ast.unparse(child)
            return "stmt"

        def _walk_body(body: list[ast.AST]) -> list[str]:
            return [_step_name(c) for c in body]

        for node in ast.walk(tree):
            if isinstance(node, ast.If):
                condition = ast.unparse(node.test) if hasattr(ast, "unparse") else "condition"

                # True 路径
                true_steps = _walk_body(node.body)
                paths.append(
                    ExecutionPath(
                        name=_unique_name(f"{func_name}_if_true"),
                        condition=condition,
                        steps=true_steps,
                        outcome="return"
                        if any(isinstance(c, ast.Return) for c in node.body)
                        else "continue",
                    )
                )

                # False 路径 (else)——与 true 路径一致（Assign/Return 值都捕获）
                if node.orelse:
                    false_steps = _walk_body(node.orelse)
                    paths.append(
                        ExecutionPath(
                            name=_unique_name(f"{func_name}_if_false"),
                            condition=f"not ({condition})",
                            steps=false_steps,
                            outcome="return"
                            if any(isinstance(c, ast.Return) for c in node.orelse)
                            else "continue",
                        )
                    )

            elif isinstance(node, ast.Try):
                # 异常处理路径——except 元组类型不丢失
                for handler in node.handlers:
                    exc_type = self._exc_type_name(handler.type)
                    paths.append(
                        ExecutionPath(
                            name=f"{func_name}_except_{exc_type}",
                            condition=f"raises {exc_type}",
                            steps=["exception_handler"],
                            outcome="handled",
                            is_exception_path=True,
                        )
                    )

        return paths  # 不截断——全量返回

    def _extract_data_flows(self, tree: ast.AST) -> list[DataFlow]:
        """从 AST 中提取数据流信息——按参数隔离，只记录该参数参与的赋值。"""
        flows: list[DataFlow] = []

        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef):
                # 覆盖位置参数、仅关键字参数、仅位置参数
                arg_names = (
                    [a.arg for a in node.args.posonlyargs]
                    + [a.arg for a in node.args.args]
                    + [a.arg for a in node.args.kwonlyargs]
                )
                for arg in arg_names:
                    flow = DataFlow(input_name=arg)
                    # 只记录「该参数出现在 RHS 的赋值」，避免串味
                    for child in ast.walk(node):
                        if isinstance(child, ast.Assign):
                            target_name = None
                            for target in child.targets:
                                if isinstance(target, ast.Name):
                                    target_name = target.id
                                    break
                            if target_name and self._uses_name(child.value, arg):
                                flow.transformations.append(f"assign_to_{target_name}")
                    flows.append(flow)

        return flows  # 不截断——全量返回

    @staticmethod
    def _uses_name(node: ast.AST, name: str) -> bool:
        """递归检查 AST 节点是否使用（Load 上下文）指定名字。"""
        for n in ast.walk(node):
            if isinstance(n, ast.Name) and n.id == name and isinstance(n.ctx, ast.Load):
                return True
        return False

    @staticmethod
    def _exc_type_name(handler_type: ast.AST | None) -> str:
        """解析 except 类型——支持元组 (ValueError, TypeError)。"""
        if handler_type is None:
            return "Exception"
        if isinstance(handler_type, ast.Tuple):
            names = []
            for elt in handler_type.elts:
                if isinstance(elt, ast.Name):
                    names.append(elt.id)
                elif isinstance(elt, ast.Attribute):
                    names.append(elt.attr)
            return ",".join(names) if names else "Exception"
        if isinstance(handler_type, ast.Name):
            return handler_type.id
        if isinstance(handler_type, ast.Attribute):
            return handler_type.attr
        return "Exception"

    def _identify_decision_points(self, tree: ast.AST) -> list[dict[str, Any]]:
        """识别代码中的决策点。"""
        decision_points: list[dict[str, Any]] = []

        for node in ast.walk(tree):
            if isinstance(node, ast.If):
                condition = ast.unparse(node.test) if hasattr(ast, "unparse") else ""
                decision_points.append(
                    {
                        "type": "if",
                        "condition": condition,
                        "line": node.lineno,
                        "complexity": self._condition_complexity(node.test),
                    }
                )
            elif isinstance(node, ast.While):
                condition = ast.unparse(node.test) if hasattr(ast, "unparse") else ""
                decision_points.append(
                    {
                        "type": "loop",
                        "condition": condition,
                        "line": node.lineno,
                        "complexity": self._condition_complexity(node.test),
                    }
                )
            elif isinstance(node, ast.For):
                iterable = ast.unparse(node.iter) if hasattr(ast, "unparse") else ""
                decision_points.append(
                    {
                        "type": "iteration",
                        "condition": iterable,
                        "line": node.lineno,
                    }
                )

        return decision_points

    @staticmethod
    def _condition_complexity(test: ast.AST) -> int:
        """条件复杂度——只算条件子树（不遍历 body），反映条件复杂度而非函数体大小。"""
        try:
            return len(list(ast.walk(test)))
        except Exception:
            return 1

        return decision_points
