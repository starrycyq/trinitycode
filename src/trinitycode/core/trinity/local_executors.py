"""本地执行器 - 不需要 LLM 的节点执行逻辑。

这些执行器用于确定性操作，如文件读写、备份管理等。
遵循 Trinity 架构：每个执行器都是独立的函数，可以被节点调用。
"""

from __future__ import annotations

import hashlib
import json
import keyword
import os
import re
import shutil
import subprocess
import sys
import ast
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any


# ============================================================================
# 区域配置
# ============================================================================

# 系统核心区 - 只读
SYSTEM_ZONES = {
    "src/trinitycode",
    ".trinitycode",
    "config",
}

# 工作区 - 可写（用户代码）
WORKSPACE_ZONES = {
    "src",
    "test_target",
    "examples",
}

# 输出区 - 可写（生成的测试、文档等）
OUTPUT_ZONES = {
    "tests",
    "generated",
    "output",
    "docs",
}


def _unique_test_name(file_path: str, project_root: str, suffix: str) -> str:
    """从源文件路径生成唯一的测试文件名。

    避免同名文件冲突（如 5 个 mod.rs 都生成 mod_test.py）。
    用源文件相对路径的层级生成唯一名：
      src/framework/mod.rs  → framework_mod_test.py
      src/ui/widgets/tabs.rs → ui_widgets_tabs_test.py
      src/mod.rs            → mod_test.py（顶层文件保持简洁）
    """
    if not file_path or not project_root:
        # 无法推断项目根目录，回退到文件名
        return (Path(file_path).stem if file_path else "test") + suffix

    try:
        fp = Path(file_path)
        root = Path(project_root)
        rel = fp.relative_to(root)
        # 取相对路径，去掉 src/ lib/ app/ 等常见前缀
        parts = list(rel.parts)
        if parts and parts[0] in ("src", "lib", "app", "source"):
            parts = parts[1:]
        if not parts:
            return (fp.stem if fp.stem else "test") + suffix
        # 用路径层级拼接：framework/mod.rs → framework_mod
        name = "_".join(parts[:-1] + [parts[-1].rsplit(".", 1)[0]])
        # 截断过长名称（Windows 路径限制 255 字符）
        if len(name) > 100:
            name = name[:100]
        return name + suffix
    except ValueError:
        # relative_to 失败（不在项目根目录下），回退到文件名
        return (Path(file_path).stem if file_path else "test") + suffix


def _sandboxed_env() -> dict:
    """生成/产物测试的运行环境——HOME 沙箱化。

    生成的测试可能写 Path.home()（如配置文件）；不隔离会污染开发者真实的
    ~/.trinitycode（实测发生过：产物测试把 target_coverage 写成 0.0、
    llm_model 写成 gpt-4）。沙箱目录留在系统临时区（KB 级，操作系统周期清理）。
    """
    env = os.environ.copy()
    sandbox = Path(tempfile.mkdtemp(prefix="trinity_home_sandbox_"))
    env["USERPROFILE"] = str(sandbox)
    env["HOME"] = str(sandbox)
    env.pop("HOMEDRIVE", None)
    env.pop("HOMEPATH", None)
    return env


def _get_zone(file_path: Path, project_root: Path) -> str:
    """判断文件所属区域。

    Returns:
        "system" | "workspace" | "output" | "unknown"
    """
    try:
        file_path = Path(file_path)
        rel_path = file_path.relative_to(project_root)
        rel_str = str(rel_path).replace("\\", "/")

        # 项目根本身不属于任何区域
        if rel_str == ".":
            return "unknown"

        # 检查路径边界：zone 必须等于整个相对路径，或其后紧跟 "/"
        # （避免 "sys" 误匹配 "system/foo.py" 这类前缀越界）
        for zones, label in (
            (SYSTEM_ZONES, "system"),
            (WORKSPACE_ZONES, "workspace"),
            (OUTPUT_ZONES, "output"),
        ):
            for zone in zones:
                # 规范化：去掉尾斜杠（兼容 "sys/" 这类写法）
                zone = zone.rstrip("/")
                # 跳过空字符串 zone（startswith("") 恒为 True，会匹配一切）
                if not zone:
                    continue
                if rel_str == zone or rel_str.startswith(zone + "/"):
                    return label

        return "unknown"
    except (ValueError, AttributeError):
        # ValueError: 不在项目根目录下；AttributeError: 类型不匹配（如传入 str）
        return "unknown"


def _check_write_permission(
    file_path: Path, 
    zone: str, 
    allow_zones: list[str],
    project_root: Path
) -> tuple[bool, str]:
    """检查写入权限。
    
    Args:
        file_path: 目标文件路径
        zone: 文件所属区域
        allow_zones: 允许写入的区域列表
        project_root: 项目根目录
    
    Returns:
        (allowed, error_message)
    """
    # 检查是否在项目目录内
    try:
        file_path.resolve().relative_to(project_root.resolve())
    except ValueError:
        return False, f"路径不在项目目录内: {file_path}"
    
    # 检查区域权限
    if zone not in allow_zones:
        zone_names = {
            "system": "系统核心区",
            "workspace": "工作区", 
            "output": "输出区",
            "unknown": "未知区域",
        }
        return False, f"无权写入{zone_names.get(zone, zone)}: {file_path}"
    
    return True, ""


# ============================================================================
# 文件读取执行器
# ============================================================================

def execute_file_reader(
    file_path: str,
    project_root: str,
    start_line: int | None = None,
    end_line: int | None = None,
    parse_ast: bool = False,
) -> dict[str, Any]:
    """读取文件内容。
    
    Args:
        file_path: 文件路径
        project_root: 项目根目录
        start_line: 起始行（可选）
        end_line: 结束行（可选）
        parse_ast: 是否解析 AST（可选）
    
    Returns:
        {
            "success": bool,
            "content": str,  # 文件内容
            "lines": int,    # 总行数
            "zone": str,     # 所属区域
            "ast_info": dict | None,  # AST 信息（如果 parse_ast=True）
        }
    """
    path = Path(file_path)
    if not path.is_absolute():
        path = Path(project_root) / path
    
    root = Path(project_root)
    zone = _get_zone(path, root)
    
    if not path.exists():
        return {
            "success": False,
            "error": f"文件不存在: {file_path}",
            "content": None,
        }
    
    try:
        with open(path, "r", encoding="utf-8") as f:
            lines = f.readlines()
        
        total_lines = len(lines)
        
        # 行范围读取
        if start_line is not None or end_line is not None:
            start = (start_line or 1) - 1
            end = end_line or total_lines
            content = "".join(lines[start:end])
        else:
            content = "".join(lines)
        
        result = {
            "success": True,
            "content": content,
            "lines": total_lines,
            "zone": zone,
            "file_path": str(path),
        }
        
        # AST 解析（仅 Python 文件）
        if parse_ast and path.suffix == ".py":
            try:
                tree = ast.parse(content)
                result["ast_info"] = {
                    "functions": [node.name for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)],
                    "classes": [node.name for node in ast.walk(tree) if isinstance(node, ast.ClassDef)],
                    "imports": [node.names[0].name for node in ast.walk(tree) if isinstance(node, ast.Import)] +
                               [node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom) and node.module],
                }
            except SyntaxError:
                result["ast_info"] = None
        
        return result
        
    except Exception as e:
        return {
            "success": False,
            "error": str(e),
            "content": None,
        }


