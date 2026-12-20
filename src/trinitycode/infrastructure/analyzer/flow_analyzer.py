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


@dataclass
class DataFlow:
    """数据流。"""

    input_name: str
    input_type: str | None = None
    transformations: list[str] = field(default_factory=list)
    output_name: str | None = None
    output_type: str | None = None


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
        paths = []

        for node in ast.walk(tree):
            if isinstance(node, ast.If):
                # 提取 if-else 路径
                condition = ast.unparse(node.test) if hasattr(ast, "unparse") else "condition"

                # True 路径
                true_steps = []
                for child in node.body:
                    if isinstance(child, ast.Return):
                        if child.value is not None:
                            val = (
                                ast.unparse(child.value)
                                if hasattr(ast, "unparse")
                                else ""
                            )
                            true_steps.append(f"return {val}")
                        else:
                            true_steps.append("return")
                    elif isinstance(child, ast.Assign):
                        true_steps.append("assignment")

                paths.append(
                    ExecutionPath(
                        name=f"{func_name}_if_true",
                        condition=condition,
                        steps=true_steps,
                        outcome="return"
                        if any(isinstance(c, ast.Return) for c in node.body)
                        else "continue",
                    )
                )

                # False 路径 (else)
                if node.orelse:
                    false_steps = []
                    for child in node.orelse:
                        if isinstance(child, ast.Return):
                            false_steps.append("return")

                    paths.append(
                        ExecutionPath(
                            name=f"{func_name}_if_false",
                            condition=f"not ({condition})",
                            steps=false_steps,
                            outcome="return"
                            if any(isinstance(c, ast.Return) for c in node.orelse)
                            else "continue",
                        )
                    )

            elif isinstance(node, ast.Try):
                # 异常处理路径
                for handler in node.handlers:
                    exc_type = (
                        handler.type.id
                        if handler.type and hasattr(handler.type, "id")
                        else "Exception"
                    )
                    paths.append(
                        ExecutionPath(
                            name=f"{func_name}_except_{exc_type}",
                            condition=f"raises {exc_type}",
                            steps=["exception_handler"],
                            outcome="handled",
                            is_exception_path=True,
                        )
                    )

        return paths[:5]  # 限制路径数量

    def _extract_data_flows(self, tree: ast.AST) -> list[DataFlow]:
        """从 AST 中提取数据流信息。"""
        flows = []

        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef):
                for arg in node.args.args:
                    flow = DataFlow(
                        input_name=arg.arg,
                        input_type=arg.annotation.id
                        if arg.annotation and hasattr(arg.annotation, "id")
                        else None,
                    )

                    # 跟踪转换
                    for child in ast.walk(node):
                        if isinstance(child, ast.Assign):
                            for target in child.targets:
                                if isinstance(target, ast.Name):
                                    flow.transformations.append(f"assign_to_{target.id}")

                    flows.append(flow)

        return flows[:5]  # 限制数据流数量

    def _identify_decision_points(self, tree: ast.AST) -> list[dict[str, Any]]:
        """识别代码中的决策点。"""
        decision_points = []

        for node in ast.walk(tree):
            if isinstance(node, ast.If):
                condition = ast.unparse(node.test) if hasattr(ast, "unparse") else ""
                decision_points.append(
                    {
                        "type": "if",
                        "condition": condition,
                        "line": node.lineno,
                        "complexity": len(list(ast.walk(node))) // 10 + 1,
                    }
                )
            elif isinstance(node, ast.While):
                decision_points.append(
                    {
                        "type": "loop",
                        "condition": ast.unparse(node.test) if hasattr(ast, "unparse") else "",
                        "line": node.lineno,
                    }
                )
            elif isinstance(node, ast.For):
                decision_points.append(
                    {
                        "type": "iteration",
                        "line": node.lineno,
                    }
                )

        return decision_points
