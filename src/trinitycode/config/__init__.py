"""Configuration management for TrinityCode v3.0.

This module uses pydantic-settings for configuration management.
All settings support environment variables and validation.
"""

from trinitycode.config.presets import PresetManager, get_preset_info, list_presets, load_preset
from trinitycode.config.settings import (
    Settings,
    get_settings,
    init_config,
    reset_settings,
)
from trinitycode.config.simple_wizard import SimpleConfigWizard
from trinitycode.config.smart_detector import SmartDetector
from trinitycode.config.wizard import ConfigWizard

__all__ = [
    "Settings",
    "get_settings",
    "init_config",
    "reset_settings",
    "ConfigWizard",
    "SimpleConfigWizard",
    "PresetManager",
    "get_preset_info",
    "load_preset",
    "list_presets",
    "SmartDetector",
]
