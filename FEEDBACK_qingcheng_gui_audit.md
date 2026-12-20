# TrinityCode 审计反馈报告

> 反馈来源：qingcheng_gui 项目（Rust GUI 框架）的代码审查
> 反馈时间：2026-12-09
> 审计工具：TrinityCode v3.1.0（通过 `audit_runner.run_audit` 直接调用）

---

## 一、审计对象

**项目**：qingcheng_gui——一个基于 Rust + OpenGL 的跨平台 GUI 框架

- 路径：`E:\Projects\qingcheng_gui`
- 语言：Rust（36 个 .rs 文件，879 个函数，193 个类）
- 代码量：约 400KB 源码
- 已有测试：199 个内嵌 `#[test]`（layout/style/component/container/label/event/slider 等模块）

**审计方式**：通过 Python 脚本直接调用 `trinitycode.core.trinity.audit_runner.run_audit()`，绕过 CLI 入口（因为 CLI 本身跑不起来）。

```python
import sys
sys.path.insert(0, r"E:\cortex\trinitycode\src")

from pathlib import Path
from trinitycode.core.trinity.audit_runner import run_audit, build_summary, get_pending_decisions
import asyncio

results = asyncio.run(run_audit(
    project_path=Path(r"E:\Projects\qingcheng_gui"),
    api_key="sk-...",
    api_url="https://apihub.agnes-ai.com/v1/chat/completions",
    model="agnes-2.5-flash",
    depth="quick",
))
```

**LLM 提供商**：agnes 国际站（OpenAI 兼容格式）

---

## 二、遇到的问题

### 问题 1：CLI 入口完全不可用

**现象**：

```
# trinitycode 命令未安装
trinitycode --version
# 术语 'trinitycode' 不会被识别为 cmdlet

# 通过 python -m 调用也失败
py -3.10 -m trinitycode --help
# ImportError: cannot import name 'CacheManager' from 'trinitycode.core'
```

**根因**：`cli.py` 第 14-17 行从 `trinitycode.core` 导入 `CacheManager`，但 `core/__init__.py` 只导出了异常类，没有 `CacheManager`。CLI 和 core 层之间接口断裂。

**影响**：Agent 无法用 `trinitycode check` 命令，必须写脚本直接调 `audit_runner`，增加了使用门槛。

**建议**：
- 修复 `cli.py` 的导入（`CacheManager` 应该从正确的模块导入，或移除未使用的导入）
- 或者用 `pyproject.toml` 的 `pip install -e .` 安装后确保 `trinitycode` 命令可用
- 增加一个 `trinitycode --version` 快速自检命令，方便确认安装是否成功

---

### 问题 2：infrastructure/__init__.py 导入崩溃

**现象**：

```
ImportError: No module named 'trinitycode.infrastructure.executor'
```

当 `infrastructure/__init__.py` 第 7 行执行 `from trinitycode.infrastructure.executor import PytestExecutor, TestExecutor` 时崩溃，导致整个 `import trinitycode` 失败。

**根因**：`infrastructure/executor/` 目录已被删除（执行器迁移到 `core/trinity/local_executors.py`），但 `__init__.py` 还在导入它。

**临时绕过**：手动修改 `__init__.py` 加 try/except，或脚本中 monkey-patch `sys.modules`。

**建议**：
- `__init__.py` 中对已迁移模块用 try/except 包裹，导入失败时设为 None 并打印警告
- 或者更新 `__init__.py`，从 `core.trinity.local_executors` 导入实际使用的执行器
- 在 `pyproject.toml` 或文档中注明模块迁移历史，避免类似问题

---

### 问题 3：build_summary 返回字段与 CLI 预期不匹配

**现象**：`build_summary()` 返回的字典包含 `bugs_found`、`auto_fixed`、`user_decided`、`test_files`、`avg_coverage`，但 CLI 脚本和文档示例预期 `passed`、`failed`。脚本直接 KeyError 崩溃。

**根因**：`build_summary` 的返回格式与 CLI 的消费方式不一致。

**建议**：
- `build_summary` 返回的字典中同时包含 `passed` 和 `failed` 字段（等于 `test_files` 和 `bugs_found`），或
- CLI 脚本使用正确的字段名，不要假设字段存在
- 在 `audit_runner.py` 的 docstring 中注明返回格式

---

### 问题 4：生成的测试文件是空壳

**现象**：LLM 生成的测试文件 `mod_test.py` 只有 3 行 import：

```python
import pytest
from unittest.mock import MagicMock, patch, PropertyMock
from datetime import timedelta
```