# ============================================================================
# 文件写入执行器
# ============================================================================

def execute_file_writer(
    file_path: str,
    content: str,
    project_root: str,
    create_backup: bool = True,
    backup_dir: str = ".trinitycode/backups",
    allow_zones: list[str] | None = None,
) -> dict[str, Any]:
    """写入文件。
    
    Args:
        file_path: 文件路径
        content: 文件内容
        project_root: 项目根目录
        create_backup: 是否创建备份
        backup_dir: 备份目录
        allow_zones: 允许写入的区域列表，默认 ["workspace", "output"]
    
    Returns:
        {
            "success": bool,
            "backup_id": str | None,  # 备份 ID
            "bytes_written": int,
            "created": bool,  # 是否新建文件
        }
    """
    if allow_zones is None:
        allow_zones = ["workspace", "output"]
    
    path = Path(file_path)
    if not path.is_absolute():
        path = Path(project_root) / path
    
    root = Path(project_root)
    zone = _get_zone(path, root)
    
    # 权限检查
    allowed, error = _check_write_permission(path, zone, allow_zones, root)
    if not allowed:
        return {
            "success": False,
            "error": error,
        }
    
    # 确保目录存在
    path.parent.mkdir(parents=True, exist_ok=True)
    
    backup_id = None
    created = not path.exists()
    
    try:
        # 创建备份
        if create_backup and path.exists():
            backup_id = _create_backup(path, Path(project_root) / backup_dir)
        
        # 写入文件
        with open(path, "w", encoding="utf-8") as f:
            f.write(content)
        
        return {
            "success": True,
            "backup_id": backup_id,
            "bytes_written": len(content.encode("utf-8")),
            "created": created,
            "file_path": str(path),
            "zone": zone,
        }
        
    except Exception as e:
        return {
            "success": False,
            "error": str(e),
        }


# ============================================================================
# 备份管理执行器
# ============================================================================

def _create_backup(file_path: Path, backup_dir: Path) -> str:
    """创建文件备份。
    
    Returns:
        backup_id: 备份标识符
    """
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    file_hash = hashlib.md5(str(file_path).encode()).hexdigest()[:8]
    backup_id = f"{timestamp}_{file_hash}"
    
    # 创建备份目录
    backup_dir.mkdir(parents=True, exist_ok=True)
    
    # 备份文件
    backup_path = backup_dir / f"{backup_id}_{file_path.name}"
    shutil.copy2(file_path, backup_path)
    
    # 保存元数据
    meta_path = backup_path.with_suffix(".meta.json")
    meta = {
        "backup_id": backup_id,
        "original_path": str(file_path),
        "timestamp": timestamp,
        "size": file_path.stat().st_size,
    }
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
    
    return backup_id


def execute_backup_manager(
    action: str,
    backup_id: str | None = None,
    project_root: str = ".",
    backup_dir: str = ".trinitycode/backups",
) -> dict[str, Any]:
    """备份管理执行器。
    
    Args:
        action: 操作类型 "list" | "restore" | "delete"
        backup_id: 备份 ID（restore/delete 需要）
        project_root: 项目根目录
        backup_dir: 备份目录
    
    Returns:
        操作结果
    """
    root = Path(project_root)
    backup_path = root / backup_dir
    
    if action == "list":
        # 列出所有备份
        if not backup_path.exists():
            return {
                "success": True,
                "backups": [],
            }
        
        backups = []
        for meta_file in backup_path.glob("*.meta.json"):
            try:
                with open(meta_file, "r", encoding="utf-8") as f:
                    backups.append(json.load(f))
            except (json.JSONDecodeError, OSError):
                # 跳过损坏的 meta 文件，不让整个 list 崩溃
                continue
        
        # 按时间倒序
        backups.sort(key=lambda x: x.get("timestamp", ""), reverse=True)
        
        return {
            "success": True,
            "backups": backups,
        }
    
    elif action == "restore":
        if not backup_id:
            return {
                "success": False,
                "error": "缺少 backup_id",
            }
        
        # 查找备份文件
        backup_files = list(backup_path.glob(f"{backup_id}_*"))
        if not backup_files:
            return {
                "success": False,
                "error": f"备份不存在: {backup_id}",
            }
        
        # 读取元数据
        meta_files = list(backup_path.glob(f"{backup_id}_*.meta.json"))
        if not meta_files:
            return {
                "success": False,
                "error": f"备份元数据不存在: {backup_id}",
            }
        
        with open(meta_files[0], "r", encoding="utf-8") as f:
            meta = json.load(f)
        
        original_path = Path(meta["original_path"])
        
        # 恢复文件
        # 数据文件名 = meta 文件名去掉 ".meta.json" 后缀
        # （with_suffix("") 只去掉 ".json"，会留下 ".meta" 指向不存在的文件）
        data_file = meta_files[0].with_name(
            meta_files[0].name[: -len(".meta.json")]
        )
        shutil.copy2(data_file, original_path)
        
        return {
            "success": True,
            "restored_to": str(original_path),
            "backup_id": backup_id,
        }
    
    elif action == "delete":
        if not backup_id:
            return {
                "success": False,
                "error": "缺少 backup_id",
            }
        
        # 删除备份文件
        deleted = []
        for f in backup_path.glob(f"{backup_id}_*"):
            f.unlink()
            deleted.append(str(f))
        
        return {
            "success": True,
            "deleted": deleted,
        }
    
    else:
        return {
            "success": False,
            "error": f"未知操作: {action}",
        }


# ============================================================================
# LSP 执行器（基于 jedi）
# ============================================================================

def execute_lsp_goto_definition(
    code: str,
    line: int,
    character: int,
    file_path: str | None = None,
) -> dict[str, Any]:
    """跳转到定义。
    
    Args:
        code: 源代码
        line: 行号（1-based）
        character: 列号（0-based）
        file_path: 文件路径（可选，用于更好的解析）
    
    Returns:
        {
            "success": bool,
            "definitions": [
                {
                    "name": str,
                    "file_path": str,
                    "line": int,
                    "column": int,
                    "docstring": str | None,
                }
            ]
        }
    """
    try:
        import jedi
    except ImportError:
        return {
            "success": False,
            "error": "jedi 未安装，请运行: pip install jedi",
        }
    
    try:
        script = jedi.Script(code=code, path=file_path)
        defs = script.goto(line=line, column=character)
        
        definitions = []
        for d in defs:
            definitions.append({
                "name": d.name,
                "file_path": str(d.module_path) if d.module_path else None,
                "line": d.line,
                "column": d.column,
                "docstring": d.docstring(),
                "type": d.type,  # "function", "class", "module", "instance"
            })
        
        return {
            "success": True,
            "definitions": definitions,
            "count": len(definitions),
        }
        
    except Exception as e:
        return {
            "success": False,
            "error": str(e),
        }


