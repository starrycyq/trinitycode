"""Preset configurations for TrinityCode.

This module provides preset configurations for common use cases.
Users can select a preset to quickly configure TrinityCode without
needing to understand all the parameters.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import yaml

from trinitycode.core.file_security import SecureFileOperations

logger = logging.getLogger(__name__)

# Preset configurations
PRESETS: dict[str, dict[str, Any]] = {
    "quick": {
        "name": "快速测试",
        "description": "快速生成基础测试，适合日常开发",
        "llm_temperature": 0.2,
        "llm_max_tokens": 2000,
        "target_coverage": 60.0,
        "max_test_cases": 5,
        "include_boundary_tests": False,
        "include_property_based": False,
        "include_mutation_testing": False,
        "validate_tests": True,
        "test_timeout": 60,
        "min_pass_rate": 0.8,
        "report_format": "html",
        "verbose": False,
    },
    "quick_cloud": {
        "name": "快速测试（云端）",
        "description": "快速生成基础测试，使用云端 API",
        "llm_temperature": 0.2,
        "llm_max_tokens": 2000,
        "target_coverage": 60.0,
        "max_test_cases": 5,
        "include_boundary_tests": False,
        "include_property_based": False,
        "include_mutation_testing": False,
        "validate_tests": True,
        "test_timeout": 60,
        "min_pass_rate": 0.8,
        "report_format": "html",
        "verbose": False,
    },
    "comprehensive": {
        "name": "全面测试",
        "description": "生成完整测试，适合正式发布",
        "llm_temperature": 0.2,
        "llm_max_tokens": 4000,
        "target_coverage": 85.0,
        "max_test_cases": 15,
        "include_boundary_tests": True,
        "include_property_based": True,
        "include_mutation_testing": False,
        "validate_tests": True,
        "test_timeout": 60,
        "min_pass_rate": 0.9,
        "report_format": "html",
        "verbose": True,
    },
    "high-coverage": {
        "name": "高覆盖率",
        "description": "追求最高覆盖率，适合关键模块",
        "llm_temperature": 0.2,
        "llm_max_tokens": 4000,
        "target_coverage": 95.0,
        "max_test_cases": 20,
        "include_boundary_tests": True,
        "include_property_based": True,
        "include_mutation_testing": True,
        "validate_tests": True,
        "test_timeout": 120,
        "min_pass_rate": 0.95,
        "report_format": "html",
        "verbose": True,
    },
    "debug": {
        "name": "调试模式",
        "description": "详细输出，适合调试和优化",
        "llm_temperature": 0.2,
        "llm_max_tokens": 2000,
        "target_coverage": 70.0,
        "max_test_cases": 10,
        "include_boundary_tests": True,
        "include_property_based": False,
        "include_mutation_testing": False,
        "validate_tests": True,
        "test_timeout": 60,
        "min_pass_rate": 0.8,
        "report_format": "html",
        "verbose": True,
    },
}


class PresetManager:
    """Manager for preset configurations."""

    def __init__(self, presets_dir: Path | None = None) -> None:
        """Initialize preset manager.

        Args:
            presets_dir: Directory containing preset files (default: config/presets)
        """
        self.presets_dir = presets_dir or Path("config/presets")
        # 深拷贝——浅拷贝会使内层 dict 与模块级 PRESETS 共享，调用方修改会污染全局
        import copy

        self.presets = copy.deepcopy(PRESETS)
        self._load_custom_presets()

    def _load_custom_presets(self) -> None:
        """Load custom preset files from directory."""
        if not self.presets_dir.exists():
            return

        try:
            import yaml  # noqa: F401
        except ImportError:
            logger.warning("PyYAML 未安装——自定义预设不可用（内置预设不受影响）")
            return

        for preset_file in self.presets_dir.glob("*.yaml"):
            try:
                content = SecureFileOperations.safe_read(preset_file)
                preset_config = yaml.safe_load(content)

                preset_name = preset_file.stem
                self.presets[preset_name] = preset_config
            except (OSError, yaml.YAMLError, KeyError) as e:
                logger.warning(f"无法加载预设文件 {preset_file}: {e}")

    def get_preset(self, name: str) -> dict[str, Any] | None:
        """Get preset configuration by name.

        Args:
            name: Preset name

        Returns:
            Preset configuration or None if not found
        """
        # 返回副本——直接返回引用会被调用方修改而污染 self.presets
        import copy

        preset = self.presets.get(name)
        return copy.deepcopy(preset) if preset is not None else None

    def list_presets(self) -> dict[str, dict[str, Any]]:
        """List all available presets.

        Returns:
            Dictionary of preset configurations
        """
        # 深拷贝——浅拷贝内层 dict 仍与 self.presets 共享
        import copy

        return copy.deepcopy(self.presets)

    def get_preset_names(self) -> list[str]:
        """Get list of preset names.

        Returns:
            List of preset names
        """
        return list(self.presets.keys())

    def get_preset_info(self, name: str) -> dict[str, str] | None:
        """Get preset information (name and description).

        Args:
            name: Preset name

        Returns:
            Preset info or None if not found
        """
        preset = self.presets.get(name)
        if not preset:
            return None

        return {
            "name": preset.get("name", name),
            "description": preset.get("description", ""),
        }

    def apply_preset(self, name: str, settings: Any) -> bool:
        """Apply preset configuration to settings.

        Args:
            name: Preset name
            settings: Settings object to update

        Returns:
            True if preset was applied successfully
        """
        preset = self.presets.get(name)
        if not preset:
            return False

        # Apply each setting
        applied = []
        skipped = []
        for key, value in preset.items():
            if key in ["name", "description"]:
                continue

            if hasattr(settings, key):
                try:
                    setattr(settings, key, value)
                    applied.append(key)
                except (AttributeError, TypeError) as e:
                    skipped.append(f"{key} ({e})")

        if skipped:
            logger.warning(f"预设 {name} 部分字段未应用: {skipped}")

        return True

    def save_preset(self, name: str, config: dict[str, Any]) -> bool:
        """Save custom preset to file.

        Args:
            name: Preset name
            config: Preset configuration

        Returns:
            True if preset was saved successfully
        """
        try:
            import yaml  # noqa: F401

            self.presets_dir.mkdir(parents=True, exist_ok=True)
            preset_file = self.presets_dir / f"{name}.yaml"

            SecureFileOperations.safe_write_yaml(preset_file, config)

            self.presets[name] = config
            return True
        except ImportError:
            logger.warning("PyYAML 未安装——预设保存不可用")
            return False
        except (OSError, ValueError, PermissionError):
            return False

    def delete_preset(self, name: str) -> bool:
        """Delete custom preset.

        Args:
            name: Preset name

        Returns:
            True if preset was deleted successfully
        """
        # Don't delete built-in presets
        if name in PRESETS:
            return False

        try:
            preset_file = self.presets_dir / f"{name}.yaml"
            if preset_file.exists():
                preset_file.unlink()

            if name in self.presets:
                del self.presets[name]

            return True
        except (OSError, PermissionError):
            return False


def load_preset(name: str) -> dict[str, Any] | None:
    """Load preset configuration by name.

    Args:
        name: Preset name

    Returns:
        Preset configuration or None if not found

    Raises:
        ValueError: If name is empty
    """
    if not isinstance(name, str) or not name.strip():
        raise ValueError("Preset name cannot be empty")
    manager = PresetManager()
    try:
        return manager.get_preset(name.strip())  # 归一化后查找（带空白合法名查不到）
    except (KeyError, OSError):
        return None


def list_presets() -> dict[str, dict[str, Any]]:
    """List all available presets.

    Returns:
        Dictionary of preset configurations
    """
    try:
        manager = PresetManager()  # 构造也在守卫内（自定义预设目录不可读/损坏 YAML 均降级）
        result = manager.list_presets()
        return result if isinstance(result, dict) else {}
    except (OSError, KeyError, yaml.YAMLError):
        return {}


def get_preset_info(name: str) -> dict[str, str] | None:
    """Get preset information.

    Args:
        name: Preset name

    Returns:
        Preset info or None if not found

    Raises:
        ValueError: If name is empty
    """
    if not isinstance(name, str) or not name.strip():
        raise ValueError("Preset name cannot be empty")
    manager = PresetManager()
    try:
        return manager.get_preset_info(name.strip())  # 归一化后查找
    except (KeyError, OSError, ValueError):
        return None
