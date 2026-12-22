"""基础单元——LLM 调用（生成+验证重试、执行失败分类反馈）。

所有策略、所有语言共用同一套循环：
prompt 由提示词单元组装，验证规则由语言分派（Python 走 AST，其他语言走结构校验）。

两个成果通道：
1. 测试代码（validated）——执行用
2. bug 分析（harvest）——验证失败时从生成的代码里提取分析注释，进报告（成果不蒸发）
"""

from __future__ import annotations

import logging
from typing import Any

from trinitycode.core.trinity.audit_flow.units.rules import (
    classify_failures_for,
    harvest_bug_analysis,
    salvage_test_code,
    strip_code_fences,
    validate_test_code_for,
)

logger = logging.getLogger(__name__)

RETRY_TAIL = (
    "\n\n## 上次生成的测试代码（头尾 + 代码骨架——定位问题所需信息）\n"
    "```{fence}\n{code}\n```\n\n"
    "## 验证失败详情（含修复建议）\n{error}\n\n"
    "## 重试要求\n"
    "1. 保留上次的测试结构，只修改有问题的行\n"
    "2. 按修复建议改弱断言——断言要验证具体值/状态\n"
    "3. 函数源码和依赖信息在上面的 prompt 里，不要遗漏\n"
    "4. 直接输出修正后的完整测试代码，不要 markdown 围栏，不要解释\n"
)

FEEDBACK_TAIL = (
    "\n\n## 上次生成的测试代码（头尾 + 代码骨架）\n```{fence}\n{code}\n```\n\n"
    "## 执行结果\n通过: {passed}, 失败: {failed}\n{collect}\n\n"
    "## 测试自身异常（测试写错，需要修）\n{errors}\n\n"
    "## 断言失败（可能是真实 bug 发现，不要动）\n{findings}\n\n"
    "## 修正要求\n"
    "1. 只修「测试自身异常」——导入路径错、缺依赖、类型/编译错误、隔离配置错\n"
    "2. 「断言失败」说明测试发现了 bug——保留这些测试，不要让它们变绿\n"
    "3. 直接输出修正后的完整测试代码，不要 markdown 围栏，不要解释\n"
)

BATCH_TAIL = (
    "\n\n## 上一批执行结果\n通过: {passed}, 失败: {failed}\n{findings}\n\n"
    "## 补充要求\n"
    "基于执行结果和未覆盖路径，写下一批测试（2-3 个新场景），追加到已有测试后面——"
    "不要重复已写的场景\n"
    "直接输出新测试代码，不要 markdown 围栏，不要解释\n"
)

_CODE_HEAD_LINES = 20  # 反馈只带头尾各 20 行 + 代码骨架——定位问题足够，不牺牲信息换体积


def _code_digest(code: str) -> str:
    """反馈/重试带「头尾 + 代码骨架」而非全文——定位问题所需的信息，不牺牲信息换体积。

    只带前 30 行是"为跑通而跑通"：问题可能在中段（第 800 行的括号错，前 30 行看不到），
    模型看不到问题就瞎改。正确设计：
    - 头 20 行：import/声明结构（语法错的配平要从这看）
    - 尾 20 行：收口结构（截断/没收尾在这暴露）
    - 代码骨架：顶层符号名列表——模型知道自己生成了什么结构
    - 中间省略行数：模型知道总量，推断问题段
    """
    if not code or not code.strip():
        return ""
    lines = code.split("\n")
    # 头尾重叠（len ≤ 2×HEAD）时给全文——省略数为负的 bug（21 行输出「省略 -19 行」）
    if len(lines) > 2 * _CODE_HEAD_LINES:
        head = "\n".join(lines[:_CODE_HEAD_LINES])
        tail = "\n".join(lines[-_CODE_HEAD_LINES:])
        body = f"{head}\n…（省略 {len(lines) - 2 * _CODE_HEAD_LINES} 行）…\n{tail}"
    else:
        body = code
    skeleton: list[str] = []
    seen: set[str] = set()
    for line in lines:
        if line[:1] in (" ", "\t"):
            continue  # 缩进行——嵌套 def/方法不是顶层符号（docstring 契约）
        s = line.strip()
        for pat in ("def ", "function ", "func ", "fn ", "pub fn ",
                    "class ", "test \""):
            if s.startswith(pat) and len(s.split()) > 0:
                name = s.split()[1].split("(")[0].split(":")[0].lstrip("\"'") if len(s.split()) > 1 else s
                if name and name not in seen and not name.startswith("("):
                    seen.add(name)
                    skeleton.append(f"- {name}")
                break
        if len(skeleton) >= 30:
            break
    parts = [body]
    if skeleton:
        parts.append(f"\n## 代码骨架（{len(skeleton)} 个顶层符号）\n" + "\n".join(skeleton))
    return "\n".join(parts)


def _validate(language: str, code: str, validate_kwargs: dict[str, Any]) -> tuple[bool, str]:
    return validate_test_code_for(language, code, **validate_kwargs)