def execute_lsp_find_references(
    code: str,
    line: int,
    character: int,
    file_path: str | None = None,
) -> dict[str, Any]:
    """查找所有引用。
    
    Args:
        code: 源代码
        line: 行号（1-based）
        character: 列号（0-based）
        file_path: 文件路径（可选）
    
    Returns:
        {
            "success": bool,
            "references": [
                {
                    "name": str,
                    "file_path": str,
                    "line": int,
                    "column": int,
                }
            ]
        }
    """
    try:
        import jedi
    except ImportError:
        return {
            "success": False,
            "error": "jedi 未安装，请运行: pip install jedi",
        }
    
    try:
        script = jedi.Script(code=code, path=file_path)
        refs = script.get_references(line=line, column=character)
        
        references = []
        for r in refs:
            references.append({
                "name": r.name,
                "file_path": str(r.module_path) if r.module_path else None,
                "line": r.line,
                "column": r.column,
            })
        
        return {
            "success": True,
            "references": references,
            "count": len(references),
        }
        
    except Exception as e:
        return {
            "success": False,
            "error": str(e),
        }


def execute_lsp_hover(
    code: str,
    line: int,
    character: int,
    file_path: str | None = None,
) -> dict[str, Any]:
    """获取类型信息和文档。
    
    Args:
        code: 源代码
        line: 行号（1-based）
        character: 列号（0-based）
        file_path: 文件路径（可选）
    
    Returns:
        {
            "success": bool,
            "hover": {
                "name": str,
                "type": str,
                "docstring": str | None,
                "signature": str | None,
            }
        }
    """
    try:
        import jedi
    except ImportError:
        return {
            "success": False,
            "error": "jedi 未安装，请运行: pip install jedi",
        }
    
    try:
        script = jedi.Script(code=code, path=file_path)
        infos = script.infer(line=line, column=character)
        
        if not infos:
            return {
                "success": True,
                "hover": None,
                "message": "无类型信息",
            }
        
        info = infos[0]  # 取第一个结果
        return {
            "success": True,
            "hover": {
                "name": info.name,
                "type": info.type,
                "docstring": info.docstring(),
                "signature": info.get_signatures()[0].to_string() if info.get_signatures() else None,
            },
        }
        
    except Exception as e:
        return {
            "success": False,
            "error": str(e),
        }


def execute_lsp_rename(
    code: str,
    line: int,
    character: int,
    new_name: str,
    file_path: str | None = None,
) -> dict[str, Any]:
    """重命名符号（返回需要修改的位置）。
    
    Args:
        code: 源代码
        line: 行号（1-based）
        character: 列号（0-based）
        new_name: 新名称
        file_path: 文件路径（可选）
    
    Returns:
        {
            "success": bool,
            "renames": [
                {
                    "file_path": str,
                    "line": int,
                    "column": int,
                    "old_name": str,
                    "new_name": str,
                }
            ]
        }
    """
    try:
        import jedi
    except ImportError:
        return {
            "success": False,
            "error": "jedi 未安装，请运行: pip install jedi",
        }

    # 输入验证
    if not code or not code.strip():
        return {
            "success": False,
            "error": "`code` 不能为空",
        }
    if not isinstance(new_name, str) or (
        not new_name.isidentifier() or keyword.iskeyword(new_name)
    ):
        return {
            "success": False,
            "error": f"`new_name` must be a valid Python identifier: {new_name!r}",
        }
    if line < 1:
        return {
            "success": False,
            "error": "`line` 必须为 1 起的正整数（1-based）",
        }
    if character < 0:
        return {
            "success": False,
            "error": "`character` 不能为负数（0-based）",
        }

    try:
        script = jedi.Script(code=code, path=file_path)
        # jedi 的 column 是 1-based，character 是 0-based，需要 +1
        refs = script.get_references(line=line, column=character + 1, include_builtins=False)
        
        renames = []
        for r in refs:
            renames.append({
                "file_path": str(r.module_path) if r.module_path else None,
                "line": r.line,
                "column": r.column,
                "old_name": r.name,
                "new_name": new_name,
            })
        
        return {
            "success": True,
            "renames": renames,
            "count": len(renames),
        }
        
    except Exception as e:
        return {
            "success": False,
            "error": str(e),
        }


# ============================================================================
# Target Locator 执行器（复用 ASTAnalyzer）
# ============================================================================

def execute_target_locator(
    target: str,
    code: str,
    file_path: str | None = None,
) -> dict[str, Any]:
    """定位代码目标（函数、类、方法等）。
    
    Args:
        target: 目标描述，格式：
            - "function:xxx" 或 "def:xxx"  查找函数
            - "class:xxx" 或 "class xxx"   查找类
            - "method:Class.xxx"           查找方法
            - "lines:10-20"                行范围
        code: 源代码
        file_path: 文件路径（可选）
    
    Returns:
        {
            "success": bool,
            "target_type": str,
            "target_name": str,
            "start_line": int,
            "end_line": int,
            "source_code": str,
            "context_above": str,  # 目标之前的代码
            "context_below": str,  # 目标之后的代码
        }
    """
    import ast
    
    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        return {
            "success": False,
            "error": f"语法错误: {e}",
        }
    
    lines = code.split("\n")
    
    # 解析 target 格式
    target_type = None
    target_name = None
    class_name = None
    start_line = None
    end_line = None
    
    if target.startswith(("function:", "def:")):
        target_type = "function"
        target_name = target.split(":", 1)[1].strip()
    elif target.startswith("class:"):
        target_type = "class"
        target_name = target.split(":", 1)[1].strip()
    elif target.startswith("method:"):
        target_type = "method"
        parts = target.split(":", 1)[1].split(".")
        if len(parts) == 2:
            class_name = parts[0].strip()
            target_name = parts[1].strip()
        else:
            return {
                "success": False,
                "error": f"无效的 method 格式: {target}，应为 method:Class.method_name",
            }
    elif target.startswith("lines:"):
        target_type = "lines"
        range_str = target.split(":", 1)[1]
        if "-" in range_str:
            parts = range_str.split("-")
            start_line = int(parts[0].strip())
            end_line = int(parts[1].strip())
        else:
            start_line = end_line = int(range_str.strip())
    else:
        return {
            "success": False,
            "error": f"未知的 target 格式: {target}",
        }
    
    # 查找目标
    found = None
    
    if target_type == "function":
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
                if node.name == target_name:
                    # 检查是否是方法（在类中）
                    if class_name:
                        # 需要检查是否在指定的类中
                        continue
                    found = node
                    break
    
    elif target_type == "class":
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                if node.name == target_name:
                    found = node
                    break
    
    elif target_type == "method":
        for class_node in ast.walk(tree):
            if isinstance(class_node, ast.ClassDef) and class_node.name == class_name:
                for node in class_node.body:
                    if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
                        if node.name == target_name:
                            found = node
                            break
                break
    
    elif target_type == "lines":
        # 直接使用行范围
        source_code = "\n".join(lines[start_line - 1 : end_line])
        context_above = "\n".join(lines[max(0, start_line - 11) : start_line - 1])
        context_below = "\n".join(lines[end_line : end_line + 10])
        
        return {
            "success": True,
            "target_type": "lines",
            "target_name": f"lines_{start_line}_{end_line}",
            "start_line": start_line,
            "end_line": end_line,
            "source_code": source_code,
            "context_above": context_above,
            "context_below": context_below,
        }
    
    if found is None:
        return {
            "success": False,
            "error": f"未找到目标: {target}",
        }
    
    # 提取信息
    found_start = getattr(found, "lineno", 1)
    found_end = getattr(found, "end_lineno", found_start)
    source_code = ast.get_source_segment(code, found) or ""
    
    context_above = "\n".join(lines[max(0, found_start - 11) : found_start - 1])
    context_below = "\n".join(lines[found_end : found_end + 10])
    
    return {
        "success": True,
        "target_type": target_type,
        "target_name": target_name,
        "class_name": class_name,
        "start_line": found_start,
        "end_line": found_end,
        "source_code": source_code,
        "context_above": context_above,
        "context_below": context_below,
        "file_path": file_path,
    }


