# TrinityCode

审计驱动的自动化测试生成工具。

LLM 读源码找 bug，写暴露 bug 的测试（按业务逻辑写断言，不是抄代码行为），测试失败 = 发现 bug，修代码后测试通过。

## 快速开始

```bash
# 安装
pip install -e .

# CLI 审计（Agent 用）
trinitycode check <project_path> --api-key <key> --api-url <url> --model <model>

# TUI 引导（人类用）
trinitycode
```

不内置任何供应商——用户自行配置 `api_url` + `api_key` + `model`，支持任何 OpenAI 兼容接口。

## 审计流程

1. 扫描项目——tree-sitter AST 提取函数/类/复杂度（Python/JS/TS/Rust/Go/Java/Zig）
2. 分类——按复杂度/异步/外部依赖/循环导入分策略，大文件分块，LOW 风险函数预过滤
3. 裁剪上下文——只给 LLM 需要的信息（函数源码、依赖签名、全局状态、嵌套检测）
4. LLM 生成测试——按业务逻辑写断言；发现缺陷时断言"正确行为"，测试失败即发现
5. 验证器检查——Python 走 AST 级语法/空壳/弱断言/幻觉导入/patch 目标，其他语言走结构级校验
6. 执行测试并分类失败——Python 按 traceback 帧判定：源码内异常=健壮性发现（保留），测试自身错误=测试 bug（回馈修正）；其他语言按编译/断言标记分派，编译错误原文回传定位
7. strip 兜底——反馈轮修不净的坏测试函数按名剔除，交付文件只留真发现
8. 合并去重——各对象测试的 import/package/const 头部声明按语言去重后合并重跑统计
9. 覆盖率补测——按未覆盖行追加测试；套件基线视作「已审」，audit 聚焦未覆盖文件（scoped delta——被审文件的产物+相关套件，快一个数量级）
10. 持久化——测试文件写入项目 tests/ 目录（Go/Zig 与源码同目录），成为测试套件的一部分

## 内部架构（映射表引擎）

六个审计策略（unit / module / class / mock / async / circular）× 七种语言共用**一份编排代码**，
策略差异全部收在 `audit_flow/spec.py`，语言差异全部收在 `audit_flow/langs.py`——
新增策略或新语言都是加一行数据，不改编排代码。

```
audit_flow/
├── spec.py        # 策略映射表（6 个策略的差异数据，无逻辑）
├── langs.py       # 语言映射表（7 种语言的模板/导入行/执行器，无逻辑）
├── units/         # 基础单元：信息 / 规则 / LLM 调用 / 执行 / 提示词
├── engine.py      # 唯一编排器 run_strategy()
├── dispatch.py    # 调度层：策略选择 / 分块 / 风险预过滤
└── flows.py       # 兼容出口
```

详见 [架构设计](docs/ARCHITECTURE.md)。

## CLI 命令

| 命令 | 说明 |
|------|------|
| `check <project>` | 审计代码：LLM 找 bug + 写暴露 bug 的测试，落盘审计报告（agent 修复清单） |
| `audit <project>` | 范围化审计：--diff 快审 / 单函数 / --chain 链路 / 文件 / 模块 / 增量推进（账本驱动，默认跳过套件已覆盖文件） |
| `structure <project>` | 静态结构报告：上帝文件/复杂度热点（纯 AST，零 LLM，秒级） |
| `verify <project>` | 修复验证闭环：重跑审计产物测试，红/绿分账确认修复 |
| `status <project>` | 审计进度总览：套件基线（视作已审）+ 账本状态 + 下一步建议 |
| `report <project>` | 从 checkpoint 生成审计报告（agent 修复清单） |
| `run <test_file>` | 跑单个测试文件（pytest） |
| `init [project]` / `config` / `detect` / `presets` | 配置向导与环境检测（init 可带项目路径——初始化后看套件基线） |
| `help <command>` | 命令帮助 |

`check` 选项：

| 选项 | 说明 |
|------|------|
| `--depth quick\|full` | 检查深度（quick 取前 10 个文件） |
| `--timeout SECONDS` | 单文件审计超时（默认 300s） |
| `--max-tokens N` | LLM 最大 token 数（推理模型建议 16000+） |
| `--no-thinking` | 关思考模式（推理模型思考吃 token——qwen3 系百炼用） |
| `--api-key KEY` | API Key |
| `--api-url URL` | 接口地址（OpenAI 兼容格式） |
| `--model NAME` | 模型名 |
| `--json` | 输出 JSON（agent 用） |

## 多语言支持

| 语言 | 测试框架 | 执行器 | 实测状态 |
|------|----------|--------|----------|
| Python | pytest | pytest_executor | 全策略实测通过 |
| JavaScript/TypeScript | node:test | node_test_executor | 39 通过 / 19 发现（format.ts） |
| Rust | cargo test | cargo_test_executor | 8 通过 / 2 发现（utils.rs） |
| Go | go test（同包） | go_test_executor | 25 通过 / 23 发现（manager.go） |
| Zig | zig test | zig_test_executor | 链路打通（真实项目产物落盘；重依赖模块编译降级如实透出） |
| Java | JUnit | junit_executor | 真实 subprocess 验证通过（javac + junit console） |

## 关键特性

- **审计驱动**：LLM 按业务逻辑写断言，不是顺着代码抄行为
- **映射表架构**：六个策略 × 七种语言共用一份编排代码，策略与语言差异都是数据
- **失败分类**：断言失败（发现）保留，测试自身错误回修；机械兜底剔除修不净的坏测试
- **嵌套函数支持**：嵌套定义注入内联说明，不因无法 import 而漏审
- **多语言**：tree-sitter AST 提取，7 种语言（Python/JS/TS/Rust/Go/Java/Zig）
- **checkpoint 持久化**：每审计完一个文件落盘，崩溃不丢结果，支持 `--resume` 断点续跑
- **并发审计**：信号量控制并发数（默认 3），避免 API 限流
- **测试持久化**：生成的测试写入项目 `tests/` 目录

## 配置

优先级：CLI 参数 > 环境变量 > `.trinitycode/config.json`

环境变量：

| 变量 | 说明 |
|------|------|
| `TRINITYCODE_API_KEY` | API Key |
| `TRINITYCODE_API_URL` | 接口地址 |
| `TRINITYCODE_MODEL` | 模型名 |

## 文档

- [架构设计](docs/ARCHITECTURE.md)
- [开发指南](docs/development.md)
- [文档索引](docs/INDEX.md)
- [变更日志](CHANGELOG.md)

## 版本

当前版本：3.2.0

> AI生成
