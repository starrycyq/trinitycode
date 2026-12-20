"""基础单元——规则（测试代码验证、失败分类、抢救与剔除）。"""

from __future__ import annotations

import ast
import re
from pathlib import Path


def _bound_names(source_names: list[str], module_imports: list[str]) -> set[str]:
    """模块内真实存在的名字 = 模块级定义 + import 绑定的名字。"""
    bound = set(source_names or [])
    for imp in module_imports or []:
        s = imp.strip()
        m = re.match(r"from\s+[\w.]+\s+import\s+(.+)$", s)
        if m:
            for part in m.group(1).split(","):
                part = part.strip()
                # Python 带括号 import——`from pkg import (a, b, c)`：括号和尾逗号要剥掉，
                # 否则 "(a"、"c)" 被当成绑定名（自审计真发现：验证器自己的 bug）
                if part.startswith("("):
                    part = part[1:]
                if part.endswith(")"):
                    part = part[:-1]
                part = part.strip()
                if " as " in part:
                    part = part.split(" as ")[1].strip()
                if part and part != "*":
                    bound.add(part)
            continue
        m2 = re.match(r"import\s+(.+)$", s)
        if m2:
            for part in m2.group(1).split(","):
                part = part.strip()
                if " as " in part:
                    bound.add(part.split(" as ")[1].strip())
                elif part:
                    bound.add(part.split(".")[0])
    return bound


def validate_test_code(
    test_code: str,
    source_names: list[str],
    source_module: str,
    module_imports: list[str] | None = None,
    extra_allowed_names: list[str] | None = None,
) -> tuple[bool, str]:
    """验证测试代码——语法 / 空壳 / 幻觉导入 / patch 目标 / 弱断言 / pytest 标记。

    弱断言按测试函数整体判断：只有「一个测试函数里全部断言都不验证具体值」才算弱断言；
    有强断言的测试里夹一条 "is not None" 属于合理辅助检查（对象/单例场景），不拦。
    """
    issues = []

    # 语法检查：ast.parse 不查部分语法错误（如多重星号赋值），必须用 compile 全量校验
    try:
        tree = ast.parse(test_code)
        compile(test_code, "<audit_test>", "exec")
    except SyntaxError as e:
        return False, f"语法错误: {e}"

    # 空壳测试检查
    test_func_count = sum(
        1 for n in ast.walk(tree)
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name.startswith("test")
    )
    if test_func_count == 0:
        issues.append("无测试函数（test_*）——疑似空壳测试")

    # 幻觉函数名检查（只检查源模块导入）
    if source_names and source_module:
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                if node.module == source_module or node.module.startswith(source_module + "."):
                    for alias in node.names:
                        imported.add(alias.name)
        hallucinated = imported - set(source_names) - set(extra_allowed_names or [])
        if hallucinated:
            issues.append(f"测试导入了源文件不存在的名字: {', '.join(sorted(hallucinated)[:5])}")

    # patch 目标存在性检查（最常见测试侧错误：patch 了函数参数名/局部变量）
    if module_imports is not None and source_module:
        bound = _bound_names(source_names, module_imports)
        patch_issues: list[str] = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            f = node.func
            fname = f.id if isinstance(f, ast.Name) else (f.attr if isinstance(f, ast.Attribute) else "")
            if fname != "patch" or not node.args:
                continue
            a0 = node.args[0]
            if isinstance(a0, ast.Constant) and isinstance(a0.value, str):
                target = a0.value
                if target == source_module or target.startswith(source_module + "."):
                    last = target.rsplit(".", 1)[1]
                    if last not in bound:
                        patch_issues.append(f'patch("{target}")——模块内不存在名字 {last}')
        if patch_issues:
            issues.append(
                "patch 目标检查失败:\n"
                + "\n".join("  " + p for p in patch_issues[:5])
                + "\n  → patch 的必须是模块内真实存在的名字（import 进来的对象/模块级定义），不能是函数参数名或局部变量"
            )

    # 弱/空断言检查——按测试函数整体判断
    weak_notes: list[str] = []
    lines = test_code.split("\n")

    def _weak_reason(node: ast.Assert) -> str | None:
        """返回弱断言描述；强断言返回 None。"""
        line_content = lines[node.lineno - 1].strip() if node.lineno <= len(lines) else ""
        test = node.test
        if isinstance(test, ast.Constant):
            return f"第{node.lineno}行: {line_content} → 常量断言（不验证任何行为）"
        if isinstance(test, ast.Compare) and len(test.ops) == 1 and isinstance(test.ops[0], ast.IsNot):
            if isinstance(test.comparators[0], ast.Constant) and test.comparators[0].value is None:
                return f"第{node.lineno}行: {line_content} → 只检查非 None（不验证值/行为）"
        if isinstance(test, (ast.Name, ast.Attribute)):
            return f"第{node.lineno}行: {line_content} → 纯真值检查（不验证具体值）"
        return None

    for fn in (
        n for n in ast.walk(tree)
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name.startswith("test")
    ):
        asserts = [a for a in ast.walk(fn) if isinstance(a, ast.Assert)]
        if not asserts:
            weak_notes.append(f"测试函数 {fn.name} 没有任何断言")
            continue
        weak = [w for w in (_weak_reason(a) for a in asserts) if w]
        if weak and len(weak) == len(asserts):
            weak_notes.append(
                f"测试函数 {fn.name} 的断言全部不验证具体值:\n"
                + "\n".join("  " + w for w in weak[:4])
                + "\n  → 修复: 改成 assert result == expected_value；对象实例可用 is / is not / type(...) 断言同一性与类型"
            )

    if weak_notes:
        issues.append("存在弱/空断言，请按以下修复:\n" + "\n".join(weak_notes[:5]))

    # pytest 标记检查
    has_pytest = "pytest" in test_code or any(
        isinstance(d, ast.Attribute) and d.attr in {"mark", "fixture", "raises"}
        for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
        for d in (n.decorator_list or [])
    )
    if not has_pytest:
        issues.append("缺少 pytest 相关内容（import pytest 或装饰器）")

    if issues:
        return False, "; ".join(issues)
    return True, ""


