"""基础单元——执行（按语言的测试执行、合并写入、Python 覆盖率补测）。"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from trinitycode.core.trinity.audit_flow.langs import LANG_PROFILES
from trinitycode.core.trinity.local_executors import _unique_test_name, get_executor
from trinitycode.core.trinity.audit_flow.units.rules import validate_test_code


def run_tests(layout: dict, test_code: str, file_path: str) -> dict:
    """按语言布局执行测试——语言差异只体现在执行器与落盘位置。

    layout 来自 langs.build_layout：提供 language / executor / test_abs / crate_root。
    """
    language = layout.get("language", "python")
    profile = LANG_PROFILES.get(language) or LANG_PROFILES["python"]
    executor = get_executor(profile.executor)
    if executor is None:
        return {"success": False, "error": f"执行器未注册: {profile.executor}"}

    kwargs: dict[str, Any] = {"test_code": test_code, "file_path": file_path}
    # 权威项目根——layout 已知（audit 管道传入），executor 不再各自推断
    # （推断有洞：build.zig 不是标记、策略 3 对 src/ 下文件返回错目录——任何机器
    # 上都可能踩）。executor 内 kwargs 有 project_root 就用，缺省才回退推断。
    if layout.get("project_root"):
        kwargs["project_root"] = layout["project_root"]
    if language in ("javascript", "typescript"):
        kwargs["language"] = language
    if language == "rust":
        kwargs["crate_root"] = layout.get("crate_root", "")
    if layout.get("test_abs"):
        kwargs["test_path"] = layout["test_abs"]
    return executor(**kwargs)


def run_pytest(test_code: str, file_path: str) -> dict:
    """Python 单文件执行（兼容入口，内部走 run_tests）。"""
    from trinitycode.core.trinity.audit_flow.units.info import infer_module_path
    from trinitycode.core.trinity.audit_flow.langs import build_layout

    module_path, project_root = infer_module_path(file_path)
    layout = build_layout("python", file_path, project_root, module_path)
    return run_tests(layout, test_code, file_path)


def _merge_go(codes: list[str]) -> str:
    """Go 合并：package 只留一行，所有 import 提到最前面并去重。

    Go 要求 import 出现在其他声明之前；每个对象的测试文件各带一个 import 块，
    直接拼接会得到「imports must appear before other declarations」。
    """
    package_line = "package main"
    imports: list[str] = []
    bodies: list[str] = []

    for code in codes:
        current_import: list[str] | None = None
        body: list[str] = []
        for line in code.split("\n"):
            stripped = line.strip()
            if stripped.startswith("package "):
                package_line = stripped
                continue
            if stripped.startswith("import ("):
                current_import = []
                continue
            if current_import is not None:
                if stripped == ")":
                    imports.extend(current_import)
                    current_import = None
                elif stripped:
                    current_import.append(stripped)
                continue
            if stripped.startswith("import "):
                imports.append(stripped[len("import "):].strip())
                continue
            body.append(line)
        bodies.append("\n".join(body).strip("\n"))

    seen: set[str] = set()
    unique_imports: list[str] = []
    for imp in imports:
        if imp not in seen:
            seen.add(imp)
            unique_imports.append(imp)

    header = package_line + "\n\n"
    if unique_imports:
        header += "import (\n" + "\n".join(f"\t{i}" for i in unique_imports) + "\n)\n\n"
    return header + "\n\n".join(b for b in bodies if b.strip())


def _top_level_names(language: str, code: str) -> set[str]:
    """提取代码顶层声明的符号名（函数/类/类型）——检测合并冲突用。"""
    import re as _re

    patterns = {
        "python": r"^\s*(?:async\s+)?def\s+(\w+)|^class\s+(\w+)",
        "javascript": r"^function\s+(\w+)|^export\s+function\s+(\w+)|^(?:export\s+)?(?:const|let|var)\s+(\w+)\s*=|^class\s+(\w+)",
        "typescript": r"^function\s+(\w+)|^export\s+function\s+(\w+)|^(?:export\s+)?(?:const|let)\s+(\w+)\s*=|^class\s+(\w+)",
        "go": r"^func\s+(?:\([^)]*\)\s*)?(\w+)|^type\s+(\w+)",
        "rust": r"^(?:pub(?:\([^)]*\))?\s+)?fn\s+(\w+)|^(?:pub\s+)?(?:struct|enum|trait|impl)\s+(\w+)",
        "zig": r"^(?:pub\s+)?fn\s+(\w+)|^const\s+(\w+)\s*=",
        "java": r"^public\s+class\s+(\w+)|^class\s+(\w+)",
    }
    pat = patterns.get(language, r"^\s*def\s+(\w+)")
    names: set[str] = set()
    for m in _re.finditer(pat, code, _re.M):
        for g in m.groups():
            if g:
                names.add(g)
    return names


def _has_name_conflict(language: str, codes: list[str]) -> bool:
    """多对象的测试代码是否存在顶层符号重名（合并必炸：Go redeclared、JS 重复声明、
    Rust E0428、Python 签名不一致运行时错）。

    Go 格实测：7 个函数各生成一份 newTestManager（helper），签名不一致——
    合并后编译错。修法：检测到冲突退化为每对象独立文件（同包多文件合法）。
    """
    if len(codes) < 2:
        return False
    seen: set[str] = set()
    for code in codes:
        names = _top_level_names(language, code)
        if names & seen:
            return True
        seen |= names
    return False


def _merge_codes(language: str, codes: list[str]) -> str:
    """把同一文件各对象的测试合并成一份——按语言去掉重复的头部声明。

    每个对象都是独立生成的，各自带 import / package / @import 声明；
    直接拼接在 JS（重复 import 重声明）、Go（import 位置非法）、Zig（重复 const）下会编译失败。
    """
    if language == "python":
        return "\n\n".join(codes)
    if language == "rust":
        # Rust 的重复 use 只是 warning，不阻断编译
        return "\n\n".join(codes)
    if language == "go":
        return _merge_go(codes)

    merged: list[str] = []
    seen_headers: set[str] = set()
    for code in codes:
        kept: list[str] = []
        lines = code.split("\n")
        i = 0
        while i < len(lines):
            line = lines[i]
            stripped = line.strip()
            # JS/TS 的 import 可能跨多行（import {\n a,\n} from 'x'）——
            # 按完整语句去重，避免把续行留在合并产物里造成语法错误
            if language in ("javascript", "typescript") and stripped.startswith("import "):
                statement_lines = [line]
                # 单行 import 直接收口；多行吞到含 from 的那一行为止
                if not (stripped.endswith("'") or stripped.endswith(";") or " from " in stripped):
                    j = i + 1
                    while j < len(lines):
                        statement_lines.append(lines[j])
                        if " from " in lines[j] or lines[j].strip().endswith(";"):
                            break
                        j += 1
                    i = j + 1
                else:
                    i += 1
                statement = "\n".join(statement_lines)
                key = re.sub(r"\s+", " ", statement).strip()
                if key in seen_headers:
                    pass  # 重复 import 语句：整条去掉
                else:
                    seen_headers.add(key)
                    kept.extend(statement_lines)
                continue
            if language == "zig" and stripped.startswith("const ") and "@import(" in stripped:
                if stripped in seen_headers:
                    i += 1
                    continue
                seen_headers.add(stripped)
                kept.append(line)
                i += 1
                continue
            kept.append(line)
            i += 1
        merged.append("\n".join(kept).strip("\n"))
    return "\n\n".join(merged)


def merge_and_rerun(
    layout: dict,
    all_test_code: list[str],
    file_path: str,
    obj_names: list[str] | None = None,
) -> tuple[str, dict]:
    """合并写入——每个对象的测试都写同一文件，后写覆盖先写，
    所以循环结束后把全部测试合并写入，并以合并后的真实文件重新执行拿最终统计。

    冲突退化：顶层符号重名（各对象 helper 签名不一致）或 Java（类名=文件名）——
    每对象写独立文件逐个执行聚合统计。

    返回 (合并代码, 执行结果)。
    """
    if not all_test_code:
        return "", {}
    language = layout.get("language", "python")

    # 冲突退化：检测到顶层符号重名（Go redeclared / JS 重复声明 / Rust E0428 /
    # Python helper 签名不一致）或 Java（public 类名必须等于文件名）——
    # 每对象写独立文件，逐个执行后聚合统计（同包/同目录多文件合法）
    if language == "java" or _has_name_conflict(language, all_test_code):
        base = Path(layout.get("test_abs") or "")
        total: dict[str, Any] = {"passed": 0, "failed": 0, "stdout": "", "stderr": ""}
        for i, code in enumerate(all_test_code):
            obj_name = (obj_names or [])[i] if i < len(obj_names or []) else f"obj{i}"
            if language == "java":
                camel = obj_name[:1].upper() + obj_name[1:]
                obj_path = base.parent / f"{camel}AuditTest.java"
            else:
                obj_path = base.parent / f"{base.stem}_{i}{base.suffix}"
            obj_layout = dict(layout)
            obj_layout["test_abs"] = str(obj_path)
            obj_path.parent.mkdir(parents=True, exist_ok=True)
            obj_path.write_text(code, encoding="utf-8")
            exec_result = run_tests(obj_layout, code, file_path)
            total["passed"] += exec_result.get("passed", 0)
            total["failed"] += exec_result.get("failed", 0)
            total["stdout"] += exec_result.get("stdout", "")
            total["stderr"] += exec_result.get("stderr", "")
            if exec_result.get("error") and not total.get("error"):
                total["error"] = exec_result["error"]
        merged_code = "\n\n".join(all_test_code)  # 报告口径用；交付物是上面的独立文件
        return merged_code, total

    merged_code = _merge_codes(language, all_test_code)

    test_abs = layout.get("test_abs") or ""
    if not test_abs:
        layout = dict(layout)
        test_abs = str(Path(file_path).parent / f"{Path(file_path).stem}{layout.get('suffix', '_test.py')}")
        layout["test_abs"] = test_abs
    path = Path(test_abs)
    path.parent.mkdir(parents=True, exist_ok=True)
    # 原子写（tmp + replace）——崩溃中途不留半截产物（产物收敛后的唯一写点）
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(merged_code, encoding="utf-8")
    os.replace(tmp, path)

    return merged_code, run_tests(layout, merged_code, file_path)


def _count_executable(source_code: str) -> int:
    """估算可执行行数（补测覆盖率分母——粗略但够用）。"""
    return sum(
        1 for line in source_code.split("\n")
        if line.strip() and not line.strip().startswith("#")
    )


def _shell_quote(p: str) -> str:
    """Windows-safe 引号包裹（路径含空格/反斜杠）。"""
    return '"' + p.replace('"', '\\"') + '"'


def _measure_coverage(
    language: str,
    run_files: list[str],
    source_file: str,
    module_path: str,
    project_root: str,
) -> tuple[float | None, list[int]]:
    """按语言测量覆盖率——返回 (百分比, 未覆盖行列表)；不可用返回 (None, [])。

    语言无关架构的补测：测量工具按语言分派（Python pytest-cov / Go coverprofile /
    Rust llvm-cov）；TS/Zig 工具链待接——返回 None 时补测跳过（不假装）。
    """
    # subprocess 顶部已导入

    if language == "python":
        cov_json = Path(project_root) / "coverage.json"
        try:
            from trinitycode.core.trinity.local_executors import _sandboxed_env
            subprocess.run(
                [sys.executable, "-m", "pytest", *run_files,
                 "--cov=" + module_path, "--cov-report=json", "--cov-branch",
                 "-q", "--tb=short", "--no-header"],
                capture_output=True, text=True, timeout=120,
                cwd=project_root, env=_sandboxed_env(),
            )
        except subprocess.TimeoutExpired:
            return None, []
        if not cov_json.exists():
            return None, []
        try:
            data = json.loads(cov_json.read_text(encoding="utf-8"))
            pct = data.get("totals", {}).get("percent_covered", 0.0)
            files = data.get("files", {}) or {}
            target = None
            for path_key, fdata in files.items():
                if Path(path_key).as_posix().endswith(Path(source_file).as_posix()):
                    target = fdata
                    break
            if target is None and files:
                target = next(iter(files.values()))
            missing = list(target.get("missing_lines", [])[:20]) if target else []
            try:
                cov_json.unlink(missing_ok=True)
            except OSError:
                pass
            return pct, missing
        except Exception:
            return None, []
    if language == "go":
        cov_file = Path(project_root) / "coverage.out"
        try:
            subprocess.run(
                ["go", "test", "-coverprofile=coverage.out", *run_files],
                capture_output=True, text=True, timeout=120, cwd=project_root,
            )
        except (subprocess.TimeoutExpired, FileNotFoundError):
            return None, []
        if not cov_file.exists():
            return None, []
        try:
            missing = []
            src_rel = Path(source_file).relative_to(Path(project_root)).as_posix()
            for line in cov_file.read_text(encoding="utf-8").splitlines()[1:]:
                parts = line.split()
                if len(parts) >= 3 and parts[0] == src_rel and int(parts[1].split(".")[0]) == 0:
                    missing.append(int(parts[2].split(":")[0]))
            total = sum(1 for _ in Path(source_file).read_text(encoding="utf-8").splitlines())
            pct = 100.0 * (total - len(missing)) / max(1, total)
            try:
                cov_file.unlink(missing_ok=True)
            except OSError:
                pass
            return pct, missing[:20]
        except Exception:
            return None, []
    if language in ("javascript", "typescript"):
        # c8（npx 拉起）标准 node 覆盖率——实测：JSON 落盘 coverage/coverage-final.json
        # （istanbul 格式：s = 语句命中计数，statementMap = 语句→行号）
        cov_dir = Path(project_root) / "coverage"
        try:
            # Windows 下 npx 是 npx.cmd——shell=True 让系统解析
            subprocess.run(
                f'npx c8 --reporter=json --report-dir=coverage'
                f' node --test {" ".join(_shell_quote(f) for f in run_files)}',
                capture_output=True, text=True, timeout=120,
                cwd=project_root, shell=True,
            )
        except (subprocess.TimeoutExpired, FileNotFoundError, OSError):
            return None, []
        final = cov_dir / "coverage-final.json"
        if not final.exists():
            return None, []
        try:
            data = json.loads(final.read_text(encoding="utf-8"))
            covered = 0
            total = 0
            missing: list[int] = []
            for fname, fdata in data.items():
                if not isinstance(fdata, dict) or "s" not in fdata:
                    continue
                if not fname.replace("\\", "/").endswith(
                    Path(source_file).as_posix().split("/")[-1]
                ):
                    continue  # 只看被测文件
                smap = fdata.get("statementMap", {})
                hits = fdata.get("s", {})
                for sid, count in hits.items():
                    total += 1
                    if (count or 0) > 0:
                        covered += 1
                    else:
                        loc = smap.get(sid, {})
                        line = loc.get("line") or loc.get("start", {}).get("line")
                        if line:
                            missing.append(int(line))
                break
            if total == 0:
                return None, []
            pct = 100.0 * covered / total
            try:
                shutil.rmtree(cov_dir, ignore_errors=True)
            except OSError:
                pass
            return pct, sorted(set(missing))[:20]
        except Exception:
            return None, []
    # Rust：cargo-llvm-cov（cargo install 装好后可用）——lcov 格式：
    # DA:<行>,<命中> 记录——DA 行 0 = 未覆盖；LF/LH = 总/覆盖语句数
    if language == "rust":
        lcov = Path(project_root) / "coverage.lcov"
        try:
            # cargo-llvm-cov 链接需要 MSVC 环境（Windows）——复用 _msvc_env 抓 vcvars
            from trinitycode.core.trinity.local_executors import _msvc_env

            env = os.environ.copy()
            msvc = _msvc_env()
            if msvc:
                env.update(msvc)
            subprocess.run(
                ["cargo", "llvm-cov", "--lcov", "--output-path", "coverage.lcov"],
                capture_output=True, text=True, timeout=300,
                cwd=project_root, env=env,
            )
        except (subprocess.TimeoutExpired, FileNotFoundError, OSError):
            return None, []
        if not lcov.exists():
            return None, []
        try:
            covered = 0
            total = 0
            missing: list[int] = []
            for line in lcov.read_text(encoding="utf-8", errors="ignore").splitlines():
                if line.startswith("DA:"):
                    _, rest = line.split(":", 1)
                    ln, count = rest.split(",", 1)
                    total += 1
                    if int(count or 0) > 0:
                        covered += 1
                    else:
                        missing.append(int(ln))
                elif line.startswith("LF:"):
                    total = max(total, int(line[3:]))
                elif line.startswith("LH:"):
                    covered = max(covered, int(line[3:]))
            if total == 0:
                return None, []
            pct = 100.0 * covered / total
            try:
                lcov.unlink(missing_ok=True)
            except OSError:
                pass
            return pct, sorted(set(missing))[:20]
        except Exception:
            return None, []
    # Zig：无标准覆盖率工具（生态空白——造覆盖率工具需改 Zig 编译器，超出项目层级）→ 不可用，诚实跳过
    return None, []


def _validate_repair(language: str, code: str, module_path: str) -> tuple[bool, str]:
    """补测代码验证——按语言分派（Python AST 级，其他结构级）。"""
    if language == "python":
        return validate_test_code(test_code=code, source_names=[], source_module=module_path)
    from trinitycode.core.trinity.audit_flow.units.rules import validate_test_code_for

    return validate_test_code_for(language, code, obj_names=[])


async def coverage_repair(
    source_file: str,
    llm_adapter,
    max_tokens: int,
    max_rounds: int = 2,
    language: str = "python",
    module_path: str = "",
    project_root: str = "",
) -> dict[str, Any]:
    """覆盖率驱动补测——补测 prompt 带未覆盖行（语言无关架构：按语言分派覆盖率测量）。

    Python: pytest-cov；Go: go test -coverprofile；Rust: cargo llvm-cov。
    Rust cargo-llvm-cov / Zig 生态无工具 → None（补测跳过，不假装）。
    """
    from trinitycode.core.trinity.audit_flow.units.info import infer_module_path

    if not module_path:
        module_path, project_root = infer_module_path(source_file)
    source_code = Path(source_file).read_text(encoding="utf-8", errors="ignore")
    tests_dir = Path(project_root) / "tests"
    existing_path = tests_dir / _unique_test_name(source_file, project_root, "_test.py")
    repair_path = tests_dir / f"{module_path.replace('.', '_')}_repair_test.py"
    repair_code = ""
    current_coverage = 0.0

    for _ in range(max_rounds):
        run_files: list[str] = []
        if existing_path.exists():
            run_files.append(str(existing_path.resolve()))
        if repair_code:
            repair_path.write_text(repair_code, encoding="utf-8")
            run_files.append(str(repair_path.resolve()))
        if not run_files:
            break

        measured, uncovered_lines = _measure_coverage(
            language, run_files, source_file, module_path, project_root,
        )
        if measured is None:
            break  # 该语言覆盖率测量不可用——跳过补测（不假装）
        current_coverage = measured
        if current_coverage >= 95.0 or not uncovered_lines:
            break

        uncovered_str = "\n".join(f"  第 {line} 行" for line in uncovered_lines)
        _lang_hint = {
            "python": "3. 使用 pytest 框架\n4. 断言按业务逻辑算\n5. 直接输出 Python 测试代码",
            "javascript": "3. 使用 node:test + node:assert/strict\n4. 断言按业务逻辑算\n5. 直接输出 JS 测试代码",
            "typescript": "3. 使用 node:test（导入带 .ts 后缀）\n4. 断言按业务逻辑算\n5. 直接输出 TS 测试代码",
            "go": "3. 使用 go test（同 package，func Test 开头）\n4. 断言按业务逻辑算\n5. 直接输出 Go 测试代码",
            "rust": "3. 使用 #[test]\n4. 断言按业务逻辑算\n5. 直接输出 Rust 测试代码",
            "java": "3. 使用 JUnit 5\n4. 断言按业务逻辑算\n5. 直接输出 Java 测试代码",
            "zig": "3. 使用 zig test（test \"audit:\" 前缀）\n4. 断言按业务逻辑算\n5. 直接输出 Zig 测试代码",
        }.get(language, "3. 直接输出测试代码")
        repair_prompt = (
            f"你是一位测试审计专家。以下代码有未覆盖的行，请找出潜在 bug 并写测试。\n\n"
            f"## 完整函数源码\n"
            f"```\n{source_code}\n```\n\n"
            f"## 未覆盖的代码行\n"
            f"{uncovered_str}\n\n"
            f"## 已有测试覆盖\n"
            f"已有测试覆盖了大部分代码，请只生成覆盖上述未覆盖行的额外测试。\n"
            f"仔细分析这些未覆盖行是否有 bug（逻辑错误、边界遗漏、异常处理缺失），\n"
            f"如果发现 bug，按业务逻辑写断言（测试应该失败——失败就是发现）。\n\n"
            f"## 生成要求\n"
            f"1. 只生成覆盖上述未覆盖行的测试函数\n"
            f"2. 不要重复已有测试\n"
            f"{_lang_hint}\n"
        )

        if not llm_adapter:
            break

        try:
            response = llm_adapter.generate_with_metadata(
                prompt=repair_prompt, max_tokens=3000, temperature=0.2,
            )
            new_repair_code = response.content
            is_valid, r_error = _validate_repair(language, new_repair_code, module_path)
            # 补测代码不合格时带错误重试（否则一轮补测白费）
            r_attempt = 0
            while not is_valid and r_attempt < 2:
                r_attempt += 1
                retry_resp = llm_adapter.generate_with_metadata(
                    prompt=repair_prompt + (
                        f"\n\n## 上次生成的代码（验证不通过）\n"
                        f"```\n{new_repair_code}\n```\n\n"
                        f"## 问题\n{r_error}\n\n"
                        f"## 要求\n"
                        f"1. 按问题修正：补上框架导入、所有测试函数都要有验证具体值/状态的断言\n"
                        f"2. 只输出覆盖上述未覆盖行的测试代码\n"
                    ),
                    max_tokens=3000, temperature=0.2,
                )
                new_repair_code = retry_resp.content
                is_valid, r_error = _validate_repair(language, new_repair_code, module_path)
            if is_valid:
                repair_code = (repair_code + "\n\n" + new_repair_code) if repair_code else new_repair_code
        except Exception:
            break

    # 清理临时覆盖率产物（coverage.json 已在 _measure_coverage 内清理）；
    # 本轮没生成补测时清掉旧的补测文件（避免陈旧内容残留）
    for p in [Path(project_root) / ".coverage"]:
        try:
            p.unlink(missing_ok=True)
        except OSError:
            pass
    if not repair_code:
        try:
            repair_path.unlink(missing_ok=True)
        except OSError:
            pass

    return {"coverage": current_coverage}


def infer_module_path_from(file_path: str) -> tuple[str, str]:
    """延迟导入避免循环依赖（infer_module_path 在 info 单元）。"""
    from trinitycode.core.trinity.audit_flow.units.info import infer_module_path
    return infer_module_path(file_path)
