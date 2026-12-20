# TrinityCode 开发指南

本文档面向开发者，描述如何搭建环境、理解模块结构，并扩展功能（添加新语言、修改 prompt、扩展执行器）。

## 目录

- [1. 开发环境搭建](#1-开发环境搭建)
- [2. 项目结构](#2-项目结构)
- [3. 核心模块说明](#3-核心模块说明)
- [4. 开发工作流](#4-开发工作流)
- [5. 代码规范](#5-代码规范)
- [6. 如何添加新语言](#6-如何添加新语言)
- [7. 如何修改 prompt](#7-如何修改-prompt)
- [8. 如何扩展执行器](#8-如何扩展执行器)
- [9. 版本号](#9-版本号)

---

## 1. 开发环境搭建

### 1.1 系统要求

- Python 3.10+
- Git
- 支持 Linux / macOS / Windows

### 1.2 安装依赖

```bash
git clone <repo-url>
cd trinitycode
python -m venv venv
source venv/bin/activate        # Linux / macOS
# venv\Scripts\activate         # Windows PowerShell
pip install -e ".[dev]"
```

核心依赖：`click`、`rich`、`textual`、`pyyaml`、`httpx`、`pytest`、`pydantic`、`pydantic-settings`、`psutil`、`aiosqlite`、`python-dotenv`、`tree-sitter`、`tree-sitter-language-pack`。

### 1.3 运行测试

```bash
pytest tests/
```

### 1.4 配置 API Key

不内置任何供应商——用户自行配置 `api_url` + `api_key` + `model`，支持任何 OpenAI 兼容接口。优先级：CLI 参数 > 环境变量 > `.trinitycode/config.json`。

```bash
trinitycode check <project> --api-key <key> --api-url <url> --model <model>
```

---

## 2. 项目结构

```
trinitycode/
├── src/trinitycode/
│   ├── core/trinity/
│   │   ├── audit_flow/           # 映射表引擎（审计驱动核心）
│   │   │   ├── spec.py          #   策略映射表：6 个策略的差异数据（无逻辑）
│   │   │   ├── langs.py         #   语言映射表：7 种语言的模板/导入行/执行器（无逻辑）
│   │   │   ├── units/           #   基础单元：info/rules/llm/execute/prompts
│   │   │   ├── engine.py        #   唯一编排器 run_strategy()
│   │   │   ├── dispatch.py      #   调度层：策略选择/分块/风险预过滤
│   │   │   └── flows.py         #   兼容出口 run_unit_flow 等
│   │   ├── store.py              # 工程存储：DB schema、模板/预设/节点读取
│   │   ├── workflow.py           # 节点/预设 LLM 工作流执行（CLI node/preset 用）
│   │   ├── test_dispatcher.py    # 扫描 + 分类 + 上下文裁剪（tree-sitter 多语言 + zig）
│   │   ├── local_executors.py    # 执行器（pytest/node:test/cargo/go/junit/zig test）
│   │   └── audit_runner.py       # 共享层（scan_project + run_audit + build_summary）
│   ├── cli.py                    # CLI 命令（check/generate/test/commands/help）
│   ├── tui/
│   │   └── app.py               # TUI 翻页式引导 7 页
│   ├── config/                   # 配置
│   ├── infrastructure/           # LLM 适配器 + 分析器
│   └── utils/                    # 工具函数
├── tests/                        # 持久化测试套件
├── docs/                         # 文档
│   ├── ARCHITECTURE.md
│   ├── development.md            # 本文档
│   └── INDEX.md                  # 文档索引
└── .trinitycode/
    └── config.json               # api_url + api_key + model（用户自行配置）
```

### 分层职责

| 层 | 目录 | 职责 |
|------|------|------|
| 配置层 | `src/trinitycode/config/` | Settings 加载、预置、智能检测 |
| 核心层 | `src/trinitycode/core/trinity/` | 审计驱动引擎、扫描分发器、执行器、共享审计层 |
| 基础设施层 | `src/trinitycode/infrastructure/` | LLM 适配器、代码分析器 |
| 工具层 | `src/trinitycode/utils/` | 报告生成、响应清洗 |

---

## 3. 核心模块说明

### 3.1 `core/trinity/audit_runner.py` — 共享审计层

CLI 和 TUI 共用的后端，不重复逻辑。三个核心函数：

- `scan_project(project_path)` — 扫描项目，生成静态概况
- `run_audit(project_path, api_key, api_url, model, depth, ...)` — 并发审计主流程
- `build_summary(results)` — 汇总

支持的语言后缀：`.py` `.js` `.ts` `.rs` `.go` `.java` `.zig`。

### 3.2 `core/trinity/audit_flow/` — 映射表引擎

审计驱动的核心架构：六个审计策略（unit/module/class/mock/async/circular）× 七种语言共用一份编排代码。

```
spec.py（策略映射）+ langs.py（语言映射）→ units/（基础单元）→ engine.run_strategy()（编排）
                                                            ↑ dispatch.audit_one()（调度）
```

- `spec.py` — `StrategySpec` 定义全部场景差异，`ALL_SPECS` 注册 6 个策略
- `langs.py` — `LangProfile` 定义全部语言差异（模板/导入行/落盘位置/执行器），`LANG_PROFILES` 注册 7 种语言
- `units/info.py` — 源码解析、上下文提取、嵌套检测、模块路径
- `units/rules.py` — 验证器（Python AST 级 / 其他语言结构级）、失败分类、抢救、剔除
- `units/llm.py` — 生成+验证重试、执行失败分类反馈
- `units/execute.py` — 按语言执行、合并去重写入+重跑、覆盖率补测（仅 Python）
- `units/prompts.py` — 通用骨架 + 策略片段 + 语言模板注入
- `engine.py` — 编排器 `run_strategy(info, llm_adapter, spec)`
- `dispatch.py` — 调度层 `audit_one(info, llm_adapter, max_tokens)`：策略选择/分块/风险预过滤
- `flows.py` — 兼容出口 `run_unit_flow` 等六个函数

### 3.2b `core/trinity/store.py` + `workflow.py` — 工程存储与工作流

原 engine_v2 的工程能力拆出：

- `store.py` `ProjectStore` — sqlite schema、templates/steps/presets/atoms 读取
- `workflow.py` `TrinityEngine(ProjectStore)` — 节点/预设 LLM 工作流执行、`ValidatorRepairer`

审计路径不引用这两个模块；它们服务于 CLI 的 inspect / nodes / node / preset 命令。

### 3.3 `core/trinity/test_dispatcher.py` — 扫描分发器

- `scan_file(path)` — 用 tree-sitter 提取函数/类/导入/复杂度
- `classify(info)` — 分类策略：`unit`/`module`/`class`/`mock`/`async`/`circular`
- `trim_context` — 裁剪"够用"的上下文
- `detect_circular_imports` — 循环导入检测

### 3.4 `core/trinity/local_executors.py` — 执行器

`LOCAL_EXECUTORS` 字典注册所有执行器，通过 `get_executor(name)` 获取。

| 名称 | 语言 | 测试命令 |
|------|------|----------|
| `pytest_executor` | Python | `pytest` |
| `node_test_executor`（`jest_executor` 别名） | JS/TS | `node --test`（Node 22+ 原生跑 TS） |
| `cargo_test_executor` | Rust | `cargo test`（Windows 自动加载 MSVC 环境） |
| `go_test_executor` | Go | `go test -run ^TestAudit`（同包） |
| `junit_executor` | Java | `javac` + `java` |
| `zig_test_executor` | Zig | `zig test --test-filter "audit:"`（同目录） |

### 3.5 CLI 命令（`cli.py`）

| 命令 | 说明 |
|------|------|
| `check <project>` | 审计代码：找 bug + 写暴露 bug 的测试 + 修 bug |
| `generate <source>` | 生成测试（传统模式） |
| `test <project>` | 跑已有测试套件 |
| `commands` | 列出所有可用命令 |
| `help <command>` | 查看某命令用法 |

### 3.6 TUI（`tui/app.py`）

翻页式引导 7 页：API Key 配置 → 项目路径 → 检查深度 → 审计进度 → 结果展示 → bug 决策 → 完成。

---

## 4. 开发工作流

### 4.1 标准开发循环

```
修改代码
   │
   ▼
运行测试           pytest tests/
   │
   ▼
运行审计           trinitycode check <project> --api-key <key> --api-url <url> --model <model>
```

### 4.2 运行测试

```bash
pytest tests/                    # 全部测试
pytest -v tests/               # 详细输出
pytest --cov=trinitycode --cov-report=html tests/  # 覆盖率
```

`pyproject.toml` 已配置 `asyncio_mode = "auto"`，异步测试无需额外标记。

### 4.3 运行审计

```bash
trinitycode check <project> --api-key <key> --api-url <url> --model <model>
trinitycode check <project> --no-fix                    # 只查不修
trinitycode check <project> --json                    # 输出 JSON
trinitycode                                        # TUI 方式
```

---

## 5. 代码规范

### 5.1 工具配置（`pyproject.toml`）

| 工具 | 配置 |
|------|------|
| ruff | `line-length = 100`，`target-version = "py310"` |
| mypy | `python_version = "3.10"`，`warn_return_any = true` |
| pytest | `testpaths = ["tests"]`，`asyncio_mode = "auto"` |

### 5.2 常用命令

```bash
ruff check src/ tests/          # 检查
ruff check --fix src/ tests/    # 自动修复
mypy src/trinitycode/           # 类型检查
```

### 5.3 类型注解

所有公共 API 必须有类型注解，使用 Python 3.10+ 语法：

```python
def execute_node(self, node_id: str, variables: dict[str, Any]) -> ExecutionResult:
    ...
```

---

## 6. 如何添加新语言

添加新语言需要修改三个地方，确保扫描、AST 提取、测试执行三环都通。

### 6.1 在 `audit_runner.py` 中添加文件后缀

```python
# audit_runner.py — run_audit 内的文件后缀过滤
if p.suffix not in (".py", ".js", ".ts", ".rs", ".go", ".java", ".myext"):
    continue
```

### 6.2 在 `test_dispatcher.py` 中注册 tree-sitter 语言

**① `_TS_LANG_MAP` 添加语言名映射：**

```python
_TS_LANG_MAP = {
    "python": "python",
    # ...
    "myext": "myext",          # 新增
}
```

**② `_TS_FUNCTION_NODES` 添加函数节点类型：**

```python
_TS_FUNCTION_NODES = {
    "python": {"function_definition"},
    # ...
    "myext": {"function_item"},  # 新增
}
```

**③ `_TS_CLASS_NODES` 添加类节点类型：**

```python
_TS_CLASS_NODES = {
    "python": {"class_definition"},
    # ...
    "myext": {"struct_item"},   # 新增
}
```

### 6.3 在 `langs.py` 中添加语言映射

在 `LANG_PROFILES` 加一条 `LangProfile` 数据（模板/导入行/测试文件后缀/执行器注册名），
必要时在 `build_layout` 加一个分支算出测试文件落盘位置。

### 6.4 在 `local_executors.py` 中添加测试执行器

为新语言实现测试执行函数并注册（见第 8 节）。

### 6.5 验证

```bash
# 确认 tree-sitter 能解析新语言
python -c "from tree_sitter_language_pack import get_parser; p = get_parser('myext'); print(p)"

# 跑审计验证全流程
trinitycode check <test_project> --api-key <key> --api-url <url> --model <model>
```

---

## 7. 如何修改 prompt / 新增策略

### 7.1 六个策略（audit_flow）

prompt 由 `units/prompts.py` 的通用骨架 + `spec.py` 的策略数据 + `langs.py` 的语言模板组装。

| 要改什么 | 改哪里 |
|----------|--------|
| 某策略的概念段/审计重点/关键原则/生成要求 | `spec.py` 对应 `StrategySpec` 的字段文本 |
| 模板示例 | `spec.py` 里 `_fn_template` / `_class_template` 等函数 |
| 通用骨架（小节顺序/标题） | `units/prompts.py` 的 `build_prompt` |
| 验证器/失败分类/剔除规则 | `units/rules.py` |
| 生成重试/反馈轮 prompt 尾巴 | `units/llm.py` 的 `RETRY_TAIL` / `FEEDBACK_TAIL` |

### 7.2 新增审计策略

在 `spec.py` 定义一个 `StrategySpec` 并加入 `ALL_SPECS`，在 `flows.py` 加一个兼容出口函数即可——编排流程不写一行新代码。

---

## 8. 如何扩展执行器

### 8.1 添加新测试执行器

在 `local_executors.py` 中实现执行函数：

```python
def execute_myexecutor_executor(**kwargs):
    """新执行器——运行 xxx 测试。"""
    test_code = kwargs.get("test_code") or ""
    file_path = kwargs.get("file_path") or ""

    if not test_code:
        return {"success": False, "error": "缺少 test_code"}

    project_root = _infer_project_root(file_path)
    # ... 实现测试执行逻辑
    return {"success": True, "passed": N, "failed": M}
```

### 8.2 注册到 LOCAL_EXECUTORS

```python
LOCAL_EXECUTORS = {
    # ... 已有执行器
    "myexecutor_executor": execute_myexecutor_executor,   # 新增
}
```

### 8.3 在 langs.py 中接入

`LANG_PROFILES` 里新语言的 `executor` 字段指向注册名，`build_layout` 算出落盘位置。

### 8.4 辅助函数

- `_infer_project_root(file_path)` — 统一推断项目根目录
- `_unique_test_name(file_path, project_root, suffix)` — 生成唯一测试文件名
- `_safe_write_test_file(path, content)` — 安全写入测试文件
- `_parse_cargo_passed(stdout)` — 解析 cargo test passed 数

---

## 9. 版本号

- 当前版本：`3.2.0`
- 定义位置：`pyproject.toml` 中的 `version = "3.2.0"`
- Python 最低版本：`3.10`（`requires-python = ">=3.10"`）

发布新版本时同步更新 `pyproject.toml`，并更新 `CHANGELOG.md`。

---

## 附录：相关文档

- [README.md](../README.md) — 项目总览
- [docs/ARCHITECTURE.md](ARCHITECTURE.md) — 审计驱动架构设计
- [CHANGELOG.md](../CHANGELOG.md) — 变更日志

> AI生成
