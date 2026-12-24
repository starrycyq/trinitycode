"""Simplified configuration wizard for TrinityCode v3.0.

This module provides a simple 3-step wizard:
1. Configure API key
2. Select project (auto-detect or manual)
3. Start testing
"""

from __future__ import annotations

import json
import os
import stat
from pathlib import Path
from typing import Any

from trinitycode.core.file_security import SecureFileOperations


def _unquote(value: str) -> str:
    """去掉 .env 值的首尾成对引号（KEY=\"value\" → value）。"""
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
        return value[1:-1]
    return value


class SimpleConfigWizard:
    """Simplified configuration wizard for TrinityCode."""

    def __init__(self, config_dir: Path | None = None) -> None:
        """Initialize simplified configuration wizard.

        Args:
            config_dir: Configuration directory (default: .trinitycode in current directory)
        """
        self.config_dir = config_dir or Path.cwd() / ".trinitycode"
        self.config_file = self.config_dir / "config.json"
        self.env_file = self.config_dir / ".env"  # .env 与 config.json 同置于 config_dir

    def run(self) -> dict[str, Any]:
        """Run the simplified configuration wizard.

        Returns:
            Configuration dictionary
        """
        print("\n" + "=" * 60)
        print("TrinityCode v3.0 快速配置")
        print("=" * 60)
        print("\n只需3步，即可开始生成测试！\n")

        config = {}

        # Step 1: 配置 API（不内置供应商）
        config.update(self._configure_api())

        # Step 2: 选择项目
        config["project_path"] = self._select_project()

        # Step 3: 选择测试模式
        config["test_mode"] = self._select_test_mode()

        # 保存配置
        self._save_config(config)

        # Show next steps
        self._show_next_steps(config)

        return config

    def _configure_api(self) -> dict[str, str]:
        """配置 API——不内置供应商，用户自行填写。

        Returns:
            {"api_url": ..., "api_key": ..., "model": ...}
        """
        print("-" * 60)
        print("第1步：配置 API（不内置供应商，请填写你的接口信息）")
        print("-" * 60)
        print("\nTrinityCode 需要 LLM API 来生成测试")
        print("请填写你的接口地址、API Key 和模型名\n")

        # 检查是否已有配置
        existing = self._get_existing_api()
        if existing:
            print("✓ 检测到已配置的 API")
            use_existing = input("是否使用现有配置？[Y/n]: ").strip().lower()
            if use_existing == "" or use_existing == "y":
                return existing
        elif self.env_file.exists():
            # .env 存在但解析失败（损坏的行/缺字段）——告知用户，不静默
            print("⚠ 检测到 .env 但配置无法解析（文件可能损坏）——将重新配置")
            input("按回车继续...")  # 让用户看到提示再继续（消耗一个答案）

        api_url = input("\n接口地址（OpenAI 兼容格式）: ").strip()
        while not api_url:
            print("  接口地址不能为空")
            api_url = input("接口地址: ").strip()

        api_key = input("API Key: ").strip()
        while not api_key:
            print("  API Key 不能为空")
            api_key = input("API Key: ").strip()

        model = input("模型名: ").strip()
        while not model:
            print("  模型名不能为空")
            model = input("模型名: ").strip()

        return {"api_url": api_url, "api_key": api_key, "model": model}

    def _get_existing_api(self) -> dict[str, str] | None:
        """从 .env 文件读取已有配置。"""
        if not self.env_file.exists():
            return None

        try:
            content = SecureFileOperations.safe_read(self.env_file)
            api_url = None
            api_key = None
            model = None
            for line in content.split("\n"):
                line = line.strip()
                if not line or line.startswith("#"):
                    continue  # 空行/注释行
                # export 前缀容错（export KEY=value）
                if line.startswith("export "):
                    line = line[len("export "):].strip()
                # 行内注释剥离——# 前有空白或行首才算注释（URL 里的 #fragment
                # 不该被截——标准 .env 语义）
                if line.startswith("#") or " #" in line:
                    line = line.split("#", 1)[0].strip()
                # 按 key 解析——容忍等号两侧空格（KEY = value）
                if "=" not in line:
                    continue
                key, _, value = line.partition("=")
                key = key.strip()
                value = _unquote(value.strip())
                if key == "TRINITYCODE_API_URL":
                    api_url = value
                elif key == "TRINITYCODE_API_KEY":
                    api_key = value
                elif key == "TRINITYCODE_MODEL":
                    model = value

            if api_url and api_key and model:
                return {"api_url": api_url, "api_key": api_key, "model": model}
        except (OSError, UnicodeDecodeError):
            pass

        return None

    def _select_project(self) -> str:
        """Select project to test.

        Returns:
            Selected project path
        """
        print("\n" + "-" * 60)
        print("第2步：选择项目")
        print("-" * 60)
        print("\n选择要测试的项目：")
        print("  [1] 自动检测当前目录")
        print("  [2] 手动选择目录")
        print("  [3] 测试 TrinityCode 自身")

        try:
            while True:
                choice = input("\n请选择 [1-3]: ").strip()
                if choice == "1":
                    project_path = Path.cwd()
                    print(f"✓ 使用当前目录: {project_path}")
                    break
                elif choice == "2":
                    # 内循环重问路径（空/不存在/非目录），不回主菜单
                    while True:
                        path_input = input("请输入项目路径: ").strip()
                        if not path_input:
                            print("路径不能为空，请重新输入")
                            continue
                        project_path = Path(path_input)
                        if not project_path.exists() or not project_path.is_dir():
                            print("路径不存在或不是目录，请重新输入")
                            continue
                        print(f"✓ 使用目录: {project_path}")
                        break
                    break
                elif choice == "3":
                    # TrinityCode 包目录（不是 cwd——与选项1区分）
                    package_dir = os.path.dirname(
                        os.path.dirname(os.path.abspath(__file__))
                    )
                    print(f"✓ 测试 TrinityCode 自身: {package_dir}")
                    return package_dir
                else:
                    print("无效选择，请输入 1-3")

            return str(project_path)
        except (EOFError, KeyboardInterrupt):
            # Ctrl+D / Ctrl+C——优雅兜底（同 _select_test_mode）：当前目录
            print("\n✓ 使用当前目录（中断兜底）")
            return str(Path.cwd())

    def _select_test_mode(self) -> str:
        """Select test mode.

        Returns:
            Selected test mode
        """
        print("\n" + "-" * 60)
        print("第3步：选择测试模式")
        print("-" * 60)
        print("\n选择测试模式：")
        print("  [1] 快速测试 (适合日常开发，速度快)")
        print("  [2] 全面测试 (适合正式发布，覆盖率高)")
        print("  [3] 高覆盖率 (追求最高覆盖率，适合关键模块)")

        while True:
            try:
                choice = input("\n请选择 [1-3]: ").strip()
            except (EOFError, KeyboardInterrupt):
                return "quick"  # 非交互/中断场景优雅退出（默认 quick）
            if choice == "1":
                mode = "quick"
                break
            elif choice == "2":
                mode = "comprehensive"
                break
            elif choice == "3":
                mode = "high-coverage"
                break
            else:
                print("无效选择，请输入 1-3")

        return mode

    def _save_config(self, config: dict[str, Any]) -> None:
        """Save configuration to files.

        Args:
            config: Configuration dictionary
        """
        print("\n" + "-" * 60)
        print("保存配置")
        print("-" * 60)

        # Create config directory if it doesn't exist
        self.config_dir.mkdir(parents=True, exist_ok=True)

        # Save to config.json (通过 SecureFileOperations 安全写入)
        # llm_provider 已弃用——config 里只有 api_url/api_key/model/project_path/test_mode
        config_data = {
            "api_url": config.get("api_url", ""),
            "api_key": config.get("api_key", ""),
            "model": config.get("model", ""),
            "test_mode": config.get("test_mode", ""),
            "project_path": config.get("project_path", ""),
        }

        SecureFileOperations.safe_write_json(self.config_file, config_data)

        print(f"\n✓ 配置已保存到: {self.config_file}")

        # 同时保存 .env（API 凭据）——之前 _save_env_file 从未被调用，凭据丢失
        self._save_env_file(config)

    def _save_env_file(self, config: dict[str, str]) -> None:
        """Save configuration to .env file.

        使用安全的文件权限保存敏感配置（API Key）。
        在 Unix 系统上设置 600 权限（仅所有者可读写）。

        Args:
            config: Configuration dictionary
        """
        api_url = config.get("api_url", "")
        api_key = config.get("api_key", "")
        model = config.get("model", "")
        test_mode = config.get("test_mode", "quick")

        # 获取预设配置
        preset_config = self._get_preset_config(test_mode)

        # 构建 .env 内容——空值条件写入（与 api_key 一致：空的不写，
        # 不留 TRINITYCODE_API_URL= 空行误导解析）
        env_lines = [
            "# TrinityCode Configuration",
            "# Generated by SimpleConfigWizard",
            "",
            "# 用户自行配置 api_url + api_key + model（不内置供应商）",
        ]
        if api_url:
            env_lines.append(f"TRINITYCODE_API_URL={api_url}")
        if model:
            env_lines.append(f"TRINITYCODE_MODEL={model}")

        # 保存 API Key（如果提供）
        if api_key:
            env_lines.append(f"TRINITYCODE_API_KEY={api_key}")

        # Add preset configuration（全部字段统一落盘，含 mutation 开关 + test_mode）
        env_lines.append("")
        env_lines.append("# Test Configuration")
        env_lines.append(f"TRINITYCODE_TEST_MODE={test_mode}")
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
        env_lines.append("TRINITYCODE_REPORT_FORMAT=html")

        # Write to .env file——父目录确保存在（不依赖 _save_config 先 mkdir——
        # 单独调 _save_env_file 的路径也要能写）
        self.env_file.parent.mkdir(parents=True, exist_ok=True)
        with open(self.env_file, "w", encoding="utf-8") as f:
            f.write("\n".join(env_lines))

        # 设置安全文件权限（仅所有者可读写）
        # 在 Unix/Linux/macOS 上设置 600 权限
        # 在 Windows 上，NTFS 权限管理方式不同，但 chmod 仍然有效
        try:
            self.env_file.chmod(stat.S_IRUSR | stat.S_IWUSR)  # 0o600
        except (OSError, NotImplementedError):
            # 某些文件系统可能不支持权限设置
            pass

    def _get_preset_config(self, mode: str) -> dict[str, Any]:
        """Get preset configuration for test mode.

        Args:
            mode: Test mode (quick, comprehensive, high-coverage)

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
        }

        return presets.get(mode, presets["quick"])

    def _show_next_steps(self, config: dict[str, Any]) -> None:
        """Show next steps to the user.

        Args:
            config: Configuration dictionary
        """
        print("\n" + "=" * 60)
        print("配置完成！")
        print("=" * 60)
        print("\n现在可以开始生成测试了：")
        print(f"\n  测试项目: {config.get('project_path', '（未设置）')}")
        print(f"  测试模式: {config.get('test_mode', '（未设置）')}")
        print(f"  API 地址: {config.get('api_url', '（未设置）')}")
        print("\n运行以下命令开始测试：")
        print(f"  python -m trinitycode generate {config.get('project_path', '')}")
        print("\n或者使用预设：")
        print(
            f"  python -m trinitycode generate {config.get('project_path', '')} "
            f"--preset {config.get('test_mode', '')}"
        )
        print("\n" + "=" * 60 + "\n")

    def has_config(self) -> bool:
        """Check if configuration exists.

        只认有效 config.json（与 load_config 一致）——空文件/损坏 JSON/无关 .env 不误报。
        """
        return self.load_config() is not None

    def load_config(self) -> dict[str, Any] | None:
        """Load existing configuration.

        Returns:
            Configuration dictionary or None if not found / invalid
        """
        if not self.config_file.exists():
            return None

        try:
            with open(self.config_file, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, json.JSONDecodeError):
            return None
        if not isinstance(data, dict):
            return None
        return data
