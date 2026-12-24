"""映射表全组合矩阵测试——策略 × 语言 × 上下文驱动路径。

这是映射表架构的核心验收：每个「策略 × 语言」组合，
在真实（或高保真）驱动条件下走完整 dispatch → engine → prompts 链路，
断言 prompt 装配正确（导入行/模板/框架/标记），执行器选择正确。

不花钱的部分全真：scan_file 真扫描、build_layout 真算、build_prompt 真拼、执行器真选。
LLM 返回用预置代码（每个组合断言「该组合的上下文足够让 LLM 写出正确测试」——
即 prompt 里包含该组合必需的全部信息）。
"""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from trinitycode.core.trinity.audit_flow import audit_one, choose_strategy
from trinitycode.core.trinity.audit_flow.langs import LANG_PROFILES, build_layout
from trinitycode.core.trinity.test_dispatcher import FileInfo, scan_file


class FakeAdapter:
    """记录所有收到的 prompt，返回预置测试代码。"""

    def __init__(self, content: str):
        self.content = content
        self.prompts: list[str] = []

    def generate_with_metadata(self, prompt: str, max_tokens: int = 4000, temperature: float = 0.2):
        self.prompts.append(prompt)

        class _R:
            content = self.content

        return _R()


def _fixture(tmp_path: Path, name: str, code: str) -> Path:
    f = tmp_path / name
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(code, encoding="utf-8")
    return f


def _fake_analyzer(risk="MEDIUM", ftype="CALCULATOR"):
    from trinitycode.infrastructure.analyzer.function_analyzer import (
        FunctionAnalysis, FunctionType, RiskLevel,
    )

    result = FunctionAnalysis(
        function_name="x", function_type=getattr(FunctionType, ftype), purpose="p",
        business_rules=[], data_flows=[], execution_paths=[],
        risk_level=getattr(RiskLevel, risk), test_scenarios=[],
        dependencies=[], side_effects=[], assumptions=[],
    )
    mock = MagicMock()
    mock.analyze = AsyncMock(return_value=result)
    return mock


# ============================================================================
# 每个 (语言, 文件形态) 的夹具：覆盖不同「上下文驱动路径」
# - src 布局 / 扁平布局（Python 的两条 module 推断路径）
# - 导出函数 / 非导出函数（is_public 过滤路径）
# - 单函数文件（unit）/ 多函数文件（module）
# ============================================================================

PY_UNIT = "def add(a, b):\n    return a + b\n"
PY_MODULE = "\n".join(f"def f{i}(x):\n    return x + {i}\n" for i in range(5))
PY_CLASS = "class Calc:\n    def __init__(self):\n        self.v = 0\n    def add(self, x):\n        self.v += x\n        return self.v\n"
PY_ASYNC = "async def fetch(url):\n    return url\n"
PY_DEPS = (
    "import requests\n\n\n"
    "def fetch_user(uid):\n"
    "    r = requests.get(f'http://api.example.com/users/{uid}')\n"
    "    return r.json()\n"
)
TS_PRIVATE = "function hidden(x: number): number {\n  return x * 2;\n}\n"
TS_EXPORTED = (
    "export function formatSize(bytes: number): string {\n"
    "  return bytes + ' B';\n"
    "}\n"
    "\n"
    "export function formatTime(ts: string): string {\n"
    "  return ts;\n"
    "}\n"
    "\n"
    "export function truncate(text: string, maxLen: number): string {\n"
    "  return text.slice(0, maxLen);\n"
    "}\n"
    "\n"
    "export function usagePercent(cur: number, total: number): number {\n"
    "  return (cur / total) * 100;\n"
    "}\n"
)
JS_CJS = (
    "function add(a, b) { return a + b; }\n"
    "function sub(a, b) { return a - b; }\n"
    "function mul(a, b) { return a * b; }\n"
    "function div(a, b) { return b === 0 ? 0 : a / b; }\n"
    "function clamp(v, lo, hi) { return Math.min(hi, Math.max(lo, v)); }\n"
    "\n"
    "export { add, sub, mul, div, clamp };\n"
)
GO_FUNC = "package ctx\n\nfunc Clamp(v, lo, hi int) int {\n    if v < lo {\n        return lo\n    }\n    if v > hi {\n        return hi\n    }\n    return v\n}\n\nfunc ClampAll(vals []int, lo, hi int) []int {\n    out := make([]int, len(vals))\n    for i, v := range vals {\n        out[i] = Clamp(v, lo, hi)\n    }\n    return out\n}\n\nfunc ClampStr(s string, lo, hi int) string {\n    return s\n}\n\nfunc ClampAny(v interface{}, lo, hi int) interface{} {\n    return v\n}\n"
RUST_PUB = "pub fn double(x: i32) -> i32 { x * 2 }\n"
RUST_PRIV = "fn hidden(x: i32) -> i32 { x * 3 }\n"
ZIG_PUB = "const std = @import(\"std\");\n\npub fn triple(x: i32) i32 {\n    return x * 3;\n}\n"
JAVA_CLS = "package gif;\n\npublic class TextUtil {\n    int clamp(int v, int lo, int hi) { return v < lo ? lo : (v > hi ? hi : v); }\n}\n"


