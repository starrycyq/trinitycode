# TrinityCode 架构设计

## 设计理念

测试全绿不代表代码没问题，只代表 LLM 顺着代码抄了断言。真正的价值在于：审计发现 bug → 写暴露 bug 的测试 → 测试失败证明 bug 存在 → 修代码 → 测试通过。

## 架构总览

```
用户
  │
  ├── CLI（Agent 用）──→ audit_runner ──→ dispatch.audit_one（audit_flow）
  │                                        │
  └── TUI（人类用）──→ audit_runner ──→ dispatch.audit_one ──→ run_strategy
                                                            │
                                              ┌────────────┴────────────┐
                                              ▼                         ▼
                                    spec.py 策略映射表            langs.py 语言映射表
                                              │                         │
                                              └────────────┬────────────┘
                                                           ▼
                                                 engine.py 唯一编排器
                                                           │
                                                   测试执行器（多语言）
                                                           │
                                               tests/ 或同目录（持久化）
```

另有一条与审计无关的工程能力：`store.py`（DB/模板/预设读取）+ `workflow.py`
（节点/预设 LLM 工作流，供 CLI 的 inspect / nodes / node / preset 命令）。
测试生成不走这条链路。

## 审计流程新架构：audit_flow（映射表引擎）

核心思想：**项目本质是"提示词组装拼接器"——流程 = 数据 + 一份固定编排。**

审计场景之间 90% 是同一段代码，差异只有十来个维度（审计对象粒度、prompt 场景片段、模板、覆盖率开关等）。
把这些差异全部收进映射表（数据），编排代码只保留一份。

### 目录结构

```
src/trinitycode/core/trinity/audit_flow/
├── spec.py        # 策略映射表：StrategySpec + 6 个策略的差异数据（无逻辑）
├── langs.py       # 语言映射表：LangProfile + 7 种语言的模板/导入行/执行器（无逻辑）
├── units/         # 基础单元（确定性部件 + LLM 调用）
│   ├── info.py    #   信息单元：docstring/imports/类提取/嵌套检测/模块路径
│   ├── rules.py   #   规则单元：验证器（按语言分派）/失败分类/抢救/剔除
│   ├── llm.py     #   LLM 调用单元：生成+验证重试、执行失败分类反馈
│   ├── execute.py #   执行单元：按语言执行/合并去重写入/覆盖率补测（语言无关——按语言分派测量）
│   └── prompts.py #   提示词单元：通用骨架 + 策略片段 + 语言模板注入
├── engine.py      # 唯一编排器 run_strategy()（约 300 行）
├── dispatch.py    # 调度层：策略选择/分块/风险预过滤
└── flows.py       # 兼容出口：run_unit_flow 等六个函数
```

### 一、映射表（spec.py）

`StrategySpec` 一行定义一个策略的全部差异：

| 字段 | 含义 |
|------|------|
| obj_kind / obj_label | 审计对象粒度（函数/类）及称谓 |
| opener / concept / audit_focus | 场景开场、方法论段、审计重点段 |
| key_principles / gen_requirements | 关键原则、生成要求（{name}/{module_path} 占位） |
| template | 模板函数 (module_path, obj_name) -> str |
| show_deps / show_cross_deps / show_global_state / show_analysis / show_test_location | 骨架小节开关 |
| show_cycle_members | 循环依赖成员小节（circular） |
| coverage_repair / per_object_coverage | 覆盖率补测开关 |
| nested_support / async_aware / analysis_hook | 嵌套函数支持、async 签名感知、FunctionAnalyzer 钩子 |

现有 6 个策略：`unit`（函数单元）、`module`（多函数文件，逐函数走 unit 提示词）、`class`（类不变量）、`mock`（外部依赖隔离）、`async`（异步代码）、`circular`（循环导入）。

**新增策略 = 在 spec.py 加一行数据**，不改编排代码。

### 二、语言映射表（langs.py）

`LangProfile` 一行定义一种语言的测试形态：

| 字段 | 含义 |
|------|------|
| fence / framework / executor | 源码围栏语言、测试框架、执行器注册名 |
| suffix / marker | 测试文件后缀、测试函数标记 |
| test_location / import_template | 测试文件位置说明、导入被测对象的写法 |
| template / gen_requirements | 模板函数与生成要求（占位符由提示词单元填充） |

现有 7 种语言：python / javascript / typescript / rust / go / java / zig。

**新增语言 = 在 langs.py 加一条数据 + local_executors 加一个执行器**，不改编排代码。

### 二、基础单元（units/）

