"""基础单元——提示词组装（通用骨架 + 映射表场景片段）。

骨架只有一份；场景差异来自 StrategySpec（策略），语言差异来自 langs.LangProfile。
"""

from __future__ import annotations

from trinitycode.core.trinity.audit_flow.langs import (
    LANG_PROFILES,
    import_line_for,
    template_for,
)
from trinitycode.core.trinity.audit_flow.spec import StrategySpec


def _fill(template: str, **values) -> str:
    """占位符替换（不用 str.format——模板里本来就含 { } 语法示例）。"""
    out = template
    for key in sorted(values, key=len, reverse=True):
        out = out.replace("{" + key + "}", str(values[key]))
    return out


def _principles_section(spec: StrategySpec, is_python: bool) -> str:
    """关键原则段——Python 用策略原文；非 Python 去掉 Python 专属表述。

    策略的 key_principles 是 Python 语境写的（pytest/monkeypatch 等），
    非 Python 语言只保留通用的审计原则（断言写正确行为/失败即发现），
    测试框架细节以 LangProfile 为准。
    """
    raw = spec.key_principles or ""  # None → 空串（不 crash）
    if is_python:
        return f"## 关键原则\n{raw}\n"
    import re as _re

    # Python 专属框架词——非 Python 语言全部过滤（pytest/unittest/mock/
    # fixture/parametrize/asyncio/monkeypatch/import 源模块/import 泛匹配）
    _PY_FRAMEWORK_WORDS = (
        r"pytest|unittest|monkeypatch|asyncio|"
        r"import\s+源模块|fixture|parametrize|mock|\bimport\b"
    )
    # 空行（""）保留；纯空白行（"   "）过滤——输出干净
    lines = [
        line for line in raw.split("\n")
        if line == ""  # 空行保留
        or (line.strip() and not _re.search(_PY_FRAMEWORK_WORDS, line, _re.I))
    ]
    kept = "\n".join(lines).strip()  # 去首尾空白（中间空行保留）
    if not kept:
        kept = (
            "- 发现缺陷时，断言必须写业务期望的「正确行为」——绝不能断言当前的错误行为\n"
            "- 如果代码有缺陷，测试应该失败——失败就是发现\n"
            "- 断言要验证具体值/状态，不要只检查非空"
        )
    return f"## 关键原则（通用）\n{kept}\n"