# ============================================================================
# Pipeline 执行器（分析 + 执行 + 覆盖率）
# ============================================================================


def execute_ast_collector(**kwargs):
    """AST 收集器——解析 Python 源码，提取函数/类/方法。"""
    import ast

    code = kwargs.get("code") or kwargs.get("source_code") or ""
    kwargs.get("file_path") or kwargs.get("path") or ""

    if not code:
        return {"success": False, "error": "缺少 code/source_code"}

    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        return {"success": False, "error": f"语法错误: {e}"}

    functions = []
    classes = []

    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef):
            functions.append({
                "name": node.name,
                "line": node.lineno,
                "end_line": node.end_lineno,
                "params": [arg.arg for arg in node.args.args],
                "return_type": ast.unparse(node.returns) if node.returns else None,
                "decorators": [ast.unparse(d) for d in node.decorator_list],
            })
        elif isinstance(node, ast.ClassDef):
            classes.append({
                "name": node.name,
                "line": node.lineno,
                "methods": [n.name for n in node.body if isinstance(n, ast.FunctionDef)],
            })

    return {
        "success": True,
        "functions": functions,
        "classes": classes,
        "total_functions": len(functions),
        "total_classes": len(classes),
    }


def execute_business_flow_analyzer(**kwargs):
    """业务流分析器——分析函数调用关系和数据流。"""
    code = kwargs.get("code") or kwargs.get("source_code") or ""
    functions = kwargs.get("functions") or []

    if not code and not functions:
        return {"success": False, "error": "缺少 code 或 functions"}

    import ast

    flows = []
    if code:
        try:
            tree = ast.parse(code)
            calls = []
            for node in ast.walk(tree):
                if isinstance(node, ast.Call):
                    if isinstance(node.func, ast.Name):
                        calls.append(node.func.id)
                    elif isinstance(node.func, ast.Attribute):
                        calls.append(ast.unparse(node.func))
            flows.append({"file": kwargs.get("file_path", ""), "calls": calls})
        except SyntaxError:
            pass

    return {
        "success": True,
        "flows": flows,
        "call_count": sum(len(f["calls"]) for f in flows),
    }


def execute_complexity_analyzer(**kwargs):
    """复杂度分析器——计算圈复杂度。"""
    code = kwargs.get("code") or kwargs.get("source_code") or ""
    kwargs.get("file_path") or ""

    if not code:
        return {"success": False, "error": "缺少 code/source_code"}

    import ast

    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        return {"success": False, "error": f"语法错误: {e}"}

    complexities = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            complexity = 1
            # 显式栈遍历：遇到嵌套函数/类定义就停止下潜——
            # 它们的控制流属于内层的复杂度，不计入外层
            stack = list(node.body)
            while stack:
                n = stack.pop()
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    continue
                if isinstance(n, (ast.If, ast.IfExp)):
                    complexity += 1
                    if (
                        isinstance(n, ast.If)
                        and len(n.orelse) == 1
                        and isinstance(n.orelse[0], ast.If)
                    ):
                        # elif 链尾：if + elif 整体算 1 个决策点，
                        # 只下潜 body，不下潜 orelse（避免链尾 If 重复计数）
                        stack.extend(n.body)
                        continue
                elif isinstance(n, ast.For):
                    complexity += 1
                elif isinstance(n, ast.While):
                    complexity += 1
                elif isinstance(n, ast.BoolOp):
                    complexity += len(n.values) - 1
                elif isinstance(n, (ast.ExceptHandler,)):
                    complexity += 1
                elif isinstance(n, ast.Match):
                    # Python 3.10+ match/case：n 个 case 算 n-1 个决策点
                    complexity += max(len(n.cases) - 1, 0)
                stack.extend(ast.iter_child_nodes(n))
            complexities.append({
                "name": node.name,
                "line": node.lineno,
                "complexity": complexity,
            })

    return {
        "success": True,
        "complexities": complexities,
        "max_complexity": max((c["complexity"] for c in complexities), default=0),
    }


def execute_pytest_executor(**kwargs):
    """pytest 执行器——运行生成的测试代码。

    测试代码持久化到项目 tests/ 目录（不是临时文件），
    成为项目测试套件的一部分。
    """
    test_code = kwargs.get("test_code") or kwargs.get("code") or ""
    file_path = kwargs.get("file_path") or ""

    if not test_code:
        return {"success": False, "error": "缺少 test_code"}

    # 从 file_path 推断项目根目录和 src 目录
    src_dir = ""
    source_dir = ""
    project_root = ""
    test_file_path = None
    # 调用方（audit_flow 的 langs.build_layout）已算好落盘位置时优先使用，
    # 与 merge_and_rerun / coverage_repair 保持同一命名来源
    provided_test_path = kwargs.get("test_path") or ""
    if provided_test_path:
        test_file_path = Path(provided_test_path)
        ok, write_err = _safe_write_test_file(test_file_path, test_code)
        if not ok:
            return {"success": False, "error": write_err}
    elif file_path:
        fp = Path(file_path)
        source_dir = str(fp.parent)
        parts = fp.parts
        for i, p in enumerate(parts):
            if p == "src" and i + 1 < len(parts):
                src_dir = str(fp.parents[len(parts) - i - 2])
                break
        # 用统一的推断函数——不依赖 src/ 布局
        project_root = kwargs.get("project_root") or _infer_project_root(file_path)
        # 测试文件写到项目 tests/ 目录（用相对路径生成唯一文件名，避免同名冲突）
        if project_root:
            tests_dir = Path(project_root) / "tests"
            tests_dir.mkdir(exist_ok=True)
            test_file_name = _unique_test_name(file_path, project_root, "_test.py")
            test_file_path = tests_dir / test_file_name
            ok, write_err = _safe_write_test_file(test_file_path, test_code)
            if not ok:
                return {"success": False, "error": write_err}

    if test_file_path is None:
        # 无法推断项目根目录，用临时文件
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".py", delete=False, encoding="utf-8"
        ) as f:
            f.write(test_code)
            tmp_path = f.name
        test_file_path = Path(tmp_path)

    try:
        # 检查 pytest 是否安装
        _check = subprocess.run(
            [sys.executable, "-m", "pytest", "--version"],
            capture_output=True, text=True, timeout=10,
        )
        if _check.returncode != 0:
            return {"success": False, "error": "pytest 未安装，请运行: pip install pytest"}

        env = _sandboxed_env()
        pythonpath_parts = []
        if src_dir:
            pythonpath_parts.append(src_dir)
        if source_dir and source_dir != src_dir:
            pythonpath_parts.append(source_dir)
        # 项目根必须进 PYTHONPATH——`import e2eproj` 找的是包所在目录的父目录。
        # 此前只加 src/ 与文件父目录，无 src 布局的项目（扁平包 e2eproj/）审计时
        # 必然 ModuleNotFoundError（手动重跑正常是因为 pytest 的 rootdir 机制兜底）
        if file_path:
            _root = kwargs.get("project_root") or _infer_project_root(file_path)
            if _root and _root not in pythonpath_parts:
                pythonpath_parts.append(_root)
        # P1#50: 尝试从 pyproject.toml/setup.py 推断包路径
        if not pythonpath_parts and file_path:
            _fp = Path(file_path)
            for _parent in [_fp.parent, *_fp.parents]:
                if (_parent / "pyproject.toml").exists() or (_parent / "setup.py").exists():
                    _src = _parent / "src"
                    if _src.is_dir():
                        pythonpath_parts.append(str(_src))
                    break
        if pythonpath_parts:
            env["PYTHONPATH"] = os.pathsep.join(pythonpath_parts) + os.pathsep + env.get("PYTHONPATH", "")

        result = subprocess.run(
            [sys.executable, "-m", "pytest", str(test_file_path.resolve()), "-v", "--tb=short", "--no-header"],
            capture_output=True,
            text=True,
            timeout=kwargs.get("timeout", 60),
            env=env,
            cwd=str(test_file_path.parent.resolve()),
        )
        # P1#13: 收集阶段 ERROR 提取为 error——优先抓具体异常行，横幅（==== ERRORS ====）没有信息量
        _collect_error = ""
        _all_out = result.stderr + result.stdout
        for _kw in ("ModuleNotFoundError:", "ImportError:", "SyntaxError:"):
            for _err_line in _all_out.split("\n"):
                if _kw in _err_line:
                    _collect_error = _err_line.strip()[:200]
                    break
            if _collect_error:
                break
        if not _collect_error:
            for _err_line in _all_out.split("\n"):
                if "ERROR" in _err_line and "collected" not in _err_line and "deselected" not in _err_line:
                    _collect_error = _err_line.strip()[:200]
                    break
        # 统计：优先解析末尾汇总行（-v 模式下 FAILED 既出现在进度行也出现在汇总，直接 count 会重复计数）
        _passed = 0
        _failed = 0
        _summary = ""
        for _line in reversed(result.stdout.splitlines()):
            if _line.startswith("=") and ("passed" in _line or "failed" in _line or "error" in _line):
                _summary = _line
                break
        if _summary:
            _m = re.search(r"(\d+) passed", _summary)
            _passed = int(_m.group(1)) if _m else 0
            _m = re.search(r"(\d+) failed", _summary)
            _failed = int(_m.group(1)) if _m else 0
        else:
            _passed = result.stdout.count(" PASSED") + result.stdout.count("PASSED ")
            _failed = result.stdout.count(" FAILED")
        return {
            "success": result.returncode == 0,
            "returncode": result.returncode,
            "stdout": result.stdout,
            "stderr": result.stderr,
            "passed": _passed,
            "failed": _failed,
            "errors": result.stdout.count("ERROR"),
            "error": _collect_error,
            "test_file": str(test_file_path),
        }
    except subprocess.TimeoutExpired:
        return {"success": False, "error": "测试执行超时"}