| 单元 | 职责 | LLM 参与 |
|------|------|----------|
| info | 源码解析、上下文提取、嵌套检测、模块路径推断 | 否 |
| rules | Python 验证器（compile 级语法/空壳/幻觉导入/patch 目标/弱断言）与非 Python 结构校验（括号配平/测试标记/强断言/占位符）、失败分类（按语言分派）、抢救与剔除 | 否 |
| llm | 生成 + 验证重试（语法错误 token 翻倍）+ 执行失败分类反馈（只修测试 bug，保留发现；无效响应不覆盖旧版） | 是 |
| execute | 按语言执行、合并写入（按语言去重头部声明）+ 重跑统计、覆盖率驱动补测（语言无关——_measure_coverage 按语言分派） | 部分是 |
| prompts | 通用骨架：目标/源码/docstring/imports/依赖签名/全局状态/分析/已有测试/关键原则/生成要求/模板（Python 用策略模板，其他语言用语言模板） | 否 |

### 三、调度层（dispatch.py）+ 执行策略（ExecutionSpec）

`audit_one(info, llm_adapter, intensity)` 对单个文件做确定性判断后交给引擎：

```
choose_strategy(info)
  circular → CIRCULAR_SPEC（循环导入，覆盖率分析器失效）
  skip     → 直接返回（无函数/类）
  chunk    → chunk_file 分块后递归审计每块，报告合并
  class / mock / async / unit / module → 对应 spec
→ prefilter_low_risk：FunctionAnalyzer LOW 且复杂度≤2 的函数跳过（全部跳过则文件直接返回）
→ EXECUTION_SPECS 按复杂度分档：mega（>25）→ coverage（风险排序覆盖）/
   dense（>15）→ deep / 中（8-15）→ standard / 简单（<8）→ quick
→ run_strategy(filtered, llm, spec, execution)
```

**执行策略**（审计策略管 prompt，执行策略管跑几轮/顺序/何时停）：

| 阶段 | quick | standard | deep |
|------|-------|----------|------|
| 多轮生成批数（max_batches） | 1 | 2 | 3 |
| 冒烟（合并一轮，fail-fast） | ✓ 唯一一轮 | ✓ | ✓ |
| per-object 隔离执行 | ✗（省时间） | ✓ | ✓ |
| 失败反馈轮数 | 1 | 2 | 3（多轮执行验证） |
| 合并级 strip 循环 | ✗ | 1 | 2 |
| 覆盖率补测（语言无关） | ✗ | ✓ | ✓ 多轮 |
| thinking_budget / prompt hint | 2k + "到此为止" | 8k | 16k + 穷尽 |

关键设计：**多轮生成**——prompt 明示"第一轮只写 2-3 个，系统执行后让你补充"（治 Go 格
"一次写 844 行截断"：模型不知道自己可以多轮生成）；**quick 的"深"不花在推理上
（prompt hint 给方向性终止条件），deep 的"深"花在执行轮数上——执行才是验证，推理只是假设生成。**

Python 走分类器完整判断；其他语言没有 mock（patch 是 Python 概念）与异步标记，
只按「有没有函数/类 + 文件大小」定。

### 四、编排器（engine.py）

`run_strategy(info, llm_adapter, spec, max_tokens)` 一次遍历所有审计对象：

```
对象遍历
  → 信息单元（上下文归一化 + 验证参数）
  → 提示词单元（骨架 + 场景片段）
  → LLM 调用单元（生成 + 验证重试 + 抢救）
  → 执行单元（pytest）
  → 失败分类反馈（只修测试自身异常）/ strip 机械兜底
  → 最终防线（compile 级语法校验）
  → 累计（可选单对象覆盖率）
→ 合并写入 + 以合并后的真实文件重跑统计
→ 合并后跨块干扰剔除（循环到收敛）
→ 覆盖率驱动补测（circular 不测算）
→ TestReport
```

注意：引擎不再用 classify() 复核策略——风险预过滤会减少函数数，
复核会把 module 降级成 unit。策略由 dispatch 决定。

### 五、审计质量机制（全部实测验证）

- **断言写正确行为**：发现缺陷时断言业务期望值，禁止断言错误行为（防把 bug 固化成契约）
- **失败分类**：Python 用 traceback 帧判定异常起源——源码内=健壮性发现（保留为失败测试），
  测试文件/mock 库内=测试 bug（回修）；其他语言用编译/断言标记分派，编译错误行原文回传给 LLM 定位
