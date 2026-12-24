"""审计调度层——策略选择、分块、风险预过滤，然后把活交给引擎。

分工：
- 本文件只做「这个文件该走哪条路」的确定性判断（无 LLM、无 prompt）
- spec.py 描述策略差异，langs.py 描述语言差异，engine.py 只有一份编排代码
"""

from __future__ import annotations

import logging
from dataclasses import replace

from trinitycode.core.trinity.audit_flow.engine import run_strategy
from trinitycode.core.trinity.audit_flow.spec import ALL_SPECS, EXECUTION_SPECS, DEFAULT_INTENSITY
from trinitycode.core.trinity.test_dispatcher import (
    CHUNK_SIZE,
    CHUNK_FUNC_THRESHOLD,
    MAX_FILE_SIZE,
    UNIT_FUNC_THRESHOLD,
    FileInfo,
    TestReport,
    chunk_file,
    classify,
)

# 模块级导入——dispatch 测试 patch 此名称
try:
    from trinitycode.infrastructure.analyzer.function_analyzer import FunctionAnalyzer
except ImportError:
    FunctionAnalyzer = None  # type: ignore[assignment,misc]

logger = logging.getLogger(__name__)

# 审计链路实际支持的语言（langs.LANG_PROFILES 全集）；
# test_dispatcher 还认识 ruby/csharp/c/cpp 等后缀，但没有对应语言映射表，
# 直连调用 scan_file 会静默回退到 python 模板——在调度层显式拦下
SUPPORTED_LANGUAGES = {"python", "javascript", "typescript", "rust", "go", "java", "zig"}


def pick_execution_tier(info: FileInfo, intensity: str | None = None) -> str:
    """执行档位（quick/standard/deep/coverage）——按复杂度分档，显式强度是下限。

    单一来源：audit_one（决定执行规格）与 audit_runner（决定超时保底）共用，
    避免两处各写一份阈值漂移。

    intensity 是**下限（floor）不是覆盖**——永不把复杂度档位往下降：
    - coverage（最高档）不被任何强度降级
    - deep 抬 quick/standard，但不降 coverage
    - standard 抬 quick，但不降 standard/deep/coverage
    - coverage 抬一切（用户显式 coverage = 全 coverage）
    - intensity=None（默认）= 纯复杂度分档——不 floor（quick 档可达）
    """
    max_cx = max((f.get("complexity") or 0) for f in info.functions) if info.functions else 0
    if max_cx > 25:
        tier = "coverage"
    elif max_cx > 15:
        tier = "deep"
    elif max_cx >= 8:
        tier = "standard"
    else:
        tier = "quick"
    # 显式强度是下限——低于它的档位抬到强度值，高档位不动（不降级）
    if intensity is not None:
        tier_rank = {"quick": 0, "standard": 1, "deep": 2, "coverage": 3}
        if intensity not in tier_rank:
            raise ValueError(f"无效 intensity: {intensity!r}，合法值: {list(tier_rank)}")
        floor = tier_rank[intensity]
        if floor and tier_rank[tier] < floor:
            tier = intensity
    return tier


def choose_strategy(info: FileInfo) -> str:
    """给一个文件选策略（skip / chunk / unit / module / class / mock / async / circular）。

    Python 走分类器的完整判断（循环导入/外部依赖/异步都有语义）；
    其他语言没有 mock（patch 是 Python 概念）与异步标记，只按「有没有函数/类 + 文件大小」定。
    """
    if getattr(info, "language", "") not in SUPPORTED_LANGUAGES:
        return "skip"
    if getattr(info, "is_circular", False):
        return "circular"
    if not info.functions and not info.classes:
        return "data"  # 纯数据文件——数据审计
    if info.size > MAX_FILE_SIZE or len(info.functions) > CHUNK_FUNC_THRESHOLD:
        return "chunk"

    if info.language != "python":
        if not info.functions and info.classes:
            return "class"
        # Java/Kotlin：方法都是类的成员（package-private 也只能经类访问），
        # 文件里有类就走类策略——方法级 is_public 判定对它们无意义
        if info.language == "java" and info.classes:
            return "class"
        # 其他语言：类数量不少于函数数量时走类策略（文件以类为主）
        if info.classes and len(info.classes) >= len(info.functions):
            return "class"
        # 非 Python：集成测试只能访问导出符号。全部非导出 → 整文件跳过
        # （部分导出 → 正常策略，非导出对象在引擎层过滤）
        if info.functions and all(not f.get("is_public", True) for f in info.functions):
            return "skip"
        if len(info.functions) <= UNIT_FUNC_THRESHOLD:
            return "unit"
        return "module"

    return classify(info)