def classify_failures(stdout: str, source_file: str = "") -> tuple[list[str], list[str]]:
    """把 pytest 的失败分成两类（用 -v --tb=short 输出解析）。

    判断依据是 traceback 帧：异常最深处发生在源码文件内 → 可能是审计发现，保留；
    发生在测试文件 / mock 库 / pytest 内部 → 测试写错，应修。
    汇总行的显式原因（如 AssertionError）作为无 traceback 段时的回退。
    """
    findings: list[str] = []
    test_errors: list[str] = []
    src_norm = Path(source_file).as_posix().lower() if source_file else ""

    # 1. 从 --tb=short 的分段解析每个失败测试的异常起源
    origin_by_test: dict[str, str] = {}
    exc_by_test: dict[str, list[str]] = {}
    current_test = ""
    frame_re = re.compile(r"^(.+\.py):(\d+): in (.+)$")
    header_re = re.compile(r"^_+\s*(\S+)\s*_+\s*$")
    for line in stdout.splitlines():
        m = header_re.match(line.strip())
        if m:
            current_test = m.group(1)
            continue
        if not current_test:
            continue
        fm = frame_re.match(line.strip())
        if fm:
            origin_by_test[current_test] = fm.group(1).replace("\\", "/").lower()
            continue
        em = re.match(r"^E\s+([\w.]+(?:Error|Exception|Interrupted)|Failed)\b", line.strip())
        if em:
            exc_by_test.setdefault(current_test, []).append(em.group(1))

    def _origin_is_source(test: str) -> bool:
        origin = origin_by_test.get(test, "")
        if not origin:
            return False
        if src_norm and (origin.endswith(src_norm) or src_norm.endswith(origin)):
            return True
        # 无源文件信息时，帧在 tests/ 或 pytest/mock 库内 → 测试侧
        return not (
            "/tests/" in origin
            or "/site-packages/" in origin
            or origin.startswith("tests/")
        )

    # 2. 汇总行
    summary_failed: list[tuple[str, str]] = []
    for line in stdout.splitlines():
        if line.startswith("FAILED "):
            rest = line[len("FAILED "):]
            name = rest.split(" - ", 1)[0].strip()
            reason = rest.split(" - ", 1)[1].strip() if " - " in rest else ""
            summary_failed.append((name, reason))
        elif line.startswith("ERROR "):
            # 收集/fixture 错误：必然是测试侧问题（源码缺陷不会导致收集失败）
            name = line[len("ERROR "):].split(" - ", 1)[0].strip()
            reason = line[len("ERROR "):].split(" - ", 1)[1].strip() if " - " in line else "ERROR"
            summary_failed.append((name, "__TEST_ERROR__" if not reason else f"__TEST_ERROR__ {reason[:140]}"))

    for name, reason in summary_failed:
        short_name = name.split("::")[-1]
        if reason.startswith("__TEST_ERROR__"):
            test_errors.append(f"{name}: {reason[len('__TEST_ERROR__ '):] or '收集错误'}")
            continue
        # pytest 8.x 的汇总行可能不带原因——以 traceback 帧的起源为准
        if not reason and short_name in exc_by_test:
            excs = exc_by_test[short_name]
            if any(e.startswith("Assertion") or e == "Failed" for e in excs):
                findings.append(name)  # 断言失败本身就是发现（无论异常在哪个文件抛出）
            elif _origin_is_source(short_name):
                findings.append(name)  # 源码内抛出的异常 = 输入校验/健壮性发现
            else:
                test_errors.append(f"{name}: {', '.join(excs[:2])}")  # 测试文件/mock 库内 = 测试 bug
            continue
        if not reason or "AssertionError" in reason:
            findings.append(name)
        else:
            test_errors.append(f"{name}: {reason[:160]}")
    return findings, test_errors