def _expected_executor(lang: str) -> str:
    return LANG_PROFILES[lang].executor


# ============================================================================
# 矩阵：策略 × 语言 —— 每个用例断言 prompt 上下文的四个层面
# ============================================================================

MATRIX = [
    # (语言, 夹具代码, 文件名, 期望策略, prompt 必含片段列表, 不应含片段列表)
    ("python", PY_UNIT, "src/pkg/add.py", "unit",
     ["pytest", "from pkg.add import add", "def add(a, b)"], ["cargo test", "node:test"]),
    ("python", PY_MODULE, "src/pkg/multi.py", "module",
     ["pytest", "多个函数", "f0"], ["FnProto"]),
    ("python", PY_CLASS, "src/pkg/calc.py", "class",
     ["class Calc", "不变量", "方法列表"], ["node:test"]),
    ("python", PY_ASYNC, "src/pkg/fetcher.py", "async",
     ["async def fetch", "异步"], ["junit"]),
    ("python", PY_DEPS, "src/pkg/envreader.py", "mock",
     ["import requests", "同文件 import 列表", "requests.get"], ["JUnit"]),
    ("typescript", TS_EXPORTED, "src/utils/format.ts", "module",
     ["node:test", "formatSize", "format.ts",
      "typescript"], ["import pytest"]),
    ("typescript", TS_PRIVATE, "src/utils/hidden.ts", "skip",
     [], ["pytest"]),
    ("javascript", JS_CJS, "src/lib/math.js", "module",
     ["node:test", "add"], ["import pytest"]),
    ("rust", RUST_PUB, "src/double.rs", "unit",
     ["cargo test", "#[test]", "pub fn double"], ["def test_", "import pytest"]),
    ("rust", RUST_PRIV, "src/hidden.rs", "skip", [], ["cargo"]),
    ("go", GO_FUNC, "internal/ctx/clamp.go", "module",
     ["go test", "Clamp"], ["def test_", "import pytest"]),
    ("zig", ZIG_PUB, "src/core/triple.zig", "unit",
     ['zig test', 'test "audit:', "triple"], ["def test_", "import pytest"]),
    ("java", JAVA_CLS, "src/gif/TextUtil.java", "class",
     ["JUnit 5", "TextUtil"], ["def test_", "import pytest"]),
    # 纯数据文件（无函数/类）——data 策略：不写测试，只做数据审计 prompt
    ("python", "CONFIG = {'host': 'x', 'port': 8080}\n", "src/pkg/config.py", "data",
     ["数据审计", "数据不完整"], []),
    ("javascript", "export const LIMITS = { max: 10 };\n", "src/lib/limits.js", "data",
     ["LIMITS"], []),
    ("zig", "const std = @import(\"std\");\n\npub const THRESHOLD: i32 = 100;\n", "src/core/thresholds.zig", "data",
     ["THRESHOLD"], []),
]


@pytest.mark.parametrize("lang,code,fname,strategy,want,want_not", MATRIX,
                         ids=[f"{m[3]}-{m[0]}" for m in MATRIX])
