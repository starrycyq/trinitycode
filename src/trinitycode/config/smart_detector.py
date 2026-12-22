"""Smart detection and recommendation for TrinityCode.

This module provides intelligent detection of the project environment
and recommends appropriate configurations based on the detected information.
"""

from __future__ import annotations

import ast
import shutil
from pathlib import Path
from typing import Any


class SmartDetector:
    """Smart detector for project environment and recommendations."""

    def __init__(self) -> None:
        """Initialize smart detector."""
        self.detected_info: dict[str, Any] = {}

    def detect_all(self, source_paths: list[Path]) -> dict[str, Any]:
        """Detect all environment information.

        Args:
            source_paths: List of source file paths

        Returns:
            Dictionary containing all detected information
        """
        self.detected_info = {
            "project_size": self.detect_project_size(source_paths),
            "available_tools": self.detect_available_tools(),
            "system_resources": self.detect_system_resources(),
            "existing_config": self.detect_existing_config(),
        }

        return self.detected_info

    def detect_project_size(self, source_paths: list[Path]) -> dict[str, Any]:
        """Detect project size and complexity.

        Args:
            source_paths: List of source file paths

        Returns:
            Dictionary with project size information
        """
        total_lines = 0
        total_functions = 0
        total_classes = 0
        file_count = 0

        for path in source_paths:
            if not path.exists():
                continue

            if path.is_file() and path.suffix == ".py":
                file_count += 1
                lines, functions, classes = self._analyze_file(path)
                total_lines += lines
                total_functions += functions
                total_classes += classes
            elif path.is_dir():
                for py_file in path.rglob("*.py"):
                    file_count += 1
                    lines, functions, classes = self._analyze_file(py_file)
                    total_lines += lines
                    total_functions += functions
                    total_classes += classes

        # Determine project size category
        if total_lines < 1000:
            size_category = "small"
            size_description = "小型项目 (<1000行)"
        elif total_lines <= 10000:
            size_category = "medium"
            size_description = "中型项目 (1000-10000行)"
        else:
            size_category = "large"
            size_description = "大型项目 (>10000行)"

        return {
            "size_category": size_category,
            "size_description": size_description,
            "total_lines": total_lines,
            "total_functions": total_functions,
            "total_classes": total_classes,
            "file_count": file_count,
        }

    def _analyze_file(self, file_path: Path) -> tuple[int, int, int]:
        """Analyze a single Python file.

        Args:
            file_path: Path to Python file

        Returns:
            Tuple of (lines, functions, classes)
        """
        try:
            with open(file_path, encoding="utf-8") as f:
                content = f.read()

            lines = len(content.splitlines())

            tree = ast.parse(content)
            functions = 0
            classes = 0

            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    functions += 1
                elif isinstance(node, ast.ClassDef):
                    classes += 1

            return lines, functions, classes
        except (OSError, SyntaxError, UnicodeDecodeError):
            return 0, 0, 0

    def detect_available_tools(self) -> dict[str, bool]:
        """Detect available testing and analysis tools.

        Returns:
            Dictionary with tool availability
        """
        tools = {
            "pytest": shutil.which("pytest") is not None,
            "coverage": shutil.which("coverage") is not None,
            "pynguin": self._is_package_installed("pynguin"),
            "mutmut": self._is_package_installed("mutmut"),
            "bandit": self._is_package_installed("bandit"),
            "pylint": self._is_package_installed("pylint"),
            "mypy": self._is_package_installed("mypy"),
            "black": self._is_package_installed("black"),
            "ruff": self._is_package_installed("ruff"),
        }

        return tools

    # 允许检测的包名白名单
    _ALLOWED_PACKAGES = frozenset([
        "pynguin", "mutmut", "bandit", "pylint", "mypy", "black", "ruff",
        "torch", "GPUtil", "llama_cpp",
    ])

    def _is_package_installed(self, package_name: str) -> bool:
        """Check if a Python package is installed.

        使用白名单校验，只允许检测预定义的包名。
        使用 importlib.util.find_spec 而非 __import__，
        这样只检查包是否存在而不实际导入，更安全。

        Args:
            package_name: Name of the package (must be in whitelist)

        Returns:
            True if package is installed
        """
        # 白名单校验：只允许检测预定义的包
        if package_name not in self._ALLOWED_PACKAGES:
            return False
        
        try:
            import importlib.util
            spec = importlib.util.find_spec(package_name)
            return spec is not None
        except (ImportError, ModuleNotFoundError, ValueError):
            return False

    def detect_system_resources(self) -> dict[str, Any]:
        """Detect system resources.

        Returns:
            Dictionary with system resource information
        """
        import platform

        try:
            import psutil
        except ImportError:
            psutil = None

        if psutil:
            cpu_count = psutil.cpu_count(logical=True)
            memory_gb = psutil.virtual_memory().total / (1024**3)
        else:
            cpu_count = None
            memory_gb = None

        # Detect OS version accurately
        os_name = platform.system()
        if os_name == "Windows":
            # Use release() for accurate Windows version
            os_version = platform.release()
            # Map version numbers to friendly names
            if os_version == "10":
                # Windows 10/11 both have kernel version 10
                # Check build number to differentiate
                build = platform.version().split(".")[-1]
                try:
                    if int(build) >= 22000:
                        os_version = "11"
                except ValueError:
                    pass  # build 号非数字（如 "10.0" 或带后缀）——保留 release 结果
            os_name = f"Windows {os_version}"
        else:
            os_version = platform.version()

        # Detect GPU
        gpu_available = False
        gpu_info = "未检测到GPU"

        # Method 1: Check PyTorch CUDA
        try:
            import torch

            if torch.cuda.is_available():
                gpu_available = True
                gpu_count = torch.cuda.device_count()
                gpu_names = [torch.cuda.get_device_name(i) for i in range(gpu_count)]
                gpu_info = f"CUDA ({gpu_count} GPU): {', '.join(gpu_names)}"
        except (ImportError, OSError, RuntimeError, ValueError):
            # GPU 探测属 best-effort——torch 装了但 CUDA 初始化失败（驱动/依赖冲突）
            # 不应使整个 detect_system_resources 崩溃
            pass

        # Method 2: Check GPUtil
        if not gpu_available:
            try:
                import GPUtil

                gpus = GPUtil.getGPUs()
                if gpus:
                    gpu_available = True
                    gpu_info = f"GPU ({len(gpus)}): {', '.join(gpu.name for gpu in gpus)}"
            except (ImportError, OSError, ValueError, RuntimeError):
                # NVML/驱动问题会抛非 ImportError 异常——同样不应崩溃
                pass

        # Method 3: Check nvidia-smi (Windows)
        if not gpu_available:
            try:
                import subprocess

                result = subprocess.run(
                    ["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"],
                    capture_output=True,
                    text=True,
                    timeout=5,
                )
                if result.returncode == 0 and result.stdout.strip():
                    gpu_names = [line.strip() for line in result.stdout.strip().split("\n")]
                    gpu_available = True
                    gpu_info = f"GPU ({len(gpu_names)}): {', '.join(gpu_names)}"
            except (FileNotFoundError, subprocess.TimeoutExpired, PermissionError, OSError):
                # GPU 探测失败属预期情况，静默跳过
                pass

        # Method 4: Check wmic (Windows GPU detection)
        if not gpu_available and os_name.startswith("Windows"):
            try:
                import subprocess

                result = subprocess.run(
                    ["wmic", "path", "win32_VideoController", "get", "name"],
                    capture_output=True,
                    text=True,
                    timeout=5,
                )
                if result.returncode == 0 and result.stdout.strip():
                    lines = result.stdout.strip().split("\n")
                    gpu_names = [line.strip() for line in lines[1:] if line.strip()]
                    if gpu_names:
                        gpu_available = True
                        gpu_info = f"GPU ({len(gpu_names)}): {', '.join(gpu_names)}"
            except (FileNotFoundError, subprocess.TimeoutExpired, PermissionError, OSError):
                # GPU 探测失败属预期情况，静默跳过
                pass

        return {
            "os": os_name,
            "os_version": os_version,
            "python_version": platform.python_version(),
            "cpu_count": cpu_count,
            "memory_gb": round(memory_gb, 2) if memory_gb is not None else None,
            "gpu_available": gpu_available,
            "gpu_info": gpu_info,
        }

    def detect_existing_config(self) -> dict[str, Any]:
        """Detect existing TrinityCode configuration.

        Returns:
            Dictionary with existing configuration information
        """
        config_dir = Path.home() / ".trinitycode"
        env_file = Path.cwd() / ".env"

        has_config = config_dir.exists()
        has_env = env_file.exists()

        return {
            "has_config": has_config,
            "has_env": has_env,
            "config_dir": str(config_dir),
            "env_file": str(env_file),
        }

    def recommend_preset(self, source_paths: list[Path]) -> str | None:
        """Recommend a preset based on detected information.

        Args:
            source_paths: List of source file paths

        Returns:
            Recommended preset name
        """
        self.detect_all(source_paths)

        project_size = self.detected_info["project_size"]["size_category"]
        has_gpu = self.detected_info["system_resources"]["gpu_available"]

        # Recommend based on project size
        if project_size == "small":
            return "quick"
        elif project_size == "medium":
            return "comprehensive"
        else:
            # Large project
            if has_gpu:
                # Can use local models for large projects
                return "high-coverage"
            else:
                # Use comprehensive preset for large projects without GPU
                return "comprehensive"

    def recommend_llm_provider(self) -> str:
        """推荐 LLM 配置——不内置供应商，返回空字符串。

        用户自行配置 api_url + api_key + model。
        """
        return ""

    def get_recommendation_report(self, source_paths: list[Path]) -> str:
        """Generate a recommendation report.

        Args:
            source_paths: List of source file paths

        Returns:
            Formatted recommendation report
        """
        self.detect_all(source_paths)

        lines = []
        lines.append("=" * 60)
        lines.append("环境检测报告")
        lines.append("=" * 60)

        # Project size
        project = self.detected_info["project_size"]
        lines.append("\n项目规模:")
        lines.append(f"  {project['size_description']}")
        lines.append(f"  文件数: {project['file_count']}")
        lines.append(f"  代码行数: {project['total_lines']}")
        lines.append(f"  函数数: {project['total_functions']}")
        lines.append(f"  类数: {project['total_classes']}")

        # Available tools
        tools = self.detected_info["available_tools"]
        available = [name for name, available in tools.items() if available]
        lines.append("\n可用工具:")
        if available:
            for tool in available:
                lines.append(f"  ✓ {tool}")
        else:
            lines.append("  未检测到测试工具")

        # System resources
        resources = self.detected_info["system_resources"]
        lines.append("\n系统资源:")
        lines.append(f"  操作系统: {resources['os']} {resources['os_version']}")
        lines.append(f"  Python版本: {resources['python_version']}")
        lines.append(f"  CPU核心数: {resources['cpu_count']}")
        lines.append(f"  内存: {resources['memory_gb']} GB")
        lines.append(f"  GPU: {resources['gpu_info']}")

        # Existing config
        config = self.detected_info["existing_config"]
        lines.append("\n现有配置:")
        if config["has_config"]:
            lines.append(f"  ✓ 配置文件存在: {config['config_dir']}")
        else:
            lines.append("  ✗ 配置文件不存在")
        if config["has_env"]:
            lines.append(f"  ✓ 环境变量文件存在: {config['env_file']}")
        else:
            lines.append("  ✗ 环境变量文件不存在")

        # Recommendations
        lines.append("\n" + "=" * 60)
        lines.append("推荐配置")
        lines.append("=" * 60)

        recommended_preset = self.recommend_preset(source_paths)
        self.recommend_llm_provider()

        from trinitycode.config.presets import get_preset_info

        preset_info = get_preset_info(recommended_preset)

        lines.append(f"\n推荐预设: {recommended_preset}")
        if preset_info:
            lines.append(f"  名称: {preset_info['name']}")
            lines.append(f"  描述: {preset_info['description']}")

        lines.append("\nLLM 配置: 用户自行配置 api_url + api_key + model（不内置供应商）")

        lines.append("\n" + "=" * 60)

        return "\n".join(lines)