# ============================================================================
# 非 Python 语言的测试代码校验与失败分类
# ============================================================================

# 各语言的强断言写法（弱断言 = 只检查存在/非空，不算审计）
_STRONG_ASSERT_PATTERNS = {
    "javascript": r"assert\.(?:equal|strictEqual|deepEqual|deepStrictEqual|notEqual|throws|rejects|match)\s*\(|expect\s*\(",
    "typescript": r"assert\.(?:equal|strictEqual|deepEqual|deepStrictEqual|notEqual|throws|rejects|match)\s*\(|expect\s*\(",
    "rust": r"assert_eq!|assert_ne!|assert!\s*\(|expect_err|\.unwrap_err\(\)",
    "go": r"t\.(?:Fatalf|Errorf|Fatal|Error)\s*\(|if\s+.*!=",
    "java": r"assert(?:Equals|True|False|NotNull|Null|Throws|ArrayEquals|That)\s*\(",
    "zig": r"expectEqual|expectError|expectEqualStrings|expect\s*\(",
}

# 各语言「测试代码自身有问题」的典型信号（编译/导入/类型错误，不是审计发现）
_TEST_SIDE_MARKERS = {
    "javascript": [
        "ERR_MODULE_NOT_FOUND", "Cannot find module", "SyntaxError", "ReferenceError",
        "TypeError: Cannot read", "is not a function",
    ],
    "typescript": [
        "ERR_MODULE_NOT_FOUND", "Cannot find module", "SyntaxError", "ReferenceError",
        "TypeError: Cannot read", "is not a function", "ERR_UNSUPPORTED_NODE_MODULES_TYPE_STRIPPING",
    ],
    "rust": ["error[E", "error: expected", "error: unresolved import", "cannot find function",
             "unresolved import", "expected one of", "syntax error"],
    "go": ["undefined:", "cannot use", "declared and not used", "imported and not used",
           "no required module provides", "build failed", "syntax error:", "expected ';'"],
    "java": ["error:", "cannot find symbol", "package does not exist", "编译失败"],
    # Zig 的编译错误统一以 "error:" 开头；测试失败则以 "expected ..." 或 "FAIL" 呈现
    "zig": ["error:"],
}

# 各语言「断言失败 = 审计发现」的典型信号
_FINDING_MARKERS = {
    "javascript": ["AssertionError", "not ok", "✖"],
    "typescript": ["AssertionError", "not ok", "✖"],
    "rust": ["assertion `left == right` failed", "panicked at", "FAILED"],
    "go": ["--- FAIL", "FAIL"],
    "java": ["AssertionFailedError", "AssertionError", "Failures:"],
    "zig": ["expected ...", "FAIL", "panic"],
}