def build_prompt(
    spec: StrategySpec,
    obj: dict,
    module_path: str,
    file_path: str,
    existing_tests: list[str],
    ctx: dict | None = None,
    analysis_str: str = "",
    cycle_members: list[str] | None = None,
    layout: dict | None = None,
) -> str:
    """按映射表组装完整审计 prompt。

    obj 归一化字段：name / source / docstring / signature / bases / methods / is_async
    ctx: 函数类策略的 trim_context 结果（提供 imports/dependencies/cross_file_deps/global_state）
    layout: 语言布局（langs.build_layout 的结果）——决定围栏、导入行、模板、测试文件位置
    """
    obj_name = obj["name"]
    language = (layout or {}).get("language", "python")
    profile = LANG_PROFILES.get(language) or LANG_PROFILES["python"]
    fence = (layout or {}).get("fence", "python")
    is_python = language == "python"

    imports = ctx.get("imports", []) if ctx else []
    deps = ctx.get("dependencies", []) if ctx else []
    cross_deps = ctx.get("cross_file_deps", []) if ctx else []
    global_state = ctx.get("global_state", []) if ctx else []

    parts: list[str] = [spec.opener, spec.concept]

    if spec.show_cycle_members and cycle_members:
        cycle_str = "\n".join(f"  - {m}" for m in cycle_members) or "  （未知）"
        parts.append(f"## 循环依赖成员\n{cycle_str}\n\n")

    # 概念段与关键原则是 Python 语境写的（pytest/async 等）——非 Python 语言不注入，
    # 语言的测试形态一律以 LangProfile 的模板与生成要求为准，避免表述串台
    if not is_python:
        parts = [parts[0]]

    # 输出顺序约束——模型爱先写长分析（Go 格实测：7 个 bug 的长注释吃掉 token，测试没写完）。
    # 统一要求：先写测试函数，分析简短。
    parts.append(
        "## 输出顺序\n"
        "先写测试函数（每个发现的 bug 一个），bug 分析用简短注释（1-2 行）写在测试上方——"
        "分析太长会吃掉 token 导致测试写不完\n"
    )

    # 目标
    target_lines = [f"文件: {file_path}", f"模块: {module_path}", f"{spec.obj_label}: {obj_name}"]
    if not is_python:
        target_lines.append(f"语言: {profile.name}（测试框架: {profile.framework}）")
    if spec.extra_target_line:
        target_lines.append(spec.extra_target_line.format(
            kind=("异步协程（async def）" if obj.get("is_async") else "同步函数（def）"),
            bases=obj.get("bases", ""),
        ))
    if obj.get("signature"):
        target_lines.append(f"{spec.signature_label}: {obj['signature']}")
    parts.append("## 目标\n" + "\n".join(target_lines) + "\n\n")

    # 源码与文档
    parts.append(f"{spec.source_title}\n```{fence}\n{obj['source']}\n```\n\n")
    parts.append(f"{spec.doc_title}\n```\n{obj.get('docstring') or '（无 docstring）'}\n```\n\n")

    # 基础设施函数（调用其他函数/IO）——测它们需要 mock 隔离，prompt 没给指引模型会
    # 烧推理在"发明测试方法"上（自审计 dense 文件空响应的根因：merge_and_rerun 调
    # run_tests/Path，但 prompt 的测试指引只有业务函数姿势）
    _src = obj.get("source") or ""
    _infra_patterns = ("run_tests(", "Path(", "open(", "subprocess",
                       "get_executor(", "ast.parse", "compile(", "json.loads",
                       "sqlite3", "mock", "patch(")
    if any(pat in _src for pat in _infra_patterns):
        parts.append(
            "## 测试基础设施函数（调用其他函数/IO 的）\n"
            "这个函数调用其他函数/文件 IO——用 unittest.mock.patch 隔离依赖"
            "（run_tests / analyzer / 文件 IO），\n"
            "断言 mock 被正确调用、文件被正确写入、返回值正确——不要真实执行整条管线\n\n"
        )

    # 类特有：方法列表
    if spec.obj_kind == "class":
        methods_str = "\n".join(f"  {m}" for m in obj.get("methods", [])) or "  （无方法）"
        parts.append(f"## 方法列表\n{methods_str}\n\n")

    # 依赖上下文（仅 Python 有 AST 级别的上下文提取）
    if is_python:
        parts.append(f"## 同文件 import 列表\n```python\n{chr(10).join(imports) or '（无）'}\n```\n\n")
        if spec.show_deps:
            parts.append(f"## 同文件依赖签名\n{chr(10).join(deps) or '（无）'}\n\n")
        if spec.show_cross_deps:
            parts.append(f"## 跨文件依赖签名\n{chr(10).join(cross_deps) or '（无跨文件依赖）'}\n\n")
        if spec.show_global_state:
            parts.append(f"## 全局状态（函数依赖的全局变量）\n{', '.join(global_state) or '（无）'}\n\n")
    if spec.show_analysis:
        parts.append(f"## 函数分析（AST 自动分析）\n{analysis_str or '（分析不可用）'}\n\n")

    if existing_tests:
        parts.append(
            f"## 已有测试文件\n已有: {', '.join(existing_tests[:10])}\n不要重复生成相同测试。\n\n"
        )

    parts.append(_principles_section(spec, is_python))

    # 测试文件位置 + 生成要求 + 模板：Python 走策略模板，其他语言走语言模板
    if is_python:
        if spec.show_test_location:
            parts.append(
                f"## 测试文件位置\n"
                f"测试文件写到项目 tests/ 目录，文件名: {module_path.replace('.', '_')}_test.py\n"
                f"导入被测模块: from {module_path} import {obj_name}\n\n"
            )
        gen_req = _fill(spec.gen_requirements, name=obj_name, module_path=module_path)
        parts.append(f"## 生成要求\n{gen_req}\n\n")
        parts.append(spec.template(module_path, obj_name))
        return "".join(parts)

    layout = layout or {}
    test_location = profile.test_location.format(rel=layout.get("test_rel", ""))
    import_line = import_line_for(layout, obj_name)
    parts.append(
        f"## 测试文件位置\n"
        f"{test_location}\n"
        f"导入被测对象: {import_line}\n\n"
    )
    gen_req = _fill(
        profile.gen_requirements,
        name=obj_name,
        name_camel=obj_name[:1].upper() + obj_name[1:],
        import_line=import_line,
        marker=profile.marker,
        module=module_path,
        package=layout.get("package", ""),
    )
    parts.append(f"## 生成要求\n{gen_req}\n\n")
    parts.append(template_for(layout, obj_name))
    return "".join(parts)
