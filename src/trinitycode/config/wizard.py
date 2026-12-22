"""Interactive configuration wizard for TrinityCode.

This module provides an interactive wizard to help users configure TrinityCode
easily without needing to understand all the configuration parameters.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from trinitycode.core.file_security import SecureFileOperations

logger = logging.getLogger(__name__)


class ConfigWizard:
    """Interactive configuration wizard for TrinityCode."""

    def __init__(self, config_dir: Path | None = None) -> None:
        """Initialize configuration wizard.

        Args:
            config_dir: Configuration directory (default: .trinitycode in current directory)
        """
        self.config_dir = config_dir or Path.cwd() / ".trinitycode"
        self.config_file = self.config_dir / "config.json"
        self.env_file = self.config_dir / ".env"  # .env 跟随 config_dir，不污染 cwd

    def run(self) -> dict[str, Any]:
        """Run the configuration wizard.

        Returns:
            Configuration dictionary
        """
        print("\n" + "=" * 60)
        print("欢迎使用 TrinityCode 配置向导！")
        print("=" * 60)
        print("\n这个向导将帮助您快速配置 TrinityCode")
        print("您只需要回答几个简单的问题\n")

        config = {}

        # Step 1: 配置 API（不内置供应商——用户自行填写）
        config.update(self._select_api_config())

        # Step 2: 选择 Use Case
        config["use_case"] = self._select_use_case()

        # Step 3: 选择 Output Format
        config["output_format"] = self._select_output_format()

        # 保存配置
        self._save_config(config)

        # 显示下一步
        self._show_next_steps()

        return config

    def _select_api_config(self) -> dict[str, str]:
        """配置 API——不内置供应商，用户自行填写 api_url + api_key + model。

        Returns:
            {"api_url": ..., "api_key": ..., "model": ...}
        """
        print("\n" + "-" * 60)
        print("第1步：配置 LLM API（不内置供应商，请填写你的接口信息）")
        print("-" * 60)

        api_url = input("\n接口地址（OpenAI 兼容格式，如 https://api.example.com/v1/chat/completions）: ").strip()
        while not api_url:
            print("  接口地址不能为空")
            api_url = input("接口地址: ").strip()

        api_key = input("API Key: ").strip()
        while not api_key:
            print("  API Key 不能为空")
            api_key = input("API Key: ").strip()

        model = input("模型名（如 agnes-2.5-flash、deepseek-ai/DeepSeek-V4-Pro 等）: ").strip()
        while not model:
            print("  模型名不能为空")
            model = input("模型名: ").strip()

        return {"api_url": api_url, "api_key": api_key, "model": model}

    def _select_use_case(self) -> str:
        """Select use case.

        Returns:
            Selected use case name
        """
        print("\n" + "-" * 60)
        print("第2步：选择使用场景")
        print("-" * 60)
        print("\nTrinityCode 提供多种使用场景：")
        print("  [1] 快速测试     (生成基础测试，速度快)")
        print("  [2] 全面测试     (生成完整测试，覆盖率高)")
        print("  [3] 高覆盖率     (追求最高覆盖率，适合关键模块)")
        print("  [4] 调试模式     (详细输出，适合调试和优化)")

        while True:
            try:
                choice = input("\n请选择 [1-4]: ").strip()
            except EOFError:
                return "quick"  # 非交互/管道场景优雅退出（默认 quick）
            if choice == "1":
                return "quick"
            elif choice == "2":
                return "comprehensive"
            elif choice == "3":
                return "high-coverage"
            elif choice == "4":
                return "debug"
            else:
                print("无效选择，请输入 1-4")

    def _select_output_format(self) -> str:
        """Select output format.

        Returns:
            Selected output format
        """
        print("\n" + "-" * 60)
        print("第3步：选择输出格式")
        print("-" * 60)
        print("\nTrinityCode 支持多种报告格式：")
        print("  [1] HTML     (推荐，可视化，浏览器查看)")
        print("  [2] JSON     (程序化处理，适合CI/CD)")
        print("  [3] Markdown (文档友好，适合GitHub)")

        while True:
            try:
                choice = input("\n请选择 [1-3]: ").strip()
            except EOFError:
                return None  # 非交互/管道场景优雅退出
            if choice == "1":
                return "html"
            elif choice == "2":
                return "json"
            elif choice == "3":
                return "markdown"
            else:
                print("无效选择，请输入 1-3")

    def _save_config(self, config: dict[str, Any]) -> None:
        """Save configuration to files.

        Note: API keys are NOT saved to files for security.
        Users should set them via environment variables.

        Args:
            config: Configuration dictionary
        """
        print("\n" + "-" * 60)
        print("保存配置")
        print("-" * 60)

        # Create config directory if it doesn't exist
        self.config_dir.mkdir(parents=True, exist_ok=True)

        # Save to config.json (without API keys, 通过 SecureFileOperations 安全写入)
        # llm_provider 已弃用——存 api_url/model（api_key 走 .env 不入 json）
        config_data = {
            "api_url": config.get("api_url", ""),
            "model": config.get("model", ""),
            "use_case": config.get("use_case", ""),
            "output_format": config.get("output_format", ""),
        }

        # Note: API keys are NOT saved to config file for security
        # Users should set environment variables:
        # - TRINITYCODE_API_KEY（统一入口，实际保存在 .env 里）

        SecureFileOperations.safe_write_json(self.config_file, config_data)

        print(f"\n✓ 配置已保存到: {self.config_file}")

        # 保存到 .env 文件
        self._save_env_file(config)

        print(f"✓ 环境变量已保存到: {self.env_file}")

        if config.get("api_key"):
            print("\n✓ API 密钥已保存到: " + str(self.env_file))
            print("  （TRINITYCODE_API_KEY，不入 config.json）")

    def _save_env_file(self, config: dict[str, Any]) -> None:
        """Save configuration to .env file.

        api_key 只入 .env（不入 config.json）；其余配置项全量落盘。
        """
        use_case = config.get("use_case", "")
        output_format = config.get("output_format", "")

        # Get preset configuration（未知 use_case 回退 quick）
        preset_config = self._get_preset_config(use_case)

        # Build .env content
        env_lines = [
            "# TrinityCode Configuration",
            "# Generated by ConfigWizard",
            "",
            "# User configures their own api_url + api_key + model (no built-in providers)",
            "",
            f"TRINITYCODE_API_URL={config.get('api_url', '')}",
            f"TRINITYCODE_MODEL={config.get('model', '')}",
        ]

        # 向导收集的密钥落盘 .env（不入 config.json）
        if config.get("api_key"):
            env_lines.append(f"TRINITYCODE_API_KEY={config['api_key']}")

        # Add preset configuration（全部字段统一落盘，含 mutation 开关）
        env_lines.append("")
        env_lines.append("# Preset Configuration")
        env_lines.append(f"TRINITYCODE_TARGET_COVERAGE={preset_config['target_coverage']}")
        env_lines.append(f"TRINITYCODE_MAX_TEST_CASES={preset_config['max_test_cases']}")
        env_lines.append(
            f"TRINITYCODE_INCLUDE_BOUNDARY_TESTS={str(preset_config['include_boundary_tests']).lower()}"
        )
        env_lines.append(
            f"TRINITYCODE_INCLUDE_PROPERTY_BASED={str(preset_config['include_property_based']).lower()}"
        )
        env_lines.append(
            f"TRINITYCODE_INCLUDE_MUTATION_TESTING={str(preset_config['include_mutation_testing']).lower()}"
        )
        env_lines.append(f"TRINITYCODE_VALIDATE_TESTS={str(preset_config['validate_tests']).lower()}")
        env_lines.append(f"TRINITYCODE_VERBOSE={str(preset_config['verbose']).lower()}")
        env_lines.append(f"TRINITYCODE_REPORT_FORMAT={output_format}")

        # Write to .env file (通过 SecureFileOperations 安全写入，位于 config_dir)
        SecureFileOperations.safe_write(self.env_file, "\n".join(env_lines))

    def _get_preset_config(self, use_case: str) -> dict[str, Any]:
        """Get preset configuration for use case.

        Args:
            use_case: Use case name

        Returns:
            Preset configuration
        """
        presets = {
            "quick": {
                "target_coverage": 60.0,
                "max_test_cases": 5,
                "include_boundary_tests": False,
                "include_property_based": False,
                "include_mutation_testing": False,
                "validate_tests": True,
                "verbose": False,
            },
            "comprehensive": {
                "target_coverage": 85.0,
                "max_test_cases": 15,
                "include_boundary_tests": True,
                "include_property_based": True,
                "include_mutation_testing": False,
                "validate_tests": True,
                "verbose": True,
            },
            "high-coverage": {
                "target_coverage": 95.0,
                "max_test_cases": 20,
                "include_boundary_tests": True,
                "include_property_based": True,
                "include_mutation_testing": True,
                "validate_tests": True,
                "verbose": True,
            },
            "debug": {
                "target_coverage": 70.0,
                "max_test_cases": 10,
                "include_boundary_tests": True,
                "include_property_based": False,
                "include_mutation_testing": False,
                "validate_tests": True,
                "verbose": True,
            },
        }

        return presets.get(use_case, presets["quick"])

    def _show_next_steps(self) -> None:
        """Show next steps to the user."""
        print("\n" + "=" * 60)
        print("配置完成！")
        print("=" * 60)
        print("\n现在可以开始使用 TrinityCode 了：")
        print("\n  生成测试：")
        print("    python -m trinitycode generate src/trinitycode/domain/rules.py")
        print("\n  使用预设：")
        print("    python -m trinitycode generate src/trinitycode/domain/rules.py --preset quick")
        print("\n  查看帮助：")
        print("    python -m trinitycode --help")
        print("\n  重新配置：")
        print("    python -m trinitycode config")
        print("\n" + "=" * 60 + "\n")

    def load_config(self) -> dict[str, Any] | None:
        """Load existing configuration.

        Returns:
            Configuration dictionary or None if not found
        """
        if not self.config_file.exists():
            return None

        try:
            content = SecureFileOperations.safe_read(self.config_file)
            data = json.loads(content)
            if not isinstance(data, dict):
                logger.warning(f"配置文件内容非 dict: {self.config_file}")
                return None
            return data
        except (OSError, json.JSONDecodeError) as e:
            logger.warning(f"无法加载配置文件 {self.config_file}: {e}")
            return None

    def has_config(self) -> bool:
        """Check if configuration exists.

        只认 config.json（与 load_config 一致）——无关 .env 不误报。
        """
        return self.config_file.exists()