def _balanced(code: str) -> bool:
    """括号配平检查（跳过字符串/字符字面量/注释内的括号）。"""
    pairs = {")": "(", "]": "[", "}": "{"}
    stack: list[str] = []
    i = 0
    n = len(code)
    quote = ""
    while i < n:
        c = code[i]
        if quote:
            if c == "\\" and i + 1 < n:
                i += 2
                continue
            if c == quote:
                quote = ""
            i += 1
            continue
        if c in ('"', "'", "`"):
            quote = c
            i += 1
            continue
        if code.startswith("/*", i):
            j = code.find("*/", i + 2)
            i = n if j == -1 else j + 2
            continue
        if code.startswith("//", i):
            j = code.find("\n", i)
            i = n if j == -1 else j + 1
            continue
        if c in "([{":
            stack.append(c)
        elif c in ")]}":
            if not stack or stack.pop() != pairs[c]:
                return False
        i += 1
    return not stack


def validate_structural_test_code(language: str, test_code: str, obj_names: list[str]) -> tuple[bool, str]:
    """非 Python 语言的结构校验——没有 AST，用结构/模式级检查。

    能查：空响应、围栏残留、测试标记、括号配平、占位符、是否引用被测对象、强断言。
    查不了：类型正确性（交给执行器编译阶段）。
    """
    from trinitycode.core.trinity.audit_flow.langs import LANG_PROFILES

    profile = LANG_PROFILES.get(language)
    if profile is None:
        return False, f"未支持的语言: {language}"
    issues: list[str] = []

    if not test_code.strip():
        return False, "空响应"
    if "```" in test_code:
        issues.append("包含 markdown 代码围栏（应直接输出代码）")
    stripped = test_code
    if profile.marker not in stripped:
        issues.append(f"没有任何测试标记（应包含 {profile.marker or profile.marker}）")
    if not _balanced(stripped):
        issues.append("括号不配平（语法不完整）")
    if re.search(r"\(\s*\.\.\.\s*\)|\.\.\.\s*\)\s*;", stripped):
        issues.append("保留了模板占位符 ...（必须替换成真实参数）")
    for name in obj_names:
        if name and re.search(rf"\b{re.escape(name)}\b", stripped) is None:
            issues.append(f"测试没有引用被测对象 {name}")
            break

    pattern = _STRONG_ASSERT_PATTERNS.get(language, "")
    if pattern and re.search(pattern, stripped) is None:
        issues.append(
            "没有任何强断言（要断言具体值/抛出的异常，不要只检查存在或非空）"
        )

    return (not issues), "; ".join(issues)


# ============================================================================
# Bug 分析收获——验证失败时，从生成的代码里提取分析注释（成果不蒸发）
# ============================================================================

# 各语言的注释前缀
_ANALYSIS_PREFIXES = {
    "python": ("#",),
    "javascript": ("//",),
    "typescript": ("//",),
    "rust": ("//",),
    "go": ("//",),
    "java": ("//",),
    "zig": ("//",),
}

# 分析注释的关键词（命中即认为是 bug 分析而非普通注释）
_ANALYSIS_KEYWORDS = ("bug", "缺陷", "不变量", "边界", "业务期望", "should", "expected")


def harvest_bug_analysis(code: str, language: str) -> list[str]:
    """从生成的代码里提取 bug 分析注释——验证失败时成果不蒸发。

    Go 格实测：模型找到 7 个真 bug（带业务分析），但测试代码被截断（分析吃 token），
    验证失败后整份代码丢弃——分析蒸发。收获后进报告：即使测试没写完，bug 清单留得住。
    """
    if not code or not code.strip():
        return []
    prefixes = _ANALYSIS_PREFIXES.get(language, ("#", "//"))
    lines = code.split("\n")
    blocks: list[str] = []
    current: list[str] = []

    for line in lines:
        stripped = line.strip()
        is_comment = any(stripped.startswith(p) for p in prefixes)
        if not is_comment:
            if current:
                blocks.append(" ".join(current))
                current = []
            continue
        body = stripped.lstrip("/#").strip()
        starts_keyword = any(body.lower().startswith(k) for k in _ANALYSIS_KEYWORDS)
        if starts_keyword:
            # 每行以 bug 关键词开头 = 新分析条目（BUG-1/BUG-2 各成一条）
            if current:
                blocks.append(" ".join(current))
            current = [body]
        elif current and (any(k in stripped.lower() for k in _ANALYSIS_KEYWORDS) or not stripped):
            current.append(body)
        elif current:
            blocks.append(" ".join(current))
            current = []
    if current:
        blocks.append(" ".join(current))

    # 去重 + 过滤太短的（单行噪音）
    seen: set[str] = set()
    out: list[str] = []
    for b in blocks:
        b = b.strip()
        if len(b) >= 8 and b not in seen:
            seen.add(b)
            out.append(b)
    return out


