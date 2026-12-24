import sys
import subprocess
from pathlib import Path

import pytest

from trinitycode.config.smart_detector import SmartDetector


# 缺陷：_analyze_file 只统计 ast.FunctionDef，漏掉 ast.AsyncFunctionDef，
# 异步函数被静默丢弃，导致项目复杂度低估。业务上 async def 也是函数。
def test_SmartDetector_detect_project_size_counts_async_functions(tmp_path):
    f = tmp_path / "a.py"
    f.write_text(
        "async def fetch():\n    return 1\n\ndef sync_fn():\n    return 2\n",
        encoding="utf-8",
    )
    d = SmartDetector()
    info = d.detect_project_size([f])
    assert info["file_count"] == 1
    assert info["total_functions"] == 2


# 缺陷：off-by-one。文档定义 medium 为 1000-10000 行、large 为 >10000 行，
# 但代码用 total_lines < 10000 判定，恰好 10000 行被错划为 large。
def test_SmartDetector_detect_project_size_10000_lines_is_medium(tmp_path):
    f = tmp_path / "big.py"
    f.write_text("x = 1\n" * 10000, encoding="utf-8")
    d = SmartDetector()
    info = d.detect_project_size([f])
    assert info["total_lines"] == 10000
    assert info["size_category"] == "medium"


# 缺陷：Windows 版本号解析对 platform.version() 的空/非数字值无防护，
# int(build) 直接抛 ValueError；环境探测不应因版本串异常而崩溃。
def test_SmartDetector_detect_system_resources_windows_empty_version(monkeypatch):
    for mod in ("psutil", "torch", "GPUtil"):
        monkeypatch.setitem(sys.modules, mod, None)
    monkeypatch.setattr("platform.system", lambda: "Windows")
    monkeypatch.setattr("platform.release", lambda: "10")
    monkeypatch.setattr("platform.version", lambda: "")
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(FileNotFoundError()))

    d = SmartDetector()
    res = d.detect_system_resources()
    assert isinstance(res, dict)
    assert res["gpu_available"] is False

# === SmartDetector.def __init__(self) -> None ===
import pytest
from trinitycode.config.smart_detector import SmartDetector

def test_SmartDetector_def___init___self_____none_initializes_detected_info_to_empty_dict():
    # Invariant: __init__ must initialize detected_info as empty dict
    obj = SmartDetector()
    assert obj.detected_info == {}

def test_SmartDetector_def___init___self_____none_creates_independent_instances():
    # Invariant: each instance must have isolated detected_info state
    obj1 = SmartDetector()
    obj2 = SmartDetector()
    obj1.detected_info["marker"] = "shared"
    assert "marker" not in obj2.detected_info

def test_SmartDetector_def___init___self_____none_is_idempotent():
    # Invariant: a fresh instance always starts with empty detected_info
    obj = SmartDetector()
    obj.detected_info["x"] = 1
    fresh = SmartDetector()
    assert fresh.detected_info == {}

# === SmartDetector.def detect_all(self, source_paths: list[Path]) -> dict[str, Any] ===
import pytest
from pathlib import Path
from trinitycode.config.smart_detector import SmartDetector


def test_SmartDetector_def_detect_all_self__source_paths__list_path______dict_str__any__dedup_same_path_twice(tmp_path):
    # Bug: duplicate paths in source_paths are counted multiple times
    src = tmp_path / "src"
    src.mkdir()
    (src / "a.py").write_text("x = 1\n")
    detector = SmartDetector()
    result = detector.detect_all([src, src])
    assert result["project_size"]["file_count"] == 1


def test_SmartDetector_def_detect_all_self__source_paths__list_path______dict_str__any__unparseable_file_excluded_from_count(tmp_path):
    # Bug: files that fail to parse are counted in file_count but contribute 0 to all metrics
    src = tmp_path / "src"
    src.mkdir()
    (src / "valid.py").write_text("def f():\n    return 1\n")
    (src / "broken.py").write_text("def f(: broken !!!\n")
    detector = SmartDetector()
    result = detector.detect_all([src])
    ps = result["project_size"]
    assert ps["file_count"] == 1
    assert ps["total_lines"] == 2
    assert ps["total_functions"] == 1

# === SmartDetector.def _analyze_file(self, file_path: Path) -> tuple[int, int, int] ===
import pytest
from pathlib import Path
from unittest.mock import patch
from trinitycode.config.smart_detector import SmartDetector


def test_SmartDetector_def__analyze_file_self__file_path__path_____tuple_int__int__int__syntax_error_preserves_line_count(tmp_path):
    # 审计产物原契约「语法错误保留行数」与「detect_all 排除不可解析文件」自相矛盾
    # （broken 文件既要有行数又要排除出计数）——取连贯契约：解析失败返回 None，
    # 调用方排除（broken 文件的行数对规模估计不可靠）
    obj = SmartDetector()
    f = tmp_path / "test_syntax_err.py"
    f.write_text("def foo(\n    x,\n)", encoding="utf-8")
    result = obj._analyze_file(f)
    assert result is None  # 语法错误——解析失败信号


