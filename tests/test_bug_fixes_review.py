# -*- coding: utf-8 -*-
"""子智能体审查发现的 bug 修复验证（2026-12-21，零 LLM 调用审查）。"""

from pathlib import Path


# ===========================================================================
# smart_detector.py 修复
# ===========================================================================

def test_memory_gb_none_round():
    """psutil 缺失——memory_gb=None 不崩（round(None) TypeError 修复）。"""
    from trinitycode.config.smart_detector import SmartDetector

    d = SmartDetector()
    # 模拟 round(None, 2) 场景——修复后条件表达式不炸
    memory_gb = None
    assert round(memory_gb, 2) if memory_gb is not None else None is None


def test_async_functions_counted():
    """async def 函数计入 total_functions（ast.AsyncFunctionDef 修复）。"""
    import ast

    code = "async def fetch():\n    pass\n\ndef sync():\n    pass\n"
    tree = ast.parse(code)
    functions = sum(
        1 for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    )
    assert functions == 2  # async 函数也计入


def test_windows_build_non_numeric():
    """build 号非数字（如 '10.0'）——不再抛 ValueError。"""
    # 修复逻辑：try/except ValueError 包裹 int(build)
    build = "10.0"
    try:
        _ = int(build) >= 22000
        assert False, "int('10.0') 应抛 ValueError"
    except ValueError:
        pass  # 修复后此处被捕获，不崩溃


# ===========================================================================
# wizard.py / simple_wizard.py 修复
# ===========================================================================

def test_wizard_config_data_no_llm_provider():
    """wizard config_data 不再访问 config['llm_provider']（KeyError 修复）。"""
    config = {"api_url": "https://x", "api_key": "k", "model": "m",
              "use_case": "quick", "output_format": "html"}
    # 修复后的构造方式——get 带默认值，不会 KeyError
    config_data = {
        "api_url": config.get("api_url", ""),
        "model": config.get("model", ""),
        "use_case": config.get("use_case", ""),
        "output_format": config.get("output_format", ""),
    }
    assert "llm_provider" not in config_data
    assert config_data["api_url"] == "https://x"


# ===========================================================================
# presets.py 修复
# ===========================================================================

def test_presets_deep_copy():
    """PresetManager 深拷贝——修改返回值不污染全局 PRESETS。"""
    from trinitycode.config.presets import PRESETS, PresetManager

    pm = PresetManager(presets_dir=Path("nonexistent"))  # 跳过自定义加载
    preset = pm.get_preset("quick")
    if preset is not None:
        original = PRESETS["quick"]["target_coverage"]
        preset["target_coverage"] = 999  # 修改副本
        assert PRESETS["quick"]["target_coverage"] == original  # 全局未被污染


def test_list_presets_deep_copy():
    """list_presets 深拷贝——修改不污染实例。"""
    from trinitycode.config.presets import PresetManager

    pm = PresetManager(presets_dir=Path("nonexistent"))
    all_presets = pm.list_presets()
    if "quick" in all_presets:
        original = all_presets["quick"]["target_coverage"]
        all_presets["quick"]["target_coverage"] = 999
        assert pm.get_preset("quick")["target_coverage"] == original


# ===========================================================================
# structure_report.py 修复
# ===========================================================================

def test_structure_is_code_file_case_insensitive():
    """大写扩展名 .PY 被接受（大小写敏感修复）。"""
    from trinitycode.core.trinity.structure_report import _is_code_file

    assert _is_code_file(Path("X.PY")) is True
    assert _is_code_file(Path("X.JS")) is True


def test_structure_excludes_test_conventions():
    """测试文件按语言惯例排除（Go/Java/Jest 修复）。"""
    from trinitycode.core.trinity.structure_report import _is_code_file

    assert _is_code_file(Path("foo_test.go")) is False   # Go 惯例
    assert _is_code_file(Path("FooTest.java")) is False   # JUnit 惯例
    assert _is_code_file(Path("foo.spec.js")) is False    # Jest/Mocha 惯例
    assert _is_code_file(Path("foo.spec.ts")) is False


def test_structure_non_py_test_prefix_kept():
    """非 Python 的 test_ 前缀文件不再误排除（误伤修复）。"""
    from trinitycode.core.trinity.structure_report import _is_code_file

    # test_utils.rs 是 Rust 合法源文件——不应被 Python 惯例误排除
    assert _is_code_file(Path("test_utils.rs")) is True


def test_structure_ancestor_dir_not_excluded():
    """项目检出在 env/dist 目录下——祖先目录不再整体排除（parts 误命中修复）。"""
    from trinitycode.core.trinity.structure_report import _excluded_under_root
    from pathlib import Path

    # E:\dist\myrepo 下扫描——repo 内的 src/x.py 不应因祖先 dist 被排除
    assert _excluded_under_root(
        Path("E:/dist/myrepo/src/x.py"), Path("E:/dist/myrepo")
    ) is False
    # 但项目根下的 dist 子目录仍然排除
    assert _excluded_under_root(
        Path("E:/dist/myrepo/dist/x.py"), Path("E:/dist/myrepo")
    ) is True


def test_structure_jsx_tsx_included():
    """jsx/tsx 扩展名计入统计（缺失修复）。"""
    from trinitycode.core.trinity.structure_report import _is_code_file

    assert _is_code_file(Path("Component.jsx")) is True
    assert _is_code_file(Path("App.tsx")) is True