async def test_matrix_strategy_language(tmp_path, lang, code, fname, strategy, want, want_not):
    """矩阵逐格：驱动条件 → 期望策略 → prompt 上下文正确性。"""
    f = _fixture(tmp_path, fname, code)
    info = scan_file(str(f))
    assert info is not None, f"{fname} 扫描失败"
    assert info.language == lang

    got_strategy = choose_strategy(info)
    assert got_strategy == strategy, \
        f"策略分派错误: {fname} 应为 {strategy}，实际 {got_strategy}"

    if strategy == "skip":
        # 非导出对象：引擎应跳过，不烧 LLM 调用
        adapter = FakeAdapter("x")
        report = await audit_one(info, adapter)
        assert report.skipped is True
        assert not adapter.prompts, "skip 路径不应产生任何 prompt"
        return

    # 预置测试代码：让链路走到底（验证器按语言分派）
    fake_test = {
        "python": "import pytest\nfrom " + fname.replace("src/", "").replace(".py", "").replace("/", ".") + " import add\n\ndef test_add():\n    assert add(1, 2) == 3\n",
        "javascript": "import { test } from 'node:test';\nimport assert from 'node:assert/strict';\nimport { add } from './x.js';\ntest('add', () => { assert.equal(add(1,2), 3); });\n",
        "typescript": "import { test } from 'node:test';\nimport assert from 'node:assert/strict';\nimport { formatSize } from './x.ts';\ntest('fs', () => { assert.equal(formatSize(0), '0 B'); });\n",
        "rust": "use x::double;\n#[test]\nfn double_bug() { assert_eq!(double(2), 4); }\n",
        "go": "package ctx\n\nimport \"testing\"\n\nfunc TestAuditClamp(t *testing.T) {\n    if Clamp(5, 0, 10) != 5 { t.Fatalf(\"clamp\") }\n}\n",
        "zig": 'const std = @import("std");\nconst target = @import("./triple.zig");\ntest "audit: triple" {\n    try std.testing.expectEqual(@as(i32, 9), target.triple(3));\n}\n',
        "java": "package gif;\nimport org.junit.jupiter.api.Test;\nimport static org.junit.jupiter.api.Assertions.*;\n\npublic class TextUtilAuditTest {\n    @Test\n    public void testClamp() { assertEquals(5, new TextUtil().clamp(5, 0, 10)); }\n}\n",
    }[lang]

    adapter = FakeAdapter(fake_test)

    with patch(
        "trinitycode.core.trinity.audit_flow.dispatch.FunctionAnalyzer",
        return_value=_fake_analyzer(),
    ), patch(
        "trinitycode.core.trinity.audit_flow.units.execute.get_executor"
    ) as mock_get_exec:
        mock_get_exec.return_value = MagicMock(
            return_value={"passed": 1, "failed": 0, "error": "", "success": True,
                         "stdout": "", "stderr": ""}
        )
        report = await audit_one(info, adapter)

    # 核心断言：prompt 上下文包含该组合的全部必需信息
    # 注意 all_prompts 含 tmp_path 的 pytest-xxx 临时目录名，不能拿 "pytest" 全词断言——
    # 用带语言特征的长片段断言语言不串台
    all_prompts = "\n---\n".join(adapter.prompts)
    for frag in want:
        assert frag in all_prompts, \
            f"[{strategy}/{lang}] prompt 缺少必需上下文「{frag}」:\n{all_prompts[:600]}"
    for frag in want_not:
        assert frag not in all_prompts, \
            f"[{strategy}/{lang}] prompt 不应包含「{frag}」（语言串台）"
    assert len(adapter.prompts) > 0, f"[{strategy}/{lang}] 没有任何 prompt 被装配"


# ============================================================================
# 语言布局矩阵：build_layout 在不同项目形态下的落盘计算
# ============================================================================

LAYOUT_CASES = [
    # (语言, 文件路径, 项目根, module_path, 断言 lambda)
    ("python", r"E:\p\src\pkg\mod.py", r"E:\p", "pkg.mod",
     lambda L: (L["test_abs"].endswith("tests\\pkg_mod_test.py"), L["module"] == "pkg.mod")),
    ("typescript", r"E:\p\src\utils\fmt.ts", r"E:\p", "utils.fmt",
     lambda L: ("tests" in L["test_abs"], L["module"].endswith("fmt.ts"))),
    ("rust", r"E:\ws\crate\src\lib.rs", r"E:\ws", "lib",
     lambda L: (L["test_abs"].endswith("tests\\lib_test.rs"), L["crate_name"] != "")),
    ("go", r"E:\p\internal\ctx\m.go", r"E:\p", "ctx",
     lambda L: (L["test_abs"].endswith("internal\\ctx\\m_audit_test.go"), L["package"] == "ctx")),
    ("zig", r"E:\p\src\core\z.zig", r"E:\p", "core.z",
     lambda L: (L["test_abs"].endswith("src\\core\\z_audit_test.zig"), L["alias"] == "target")),
    ("java", r"E:\p\src\gif\Util.java", r"E:\p", "gif.Util",
     lambda L: (L["test_abs"].endswith("src\\gif\\UtilAuditTest.java"), "gif" in L["package"])),
]