def generate_validated(
    llm_adapter,
    prompt: str,
    validate_kwargs: dict[str, Any],
    max_tokens: int,
    max_retries: int = 2,
    language: str = "python",
    fence: str = "python",
) -> tuple[str | None, str, list[str]]:
    """LLM 生成 + 验证 + 重试 + 抢救。

    返回 (test_code, "", []) 或 (None, 错误信息, bug分析清单)。
    无效响应绝不覆盖上一版已验证通过的代码。
    验证失败时收获分析——模型把 bug 分析写在注释里，成果不蒸发（进报告）。
    """
    response = llm_adapter.generate_with_metadata(
        prompt=prompt, max_tokens=max_tokens, temperature=0.2,
    )
    test_code = strip_code_fences(response.content)

    # 空响应快速失败——长 prompt 或模型能力不足时连旗舰模型也会返回空；
    # 不再烧 max_retries 轮重试（此前 Java 格烧了 33 轮才发现全是空响应）
    if not test_code.strip():
        resp2 = llm_adapter.generate_with_metadata(
            prompt=prompt + RETRY_TAIL.format(
                attempt=1, code="", n=0, error="空响应——模型未产出任何代码", fence=fence),
            max_tokens=max_tokens, temperature=0.2,
        )
        test_code = strip_code_fences(resp2.content)
        if not test_code.strip():
            analysis = harvest_bug_analysis("", language)
            return None, "LLM 连续空响应（推理模型思考吃光 token / prompt 过长 / 模型能力不足），跳过该对象", analysis

    is_valid, v_error = _validate(language, test_code, validate_kwargs)

    attempt = 0
    while not is_valid and attempt < max_retries:
        attempt += 1
        resp = llm_adapter.generate_with_metadata(
            prompt=prompt + RETRY_TAIL.format(
                attempt=attempt, code=_code_digest(test_code),
                error=v_error, fence=fence),
            max_tokens=(max_tokens * 2 if "语法错误" in v_error else max_tokens),
            temperature=0.2,
        )
        test_code = strip_code_fences(resp.content)
        is_valid, v_error = _validate(language, test_code, validate_kwargs)

    if not is_valid:
        # 抢救：剔除无断言/全弱断言的测试函数，保留其余（仅 Python 可做 AST 级剔除）
        if language == "python":
            salvaged, removed = salvage_test_code(test_code)
            if removed:
                kw = dict(validate_kwargs)
                kw["test_code"] = salvaged
                is_valid, v_error = validate_test_code_for(language, salvaged, **{k: v for k, v in kw.items() if k != "test_code"})
                if is_valid:
                    return salvaged, "", []
        # 验证失败：收获分析——模型找到的 bug 清单进报告（成果不蒸发）
        analysis = harvest_bug_analysis(test_code, language)
        return None, v_error, analysis
    return test_code, "", []


async def feedback_fix(
    llm_adapter,
    prompt: str,
    test_code: str,
    exec_result: dict,
    validate_kwargs: dict[str, Any],
    file_path: str,
    run_tests,
    max_tokens: int,
    max_rounds: int = 2,
    language: str = "python",
    fence: str = "python",
) -> tuple[str, dict, list[str], list[str]]:
    """执行失败分类反馈：断言失败（发现）保留，测试自身异常回馈修正。

    run_tests: (test_code) -> exec_result（可同步可异步，执行在线程池里跑）。
    返回 (test_code, exec_result, findings, test_errors)。
    """
    import asyncio

    async def _run(code: str) -> dict:
        result = run_tests(code)
        if asyncio.iscoroutine(result):
            result = await result
        return result

    passed = exec_result.get("passed", 0)
    failed = exec_result.get("failed", 0)
    exec_error = exec_result.get("error", "")
    findings, test_errors = classify_failures_for(
        language,
        exec_result.get("stdout", ""),
        exec_result.get("stderr", ""),
        file_path,
    )
    all_findings = list(findings)  # 各轮发现的并集——中间轮次的 bug 不丢
    if exec_error and not test_errors:
        test_errors = [exec_error]

    attempt = 0
    while test_errors and attempt < max_rounds:
        attempt += 1
        findings_str = "\n".join(f"  - {f}" for f in findings[:10]) or "  （无）"
        errors_str = "\n".join(f"  - {e}" for e in test_errors[:10]) or "  （无）"
        fix_resp = llm_adapter.generate_with_metadata(
            prompt=prompt + FEEDBACK_TAIL.format(
                code=_code_digest(test_code),
                passed=passed,
                failed=failed,
                collect=("收集错误: " + exec_error[:200]) if exec_error else "",
                errors=errors_str,
                findings=findings_str,
                fence=fence,
            ),
            max_tokens=max_tokens, temperature=0.2,
        )
        candidate = strip_code_fences(fix_resp.content)
        is_valid, _ = _validate(language, candidate, validate_kwargs)
        if not is_valid:
            break  # 保留上一版已验证通过的代码，不用无效响应覆盖
        test_code = candidate
        exec_result = await _run(test_code)
        passed = exec_result.get("passed", 0)
        failed = exec_result.get("failed", 0)
        exec_error = exec_result.get("error", "")
        findings, test_errors = classify_failures_for(
            language,
            exec_result.get("stdout", ""),
            exec_result.get("stderr", ""),
            file_path,
        )
        for f in findings:
            if f not in all_findings:
                all_findings.append(f)  # 中间轮发现累积，不被下一轮覆盖
        if exec_error and not test_errors:
            test_errors = [exec_error]

    return test_code, exec_result, all_findings, test_errors
