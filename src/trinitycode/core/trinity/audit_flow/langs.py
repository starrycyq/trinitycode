"""语言映射表——每种语言的测试形态差异，无编排逻辑。

与 spec.py 分工一致：spec.py 描述策略差异，本文件描述语言差异。
引擎（engine.py）只有一份编排代码，语言差异全部来自这里的 LangProfile。

一个语言要接入审计，只需要：
1. 在 LANG_PROFILES 加一条数据（模板/导入行/测试文件位置/执行器）
2. 在 local_executors 有对应执行器
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Callable


# ============================================================================
# 模板：参数是 (import_line, fn_name)，返回告诉 LLM「这个语言的测试长什么样」
# ============================================================================


def _template_python(import_line: str, fn: str) -> str:
    return (
        "## 模板（Python/pytest 示例）\n"
        "```python\n"
        "import pytest\n"
        f"{import_line}\n\n"
        f"def test_{fn}_bug_scenario():\n"
        "    # Bug: 描述发现的 bug\n"
        f"    result = {fn}(...)\n"
        "    assert result == expected_value  # 强断言：验证具体值\n"
        "    # 不要用 assert result is not None（弱断言）\n"
        "```\n\n"
    )


def _template_node(import_line: str, fn: str) -> str:
    return (
        "## 模板（Node.js node:test 示例）\n"
        "```javascript\n"
        "import { test } from 'node:test';\n"
        "import assert from 'node:assert/strict';\n"
        f"{import_line}\n\n"
        f"test('{fn}: bug scenario', () => {{\n"
        "  // Bug: 描述发现的 bug\n"
        f"  const result = {fn}(...);\n"
        "  assert.equal(result, expected_value);  // 强断言：验证具体值\n"
        "  // 不要用 assert.ok(result) / assert.notEqual(result, undefined)（弱断言）\n"
        "});\n"
        "```\n\n"
    )


def _template_rust(import_line: str, fn: str) -> str:
    return (
        "## 模板（Rust/cargo test 示例）\n"
        "```rust\n"
        f"{import_line}\n\n"
        "#[test]\n"
        f"fn {fn}_bug_scenario() {{\n"
        "    // Bug: 描述发现的 bug\n"
        f"    let result = {fn}(...);\n"
        "    assert_eq!(result, expected_value);  // 强断言：验证具体值\n"
        "    // 不要用 assert!(result.is_some())（弱断言）\n"
        "}\n"
        "```\n\n"
    )


def _template_go(import_line: str, fn: str) -> str:
    camel = fn[:1].upper() + fn[1:]
    return (
        "## 模板（Go/go test 示例）\n"
        "```go\n"
        "// 与被测源码同 package，不需要 import 被测包\n"
        f"func TestAudit{camel}(t *testing.T) {{\n"
        "    // Bug: 描述发现的 bug\n"
        f"    result := {fn}(...)\n"
        "    if result != expected_value {\n"
        '        t.Fatalf("expected %v, got %v", expected_value, result)  // 强断言\n'
        "    }\n"
        "}\n"
        "```\n\n"
    )


def _template_java(import_line: str, fn: str) -> str:
    cls = fn[:1].upper() + fn[1:]
    return (
        "## 模板（Java/JUnit 5 示例）\n"
        "```java\n"
        "// 与被测类同 package，不需要 import 被测类\n"
        "import org.junit.jupiter.api.Test;\n"
        "import static org.junit.jupiter.api.Assertions.*;\n\n"
        f"public class {cls}AuditTest {{\n"
        "    @Test\n"
        f"    public void test{cls}BugScenario() {{\n"
        "        // Bug: 描述发现的 bug\n"
        f"        var result = new {cls}().someMethod(...);\n"
        "        assertEquals(expected_value, result);  // 强断言：验证具体值\n"
        "        // 不要用 assertNotNull(result)（弱断言）\n"
        "    }\n"
        "}\n"
        "```\n\n"
    )


def _template_zig(import_line: str, fn: str, alias: str = "target") -> str:
    return (
        "## 模板（Zig/zig test 示例）\n"
        "```zig\n"
        "const std = @import(\"std\");\n"
        f"{import_line}\n\n"
        f'test "audit: {fn} bug scenario" {{\n'
        "    // Bug: 描述发现的 bug\n"
        f"    const result = {alias}.{fn}(...);\n"
        "    try std.testing.expectEqual(expected_value, result);  // 强断言：验证具体值\n"
        "}\n"
        "```\n\n"
    )


# ============================================================================
# 语言画像
# ============================================================================


@dataclass(frozen=True)
class LangProfile:
    """一种语言的测试形态差异。"""

    name: str                       # python / javascript / typescript / rust / go / java / zig
    fence: str                      # 源码代码块围栏语言
    framework: str                  # 测试框架（写进 prompt）
    executor: str                   # local_executors 注册名
    suffix: str                     # 测试文件名后缀
    marker: str                     # 测试函数标记（test_ / test( / #[test] / func Test / @Test / test "audit:）
    test_location: str              # 测试文件位置说明（{rel} 占位）
    import_template: str            # 导入被测对象的行（{...} 占位由 layout 填）
    template: Callable[[str, str], str]      # (import_line, fn_name) -> 模板
    gen_requirements: str           # {name} {import_line} {marker} 占位
    module_prefix_style: str = "python"      # 模块路径风格（决定 layout 计算方式）


LANG_PROFILES: dict[str, LangProfile] = {
    "python": LangProfile(
        name="python",
        fence="python",
        framework="pytest",
        executor="pytest_executor",
        suffix="_test.py",
        marker="test_",
        test_location="项目 tests/ 目录，文件名: {rel}",
        import_template="from {module} import {obj}",
        template=_template_python,
        gen_requirements=(
            "1. 使用 pytest 框架\n"
            "2. 测试函数命名: test_{name}_<scenario>\n"
            "3. 导入被测对象: {import_line}\n"
            "4. 每个测试前用注释说明这个测试针对什么 bug 或边界\n"
            "5. 直接输出测试代码，不要 markdown 围栏，不要解释"
        ),
    ),
    "javascript": LangProfile(
        name="javascript",
        fence="javascript",
        framework="node:test",
        executor="node_test_executor",
        suffix=".test.js",
        marker="test(",
        test_location="项目 tests/ 目录，文件名: {rel}（用 node --test 执行）",
        import_template="import {{ {obj} }} from '{module}'",
        template=_template_node,
        gen_requirements=(
            "1. 使用 Node.js 内置测试框架 node:test（import { test } from 'node:test'）+ node:assert/strict\n"
            "2. 测试命名: test('<{name} 场景>', () => { ... })\n"
            "3. 导入被测对象: {import_line}\n"
            "4. 每个测试前用注释说明针对什么 bug 或边界\n"
            "5. 直接输出测试代码，不要 markdown 围栏，不要解释"
        ),
        module_prefix_style="esm",  # ESM 导入（不是 python——子智能体抓的真 bug：默认 python 走死分支）
    ),
    "typescript": LangProfile(
        name="typescript",
        fence="typescript",
        framework="node:test",
        executor="node_test_executor",
        suffix=".test.ts",
        marker="test(",
        test_location="项目 tests/ 目录，文件名: {rel}（用 node --test 直接执行 TS，Node 原生类型擦除）",
        import_template="import {{ {obj} }} from '{module}.ts'",
        template=_template_node,
        gen_requirements=(
            "1. 使用 Node.js 内置测试框架 node:test（import { test } from 'node:test'）+ node:assert/strict\n"
            "2. 测试命名: test('<{name} 场景>', () => { ... })\n"
            "3. 导入被测对象: {import_line}（相对路径必须带 .ts 后缀）\n"
            "4. 每个测试前用注释说明针对什么 bug 或边界\n"
            "5. 直接输出测试代码，不要 markdown 围栏，不要解释"
        ),
        module_prefix_style="esm",  # TS 也 ESM（带 .ts 后缀）
    ),
    "rust": LangProfile(
        name="rust",
        fence="rust",
        framework="cargo test",
        executor="cargo_test_executor",
        suffix="_test.rs",
        marker="#[test]",
        test_location="crate 的 tests/ 目录（集成测试），文件名: {rel}",
        import_template="use {crate_name}::{module}::{obj};",
        template=_template_rust,
        gen_requirements=(
            "1. 使用 cargo test（#[test] 标注的函数），测试文件是集成测试（tests/ 目录）\n"
            "2. 测试函数命名: fn {name}_<scenario>()\n"
            "3. 导入被测对象: {import_line}\n"
            "4. 每个测试前用注释说明针对什么 bug 或边界\n"
            "5. 直接输出测试代码，不要 markdown 围栏，不要解释"
        ),
        module_prefix_style="rust",
    ),
    "go": LangProfile(
        name="go",
        fence="go",
        framework="go test",
        executor="go_test_executor",
        suffix="_audit_test.go",
        marker="func TestAudit",
        test_location="与被测源码同目录（同 package），文件名: {rel}",
        import_template="",   # 同包测试不需要 import 被测包
        template=_template_go,
        gen_requirements=(
            "1. 使用 go test（func Test 函数，package 必须是 {package}）\n"
            "2. 测试函数命名: func TestAudit<{name}驼峰>(t *testing.T)\n"
            "3. 同包测试，直接调用函数名，不要 import 被测包\n"
            "4. 每个测试前用注释说明针对什么 bug 或边界\n"
            "5. 直接输出测试代码，不要 markdown 围栏，不要解释"
        ),
        module_prefix_style="go",
    ),
    "java": LangProfile(
        name="java",
        fence="java",
        framework="JUnit 5（junit-platform-console-standalone）",
        executor="junit_executor",
        suffix="AuditTest.java",
        marker="@Test",
        test_location="与被测源码同目录（同 package，package-private 成员才能访问），文件名: {rel}",
        import_template="",   # 同包测试不需要 import 被测类
        template=_template_java,
        gen_requirements=(
            "1. 使用 JUnit 5（org.junit.jupiter.api.Test，断言用 org.junit.jupiter.api.Assertions）\n"
            "2. 测试方法命名: test{name}场景；测试类名必须是 {name_camel}AuditTest 且 public\n"
            "   （文件按这个类名落盘，类名与文件名必须一致）\n"
            "3. 同包测试，直接调用方法名，不要 import 被测类\n"
            "4. 每个测试前用注释说明针对什么 bug 或边界\n"
            "5. 直接输出测试代码，不要 markdown 围栏，不要解释"
        ),
        module_prefix_style="java",
    ),
    "zig": LangProfile(
        name="zig",
        fence="zig",
        framework="zig test",
        executor="zig_test_executor",
        suffix="_audit_test.zig",
        marker='test "audit:',
        test_location="与被测源码同目录（相对 @import 才在模块内），文件名: {rel}",
        import_template='const {alias} = @import("{module}");',
        template=_template_zig,
        gen_requirements=(
            "1. 使用 zig test（test \"audit: ...\" 块）\n"
            "2. 测试命名: test \"audit: {name} <场景>\"（必须以此前缀开头，执行时按前缀过滤）\n"
            "3. 导入被测对象: {import_line}\n"
            "4. 每个测试前用注释说明针对什么 bug 或边界\n"
            "5. 环境是 zig 0.16：std.ArrayList(u8) 已改为 unmanaged，不要用 .init(allocator)；\n"
            "   需要缓冲时用 std.heap.ArenaAllocator + 其 writer，或用固定大小数组 + 手写 writer\n"
            "6. Zig 只有 for (items) |x| 和 while (cond)，没有 C 风格的 for (i := 0; ...)；\n"
            "   被测函数在另一个文件里调用你的 writer，所以自定义 writer 的方法必须声明为 pub\n"
            "   （anytype 参数照样要求 pub，否则报 'is not marked pub'）\n"
            "7. 直接输出测试代码，不要 markdown 围栏，不要解释"
        ),
        module_prefix_style="zig",
    ),
}


# ============================================================================
# 语言布局：把路径/项目结构换算成语言自己的说法（纯确定性，无 LLM）
# ============================================================================


def _posix_rel(from_dir: str, to_path: str) -> str:
    """计算相对路径（统一用 / ，并加 ./ 前缀表示模块相对路径）。"""
    try:
        rel = Path(to_path).resolve().relative_to(Path(from_dir).resolve()).as_posix()
    except ValueError:
        import os
        rel = Path(os.path.relpath(str(Path(to_path).resolve()), str(Path(from_dir).resolve()))).as_posix()
    if not rel.startswith(".") and not rel.startswith("/"):
        rel = "./" + rel
    return rel


def _read_package_name(crate_dir: Path) -> str:
    """从 Cargo.toml 读 [lib] name 或 [package] name（连字符转下划线）。"""
    toml = crate_dir / "Cargo.toml"
    if not toml.exists():
        return ""
    try:
        content = toml.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return ""
    m = re.search(r"\[lib\][^\[]*?name\s*=\s*\"([^\"]+)\"", content, re.S)
    if m:
        return m.group(1).replace("-", "_")
    m = re.search(r"\[package\][^\[]*?name\s*=\s*\"([^\"]+)\"", content, re.S)
    return m.group(1).replace("-", "_") if m else ""


def find_crate_root(file_path: str) -> Path:
    """向上找真正含 [package] 的 Cargo.toml 目录（跳过 workspace 根）。"""
    for parent in [Path(file_path).parent, *Path(file_path).parent.parents]:
        toml = parent / "Cargo.toml"
        if toml.exists():
            try:
                if "[package]" in toml.read_text(encoding="utf-8", errors="ignore"):
                    return parent
            except OSError:
                pass
    return Path(file_path).parent


def rust_module_path(file_path: str, crate_root: Path) -> str:
    """src/identifier.rs → identifier；src/a/b.rs → a::b；src/lib.rs → ""（crate 根）。"""
    src_root = crate_root / "src"
    try:
        rel = Path(file_path).resolve().relative_to(src_root.resolve())
    except ValueError:
        return ""
    parts = list(rel.parts)
    if parts and parts[-1] in ("lib.rs", "main.rs", "mod.rs"):
        parts = parts[:-1]
    else:
        parts[-1] = Path(parts[-1]).stem
    return "::".join(parts)


def go_package_name(file_path: str) -> str:
    """读取 Go 源文件第一行的 package 声明。"""
    try:
        for line in Path(file_path).read_text(encoding="utf-8", errors="ignore").splitlines()[:20]:
            m = re.match(r"\s*package\s+(\w+)", line)
            if m:
                return m.group(1)
    except OSError:
        pass
    return "main"


def java_package_and_class(file_path: str) -> tuple[str, str]:
    """从 Java 源文件读 package 与公开类名。"""
    try:
        content = Path(file_path).read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return "", Path(file_path).stem
    pkg = ""
    m = re.search(r"^\s*package\s+([\w.]+)\s*;", content, re.MULTILINE)
    if m:
        pkg = m.group(1)
    cls = Path(file_path).stem
    m2 = re.search(r"public\s+(?:final\s+|abstract\s+)?(?:class|interface|enum)\s+(\w+)", content)
    if m2:
        cls = m2.group(1)
    return pkg, cls


def build_layout(
    language: str,
    file_path: str,
    project_root: str,
    module_path: str,
) -> dict:
    """算出这一语言下「测试文件放哪、怎么导入、用什么围栏」。

    python 的 module_path 由 info.infer_module_path 给出（点分模块路径）；
    其他语言在这里自行推导。返回的字典直接喂给提示词单元。
    """
    profile = LANG_PROFILES.get(language) or LANG_PROFILES["python"]
    fp = Path(file_path)
    root = Path(project_root)

    layout = {
        "language": profile.name,
        "fence": profile.fence,
        "framework": profile.framework,
        "executor": profile.executor,
        "suffix": profile.suffix,
        "marker": profile.marker,
        "module": module_path,
        "import_line": "",
        "test_dir": str(root / "tests"),
        "test_rel": "",
        "test_abs": "",
        "package": "",
        "crate_root": "",
        "crate_name": "",
        "alias": "",
        # 权威项目根——executor 用它定位产物（不再各自推断——推断有洞：
        # build.zig 不是标记、策略 3 对 src/ 下文件返回错目录）
        "project_root": str(root),
    }

    if profile.name == "python":
        layout["import_line"] = f"from {module_path} import {{obj}}"
        layout["test_rel"] = f"{module_path.replace('.', '_')}{profile.suffix}"
        layout["test_abs"] = str(root / "tests" / layout["test_rel"])
        return layout

    if profile.name in ("javascript", "typescript"):
        tests_dir = root / "tests"
        stem = fp.stem
        layout["test_rel"] = f"{stem}{profile.suffix}"
        layout["test_abs"] = str(tests_dir / layout["test_rel"])
        layout["module"] = _posix_rel(str(tests_dir), str(fp))
        # .ts 导入必须带后缀；.js 走 Node ESM 规则也显式带后缀
        if profile.name == "javascript" and not layout["module"].endswith(".js"):
            layout["module"] += ".js"
        return layout

    if profile.name == "rust":
        crate_root = find_crate_root(file_path)
        crate_name = _read_package_name(crate_root)
        tests_dir = crate_root / "tests"
        layout["crate_root"] = str(crate_root)
        layout["crate_name"] = crate_name
        layout["test_rel"] = f"{fp.stem}{profile.suffix}"
        layout["test_abs"] = str(tests_dir / layout["test_rel"])
        layout["test_dir"] = str(tests_dir)
        inner = rust_module_path(file_path, crate_root)
        layout["module"] = inner
        return layout

    if profile.name == "go":
        layout["package"] = go_package_name(file_path)
        layout["test_rel"] = f"{fp.stem}{profile.suffix}"
        layout["test_abs"] = str(fp.parent / layout["test_rel"])
        layout["test_dir"] = str(fp.parent)
        layout["module"] = go_package_name(file_path)
        return layout

    if profile.name == "java":
        pkg, cls = java_package_and_class(file_path)
        # 测试文件与源码同目录：同包才能访问 package-private 成员，javac 用 -sourcepath 连源码一起编译
        layout["package"] = pkg
        layout["module"] = f"{pkg}.{cls}" if pkg else cls
        layout["test_rel"] = f"{fp.stem}{profile.suffix}"
        layout["test_abs"] = str(fp.parent / layout["test_rel"])
        layout["test_dir"] = str(fp.parent)
        return layout

    if profile.name == "zig":
        layout["test_rel"] = f"{fp.stem}{profile.suffix}"
        layout["test_abs"] = str(fp.parent / layout["test_rel"])
        layout["test_dir"] = str(fp.parent)
        # 测试文件与被测源码同目录：相对 @import 才落在模块内
        layout["module"] = _posix_rel(str(fp.parent), str(fp))
        layout["alias"] = "target"
        return layout

    return layout


def import_line_for(layout: dict, obj_name: str) -> str:
    """按语言生成「导入被测对象」的那一行（写进 prompt 的模板）。"""
    profile = LANG_PROFILES.get(layout["language"]) or LANG_PROFILES["python"]
    style = profile.module_prefix_style
    if style == "python":
        return f"from {layout['module']} import {obj_name}"
    if profile.name in ("javascript", "typescript"):
        return f"import {{ {obj_name} }} from '{layout['module']}'"
    if style == "rust":
        crate = layout.get("crate_name") or ""
        inner = layout.get("module") or ""
        if crate and inner:
            return f"use {crate}::{inner}::{obj_name};"
        if crate:
            return f"use {crate}::{obj_name};"
        return f"// 无法确定 crate 名，请用 use <crate>::{obj_name};"
    if style == "go":
        return f"// 同包测试，直接调用 {obj_name}()，不要 import"
    if style == "java":
        cls = (layout.get("module") or "").split(".")[-1]
        return f"// 同包测试，直接调用 {cls} 的方法，不要 import"
    if style == "zig":
        return f'const {layout.get("alias") or "target"} = @import("{layout.get("module")}");'
    return ""


def template_for(layout: dict, fn_name: str) -> str:
    """按语言渲染模板文本。"""
    profile = LANG_PROFILES.get(layout["language"]) or LANG_PROFILES["python"]
    import_line = import_line_for(layout, fn_name)
    if profile.name == "zig":
        return _template_zig(import_line, fn_name, alias=layout.get("alias") or "target")
    return profile.template(import_line, fn_name)