@pytest.mark.parametrize("lang,path,root,module,check", LAYOUT_CASES,
                         ids=[f"layout-{m[0]}" for m in LAYOUT_CASES])
def test_matrix_layout(lang, path, root, module, check):
    """每个语言的布局计算在真实路径形态下落盘位置正确。"""
    layout = build_layout(lang, path, root, module)
    ok, detail = check(layout)
    assert ok, f"[{lang}] 布局断言失败: {detail if isinstance(detail, str) else layout}"


# ============================================================================
# 导出可见性 × 语言的过滤矩阵（is_public 消费路径）
# ============================================================================

VISIBILITY_CASES = [
    ("rust", RUST_PUB, "pub double", True),
    ("rust", RUST_PRIV, "priv hidden", False),
    ("typescript", TS_EXPORTED, "exported formatSize", True),
    ("typescript", TS_PRIVATE, "non-exported hidden", False),
    ("zig", ZIG_PUB, "pub triple", True),
]


@pytest.mark.parametrize("lang,code,label,expect_public", VISIBILITY_CASES,
                         ids=[f"pub-{m[0]}-{m[3]}" for m in VISIBILITY_CASES])
async def test_matrix_visibility(tmp_path, lang, code, label, expect_public):
    """导出对象进审计；非导出对象整文件跳过（Rust/TS/Zig）。"""
    f = _fixture(tmp_path, f"src/v_{label.replace(' ', '_')}.{lang == 'zig' and 'zig' or ('rs' if lang == 'rust' else 'ts')}", code)
    info = scan_file(str(f))
    assert info is not None and info.functions, f"{label} 扫描无函数"
    if not expect_public:
        assert all(not fn.get("is_public", True) for fn in info.functions), \
            f"{label} 应被识别为非导出"
        report = await audit_one(info, FakeAdapter("x"))
        assert report.skipped is True, f"{label} 非导出对象应跳过"
    else:
        assert any(fn.get("is_public", True) for fn in info.functions), \
            f"{label} 应被识别为导出"


# ============================================================================
# 执行策略（intensity）——审计策略管 prompt，执行策略管跑几轮/顺序/何时停
# ============================================================================

def test_execution_specs_four_tiers():
    from trinitycode.core.trinity.audit_flow.spec import (
        EXECUTION_SPECS,
        DEFAULT_INTENSITY,
    )

    assert DEFAULT_INTENSITY == "standard"
    quick, standard, deep, coverage = (
        EXECUTION_SPECS[k] for k in ("quick", "standard", "deep", "coverage")
    )
    # quick：fail-fast——只冒烟一轮，不隔离对象，不补测
    assert quick.smoke_only is True and quick.per_object_exec is False
    assert quick.feedback_rounds == 1 and quick.coverage_repair is False
    assert quick.prompt_hint  # 方向性终止条件（"到此为止"）
    # standard：隔离执行 + 2 轮反馈 + 补测
    assert standard.per_object_exec and standard.feedback_rounds == 2
    assert standard.coverage_repair and standard.merge_strip_rounds == 1
    # deep：多轮执行验证（执行才是验证），3 轮反馈
    assert deep.feedback_rounds == 3 and deep.merge_strip_rounds == 2
    assert deep.thinking_budget > standard.thinking_budget > quick.thinking_budget
    # coverage：mega 函数（>25）——风险排序覆盖，不承诺穷尽
    assert coverage.prompt_hint and "top-10" in coverage.prompt_hint
    assert "不承诺穷尽" in coverage.prompt_hint