def validate_test_code_for(language: str, test_code: str, **kwargs) -> tuple[bool, str]:
    """按语言分派的测试代码校验入口。"""
    if language == "python":
        return validate_test_code(test_code, **kwargs)
    return validate_structural_test_code(
        language, test_code, list(kwargs.get("extra_allowed_names") or [])
    )


def strip_code_fences(text: str) -> str:
    """去掉 LLM 回复里的 markdown 围栏（各语言共用）。"""
    s = text.strip()
    if not s.startswith("```"):
        return text
    lines = s.split("\n")
    if lines and lines[0].startswith("```"):
        lines = lines[1:]
    if lines and lines[-1].strip() == "```":
        lines = lines[:-1]
    return "\n".join(lines)


def classify_failures_for(language: str, stdout: str, stderr: str = "", source_file: str = "") -> tuple[list[str], list[str]]:
    """非 Python 语言的失败分类：编译/导入问题算测试侧，断言失败算发现。"""
    if language == "python":
        return classify_failures(stdout, source_file)

    out = (stdout or "") + "\n" + (stderr or "")
    findings: list[str] = []
    test_errors: list[str] = []

    test_side = [m for m in _TEST_SIDE_MARKERS.get(language, []) if m in out]
    finding_hits = [m for m in _FINDING_MARKERS.get(language, []) if m in out]

    if test_side:
        # 把编译器/运行时的原始错误行带上——只有分类标签，LLM 无法定位到具体行
        detail_lines = [
            line.strip() for line in out.splitlines()
            if any(m in line for m in test_side)
        ][:3]
        detail = " | ".join(line[:220] for line in detail_lines)
        test_errors.append(f"{language} 测试侧问题: {', '.join(test_side[:3])}｜{detail}")
    if finding_hits and not test_side:
        findings.append(f"{language} 断言失败（可能是审计发现）: {', '.join(finding_hits[:3])}")
    if not test_side and not finding_hits and out.strip():
        # 既没有编译错误也没有断言失败信号——按测试侧问题处理，让 LLM 修
        tail = "\n".join(line for line in out.splitlines() if line.strip())[-300:]
        if tail:
            test_errors.append(f"{language} 执行异常: {tail}")
    return findings, test_errors


# ============================================================================
# 产物分诊——审计产物跑红后按失败类型 + 断言名 AST 查源码分类（确定性，不烧 token）
# ============================================================================

_PRODUCT_BUG_SIGNATURES = (
    "ImportError", "ModuleNotFoundError", "SyntaxError", "NameError",
    "IndentationError", "RecursionError",
)


