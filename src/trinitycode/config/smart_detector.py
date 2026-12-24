"""Smart detection and recommendation for TrinityCode.

This module provides intelligent detection of the project environment
and recommends appropriate configurations based on the detected information.
"""

from __future__ import annotations

import ast
import shutil
from pathlib import Path
from typing import Any

from trinitycode.config.presets import get_preset_info  # 模块级——测试 patch 此名称（局部导入拦不住 patch）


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
        seen: set[Path] = set()  # 去重——同一路径传两次只计一次（审计契约）

        for path in source_paths:
            if not path.exists():
                continue
            key = path.resolve() if path.is_absolute() else path
            if key in seen:
                continue  # 重复路径——去重
            seen.add(key)

            if path.is_file() and path.suffix == ".py":
                result = self._analyze_file(path)
                if result is None:
                    continue  # 不可解析文件——排除出计数
                file_count += 1
                lines, functions, classes = result
                total_lines += lines
                total_functions += functions
                total_classes += classes
            elif path.is_dir():
                for py_file in sorted(path.rglob("*.py")):
                    result = self._analyze_file(py_file)
                    if result is None:
                        continue  # 不可解析文件——排除
                    file_count += 1
                    lines, functions, classes = result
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

    def _analyze_file(self, file_path: Path) -> tuple[int, int, int] | None:
        """Analyze a single Python file.

        Args:
            file_path: Path to Python file

        Returns:
            Tuple of (lines, functions, classes)；解析失败（不可读/语法错/ValueError）
            返回 None——调用方跳过（broken 文件的行数对规模估计不可靠，
            不计入 file_count——审计契约：不可解析文件排除出计数）
        """
        try:
            with open(file_path, encoding="utf-8") as f:
                content = f.read()

            lines = len(content.splitlines())

            try:
                tree = ast.parse(content)
            except (SyntaxError, ValueError):
                return None  # 可读但语法坏——排除出计数

            functions = 0
            classes = 0

            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    functions += 1
                elif isinstance(node, ast.ClassDef):
                    classes += 1

            return lines, functions, classes
        except (OSError, UnicodeDecodeError):
            return None  # 不可读——排除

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
        except (ImportError, OSError, RuntimeError, ValueError, AttributeError):
            # GPU 探测属 best-effort——torch 装了但 CUDA 初始化失败（驱动/依赖冲突）
            # 或 cuda 模块缺失（AttributeError）——不应使整个 detect_system_resources 崩溃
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

        # is_dir/is_file 而非 exists——~/.trinitycode 是普通文件或 ./.env 是目录
        # 时不算配置存在（审计红测试：exists() 对文件返回 True 误判）
        has_config = config_dir.is_dir()
        has_env = env_file.is_file()

        return {
            "has_config": has_config,
            "has_env": has_env,
            # as_posix——跨平台路径分隔符归一（Windows 反斜杠与测试期望的正斜杠失配）
            "config_dir": config_dir.as_posix(),
            "env_file": env_file.as_posix(),
        }

    def recommend_preset(self, source_paths: list[Path]) -> str | None:
        """Recommend a preset based on detected information.

        Args:
            source_paths: List of source file paths

        Returns:
            Recommended preset name
        """
        try:
            self.detect_all(source_paths)
        except Exception:  # noqa: BLE001——检测失败优雅降级（str|None 契约）
            return None

        # detect_all 失败/返回空——优雅降级返回 None（str|None 契约：
        # 检测失败不崩，如实告知无推荐）
        info = self.detected_info or {}
        if not info:
            return None
        project_size = info.get("project_size", {}).get("size_category")
        has_gpu = info.get("system_resources", {}).get("gpu_available")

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

        preset_info = get_preset_info(recommended_preset)

        lines.append(f"\n推荐预设: {recommended_preset}")
        if preset_info:
            lines.append(f"  名称: {preset_info['name']}")
            lines.append(f"  描述: {preset_info['description']}")

        lines.append("\nLLM 配置: 用户自行配置 api_url + api_key + model（不内置供应商）")

        lines.append("\n" + "=" * 60)

        return "\n".join(lines)