- **strip 兜底**：反馈轮修不净的测试自身异常，按名剔除后重跑（仅 Python 可按 AST 精确剔除），保证交付文件只留真发现
- **合并级把关**：跨块干扰（mock/env 泄漏）导致的测试失败在合并后被识别并剔除
- **合并去重**：各对象的测试各自带 import/package/const 声明，合并时按语言去重
  （JS 重复 import 重声明、Go 的 import 必须在声明前、Zig 重复 const），否则合并文件编译不过
- **嵌套函数**：嵌套定义无法直接 import，prompt 注入内联复制说明并放行其名字
- **语法验证**：`ast.parse` 不查多重星号赋值等错误，验证器与最终防线均用 `compile()` 全量校验；
  非 Python 语言查括号配平/测试标记/强断言/占位符，类型正确性交给执行器编译阶段
- **导出可见性**：集成测试只能访问导出符号（Rust pub / TS export / Go 大写 / Zig pub），
  扫描层记录 is_public，调度层对非导出函数的处理在 prompt 中说明

## 工程层：store.py + workflow.py（与审计无关）

原 engine_v2.py（3200+ 行）里的工程能力拆出，测试生成编排主体已删除：

| 模块 | 职责 | 使用方 |
|------|------|--------|
| store.py `ProjectStore` | sqlite schema、templates/steps/presets/atoms 读取、节点/预设规格 | CLI inspect / nodes / preset；workflow |
| workflow.py `TrinityEngine(ProjectStore)` | 节点/预设的 LLM 工作流执行（prompt 渲染 → LLM → 校验修复）、`ValidatorRepairer` | CLI node / preset、示例 |

审计路径（audit_runner → audit_flow）不再引用其中任何代码。

## 报告层：audit_report.py + structure_report.py（交付物）

用户看不懂测试文件——交付物是**报告（给 agent 修）+ 测试（防回归）**两件：

| 模块 | 输入 | 产出 | 消费者 |
|------|------|------|--------|
| `audit_report.py` | 审计 checkpoint | 审计报告 markdown：修复清单表（文件/策略/失败数/首个错误=业务期望 vs 实际）+ 逐文件详情 + 给修复 agent 的操作指引 | 修 bug 的 agent——一次读完，修完跑测试红转绿 |
| `structure_report.py` | 项目路径（纯 AST） | 结构报告 markdown：总览 + 上帝文件（行数/函数数/类数超标）+ 上帝函数（复杂度 >15）+ 拆分建议 | 人和 agent——治"单文件塞太多职责"，零 LLM 调用、秒级 |

`check` 审计完自动落盘 `.trinitycode/audit_report.md`；`structure`/`report` 是独立 CLI 命令。

## 共享审计层：audit_runner.py

CLI 和 TUI 共用的后端，不重复逻辑。

- `scan_project(project_path)` — 扫描项目，生成静态概况（文件数、函数数、类数、语言分布、关键文件按复杂度排序）
- `run_audit(project_path, ...)` — 并发审计主流程：
  1. 扫描代码文件（排除测试文件、vendored、生成代码、配置文件）
  2. 循环导入检测（`detect_circular_imports`）
  3. 按复杂度降序排序，quick 模式取前 10 个
  4. 并发审计（信号量控制并发数 = 3）
  5. 每个文件：`audit_one`（调度 + 引擎）→ 落盘 checkpoint（原子写入）
  6. 支持 resume、file_timeout、max_tokens、on_progress 回调
- `build_summary(results)` — 汇总（审计文件数、通过数、失败数 = bug 数、测试文件数、平均覆盖率）

## 扫描分发器：test_dispatcher.py

- `scan_file(path)` — tree-sitter AST 提取函数/类/导入/复杂度（含导出可见性 is_public）
- `classify(info)` — 分类策略：circular → skip → chunk → class → mock → async → module → unit
- `trim_context` — 裁剪"够用"的上下文，提取函数源码、import 列表、依赖签名、跨文件依赖、全局状态
- `detect_circular_imports` — DFS 检测循环导入
- `chunk_file` — 大文件分块

## 执行器：local_executors.py

`LOCAL_EXECUTORS` 字典注册所有执行器，通过 `get_executor(name)` 获取。
执行器优先使用调用方给的 `test_path`（langs.build_layout 算好的落盘位置），
没给时按各语言常规位置自行落盘。

| 名称 | 语言 | 测试命令 | 测试文件位置 |
|------|------|----------|--------------|
| pytest_executor | Python | pytest | 项目 tests/ |
| node_test_executor（jest_executor 别名） | JS/TS | node --test（Node 22+ 原生跑 TS，免装 jest） | 项目 tests/ |
| cargo_test_executor | Rust | cargo test --manifest-path <crate>/Cargo.toml --test <name> | crate 的 tests/ |
| go_test_executor | Go | go test -run ^TestAudit <package 目录> | 与源码同目录（同 package） |
| junit_executor | Java | javac（源码+测试一起编）+ junit-platform-console-standalone | 与源码同目录（同 package） |
| zig_test_executor | Zig | zig test <file> --test-filter "audit:" | 与源码同目录（相对 @import 才在模块内） |

