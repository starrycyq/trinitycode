"""Domain models for TrinityCode v3.2.0.

This module contains all domain models used throughout the application.
All models are designed with:
- Complete type annotations
- Validation logic
- Serialization/deserialization support
- Clear separation of concerns
"""

from __future__ import annotations

import ast
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any


class StrategyType(str, Enum):
    """Test generation strategy types."""

    BASIC = "basic"
    STRUCTURED = "structured"
    COMPREHENSIVE = "comprehensive"

    def __str__(self) -> str:
        return self.value


class Priority(str, Enum):
    """Testing priority levels."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"

    def __str__(self) -> str:
        return self.value


class Paradigm(str, Enum):
    """Programming paradigms."""

    OOP = "oop"
    FUNCTIONAL = "functional"
    MIXED = "mixed"

    def __str__(self) -> str:
        return self.value


class NamingConvention(str, Enum):
    """Naming conventions."""

    SNAKE_CASE = "snake_case"
    CAMEL_CASE = "camel_case"
    PASCAL_CASE = "pascal_case"

    def __str__(self) -> str:
        return self.value


class TestPattern(str, Enum):
    __test__ = False  # pytest 收集抑制：数据类非测试
    """Test patterns."""

    PYTEST = "pytest"
    UNTEST = "unittest"

    def __str__(self) -> str:
        return self.value


class ImportStyle(str, Enum):
    """Import styles."""

    ABSOLUTE = "absolute"
    RELATIVE = "relative"

    def __str__(self) -> str:
        return self.value


class DocstringStyle(str, Enum):
    """Docstring styles."""

    GOOGLE = "google"
    NUMPY = "numpy"
    SPHINX = "sphinx"

    def __str__(self) -> str:
        return self.value


@dataclass
class CodeSegment:
    """Code segment - basic unit for test generation.

    Represents a function or method that needs test coverage.
    """

    file: Path
    name: str
    start_line: int
    end_line: int
    node: ast.AST | None = None  # Optional: may not be available after deserialization

    class_name: str | None = None
    is_method: bool = False
    is_property: bool = False
    is_staticmethod: bool = False
    is_classmethod: bool = False

    missing_lines: set[int] = field(default_factory=set)
    missing_branches: set[tuple[int, int]] = field(default_factory=set)
    covered_lines: set[int] = field(default_factory=set)

    cyclomatic_complexity: int = 0
    cognitive_complexity: int = 0
    maintainability_index: float = 0.0

    source_code: str = ""
    generation_history: dict[str, Any] = field(default_factory=dict)  # 保存生成历史，用于失败分析
    validation_errors: list[str] = field(
        default_factory=list
    )  # 验证错误列表，用于测试生成过程中的错误记录

    def __post_init__(self) -> None:
        """Validate data after initialization."""
        if not self.name:
            raise ValueError("name 不能为空")
        if self.file is None:
            raise ValueError("file 不能为 None")
        # Validate line numbers
        if self.start_line < 1:
            raise ValueError(f"start_line must be >= 1, got {self.start_line}")
        if self.end_line < self.start_line:
            raise ValueError(
                f"end_line ({self.end_line}) must be >= start_line ({self.start_line})"
            )
        # Validate complexity scores
        if isinstance(self.cyclomatic_complexity, int) and not isinstance(self.cyclomatic_complexity, bool) and self.cyclomatic_complexity < 0:
            raise ValueError(
                f"cyclomatic_complexity must be >= 0, got {self.cyclomatic_complexity}"
            )
        if isinstance(self.cognitive_complexity, int) and not isinstance(self.cognitive_complexity, bool) and self.cognitive_complexity < 0:
            raise ValueError(f"cognitive_complexity must be >= 0, got {self.cognitive_complexity}")
        # Validate maintainability index (0-100 range)——None 先拦（否则 TypeError）
        if self.maintainability_index is None or not 0 <= self.maintainability_index <= 100:
            raise ValueError(
                f"maintainability_index 必须在 [0, 100]，got {self.maintainability_index!r}"
            )

    @property
    def difficulty_score(self) -> float:
        """Calculate coverage difficulty score.

        Higher score = harder to cover = prioritize testing.
        """
        return (
            len(self.missing_branches) * 2.0
            + len(self.missing_lines) * 0.5
            + self.cyclomatic_complexity * 1.5
            + self.cognitive_complexity * 0.8
            + ((100 - self.maintainability_index) * 0.2)  # MI=0 → 满惩罚 20.0（不跳过）
        )

    @property
    def coverage_percentage(self) -> float:
        """Calculate coverage percentage for this segment.

        范围外的 covered_lines 不计入（覆盖行必须在 [start, end] 内——
        否则范围外行会虚高覆盖率）。
        """
        total_lines = self.end_line - self.start_line + 1
        if total_lines <= 0:
            return 0.0
        in_range = {l for l in self.covered_lines if self.start_line <= l <= self.end_line}
        covered = len(in_range)
        return (covered / total_lines) * 100

    @property
    def is_fully_covered(self) -> bool:
        """Check if segment is fully covered——范围内 missing_lines/missing_branches 非空或覆盖率不足不算全覆。"""
        in_range_missing = {l for l in self.missing_lines if self.start_line <= l <= self.end_line}
        return not in_range_missing and not self.missing_branches and self.coverage_percentage >= 100.0

    def get_excerpt(self, context_lines: int = 5) -> str:
        """Get code snippet for prompt."""
        if not isinstance(context_lines, int) or isinstance(context_lines, bool) or context_lines < 0:
            raise ValueError(f"context_lines 必须是非负整数，实际 {context_lines!r}")
        if not self.source_code:
            return ""
        lines = self.source_code.split("\n")
        start = max(0, self.start_line - context_lines - 1)
        end = min(len(lines), self.end_line + context_lines)
        return "\n".join(lines[start:end])

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary."""
        return {
            "file": str(self.file),
            "name": self.name,
            "start_line": self.start_line,
            "end_line": self.end_line,
            "class_name": self.class_name,
            "is_method": self.is_method,
            "is_property": self.is_property,
            "is_staticmethod": self.is_staticmethod,
            "is_classmethod": self.is_classmethod,
            "missing_lines": list(self.missing_lines),
            "missing_branches": list(self.missing_branches),
            "covered_lines": list(self.covered_lines),
            "cyclomatic_complexity": self.cyclomatic_complexity,
            "cognitive_complexity": self.cognitive_complexity,
            "maintainability_index": self.maintainability_index,
            "source_code": self.source_code,
            "difficulty_score": self.difficulty_score,
            "coverage_percentage": self.coverage_percentage,
            "is_fully_covered": self.is_fully_covered,  # 序列化不丢字段
            "validation_errors": list(self.validation_errors),  # 独立副本——不别名
            "generation_history": dict(self.generation_history),  # 独立副本
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> CodeSegment:
        """Create from dictionary.

        Note: The AST node may not be restored from serialization.
        If source_code is available and valid, attempt to parse it.
        """
        # 必填键校验——缺失时明确报错（不 KeyError 裸抛）
        for key in ("file", "name", "start_line", "end_line"):
            if key not in data:
                raise ValueError(f"CodeSegment.from_dict 缺少必填键: {key!r}")

        # Try to restore AST node from source code
        node = None
        source_code = data.get("source_code", "")
        if source_code:
            try:
                parsed = ast.parse(source_code)
                if parsed.body:
                    # 只匹配同名定义——不匹配就不挂节点（fallback 到
                    # body[0] 会挂上无关节点，审计产物发现的真 bug）
                    for item in parsed.body:
                        if isinstance(item, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
                            if item.name == data["name"]:
                                node = item
                                break
            except (SyntaxError, ValueError):
                # Invalid source code, node remains None
                pass

        return cls(
            file=Path(data["file"]),
            name=data["name"],
            start_line=data["start_line"],
            end_line=data["end_line"],
            node=node,
            class_name=data.get("class_name"),
            is_method=data.get("is_method", False),
            is_property=data.get("is_property", False),
            is_staticmethod=data.get("is_staticmethod", False),
            is_classmethod=data.get("is_classmethod", False),
            missing_lines=set(data.get("missing_lines", [])),
            missing_branches={
                tuple(b) if isinstance(b, list) else b
                for b in data.get("missing_branches", [])
            },  # json 往返：tuple→list→tuple
            covered_lines=set(data.get("covered_lines", [])),
            cyclomatic_complexity=data.get("cyclomatic_complexity", 0),
            cognitive_complexity=data.get("cognitive_complexity", 0),
            maintainability_index=data.get("maintainability_index", 0.0),
            source_code=source_code,
            validation_errors=list(data.get("validation_errors", [])),  # 独立副本
            generation_history=dict(data.get("generation_history", {})),  # 独立副本——不别名 data dict
        )


@dataclass
class CoverageReport:
    """Coverage report from test execution."""

    total_lines: int = 0
    covered_lines: int = 0
    total_branches: int = 0
    covered_branches: int = 0

    file_coverage: dict[Path, dict[str, Any]] = field(default_factory=dict)

    tests_run: int = 0
    tests_passed: int = 0
    tests_failed: int = 0
    tests_skipped: int = 0

    timestamp: datetime = field(default_factory=datetime.now)

    def __post_init__(self) -> None:
        """构造校验——负数计数与 covered > total 都是非法状态（自审计产物发现）。"""
        for name in ("total_lines", "covered_lines", "total_branches",
                     "covered_branches", "tests_run", "tests_passed",
                     "tests_failed", "tests_skipped"):
            value = getattr(self, name)
            if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                raise ValueError(f"{name} 必须是非负整数，实际 {value!r}")
        if self.covered_lines > self.total_lines:
            raise ValueError(
                f"covered_lines({self.covered_lines}) 不能超过 total_lines({self.total_lines})")
        if self.covered_branches > self.total_branches:
            raise ValueError(
                f"covered_branches({self.covered_branches}) 不能超过 "
                f"total_branches({self.total_branches})")
        # 结果一致性：tests_run 必须等于 passed+failed+skipped（精确不变式）
        # passed>run 先检（消息点名 tests_passed）——再精确不变式
        if self.tests_passed > self.tests_run:
            raise ValueError(
                f"tests_passed({self.tests_passed}) 不能超过 tests_run({self.tests_run})")
        if self.tests_run != self.tests_passed + self.tests_failed + self.tests_skipped:
            raise ValueError(
                f"tests_run({self.tests_run}) 必须等于 passed+failed+skipped"
                f"({self.tests_passed + self.tests_failed + self.tests_skipped})")
        if self.tests_passed > self.tests_run:
            raise ValueError(
                f"tests_passed({self.tests_passed}) 不能超过 tests_run({self.tests_run})")

    @property
    def line_coverage(self) -> float:
        """Line coverage percentage."""
        if self.total_lines == 0:
            return 0.0
        return self.covered_lines / self.total_lines * 100

    @property
    def branch_coverage(self) -> float:
        """Branch coverage percentage."""
        if self.total_branches == 0:
            return 0.0
        return self.covered_branches / self.total_branches * 100

    @property
    def overall_coverage(self) -> float:
        """Overall coverage (weighted average of line and branch).

        恒定加权（0.6 行 + 0.4 分支）——分支为 0 时也是加权平均
        （不是直接返回行覆盖率——文档契约）。
        """
        return self.line_coverage * 0.6 + self.branch_coverage * 0.4

    @property
    def success_rate(self) -> float:
        """Test success rate."""
        if self.tests_run == 0:
            return 0.0
        return (self.tests_passed / self.tests_run) * 100

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary."""
        return {
            "total_lines": self.total_lines,
            "covered_lines": self.covered_lines,
            "total_branches": self.total_branches,
            "covered_branches": self.covered_branches,
            "file_coverage": {
                (str(k) if isinstance(k, str) else k.as_posix()): v
                for k, v in self.file_coverage.items()
            },
            "tests_run": self.tests_run,
            "tests_passed": self.tests_passed,
            "tests_failed": self.tests_failed,
            "tests_skipped": self.tests_skipped,
            "line_coverage": self.line_coverage,
            "branch_coverage": self.branch_coverage,
            "overall_coverage": self.overall_coverage,
            "success_rate": self.success_rate,
            "timestamp": self.timestamp.isoformat(),
        }


@dataclass
class TestResult:
    __test__ = False  # pytest 收集抑制：数据类非测试
    """Result of test generation."""

    test_file: str
    function_name: str
    test_count: int = 0
    passed: int = 0
    failed: int = 0
    coverage: float = 0.0
    success: bool = True
    test_code: str = ""
    error: str | None = None
    execution_time: float = 0.0
    timestamp: datetime = field(default_factory=datetime.now)

    def __post_init__(self) -> None:
        """构造校验——负数计数/覆盖率越界是非法状态（自审计产物发现）。"""
        for name in ("test_count", "passed", "failed"):
            value = getattr(self, name)
            if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                raise ValueError(f"{name} 必须是非负整数，实际 {value!r}")
        if self.passed + self.failed > self.test_count:
            raise ValueError(
                f"passed({self.passed}) + failed({self.failed}) 不能超过 test_count({self.test_count})")
        if not (0.0 <= self.coverage <= 100.0):
            raise ValueError(f"coverage 必须在 [0,100]，实际 {self.coverage!r}")
        # failed>0 时 success 强转 False（反射失败——不 raise，修正状态）
        if self.failed > 0 and self.success:
            self.success = False
        # success=True 必须真的全过（passed==test_count）——下界不变量
        if self.success and self.failed == 0 and self.passed != self.test_count:
            raise ValueError(
                f"success=True 时 passed({self.passed}) 必须等于 test_count({self.test_count})")
        # error 非 None 时 success 必须为 False
        if self.error is not None and self.success:
            raise ValueError("error 非 None 时 success 必须为 False")

    @property
    def has_new_coverage(self) -> bool:
        """Check if test added new coverage."""
        return self.coverage > 0

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary."""
        return {
            "test_file": self.test_file,
            "function_name": self.function_name,
            "test_count": self.test_count,
            "passed": self.passed,
            "failed": self.failed,
            "coverage": self.coverage,
            "success": self.success,
            "test_code": self.test_code,
            "error": self.error,
            "execution_time": self.execution_time,
            "timestamp": self.timestamp.isoformat(),
        }


@dataclass
class GenerationResult:
    """Result of test generation process."""

    tests: list[Path] = field(default_factory=list)
    initial_coverage: float = 0.0
    final_coverage: float = 0.0
    mutation_score: float | None = None
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    total_tests_generated: int = 0
    total_tests_passed: int = 0
    total_tests_failed: int = 0
    execution_time: float = 0.0
    timestamp: datetime = field(default_factory=datetime.now)

    def __post_init__(self) -> None:
        """构造校验——负数计数与覆盖率越界是非法状态（自审计产物发现）。"""
        for name in ("total_tests_generated", "total_tests_passed", "total_tests_failed"):
            value = getattr(self, name)
            if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                raise ValueError(f"{name} 必须是非负整数，实际 {value!r}")
        for name in ("initial_coverage", "final_coverage"):
            if not (0.0 <= getattr(self, name) <= 100.0):
                raise ValueError(f"{name} 必须在 [0,100]，实际 {getattr(self, name)!r}")
        # mutation_score [0,100]；execution_time 非负
        if self.mutation_score is not None and not (0.0 <= self.mutation_score <= 100.0):
            raise ValueError(f"mutation_score 必须在 [0,100]，实际 {self.mutation_score!r}")
        if self.execution_time < 0:
            raise ValueError(f"execution_time 不能为负，实际 {self.execution_time!r}")

    @property
    def coverage_improvement(self) -> float:
        """Coverage improvement in percentage points."""
        return self.final_coverage - self.initial_coverage

    @property
    def success_rate(self) -> float:
        """Test success rate——封顶 100（passed 超过 generated 时不越界）。"""
        if self.total_tests_generated == 0:
            return 0.0
        return min(100.0, (self.total_tests_passed / self.total_tests_generated) * 100)

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary."""
        return {
            "tests": [str(t) for t in self.tests],
            "initial_coverage": self.initial_coverage,
            "final_coverage": self.final_coverage,
            "coverage_improvement": self.coverage_improvement,
            "mutation_score": self.mutation_score,
            "errors": list(self.errors),  # 独立副本
            "warnings": list(self.warnings),  # 独立副本
            "total_tests_generated": self.total_tests_generated,
            "total_tests_passed": self.total_tests_passed,
            "total_tests_failed": self.total_tests_failed,
            "success_rate": self.success_rate,
            "execution_time": self.execution_time,
            "timestamp": self.timestamp.isoformat(),
        }


@dataclass
class DesignStyle:
    """Detected design style of a project."""

    paradigm: Paradigm = Paradigm.MIXED
    paradigm_confidence: float = 0.0

    naming_convention: NamingConvention = NamingConvention.SNAKE_CASE
    naming_confidence: float = 0.0

    test_pattern: TestPattern = TestPattern.PYTEST
    test_pattern_confidence: float = 0.0

    import_style: ImportStyle = ImportStyle.ABSOLUTE
    import_style_confidence: float = 0.0

    docstring_style: DocstringStyle = DocstringStyle.GOOGLE
    docstring_style_confidence: float = 0.0

    use_type_hints: bool = False
    type_hints_confidence: float = 0.0

    use_dataclasses: bool = False
    use_pydantic: bool = False

    class_count: int = 0
    function_count: int = 0
    method_count: int = 0

    avg_function_length: float = 0.0
    avg_class_length: float = 0.0

    sample_patterns: dict[str, list[str]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        """Validate data after initialization."""
        # 置信度 [0,1]（六个维度）
        for name in ("paradigm_confidence", "naming_confidence",
                     "test_pattern_confidence", "import_style_confidence",
                     "docstring_style_confidence", "type_hints_confidence"):
            if not 0.0 <= getattr(self, name) <= 1.0:
                raise ValueError(f"{name} 必须在 [0,1]，实际 {getattr(self, name)!r}")

    @property
    def is_oop_heavy(self) -> bool:
        """Check if project is OOP-heavy."""
        return self.paradigm == Paradigm.OOP and self.paradigm_confidence > 0.6

    @property
    def is_functional_heavy(self) -> bool:
        """Check if project is functional-heavy."""
        return self.paradigm == Paradigm.FUNCTIONAL and self.paradigm_confidence > 0.6

    @property
    def test_function_prefix(self) -> str:
        """Get test function prefix."""
        return "test_"

    @property
    def test_class_prefix(self) -> str | None:
        """Get test class prefix."""
        if self.is_oop_heavy:
            return "Test"
        return None

    def to_prompt_context(self) -> str:
        """Generate prompt context based on detected style."""
        parts = []

        if self.is_oop_heavy:
            parts.append("- Use object-oriented style: create test classes with methods")
            parts.append("- Test classes should be named 'Test{Feature}'")
            parts.append("- Use self for instance methods")

        if self.is_functional_heavy:
            parts.append("- Use functional style: create test functions")
            parts.append("- Test functions should be named 'test_{feature}_{case}'")

        if self.use_type_hints:
            parts.append("- Include type hints in test functions")

        # 命名约定与导入风格也是检测风格——prompt context 应反映全部检测维度
        if self.naming_confidence > 0:
            parts.append(f"- Naming convention: {self.naming_convention} (confidence {self.naming_confidence:.2f})")
        if self.import_style_confidence > 0:
            parts.append(f"- Import style: {self.import_style} (confidence {self.import_style_confidence:.2f})")

        if self.docstring_style == DocstringStyle.GOOGLE:
            parts.append("- Use Google-style docstrings")
        elif self.docstring_style == DocstringStyle.NUMPY:
            parts.append("- Use NumPy-style docstrings")
        elif self.docstring_style == DocstringStyle.SPHINX:
            parts.append("- Use Sphinx-style docstrings")

        return "\n".join(parts)

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary."""
        return {
            "paradigm": self.paradigm.value,
            "paradigm_confidence": self.paradigm_confidence,
            "naming_convention": self.naming_convention.value,
            "naming_confidence": self.naming_confidence,
            "test_pattern": self.test_pattern.value,
            "test_pattern_confidence": self.test_pattern_confidence,
            "import_style": self.import_style.value,
            "import_style_confidence": self.import_style_confidence,
            "docstring_style": self.docstring_style.value,
            "docstring_style_confidence": self.docstring_style_confidence,
            "use_type_hints": self.use_type_hints,
            "type_hints_confidence": self.type_hints_confidence,
            "use_dataclasses": self.use_dataclasses,
            "use_pydantic": self.use_pydantic,
            "class_count": self.class_count,
            "function_count": self.function_count,
            "method_count": self.method_count,
            "avg_function_length": self.avg_function_length,
            "avg_class_length": self.avg_class_length,
            "sample_patterns": {k: list(v) for k, v in self.sample_patterns.items()},  # 拷贝——不泄漏可变状态
        }


@dataclass
class ComplexityMetrics:
    """Complexity metrics for a code segment."""

    cyclomatic: int = 0
    cognitive: int = 0
    halstead_volume: float = 0.0
    halstead_difficulty: float = 0.0
    halstead_effort: float = 0.0
    maintainability_index: float = 0.0
    lines_of_code: int = 0
    comment_ratio: float = 0.0
    priority: Priority = Priority.LOW

    def __post_init__(self) -> None:
        """Validate data after initialization."""
        # NaN/inf 防护——float('nan') 的比较全 False，裸 >= 0 拦不住
        import math
        for name in ("halstead_volume", "halstead_difficulty", "halstead_effort"):
            v = getattr(self, name)
            if v != v or math.isinf(v):  # NaN 或 inf
                raise ValueError(f"{name} 必须 >= 0（NaN/inf 非法），实际 {v!r}")
        # Validate non-negative metrics
        if self.cyclomatic < 0:
            raise ValueError(f"cyclomatic must be >= 0, got {self.cyclomatic}")
        if self.cognitive < 0:
            raise ValueError(f"cognitive must be >= 0, got {self.cognitive}")
        if self.halstead_volume < 0:
            raise ValueError(f"halstead_volume must be >= 0, got {self.halstead_volume}")
        if self.halstead_difficulty < 0:
            raise ValueError(f"halstead_difficulty must be >= 0, got {self.halstead_difficulty}")
        if self.halstead_effort < 0:
            raise ValueError(f"halstead_effort must be >= 0, got {self.halstead_effort}")
        if self.lines_of_code < 0:
            raise ValueError(f"lines_of_code must be >= 0, got {self.lines_of_code}")
        # Validate percentage values
        if not 0 <= self.maintainability_index <= 100:
            raise ValueError(
                f"maintainability_index must be in range [0, 100], got {self.maintainability_index}"
            )
        if not 0 <= self.comment_ratio <= 1:
            raise ValueError(f"comment_ratio must be in range [0, 1], got {self.comment_ratio}")

    @property
    def combined_score(self) -> float:
        """Calculate combined complexity score.

        包含全部数值指标（halstead_volume/lines_of_code 也计入——
        “combined” 应反映所有已校验指标）。
        """
        return (
            self.cyclomatic * 1.5
            + self.cognitive * 0.8
            + self.halstead_volume * 0.01
            + self.halstead_difficulty * 0.5
            + self.lines_of_code * 0.05
            + (100 - self.maintainability_index) * 0.3
        )

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary."""
        return {
            "cyclomatic": self.cyclomatic,
            "cognitive": self.cognitive,
            "halstead_volume": self.halstead_volume,
            "halstead_difficulty": self.halstead_difficulty,
            "halstead_effort": self.halstead_effort,
            "maintainability_index": self.maintainability_index,
            "lines_of_code": self.lines_of_code,
            "comment_ratio": self.comment_ratio,
            "combined_score": self.combined_score,
            "priority": self.priority.value,
        }


@dataclass
class TestStrategy:
    __test__ = False  # pytest 收集抑制：数据类非测试
    """Test generation strategy for a code segment."""

    strategy_type: StrategyType
    priority: Priority
    confidence: float

    include_boundary_tests: bool = False
    include_property_based: bool = False
    include_mutation_testing: bool = False

    max_test_cases: int = 10
    temperature: float = 0.2

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary."""
        return {
            "strategy_type": self.strategy_type.value,
            "priority": self.priority.value,
            "confidence": self.confidence,
            "include_boundary_tests": self.include_boundary_tests,
            "include_property_based": self.include_property_based,
            "include_mutation_testing": self.include_mutation_testing,
            "max_test_cases": self.max_test_cases,
            "temperature": self.temperature,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> TestStrategy:
        """Create from dictionary."""
        confidence = data["confidence"]
        if not (0.0 <= confidence <= 1.0):
            raise ValueError(f"confidence 必须在 [0,1]，实际 {confidence!r}")
        max_test_cases = data.get("max_test_cases", 10)
        if not isinstance(max_test_cases, int) or isinstance(max_test_cases, bool) or max_test_cases <= 0:
            raise ValueError(f"max_test_cases 必须是正整数，实际 {max_test_cases!r}")
        return cls(
            strategy_type=StrategyType(data["strategy_type"]),
            priority=Priority(data["priority"]),
            confidence=data["confidence"],
            include_boundary_tests=data.get("include_boundary_tests", False),
            include_property_based=data.get("include_property_based", False),
            include_mutation_testing=data.get("include_mutation_testing", False),
            max_test_cases=data.get("max_test_cases", 10),
            temperature=data.get("temperature", 0.2),
        )