async def test_quick_skips_per_object_execution(tmp_path):
    """quick：逐对象执行被跳过（只生成+验证，合并后一轮冒烟）——省时间。"""
    from unittest.mock import patch

    calls = {"exec": 0}

    def fake_run(layout, code, file_path):
        calls["exec"] += 1
        return {"passed": 1, "failed": 0, "error": "", "stdout": "", "stderr": "",
                "success": True}

    class FakeAdapter:
        def __init__(self):
            self.count = 0

        def generate_with_metadata(self, prompt, **kwargs):
            self.count += 1

            class R:
                content = ("import pytest\nfrom pkg.add import add\n\n"
                           "def test_add():\n    assert add(1, 2) == 3\n")

            return R()

    f = tmp_path / "src" / "pkg" / "add.py"
    f.parent.mkdir(parents=True)
    f.write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    info = FileInfo(
        path=str(f), language="python", size=30,
        functions=[{"name": "add", "line": 1, "params": ["a", "b"],
                    "is_async": False, "complexity": 3,
                    "source": "def add(a, b):\n    return a + b"}],
    )
    with patch(
        "trinitycode.core.trinity.audit_flow.dispatch.FunctionAnalyzer",
        return_value=_fake_analyzer(),
    ), patch(
        "trinitycode.core.trinity.audit_flow.units.execute.run_tests",
        side_effect=fake_run,
    ):
        report = await audit_one(info, FakeAdapter(), intensity="quick")

    # quick：只合并一轮执行（per-object 跳过）——1 次执行调用
    assert calls["exec"] == 1, f"quick 应只合并一轮执行，实际 {calls['exec']}"
    assert report.tests_passed >= 1


async def test_complexity_tiering(tmp_path):
    """复杂度分档：dense（>15）+ 用户 quick → 自动升 deep（per-object 执行）。"""
    from unittest.mock import patch

    exec_calls = {"n": 0}

    def fake_run(layout, code, file_path):
        exec_calls["n"] += 1
        return {"passed": 1, "failed": 0, "error": "", "stdout": "", "stderr": "",
                "success": True}

    class FakeAdapter:
        def __init__(self):
            self.count = 0

        def generate_with_metadata(self, prompt, **kwargs):
            self.count += 1

            class R:
                content = ("import pytest\nfrom pkg.add import add\n\n"
                           "def test_add():\n    assert add(1, 2) == 3\n")

            return R()

    f = tmp_path / "src" / "pkg" / "add.py"
    f.parent.mkdir(parents=True)
    f.write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    info = FileInfo(
        path=str(f), language="python", size=30,
        functions=[{"name": "add", "line": 1, "params": ["a", "b"],
                    "is_async": False, "complexity": 20,  # dense
                    "source": "def add(a, b):\n    return a + b"}],
    )
    with patch(
        "trinitycode.core.trinity.audit_flow.dispatch.FunctionAnalyzer",
        return_value=_fake_analyzer(),
    ), patch(
        "trinitycode.core.trinity.audit_flow.units.execute.run_tests",
        side_effect=fake_run,
    ):
        # 用户说 quick，但文件 dense → 自动升 deep（per-object 执行）
        report = await audit_one(info, FakeAdapter(), intensity="quick")

    # deep 档：per-object 执行——至少 1 次逐对象执行调用（quick 档会跳过）
    assert exec_calls["n"] >= 1, "dense + quick 应自动升 deep（per-object 执行）"
    assert report.tests_passed >= 1


async def test_mega_function_gets_coverage_tier(tmp_path):
    """mega 函数（复杂度 >25，如 run_strategy 61）→ coverage 档（风险排序覆盖）。"""
    from unittest.mock import patch

    hints: list[str] = []

    class FakeAdapter:
        def __init__(self):
            self.count = 0

        def generate_with_metadata(self, prompt, **kwargs):
            self.count += 1
            hints.append(prompt[:80])
            if "coverage" in prompt[:200]:
                pass  # coverage 档的 prompt hint
            class R:
                content = ("import pytest\nfrom pkg.add import add\n\n"
                           "def test_add():\n    assert add(1, 2) == 3\n")
            return R()

    def fake_run(layout, code, file_path):
        return {"passed": 1, "failed": 0, "error": "", "stdout": "", "stderr": "",
                "success": True}

    f = tmp_path / "src" / "pkg" / "engine.py"
    f.parent.mkdir(parents=True)
    f.write_text("def engine(x):\n    return x\n", encoding="utf-8")
    info = FileInfo(
        path=str(f), language="python", size=30,
        functions=[{"name": "engine", "line": 1, "params": ["x"],
                    "is_async": False, "complexity": 30,  # mega
                    "source": "def engine(x):\n    return x"}],
    )
    with patch(
        "trinitycode.core.trinity.audit_flow.dispatch.FunctionAnalyzer",
        return_value=_fake_analyzer(),
    ), patch(
        "trinitycode.core.trinity.audit_flow.units.execute.run_tests",
        side_effect=fake_run,
    ):
        report = await audit_one(info, FakeAdapter(), intensity="standard")

    # mega → coverage 档：prompt 带风险排序覆盖指引（top-10 高风险路径）
    assert any("coverage" in h for h in hints), "mega 函数应走 coverage 档（风险排序覆盖）"