辅助函数：
- `_infer_project_root(file_path)` — 统一推断项目根目录（不依赖 src/ 布局；audit_flow 对非 Python 语言也用它）
- `_msvc_env()` — Windows 下从 vcvars64.bat 抓 MSVC 环境（cargo 需要链接器，结果缓存）
- `_find_junit_jar()` — 找 junit-platform-console-standalone jar
  （TRINITYCODE_JUNIT_JAR 环境变量 → ~/.trinitycode/lib/ → 项目 libs/）
- `_unique_test_name(file_path, project_root, suffix)` — 生成唯一测试文件名（避免同名冲突）
- `_safe_write_test_file(path, content)` — 安全写入（磁盘满/权限拒绝不崩溃）
- `_strip_ansi(text)` — 去掉终端颜色码（zig/cargo 输出带 ANSI，直接解析计数会漏）
- `_parse_cargo_passed(stdout)` — 解析 cargo test passed 数

pytest 执行器统计口径：优先解析末尾汇总行（`-v` 模式下 FAILED 在进度行与汇总重复出现，直接计数会翻倍）。

## 多语言支持

tree-sitter AST 提取，7 种语言（zig 用独立提取器，函数是 FnProto、容器是 ContainerDecl）：

| 语言 | 测试框架 | 执行器 | 语言映射表 |
|------|---------|--------|------------|
| Python | pytest | pytest_executor | LANG_PROFILES["python"] |
| JavaScript | node:test | node_test_executor | LANG_PROFILES["javascript"] |
| TypeScript | node:test（原生类型擦除） | node_test_executor | LANG_PROFILES["typescript"] |
| Rust | cargo test | cargo_test_executor | LANG_PROFILES["rust"] |
| Go | go test（同包，TestAudit 前缀过滤） | go_test_executor | LANG_PROFILES["go"] |
| Java | JUnit | junit_executor | LANG_PROFILES["java"] |
| Zig | zig test（audit: 前缀过滤） | zig_test_executor | LANG_PROFILES["zig"] |

audit_flow 全语言接入完毕；**语言实测状态**（真实项目文件 + 真实 LLM，多模型抽样）：

| 语言 | 实测项目 | 链路 | 真实产物 |
|------|----------|------|----------|
| Python | 合成矩阵项目（真 pytest）+ trinitycode 自身 | ✓ 通 | ✓ 真发现（unit/module/class 三格 + 端到端闭环红转绿） |
| TypeScript | opengenerate/ui/pc_manager format.ts | ✓ 通 | ✓ 真发现（qwen4-max 16/10；qwen4-35b-a3b 8/5——formatTime 临界 bug、TB 上限缺失） |
| Rust | aibridge-core agents/utils.rs | ✓ 通 | ✓ 真发现（base 内部重复未去重） |
| Java | snow_white_mirror LZWEncoder.java | ✓ 通 | ✓ 真发现（Qwen3.8-27B：`cur_bits` 编码后为负） |
| Go | simpleai internal/ctx manager.go | ✓ 通 | ✓ 真发现（qwen4-35b-a3b：40 通过 / 17 失败——空 workspaceDir 退化相对路径、路径穿越未归一化；48 条收获分析） |
| Zig | zterm src/core/json_utils.zig | ✓ 通 | ✓ 真发现（关思考后 5 通过 / 0 失败 + 4 条收获分析——jsonEscape 小写 hex vs RFC 8259） |

**链路判定**：六种语言链路全部跑通（扫描→分派→prompt→生成→验证→执行→反馈→报告全链）。
**六种语言全部有真实产物**（真发现）。推理模型（qwen3 系）用 `--no-thinking`——思考吃 token 是空响应根因。

## LLM 适配

不内置任何供应商——用户自行配置 `api_url` + `api_key` + `model`。

`_CurlLLMAdapter`（tui/app.py）用 curl.exe 调 LLM，支持指数退避（5s→15s→45s），payload 文件用临时文件名避免并发冲突。

## 配置

优先级：CLI 参数 > 环境变量 > `.trinitycode/config.json`

环境变量：`TRINITYCODE_API_KEY`、`TRINITYCODE_API_URL`、`TRINITYCODE_MODEL`

> AI生成