没有实际测试函数。执行后 0 passed 0 failed，但审计报告显示 "FAIL"。

**根因**：
- LLM 返回的测试代码可能不完整或被截断
- 验证器没有检查"是否有实际测试函数"（只检查语法/断言数/空断言/弱断言）
- 验证器对 Rust 项目的测试生成可能不适配（生成的 Python 测试无法测试 Rust 代码）

**建议**：
- 验证器增加"测试函数数量 > 0"检查，拦掉空壳测试
- 对非 Python 项目，明确告知 LLM 生成的是 mock 测试还是真实测试
- 考虑 Rust 项目用 `cargo test` 作为执行器，生成的测试应该是 `.rs` 文件而非 `.py` 文件
- 如果 LLM 返回不完整，增加重试机制

---

### 问题 5：无中间持久化，进程崩溃结果全丢

**现象**：审计跑了 3.5 小时，电脑重启后所有结果丢失。`audit_results.json` 没生成，`tests/` 目录为空，`.trinitycode/` 目录不存在。

**根因**：`run_audit` 是异步函数，所有结果在内存中累积，最后才写文件。中途没有 checkpoint。

**建议**：
- 每审计完一个文件，立即将结果追加写入 JSON 文件（或 SQLite 数据库）
- 在 `tests/` 目录下生成测试文件后立即落盘，不要等全部完成
- 增加 `--checkpoint` 或 `--resume` 参数，支持断点续跑
- 至少在 stdout 输出每个文件的审计结果（即使最终 JSON 没写，至少有日志）

---

### 问题 6：stdout 缓冲导致后台运行日志为空

**现象**：用 PowerShell `Start-Process` 后台运行 `py -3.10 .temp/run_audit.py`，日志文件为空。加 `-u`（unbuffered）后才有输出。

**根因**：Python 默认 stdout 缓冲，后台运行时缓冲区不刷新。

**建议**：
- 在 `audit_runner.py` 或 `cli.py` 启动时检测是否后台运行，自动设置 `sys.stdout.reconfigure(line_buffering=True)`
- 或在所有 `print`/`click.echo` 前加 `flush=True`
- 文档中注明后台运行需要 `python -u`

---

### 问题 7：LLM 调用太慢，无并发优化

**现象**：agnes API 每次调用 30-60 秒，10 个文件（quick 深度）跑了 3.5 小时没完成。`on_progress` 回调没有实际输出进度。

**根因**：
- `run_audit` 是串行逐文件审计，没有并发
- 每个文件可能包含多个函数，每个函数单独调 LLM
- `on_progress` 回调存在但脚本中没有实际使用

**建议**：
- 增加并发审计（`asyncio.gather` 并行处理多个文件），但控制并发数避免 API 限流
- 或按函数批量审计（一个 LLM 调用处理多个函数），减少调用次数
- `on_progress` 回调在 CLI 脚本中实际使用，输出当前审计的文件名和进度
- 增加 `--timeout` 参数，单个文件超时后跳过继续下一个

---

### 问题 8：API key 配置不灵活

**现象**：`.env` 文件中所有 API key 为空，只能通过命令行 `--api-key` 传入。但 CLI 本身跑不起来（问题 1），所以只能写脚本硬编码 key。

**根因**：CLI 不可用 + .env 为空 = 只能脚本硬编码。

**建议**：
- 修复 CLI 后，`.env` 中的 key 能自动加载
- 支持从环境变量直接读取（`os.getenv("GLM5_API_KEY")` 等）
- 文档中注明 `.env` 配置方式和可用 provider

---

### 问题 9：进度不可观测

**现象**：后台运行时只能看 `.temp/tui_payload.json` 的修改时间判断 LLM 是否在调用，不知道审计到哪个文件、哪个函数了。

**根因**：
- `on_progress` 回调存在但 CLI 脚本没有使用
- `run_audit` 内部没有日志输出
- stdout 被缓冲

**建议**：
- `run_audit` 内部每个文件审计完打印一行：`[3/10] mod.rs: 32 函数, 审计中...`
- CLI 脚本使用 `on_progress` 回调实时输出
- 支持 `--verbose` 输出每个函数的审计过程

---

### 问题 10：测试文件名不唯一——并发审计互相覆盖

**现象**：项目中有 5 个 `mod.rs`（`src/mod.rs`、`framework/mod.rs`、`ui/mod.rs`、`renderer/mod.rs`、`text/mod.rs`），审计时生成的测试文件名都叫 `mod_test.py`。并发审计时，后写入的文件把先写入的覆盖掉。