def _source_names(source_code: str) -> set[str]:
    """源码 AST 里定义的顶层名（函数/类/赋值）——断言名查存在性用。"""
    import ast as _ast

    try:
        tree = _ast.parse(source_code)
    except SyntaxError:
        return set()
    names: set[str] = set()
    for node in tree.body:
        if isinstance(node, (_ast.FunctionDef, _ast.AsyncFunctionDef, _ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, _ast.Assign):
            for t in node.targets:
                if isinstance(t, _ast.Name):
                    names.add(t.id)
        elif isinstance(node, _ast.Try):
            pass  # try 块外的名字才算
    return names


def _test_asserted_names(test_code: str) -> set[str]:
    """测试代码里断言/访问的名字（AST）——跟源码名比对。"""
    import ast as _ast

    try:
        tree = _ast.parse(test_code)
    except SyntaxError:
        return set()
    names: set[str] = set()
    for node in _ast.walk(tree):
        if isinstance(node, _ast.Attribute):
            # obj.attr → attr（顶层名查源码）
            if isinstance(node.value, _ast.Name):
                names.add(node.attr)
        elif isinstance(node, _ast.Call):
            f = node.func
            if isinstance(f, _ast.Attribute) and isinstance(f.value, _ast.Name):
                names.add(f.attr)
            elif isinstance(f, _ast.Name):
                names.add(f.id)  # 裸函数调用 foo() → foo
    return names


def triage_product_failures(
    test_code: str,
    source_code: str,
    test_output: str,
) -> tuple[list[str], list[str]]:
    """产物分诊——跑红后分类：真发现 vs 产物质量问题（确定性判定）。

    硬标准（两层）：
    1. 失败签名：ImportError/SyntaxError/NameError/超时 → 产物侧（期望不存在的东西）
    2. AssertionError：断言的名字在源码 AST 里存在吗？
       存在 → 真发现（源码有但行为错）
       不存在 → 产物 bug（过度期望——源码根本没有 __str__ 等）

    返回 (真发现列表, 产物质量问题列表)。
    """
    import re as _re

    findings: list[str] = []
    product_bugs: list[str] = []

    # 1. 失败签名分类
    for sig in _PRODUCT_BUG_SIGNATURES:
        for m in _re.finditer(rf"^{sig}.*$", test_output, _re.M):
            product_bugs.append(m.group(0)[:160])

    # 2. AssertionError——断言名 AST 查源码
    src_names = _source_names(source_code)
    if src_names:
        test_names = _test_asserted_names(test_code)
        # 断言访问的名字全部存在于源码 → 真发现候选；否则产物过度期望
        if test_names and not (test_names - src_names):
            findings.append("AssertionError：断言名全部存在于源码——真发现（行为错）")
        elif test_names:
            missing = sorted(test_names - src_names)
            product_bugs.append(
                f"AssertionError：断言访问的名字 {missing[:5]} 源码不存在——产物过度期望"
            )
    return findings, product_bugs


def strip_test_functions(test_code: str, names: list[str]) -> tuple[str, list[str]]:
    """按函数名剔除测试函数（反馈轮修不干净的测试侧错误的机械兜底）。

    返回 (新代码, 实际剔除的函数名列表)。无法解析或无匹配时返回原码。
    """
    try:
        tree = ast.parse(test_code)
    except SyntaxError:
        return test_code, []
    drop = {n.strip() for n in names if n.strip()}
    removed: list[str] = []
    new_body = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in drop:
            removed.append(node.name)
            continue
        new_body.append(node)
    if not removed:
        return test_code, []
    tree.body = new_body
    try:
        return ast.unparse(tree), removed
    except Exception:
        return test_code, []


def salvage_test_code(test_code: str) -> tuple[str, list[str]]:
    """验证失败后的抢救：剔除无断言/全弱断言的测试函数，保留其余。

    返回 (新代码, 被剔除的函数名列表)。剔除后无法解析或没有可剔除内容时返回原码。
    """
    try:
        tree = ast.parse(test_code)
    except SyntaxError:
        return test_code, []

    def _all_weak(fn) -> bool:
        asserts = [a for a in ast.walk(fn) if isinstance(a, ast.Assert)]
        if not asserts:
            return True
        weak = 0
        for a in asserts:
            t = a.test
            if isinstance(t, ast.Constant):
                weak += 1
            elif (
                isinstance(t, ast.Compare) and len(t.ops) == 1 and isinstance(t.ops[0], ast.IsNot)
                and isinstance(t.comparators[0], ast.Constant) and t.comparators[0].value is None
            ):
                weak += 1
            elif isinstance(t, (ast.Name, ast.Attribute)):
                weak += 1
        return weak == len(asserts)

    bad = {
        fn for fn in ast.walk(tree)
        if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef))
        and fn.name.startswith("test") and _all_weak(fn)
    }
    if not bad:
        return test_code, []

    removed: list[str] = []
    new_body = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node in bad:
            removed.append(node.name)
            continue
        new_body.append(node)
    if not removed:
        return test_code, []
    tree.body = new_body
    try:
        return ast.unparse(tree), removed
    except Exception:
        return test_code, []