async def prefilter_low_risk(info: FileInfo, strategy: str) -> FileInfo:
    """风险预过滤——跳过 LOW 风险且复杂度 <= 2 的函数（getter/setter/简单构造器）。

    分析失败不跳过：宁可多调一次 LLM，也不漏掉可能的缺陷。
    """
    if strategy not in ("unit", "module", "mock", "async", "circular", "class"):
        return info
    if not info.functions:
        return info

    # 使用模块级 FunctionAnalyzer（测试 patch 此名称）
    if FunctionAnalyzer is None:
        return info

    from trinitycode.infrastructure.analyzer.function_analyzer import (
        FunctionAnalysis,
        RiskLevel,
    )

    class _Segment:
        def __init__(self, name, source_code):
            self.name = name
            self.source_code = source_code

    try:
        analyzer = FunctionAnalyzer()
    except Exception:
        return info  # 分析器构造失败——不跳过（如实返回）
    kept = []
    skipped = 0
    for func in info.functions:
        try:
            analysis = await analyzer.analyze(_Segment(func["name"], func.get("source", "")))
            if (
                isinstance(analysis, FunctionAnalysis)
                and analysis.risk_level == RiskLevel.LOW
                and (func.get("complexity") or 1) <= 2
            ):
                skipped += 1
                continue
        except Exception:
            pass
        kept.append(func)

    if skipped:
        logger.info(
            "%s: %d/%d 函数风险级别 LOW，跳过审计",
            info.path.split("\\")[-1].split("/")[-1], skipped, len(info.functions),
        )
    return replace(info, functions=kept)


def _merge_reports(reports: list[TestReport], fallback: FileInfo) -> TestReport:
    """把同一文件各分块的报告合成一份。"""
    if not reports:
        return TestReport(
            file=fallback.path, language=fallback.language,
            strategy="chunk", skipped=True, skip_reason="分块后无可测内容",
        )
    # 错误全部保留（join）——分块各报不同的错，只留第一个会丢信息
    errors = [r.error for r in reports if r.error]
    # 覆盖率按 functions_tested 加权平均——max() 会高估（小块高覆盖拉高整体）
    total_tested = sum(r.functions_tested for r in reports)
    if total_tested > 0:
        coverage = sum(r.coverage * r.functions_tested for r in reports) / total_tested
    else:
        coverage = 0.0  # 无函数被测——覆盖率无意义（不拿小块高覆盖拉高整体）
    return TestReport(
        file=fallback.path,
        language=fallback.language,
        strategy="chunk",
        functions_tested=sum(r.functions_tested for r in reports),
        tests_passed=sum(r.tests_passed for r in reports),
        tests_failed=sum(r.tests_failed for r in reports),
        coverage=coverage,
        error="; ".join(errors),
        skipped=all(r.skipped for r in reports),
        # skip_reason 只在整体 skipped 时才有意义——部分跳过不携带（状态一致）
        skip_reason=(
            "; ".join(r.skip_reason for r in reports if r.skip_reason)
            if all(r.skipped for r in reports)
            else ""
        ),
    )