实测结果：
- 审计跑了近 1 小时，10 个源文件在审计
- 最终只有 3 个测试文件：`main_test.py`（112 字节空壳）、`mod_test.py`（8705 字节）、`tabs_test.py`（7896 字节）
- `mod_test.py` 被反复覆盖——每次有新模块审计完就覆盖旧内容
- 实际有效的测试可能只有最后写入的那一两个文件的内容，前面审计的结果全丢了

**根因**：测试文件名用源文件名生成（`mod.rs` → `mod_test.py`），没有考虑路径唯一性。同一项目中有多个同名文件时，文件名冲突。

**建议**：
- 测试文件名用源文件的相对路径生成，如 `text_mod_test.py`（取路径最后两段 + `_test.py`）
- 或用文件路径的 hash 前缀，如 `a1b2c3_test.py`
- 或在文件名中包含模块层级信息：`framework_mod_test.py`、`ui_widgets_tabs_test.py`
- 并发写入时需要加文件锁或原子写入，避免竞争条件

---

### 问题 11：max_tokens 硬编码 4000——推理模型 content 为空

**现象**：用魔塔 DeepSeek-V4-Pro（推理模型）跑审计，积分扣了但 0 产出。手动调 API 验证发现 `finish_reason: "length"`——`max_tokens: 4000` 被 reasoning_content 吃光，`message.content` 返回空字符串。

**根因**：`engine_v2.py` 中 7 处调用点硬编码 `max_tokens=4000`（第 2138、2169、2335、2366、2536、2745、2776 行），不读 `settings.py` 里的 `llm_max_tokens` 配置字段。对非推理模型（如 agnes）4000 够用，但对推理模型（DeepSeek-V4-Pro、Qwen2.5 等）reasoning_content 先消耗大量 token，4000 不够输出实际内容。

**实测验证**：
- `max_tokens=4000` → `finish_reason: "length"`, `content: ""`（空）
- `max_tokens=16000` → `finish_reason: "stop"`, `content: "```python\nimport pytest\n..."`（正常）

**影响**：
- 推理模型调用等于白花钱——API 返回 reasoning 但 content 为空
- 用户无法通过 CLI 或配置文件调整 max_tokens
- `settings.py` 有 `llm_max_tokens` 字段（默认 4000），但 `engine_v2.py` 根本没读它

**建议**：
- `engine_v2.py` 从 `settings` 读取 `llm_max_tokens`，不要硬编码
- CLI `check` 命令加 `--max-tokens` 参数，让用户传
- 或按模型类型自动调整：推理模型用 16000+，非推理模型用 4000
- 文档中注明推理模型需要更大的 max_tokens

---

### 问题 12：执行器名称不匹配——Rust/Go 项目审计必崩

**现象**：所有 Rust 文件审计都报 `'NoneType' object is not callable`，0 passed 0 failed。

**根因**：`engine_v2.py` 第 1786 行设置 `_executor_name = "cargo_executor"`，但 `local_executors.py` 的 `LOCAL_EXECUTORS` 字典里 key 是 `"cargo_test_executor"`。`get_executor("cargo_executor")` 返回 None，调用 `None(...)` 就崩了。

Go 也有同样问题：`engine_v2.py` 用 `"go_executor"`，但字典里是 `"go_test_executor"`。

对比：
| 语言 | engine_v2.py 用的名字 | LOCAL_EXECUTORS 里的 key | 匹配？ |
|------|---------------------|------------------------|--------|
| Python | `pytest_executor` | `pytest_executor` | ✅ |
| JS/TS | `jest_executor` | `jest_executor` | ✅ |
| Rust | `cargo_executor` | `cargo_test_executor` | ❌ |
| Go | `go_executor` | `go_test_executor` | ❌ |

**影响**：所有 Rust 和 Go 项目的审计在 Step 3（执行测试）阶段必崩，LLM 生成的测试代码无法执行。

**建议**：
- `engine_v2.py` 改为 `"cargo_test_executor"` 和 `"go_test_executor"`
- 或在 `LOCAL_EXECUTORS` 加别名：`"cargo_executor": execute_cargo_test_executor`
- 加单元测试验证 `get_executor` 对所有语言返回非 None

---

### 问题 13：逐函数调 LLM——审计策略不合理，低价值函数浪费大量 token

**现象**：`text/mod.rs` 有 32 个函数，每个函数单独调一次 LLM。Qwen3.8-27B 推理模型每次调用 5-10 分钟，32 个函数 = 2.5-5 小时才跑完一个文件。跑 40 分钟无产出。

