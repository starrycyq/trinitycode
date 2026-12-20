# TrinityCode 文档索引

本文档帮助我快速定位所需的文档和对应代码模块。

## 文档清单与模块对应关系

| 文档 | 内容 | 对应代码模块 |
|------|------|-------------|
| [README.md](../README.md) | 项目概览、快速开始 | `cli.py`（入口）、`tui/app.py`（TUI 入口） |
| [ARCHITECTURE.md](ARCHITECTURE.md) | 架构设计：审计驱动、映射表引擎（策略×语言）、双前端、多语言 | `core/trinity/audit_flow/`、`core/trinity/audit_runner.py`、`store.py`、`workflow.py`、`test_dispatcher.py` |
| [development.md](development.md) | 开发指南：环境搭建、添加语言、修改 prompt、扩展执行器 | 全部 `src/trinitycode/` 模块 |
| [INDEX.md](INDEX.md) | 本文档——索引 | — |
| [../CHANGELOG.md](../CHANGELOG.md) | 版本历史 | `pyproject.toml`（version 字段） |

## 核心模块与文档对应

| 模块 | 文件 | 职责 | 相关文档 |
|------|------|------|----------|
| 共享审计层 | `core/trinity/audit_runner.py` | `scan_project` + `run_audit` + `build_summary` | ARCHITECTURE、development |
| 映射表引擎 | `core/trinity/audit_flow/` | `spec.py`（策略映射）+ `langs.py`（语言映射）+ `units/`（基础单元）+ `engine.py`（编排器）+ `dispatch.py`（调度）+ `flows.py`（兼容出口） | ARCHITECTURE、development（新增策略/语言） |
| 工程存储 | `core/trinity/store.py` | sqlite schema、模板/预设/节点读取（CLI inspect/nodes/preset） | ARCHITECTURE |
| 工作流 | `core/trinity/workflow.py` | 节点/预设 LLM 工作流执行、ValidatorRepairer（CLI node/preset） | — |
| 扫描分发器 | `core/trinity/test_dispatcher.py` | tree-sitter 多语言 AST 提取（含 Zig）、classify、trim_context | ARCHITECTURE、development（添加新语言） |
| 执行器 | `core/trinity/local_executors.py` | pytest/node:test/cargo/go/junit/zig test 执行与覆盖率 | development（扩展执行器） |
| CLI 前端 | `cli.py` | `check`/`generate`/`test`/`commands`/`help` | README |
| TUI 前端 | `tui/app.py` | 翻页式引导 7 页 | README |
| LLM 适配器 | `infrastructure/llm/adapters.py` | 统一适配层，不内置供应商 | ARCHITECTURE |
| 配置层 | `config/` | Settings 加载、预置、智能检测 | development |

## 按场景查找

### 快速上手

1. 阅读 [README.md](../README.md) 了解项目概览
2. 运行 `trinitycode check <project> --api-key <key> --api-url <url> --model <model>` 跑第一次审计
3. 或运行 `trinitycode` 启动 TUI 翻页式引导

### 审计代码（找 bug + 写测试 + 修 bug）

1. 阅读 [README.md](../README.md) 的 CLI 部分
2. 运行 `trinitycode check <project> --depth full`
3. 查看 `tests/` 目录生成的测试套件和审计报告

### 了解系统架构

1. 阅读 [ARCHITECTURE.md](ARCHITECTURE.md)
2. 重点看审计驱动流程（LLM 找 bug → 写暴露 bug 的测试 → 修 bug）
3. 看双前端（CLI + TUI）如何共享 `audit_runner`

### 参与开发

1. 阅读 [development.md](development.md) 搭建环境
2. 阅读 [ARCHITECTURE.md](ARCHITECTURE.md) 理解设计
3. 按 development.md 中的"添加新语言""修改 prompt""扩展执行器"章节操作

## 文档阅读顺序

1. [README.md](../README.md) — 项目概览
2. [ARCHITECTURE.md](ARCHITECTURE.md) — 架构设计
3. [development.md](development.md) — 开发指南

> AI生成