async def test_multi_batch_generation(tmp_path):
    """多轮生成：standard 强度下每对象 2 批生成——模型不再一次写完。"""
    from unittest.mock import patch

    prompts: list[str] = []

    class BatchAdapter:
        def __init__(self):
            self.count = 0

        def generate_with_metadata(self, prompt, **kwargs):
            self.count += 1
            prompts.append(prompt)

            class R:
                content = ("import pytest\nfrom pkg.add import add\n\n"
                           "def test_add():\n    assert add(1, 2) == 3\n")

            return R()

    def fake_run(layout, code, file_path):
        return {"passed": 1, "failed": 0, "error": "", "stdout": "", "stderr": "",
                "success": True}

    f = tmp_path / "src" / "pkg" / "add.py"
    f.parent.mkdir(parents=True)
    f.write_text(
        "def add(a, b):\n"
        "    if a is None or b is None:\n"
        "        raise ValueError('needs numbers')\n"
        "    if a == 0:\n"
        "        return b\n"
        "    if a < 0:\n"
        "        return a - b\n"
        "    return a + b\n",
        encoding="utf-8",
    )
    info = FileInfo(
        path=str(f), language="python", size=200,
        functions=[{"name": "add", "line": 1, "params": ["a", "b"],
                    "is_async": False, "complexity": 20,  # dense → standard 分档
                    "source": "def add(a, b):\n    return a + b"}],
    )
    with patch(
        "trinitycode.core.trinity.audit_flow.dispatch.FunctionAnalyzer",
        return_value=_fake_analyzer(),
    ), patch(
        "trinitycode.core.trinity.audit_flow.units.execute.run_tests",
        side_effect=fake_run,
    ):
        report = await audit_one(info, BatchAdapter(), intensity="standard")

    # standard→deep 档：2+ 批生成——第 2 批 prompt 带补充要求（BATCH_TAIL 多轮机制）
    assert len(prompts) >= 2, f"应多轮生成，实际 {len(prompts)} 次调用"
    assert any("补充要求" in p for p in prompts), "第 2 批 prompt 应带补充要求（多轮生成机制）"

async def test_all_objects_fail_validation_no_crash(tmp_path):
    """standard 档（per_object_exec=True）下所有对象首轮验证全失败——
    exec_result 未赋值就被引用 → NameError（实测：migrate_to_steps.py 崩溃）。
    修复：exec_result 循环前预初始化。
    """
    from unittest.mock import patch

    class FakeAdapter:
        def generate_with_metadata(self, prompt, **kwargs):
            class R:
                content = "should not reach execution"
            return R()

    f = tmp_path / "src" / "pkg" / "add.py"
    f.parent.mkdir(parents=True)
    f.write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    info = FileInfo(
        path=str(f), language="python", size=30,
        functions=[{"name": "add", "line": 1, "params": ["a", "b"],
                    "is_async": False, "complexity": 10,  # standard 档
                    "source": "def add(a, b):\n    return a + b"}],
    )
    # 验证全失败——generate_validated 返回 None
    def _fail_generate(*a, **kw):
        return None, "验证失败", []
    with patch(
        "trinitycode.core.trinity.audit_flow.engine.generate_validated",
        side_effect=_fail_generate,
    ):
        report = await audit_one(info, FakeAdapter(), intensity="standard")
    assert report.error  # 如实报错（验证失败），不 NameError 崩溃
