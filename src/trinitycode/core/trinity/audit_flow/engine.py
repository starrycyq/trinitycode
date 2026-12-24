"""审计驱动测试生成——唯一编排器。

run_strategy() 是全部策略、全部语言共用的主流程：
场景差异来自 StrategySpec（spec.py），语言差异来自 LangProfile（langs.py）。

流程：对象遍历 → 信息单元 → 提示词单元 → LLM 生成+验证重试 → 执行 →
失败分类反馈 → 机械剔除兜底 → 产物收敛（段级替换，产物=当前审计输出的
自洽形态）+ 重跑统计 → 覆盖率补测（仅 Python）。
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
import tempfile
from pathlib import Path

from trinitycode.core.trinity.audit_flow.langs import build_layout
from trinitycode.core.trinity.audit_flow.spec import ExecutionSpec, StrategySpec
from trinitycode.core.trinity.audit_flow.units.execute import (
    coverage_repair as coverage_repair_unit,
    merge_and_rerun,
    run_tests,
)
from trinitycode.core.trinity.audit_flow.units.info import (
    NESTED_FUNCTION_NOTE,
    extract_classes,
    extract_docstring,
    extract_imports,
    importable_names_from_code,
    infer_module_path,
    is_nested_function,
    scan_existing_tests,
)
from trinitycode.core.trinity.audit_flow.units.llm import BATCH_TAIL, feedback_fix, generate_validated
from trinitycode.core.trinity.audit_flow.units.prompts import build_prompt
from trinitycode.core.trinity.audit_flow.units.rules import (
    classify_failures_for,
    strip_test_functions,
)
from trinitycode.core.trinity.test_dispatcher import FileInfo, TestReport, trim_context

logger = logging.getLogger(__name__)

# 产物段标记正则（段解析单一来源——audit_runner._recover_done_objects
# 直接复用本函数，不再各写一份）
_SEGMENT_MARKER = re.compile(r"^# === (.+?) ===$")
_UNMARKED_KEY = "__unmarked__"


def parse_segments(code: str) -> dict[str, str]:
    """产物代码 → {对象名: 段代码}；无标记的历史内容归入前导键。

    段头格式：# === 对象名 ===（增量落盘写入的标记）。
    段名允许空格（与恢复解析器一致）；无闭合 === 的行不是标记——
    归入所在段内容，不丢。
    """
    segments: dict[str, str] = {}
    preamble: list[str] = []
    current: str | None = None
    buf: list[str] = []
    for line in code.splitlines(keepends=True):
        m = _SEGMENT_MARKER.match(line.rstrip("\r\n"))
        if m:
            if current is not None:
                segments[current] = "".join(buf).strip("\n")
            current = m.group(1)
            buf = []
        elif current is not None:
            buf.append(line)
        else:
            preamble.append(line)
    if current is not None:
        segments[current] = "".join(buf).strip("\n")
    if preamble:
        segments[_UNMARKED_KEY] = "".join(preamble)
    return segments


def consolidate_product(
    existing: str,
    new_segments: dict[str, str],
    keep: set[str],
) -> str:
    """产物收敛——段级替换 + 保留 + 丢弃（原子重写的内容）。

    产品边界（2026-12-21 修正）：工具负责产物自洽——产物 = 当前审计
    输出的自洽形态；是否采纳进用户测试套件由用户决定（工具不代决）。

    - 本轮重审对象 → 新代码替换旧段（不再盲追加同名遮蔽）
    - keep 里的对象（本轮完成 + resume 跳过）→ 保留现有段
    - 其余现有段 → 丢弃（源码中已消失/不在本轮范围）
    - 无标记历史内容 → 保留为文件前导
    """
    parsed = parse_segments(existing)
    preamble = parsed.pop(_UNMARKED_KEY, "")
    parts: list[str] = []
    if preamble.strip():
        parts.append(preamble.rstrip("\n"))
    # 段顺序：本轮新审的在前（审审顺序），保留的在后（原有顺序）
    kept = [n for n in parsed if n in keep and n not in new_segments]
    for name in list(new_segments.keys()) + kept:
        code = new_segments.get(name) or parsed.get(name) or ""
        if code.strip():
            parts.append(f"# === {name} ===\n{code}")
    return "\n\n".join(parts) + ("\n" if parts else "")


async def _run_analysis(ctx_code: str, name: str) -> str:
    """FunctionAnalyzer 分析（unit 策略的 pre_prompt 钩子）。"""
    try:
        from trinitycode.infrastructure.analyzer.function_analyzer import (
            FunctionAnalysis,
            FunctionAnalyzer,
        )

        class _Segment:
            def __init__(self, name, source_code):
                self.name = name
                self.source_code = source_code

        analyzer = FunctionAnalyzer()
        analysis = await analyzer.analyze(_Segment(name, ctx_code))
        if isinstance(analysis, FunctionAnalysis):
            # None 安全——分析器返回 None 字段时不崩（自审计发现的静默丢弃 bug）
            ft = analysis.function_type
            ft_val = ft.value if ft is not None else "unknown"
            rl = analysis.risk_level
            rl_val = rl.value if rl is not None else "unknown"
            ts = analysis.test_scenarios or []
            analysis_str = (
                f"- 函数类型: {ft_val}\n"
                f"- 业务目的: {analysis.purpose or ''}\n"
                f"- 风险级别: {rl_val}\n"
                f"- 建议测试场景: {', '.join(ts)}\n"
            )
            if analysis.business_rules:
                # description 为 None 时跳过——join 遇到 None 会 TypeError
                rules_str = "; ".join(
                    r.description for r in analysis.business_rules[:5]
                    if r.description
                )
                if rules_str:
                    analysis_str += f"- 业务规则: {rules_str}\n"
            if analysis.execution_paths:
                paths_str = "\n".join(
                    f"  - 条件: {p.condition} → 结果: {p.outcome or '继续'}"
                    for p in analysis.execution_paths[:5]
                )
                analysis_str += f"- 执行路径:\n{paths_str}\n"
            if analysis.data_flows:
                flows_str = "\n".join(
                    f"  - {f.input_name}: {' → '.join(f.transformations or [])}"
                    for f in analysis.data_flows[:5]
                )
                analysis_str += f"- 数据流:\n{flows_str}\n"
            return analysis_str
        # 分析器返回了非预期形态——显式记录而不是静默消失（自审计真发现）
        logger.warning("FunctionAnalyzer 返回非 FunctionAnalysis 形态（%s），分析降级为空",
                       type(analysis).__name__)
    except Exception as e:
        # 静默吞异常 = 审计分析无声消失（自审计真发现）——显式记录，prompt 里可见
        logger.warning("函数分析失败（%s: %s），分析降级为空", type(e).__name__, e)
    return ""


def _truncate_source(src: str, limit: int = 8000, complexity: int = 0) -> str:
    """超长源码截断——防 prompt 过长导致模型空响应。

    截断上限随复杂度放大：mega 函数（复杂度 >25）给全源码——12509 字符对 prompt
    不是问题（真约束是推理预算，不是源码量）；此前 8000 一刀切让模型审半截函数，
    "mega 超出模型能力"的结论作废（自审计发现的策略 bug）。
    """
    if complexity > 25:
        limit = max(limit, len(src))  # mega 函数：全给
    if limit < 0:
        return src  # 负数 limit 无效——原样返回，不截断
    if len(src) <= limit:
        return src
    return src[:limit] + f"\n    # ⚠ 源码已截断（{len(src)} 字符，只展示前 {limit}）——完整源码见文件"


def _project_root_for(language: str, file_path: str) -> tuple[str, str]:
    """项目根与模块路径——Python 走 pyproject 推断，其他语言走各自的项目标记文件。"""
    from pathlib import Path as _Path

    if language == "python":
        return infer_module_path(file_path)
    from trinitycode.core.trinity.local_executors import _infer_project_root

    return _Path(file_path).stem, _infer_project_root(file_path)


async def run_strategy(
    info: FileInfo,
    llm_adapter,
    spec: StrategySpec,
    max_tokens: int = 4000,
    cycle_members: list[str] | None = None,
    execution: ExecutionSpec | None = None,
    done_objects: set[str] | None = None,
    chain_context: dict[str, dict[str, str]] | None = None,
) -> TestReport:
    """按映射表执行一个策略的完整审计流程（语言由 info.language 决定）。

    策略由调用方（dispatch / flows）决定：dispatch 已经做过分类与风险预过滤，
    预过滤会减少函数数量，所以这里不能再拿 classify() 复核（那会把 module 降级成 unit）。
    execution：执行编排（intensity）——quick fail-fast、deep 多轮执行验证。
    done_objects：已审完的对象名集合——resume 时跳过（增量落盘 + 对象级续跑）。
    chain_context：--chain 链路审查——{入口对象名: {下游函数名: 源码}}，
    注入入口对象的提示词（链路级：组合行为不可分解）。
    """
    file_path = info.path
    language = getattr(info, "language", "python")
    is_python = language == "python"
    module_path, project_root = _project_root_for(language, file_path)
    layout = build_layout(language, file_path, project_root, module_path)
    display_module = layout.get("module") or module_path
    file_code = Path(file_path).read_text(encoding="utf-8", errors="ignore")
    existing_tests = scan_existing_tests(project_root) if is_python else []

    # 对象列表与验证参数基座
    if spec.obj_kind == "data":
        # 数据审计——整个文件当一个对象（纯数据无函数/类）
        file_name = Path(file_path).stem
        objects = [{
            "name": file_name,
            "source": file_code,
            "docstring": "",
            "imports": "",
            "signature": f"# 数据文件: {file_name}.py",
            "complexity": 0,
        }]
        base_source_names = importable_names_from_code(file_code) if is_python else None
        base_module_imports = extract_imports(file_code) if is_python else None
    elif spec.obj_kind == "class":
        objects = extract_classes(file_code, info)
        if not objects:
            return TestReport(
                file=info.path, language=info.language, strategy=spec.name,
                skipped=True, skip_reason="未提取到类",
            )
        base_source_names = importable_names_from_code(file_code) if is_python else None
        base_module_imports = extract_imports(file_code) if is_python else None
    else:
        objects = list(info.functions)
        base_source_names = None
        base_module_imports = None

    # 导出可见性过滤——集成测试只能访问导出符号。
    # Go/Java 的测试与源码同包，package-private 成员可访问，不过滤。
    if not is_python and language in ("rust", "javascript", "typescript", "zig"):
        non_public = [f["name"] for f in objects if not f.get("is_public", True)]
        if non_public:
            objects = [f for f in objects if f.get("is_public", True)]
            logger.info(
                "%s: 跳过 %d 个非导出对象（集成测试不可见）: %s",
                info.path.split("\\")[-1].split("/")[-1],
                len(non_public), ", ".join(non_public[:5]),
            )

    if spec.obj_kind == "function" and not objects:
        return TestReport(
            file=info.path, language=info.language, strategy=spec.name,
            skipped=True, skip_reason="无可访问的导出对象（全部非导出或已被风险预过滤）",
        )

    # 对象级拆——巨型类（源码 >6000 字符）按方法拆成子对象（同"单元太大就拆"原则：
    # 函数侧 mega 走 coverage 档，类侧 mega 走方法拆）。ItemSelected（271 字符）不拆。
    _method_focus: set[str] = set()
    if spec.obj_kind == "class":
        expanded: list[dict] = []
        for obj in objects:
            src_len = len(obj.get("source") or "")
            if src_len > 6000 and obj.get("methods"):
                for m in obj["methods"]:
                    sub = dict(obj)
                    sub["name"] = f"{obj['name']}.{m}"
                    sub["methods"] = [m]
                    expanded.append(sub)
                    _method_focus.add(f"{obj['name']}.{m}")
                logger.info("%s: 巨型类 %s（%d 字符）按 %d 个方法拆审",
                            info.path.split("\\")[-1].split("/")[-1], obj["name"], src_len,
                            len(obj["methods"]))
            else:
                expanded.append(obj)
        objects = expanded

    async def _run(test_code: str) -> dict:
        # 执行一律用临时文件（产物文件同目录——conftest 发现依赖它）——
        # 产物文件（test_abs）只由收敛步写。执行器拿到 test_path 会覆写目标
        # 文件（旧设计遗留）——直接指向产物文件会把整个产物抹成当前代码
        # （实测：58 项前导被对象级执行全抹）。
        exec_layout = dict(layout)
        tmp_dir = str(Path(test_abs).parent)
        Path(tmp_dir).mkdir(parents=True, exist_ok=True)  # mkstemp 不建目录（旧执行器写前会建）
        fd, tmp_name = tempfile.mkstemp(
            prefix=f".{Path(test_abs).stem}_obj_", suffix=".py",
            dir=tmp_dir,
        )
        os.close(fd)
        exec_layout["test_abs"] = tmp_name
        try:
            return await asyncio.to_thread(run_tests, exec_layout, test_code, file_path)
        finally:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass

    all_errors: list[str] = []
    total_passed = 0
    total_failed = 0
    total_coverage = 0.0
    objs_tested = 0
    all_test_code: list[str] = []
    all_obj_names: list[str] = []
    all_analysis: list[str] = []  # 验证失败时收获的 bug 分析（成果不蒸发）
    done: set[str] = set(done_objects or set())  # 已审完的对象（增量落盘 + resume 跳过）
    # 测试文件路径——增量落盘用（超时也有部分成果，不全丢）
    test_abs = layout.get("test_abs") or str(
        Path(file_path).parent / f"{Path(file_path).stem}{layout.get('suffix', '_test.py')}"
    )

    for idx, obj in enumerate(objects):
        # ---- resume 跳过：已完成对象不重审 ----
        obj_name = obj.get("name", "")
        if obj_name in done:
            logger.info("%s: 跳过已完成对象 %s（resume）", file_path.split("\\")[-1].split("/")[-1], obj_name)
            continue

        # ---- 信息单元：对象归一化 + 验证参数 ----
        if spec.obj_kind == "function":
            func = obj
            if is_python:
                ctx = trim_context(info, "unit", idx)
                validate_kwargs = {
                    "source_names": ctx.get("importable_names", []),
                    "source_module": display_module,
                    "module_imports": ctx.get("imports", []),
                    "extra_allowed_names": [func["name"]],
                }
                source = ctx["code"]
                docstring = extract_docstring(source, func["name"])
                ctx_dict = ctx
            else:
                ctx = None
                validate_kwargs = {
                    "source_names": [],
                    "source_module": display_module,
                    "module_imports": [],
                    "extra_allowed_names": [func["name"]],
                }
                source = func.get("source") or file_code
                docstring = ""
                ctx_dict = None

            nested = spec.nested_support and is_python and is_nested_function(file_code, func["name"])
            is_async = bool(func.get("is_async"))
            prefix = "async " if (spec.async_aware and is_async) else ""
            params = func.get("params", [])
            signature = (
                f"{prefix}def {func['name']}({', '.join(params)})"
                if params else f"{prefix}def {func['name']}()"
            )
            if not is_python:
                signature = f"{func['name']}({', '.join(params)})"
            obj_norm = {
                "name": func["name"],
                "source": _truncate_source(source, complexity=func.get("complexity") or 0),
                "docstring": docstring,
                "signature": signature,
                "is_async": is_async,
                "bases": "",
                "methods": [],
            }
            analysis_str = ""
            if spec.analysis_hook and is_python:
                analysis_str = await _run_analysis(source, func["name"])
        elif spec.obj_kind == "class":
            cls = obj
            validate_kwargs = {
                "source_names": base_source_names,
                "source_module": display_module,
                "module_imports": base_module_imports,
                "extra_allowed_names": None,
            }
            nested = False
            obj_norm = {
                "name": cls["name"],
                "source": _truncate_source(cls["source"], limit=20000),
                "docstring": cls["docstring"],
                "signature": "",
                "is_async": False,
                "bases": cls["bases"],
                "methods": cls["methods"],
            }
            ctx_dict = None
            analysis_str = ""
        else:
            # data——纯数据对象（无签名/基类/方法），归一化只带数据字段
            nested = False
            obj_norm = {
                "name": obj["name"],
                "source": _truncate_source(obj["source"], limit=20000),
                "docstring": obj["docstring"],
                "signature": "",
                "is_async": False,
                "complexity": obj["complexity"],
            }
            validate_kwargs = {
                "source_names": base_source_names,
                "source_module": display_module,
                "module_imports": base_module_imports,
                "extra_allowed_names": None,
            }
            ctx_dict = None
            analysis_str = ""

        # ---- 提示词单元 ----
        prompt = build_prompt(
            spec=spec,
            obj=obj_norm,
            module_path=display_module,
            file_path=file_path,
            existing_tests=existing_tests,
            ctx=ctx_dict,
            analysis_str=analysis_str,
            cycle_members=cycle_members,
            layout=layout,
        )
        if nested:
            prompt = NESTED_FUNCTION_NOTE + prompt
        if obj["name"] in _method_focus:
            # 对象级拆出的方法子对象——重点审这一个方法（prompt 聚焦）
            prompt = (
                f"## 方法聚焦审：{obj['name']}（巨型类拆出的方法子审——重点审这一个方法的逻辑/边界）\n"
                + prompt
            )
        if execution is not None and execution.prompt_hint:
            # 强度的方向性终止条件——给推理一个"到此为止"（quick 不深入穷举）
            prompt = execution.prompt_hint + prompt

        # ---- 链路审查注入（--chain）：入口对象的提示词追加直接下游源码 ----
        # 链路级价值：组合行为不可分解——F 调 G 的交互 bug 单函数粒度看不见
        chain_block = chain_context.get(obj_norm["name"]) if chain_context else None
        if chain_block:
            parts = [f"## 链路审查：{obj_norm['name']} 的直接下游（它调用的项目内函数）"]
            for cname, csrc in chain_block.items():
                parts.append(f"### 下游函数 {cname}\n```python\n{csrc[:3000]}\n```")
            parts.append(
                "请为上面的链路写交互测试：覆盖入口函数与各下游的"
                "参数契约、返回值假设、异常传播——组合行为是单函数测试看不见的。"
            )
            prompt += "\n\n" + "\n".join(parts)

        # ---- 多轮生成 + 执行（模型不知道自己可以多轮——每轮小量生成，执行验证辅助穷尽）----
        # Go 格实测死因：模型试图一份文件覆盖全部场景 → 844 行 → token 中途耗尽截断。
        # 解法：告诉模型"第一轮只写 2-3 个，执行后系统让你补充"——每轮生成量小到写得完，
        # 执行轮次才有戏。第一轮 prompt 已含多轮生成说明；后续批次带执行结果。
        obj_codes: list[str] = []
        obj_errors: list[str] = []
        # exec_result 预初始化——standard/deep 档（per_object_exec=True）下
        # 所有对象首轮验证全失败（break 在赋值前）时 exec_result 未被赋值，
        # 后面引用会 NameError（实测：migrate_to_steps.py 崩溃）
        exec_result: dict = {"passed": 0, "failed": 0, "error": ""}
        cum_passed = 0
        cum_failed = 0
        max_batches = execution.max_batches if execution else 2

        for batch in range(max_batches):
            batch_prompt = prompt
            if batch > 0 and obj_codes:
                batch_prompt = prompt + BATCH_TAIL.format(
                    passed=cum_passed, failed=cum_failed, findings="（见上方执行输出）",
                )
            test_code, v_error, obj_analysis = generate_validated(
                llm_adapter=llm_adapter,
                prompt=batch_prompt,
                validate_kwargs=validate_kwargs,
                max_tokens=max_tokens,
                language=language,
                fence=layout.get("fence", "python"),
            )
            if obj_analysis:
                all_analysis.extend(obj_analysis)
            if test_code is None:
                obj_errors.append(f"{obj['name']}: 测试代码验证失败 - {v_error}")
                break
            obj_codes.append(test_code)

            # quick：跳过逐对象执行（只生成+验证，合并后一轮冒烟）
            if execution is None or not execution.per_object_exec:
                continue

            exec_result = await _run(test_code)
            test_code, exec_result, findings, test_errors = await feedback_fix(
                llm_adapter=llm_adapter,
                prompt=batch_prompt,
                test_code=test_code,
                exec_result=exec_result,
                validate_kwargs=validate_kwargs,
                file_path=file_path,
                run_tests=_run,
                max_tokens=max_tokens,
                max_rounds=execution.feedback_rounds if execution else 2,
                language=language,
                fence=layout.get("fence", "python"),
            )
            cum_passed += exec_result.get("passed", 0)
            cum_failed += exec_result.get("failed", 0)

            # 反馈轮后仍有测试自身异常 → 机械剔除坏测试函数（仅 Python 能按函数名精确剔除）
            if test_errors and is_python:
                bad_names = [e.split("::")[-1].split(":")[0].strip() for e in test_errors]
                fixed_code, stripped = strip_test_functions(test_code, bad_names)
                if stripped:
                    obj_codes[-1] = fixed_code
                    exec_result = await _run(fixed_code)
                    findings, test_errors = classify_failures_for(
                        language, exec_result.get("stdout", ""), exec_result.get("stderr", ""), file_path,
                    )

        test_code = "\n\n".join(obj_codes)
        if obj_errors:
            all_errors.extend(obj_errors)

        # quick：跳过逐对象执行——统计由合并阶段（merge_and_rerun）接管
        # standard/deep：保留最后一次执行结果——无条件重置为 0 会覆盖真实统计
        # （自审计发现的 bug：total_passed/total_failed 被覆盖为 0）
        if execution is None or not execution.per_object_exec:
            exec_result = {"passed": 0, "failed": 0, "error": ""}

        # 最终防线：Python 语法必须可编译（防止残留无效代码进入合并产物）
        if is_python:
            try:
                compile(test_code, "<audit_final>", "exec")
            except SyntaxError as e:
                all_errors.append(f"{obj['name']}: 最终测试代码语法错误（{e}），已跳过")
                continue

        passed = exec_result.get("passed", 0)
        failed = exec_result.get("failed", 0)
        exec_error = exec_result.get("error", "")

        # 单对象覆盖率（仅 Python 支持）——临时文件测量：
        # 产物文件只由收敛步写，覆盖率分析器不得写同名产物（实测会截断整个产物）
        if spec.per_object_coverage and is_python:
            from trinitycode.core.trinity.local_executors import get_executor
            Path(test_abs).parent.mkdir(parents=True, exist_ok=True)  # mkstemp 不建目录
            fd, cov_tmp = tempfile.mkstemp(
                prefix=f".{Path(test_abs).stem}_cov_", suffix=".py",
                dir=str(Path(test_abs).parent),
            )
            os.close(fd)
            try:
                cov_result = get_executor("coverage_analyzer")(
                    test_code=test_code,
                    source_code=obj_norm["source"],
                    file_path=file_path,
                    test_path=cov_tmp,
                )
                total_coverage += cov_result.get("coverage", 0)
            finally:
                try:
                    os.unlink(cov_tmp)
                except OSError:
                    pass

        total_passed += passed
        total_failed += failed
        objs_tested += 1
        if exec_error:
            all_errors.append(exec_error)
        all_test_code.append(test_code)
        all_obj_names.append(obj_norm["name"])

        # ---- 增量落盘：每个对象审完立即写文件——超时也有部分成果，不全丢 ----
        done.add(obj_norm["name"])
        try:
            Path(test_abs).parent.mkdir(parents=True, exist_ok=True)
            with open(test_abs, "a", encoding="utf-8") as f:
                f.write(f"\n# === {obj_norm['name']} ===\n")
                f.write(test_code)
                f.write("\n")
            logger.info("%s: 增量落盘 %s（%d 字符）",
                        file_path.split("\\")[-1].split("/")[-1], obj_norm["name"], len(test_code))
        except Exception as e:
            logger.warning("增量落盘失败 %s: %s", obj_norm["name"], e)

    # ---- 产物收敛（常态，不是 resume 专用）：读现有产物 → 段级替换本轮
    # 重审对象 → 保留 resume/未变对象的段 → 丢弃源码中已消失的段 →
    # merge_and_rerun 原子重写并以收敛后的真实文件重跑统计 ----
    if all_test_code:
        existing_code = ""
        try:
            with open(test_abs, "r", encoding="utf-8") as f:
                existing_code = f.read()
        except Exception:
            pass  # 文件不存在（首次审）——从空产物开始
        new_segments = dict(zip(all_obj_names, all_test_code))
        consolidated = consolidate_product(existing_code, new_segments, set(done))
        all_test_code = [consolidated] if consolidated.strip() else []
    if all_test_code:
        merged_code, merged_exec = await asyncio.to_thread(
            merge_and_rerun,
            layout, all_test_code, file_path,
            obj_names=all_obj_names,
        )
        if merged_exec.get("success") is not None:
            total_passed = merged_exec.get("passed", total_passed)
            total_failed = merged_exec.get("failed", total_failed)

        # 合并后的代码里也可能有分析注释（模型把分析写在合并产物里）——再收获一次
        from trinitycode.core.trinity.audit_flow.units.rules import harvest_bug_analysis

        all_analysis.extend(harvest_bug_analysis(merged_code, language))

        # 合并后仍可能有测试自身异常（跨块干扰，单函数执行时不可见）→ 机械剔除并重跑（仅 Python）
        if is_python:
            for _ in range(execution.merge_strip_rounds if execution else 2):
                m_findings, m_errors = classify_failures_for(
                    language, merged_exec.get("stdout", ""), merged_exec.get("stderr", ""), file_path,
                )
                if not m_errors:
                    break
                bad_names = [e.split("::")[-1].split(":")[0].strip() for e in m_errors]
                merged_code, stripped = strip_test_functions(merged_code, bad_names)
                if not stripped:
                    break
                merged_exec = await _run(merged_code)
                total_passed = merged_exec.get("passed", total_passed)
                total_failed = merged_exec.get("failed", total_failed)

    # ---- 覆盖率补测（仅 Python；circular 不测算）——按强度开关 ----
    module_coverage = 0.0
    if execution is None or execution.coverage_repair:
        if spec.coverage_repair and all_test_code and llm_adapter:
            repair_result = await coverage_repair_unit(
                source_file=file_path,
                llm_adapter=llm_adapter,
                max_tokens=max_tokens,
                language=language,
                module_path=module_path,
                project_root=project_root,
            )
            module_coverage = repair_result.get("coverage", 0.0)

    return TestReport(
        file=info.path, language=info.language,
        strategy=spec.name,
        functions_tested=objs_tested,
        tests_passed=total_passed,
        tests_failed=total_failed,
        coverage=module_coverage if module_coverage > 0 else (total_coverage / objs_tested if objs_tested else 0),
        error=all_errors[0] if all_errors else "",
        bug_analysis=all_analysis,
        done_objects=list(done),
    )


def classify_failures_if_needed(exec_result: dict, file_path: str, language: str = "python"):
    """strip 后重新分类（从 rules 单元取，避免引擎顶层再 import 一堆）。

    stdout/stderr 缺失或显式 None 都按空串传（None 会让分类器崩溃）。
    """
    stdout = exec_result.get("stdout")
    stderr = exec_result.get("stderr")
    return classify_failures_for(
        language,
        stdout if isinstance(stdout, str) else "",
        stderr if isinstance(stderr, str) else "",
        file_path,
    )
