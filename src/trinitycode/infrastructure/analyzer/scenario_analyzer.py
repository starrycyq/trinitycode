"""场景分析器 - 分析集成测试场景。

这个模块提取自 ScenarioAnalyzerNode，提供纯粹的场景分析能力。
分析代码以识别测试场景，用于集成测试。

使用示例:
    analyzer = ScenarioAnalyzer()
    scenarios = await analyzer.analyze(source_paths)
    print(len(scenarios))  # 场景数量
"""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Any


class ScenarioAnalyzer:
    """场景分析器 - 识别集成测试场景。

    分析内容：
    - 函数调用关系
    - 类方法交互
    - 数据流路径
    - 依赖注入点
    """

    def __init__(self, runtime_service=None) -> None:
        """初始化分析器。

        Args:
            runtime_service: 运行时服务（用于记录分析结果）
        """
        self.runtime_service = runtime_service

    async def analyze(self, source_paths: list[Path]) -> list[dict[str, Any]]:
        """分析源代码路径，识别测试场景。

        Args:
            source_paths: 源代码路径列表

        Returns:
            场景列表
        """
        scenarios = []

        for source_path in source_paths:
            if isinstance(source_path, str):
                source_path = Path(source_path)

            if not source_path.exists():
                continue

            if source_path.is_dir():
                path_scenarios = await self._analyze_directory(source_path)
            else:
                path_scenarios = await self._analyze_file(source_path)

            scenarios.extend(path_scenarios)

        # 记录到运行时服务
        if self.runtime_service:
            await self.runtime_service.record(
                stage="scenario_analysis",
                node_type="scenario_analyzer",
                data={
                    "total_scenarios": len(scenarios),
                    "source_paths": [str(p) for p in source_paths],
                },
            )

        return scenarios

    async def _analyze_directory(self, directory: Path) -> list[dict[str, Any]]:
        """分析目录中的所有 Python 文件。"""
        scenarios = []

        for py_file in directory.rglob("*.py"):
            if py_file.name.startswith("_"):
                continue

            file_scenarios = await self._analyze_file(py_file)
            scenarios.extend(file_scenarios)

        return scenarios

    async def _analyze_file(self, file_path: Path) -> list[dict[str, Any]]:
        """分析单个文件。"""
        scenarios = []

        try:
            with open(file_path, encoding="utf-8") as f:
                source_code = f.read()

            tree = ast.parse(source_code)

            # 类内方法（含 async）由 _analyze_class 统一登记——
            # ast.walk 会把方法也当 FunctionDef，避免同一方法重复登记（function + method 各一条）
            class_method_ids: set[int] = set()
            for node in ast.walk(tree):
                if isinstance(node, ast.ClassDef):
                    for item in node.body:
                        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                            class_method_ids.add(id(item))

            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    if id(node) in class_method_ids:
                        continue  # 类方法走 _analyze_class
                    scenario = self._analyze_function(node, source_code, file_path)
                    if scenario:
                        scenarios.append(scenario)

                elif isinstance(node, ast.ClassDef):
                    class_scenarios = self._analyze_class(node, source_code, file_path)
                    scenarios.extend(class_scenarios)

        except (FileNotFoundError, PermissionError, OSError, SyntaxError, UnicodeDecodeError):
            pass

        return scenarios

    def _analyze_function(
        self,
        node: ast.FunctionDef,
        source_code: str,
        file_path: Path,
    ) -> dict[str, Any] | None:
        """分析函数。"""
        calls = []

        for child in ast.walk(node):
            if isinstance(child, ast.Call):
                call_name = self._get_call_name(child)
                if call_name:
                    calls.append(call_name)

        has_return = any(isinstance(n, ast.Return) for n in ast.walk(node))

        # 过滤掉简单函数
        if not calls and not node.args.args and not has_return:
            return None

        return {
            "name": node.name,
            "type": "function",
            "file": str(file_path),
            "line": node.lineno,
            "calls": calls,
            "complexity": len(calls),
            "args_count": len(node.args.args),
            "has_return": has_return,
        }

    def _analyze_class(
        self,
        node: ast.ClassDef,
        source_code: str,
        file_path: Path,
    ) -> list[dict[str, Any]]:
        """分析类。"""
        scenarios = []

        for item in node.body:
            if isinstance(item, ast.FunctionDef):
                scenario = self._analyze_function(item, source_code, file_path)
                if scenario:
                    scenario["type"] = "method"
                    scenario["class"] = node.name
                    scenarios.append(scenario)

        return scenarios

    def _get_call_name(self, node: ast.Call) -> str | None:
        """获取函数调用名称。"""
        if isinstance(node.func, ast.Name):
            return node.func.id
        elif isinstance(node.func, ast.Attribute):
            return node.func.attr
        return None
