"""Configuration management for TrinityCode v3.2.

This module uses pydantic-settings for configuration management.
All settings support environment variables and validation.

不内置任何供应商——用户自行配置 api_url + api_key + model。
"""

from __future__ import annotations

import json
import logging
import threading
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from trinitycode.core.file_security import SecureFileOperations

logger = logging.getLogger(__name__)


class Settings(BaseSettings):
    """TrinityCode settings using pydantic-settings.

    Settings are loaded from:
    1. Environment variables (highest priority)
    2. Config file (~/.trinitycode/config.json)
    3. Default values (lowest priority)
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_prefix="TRINITYCODE_",
        extra="ignore",
    )

    # ============ LLM 基础配置 ============
    # 不内置任何供应商——用户自行配置 api_url + api_key + model
    llm_provider: str = Field(
        default="",
        description="LLM 提供商（已弃用，用户自行配置 api_url + api_key）",
    )
    llm_model: str = Field(
        default="",
        description="LLM 模型名称（用户自行配置）",
    )
    llm_api_url: str = Field(
        default="",
        description="LLM 接口地址（OpenAI 兼容格式，非敏感——可持久化到配置文件）",
    )
    llm_timeout: int = Field(
        default=300,
        description="LLM API 超时时间（秒）",
        ge=1,
        le=1200,
    )
    llm_max_retries: int = Field(
        default=3,
        description="LLM API 最大重试次数",
        ge=0,
        le=10,
    )
    llm_temperature: float = Field(
        default=0.2,
        description="LLM 采样温度",
        ge=0.0,
        le=2.0,
    )
    llm_max_tokens: int = Field(
        default=4000,
        description="最大生成 token 数（分段节点）",
        ge=1,
        le=128000,
    )

    # ============ 全量节点配置 ============
    llm_max_tokens_full: int = Field(
        default=100000,
        description="最大生成 token 数（全量节点）",
        ge=1,
        le=128000,
    )

    # ============ API Keys ============
    # 从环境变量加载（不带 TRINITYCODE_ 前缀）
    llm_api_key: str = Field(
        default="",
        description="LLM API Key（用户自行配置）",
    )

    # ============ 测试生成配置 ============
    target_coverage: float = Field(
        default=80.0,
        description="目标代码覆盖率",
        ge=0.0,
        le=100.0,
    )
    max_test_cases: int = Field(
        default=10,
        description="每个函数最大测试用例数",
        ge=1,
        le=100,
    )
    include_boundary_tests: bool = Field(
        default=True,
        description="包含边界值测试",
    )
    include_property_based: bool = Field(
        default=False,
        description="包含属性测试",
    )
    include_mutation_testing: bool = Field(
        default=False,
        description="包含变异测试",
    )

    # ============ 验证配置 ============
    validate_tests: bool = Field(
        default=True,
        description="通过运行验证生成的测试",
    )
    test_timeout: int = Field(
        default=60,
        description="测试执行超时（秒）",
        ge=1,
        le=600,
    )
    min_pass_rate: float = Field(
        default=1.0,
        description="接受的最低测试通过率",
        ge=0.0,
        le=1.0,
    )

    # ============ 输出配置 ============
    output_dir: str = Field(
        default="tests",
        description="生成测试的输出目录",
    )
    report_format: str = Field(
        default="html",
        description="报告格式 (json, html, markdown)",
    )
    verbose: bool = Field(
        default=False,
        description="启用详细输出",
    )

    @field_validator("report_format")
    @classmethod
    def validate_report_format(cls, v: str) -> str:
        """验证报告格式。"""
        valid_formats = {"json", "html", "markdown"}
        if v not in valid_formats:
            raise ValueError(f"无效的报告格式: {v}。可选: {valid_formats}")
        return v

    @property
    def api_key(self) -> str:
        """统一的 API key 读取入口（cli / TUI / 任何调用方都从这里取）。

        优先级：配置文件 api_key > TRINITYCODE_API_KEY > GLM5_API_KEY >
        DASHSCOPE_API_KEY > DEEPSEEK_API_KEY > TRINITYCODE_DEEPSEEK_API_KEY >
        TRINITYCODE_OPENAI_API_KEY。命名不统一是历史遗留，此处收敛为单一入口。
        """
        import os
        return (
            self.llm_api_key
            or os.getenv("TRINITYCODE_API_KEY")
            or os.getenv("GLM5_API_KEY")
            or os.getenv("DASHSCOPE_API_KEY")
            or os.getenv("DEEPSEEK_API_KEY")
            or os.getenv("TRINITYCODE_DEEPSEEK_API_KEY")
            or os.getenv("TRINITYCODE_OPENAI_API_KEY")
            or ""
        )

    def load_from_file(self, config_path: Path | None = None) -> None:
        """从配置文件加载设置。

        Args:
            config_path: 配置文件路径。如果为 None，使用默认路径。
        """
        if config_path is None:
            config_path = Path.home() / ".trinitycode" / "config.json"

        if config_path.exists():
            try:
                content = SecureFileOperations.safe_read(config_path)
                data = json.loads(content)

                for key, value in data.items():
                    if key == "api_key":
                        continue
                    if hasattr(self, key):
                        setattr(self, key, value)
            except (OSError, json.JSONDecodeError) as e:
                logger.warning(f"无法从 {config_path} 加载配置: {e}")

    def save_to_file(self, config_path: Path | None = None) -> None:
        """保存设置到配置文件。

        注意：API Keys 不会保存到文件中。

        Args:
            config_path: 配置文件路径。如果为 None，使用默认路径。
        """
        if config_path is None:
            config_path = Path.home() / ".trinitycode" / "config.json"

        config_path.parent.mkdir(parents=True, exist_ok=True)

        # 只保存非敏感数据
        data = {
            "llm_provider": self.llm_provider,
            "llm_model": self.llm_model,
            "llm_api_url": self.llm_api_url,
            "llm_timeout": self.llm_timeout,
            "llm_max_retries": self.llm_max_retries,
            "llm_temperature": self.llm_temperature,
            "llm_max_tokens": self.llm_max_tokens,
            "llm_max_tokens_full": self.llm_max_tokens_full,
            "target_coverage": self.target_coverage,
            "max_test_cases": self.max_test_cases,
            "include_boundary_tests": self.include_boundary_tests,
            "include_property_based": self.include_property_based,
            "include_mutation_testing": self.include_mutation_testing,
            "validate_tests": self.validate_tests,
            "test_timeout": self.test_timeout,
            "min_pass_rate": self.min_pass_rate,
            "output_dir": self.output_dir,
            "report_format": self.report_format,
            "verbose": self.verbose,
        }

        SecureFileOperations.safe_write_json(config_path, data)

    def to_dict(self) -> dict:
        """转换为字典。

        Returns:
            设置的字典表示（不包含 API Keys）
        """
        return {
            "llm_provider": self.llm_provider,
            "llm_model": self.llm_model,
            "llm_api_url": self.llm_api_url,
            "llm_timeout": self.llm_timeout,
            "llm_max_retries": self.llm_max_retries,
            "llm_temperature": self.llm_temperature,
            "llm_max_tokens": self.llm_max_tokens,
            "llm_max_tokens_full": self.llm_max_tokens_full,
            "target_coverage": self.target_coverage,
            "max_test_cases": self.max_test_cases,
            "include_boundary_tests": self.include_boundary_tests,
            "include_property_based": self.include_property_based,
            "include_mutation_testing": self.include_mutation_testing,
            "validate_tests": self.validate_tests,
            "test_timeout": self.test_timeout,
            "min_pass_rate": self.min_pass_rate,
            "output_dir": self.output_dir,
            "report_format": self.report_format,
            "verbose": self.verbose,
        }


# 全局设置实例
_settings: Settings | None = None
_settings_lock = threading.Lock()


def get_settings() -> Settings:
    """获取全局设置实例。

    线程安全的单例实现——双重检查锁的读必须在锁内，
    否则线程 B 可能看到 _settings 非 None（线程 A 刚赋值）但 load_from_file() 尚未完成。

    Returns:
        全局 Settings 实例
    """
    global _settings

    with _settings_lock:
        if _settings is None:
            try:
                _settings = Settings()
                _settings.load_from_file()
            except Exception:
                _settings = None
                raise

    return _settings


def init_config() -> None:
    """交互式初始化 TrinityCode 配置。"""
    print("TrinityCode 配置")
    print("=" * 40)

    settings = get_settings()

    print("\nLLM 配置（不内置供应商，请填写你的接口信息）:")
    try:
        api_url = input("接口地址（OpenAI 兼容格式）: ").strip()
    except EOFError:
        print("\n输入结束，使用默认配置")
        api_url = ""

    if api_url:
        # URL 格式校验——拒绝非 http(s) 前缀（防止误填路径/文件名当接口地址）
        if not (api_url.startswith("http://") or api_url.startswith("https://")):
            print(f"接口地址格式无效（应以 http:// 或 https:// 开头）: {api_url}——未设置")
        else:
            import os
            os.environ["TRINITYCODE_API_URL"] = api_url
            settings.llm_api_url = api_url  # 持久化到配置文件——环境变量只活本次会话

    try:
        model = input("模型名: ").strip()
    except EOFError:
        model = ""

    if model:
        settings.llm_model = model

    try:
        key = input("API Key (按 Enter 跳过): ").strip()
    except EOFError:
        key = ""

    if key:
        settings.llm_api_key = key
        print("✓ API Key 已设置")

    print("\n目标覆盖率:")
    try:
        coverage = input(f"目标覆盖率百分比 [{settings.target_coverage}]: ").strip()
    except EOFError:
        # EOF 优雅降级：保持默认覆盖率，继续完成保存（管道输入场景不能崩）
        coverage = ""

    if coverage:
        try:
            coverage_val = float(coverage)
            if 0.0 <= coverage_val <= 100.0:
                settings.target_coverage = coverage_val
            else:
                print(f"覆盖率超出范围 [0, 100]——保持当前值 {settings.target_coverage} 不变")
        except ValueError:
            print(f"无效的覆盖率值——保持当前值 {settings.target_coverage} 不变")

    settings.save_to_file()

    config_path = Path.home() / ".trinitycode" / "config.json"
    print(f"\n✓ 配置已保存到: {config_path}")
    print(f"✓ 接口地址: {settings.llm_api_url or settings.llm_provider or '（未设置）'}")
    print(f"✓ 模型名称: {settings.llm_model or '（未设置）'}")
    print(f"✓ 目标覆盖率: {settings.target_coverage}%")


def reset_settings() -> None:
    """重置全局设置实例。"""
    global _settings
    _settings = None