def execute_coverage_analyzer(**kwargs):
    """覆盖率分析器——测量测试覆盖率。

    测试文件持久化到项目 tests/ 目录（与 pytest_executor 一致），
    --cov 测量真实模块的覆盖率。
    """
    test_code = kwargs.get("test_code") or ""
    source_code = kwargs.get("source_code") or kwargs.get("code") or ""
    file_path = kwargs.get("file_path") or ""

    if not test_code or not source_code:
        return {"success": False, "error": "缺少 test_code 或 source_code"}

    src_dir = ""
    module_path = ""
    project_root = ""
    test_file_path = None
    # 调用方提供落盘位置时优先（与 pytest 执行器一致）——
    # 引擎的单对象覆盖率测量传临时文件：产物文件只由收敛步写，
    # 分析仪直接写同名产物会把整个产物截成裸代码（实测事故）
    provided_test_path = kwargs.get("test_path") or ""
    if provided_test_path:
        test_file_path = Path(provided_test_path)
        ok, write_err = _safe_write_test_file(test_file_path, test_code)
        if not ok:
            return {"success": False, "error": write_err}
    elif file_path:
        fp = Path(file_path)
        parts = fp.parts
        for i, p in enumerate(parts):
            if p == "src" and i + 1 < len(parts):
                src_dir = str(fp.parents[len(parts) - i - 2])
                module_path = ".".join(parts[i + 1:])[:-3]
                break
        else:
            src_dir = str(fp.parent)
            module_path = fp.stem
        # 用统一的推断函数
        project_root = kwargs.get("project_root") or _infer_project_root(file_path)

    if not src_dir:
        return {"success": False, "error": "无法推断 src 目录"}

    # 持久化测试文件到项目 tests/ 目录（用相对路径生成唯一文件名）
    if project_root:
        tests_dir = Path(project_root) / "tests"
        tests_dir.mkdir(exist_ok=True)
        test_file_path = tests_dir / _unique_test_name(file_path, project_root, "_test.py")
        ok, write_err = _safe_write_test_file(test_file_path, test_code)
        if not ok:
            return {"success": False, "error": write_err}
    else:
        with tempfile.NamedTemporaryFile(
            mode="w", suffix="_test.py", delete=False, encoding="utf-8"
        ) as f:
            f.write(test_code)
            test_file_path = Path(f.name)

    try:
        # P1#11: 检查 pytest-cov 是否安装
        _check = subprocess.run(
            [sys.executable, "-m", "pytest", "--cov", "--version"],
            capture_output=True, text=True, timeout=10,
        )
        if _check.returncode != 0:
            return {"success": False, "error": "pytest-cov 未安装，覆盖率分析不可用"}

        env = _sandboxed_env()
        env["PYTHONPATH"] = src_dir + os.pathsep + env.get("PYTHONPATH", "")

        result = subprocess.run(
            [sys.executable, "-m", "pytest", str(test_file_path.resolve()),
             "--cov=" + module_path,
             "--cov-report=term-missing", "-v", "--tb=short", "--no-header"],
            capture_output=True,
            text=True,
            timeout=kwargs.get("timeout", 60),
            env=env,
        )

        # 解析覆盖率
        coverage = 0.0
        for line in result.stdout.split("\n"):
            if "TOTAL" in line:
                parts = line.split()
                for p in parts:
                    if p.endswith("%"):
                        try:
                            coverage = float(p[:-1])
                        except ValueError:
                            pass
                break

        return {
            "success": True,
            "coverage": coverage,
            "stdout": result.stdout,
            "stderr": result.stderr,
        }
    except subprocess.TimeoutExpired:
        return {"success": False, "error": "覆盖率测量超时"}
    except Exception as e:
        return {"success": False, "error": str(e)}


# ============================================================================
# 多语言测试执行器
# ============================================================================
#
# 约定：执行器优先使用调用方给的 test_path（audit_flow 的 langs.build_layout 算好），
# 没给时按各语言的常规位置自行落盘。测试代码全部由 _safe_write_test_file 写入。

_MSVC_ENV_CACHE: dict[str, str] | None = None