async def audit_one(
    info: FileInfo,
    llm_adapter,
    max_tokens: int = 4000,
    cycle_members: list[str] | None = None,
    intensity: str | None = None,
    done_objects: set[str] | None = None,
    skip_prefilter: bool = False,
    chain_context: dict[str, dict[str, str]] | None = None,
) -> TestReport:
    """审计单个文件（分块文件会递归处理每块）。

    skip_prefilter：用户点名指定范围时置 True——点名的对象不走 LOW 风险预过滤
    （用户明确要审的，风险分析器无权代替用户决定跳过）。
    chain_context：--chain 链路审查——{入口对象名: {下游函数名: 源码}}，
    注入入口对象提示词（组合行为的链路级可见性）。
    """
    strategy = choose_strategy(info)

    if strategy == "skip":
        return TestReport(
            file=info.path, language=info.language, strategy="skip",
            skipped=True, skip_reason="无可测内容（没有函数/类）",
        )

    if strategy == "chunk":
        chunks = chunk_file(info)
        if not chunks:
            return TestReport(
                file=info.path, language=info.language, strategy="chunk",
                skipped=True, skip_reason="大文件分块后无可测内容",
            )
        if len(chunks) == 1:
            # 只有一块时不必标成 chunk，直接按内容走正常策略
            return await audit_one(chunks[0], llm_adapter, max_tokens, cycle_members, intensity, done_objects, skip_prefilter, chain_context)
        reports = [
            await audit_one(chunk, llm_adapter, max_tokens, cycle_members, intensity, done_objects, skip_prefilter, chain_context)
            for chunk in chunks
            if chunk.size >= CHUNK_SIZE or chunk.functions
        ]
        return _merge_reports(reports, info)

    spec = ALL_SPECS.get(strategy)
    if spec is None:
        return TestReport(
            file=info.path, language=info.language, strategy=strategy,
            skipped=True, skip_reason=f"没有对应策略映射: {strategy}",
        )

    # 入口单元（click 命令等胶水代码）剔除——无业务逻辑，函数级测试无从下手；
    # 正确测试是用户通过真实入口写的 e2e（测行为不测管道）。放在风险预过滤之前
    # （入口单元不参与风险评估——它没有可评估的业务逻辑）。剔除后为空 → 整文件跳过
    if spec.obj_kind == "function" and info.functions:
        from trinitycode.core.trinity.audit_flow.units.info import is_entry_unit
        kept = [f for f in info.functions if not is_entry_unit(f)]
        if kept:
            info = replace(info, functions=kept)
        else:
            return TestReport(
                file=info.path, language=info.language, strategy=strategy,
                skipped=True, skip_reason="入口单元（CLI 命令等胶水代码）——无业务逻辑，e2e 责任在用户",
            )

    filtered = info
    if not skip_prefilter:
        filtered = await prefilter_low_risk(info, strategy)
    if not filtered.functions and spec.obj_kind == "function":
        return TestReport(
            file=info.path, language=info.language, strategy=strategy,
            skipped=True, skip_reason="全部函数风险级别 LOW，跳过审计" if not skip_prefilter else "无可审计函数",
        )

    if llm_adapter is None:
        return TestReport(
            file=info.path, language=info.language, strategy=strategy,
            skipped=True, skip_reason="未设置 LLM 适配器",
        )

    # 执行编排按复杂度分档（自动更变策略）——用户强度是下限：
    # mega（>25）→ coverage（风险排序覆盖 top-N，不承诺穷尽——穷尽是 mega 函数的毒药）
    # dense（>15）→ deep；中（8-15）→ standard；简单（<8）→ quick
    # 用户显式 deep → 全 deep（尊重用户意图）；用户 quick/standard → 按复杂度分档
    # 阈值见 pick_execution_tier（单一来源，audit_runner 超时保底共用）
    tier = pick_execution_tier(filtered, intensity)
    execution = EXECUTION_SPECS[tier]

    return await run_strategy(
        filtered, llm_adapter, spec, max_tokens=max_tokens,
        cycle_members=cycle_members, execution=execution,
        done_objects=done_objects, chain_context=chain_context,
    )