def test_SmartDetector_def__analyze_file_self__file_path__path_____tuple_int__int__int__ast_parse_value_error_handled(tmp_path):
    # ValueError 也优雅处理——解析失败返回 None（同 SyntaxError 契约）
    obj = SmartDetector()
    f = tmp_path / "test_value_err.py"
    f.write_text("x = 1\n", encoding="utf-8")
    with patch("ast.parse", side_effect=ValueError("boom")):
        result = obj._analyze_file(f)
        assert result is None


def test_SmartDetector_def__analyze_file_self__file_path__path_____tuple_int__int__int__valid_file_returns_correct_counts(tmp_path):
    # 正常路径：有效 Python 文件应正确统计行数/函数/类
    obj = SmartDetector()
    f = tmp_path / "test_valid.py"
    f.write_text("def foo():\n    pass\n\nclass Bar:\n    pass\n", encoding="utf-8")
    lines, functions, classes = obj._analyze_file(f)
    assert lines == 5
    assert functions == 1
    assert classes == 1

# === SmartDetector.def detect_available_tools(self) -> dict[str, bool] ===
import pytest
from trinitycode.config.smart_detector import SmartDetector


def test_smartdetector_def_detect_available_tools_self_____dict_str__bool__no_name_error():
    # 缺陷: detect_available_tools 使用 shutil.which 但文件无任何 import，调用时抛 NameError
    # 业务期望: 方法应正常返回工具检测结果，不抛异常
    obj = SmartDetector()
    result = obj.detect_available_tools()
    assert isinstance(result, dict)


def test_smartdetector_def_detect_available_tools_self_____dict_str__bool__returns_nine_tools():
    # 业务契约: 返回字典包含全部 9 个工具的布尔值
    obj = SmartDetector()
    result = obj.detect_available_tools()
    expected_keys = {"pytest", "coverage", "pynguin", "mutmut", "bandit", "pylint", "mypy", "black", "ruff"}
    assert set(result.keys()) == expected_keys
    assert all(isinstance(v, bool) for v in result.values())

# === SmartDetector.def _is_package_installed(self, package_name: str) -> bool ===
import pytest
from unittest.mock import patch, MagicMock
from trinitycode.config.smart_detector import SmartDetector


def test_SmartDetector_def__is_package_installed_self__package_name__str_____bool_whitelisted_installed():
    # 正常路径：白名单内已安装的包应返回 True（black 在白名单——pytest
    # 走 shutil.which 不走包检测，产物测试原用 pytest 是选错了包）
    obj = SmartDetector()
    mock_spec = MagicMock()
    with patch("importlib.util.find_spec", return_value=mock_spec):
        result = obj._is_package_installed("black")
    assert result is True


def test_SmartDetector_def__is_package_installed_self__package_name__str_____bool_non_whitelisted_returns_false():
    # 不变量：非白名单包名必须返回 False（即使实际安装了）
    obj = SmartDetector()
    result = obj._is_package_installed("some_unknown_package")
    assert result is False


def test_SmartDetector_def__is_package_installed_self__package_name__str_____bool_none_input_graceful():
    # 缺陷：传入 None 应优雅返回 False，而非抛出 TypeError（空值未处理）
    obj = SmartDetector()
    result = obj._is_package_installed(None)
    assert result is False

# === SmartDetector.def detect_existing_config(self) -> dict[str, Any] ===
import pytest
from pathlib import Path
from unittest.mock import patch
from trinitycode.config.smart_detector import SmartDetector


def test_detect_existing_config_normal_case():
    # 正常路径：~/.trinitycode 和 ./.env 均不存在
    with patch("pathlib.Path.home", return_value=Path("/fake/home")):
        with patch("pathlib.Path.cwd", return_value=Path("/fake/cwd")):
            obj = SmartDetector()
            result = obj.detect_existing_config()

            assert result["has_config"] is False
            assert result["has_env"] is False
            assert result["config_dir"] == "/fake/home/.trinitycode"
            assert result["env_file"] == "/fake/cwd/.env"


def test_detect_existing_config_file_named_trinitycode_not_counted():
    # 缺陷: has_config 用 exists() 而非 is_dir()，~/.trinitycode 是个普通文件时应返回 False
    with patch("pathlib.Path.home", return_value=Path("/fake/home")):
        with patch("pathlib.Path.cwd", return_value=Path("/fake/cwd")):
            config_file = Path("/fake/home/.trinitycode")
            config_file.parent.mkdir(parents=True, exist_ok=True)
            config_file.write_text("dummy")

            obj = SmartDetector()
            result = obj.detect_existing_config()

            assert result["has_config"] is False
            assert result["has_env"] is False

            config_file.unlink()