def _msvc_env() -> dict[str, str] | None:
    """Windows 下 cargo 需要 MSVC 链接器——从 vcvars64.bat 抓环境变量。

    找不到 vcvars64.bat 时返回 None（由调用方决定是否继续）。
    """
    global _MSVC_ENV_CACHE
    if os.name != "nt":
        return None
    if _MSVC_ENV_CACHE is not None:
        return _MSVC_ENV_CACHE
    if shutil.which("cl"):
        _MSVC_ENV_CACHE = {}
        return _MSVC_ENV_CACHE

    candidates = [
        Path(r"C:\Program Files\Microsoft Visual Studio\2022\Community\VC\Auxiliary\Build\vcvars64.bat"),
        Path(r"C:\Program Files\Microsoft Visual Studio\2022\Professional\VC\Auxiliary\Build\vcvars64.bat"),
        Path(r"C:\Program Files\Microsoft Visual Studio\2022\Enterprise\VC\Auxiliary\Build\vcvars64.bat"),
        Path(r"C:\Program Files (x86)\Microsoft Visual Studio\2019\Community\VC\Auxiliary\Build\vcvars64.bat"),
    ]
    vswhere = Path(r"C:\Program Files (x86)\Microsoft Visual Studio\Installer\vswhere.exe")
    if vswhere.exists():
        try:
            import subprocess as _sp
            out = _sp.run(
                [str(vswhere), "-latest", "-products", "*", "-requires",
                 "Microsoft.VisualStudio.Component.VC.Tools.x86.x64",
                 "-property", "installationPath"],
                capture_output=True, text=True, timeout=20,
            ).stdout.strip()
            if out:
                candidates.insert(0, Path(out) / "VC" / "Auxiliary" / "Build" / "vcvars64.bat")
        except Exception:
            pass

    bat = next((p for p in candidates if p.exists()), None)
    if bat is None:
        return None
    try:
        import subprocess as _sp
        # 必须用 shell=True：["cmd","/c", 'call "path"'] 会被 Windows 参数转义成 \"path\"
        res = _sp.run(
            f'call "{bat}" >nul 2>&1 && set',
            shell=True, capture_output=True, text=True, timeout=120,
        )
        env = {}
        for line in res.stdout.splitlines():
            if "=" in line:
                k, v = line.split("=", 1)
                env[k.strip()] = v
        _MSVC_ENV_CACHE = env or None
        return _MSVC_ENV_CACHE
    except Exception:
        return None


def _strip_ansi(text: str) -> str:
    """去掉终端颜色控制码（zig/cargo 在管道里也可能带 ANSI）。"""
    import re as _re
    return _re.sub(r"\x1b\[[0-9;]*m", "", text or "")


def _node_test_counts(stdout: str) -> tuple[int, int]:
    """解析 node:test 汇总（ℹ pass N / ℹ fail N）。"""
    import re as _re

    def _pick(key: str) -> int:
        m = _re.search(rf"^\s*[ℹi]\s*{key}\s+(\d+)", stdout, _re.M)
        return int(m.group(1)) if m else 0

    return _pick("pass"), _pick("fail")


def execute_node_test_executor(**kwargs):
    """Node.js 内置测试执行器——运行 JS/TS 测试（node --test，无需安装 jest）。

    Node 22+ 原生支持 TypeScript 类型擦除，所以 .ts 测试文件可以直接跑。
    """
    import subprocess

    test_code = kwargs.get("test_code") or kwargs.get("code") or ""
    file_path = kwargs.get("file_path") or ""
    language = kwargs.get("language", "javascript")
    if not test_code:
        return {"success": False, "error": "缺少 test_code"}

    test_path = kwargs.get("test_path") or ""
    if test_path:
        test_file_path = Path(test_path)
    else:
        project_root = kwargs.get("project_root") or _infer_project_root(file_path)
        ext = ".test.ts" if language == "typescript" else ".test.js"
        tests_dir = Path(project_root) / "tests" if project_root else Path(tempfile.gettempdir())
        test_file_path = tests_dir / (_unique_test_name(file_path, project_root, ext) if file_path else "test" + ext)

    ok, write_err = _safe_write_test_file(test_file_path, test_code)
    if not ok:
        return {"success": False, "error": write_err}

    try:
        result = subprocess.run(
            ["node", "--test", "--test-reporter=spec", str(test_file_path)],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=kwargs.get("timeout", 120),
            cwd=str(test_file_path.parent),
        )
        stdout = result.stdout or ""
        passed, failed = _node_test_counts(stdout)
        error = ""
        if result.returncode != 0 and passed == 0 and failed == 0:
            error = (result.stderr or stdout).strip().splitlines()[0][:200] if (result.stderr or stdout).strip() else "node --test 执行失败"
        return {
            "success": result.returncode == 0,
            "returncode": result.returncode,
            "passed": passed,
            "failed": failed,
            "error": error,
            "stdout": stdout,
            "stderr": result.stderr or "",
            "test_file": str(test_file_path),
        }
    except subprocess.TimeoutExpired:
        return {"success": False, "error": "node --test 执行超时"}
    except FileNotFoundError:
        return {"success": False, "error": "node 未安装"}
    except Exception as e:
        return {"success": False, "error": str(e)}


# 兼容旧名字：jest_executor 现在走 node:test（环境里没有 jest 依赖）
execute_jest_executor = execute_node_test_executor


def execute_cargo_test_executor(**kwargs):
    """Cargo test 执行器——运行 Rust 集成测试。

    crate_root 由调用方给出（真正的 [package] 目录，不是 workspace 根）。
    Windows 下自动加载 MSVC 环境（cargo 需要链接器）。
    """
    import subprocess

    test_code = kwargs.get("test_code") or kwargs.get("code") or ""
    file_path = kwargs.get("file_path") or ""
    if not test_code:
        return {"success": False, "error": "缺少 test_code"}

    crate_root = Path(kwargs.get("crate_root") or "") if kwargs.get("crate_root") else None
    if crate_root is None or not (crate_root / "Cargo.toml").exists():
        inferred = Path(kwargs.get("project_root") or _infer_project_root(file_path))
        for parent in [inferred, *inferred.parents]:
            toml = parent / "Cargo.toml"
            if toml.exists():
                try:
                    if "[package]" in toml.read_text(encoding="utf-8", errors="ignore"):
                        crate_root = parent
                        break
                except OSError:
                    pass
    if crate_root is None:
        return {"success": False, "error": "未找到含 [package] 的 Cargo.toml，不是 Rust crate"}

    test_path = kwargs.get("test_path") or ""
    test_file_path = Path(test_path) if test_path else (crate_root / "tests" / (
        _unique_test_name(file_path, str(crate_root), "_test.rs") if file_path else "audit_test.rs"
    ))

    ok, write_err = _safe_write_test_file(test_file_path, test_code)
    if not ok:
        return {"success": False, "error": write_err}

    env = os.environ.copy()
    # 追加而非覆盖——保留用户自己的 RUSTFLAGS（target-feature 等）
    env["RUSTFLAGS"] = (env.get("RUSTFLAGS", "") + " -Awarnings").strip()
    msvc = _msvc_env()
    if msvc:
        env.update(msvc)

    try:
        result = subprocess.run(
            ["cargo", "test", "--manifest-path", str(crate_root / "Cargo.toml"),
             "--test", test_file_path.stem, "--", "--test-threads=1"],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=kwargs.get("timeout", 600),
            cwd=str(crate_root),
            env=env,
        )
        combined = (result.stdout or "") + "\n" + (result.stderr or "")
        compile_error = ""
        for line in combined.splitlines():
            s = line.strip()
            if s.startswith("error[") or s.startswith("error: could not compile") or s.startswith("error: expected"):
                compile_error = s[:200]
                break
        passed = _parse_cargo_passed(result.stdout or "")
        failed = 0
        m = __import__("re").search(r"test result: FAILED\.\s*(\d+) passed;\s*(\d+) failed", result.stdout or "")
        if m:
            passed, failed = int(m.group(1)), int(m.group(2))
        return {
            "success": result.returncode == 0,
            "returncode": result.returncode,
            "passed": passed,
            "failed": failed,
            "error": compile_error,
            "stdout": result.stdout or "",
            "stderr": result.stderr or "",
            "test_file": str(test_file_path),
        }
    except subprocess.TimeoutExpired:
        return {"success": False, "error": "cargo test 超时"}
    except FileNotFoundError:
        return {"success": False, "error": "cargo 未安装"}
    except Exception as e:
        return {"success": False, "error": str(e)}