**根因**：`engine_v2.py` 的 `_test_one_file` 对文件内每个函数都单独调 LLM 生成测试，不管函数复杂度。32 个函数里大部分是 `impl Default`、`with_rect` 这种 getter/setter，审计价值极低——`assert style.background == style.background` 这种测试不是审计，是浪费 token。

**从审计严谨性角度**：
- 逐函数调用本身更严谨——每个函数有完整上下文给 LLM 分析
- 但前提是只调有价值的函数。不是所有函数都值得 5-10 分钟的 LLM 调用
- 真正该审计的是高风险函数：复杂度高、有分支逻辑、有副作用、有边界条件
- getter/setter、简单构造器、透传函数——批量过一遍或跳过即可

**从必要性角度**：
- 审计 32 个 getter/setter 函数的"测试"毫无意义——测试它们的测试代码本身就是空壳
- LLM 的注意力被稀释——32 个函数里只有 2-3 个有 bug，LLM 在 90% 的低价值函数上浪费了 token 和时间
- FunctionAnalyzer 已经有 `risk_level` 字段（`risk_level.value`），但 `engine_v2.py` 没读它，所有函数一视同仁

**建议**：
- `engine_v2.py` 读取 FunctionAnalyzer 的 `risk_level`，只对高风险函数调 LLM
- 低风险函数（getter/setter/简单构造器）跳过或批量处理（一次 LLM 调用处理多个低风险函数）
- 或按文件批量调用——把所有函数源码放一个 prompt，一次 LLM 调用生成整文件测试（但会稀释 LLM 对高风险函数的注意力，不如按风险过滤）
- 文档中注明：审计的目标是找 bug，不是覆盖所有函数

---

## 三、改进优先级建议

| 优先级 | 问题 | 原因 |
|--------|------|------|
| P0 | #1 CLI 入口不可用 | 阻塞性，不修就跑不了 |
| P0 | #2 infrastructure 导入崩溃 | 阻塞性，不修整个包导入失败 |
| P0 | #10 测试文件名不唯一 | 功能性，并发覆盖导致审计结果丢失 |
| P0 | #11 max_tokens 硬编码 4000 | 功能性，推理模型 content 为空，LLM 调用白花钱 |
| P0 | #12 执行器名称不匹配 | 功能性，Rust/Go 项目审计必崩 |
| P1 | #13 逐函数调 LLM 无风险过滤 | 策略问题，低价值函数浪费 token，审计无意义 |
| P1 | #3 build_summary 字段不匹配 | 功能性，跑了也白跑 |
| P1 | #5 无中间持久化 | 功能性，崩溃全丢 |
| P1 | #4 空壳测试 | 质量问题，审计没意义 |
| P2 | #7 LLM 太慢 | 效率问题，能跑但太慢 |
| P2 | #9 进度不可观测 | 体验问题，不知道跑到哪了 |
| P3 | #6 stdout 缓冲 | 体验问题，后台运行看不到日志 |
| P3 | #8 API key 配置 | 配置问题，修复 CLI 后自然解决 |

---

## 四、第二轮复测反馈（修复后）

修复后重新跑了一次 CLI（`trinitycode check`），以下是与第一轮的对比：

### 已修复的问题

| 问题 | 修复状态 | 说明 |
|------|----------|------|
| #1 CLI 入口不可用 | ✅ 已修复 | `py -3.10 -m trinitycode --help` 正常输出，`check` 命令可用 |
| #2 infrastructure 导入崩溃 | ✅ 已修复 | try/except 包裹 executor 导入，`import trinitycode` 不再崩溃 |
| #3 build_summary 字段不匹配 | ✅ 已修复 | 返回字典同时包含 `passed`/`failed` 和 `bugs_found` |
| #5 无中间持久化 | ⚠️ 部分修复 | 增加了 `_persist_test_file`（测试文件即时落盘），checkpoint 落盘了（`.trinitycode/audit_checkpoint.json`） |
| #6 stdout 缓冲 | ✅ 已修复 | `cli.py` 启动时 `sys.stdout.reconfigure(line_buffering=True)` |
| #7 LLM 太慢 | ⚠️ 部分修复 | 增加了 `asyncio.Semaphore` 并发控制，但 agnes API 响应仍慢（每个文件 30-60 秒） |

### 仍然存在的问题