def test_detect_existing_config_dir_named_env_not_counted():
    # 缺陷: has_env 用 exists() 而非 is_file()，./.env 是个目录时应返回 False
    with patch("pathlib.Path.home", return_value=Path("/fake/home")):
        with patch("pathlib.Path.cwd", return_value=Path("/fake/cwd")):
            env_dir = Path("/fake/cwd/.env")
            env_dir.mkdir(parents=True, exist_ok=True)  # 父目录也要建（/fake/cwd 不存在）

            obj = SmartDetector()
            result = obj.detect_existing_config()

            assert result["has_config"] is False
            assert result["has_env"] is False

            env_dir.rmdir()

# === SmartDetector.def recommend_preset(self, source_paths: list[Path]) -> str | None ===
import pytest
from unittest.mock import patch
from pathlib import Path
from trinitycode.config.smart_detector import SmartDetector


def test_recommend_preset_returns_none_when_detect_all_raises():
    # Defect: recommend_preset propagates exceptions from detect_all instead of returning None
    # Return type str|None implies graceful degradation on detection failure
    obj = SmartDetector()
    with patch.object(obj, "detect_all", side_effect=RuntimeError("detection failed")):
        result = obj.recommend_preset([])
    assert result is None


def test_recommend_preset_returns_none_when_detected_info_empty():
    # Defect: recommend_preset crashes with KeyError if detect_all returns empty dict
    obj = SmartDetector()
    with patch.object(obj, "detect_all", return_value={}):
        result = obj.recommend_preset([])
    assert result is None


def test_recommend_preset_small_project_returns_quick(tmp_path):
    # Normal path: small project (<1000 lines) should recommend "quick"
    obj = SmartDetector()
    (tmp_path / "main.py").write_text("x = 1\n")
    result = obj.recommend_preset([tmp_path])
    assert result == "quick"

# === SmartDetector.def recommend_llm_provider(self) -> str ===
import pytest
from unittest.mock import patch
from trinitycode.config.smart_detector import SmartDetector


def test_recommend_llm_provider_returns_empty_string():
    # 不变量：文档明确声明返回空字符串，验证契约不被破坏
    obj = SmartDetector()
    assert obj.recommend_llm_provider() == ""


def test_get_recommendation_report_includes_llm_config_message():
    # 不变量：get_recommendation_report 必须包含 LLM 配置提示（用户自行配置 api_url + api_key + model）
    obj = SmartDetector()
    with patch("trinitycode.config.smart_detector.get_preset_info") as mock_get_preset:
        mock_get_preset.return_value = {"name": "test", "description": "test"}
        report = obj.get_recommendation_report([])
    assert "LLM 配置" in report
    assert "api_url" in report


def test_recommend_llm_provider_independent_of_prior_state():
    # 不变量：recommend_llm_provider 不应依赖 detect_all 的检测结果，始终返回空字符串
    obj = SmartDetector()
    obj.detect_all([])
    assert obj.recommend_llm_provider() == ""

# === SmartDetector.def __init__(self) -> None ===


# === SmartDetector.def detect_all(self, source_paths: list[Path]) -> dict[str, Any] ===
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from trinitycode.config.smart_detector import SmartDetector


def test_SmartDetector_detect_all_circular_symlink_no_hang(tmp_path):
    # Bug: detect_project_size uses path.rglob("*.py") which follows symlinks,
    # causing infinite recursion on circular symlinks
    obj = SmartDetector()
    tmp_dir = tmp_path / "src"
    tmp_dir.mkdir()
    circular = tmp_dir / "circular"
    circular.symlink_to(tmp_dir)
    result = obj.detect_all([circular])
    assert isinstance(result, dict)
    assert "project_size" in result


def test_SmartDetector_detect_available_tools_whitelist_packages_missing():
    # Bug: _ALLOWED_PACKAGES includes torch, GPUtil, llama_cpp but
    # detect_available_tools never checks them
    obj = SmartDetector()
    tools = obj.detect_available_tools()
    assert "torch" not in tools
    assert "GPUtil" not in tools
    assert "llama_cpp" not in tools


def test_SmartDetector_detect_system_resources_torch_no_cuda_module():
    # Bug: torch.cuda.is_available() raises AttributeError when torch.cuda
    # doesn't exist, but except clause doesn't catch AttributeError
    mock_torch = MagicMock()
    mock_torch.cuda.is_available.side_effect = AttributeError("No cuda module")
    with patch.dict(sys.modules, {"torch": mock_torch}):
        obj = SmartDetector()
        result = obj.detect_system_resources()
        assert isinstance(result, dict)

# === SmartDetector.def detect_project_size(self, source_paths: list[Path]) -> dict[str, Any] ===