def execute_go_test_executor(**kwargs):
    """Go test 执行器——同包测试（测试文件与被测源码同目录，package 相同）。

    只跑本次生成的测试：名字统一以 TestAudit 开头，用 -run '^TestAudit' 过滤。
    """
    import subprocess

    test_code = kwargs.get("test_code") or kwargs.get("code") or ""
    file_path = kwargs.get("file_path") or ""
    if not test_code:
        return {"success": False, "error": "缺少 test_code"}

    project_root = Path(kwargs["project_root"]) if kwargs.get("project_root") else (
        Path(_infer_project_root(file_path)) if file_path else None)
    if project_root is None or not (project_root / "go.mod").exists():
        return {"success": False, "error": "未找到 go.mod，不是 Go 项目"}

    test_path = kwargs.get("test_path") or ""
    test_file_path = Path(test_path) if test_path else Path(file_path).parent / (
        Path(file_path).stem + "_audit_test.go"
    )
    ok, write_err = _safe_write_test_file(test_file_path, test_code)
    if not ok:
        return {"success": False, "error": write_err}

    package_dir = test_file_path.parent
    try:
        rel = package_dir.relative_to(project_root).as_posix()
    except ValueError:
        rel = "."
    target = "./" + rel if rel != "." else "."

    try:
        result = subprocess.run(
            ["go", "test", "-run", "^TestAudit", "-count=1", "-vet=off", "-v", target],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=kwargs.get("timeout", 300),
            cwd=str(project_root),
        )
        stdout = result.stdout or ""
        passed = stdout.count("--- PASS")
        failed = stdout.count("--- FAIL")
        error = ""
        combined = stdout + "\n" + (result.stderr or "")
        for marker in ("undefined:", "cannot use", "build failed", "no required module provides"):
            if marker in combined:
                for line in combined.splitlines():
                    if marker in line:
                        error = line.strip()[:200]
                        break
                break
        return {
            "success": result.returncode == 0,
            "returncode": result.returncode,
            "passed": passed,
            "failed": failed,
            "error": error,
            "stdout": stdout,
            "stderr": result.stderr or "",
            "test_file": str(test_file_path),
        }
    except subprocess.TimeoutExpired:
        return {"success": False, "error": "go test 超时"}
    except FileNotFoundError:
        return {"success": False, "error": "go 未安装"}
    except Exception as e:
        return {"success": False, "error": str(e)}


def execute_zig_test_executor(**kwargs):
    """zig test 执行器——测试文件必须与被测源码同目录（相对 @import 才在模块内）。

    只跑本次生成的测试：test 名字统一以 "audit:" 开头，用 --test-filter 过滤。
    """
    import subprocess

    test_code = kwargs.get("test_code") or kwargs.get("code") or ""
    file_path = kwargs.get("file_path") or ""
    if not test_code:
        return {"success": False, "error": "缺少 test_code"}

    test_path = kwargs.get("test_path") or ""
    test_file_path = Path(test_path) if test_path else Path(file_path).parent / (
        Path(file_path).stem + "_audit_test.zig"
    )
    ok, write_err = _safe_write_test_file(test_file_path, test_code)
    if not ok:
        return {"success": False, "error": write_err}

    try:
        result = subprocess.run(
            ["zig", "test", str(test_file_path), "--test-filter", "audit:"],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=kwargs.get("timeout", 300),
            cwd=str(test_file_path.parent),
        )
        stdout = _strip_ansi(result.stdout)
        stderr = _strip_ansi(result.stderr)
        # zig 把测试输出打到 stderr——统计要合起来看
        combined_out = stdout + "\n" + stderr
        passed = 0
        failed = 0
        for line in combined_out.splitlines():
            s = line.strip()
            if s.startswith("All ") and "tests passed" in s:
                digits = "".join(ch if ch.isdigit() else " " for ch in s.split("tests")[0]).split()
                passed = int(digits[0]) if digits else 0
            elif "passed;" in s and "failed" in s:
                parts = s.replace(";", "").split()
                nums = [p for p in parts if p.isdigit()]
                if len(nums) >= 2:
                    passed, failed = int(nums[0]), int(nums[1])
        error = ""
        if result.returncode != 0 and not failed:
            for line in (stderr + "\n" + stdout).splitlines():
                if "error:" in line:
                    error = line.strip()[:200]
                    break
        return {
            "success": result.returncode == 0,
            "returncode": result.returncode,
            "passed": passed,
            "failed": failed,
            "error": error,
            "stdout": stdout,
            "stderr": stderr,
            "test_file": str(test_file_path),
        }
    except subprocess.TimeoutExpired:
        return {"success": False, "error": "zig test 超时"}
    except FileNotFoundError:
        return {"success": False, "error": "zig 未安装"}
    except Exception as e:
        return {"success": False, "error": str(e)}


def _find_junit_jar() -> str:
    """找 junit-platform-console-standalone jar。

    查找顺序：TRINITYCODE_JUNIT_JAR 环境变量 → ~/.trinitycode/lib/ → 项目 libs/。
    找不到返回 ""（调用方给出明确的下载指引）。
    """
    env_jar = os.environ.get("TRINITYCODE_JUNIT_JAR", "")
    if env_jar and Path(env_jar).exists():
        return env_jar
    candidates: list[Path] = [
        Path.home() / ".trinitycode" / "lib",
        Path.home() / ".trinitycode" / "junit",
    ]
    project_root = os.environ.get("TRINITYCODE_PROJECT_LIBS", "")
    if project_root:
        candidates.append(Path(project_root))
    for d in candidates:
        if not d.is_dir():
            continue
        jars = sorted(d.glob("junit-platform-console-standalone*.jar"))
        if jars:
            return str(jars[-1])
    return ""


def _java_fqcn(test_code: str, class_name: str) -> str:
    """从测试代码的 package 声明拼全限定类名（console launcher 用 --select-class 精确跑）。"""
    import re as _re

    m = _re.search(r"^\s*package\s+([\w.]+)\s*;", test_code, _re.M)
    return f"{m.group(1)}.{class_name}" if m else class_name


def _parse_junit_counts(text: str) -> tuple[int, int]:
    """解析 junit console launcher 汇总（「N tests successful / N tests failed」）。"""
    import re as _re

    passed_m = _re.search(r"(\d+)\s+tests?\s+successful", text)
    failed_m = _re.search(r"(\d+)\s+tests?\s+failed", text)
    passed = int(passed_m.group(1)) if passed_m else 0
    failed = int(failed_m.group(1)) if failed_m else 0
    return passed, failed