| 问题 | 说明 |
|------|------|
| #4 空壳测试 | LLM 有时返回只有 import 没有测试函数的空壳（如 `main_test.py` 3 行），验证器现在能拦住了（报错：函数数量不足、断言不足），但 LLM 生成的测试质量仍不行 |
| #10 测试文件名不唯一 | **已修复**，`framework_layout_test.py` 等唯一命名生效，并发不再覆盖 |
| #11 max_tokens 硬编码 | **新发现**，推理模型 content 为空，LLM 调用白花钱 |

### 第二轮新增观察

- CLI `check` 命令新增了 `--timeout` 参数，体验更好
- 并发审计确实在推进（测试文件从 1 个增长到 5 个），文件名唯一修复生效（`framework_layout_test.py`、`text_mod_test.py` 等）
- checkpoint 落盘了（`.trinitycode/audit_checkpoint.json`），崩溃不丢结果
- LLM 生成的测试质量不错——有 bug 注释、业务断言、边界测试（如 `tabs_test.py` 207 行测 on_hover 的 dirty flag 问题）
- 但 agnes 模型生成的 Python 测试 import 的模块在 Rust 项目里不存在，pytest 收集阶段就崩

---

## 五、第三轮复测反馈（魔塔 DeepSeek-V4-Pro）

换用魔塔 ModelScope 的 DeepSeek-V4-Pro-0813 模型测试：

### 发现的新问题

| 问题 | 说明 |
|------|------|
| #11 max_tokens 硬编码 4000 | **核心问题**。推理模型的 reasoning_content 消耗 4000 token，content 为空，LLM 调用白花钱（扣了约 100 积分但 0 产出） |
| 魔塔模型 ID 不可用 | `Qwen/Qwen2.5-7B-Instruct`、`Qwen/Qwen2.5-72B-Instruct`、`deepseek-ai/DeepSeek-V3` 在魔塔上均返回 `has no provider supported`，只有 `deepseek-ai/DeepSeek-V4-Pro-0813` 可用 |
| CLI `--model` 参数不生效 | 通过 wrapper 脚本传 `sys.argv` 指定的模型没生效，payload 里仍是旧模型。CLI 的 `--model` 参数可能没正确传递到 `run_audit` |

### 手动验证 max_tokens 影响

```
max_tokens=4000  → finish_reason: "length", content: ""     （空）
max_tokens=16000 → finish_reason: "stop",  content: "```python\nimport pytest\n..."  （正常）
```

**结论**：`engine_v2.py` 必须从 settings 读取 `llm_max_tokens` 或 CLI 加 `--max-tokens` 参数，否则推理模型不可用。

### 第四轮：Qwen3.8-27B + 发现执行器名称不匹配

换用 `Qwen/Qwen3.8-27B`（魔塔可用，reasoning 短，content 正常返回）。用 `run_audit` 的 `max_tokens=16000` 参数（无需 monkey-patch，`engine._max_tokens` 已支持）。

**结果**：8 个文件全部报 `'NoneType' object is not callable`。

**根因**（详见问题 #12）：`engine_v2.py` 用 `cargo_executor`，但 `LOCAL_EXECUTORS` 里 key 是 `cargo_test_executor`——名称不匹配导致 Rust 项目审计必崩。

**结论**：修好 #11（max_tokens）和 #12（执行器名称）后，推理模型 + Rust 项目才能跑通。

### 第五轮：单文件测试 + 发现审计策略问题

修好 #11 和 #12 后，只审计 1 个文件（`text/mod.rs`，32 个函数）验证端到端流程：

**结果**：跑 40 分钟无产出。payload 持续更新（LLM 在调用），但一个文件都没跑完。

**根因**（详见问题 #13）：`text/mod.rs` 32 个函数，每个单独调 LLM，推理模型每次 5-10 分钟。32 × 5-10 分钟 = 2.5-5 小时才跑完一个文件。大部分函数是 getter/setter，审计价值极低。

**结论**：#11 和 #12 修好了，审计能跑起来没报错。但逐函数调 LLM 的策略对函数密集项目不可行——需要按风险过滤，只审计高风险函数。

---

## 六、补充说明

- qingcheng_gui 项目已有 199 个内嵌测试（`#[test]`），审计的主要价值在于找 bug 而非补测试覆盖率
- Rust 项目的测试执行器应该是 `cargo test`，但 trinitycode 生成的测试是 Python 文件，执行器可能不适配
- `scan_project` 能正确识别 Rust 文件和函数（tree-sitter 工作正常），问题出在审计和测试生成环节
- `_CurlLLMAdapter`（tui/app.py）用 curl.exe 调 LLM，工作正常但无超时重试日志

> AI生成