def execute_junit_executor(**kwargs):
    """JUnit 5 执行器——javac 编译 + junit-platform-console-standalone 运行。

    测试文件与被测源码同目录（同 package，package-private 成员才能访问），
    编译用 -sourcepath 把被测源码一起编进来。
    JUnit jar 位置见 _find_junit_jar()，缺 jar 时返回明确的下载指引。
    """
    import subprocess

    test_code = kwargs.get("test_code") or kwargs.get("code") or ""
    file_path = kwargs.get("file_path") or ""
    if not test_code:
        return {"success": False, "error": "缺少 test_code"}

    junit_jar = _find_junit_jar()
    if not junit_jar:
        return {
            "success": False,
            "error": (
                "未找到 junit-platform-console-standalone jar——下载后放到 ~/.trinitycode/lib/，"
                "或设置环境变量 TRINITYCODE_JUNIT_JAR 指向 jar 路径（"
                "https://repo1.maven.org/maven2/org/junit/platform/junit-platform-console-standalone/）"
            ),
        }

    test_path = kwargs.get("test_path") or ""
    test_file_path = Path(test_path) if test_path else Path(file_path).parent / (
        Path(file_path).stem + "AuditTest.java"
    )
    ok, write_err = _safe_write_test_file(test_file_path, test_code)
    if not ok:
        return {"success": False, "error": write_err}

    classes_dir = test_file_path.parent / ".audit_classes"
    project_root = kwargs.get("project_root") or _infer_project_root(file_path)
    try:
        # 被测源码与测试文件一起编译（sourcepath 在部分场景下不生效，显式传入最稳）
        compile_result = subprocess.run(
            ["javac", "-encoding", "UTF-8", "-cp", junit_jar, "-d", str(classes_dir),
             str(file_path), str(test_file_path)],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=kwargs.get("timeout", 120),
            cwd=str(project_root) if project_root else str(test_file_path.parent),
        )
        if compile_result.returncode != 0:
            stderr = _strip_ansi(compile_result.stderr or "")
            shutil.rmtree(classes_dir, ignore_errors=True)
            return {
                "success": False, "passed": 0, "failed": 0,
                "error": "编译失败: " + stderr.strip().splitlines()[0][:200] if stderr.strip() else "编译失败",
                "stdout": compile_result.stdout or "", "stderr": stderr,
                "test_file": str(test_file_path),
            }

        run_result = subprocess.run(
            ["java", "-jar", junit_jar, "execute", "-cp", str(classes_dir),
             "--select-class", _java_fqcn(test_code, test_file_path.stem),
             "--disable-ansi-colors"],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=kwargs.get("timeout", 120),
            cwd=str(project_root) if project_root else str(test_file_path.parent),
        )
        stdout = _strip_ansi(run_result.stdout or "")
        stderr = _strip_ansi(run_result.stderr or "")
        passed, failed = _parse_junit_counts(stdout + "\n" + stderr)
        error = ""
        if run_result.returncode != 0 and not failed:
            # 无失败计数却退出码非 0：编译产物缺测试或运行崩溃
            err_line = next(
                (l.strip() for l in (stderr + "\n" + stdout).splitlines() if "error" in l.lower() or "Exception" in l),
                "",
            )
            error = err_line[:200] or f"JUnit 退出码 {run_result.returncode}"
        return {
            "success": run_result.returncode == 0,
            "returncode": run_result.returncode,
            "passed": passed,
            "failed": failed,
            "error": error,
            "stdout": stdout,
            "stderr": stderr,
            "test_file": str(test_file_path),
        }
    except subprocess.TimeoutExpired:
        shutil.rmtree(classes_dir, ignore_errors=True)
        return {"success": False, "error": "JUnit 执行超时"}
    except FileNotFoundError:
        shutil.rmtree(classes_dir, ignore_errors=True)
        return {"success": False, "error": "javac/java 未安装"}
    except Exception as e:
        shutil.rmtree(classes_dir, ignore_errors=True)
        return {"success": False, "error": str(e)}
    finally:
        # 编译产物目录不留宿主项目里
        shutil.rmtree(classes_dir, ignore_errors=True)


# ============================================================================
# 安全写入测试文件——磁盘满/权限拒绝时不崩溃
# ============================================================================

def _safe_write_test_file(path: Path, content: str) -> tuple[bool, str]:
    """安全写入测试文件——磁盘满/权限拒绝时返回错误而非崩溃。"""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return True, ""
    except OSError as e:
        return False, f"写入测试文件失败: {e}"


def _parse_cargo_passed(stdout: str) -> int:
    """解析 cargo test 输出中的 passed 数。

    cargo test 输出格式：test result: ok. X passed; Y failed
    旧逻辑 count("test result: ok") and count(".") or 0 是 bool and int or 0，
    count(".") 为 0 时 passed=0 即使测试通过。
    """
    m = re.search(r"test result: ok\.\s*(\d+)\s+passed", stdout)
    if m:
        return int(m.group(1))
    # 回退：数 . 开头的行（cargo test 每个通过的测试一行 .）
    return stdout.count("\n.") + (1 if stdout.startswith(".") else 0)


def _infer_project_root(file_path: str) -> str:
    """从文件路径推断项目根目录——不依赖 src/ 布局。

    策略（按优先级）：
    1. 向上找 src/ 目录——src/ 的父目录就是项目根
    2. 向上找项目标记文件（pyproject.toml/Cargo.toml/package.json/go.mod/pom.xml）
    3. 回退到文件所在目录
    """
    if not file_path:
        return ""
    fp = Path(file_path)
    parts = fp.parts
    # 策略 1：找 src/ 目录
    for i, p in enumerate(parts):
        if p == "src" and i + 1 < len(parts):
            root = str(fp.parents[len(parts) - i - 1]) if len(parts) - i - 1 >= 0 else ""
            if root:
                return root
    # 策略 2：找项目标记文件（build.zig——Zig 项目根标记；zig-out/
    # 是构建产物目录不算）
    _MARKERS = {
        "pyproject.toml", "setup.py", "Cargo.toml", "package.json",
        "go.mod", "pom.xml", "build.gradle", "build.gradle.kts",
        "build.zig",
    }
    for parent in [fp.parent, *fp.parents]:
        for marker in _MARKERS:
            if (parent / marker).exists():
                return str(parent)
    # 策略 3：回退到文件所在目录
    return str(fp.parent)


# ============================================================================
# 执行器注册表
# ============================================================================

LOCAL_EXECUTORS = {
    "file_reader": execute_file_reader,
    "file_writer": execute_file_writer,
    "backup_manager": execute_backup_manager,
    "lsp_goto_definition": execute_lsp_goto_definition,
    "lsp_find_references": execute_lsp_find_references,
    "lsp_hover": execute_lsp_hover,
    "lsp_rename": execute_lsp_rename,
    "target_locator": execute_target_locator,
    "ast_collector": execute_ast_collector,
    "business_flow_analyzer": execute_business_flow_analyzer,
    "complexity_analyzer": execute_complexity_analyzer,
    "pytest_executor": execute_pytest_executor,
    "coverage_analyzer": execute_coverage_analyzer,
    "jest_executor": execute_jest_executor,
    "node_test_executor": execute_node_test_executor,
    "cargo_test_executor": execute_cargo_test_executor,
    "go_test_executor": execute_go_test_executor,
    "junit_executor": execute_junit_executor,
    "zig_test_executor": execute_zig_test_executor,
}


def get_executor(name: str):
    """获取执行器函数。"""
    return LOCAL_EXECUTORS.get(name)
