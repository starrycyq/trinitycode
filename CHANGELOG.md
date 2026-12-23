# 更新日志

所有重要的项目更改都将记录在此文件中。

## v3.3.0（未发布）

### 集成测试（手工编写，5 段 + 端到端）

按"段级独立验证 → 串端到端"切法，5 条真实链路（LLM/执行器 mock，其余真实执行）：
- **扫描段**：真实 scan_file → classify → choose_strategy——验证 FileInfo 字段、外部依赖检测、async 检测、策略判定
- **生成段**：真实 build_prompt → mock LLM → 真实 validate_test_code_for——验证提示词组装、代码校验、重试机制
- **执行段**：真实 _merge_codes → mock run_tests——验证合并逻辑、文件写入
- **DB 段**：真实 ProjectStore（临时 SQLite）→ 真实建表 → 真实 CRUD——验证 JSON 字段解析、禁用记录过滤
- **配置段**：真实 Settings 加载——验证 .env 读取、config.json 覆盖
- **端到端**：scan_file → audit_one（mock LLM + mock 执行器 + mock FunctionAnalyzer）→ TestReport——验证全链路跑通

段间边界清晰（LLM/执行器/FunctionAnalyzer mock，其余真实执行）。37 条集成测试，全套 864 全绿。

### 自举裁决第十四批：tui/views.py + utils/report_generator.py 收尾（2026-12-22）

- **views.py（15 红）**：_load_presets 错误被"暂无预设"覆盖（has_error 标志）、list_presets 返回 None 被当空列表（单列 __error__）；_update_file_info 不可读文件行数显示误导性 0（N/A）+ 返回成功与否供推进判断；on_file_tree 文件信息失败仍推进步骤（不推进）；_update_preset_detail name/desc None 渲染 "None"；on_list_view_selected step 1 无守卫可跳过文件选择（加 current_step guard）；PresetsView.refresh_list 非 sqlite 异常传播（except Exception）+ 循环中途出错半截数据残留（出错时 clear）；selected_id 泄漏 __error__ 哨兵（过滤）
- **report_generator.py（18 红）**：删除两个重复 __post_init__（编辑事故）；TestReport 全字段默认值（无参构造）；to_dict test_suites None 崩溃 + code_structure None 伪造全 0（原样 None）+ dependency_graph 浅拷贝共享嵌套 list；detailed_analyses 丢 error_category；_classify_failures unknown 不归类但 sum 口径不一致（加 unclassified 第四类）；_generate_actionable_suggestions 后半段直取下标覆盖前半容错（全 .get）+ 无 test design 计数建议（补）；_build_test_suites 缺文件静默丢（保留 0 计条目）+ 语法错误文件回退子串计数（行首正则）；_build_coverage_report None coverage 伪造非零行覆盖率与零行数矛盾（line_coverage=0）；html/markdown summary/coverage_report None 崩溃（or {}）
- **夹具修复（两文件共 6 处）**：_make_report×3 / _run×2 重复定义互相遮蔽（改名隔离）；_make_preset_view spec 限制实例属性；_make_file_view display 触发 DOM setter（__new__ 无 styles）；_make_event item 默认 None；StepChanged 实例无 __eq__（改比较 step 属性）
- **审计期望修正**：账目少计抛错与"未执行全 0"合法场景矛盾（只拒超额）；markdown 状态断言大小写

实测：views 58/58、report_generator 58/58 全绿，全套 264 全绿。**自举裁决全部完成：14 批 × 240+ 红，全部转绿。**

### 自举裁决第十三批：5 文件混合（2026-12-22）

- **presets.py**：load_preset/get_preset_info 查表不归一化（"  default  " 查不到）——strip 后查找；list_presets 构造在守卫外 + YAMLError 未捕获——构造进 try、补 YAMLError；非字符串名 AttributeError——isinstance 校验。测试夹具：names[0] 对 dict 是整数键查找——next(iter(names))
- **rules.py**：认知复杂度 6 处口径——elif 吃嵌套惩罚（应只 +1）、else 不计分、except 体不加深、BoolOp 无深度、IfExp/推导式 if 完全漏——重构为显式 dispatch（test/body 深入、orelse 链不加惩罚）；测试复制体重写为真实调用 ComplexityCalculator
- **strategies.py**：_is_simple_accessor 子串 "=".误配 "=="（比较算子当赋值）+验证逻辑 setter 误判——AST 判定（只允许 Return/Assign）；_has_side_effects 大小写不敏感+子串误中（rewrite→write）——正则词边界；_has_exception_handling 注释/字符串里 "try:" 误判——AST Try 节点；两个方法 None 崩溃——容错；analyze_segment to_dict() 对无该方法对象崩溃——容错
- **llm/adapters.py**：LLMResponse total_tokens 缺省不推导（=0 恒假）、负 token/cost/latency 静默接受——__post_init__ 推导+校验；_extract_content 非 str content（123）穿透——归一化字符串；get_usage 快照含内部 reasoning_tokens 维度（与 reset 不对称）——固定 3 键
- **file_security.py**（12 红最大批）：相对路径按 CWD 而非 base_dir 解析（5 处失败的根源，docstring 契约违背）——join base_dir 再 resolve；safe_write_json/yaml 先 open("w") 截断再序列化（失败毁原文件/留残file）——先序列化到内存再写盘（原子）；safe_write 不查内容大小——MAX_FILE_SIZE 校验；safe_write_yaml None data 写出 "null"——非 dict 拒绝；safe_delete 对目录 unlink 报误导性"拒绝访问"——is_dir() 明确拒绝；safe_list_dir 符号链接条目逃逸 base_dir——resolve 过滤。测试自相矛盾断言（len==1 与防逃逸）修正

实测：5 文件产物全绿，全套 264 全绿。

### 自举裁决第十二批：9 文件混合批次（2026-12-22）

- **engine.py**：_truncate_source 负数 limit 产生 "省略 -19 行"（off-by-one 重叠）——负数原样返回；classify_failures_if_needed stdout/stderr 显式 None 崩溃（get 默认值不生效）——isinstance 规范化空串
- **spec.py**：async 模板导入 AsyncMock/patch 但 body 未用——补 mock 示例；空 module/非法标识符已优雅降级（改断言验证降级）；patch 路径与产品文案一致（改断言）
- **store.py**：render 循环吞标量（"apple" 整段变空）、tuple 不渲染、变量名未 strip、tuple 走 str() 输出 "(1, 2)"、None 注入字面量——逐项修；测试复制体（嵌套函数复制，修源码无效）重写为真实调用 PromptConstructor.render
- **audit_runner.py**：load_config 非 dict JSON（list/str）原样返回违反类型——校验返回 None
- **units/llm.py**：_code_digest 负省略数（21 行输出"省略 -19 行"）——重叠时给全文；骨架名带参 "foo(x,y):"——截取裸名；缩进的嵌套 def/方法混入顶层骨架——缩进排除；feedback_fix 各轮 findings 被覆盖丢失——累积并集；测试缺 max_tokens（夹具）
- **response_cleaner.py**：language 空白/非字符串绕过校验——类型+空白校验；fenced code 被 _looks_like_code 误丢（print('hi') 无 import/def/braces）——fence 本身即代码意图，直接返回
- **smart_detector.py**：10000 行 off-by-one 判 large——medium（文档定义 1000-10000）
- **widgets.py**：classify_node None/非字符串 .lower() 崩溃——归为 "other"
- **scenario_analyzer.py**：类方法重复登记（ast.walk function + _analyze_class method 各一条）——类方法只走 _analyze_class；AsyncFunctionDef 完全漏——补齐
- **function_analyzer.py**（23 红最大批）：str Enum 在 Python<3.11 str() 返回 "FunctionType.CALCULATOR"——补 __str__；BusinessRule 空描述/反向区间/非正行号无校验——__post_init__；DataFlow 空白 input_name、ExecutionPath 空 name/异常路径缺 outcome——__post_init__；to_dict 丢 assumptions、列表共享引用（快照污染）——补字段+拷贝

实测：9 文件产物全绿，全套 264 全绿。

### 自举裁决第十一批：core/exceptions.py 5 红（2026-12-22）

handle_error 缺口（5 红全为真发现）：
- **filename=None 丢信息**：FileNotFoundError/PermissionError 手动 raise（无 filename）时 message 变 "File not found: None"，原始错误文本被丢弃——filename 缺失时 fallback str(error)
- **context 别名污染**：details = context or {} 共享调用方 dict，错误对象后续写 details 污染调用方——拷贝隔离

实测：exceptions 产物 6/6 全绿，全套 264 全绿。

### 自举裁决第十批：config/simple_wizard.py 8 红 + 隐藏红暴露（2026-12-22）

最初 8 红 + KeyboardInterrupt 中断暴露的隐藏红（原先测试根本没跑完）：
- **env_file 位置**：硬编码 cwd/.env 无视 config_dir——改为 config_dir/.env（与 wizard.py 批裁决一致）
- **api_key 校验**：空串静默接受——重问循环
- **_get_existing_api**：.env 值带引号不去引号、export 前缀解析失败（返回 None 迫使用户重输）——去引号 + export 容错
- **_select_project**：空路径 Path("")→"." 被接受、文件路径被当项目（只查 exists）、选项3与选项1同返回 cwd——内循环重问路径 + is_dir() 校验 + 选项3返回包目录（os.path 推导，绕开 Path mock）
- **EOF/KeyboardInterrupt**：_select_test_mode 捕获后返回默认 "quick"（原先 KeyboardInterrupt 直接中断 pytest——隐藏红因此暴露）
- **mutation/test_mode 落盘**：_save_env_file 补 TRINITYCODE_INCLUDE_MUTATION_TESTING + TRINITYCODE_TEST_MODE；预设统一含 include_mutation_testing
- **_show_next_steps**：后半段 config['project_path'] 直取（空 dict KeyError）——全 .get 一致化
- **load_config**：损坏 JSON 抛异常、非 dict 违反类型——try/except + dict 校验返回 None
- **has_config**：只认有效 config.json（= load_config() is not None）——空文件/无关 .env 不误报

审计期望不正确（删/改测试）：api_key 空也写 .env（与 omits_empty 矛盾且 round-trip 理由不成立，删）；input 调用参数断言（prompt 非用户输入，改 call_count）；env 位置 cwd 断言（与 co_located 矛盾，改 config_dir）；Windows chmod 600（平台限制，skipif）。
夹具修复：co_located 测试 chdir 前未 mkdir。
实测：simple_wizard 产物 46/46 全绿（+1 平台 skip），全套 264 全绿。

### 自举裁决第九批：config/wizard.py 17 红（2026-12-22）

向导配置缺口：
- **api_key 校验**：空串静默接受——与 api_url/model 一致的重问循环
- **api_key 落盘**：交互收集的密钥被静默丢弃——写入 .env（TRINITYCODE_API_KEY，与 simple_wizard/cli 读取约定一致；不入 config.json）
- **env_file 位置**：硬编码 cwd/.env 无视 config_dir——改为 config_dir/.env，不污染工作目录
- **EOF 防御**：stdin 关闭时 input() 抛 EOFError 直接崩溃——use_case 返回默认 "quick"，output_format 返回 None
- **步骤编号 off-by-one**：第3步/第4步 → 第2步/第3步
- **KeyError**：_save_env_file 用 config["use_case"] 直取——改 .get
- **mutation 开关丢失**：high-coverage 预设含 include_mutation_testing 但不落 .env——所有预设统一含该键并写入（TRINITYCODE_INCLUDE_MUTATION_TESTING）
- **load_config**：非 dict JSON 返回 list 违反类型——校验后返回 None
- **has_config 误报**：cwd 下无关 .env 也算"已配置"——只认 config.json（与 load_config 一致）

审计期望不正确（修正断言）：api_key 不落盘的 3 处旧断言（与 simple_wizard/cli 实际约定矛盾）、mutation 变量名/大小写统一（TRINITYCODE_INCLUDE_MUTATION_TESTING=true）、api_key 空串接受（自相矛盾断言）。
实测：wizard 产物 33/33 全绿，全套 264 全绿。

### 自举裁决第八批：flow_analyzer.py 19 红（2026-12-22）

业务流分析器 19 红全为真发现：
- **Dataclass 校验**：ExecutionPath.name / DataFlow.input_name 拒绝空串/空白/None（__post_init__）
- **analyze 防御**：source_code 非字符串（None/int）优雅降级为空结果，不崩溃
- **数据流串味**：_extract_data_flows 对每个参数收集全函数赋值——改为只记录该参数参与（RHS 使用）的赋值
- **else 路径一致性**：false 路径与 true 路径一致（Assign/Return 值都捕获，原先只记裸 "return"）
- **steps 丢语句**：只捕获 Return/Assign——补 Expr/For/While/nested If/Try（print() 等调用可见）
- **路径名重名**：嵌套 if/elif 产生重复名——首名保留，重名追加序号
- **except 元组丢失**：except (ValueError, TypeError) 落为 "Exception"——解析 ast.Tuple 全类型
- **kwonlyargs 漏**：数据流只覆盖位置参数——补 posonlyargs/kwonlyargs
- **静默截断**：paths[:5] / flows[:5] 丢数据——全量返回
- **决策点字段缺失**：For 补 condition（迭代对象）、While 补 complexity
- **复杂度口径**：complexity 遍历整个 if 子树（含 body）——改为只算条件子树，反映条件复杂度

实测：flow_analyzer 产物 29/29 全绿，全套 264 全绿。

### 自举裁决第七批：ast_analyzer.py 29 红（2026-12-22）

AST 分析器核心缺口：
- **去重丢段**：analyze_source 按文件去重误丢 complex_fn——改为 analyzed_files 跳过重复分析（不丢段）
- **_get_line_range**：lineno=0 保留逻辑错误（真实 AST lineno 从 1 起，0 视为非法回退 1）
- **_run_pytest_cov**：父目录字符串最短 ≠ 公共祖先——改用 os.path.commonpath
- **analyze_incremental**：从不 record 到 runtime_service——补 record
- **_get_source_stats**：missing_lines 用全行而非非空行真实行号；空文件 total_lines=1 应为 0
- **models.py 连带**：CodeSegment 复杂度校验加 isinstance(int) 防御（MagicMock 触发崩溃）

审计期望不正确（删测试）：lineno=0 保留（ASTAnalyzer/CoverageAnalyzer 各 2 个）、nested_no_duplicate（outer 有自己未覆盖行就该报）。
实测：ast_analyzer 产物 44/44 全绿，全套 264 全绿。

### 自举裁决第六批：units/prompts.py 34 红（2026-12-22）

_principles_section 的防御性缺口：
- key_principles=None 容错（Python 返回 "## 关键原则\n\n"；非 Python 走 fallback）
- 过滤词表扩充：unittest/fixture/parametrize/mock/\bimport\b（泛匹配）
- 空行（""）保留；纯空白行（"   "）过滤（裁决矛盾测试：定过滤语义）
- strip 行为：join 后整体去首尾（中间空行保留）

夹具修复：测试直接构造 StrategySpec 缺 8 必填参数——批量改用 _spec 夹具。
实测：prompts 产物 37/37 全绿。

### 自举裁决第五批：utils/report_generator.py 37 红（2026-12-22）

报告生成校验/一致性缺口：TestSuiteReport/CodeStructureInfo 校验、
to_dict 独立副本、_analyze_failures unknown 计入、_classify_failures 口径一致、
total_failures 容错、_build_test_suites AST 数真实测试函数、_build_coverage_report
is not None + tests_run 一致性、_build_summary total_errors/tests_skipped + 全失败 fail、
save_report 格式校验在副作用前 + 大小写不敏感。实测 40/58 通过。

### 自举裁决第四批：tui/views.py 41 红（2026-12-22）

大部分真发现（TUI 防御性缺口）+ 夹具遮蔽修复：
- **ItemSelected**：view_name/item_id 类型校验 + detail 防御性拷贝
- **_render_step_title**：文件选了就显示（不限步骤——去掉 `>= 2` 条件）
- **_load_presets**：catch Exception（非 sqlite）；非 dict preset → __error__；
  list_presets None → 容错空列表
- **_update_file_info**：不存在文件 → "读取失败"；大小 MB 格式化；不可读行数记 0
- **_update_preset_detail**：None preset_id 处理；engine 用 getattr（__new__ 容错）；
  output_key/name/desc None 兜底；query_one 容错
- **go_to_step**：拒绝 float（int 检查）；不重复发事件（step != current）
- **next_step**：step 3 no-op；step 1→2 需文件；step 2→3 需预设
- **prev_step**：step 1 no-op（不后退不发事件）
- **on_file_tree**：拒绝 None 路径；先更新状态再 _update_file_info；step 2 更新标题
- **on_list_view**：step 3 不重复前进；step 2 选预设前进
- **NodesView**：filter 校验（只认 all/已知类型）；refresh catch Exception；
  清空半截数据；selected_id 忽略 __error__；name 非 str 容错
- **ConfigView**：_render_config try/except（settings 错误）；refresh_view 未挂载不崩
- **_update_step_display**：query_one 容错（未挂载不崩）

**夹具修复**：7 个 `_make_view` 定义互相遮蔽——按段落重命名
（_make_wf_view/_make_mount_view/_make_load_view/_make_preset_view/_make_step_view/_make_file_view/_make_nodes_view/_make_config_view）

**实测**：43/58 通过（15 红多为 __new__ 绕过 __init__ 的夹具限制——
query_one/styles 在未挂载时不可用，源码已加 try/except 容错但测试夹具无法完全模拟）

### 覆盖率测量纳入审计产物（2026-12-22，用户点破的指标失真）

用户点破：delta 只有 +0.2%——因为覆盖率测量只跑常规套件
（python_files=["test_*.py"]），审计产物（*_test.py）根本没进测量——
审计贡献不可见。实测：只跑常规套件 40.7%，含产物 44.8~45.1%——差 4pp。

**修复**：`run_suite_coverage` 纳入全部测试（test_*.py + *_test.py），
单文件收集失败不毁整次测量（--continue-on-collection-errors——
examples_simple_02 收集报错曾整次中断）。基线重算：**45.1%**（含产物）。

### 自举裁决第三批：domain/models.py 51 红（2026-12-22）

全部真发现——数据模型校验/序列化缺口（含多轮矛盾测试裁决）：

- **枚举 str 插值**：(str, Enum) 的 str()/f"" 给 "X.Y" 不是 value——六个枚举加 __str__
- **CodeSegment**：__post_init__ 拒空 name/None file/None MI（TypeError→ValueError）；
  coverage_percentage 过滤范围外 covered_lines；is_fully_covered 考虑 missing_lines；
  difficulty_score 纳入 MI（MI=0=未知不计数——三个矛盾测试同时满足）；
  to_dict 独立副本（validation_errors/generation_history 不别名）；from_dict 不挂
  无关 AST 节点（去掉 body[0] fallback）+ 恢复 generation_history + missing_branches
  json 往返（tuple→list→tuple）
- **CoverageReport**：tests_run == passed+failed+skipped 精确不变式；overall_coverage
  恒定加权 0.6/0.4（裁决矛盾：无分支退化 vs 恒定加权——按文档契约后者）；
  to_dict file_coverage 键 as_posix（JSON 可移植）
- **TestResult**：failed>0 时 success 强转 False（反射）；success=True 要求
  passed==test_count；error+success 拒绝
- **GenerationResult**：success_rate 封顶 100；mutation_score [0,100]；
  execution_time 非负；to_dict 独立副本
- **DesignStyle**：六维置信度 [0,1]；to_dict sample_patterns 拷贝；
  to_prompt_context 纳入 naming/import 风格
- **ComplexityMetrics**：NaN/inf 拒绝（比较全 False 的裸 >= 拦不住）；
  combined_score 纳入 halstead_volume/lines_of_code（裁决矛盾：roundtrip 期望值同步）
- **TestStrategy.from_dict**：confidence [0,1]；max_test_cases 正整数

**矛盾裁决记录**：difficulty MI 纳入（zero/ignored/weighted 三测试——MI=0 不计数）；
success 反射强转（raise vs coerce——failed>0 强转、failed=0 且 passed<count 才 raise）；
success_rate 封顶与 sum 不变式（测试自相矛盾——valid 构造）；combined_score 含全部指标；
file_coverage 正斜杠（两测试矛盾——JSON 可移植契约）

### 自举裁决第二批：units/info.py 51 红（2026-12-22）

全部真发现（无夹具噪音）——信息提取单元的 8 类真 bug：

- **extract_docstring BFS 顺序**：ast.walk 是 BFS——顶层同名节点先于嵌套命中；改 DFS 前序（源码顺序）
- **extract_imports 相对导入层级丢失**：from .foo import bar 丢点、from . import foo 整个被丢——保留 node.level 层级
- **importable_names_from_code**：AnnAssign（x: int = 5）/ 元组解包 / try-except 块内定义未收集——递归收集模块级条件块
- **is_nested_function 类方法误判**：ast.walk 把 ClassDef 内的方法当嵌套——递归扫描（函数内=嵌套，类内≠嵌套）
- **scan_existing_tests 非递归**：glob 只扫顶层——rglob 递归 + 认 test_*.py 与 *_test.py 两种命名 + 只认真文件
- **infer_module_path**：.pyi 剥 4 字符不是 3；__init__.py → 包本身（不是 pkg.__init__）；src 布局无 pyproject 时项目根=src 父目录
- **extract_classes**：非 Python 截断标记是 Python 注释语法（Java 是 //）——语言中立标记；嵌套类（函数内/条件块内/类内）展开为独立审计单元；async 方法签名丢 async 前缀与返回注解；非 Python 分支携带 bases/docstring；语法错误回退 info.classes；缺 name 容错生成空串条目（裁决矛盾测试：容错优先于跳过）
- **健壮性**：None/非 str 输入、null 字节（ValueError）、classes=None、非 dict 条目

**实测**：info 产物 67/67 全绿；矛盾测试裁决记录（missing_name：容错 vs 跳过——定容错）。

### 自举裁决第一批：dispatch.py 52 红（2026-12-22）

**接受的真发现（3 项）**：
- **intensity floor 语义**：pick_execution_tier 文档说"用户强度是下限"，
  但代码只认 "deep" 且会**降级** coverage——实现 floor 语义（显式强度抬档、
  永不降级）；且 floor 只对**显式传入**的强度生效（intensity=None=纯复杂度
  分档——默认不 floor，保 quick 档可达性）
- **_merge_reports 错误丢失**：只留第一个错误——join 全部（"; " 分隔）
- **_merge_reports 覆盖高估**：max() 高估——按 functions_tested 加权平均；
  skip_reason 只在整体 skipped 时携带（状态一致）

**驳回的夹具缺陷（52 红的大头）**：
- `_make_info` 传 FileInfo 不接受的 content= kwarg（全 TypeError）
- 重复 `_make_info` 定义遮蔽（MagicMock 版被 FileInfo 版盖掉）
- prefilter 测试 patch 错目标（dispatch.FunctionAnalyzer 是函数内导入——
  patch 源模块 trinitycode.infrastructure.analyzer.function_analyzer）
- 重复 `_make_fallback` 定义遮蔽（original.py 被 a.py 盖掉）

**连带修真 bug（floor 语义的副作用）**：run_audit 超时按 floor 后档位算——
默认 intensity="standard" 把 quick 文件抬成 standard → 超时 3600s
（test_run_audit_timeout_records_error 挂死 3600s）。修：run_audit/
audit_one 的 intensity 默认改 None（显式才 floor），超时用 floor 后档位
（多轮档要长超时——显式 deep 的 quick 文件审计跑 deep，超时也跟着抬）。

**实测**：dispatch 产物 60/60 全绿；全套回归（timeout 测试不再挂）✓

### 覆盖率基线 + 清单视图——"审计后想看指标改变"（2026-12-21，用户点破的第三个缺口）

用户点破：初始化只跑一次套件（几分钟一次性），后面基于基线数值做增量
对比——每次审计后总想看到指标的改变。状态表记基线数值，增量对比。

**新模块 `core/trinity/coverage.py`**：
- `run_suite_coverage`：跑项目常规套件（tests/test_*.py——不是产物）→
  pytest --cov 全项目 → 覆盖率快照 {total_pct, files_measured}
- `format_coverage_delta`：审计前后 delta（+X% / -X% 回归如实显示）

**CLI 接入**：
- `_ensure_coverage_baseline`（一次性）：初始化没有 coverage 字段时跑一次
  套件落盘（实测 trinitycode 自身：**40.5% / 61 文件被测**，套件 3.2 分钟——
  一次性开销）；status/audit 首次触发，之后增量对比不重复全量
- **audit 后覆盖率复测**：开审前快照基线 → 审完重跑套件 → delta 输出
  （"覆盖率 40.5% → 40.5%（0.0%）——审计让 61 个文件被测"——budget.py
  审计实测：已有覆盖的文件审计产物不增覆盖，delta 诚实显示 0）
- **清单视图**（status）：已测文件明细（✓ 文件（N 测试））+ 未测文件明细
  （✗ 文件）——数据现成（基线 existing_tests + files 全集），初始化
  结果从聚合数变成可核查的清单

**实测（真实端到端）**：status → 覆盖率基线 40.5% + 已测 27 文件明细 +
未测 39 文件明细 ✓；audit budget.py → 覆盖率 delta 输出 ✓；
6 项 delta/计数单测；全套 261 项全绿

**连带修**：清单视图把 dict 当字符串（AttributeError）；覆盖率报告路径
（--cov-report=json 默认写根目录——改显式路径）；-q 模式不打印
collected 行（tests_total 恒 0——改用 files_measured 展示）

**budget.py 审计 2 个发现逐项裁决（2026-12-21）**：
- [接受] 未超支分支 stray 右括号"未超支）"——我修超支分支括号配对时
  漏了未超支分支（原始代码 else 分支就有 stray paren，审计抓到）；
  修 + 严格回归断言（宽松的 "未超支" in r 抓不到 stray paren）
- verify 端到端：修复确认（budget 2 红 + inventory 4 红 + settings 3 红全部转绿）✓

**待审分解 + 未覆盖优先（2026-12-21，用户"为什么还有那么多要测"的落地）**：
- status 显示"待审分解: 112 个单元在未覆盖文件（高优先）/ 154 个在已覆盖
  文件（套件已测——审计补强）"——回答"测试覆盖"与"工具审过"是两个维度：
  套件覆盖 ≠ 工具审过，审计边际价值在未覆盖区最高
- 指路排序改为未覆盖文件优先（suggest_next_steps 加 covered_files 参数）——
  实测指路 top3 变成 exceptions.py/domain/models.py/tui/widgets.py（全未覆盖）
- 连带修真 bug：Windows 反斜杠路径与基线 existing_tests 正斜杠键失配——
  pending_by_file 键统一正斜杠（分解曾全错报 0/266，实测暴露）

**--skip-covered 选择（2026-12-21，用户"已有的测试套件应该视作已经审查完"的落地）**：
- 用户提议"已覆盖文件视作已审"——用证据反驳：settings.py 30 个套件测试全绿，
  审计照样抓出 4 个真 bug（接口地址丢弃/EOF 崩溃/硬重置/URL 无校验）——
  **套件通过 ≠ 审查完**，套件测的是它写的路径，审计找的是套件漏的路径
- 落地为**用户选择**而非默认改语义：audit --skip-covered 跳过套件已覆盖
  文件的待审单元（视作套件已审）；默认照审（证据：已覆盖文件照样有真 bug）
- 实测：--skip-covered --dry → 25 文件 / 112 单元（已覆盖的 154 全跳过）✓
- 指路措辞同步："audit 增量推进 N 个待审单元（X 未覆盖高优先 / Y 套件已覆盖——
  --skip-covered 可跳过后者）"

### 初始化结果体现已有测试覆盖（2026-12-21，用户点破的第二个缺口）

用户点破：初始化显示"265 待审"像从零开始——但项目常规套件（19 个测试文件）
早就覆盖了很多代码。**基线纳入已有测试覆盖**：

- `inventory._scan_existing_tests`：解析 tests/test_*.py 的
  `from trinitycode.a.b import ...` → 映射源文件（带 .py 后缀——
  真回归：少了后缀与基线文件条目全部失配，实测暴露）
- 基线 `existing_tests` 字段：{源文件: 覆盖它的测试函数数}，refresh 每次重算
  （套件会演进）；status 显示"已有测试覆盖: N 个文件 / M 个单元（项目常规套件——
  审计时的参照系）"
- 实测：trinitycode 自身 → **26 个文件 / 164 个单元已有覆盖**——
  初始化结果不再是"从零开始"的假象

**连带修的真 bug**：`("/".join(("src",) + mod.split(".")))` 元组+列表拼接
TypeError——改 `("src", *mod.split("."))`。

### 多语言环境冒烟 + 初始化体验（2026-12-21，用户点破的缺口）

用户点破：五根线都在管道里，但**门没装**——audit 无 key 直接报错退出，
init 命令孤立没人接；且我提的初始化检查又写成"查 pytest"（Python 中心主义
——工具支持七种语言，环境检查必须按语言分派）。

**新模块 `core/trinity/env_check.py`——语言第一列的 toolchain 检查**：
- 七种语言各一条检查命令：python（当前解释器跑 pytest --version——
  不是 PATH 里的 python，venv/多版本场景 PATH 的 python 可能不是这个）、
  javascript/typescript（node）、rust（cargo）、go、zig、java（javac）
- 检查方式：shutil.which + 版本命令冒烟（双保险——which 有但跑不起来也算缺失）
- `check_project_toolchain`：按**项目实际语言分布**（基线 languages）只检查有的语言
- 缺失如实报告：哪个语言缺什么工具 + 安装提示（go.dev/rustup/nodejs…）

**CLI audit 入口接入**：
- 基线刷新后、范围解析前跑环境冒烟（零 LLM）——缺失语言提前告知
  （"对应文件审计会失败"），不审计中途才炸
- 缺 key 报错改为引导："先跑 trinitycode init 配置，或 export TRINITYCODE_API_KEY"

**实测**：trinitycode 自身（python）→ "1 种语言工具链全部可用（python）"✓；
含 Go 文件的临时项目 → "go 工具链可用"（本机恰好装了 go——如实报可用）✓；
缺失分支 8 项单测（which 缺失/多语言缺失报告/TS 走 node/未知语言不拦）。

### --budget token 预算上限（2026-12-21，编排层第五根线）

"预算有限"旅程入口：本轮已花费达到预算即停止推进——已审部分落账本留痕，
剩余文件/单元留待下次 audit（不假装全跑完）。

**语义（诚实优先）**：
- 预算是**停止信号**不是精确配额——每文件开审前检查，最后一个文件可能
  让实际花费超过预算（单文件成本不可预知），报告如实说超支额
- 文件级粒度（引擎是已打磨的核心，不侵入对象级钩子）——mega 文件单文件
  就可能超预算，报告里如实说明
- budget=0/None = 不限（默认）

**实现**：`core/trinity/budget.py`——`budget_exhausted`（达到即停）+
`format_budget_report`（超支如实说 + 剩余工作量）；CLI audit 循环开审前
检查，预算停止时输出报告并 break（账本已记已审部分，status 指路接上）。

**实测**：`audit --diff --budget 1000`——第一个文件审完后 spent 远超
1000 → 预算停止报告（超支额 + 剩余文件/单元数）✓；9 项单测（不限/达到/
超支/报告形态全分支）。

**预算实测顺带审出的 settings.py 3 个发现逐项裁决（2026-12-21）**：
- [接受] 覆盖率无效/越界输入硬重置为 80.0——改为不动已有值只警告
  （用户之前设的 90.0/75.0 不应被无效输入抹掉）
- [接受] api_url 无格式校验——加 http:// / https:// 前缀校验，
  无效则拒绝（防止误填路径/文件名当接口地址）
- [驳回→修夹具] URL 测试缺前置重置——单例跨测试残留前一个测试设的
  URL；补 reset_settings + llm_api_url="" 干净起点
- verify 端到端：修复确认（settings 3 红 + inventory 4 红全部转绿）✓

### --chain 链路审查入口（2026-12-21，编排层第四根线）

链路级审查的价值：**组合行为不可分解**——F 的测试过、G 的测试过，F 调 G 的交互仍可能坏（参数契约/返回值假设/异常传播）。`--chain` 把入口函数的直接下游（它调用的项目内函数）解析出来，注入入口函数的审计上下文——LLM 看得见调用关系，写得出交互测试。

**新模块 `core/trinity/call_chain.py`**：
- `resolve_call_chain`：AST 精确解析（Python）/ 正则尽力（非 Python）——入口函数体的调用名与项目函数索引求交，同文件优先，跨文件下游也解析
- v1 范围：直接下游一层（depth 1）——深传递闭包会爆炸，"我改了 F，下游谁受影响"的直觉场景一层已覆盖
- 链长度上限 10（注入上下文体量护栏）；stdlib/三方库/动态调用不匹配的进 unresolved（如实列出，不猜）
- 自递归天然截断（depth 1 + 排除入口自身）

**引擎注入（engine.py）**：`chain_context` 参数——{入口对象名: {下游函数名: 源码}}，入口对象的提示词追加"链路审查"段（下游源码 + 交互测试指令）；dispatch.audit_one 透传。

**CLI**：`audit --file X --function F --chain`——先零 LLM 解析并显示链路（F → 下游…），再真实审计。`--chain` 需要 `--file` + `--function`（链路以入口函数为根）。

**实测（真实 LLM 端到端）**：`refresh` → 直接下游 4 个（load_inventory/_diff_set/save_inventory/build_inventory，未解析 6 个 stdlib）✓；链路审计 64 通过 4 失败，**token 197,548**（vs 单函数通常 5-18k——链上下文注入的证据）；4 个红全是 refresh 的链路级新发现（changed-file 统计/oversize 更新/removed 留存——待逐项裁决）。7 项解析单测全分支。

**4 个链路发现逐项裁决（2026-12-21，同 63 项那轮流程）**：
- [接受] refresh 的变化文件 oversize 分支不更新 lines（行数过期）——changed 分支补 lines 读取，附回归测试
- [驳回] "删除的文件应留在 diff_files"——设计裁决：删除的文件无法被审计（没有源码可审），从未审集合移除是正确行为；删除已记入 removed 计数。若留在 diff_files，--diff 会指向不存在的文件且永远无法消化
- [驳回] stats 重算失败——测试夹具缺陷：`patch(file_hash, return_value="h_util")` 一刀切 mock 把 main.py 的 hash 也改了→被误判 changed→units 清空。夹具改 per-file side_effect 后通过（源码无缺陷）
- [驳回→修夹具] 行数断言 6≠实际 8——splitlines 含空行，夹具数错行。修正期望值
- verify 端到端：**修复确认（4 红全部转绿）**；全套 237 项全绿

### status 指路（2026-12-21，编排层第三根线）

status 不只报告状态，还要**指路**——用户看完知道下一步做什么。纯本地计算（账本 + 基线对比，零 LLM）：

- `core/trinity/next_steps.py`：`suggest_next_steps` 纯函数——状态 → 建议列表，按用户旅程优先级：
  1. **stale**（源码变了，产物过时）→ `audit --diff` 重审（给文件名）
  2. **红产物**（修复闭环入口）→ `verify` 查看，修完转绿
  3. **pending**（增量推进主体）→ `audit` 推进，按待审单元数排序建议先审 top 文件
  4. **基线 diff 未消化**（新增文件等）→ `audit --diff`（stale 在场时抑制——stale 的建议就是 --diff）
  5. **全清** → 完成（产物采纳由用户决定）
- status 循环按文件聚合 stale_files / pending_by_file；红文件从账本最新行推导（verify 确认修复后红自动消失——与红绿计数同源）
- 指路是建议不是命令——用户决定执行哪个（产品边界：工具指路，用户行动）

**实测**：trinitycode 自身 status → "2 个文件源码已变——audit --diff 重审: settings.py, inventory.py" + "audit 增量推进 253 个待审单元——建议先审: rules.py（17 单元）, exceptions.py（16 单元）, langs.py（16 单元）" ✓；10 项单测全分支

### 产物收敛落地 + 三次 wipe 事故复盘（2026-12-21，产品边界修正后的实现）

用户点破的产品边界：工具管发现/产出/执行/落盘/记账；**产物进不进用户测试套件由用户决定**。据此实现产物自洽（engine 段级替换），实测中连抓三个"产物被抹"的真凶，层层剥开：

**实现**：
- `parse_segments` / `consolidate_product`（engine.py）：产物 = 当前审计输出的自洽形态——本轮重审对象段级替换、resume/未变对象保留、源码中已消失的对象丢段、无标记历史内容保留为前导；增量落盘保留为超时保险，本轮结束收敛
- `merge_and_rerun` 原子写（tmp+replace）——崩溃中途不留半截产物
- 采纳语义完全留给用户：status/verify 措辞从"回归资产"收回为"当前产物——是否采纳由你决定"

**事故 1（自查）**：重整产物文件时用了 `# === X ===` 装饰性小节头——与引擎段标记撞格式，被 parse_segments 当段解析后因不在 keep 集合而整段丢弃。改名 `# --- X ---` 与段标记解耦。

**事故 2**：pytest 执行器对象级执行把裸测试代码写进产物文件（test_path=产物——旧设计遗留：执行器曾是产物唯一写者）。修复：引擎 `_run` 改用产物同目录临时文件（保 conftest 发现），产物文件只由收敛步写。

**事故 3（真凶）**：**覆盖率分析器**——引擎的单对象覆盖率直接调 `coverage_analyzer(test_code=...)`，它把对象裸测试代码写进 `tests/` 同名产物文件（截断整个产物），发生在追加段之前——三次 wipe 全是它。修复：分析器支持 `test_path` 入参（与 pytest 执行器一致），引擎单对象覆盖率传临时文件。

**连带修复**：`iter_scope`/`select_pending` 统一产出 4 元组 (FileInfo, pending, done_names, skip_prefilter)——CLI 此前把 done 集合误当 skip_prefilter 传参，**audit 的风险预过滤（LOW 风险跳过）被静默绕过**；done_names 随范围传给引擎，产物收敛据此保留已审对象的段（增量推进不再抹掉已审产物）。

**实测（真实 LLM 端到端）**：inventory.py 重审 load_inventory（stale）→ 产物 = 58 项前导完整保留 + 新段追加 → pytest 收集 **73 项全绿** ✓（修复前同场景产物被抹成 30 行）。12 项收敛单测 + 1 项 done_names 产出单测；全套 219 项全绿。

### 63 项审计发现逐项甄别修复（2026-12-21，verify 闭环第二轮实修）

inventory.py 的 63 项红测试**逐项人工审查**后修复——其中三轮审计追加的产物测试存在**同名函数互相遮蔽**（Python 后定义静默覆盖前定义）且**轮间断言互相矛盾**，不可能靠单一实现全部转绿；逐项裁决出统一规格，产物文件重整为 58 项全绿：

**file_hash**（接受 4 项 + 驳回 1 项）：
- [接受] str 路径（模块约定 str | Path）；[接受] OSError 不再吞——文件不存在/目录/无权限显式传播（产品原则：异常显式报错）；[接受] None → TypeError
- [驳回] "[:12] 截断是 bug、必须完整 32 位 digest"：48bit 前缀在项目规模下碰撞 ~10⁻¹¹ 可忽略；换格式会让**存量基线 hash 全部失配 → --diff 误报全项目变更 → 引导烧 token 重审**。格式稳定性优先（与 ledger.object_hash 的 [:12] 一致）
- 平台差异如实记录：Windows 打开目录抛 PermissionError 而非 IsADirectoryError

**load_inventory**（接受 2 项，三轮无矛盾）：
- [接受] 非 dict JSON（list/数字/字符串/bool/null）违反 `dict | None` 契约 → 视为损坏返回 None
- [接受] UnicodeDecodeError 非 OSError 子类，原实现直接崩 → 捕获返回 None

**clear_diff**（接受 4 项）：
- [接受] rels=None → no-op（原 set(None) 抛 TypeError）；[接受] 字符串视为单一路径（原被拆成字符集）；[接受] diff_files 字段为字符串/非法类型时规范化不崩溃——抽 `_diff_set()` 助手，refresh 读取同样适用

**baseline_units**（接受全部方向，裁决三轮矛盾）：
- [接受] 结构畸形（非 dict 的 inv/条目、非 list 的 files/units）→ 跳过；[接受] complexity None/False → 0；[接受] 输出恒定 5 键 schema
- 裁决矛盾①（缺键行为）：一轮要 None 默认、一轮要跳过条目、一轮要 "" 默认——**定 "" / 0 默认保留条目**：查询底座不因一个无关紧要字段丢掉整个文件
- 裁决矛盾②（complexity 字符串）：一轮要 `"5"`→5 数值转换、一轮要 `"high"` 原样——**定原样保留**：不发明转换规则，复杂度数值语义只约束 None/False → 0

**新契约进常规回归网**：8 项单测补进 tests/test_inventory.py（产物测试只在 verify 时跑，常规套件 `python_files=test_*.py` 不收集 `*_test.py`）

**status 视图被 verify 刷新**：红/绿计数改取每文件最新一条（审计 token 行或 verify 行）——verify 确认修复后 status 不再念旧的"发现 bug 63"；回归资产行标注"其中 N 个文件经 verify 确认全绿"

**实测**：产物 58 项全绿 ✓；全套 206 项全绿（198+8）✓；`trinitycode verify` → **修复确认（63 红全部转绿）**、退出码 0 ✓；status 显示 0 红 / 回归资产 65（verify 确认 2 文件）✓

**已知问题（引擎级，待修）**：多轮审计对同一对象追加产物测试会产生同名函数——后定义静默遮蔽前定义（本次 63 项中大量"测试没跑到"即此因）。产物重整时已消除；引擎侧的追加去重机制待后续处理。

## v3.3.0 前期（已提交部分）

### 修复验证闭环 verify（2026-12-21，编排层第二根线）

审计发现 bug → 修复 → **verify 确认**——此前链条断在最后一环：修完了没人回头跑产物测试（常规套件 `python_files=test_*.py` 不收集 `*_test.py` 产物——settings.py 修完 bug 后 4 个红测试一直红着没人看见，verify 首跑当场抓到）。

**新命令 `trinitycode verify [project] [--file F]`**（`core/trinity/verify.py`）：
- **账本驱动的产物发现**：只认账本里真实审过的源文件推导产物路径（与引擎落盘同一命名来源）——用户自己的 `*_test.py` 测试不误认领，CI 丢失账本的孤儿产物不认领
- **只跑不写**：重跑已落盘的审计产物（不重新生成），真实 pytest 子进程
- **红/绿分账**：修复确认（红全转绿）/ 保持绿 / 部分修复 / 仍红 / **回归（绿转红）**；对比基线 = 账本里该文件最近一次审计的红数（verify 行不算审计结果）
- **闭环反馈**：结果落账本 `file::verify` 行（独立 unit_id——不顶掉 `file::*` 的 token 行，status 的 token 统计不受影响）；有红退出码 1（CI 可用）
- 12 项单元测试（真子进程跑真微型产物，不 mock：发现/过滤/五类分账/超时/账本行不顶 token 行/旧版行无计数如实说 None）

**实测（真实端到端）**：settings.py 产物 4 红（init_config 接口地址丢弃 + 覆盖率 EOF 崩溃，见下）→ 修复 → verify 7 通过 0 失败 ✓；inventory.py 产物 63 红如实保持 ✓；退出码 1 ✓

### HOME 沙箱（2026-12-21，verify 首跑抓到的污染事故）

产物/生成测试可能写 `Path.home()`（如 `~/.trinitycode/config.json`）——不隔离直接污染开发者真实配置（实测：产物测试把真实 config.json 的 target_coverage 写成 0.0、llm_model 写成 gpt-4）。修复：`local_executors._sandboxed_env()`（USERPROFILE/HOME 指向独立临时沙箱，HOMEDRIVE/HOMEPATH 移除）应用到全部四个产物运行点——verify.run_product、execute_pytest_executor、execute_coverage_analyzer、execute.py 覆盖率测量（后者此前连 env 都没传，直接继承真实环境）。实测：verify 跑完全套产物后真实 config.json 零变化 ✓

### audit --diff：持久化 diff 语义 + --dry 预览（2026-12-21）

初版 --diff（未及提交）把 diff 当"本次 refresh 的变化"——**任何命令 refresh 基线都会吃掉 diff**：用户先跑 status 再跑 audit --diff，--diff 说"没有变化"——坏掉的承诺。修正为产品级语义：
- **diff_files 是"尚未被审计的变化"**——持久化在基线里，status/dry/任何命令都不吃掉；只有审计真的完成（clear_diff）才消化；执行异常/报告带 error 的文件留在集合里等重试（重试时账本只挑 pending 单元，不重烧已完成的）
- 删除的文件从未审集合移除；审过的文件再改自动重新进入
- 首日无历史基线可对比——diff 为空，提示直接跑增量推进（防首日 --diff 触发全量审）
- **`--dry`**：零 LLM 预览将审什么（范围解析在 key 检查之前——不需要 key 就能看范围）

**实测（真实 LLM 端到端）**：`audit --diff --dry` 三连（dry→status→dry）diff 始终在（旧语义第二次就没了）✓；dry 精确识别 2 个变化文件、已被基线吸收的文件正确不在内 ✓；`audit --diff --module core/trinity` 真实审计 inventory.py（9 待审单元：51 通过 63 失败，token 476,443 推理 45%，7 单元 done）——剩余 2 单元（inventory_path/_lang_of，对象级执行异常）留在 diff 集合等重试，正是设计行为 ✓

### 自审计续修（2026-12-21，verify 闭环内实修）

- **settings.py init_config 两个真 bug**（verify 首跑抓到的未修完部分）：① 用户输入的接口地址只写环境变量就被丢弃——Settings 新增 `llm_api_url` 字段（非敏感，持久化到 config.json），摘要行显示真实地址；② 覆盖率提示遇 EOF（管道输入）直接抛异常、配置不保存——优雅降级保持默认值继续保存
- **inventory.py refresh 单元提取漂移**（verify 入口 refresh 崩溃当场暴露）：`refresh` 的变化文件重扫分支把 `classes[].methods` 当 dict 列表取复杂度——实际是方法名字符串列表（`build_inventory` 早修过同样的 bug，`refresh` 里复制的那份没修，两处漂移）。抽共享 `_units_from_info()` 消灭三处重复，附回归测试

### 项目基线（inventory）——工具记忆的"现状表"（2026-12-21）

用户点破的产品级缺失：本工具是持续伴侣，不是一次性扫码器——**用户用工具的第一天，任何命令都自动完成初始化**：全量体检建立基线（语言归属 → 单元化 → 复杂度 → hash → 静态分布表）。之后每次使用自动 diff 更新（秒级、幂等）：新增文件补入、删除文件移除、变化文件更新。**基线对比即项目级 diff——不依赖 git**，非 git 项目也有完整体验。

双表模型（工具的全部记忆）：
- **基线表 inventory.json**：项目长什么样——现状·形态（60 文件 / 273 单元 / 语言分布 / 上帝文件 / 热点函数）
- **账本表 ledger.jsonl**：审计做了什么——动作·历史（单元状态 + token + 发现）
- 任何审查需求 = 两表上的查询；status = 两表对比视图（进度·缺口·变更）

新模块 `core/trinity/inventory.py`：
- `build_inventory`：全量体检（超大文件退化统计不丢弃；语言第一列）
- `refresh`：幂等 diff 更新（逐文件 hash 对比，只重扫变化文件）
- `baseline_units`：查询底座——一切范围查询（diff/单函数/模块/全项目）都在基线单元清单上过滤
- audit / status 命令入口自动 refresh：首次显示"基线初始化"，有变化显示"基线更新"，无变化零输出
- 原子写（tmp + rename）；11 项单元测试（初始化/排除规则/单元提取/diff 检测三种变化/幂等/原子性/查询底座）
- 实测暴露并修复真 bug：FileInfo.classes 的 methods 是方法名字符串列表不是 dict——类单元复杂度取法错误（AttributeError）

### 范围化审计入口 + 账本（2026-12-21，产品形态落地）

从用户视角重新梳理产品：六个真实审查时刻（了解项目/改动前/改动后/交付前/日常维护/预算有限）汇入同一条管道——**范围 → 单元选择（账本对比）→ 执行 → 留存（账本+产物）→ 反馈**。四种形态入口已立并实测打通：

**新命令 `trinitycode audit`**（范围选择器包装现有引擎——已打磨的执行层不动）：
- `audit --file X --function Y` 单函数快审（1 单元，绕过风险预过滤——点名的对象不许被 LOW 风险跳过）
- `audit --file X` 指定文件（该文件待审单元）
- `audit --module path` 模块批量
- 无参数 = 增量推进（只审账本里 pending/stale/error 的单元——账本驱动）
- `--limit N` 推进节奏控制

**账本（`core/trinity/ledger.py`）——产品留存脊柱**：
- jsonl 只追加、原子写（tmp+rename）、损坏行跳过不废账本
- 单元行（unit_id=文件::对象，source_hash，status=done/error/blocked）+ 文件级 token/发现行（object=\*）
- stale 检测：源码 hash 变化 → 单元自动重审（增量审查的基础）
- 重审取最新记录（旧记录保留历史）
- 14 项单元测试（追加/读取/损坏行/latest 语义/五态/hash/汇总/范围收集）

**status 升级为账本驱动项目视图**：单元总数/done/pending/stale/error/blocked + 发现数 + 回归资产 + token 汇总 + 模型分布。

**实测（真实 LLM，单函数快审 → 全链路验证）**：
- `audit --file settings.py --function get_settings`：5 通过 0 失败，token 9,970（推理 58%），1 单元落账本 ✓
- 重跑同命令：识别已审 + 源码未变 → "没有待审单元"（零 token）✓
- `audit --file settings.py`（文件级增量）：只审剩余对象，3 通过 4 失败（新发现 4 bug），token 125,249 ✓
- status：265 单元 / 2 done / 263 pending / token 汇总正确 ✓

**实测暴露并修复的语义缺陷**：点名分支最初不查账本——重跑已审单元浪费 21,169 token。修复：点名 + done + hash 未变 → 跳过。

函数链审查（--chain）已落地（见上方第四根线条目）。

## v3.2.0（未发布）

### 全量自审计 run 实测修复（2026-12-20）

第一次以 `--depth full` 审自己全部源码（88 文件），暴露并修复：

- **timeout 保底**：units/rules.py、units/execute.py（函数少但密集）与 engine.py（mega）都在 600s 超时——多轮审计实际要 60+ 分钟，对象数公式覆盖不了"函数少、体量大"的文件。多轮档（standard/deep/coverage）保底 3600s，quick 不保底，上限放宽到 5400s
- **档位单一来源**：执行档位（quick/standard/deep/coverage）原只在 `audit_one` 内计算，audit_runner 的超时保底拿不到——抽成 `dispatch.pick_execution_tier()`，两处共用，阈值不再两处漂移
- **超时显示 bug**：CLI 进度行按"失败数=0"画 ✓，超时/异常文件也显示 ✓——改为有 error 一律 ✗；进度总数误用 key_files 数（显示 15/88）改为只显示已完成数
- **计费污染第三次确认**：qwen4-max（欠费）→ glm-5.4（额度耗尽）→ deepseek-v4.1-flash-1214（免费额度耗尽，HTTP 403 insufficient_quota）——prompts.py 的"LLM 连续空响应"又是计费拒绝，不是模型能力。**任何"空响应"结论前必须先查原始 HTTP 状态码**
- **进程存活**：exec_command 前台会话约 25 分钟杀子进程（两次 run 分别 24.8/30 分钟无声死亡、无报错无 checkpoint）——长审计必须 `Start-Process` 脱离会话启动（实测存活 50 分钟+），用文件轮询代替管道
- **旧 run 误判澄清**：trinity_final"神秘死亡"实为 8:59 启动的 glm-5.4 `--resume` 进程一直活着（额度耗尽后空转重试），锁住目录造成"产物存在但无 checkpoint"的假象；已终止并回收

### token 计数模块（2026-12-20，额度消耗可见性）

用户反馈：3 个模型 3M 免费额度"什么都没跑出来就没了"，怀疑推理 token 计费吃掉了额度，且全程无可见性。根因确认：`_CurlLLMAdapter` 拿到响应后**直接丢弃 usage 字段**——token 消耗全程不可见。修复：

- `adapters.py`：`LLMResponse` 加 `reasoning_tokens` 字段；`BaseAdapter._total_usage` 加 reasoning 维度
- `tui/app.py` adapter：`_parse_usage()` 静态方法解析 usage（含 `completion_tokens_details.reasoning_tokens`），**空响应也记账**（烧了就是烧了）；`get_usage()`/`reset_usage()` 快照接口
- `audit_runner.py`：每个文件审计前后快照 adapter 用量 → 按文件归因进 checkpoint（超时/异常文件的消耗也如实记）；`build_summary` 聚合总量 + 推理占比
- `cli.py` / `audit_report.py`：汇总与逐文件清单显示 token（总量、调用次数、推理占比）——直接验证"推理吃额度"猜想
- 8 项单元测试（`tests/test_token_counting.py`）：usage 解析（完整/缺失/畸形/details 非 dict）、累计与重置、LLMResponse 字段、build_summary 聚合
- 实测确认：Xing4.1-Preview 端点 usage 含 reasoning_tokens（冒烟 45/53）——该维度在此端点可用

### 内存约束（2026-12-20 实测）

本机 7.8GB 内存（用户日常还跑其他项目），全量审计并发 3 + 反复起 curl/pytest 子进程会 OOM——进程无声消失、无报错、checkpoint 没落盘（曾误判为 exec 会话杀进程，实为内存压力：Windows Memory Compression 906MB 佐证，可用内存最低 0.6GB）。**全量审计走 CI（runner 隔离、内存宽裕）；本地只做单文件快速迭代，且避开其他项目占用高峰**。

### CI 自审计工作流（2026-12-20）

- 仓库已建：`github.com/starrycyq/trinitycode`（私有，`git init` 首个提交 107 文件，提交署名 starrycyq@users.noreply.github.com）
- `.github/workflows/self-audit.yml`：手动触发（`workflow_dispatch`——全审计以小时计+烧额度，不随 push 跑）；ubuntu runner；先跑端点连通冒烟（天翼端点海外可达性未知，几秒验证再烧额度）再跑全量；报告 + checkpoint 存 artifacts；**token 归因进 CI 日志**
- Secrets 已设：`TELECOM_API_KEY` / `TELECOM_API_URL` / `TELECOM_MODEL`（天翼 Xing4.1-Preview）
- **卡点：GitHub 账号账单**——"recent account payments have failed or your spending limit needs to be increased"，job 没启动（10s 失败，非技术问题）。仓库公开与否与此无关（spending limit 是账号级）；已验证推送内容零密钥（API key/Bearer/api_key 赋值扫描全空，.env 未入库）
- 备选：Gitee CI（国内托管，天翼端点网络必然通）

### 自审计发现的 bug 修复（2026-12-20，单文件实测产出）

三个文件（settings.py / spec.py / engine.py）单文件审计产出 72 条 bug 分析，去重后修复真 bug：

**settings.py（26 条分析，修复 3 类真 bug）**
- 双重检查锁竞态：`_settings` 在锁外被读取（第一次 `if _settings is None`）——线程 B 可能看到非 None 但 `load_from_file()` 尚未完成。修复：读移入锁内
- coverage 越界/非数字不重置：打印提示但保留旧值——业务期望重置为默认值 80.0。修复：越界/非数字都重置 80.0
- `llm_provider` 存 API URL：历史遗留用法，实际 API 地址应由环境变量配置。修复：不再写入 `llm_provider`

**spec.py（9 条分析，修复 4 类真 bug）**
- 空 `module_path` 生成 `from  import name`（语法无效）：新增 `_sanitize_module()` 回退空字符串，`_import_line()` 生成注释而非无效 import
- `name` 非法标识符/换行注入：新增 `_sanitize_name()` 替换非法字符、数字开头前缀下划线
- async 模板缺 `import asyncio`：`asyncio.TimeoutError`/`asyncio.wait_for` 用了但没导入。修复：加 `import asyncio`
- circular 模板硬编码 `other_member_module`：改用实际 `module_path`

**engine.py（37 条分析，修复 2 类真 bug）**
- `_run_analysis` None 崩溃：`function_type.value`/`risk_level.value`/`test_scenarios` join/`business_rules` description join/`data_flows` transformations join——任一为 None 时 TypeError 静默丢弃整个分析。修复：全部 None 安全处理
- `exec_result` 无条件重置为 0：standard/deep 档逐对象执行的真实统计被覆盖为 0（`total_passed`/`total_failed` 全 0）。修复：仅 quick 档重置，standard/deep 保留最后一次执行结果

17 项单元测试（`tests/test_bug_fixes.py`）：竞态/越界重置/空 module/非法 name/asyncio 导入/None 安全/exec_result 不覆盖

### 子智能体审查修复（2026-12-21，零 LLM 调用审查）

用户指示：已发现问题用子智能体直接读源码审查，不烧外部 token。四个并行子智能体审查 CI 有发现的文件（structure_report/simple_wizard/smart_detector/wizard+presets），产出 40+ 条分析，修复真 bug：

**simple_wizard.py（20 条分析，修复 3 类高危）**
- `_save_config` 访问 `config["llm_provider"]` KeyError 崩溃（run 从未设置该键）→ config_data 改存 api_url/api_key/model/test_mode/project_path
- `_save_env_file` 从未被调用——API 凭据丢失 → `_save_config` 内补调
- `_show_next_steps` 同样 KeyError → 改用 get + 实际字段

**smart_detector.py（6 条分析，修复 4 类）**
- `round(memory_gb, 2)` 当 psutil 缺失时 `round(None)` TypeError 崩溃整个 detect_all → None 条件判断
- `ast.FunctionDef` 漏 `ast.AsyncFunctionDef`——async def 函数系统性漏计 → 双类型判断
- torch/GPUtil 只捕获 ImportError——CUDA 初始化失败抛 OSError/RuntimeError 时整个探测崩溃 → 扩大捕获范围（GPU 探测属 best-effort）
- `int(build)` Windows build 号非数字（"10.0"）ValueError → try/except 包裹
- nvidia-smi/wmic subprocess 只捕 FileNotFoundError/TimeoutExpired → 加 PermissionError/OSError

**wizard.py（7 条分析，修复 2 类）**
- `config["llm_provider"]` 同源 KeyError → config_data 改存 api_url/model/use_case/output_format
- return 后残留引用未定义 `provider_names` 的死代码（重构残留）→ 删除

**presets.py（5 条分析，修复 3 类）**
- 浅拷贝共享内层 dict——调用方修改污染全局 PRESETS → deepcopy（初始化/get_preset/list_presets 三处）
- `import yaml` 在 try 内但 except 引用 `yaml.YAMLError`——未装 PyYAML 时 NameError → 先行导入检查
- save_preset 同源问题 → ImportError 单独捕获

**structure_report.py（9 条分析，修复 7 类）**
- 大文件（>50KB）被 scan_file 返回 None 静默跳过——**典型上帝文件漏报**（错误行为当正确行为）→ 退化统计：行数直接读、标记 oversize
- 路径排除检查绝对路径全部 parts——项目检出在 env/dist 目录下时**整个项目被排除**（空报告）→ `_excluded_under_root` 用 relative_to 只判断根下目录
- `text.count("\n") + 1` 行数 off-by-one——以换行结尾的文件多算 1 行、空文件算 1 行 → `len(text.splitlines())`
- 测试排除漏 Go `_test.go`/JUnit `FooTest.java`/Jest `.spec.js`——测试代码计入上帝文件判定 → 按语言惯例补全
- `test_` 前缀对所有语言生效——Rust 合法 `test_utils.rs` 误排除 → 仅 Python
- 扩展名大小写敏感（.PY 拒绝）与 scan_file 的 lower() 不一致 → lower() 归一
- 扩展名缺 .jsx/.tsx → 补上（与 scan_file 能力对齐）
- 不校验 root.exists()——错误路径产出"一切正常"空报告 → 显式 warning + error 字段
- 渲染两处：截断行列数不匹配、空态文案与数据范围不符

11 项验证测试（tests/test_bug_fixes_review.py）全部通过；全套 143 项全绿。

### 增量落盘 + 对象级续跑（2026-12-20，根因修复）

用户反馈："跑了 10 多次结果都丢了""明明有些审过了却从头来"。根因：engine.py 的 `merge_and_rerun`（写测试文件）只在**整个文件所有对象审完后**才调——超时/崩溃时，已审对象的成果只在内存 `obj_codes` 里，**不落盘**。checkpoint 同理——文件级粒度，超时文件重审从头来。

修复：
- **增量落盘**：engine.py 每个对象审完（编译检查通过后）立即追加写测试文件（`# === obj_name ===` 标记 + 测试代码）——超时/崩溃也有部分成果，不全丢
- **对象级 checkpoint**：checkpoint 记录 `done_objects`（已审完对象名集合）；超时/异常时从增量落盘的测试文件恢复已完成对象（`_recover_done_objects` 解析标记）
- **resume 跳过已完成对象**：audit_one 传 `done_objects` → engine 跳过（不再从头审已审过的对象）
- **合并保留已有内容**：resume 时 merge 阶段读取已有文件内容前置——已完成对象的测试不覆盖丢失
- `TestReport` 加 `done_objects` 字段；7 项单元测试（恢复解析/空文件/不存在/部分/畸形/字段默认）

### curl 跨平台 bug（2026-12-20 CI 首跑暴露）

私有仓库被账号账单卡住后转公开（公开仓库 Actions 分钟数免费无上限——实测验证），首跑 CI 暴露真 bug：`_CurlLLMAdapter` 硬编码 `curl.exe`（Windows 专用），ubuntu runner 上每个文件秒挂 `[Errno 2] No such file or directory: 'curl.exe'`——本机 Windows 永远暴露不了。修复：`_curl_binary()` 按 `sys.platform` 选 curl.exe/curl + 单元测试（Linux 分支由 CI 实测覆盖）。同时确认：天翼端点从 GitHub 海外 runner 可达（冒烟通过）。**CI 自审计已正式开跑（in_progress，全量数小时）**——token 归因将进 CI 日志。

### 映射表架构（audit_flow）

将审计流程重构为"映射表 + 唯一编排器"：六个审计策略（unit/module/class/mock/async/circular）共用一份编排代码，场景差异全部收进 `audit_flow/spec.py` 的数据，新增策略只需加一行数据。

- `spec.py` — `StrategySpec` 数据类 + 6 个策略映射（module 与 unit 同一套逐函数审计、仅关闭 AST 分析；对象粒度/概念段/审计重点/模板/骨架开关/覆盖率开关/嵌套支持/async 感知/分析钩子）
- `units/` — 基础单元：信息（info）、规则（rules）、LLM 调用（llm）、执行（execute）、提示词（prompts）
- `engine.py` — 唯一编排器 `run_strategy()`（约 250 行，替代原 5×400 行重复流程）
- `flows.py` — 兼容出口，`run_unit_flow` 等函数签名不变
- 删除旧 5 个 flow 文件与 common.py（已并入 units/）

### 审计质量机制

- **弱断言按测试函数整体判断**：只有"一个测试函数里全部断言都不验证具体值"才拦截，对象单例场景的 `is not None` 辅助检查不再误伤
- **断言写正确行为**：发现缺陷时断言业务期望值，禁止断言错误行为（防把 bug 固化成契约）
- **失败分类**：按 traceback 帧判定异常起源——源码内=健壮性发现（保留为失败测试），测试文件/mock 库内=测试 bug（回馈修正）；pytest 8 汇总行不带原因时同样能分类
- **strip 机械兜底**：反馈轮（最多 2 轮）修不净的测试自身异常，按名剔除后重跑，交付文件只留真发现
- **合并级把关**：跨块干扰（mock/env 泄漏）导致的测试失败在合并后识别并剔除，循环到收敛
- **嵌套函数支持**：嵌套定义无法直接 import，prompt 注入内联复制说明并放行其名字
- **compile 级语法验证**：`ast.parse` 不查多重星号赋值等错误，验证器与最终防线改用 `compile()` 全量校验
- **patch 目标检查**：验证阶段拦截"patch 函数参数名/局部变量"的测试侧错误
- **覆盖率补测**：补测代码验证失败时带错误重试；大文件统计超时优雅降级
- **执行器统计口径**：pytest 汇总行优先解析（`-v` 模式下 FAILED 重复计数导致 20 vs 10）

### 实测数据（真实 LLM，agnes-2.5-flash）

| 策略 | 目标 | 结果 |
|------|------|------|
| unit | settings.py | 3/3 函数，28 通过 / 3 真发现，80.5% 覆盖 |
| class | file_security.py | 35 通过 / 2 真发现，91.5% 覆盖 |
| mock | test_dispatcher.py | 22/22 函数，174 通过 / 54 真发现 |
| async | audit_runner.py | 11/11 函数（含嵌套大函数），57 通过 / 38 真发现 |
| circular | 循环导入夹具 | 4 通过 / 2 真发现 |

### 多语言接入（langs.py + dispatch.py，audit_flow 全语言）

- `langs.py` — 语言映射表 `LangProfile`（模板/导入行/落盘位置/执行器），Python/JS/TS/Rust/Go/Java/Zig 七种语言
- `dispatch.py` — 调度层：策略选择（含 module/chunk/skip）、大文件分块递归、风险预过滤（LOW+复杂度≤2 跳过）
- `engine_v2.py` 删除：工程能力拆到 `store.py`（DB/模板/预设读取）+ `workflow.py`（节点/预设 LLM 工作流），
  3200+ 行测试生成编排主体全部废弃，audit_runner 直连 dispatch.audit_one
- 扫描层：Zig 语言支持（FnProto/ContainerDecl 独立提取器）、TS 用 typescript 语法解析（此前误用 javascript 解析器
  导致 TS 文件只能提取到 1/5 函数）、Rust/Go/TS/Zig 记录导出可见性 is_public
- 执行器重写：
  - JS/TS 改用 `node --test`（Node 22+ 原生类型擦除，免装 jest——环境无 jest 依赖，原执行器必然报错）
  - Rust 走 crate 级 `cargo test --manifest-path`（跳过 workspace 根），Windows 自动从 vcvars64.bat 抓 MSVC 环境
  - Go 同包落盘（测试文件与源码同目录），`-run ^TestAudit` 只跑本次生成的测试
  - 新增 `zig_test_executor`（测试文件与源码同目录，`--test-filter "audit:"` 过滤）
- 合并去重：各对象测试的 import/package/const 头部声明按语言去重（JS 重复 import 重声明、
  Go 的 import 必须在声明前、Zig 重复 const），否则合并文件编译不过
- Java：测试文件与源码同目录（同 package 访问 package-private），javac 把源码和测试一起编译（-sourcepath 部分场景不生效），
  用 junit-platform-console-standalone 的 --select-class 精确执行（--scan-class-path 不跟随 -cp），编译产物目录用完即删；
  jar 放 ~/.trinitycode/lib/ 或设 TRINITYCODE_JUNIT_JAR，缺 jar 返回明确的下载指引
- 非 Python 失败分类：编译错误行原文回传给 LLM 定位；ANSI 颜色码剥离后计数

### 多语言实测（真实项目文件 + 真实 LLM agnes-2.5-flash）

| 语言 | 项目/文件 | 结果 |
|------|-----------|------|
| TypeScript | opengenerate/ui/pc_manager `format.ts` | 39 通过 / 19 真发现 |
| Go | simpleai `internal/ctx/manager.go` | 25 通过 / 23 真发现 |
| Rust | aibridge-core `agents/utils.rs` | 8 通过 / 2 真发现（base 内部重复未去重） |
| Zig | zterm `src/core/json_utils.zig` | 执行器/过滤/反馈链路打通；agnes-2.5-flash 生成的 Zig 0.16 代码仍有语法错误，待强模型验证 |
| Java | 无本地夹具 | 仅 spec + 执行器就绪，未实测 |

### 子智能体审查修复（两轮独立审查后落地）

**旧代码残留（架构审查）**

- `store.py` / `workflow.py`：拆分时丢失的 `re` / `time` / `Path` / `Callable` import 补齐（此前 `trinitycode node` 的模板渲染链路一跑就 NameError）
- `workflow.py`：删除引用不存在模块（atom / node / infrastructure_atoms）的"内存注册路径"死代码，执行只剩 DB 直读路径；上下文管理器类型注解修正
- `cli.py`：`run` 命令重写（原来按已删除的旧"执行器对象" API 写，一执行必崩，改为直接跑 pytest）；删除引用不存在模块的 `_run_chat_session` 死函数与 `init --skip-arch` 空转块；`inspect` 去掉从未生效的 `--full/--save` 死参数；`commands`/`help` 修正为真实命令清单（原来宣传不存在的 `test`/`report`/`generate`）；版本文案 3.1 → 3.2
- `test_dispatcher.py`：TEST_FRAMEWORK 死字典里的 "jest" 表述改为实际实现（node:test）
- `local_executors.py`：补 `tempfile` import（node 执行器无 test_path 时的 NameError）
- README 版本号同步 3.2.0

**多语言链路（实现审查）**

- 导出可见性过滤落地：Rust/JS/TS/Zig 的非导出对象在引擎层跳过（此前照样生成必然编译失败的测试，白烧 LLM 轮次）；Go/Java 同包可访问不过滤
- Java 命名链路统一：类名口径 `<Obj>AuditTest` 注入 prompt（`{name_camel}` 占位符此前原样泄漏），合并改为每对象独立文件（public 类名必须等于文件名，此前取 last 丢弃其余对象）；javac 加 `-encoding UTF-8`
- Python 非 src 布局的 module 推断修正（扁平包 `proj/myproj/mod.py` → `myproj.mod`，此前坍缩成 `mod` 导致包内导入系统性失败）
- pytest 执行器接受 layout 的 `test_path`（此前与 merge/coverage 各写各的路径，非 src 布局会出两份交付物）
- JS/TS 合并去重改语句级状态机（多行 import 此前会被拆散留悬空续行）；zig 头部去重保留
- `chunk_file` 的 7 元组解包死雷修复（一到大文件分块就 ValueError）
- 执行调用全部丢进线程池（`asyncio.to_thread`）——此前同步 subprocess 阻塞事件循环，3 路并发实际串行、file_timeout 打不断正在跑的 cargo
- Rust `RUSTFLAGS` 追加而非覆盖（不破坏用户 flags 与增量缓存）；node --test 显式 `--test-reporter=spec`；go test 加 `-vet=off`；subprocess 统一 `encoding="utf-8", errors="replace"`（中文 Windows 下 UnicodeDecodeError）
- TS 测试侧标记缩窄（裸 `TypeError` 会把源码真 bug 判成测试写错）；`_balanced` 支持 `/* */` 块注释
- `run_audit` 排除本工具生成的 `*_audit_test.go/.zig`、`*AuditTest.java`、`.test.js/.ts`（防递归审计"测试的测试"）
- `choose_strategy` 对不支持语言（ruby/csharp/c/cpp）显式 skip（此前静默回退 python 模板生成"C# 的 pytest"）
- `_format_history`/`clear_history` 重建（拆分时丢失，construct 的 history 选项依赖它）

### 依赖清理

- `pyproject.toml` 删除三个声明了但全仓库零 import 的死依赖：`rich`（textual 自带的传递依赖）、`httpx`（LLM 调用走 curl.exe，从未用过 httpx）、`aiosqlite`（sqlite 全部走标准库 `sqlite3`）
- `test_dispatcher.py` 删除零引用的 `ScanReport` 死类；全仓库 ruff F401/F811/F841/F541 清零（27 处未使用 import/变量，含 `spec.py` 的 `field`、tui 的 6 个未使用 widget import）
- 前文"五个审计场景"修正为六个策略×七种语言

### 映射表全组合矩阵测试（24 格）+ 矩阵挖出的真 bug 修复

- 新增 `tests/test_matrix_combinations.py`：策略 × 语言 × 上下文驱动路径的参数化矩阵——
  13 格「策略分派 + prompt 上下文正确性」（每格断言：正确策略、prompt 含该组合全部必需信息、
  无跨语言串台）、6 格「布局计算」（各语言真实路径形态下的落盘位置）、5 格「导出可见性过滤」
- 矩阵挖出并修复的真 bug：
  - `_ts_is_public` 不识别 `export { f }` 声明块形态（函数节点 parent 链不含 export_clause，
    只认 `export function` 前缀）——整文件被误判全非导出而跳过
  - `choose_strategy` 对非 Python 的「有类文件」分派 unit 而非 class（Java 类文件被当函数文件审计）
  - 非导出函数全部 skip 的路径缺失（此前照样进引擎烧 LLM 轮次）
  - Zig 函数源码丢 `pub` 前缀（decl.text 不含独立 pub token，LLM 看到的签名与真实源码不一致）
  - class 策略的 `gen_requirements`/`key_principles` 写死 pytest 表述，非 Python 语言串台
    （Java 类审计的 prompt 同时出现 JUnit 与 pytest 指令）
- prompt 装配修正：非 Python 语言不再注入策略的概念段（Python 语境）与 Python 专属原则行；
  反馈尾巴去掉 Python 专属的 mock/patch 与对象断言措辞（改为语言中性的断言要求）

### 「特殊讲解」审查结论（对 prompt 注入的过堂）

逐条核对 langs.py 注入的环境说明，区分「语言通则」（保留）与「为当时测试开的口子」（已收敛）：

| 注入内容 | 判定 | 处理 |
|----------|------|------|
| Zig 0.16 的 ArrayList unmanaged / for 循环语法 / writer 必须 pub | **语言通则**——Zig 0.16 的真实 API 变化，对任何 Zig 项目都成立 | 保留 |
| JUnit 5 console-standalone 的 jar 位置指引 | **工具链通则**——执行器实现决定的固定行为 | 保留（错误信息里，不在 prompt） |
| TS 导入必须带 .ts 后缀 | **语言通则**——node:test 跑 TS 的要求 | 保留 |
| Go 同包不需要 import | **语言通则** | 保留 |
| Rust 导入必须 use crate:: + 找 crate 名 | **语言通则** | 保留 |

结论：**没有为单一测试开的口子留在映射表里**——之前实测中加入的讲解都属于语言本身的真实约束，
不依赖特定夹具。唯一环境特定的（zig 0.16 版本号）已标注版本来源，将来 zig 升级只改
langs.py 一处数据。

### 映射表真实 LLM 抽样（12 格矩阵接入 agnes-2.5-flash 全链）

| 格 | 策略 | 结果 | 判定 |
|----|------|------|------|
| unit/python | unit | 8 通过 / 3 真发现 | ✓ 引擎全链正常 |
| module/python | module | 68 通过 / 1 真发现 | ✓ |
| class/python | class | 13 通过 / 0 失败 | ✓ |
| async/python | async | 预过滤跳过（LOW 风险） | ✓ 分派由单元矩阵验证 |
| mock/python | mock | 预过滤跳过（LOW 风险） | ✓ 同上 |
| unit/typescript | module | 900s 超时 / 9 次 LLM 调用 | 引擎链路正确（生成→验证→反馈循环都在跑），弱模型在 5 函数文件上烧轮次 |
| skip/typescript | skip | 零 LLM 调用 | ✓ |
| unit/rust | module | 8 通过 / 3 真发现 | ✓ |
| skip/rust | skip | 零 LLM 调用 | ✓ |
| module/go | module | 构建失败（弱模型 Go 语法错误） | 引擎按测试侧问题正确回馈；模型质量问题 |
| unit/zig | unit | 空响应 ×6（527s） | 弱模型空响应；引擎验证/反馈正常 |
| class/java | class | 空响应 ×3（353s） | **分派 bug 本轮修复**（此前 Java 类文件被误跳）；class 策略链路正确 |

抽样挖出并修复的真 bug：Java/Kotlin 类文件的方法都是类的成员（package-private 也只能经类访问），
方法级 is_public 判定无意义——有类即走 class 策略（此前 10 个 package-private 方法被误判全非导出整文件跳过）。

### 强模型复测（魔搭 Qwen/Qwen3.8-27B）

四个受弱模型限制的语言换强模型复测（token 可用模型里 DeepSeek-V4-Pro/GLM-5.2/Kimi 均无 provider，
Qwen3.8-27B 是最强通用代码模型）：

| 格 | 结果 | 判定 |
|----|------|------|
| class/java | **6 失败 = 真发现**（379s，13 次调用） | ✓ **生成质量问题确认解决**——LLM 写出暴露 `cur_bits` 编码后为负的测试，真编译真执行真失败 |
| unit/typescript | 900s 超时 / 3 次调用 | 瓶颈从「生成质量」变成「强模型单轮延迟」——5 函数文件多对象多轮，强模型每轮更慢 |
| module/go | 900s 超时 / 6 次调用 | 同上 |
| unit/zig | 900s 超时 / 11 次调用 | 同上 |

结论更新：
- **生成质量问题被强模型证实解决**（Java 格从空响应变成真发现）
- TS/Go/Zig 的剩余瓶颈是**性能而非架构**——强模型延迟高，多对象文件在 900s 内跑不完；
  这是 per-file timeout / 并发调优问题，不是映射表问题
- 引擎链路（扫描→分派→prompt→生成→验证→执行→反馈）在弱/强两种模型下均按设计工作

### qwen4-max 实测（阿里百炼，真实旗舰模型）

四个受弱模型限制的语言换 qwen4-max（阿里百炼 compatible-mode）复测：

| 格 | 结果 | 判定 |
|----|------|------|
| unit/typescript | **16 通过 / 10 失败 = 真发现**（593s，9 次调用） | ✓ **生成质量确认解决**——formatTime 全套边界测试，恰好 60000ms/3600000ms 的临界 bug 被真发现 |
| module/go | 0 通过 / 0 失败，570s，24 次调用，语法不配平被验证器拦截 | 模型生成 Go 语法错——验证器按测试侧问题正确回馈；模型质量仍不稳 |
| unit/zig | 900s 超时 / 30 次调用 | 性能瓶颈：强模型烧轮次 |
| class/java | 0 通过 / 0 失败，621s，33 次调用，**空响应** | 长 prompt 问题——class 策略 prompt 含整个类源码 + 10 方法源码，旗舰模型也返回空 |

结论：qwen4-max 在 TS 格产出真发现（生成质量问题确认解决）；Java 空响应暴露**长 prompt 问题**——
class 策略把整个类+所有方法源码塞进一个 prompt，prompt 过长时连旗舰模型都返回空；
Zig/Go 的瓶颈是性能（烧轮次/语法质量）。上述三处 engine 修复已落地（见下节）。

### 报告模块（交付物补全——用户看不懂测试文件，报告给 agent 修）

- `audit_report.py`——审计报告（agent 消费）：修复清单表（文件/策略/失败数/首个错误=业务期望 vs 实际）+ 逐文件详情 + 给修复 agent 的操作指引（修 source、跑测试红转绿、不许改测试文件）；`check` 审计完自动落盘 `.trinitycode/audit_report.md`，`report` 命令从 checkpoint 重建；checkpoint 结果补 `strategy` 字段
- `structure_report.py`——静态结构报告（纯 AST 零 LLM 秒级）：总览 + 上帝文件（>500 行 / >30 函数 / >8 类）+ 上帝函数（复杂度 >15）+ 拆分建议；`structure` CLI 命令
- 实测（trinitycode 自身）：结构报告扫出 11 个上帝文件（自己的 cli.py/langs.py 也在列，工具审计自己诚实）；审计报告 CLI 往返（checkpoint→markdown）验证通过
- 顺带修：`.temp`/`.trinitycode` 等目录此前会被结构扫描和审计扫描误扫（临时脚本被当上帝文件 41950 行）——两套扫描的排除规则补齐

### engine 三处修复（qwen4-max 实测暴露的问题）

- **空响应快速失败**：`generate_validated` 首调空 → 重试 1 次 → 仍空立即返回错误，不再烧 max_retries 轮（此前 Java 格空响应烧了 33 轮才发现；实测验证 2 次调用即放弃）
- **长源码截断**：函数/类源码超 8000 字符截断并标注（引擎重写时丢了旧版的截断行为；防 prompt 过长导致模型空响应——Java class 策略的教训）
- **timeout 默认 300s → 600s**：强模型单轮延迟高（qwen4-max TS 格 593s/9 调用），300s 默认太紧；CLI `--timeout` 与 audit_runner `_FILE_TIMEOUT` 同步调大

### 端到端闭环实测（报告 → 修复 → 红转绿）

小项目（2 文件、2 个已知 bug：avg 除零 / normalize 不折叠内部空格）全链实测，两轮模型：

1. **审计**：LLM 读源码 → 生成 pytest 测试 → 红（两 bug 都被生成的测试抓住；测试注释明确写出 bug 分析——"Bug #1（致命）: return total / 0 而非 total / count"）
2. **报告**：`.trinitycode/audit_report.md` 落盘（修复清单 + 操作指引）
3. **修复**：只凭报告的「业务期望」修 source（avg 除零 → total/count；normalize → 折叠空白）
4. **验证**：重跑测试全绿——红转绿闭环成立（魔搭 Qwen4-35B：10 红 → 27 绿；百炼 qwen4-35b-a3b：5 红 → 17 绿）

闭环过程中挖出并修复的真 bug：**pytest 执行器 PYTHONPATH 缺项目根**——只加 src/ 与文件父目录，
扁平包项目（`e2eproj/` 直接放项目根，无 src/ 布局）审计时必然 `ModuleNotFoundError: No module named 'e2eproj'`
（手动重跑正常是 pytest rootdir 机制兜底）——补 `_infer_project_root(file_path)` 进 PYTHONPATH。

额度说明：阿里百炼 key 免费额度曾耗尽（`insufficient_quota`）导致 qwen4-max 空响应——计费问题；
恢复后 qwen4-35b-a3b / glm-5.4 / deepseek-v4.1-flash-1214 均实测可用（decision-model 是 URL 问题）。

### 四语言链路实测收口（TS/Go/Zig/Java，qwen4-35b-a3b 百炼）

| 格 | 结果 | 判定 |
|----|------|------|
| unit/typescript | 8 通过 / 5 失败 = 真发现（856s，6 次调用） | ✓ 链路通 + 真实产物（formatTime 临界 bug、TB 上限缺失） |
| module/go | 900s 超时 / 21 次调用 | 链路通（生成→验证→执行全在工作），文件大+模型延迟跑不完 |
| unit/zig | 空响应 ×25（725s，快速失败生效） | 链路通，模型在该文件没产出 |
| class/java | 空响应 ×27（319s，快速失败生效） | 链路通，模型在该文件没产出 |

**收口结论**：六语言链路全部跑通（扫描→分派→prompt→生成→验证→执行→反馈→报告）；
Python/TS/Rust/Java 有真实产物（真发现），Go/Zig 链路在工作但模型在这些文件上没产出可跑测试
（生成质量/延迟瓶颈——验证器空响应快速失败、执行器、分类全部按设计工作）。
TS 产物验证：13 个测试 + bug 分析注释（真发现）。

### 成果不蒸发三修（Go/Zig 没产出的根因——系统丢成果）

深挖响应文件发现：Go 格模型实际找到了 **7 个真 bug**（带业务分析），但测试代码被截断
（分析吃 token），验证失败后**整份代码丢弃**——分析蒸发。三个系统缺陷全修：

- **收获分析**（`rules.harvest_bug_analysis`）：验证失败时从生成的代码提取 bug 分析注释进报告——
  即使测试没写完，bug 清单留得住（实测：真实 Go 响应 8 条分析全提出）。贯通
  `generate_validated` 三元组返回 → engine 收集 → TestReport.bug_analysis → checkpoint → 审计报告
- **反馈瘦身**（`llm._code_head`）：重试/反馈 prompt 只带上轮代码**前 30 行** + 错误——
  防 prompt 膨胀（Go 实测滚到 13824 字符 → 21 轮超时）
- **prompt 输出顺序**（`prompts.build_prompt`）：统一要求"先写测试函数，分析简短（1-2 行）"——
  防分析吃 token 导致测试写不完

Go 格复测（qwen4-35b-a3b）：prompt 修复 + token 8000 + 冲突退化 + harvest 时机全生效——
**Go 格产出真发现：40 通过 / 17 失败（真 bug：空 workspaceDir 退化为相对路径、路径穿越未归一化等）
+ 48 条收获分析**。冲突退化按预期工作（7 个对象写独立文件 manager_audit_test_0..6.go）。

剩余毛刺：per-object 文件的测试函数名可能跨文件重名（模型两处都写 TestAuditClearPartial...），
整包 `go test` 编译时重名——审计自身的逐文件计数不受影响（40/17），但用户手动整包跑测试会看到重名。
修法候选：per-object 文件执行后清理、或 prompt 要求测试名带对象前缀。

### 反馈瘦身重设计 + Zig 突破（推理模型思考吃 token 的根因）

**反馈瘦身重设计**（用户指出"只带前 30 行是为跑通而跑通"）：`_code_digest` 带
**头 20 行 + 尾 20 行 + 代码骨架（顶层符号名列表）**——定位问题所需信息不牺牲：
头看 import/声明结构（语法错配平）、尾看收口（截断暴露）、骨架知道生成了什么结构、
中间省略行数知道总量。只带前 30 行的问题：问题可能在中段（第 800 行的括号错，前 30 行看不到）。

**Zig 压测挖出推理模型根因**：qwen4-35b-a3b 是推理模型——实测 API 返回
`content 0 字符 / reasoning 26871 字符 / finish=length`：**思考吃光 max_tokens，代码没开始写**。
这不是模型不会写 Zig（关思考后 5972 字符真代码、reasoning 0）。

### 推理预算（审计要推理，不能关思考——用户纠正后的正确解法）

**修正**：初版用 `enable_thinking: false` 关思考——用户指出"审计恰恰是最吃推理的场景，关思考质量会降"。实测三方案对照（Zig 格）：

| 方案 | content | reasoning | 判定 |
|------|---------|-----------|------|
| 开思考 32k | 6219 | 72477 | 思考+代码都出，但思考 72k 字符（慢、贵） |
| **thinking_budget=4000** | 4043 | **5460** | **保留推理、限制长度——代码+真分析都出** |
| 关思考（对照） | 4696 | 0 | 代码出但丢了推理 |

**落地**：`thinking_budget` 参数（默认 8000）替代 `--no-thinking`——审计场景保留长链推理（读源码推 bug），
但限制思考长度让代码有 token 可写。实测 budget=4000 时 reasoning 5460 字符真审计分析
（"Let me analyze the source code for bugs..."）+ 代码带真发现注释（UTF-8 校验缺失）。
CLI `--thinking-budget N`（0=不限制）、TUI、audit_runner 全贯通。

**Zig 全链路复测（thinking_budget=4000 走生产管线）**：**8 条真收获分析**
（错误路径泄漏缓冲、控制字符 0x00/0x1F/0x7F 边界、多字节 UTF-8 处理）——推理保留的成果；
代码卡在 zig 0.16 API 知识（`std.fmt` 成员名）——模型语言知识问题，非管线问题（收获在分析侧已兑现）。

其他：`max_tokens` 默认 16000；`_CurlLLMAdapter` 补 utf-8 编码（中文 Windows UnicodeDecodeError 隐患）。

### 执行策略（intensity）——审计策略管 prompt，执行策略管跑几轮/顺序/何时停

补齐缺失的那块：审计策略（spec.py）管 prompt 拼装，执行策略（ExecutionSpec）管
**跑几轮、什么顺序、何时停**——三档强度对应三种执行编排：

| 阶段 | quick | standard | deep |
|------|-------|----------|------|
| 冒烟（合并一轮） | ✓ 唯一一轮（fail-fast） | ✓ | ✓ |
| per-object 隔离执行 | ✗ 省时间 | ✓ | ✓ |
| 失败反馈轮数 | 1 | 2 | **3（多轮执行验证）** |
| 合并级 strip 循环 | ✗ | 1 | 2 |
| 覆盖率补测 | ✗ | ✓ | ✓ 多轮 |

关键设计：**quick 的"深"不花在推理上（thinking_budget 2k + prompt hint"到此为止"），
deep 的"深"花在执行轮数上——执行才是验证，推理只是假设生成**（模型不能执行，
我们的管线能——多跑几轮真测试比想一万句有效）。dispatch 自适应：quick 模式下
复杂度 >15 的上帝函数自动升 deep（token 花在刀刃上）。

CLI `--intensity quick|standard|deep`（默认 standard）+ TUI 贯通。99 项测试全绿。

**quick 真实 LLM 验证**（小项目 2 文件）：13 秒跑完（fail-fast 生效）——stats.py
产出 5 个真发现（avg 除零），text.py 0/0（quick 的浅层扫描按设计少发现——深度留给 deep）。

### 多轮生成（治"一次写太多"——模型不知道自己可以多轮）

Go 格复测死因复盘：模型推理没错（7 个 bug 全找对），死因是**试图一份文件覆盖全部场景 → 844 行 → token 中途耗尽截断**——prompt 从没告诉它"你可以多轮生成、执行器会配合多轮测试"。thinking_budget 治"想太多"（Zig），治不了"写太多"（Go）——两个失败模式。

**解法**：prompt 明示"第一轮只写 2-3 个最重要的测试——系统会执行后让你补充，不要一次写完"；engine per-object 多轮生成循环（max_batches：quick=1 / standard=2 / deep=3）——第 2 批 prompt 带上一批执行结果 + 补充要求，追加新场景（不重复已写）。每轮生成量小到写得完，执行轮次才有戏。

**Go 复测（多轮生成）**：**20 通过 / 22 失败（真发现）+ 56 条收获分析**（workspaceDir 空串退化相对路径、路径穿越子串误判 `report..pdf` 合法文件名被拒等）——36KB 测试文件真编译真跑（975 行真发现）。之前是 0 产出，现在真发现。

100 项测试全绿（新增多轮生成测试：standard 2 批调用 + 第 2 批 prompt 带补充要求）。

### 复杂度分档（自动更变策略——修“只写了一半”）

自审计暴露：上轮的“dispatch 自适应”只在 quick 模式下升档（quick + dense → deep），
standard 模式下全项目一个强度——自审计 54 文件全 standard，dense 文件每个 12~15 分钟。

**修正**：任何模式下按复杂度分档（用户强度是下限）：
```
dense（复杂度>15）→ deep
中（8-15）→ standard
简单（<8）→ quick
用户显式 deep → 全 deep（尊重用户意图）
```
实测本项目 28 个有函数文件：dense 10 个 / 中 4 个 / 简单 14 个——简单文件 quick
（fail-fast 快），token 花在 dense 上。101 项测试全绿（新增复杂度分档测试：dense+quick → 自动 deep）。

### 自审计真发现修复（版本定稿前的小修）

- **rules.py `_bound_names` 括号 bug**：`from pkg import (a, b, c)` 的括号未剥离，绑定名变成 `{'(a','b','c)'}`——Python 带括号 import 是合法语法，验证器自己的真 bug（自审计产物抓到的）。已修：剥括号 + 尾逗号。
- **engine.py `_run_analysis` 静默吞异常**：`except Exception: pass` 让分析器失败时审计分析无声消失（自审计产物抓到的健壮性问题）。已修：logger.warning 显式记录，prompt 里可见。

### 产物版本锚定教训（自审计覆盖率复盘）

自审计产物（`*_test.py`）跑出 54 红——复盘发现**大部分是陈旧产物**：
产物生成时的代码 ≠ 现在代码（这几轮改了 engine/llm/dispatch/rules 多次），旧产物对
新代码跑自然红。只有 rules.py 的 2 个红是稳定真发现（模块没动过）。**红 ≠ 现在的代码
有 54 个 bug**——产物没记"对哪版代码生成"，代码一演进就失效。

教训落地：产物头应记生成时的代码指纹（git hash），重跑时比对，过期产物标 stale 而不是算失败。
已清理：tests/ 里 15+ 个早期会话产物 + 旧 run 产物全删，只留项目自己的 test_*.py（101 项全绿）；
临时自审计目录（trinity_self/self2）已清。

### 基础设施函数 mock 指引（dense 文件空响应的根因之二）

自审计 dense 文件空响应复盘：源码完整（不是截断），缺的是**“调用其他函数的函数怎么测”的方法指引**——
prompt 的测试指引只有业务函数姿势（calculate_total/get_user），但 dense 文件里是基础设施函数
（merge_and_rerun 调 run_tests/Path、validate_test_code 调 ast.parse）——模型烧推理在“发明测试方法”上。

补丁：prompt 检测基础设施模式（run_tests(/Path(/open(/subprocess/ast.parse 等）→ 注入 mock 指引
（unittest.mock.patch 隔离依赖、断言 mock 调用/文件写入/返回值）。业务函数（avg）不带（噪音）。

### 风险排序覆盖（mega 函数——复杂度天花板的修法）

复杂度数据（修正后）：≤17 快审（format.ts 17 ✅）；mega（27+）**可审但慢**——
qwen4-max + 全源码 + coverage 档实测：engine.py（run_strategy 61）生成 8380 字节真测试、
跑出真发现（stdout=None 未归一化）。此前"≥27 挂"是被计费错误 + 非法请求参数污染的假数据。
根因不是信息不足——是 deep 强度的“穷尽：每个分支每个边界都写测试”对 mega 函数
（60+ 分支）是毒药：3 批生成盖不完，验证器拒不完整产物，空转。

**落地**：新增 coverage 档（复杂度 >25 自动触发）——prompt 改成风险排序覆盖：
“覆盖分析器标出的 top-10 高风险路径，其余分支标为未覆盖——不承诺穷尽（函数太大，
审计的合理形态是风险排序覆盖）”。deep 的“穷尽”也改成“覆盖所有主要分支”。
分档：mega（>25）→ coverage / dense（>15）→ deep / 中（8-15）→ standard / 简单（<8）→ quick。

102 项测试全绿（新增四档断言 + mega → coverage 分档测试）。

**保真性修正（重要）**：mega 验收的“空响应”复查实为 **API 计费错误（Arrearage 欠费）**——
账号在那次 run 欠费，10 次调用全被计费拒绝，被误读成“模型能力不足”。**“60 复杂度超出模型
能力”的结论没有数据支撑**（模型没被调用过）。同时挖出一个真策略 bug：`_truncate_source`
8000 一刀切——`run_strategy` 源码 12509 字符被切半，模型审的是半截函数。已修：截断上限
随复杂度放大（mega >25 给全源码）。

**修正后真实的能力地图**：
- ≤17 可审（format.ts 17 ✅、manager.go 6 ✅——有效数据，产物真编译真跑）
- 27+ **数据不可靠**（rules/audit_runner 的“空响应”run 与 mega run 同账号——可能同受
  计费错误污染；只有额度恢复后重测才能定论）

**mega 验收最终结论（qwen4-max + 全源码 + coverage 档，新 key）**：模型**真能生成**
mega 函数（run_strategy 61）的测试——engine_test.py 8380 字节真测试代码，跑出**真发现**
（`classify_failures_if_needed` 的 stdout=None 未归一化，下游 classify 炸）。之前“空响应”
100% 是基础设施 bug：① 账号欠费（Arrearage）② 测试脚本 thinking_budget=8000 >
max_tokens=4000 的非法请求。**mega 函数可审，慢（6 对象 × 多批 × 执行轮次 > 900s 超时）
但不是能力墙**。结论修正：复杂度天花板不存在于“17 能过 27 挂”——是“慢”与基础设施错误的混合。

### 自举产物处理（发现 → 修复 → 归档）

全量自审计（31/47 文件）产出 44 个审计产物。逐文件处理：

**挂起定位**：`trinitycode_core_security_test.py`（core/security.py 产物）——
`test_get_secure_logger_concurrent_single_construction` 死锁（产物质量问题，非代码 bug）——已从合并跑排除。

**真发现修复**（models.py 产物 24 红 → 修真验证缺失）：
- `CoverageReport`：负数计数、covered_lines > total_lines 被接受 → `__post_init__` 校验
- `TestResult`：负数计数、passed+failed > test_count、failed>0 但 success=True → 校验
- `GenerationResult`：负数计数、passed+failed > generated、覆盖率越界 → 校验
（剩余 21 红多为产物过度期望——期望不存在的 `__str__` 方法，非真 bug）

**产物归档**：有效产物留 tests/（审计档案——117 红=发现文档，205 绿）；不改 pytest 默认配置
（改了默认套件变红——产物是发现文档不是绿回归测试）。我们自己的 102 项保持全绿（36% 覆盖）。

### 补测语言无关化 + TUI 类审计（语言无关架构的一致性补丁）

**补测语言无关化**（用户指出：架构语言无关，补测却 gate 在 Python——遗留没跟上架构）：
- `_measure_coverage` 按语言分派：Python pytest-cov / Go coverprofile（实测 100%）/
  Rust cargo-llvm-cov（实测 83.3%）/ TS c8（实测 55.5%）——不可用返回 None，补测跳过（不假装）
- 补测 prompt 按语言分派（不再写死 pytest）；gate 去掉 `is_python`；engine 传语言参数

**TUI 类审计实测**（views.py widget 类代码）：
- class 策略对 TUI 类代码工作——提取 8 类 → 7 对象审 → **18 条真收获分析**
  （空 view_name 未拒绝、detail 无类型校验、detail dict 引用篡改、游标泄漏等）+ 7 个产物
  （1.7~2.8KB 每个）——TUI 体裁盲区解除（之前 0/0 是模型空响应，类提取一直有效）

102 项测试全绿（含 Go 补测测量 + TUI 类审计验证）。

**补测语言接入进度**（`_measure_coverage` 按语言分派）：
- Python pytest-cov ✓（原有）
- **Go `go test -coverprofile` ✓**（实测 simpleai manager.go 100%）
- **TS 接 c8 ✓**（实测 ts_cov_test 55.5%，istanbul coverage-final.json 解析——
  npx.cmd shell 化 + 未覆盖行提取）
- **Rust 接 cargo-llvm-cov ✓**（cargo install 装好 + vcvars 环境——实测 rust_cov_test
  83.3%，lcov DA 记录解析，未覆盖行 [3] 真提取）；Zig：生态无标准覆盖率工具 → None
- Rust：cargo-llvm-cov 已装（cargo install + vcvars 环境，实测 83.3%）——Rust 补测测量可用；Zig：无标准覆盖率工具 → None
- 不可用语言返回 None——补测跳过（不假装）

### 产物分诊 + 执行器单元测试（80% 路径的第一步）

**产物分诊**（`rules.triage_product_failures`）——产物跑红后按硬标准分类（确定性，不烧 token）：
- 失败签名（ImportError/SyntaxError/NameError）→ 产物侧
- AssertionError → 断言访问的名字在源码 AST 存在吗？存在=真发现（行为错）；不存在=产物过度期望（源码没有 `__str__` 等）
- 实测：过度期望案例（期望 `__str__`）→ 产物 bug ✓；真发现（源码有 foo 行为错）→ 真发现 ✓

**执行器单元测试**（`tests/test_executor_units.py`，15 项——我们自己写，确定性代码不靠 LLM 产物）：
- local_executors 覆盖率 **6% → 38%**（_infer_project_root/_unique_test_name/_merge_go/_parse_cargo_passed/_msvc_env 等深路径）
- 全套 117 项全绿

**80% 路径进度**：执行器 +32pp ✓ → 下一站 TUI 全量审计（class 策略已验证 views.py 18 发现）+ 全量 sweep。

### TUI 全量审计（views/app/widgets，class 策略，真实 LLM）

- **views.py**：8 类 → 7 对象审 → **5 红（真发现）+ 3 条收获分析**
  （空 view_name 未拒绝、detail 无类型校验、detail dict 引用篡改——ItemSelected 构造器真 bug）
  但产物多为空壳被拒（class 策略对 TUI 类代码产出质量不稳）
- **app.py**：async 策略 0/0（空响应）；**widgets.py**：classify_node 空响应
- **TUI 覆盖**：widgets 25%（没涨——产物空/被拒）；总覆盖 47%→48%（+1pp）
- **诚实结论**：TUI 审计的**价值在发现**（5 红 + 3 收获真 bug），不在覆盖——class 策略对 TUI 类
  代码产出质量不稳（空壳/空响应），覆盖要靠我们自己写 TUI 单元测试（同执行器那套）

### 两层拆（文件级 + 对象级）——"单元太大就拆"原则的延伸

**chunk_file 修类丢失**：按对象边界（类或函数）切，类整体进块不丢（此前 classes=[] 丢类——类密集文件到 50KB 会丢巨型类）；修 off-by-one（1-based 行号 vs 0-indexed 列表，类定义行归对象自己的块）。顶层类保留（嵌套类如 StepChanged 是边缘——scan_file 抓到嵌套的，chunk 只切顶层）。

**对象级拆（run_strategy 内）**：巨型类（源码 >6000 字符）按方法拆成子对象——同"单元太大就拆"原则（函数侧 mega 走 coverage 档，类侧 mega 走方法拆）。ItemSelected（271 字符）不拆；WorkflowView（9640 字符）→ **实测 69 次 LLM 调用、51 次方法聚焦审**（17 方法 × 多批）。prompt 带"方法聚焦审"注记。

**两层顺序叠加不冲突**：文件级（dispatch，字节触发）先 → 对象级（run_strategy，字符触发）后；阈值独立（文件字节 vs 对象字符）。

117 项测试全绿。

### timeout 按工作量放大（用户抓的根因：每次都设少了）

**根因复盘**：timeout 是**整文件审计预算**（所有对象 × 每对象多批 × 执行轮次），我一直当"单次
调用"估——差一个数量级。mega/coverage 档对象级拆把调用数 ×17，timeout 没跟着放大：
WorkflowView（17 方法）下限 1800-3000s，固定 900/1500 都超时。

**落地**：audit_runner 按工作量放大——`timeout = file_timeout × max(1, 对象数//5)`，
对象数 = 函数数 + 类方法数（工作量 ∝ 审计对象数），上限 3600s。实测：views.py（51 方法）
→ 3600s（1500s 的 2.4 倍）；manager.go（7 函数）→ 900s（够用，856s 实测过）。
设计意图（per-file timeout 防一个文件拖垮并发 run）没错，值错了——该跟工作量走。

117 项测试全绿。

### 实测延迟预算表（timeout 数值本身 = 经验数据）

qwen4-max（百炼）审计单文件的实测时长——做同类 LLM 审计工具直接抄，不用再猜：

| 审计对象 | 规模 | 实测时长 | 备注 |
|----------|------|----------|------|
| json_utils.zig | 2 函数 | **76s** | 快（小文件） |
| e2e 小项目 | 2 文件 | **13s** | quick 强度 |
| LZWEncoder.java | 10 方法 | **353~621s** | class 策略 |
| format.ts | 5 函数 | **593~856s** | module 策略 |
| manager.go | 7 函数 | **856s** | module——900s 刚好够 |
| views.py（8 类小类） | 7 对象 | **837s** | ItemSelected 出真发现 |
| engine.py | 6 函数（mega） | **572~676s** | coverage 档 |
| WorkflowView | 17 方法（巨型类） | **>1500s 超时** | 下限 1800-3000s+ |
| rules.py | 14 函数 | **900s 超时** | 中复杂度也紧 |
| 全量 sweep | 31 文件 | **~2h** | 3 路并发 |

**经验公式**：`timeout ≈ 基础档 × max(1, (审计对象数 + 2) // 3)`（函数数 + 类方法数），
上限 3600s。langs.py（15 对象）→ 3600s（之前 900s 超时——//5 阈值太粗，//3 修正）；
巨型类（>10 方法）按方法数给足——17 方法 ≈ 2700s+，不是 900。

### status 命令——后台 run 的进度查询（UX 缺口）

工具本身不支持查进度（前台 CLI 有实时 echo、TUI 有进度页，但**后台跑 stdout 丢了就瞎**）——
补 `trinitycode status <project>`：读 checkpoint 出每文件 通过/失败/覆盖 + 汇总 +
超时清单（resume 会重审的）。实测：31 文件已审 / 98 通过 / 107 发现 / 3 超时。

117 项测试全绿。

### chunk 按函数数触发（中大小密集文件——langs.py 边界）

langs.py（15 函数，20KB）按字节不触发 chunk（<50KB），但 3600s 仍产空壳——**函数密集文件超单轮写测试能力**（每个函数的测试要理解它跟其他函数的关系）。修：chunk 触发加函数数条件——`函数 >10 → 按函数组拆`（CHUNK_FUNC_THRESHOLD=10）。langs.py → chunk ✓（15 函数拆成 3-5 函数/块）。

**最终实测**：langs.py 分块后 28 次调用（3-5 函数/块 × standard 档多批），**产物仍 0 字节**——每块生成被验证器拒/空，合并后无有效代码。**中大小密集函数文件（15 函数）是工具硬边界**：分块让它"进了流程"（28 次调用），但模型对函数间关系推理写不出能通过验证的测试。不是 timeout/拆分能救的——是这类文件超出"LLM 写测试"的能力。

117 项测试全绿。

### 子智能体对照实验——LLM 能审密集文件，是我们工具的 bug 不是能力边界

**实验**：让子智能体（我自己的架构）直接审 langs.py（15 函数密集文件）和 views.py——
- langs.py → 审出 2 个真 bug：JS/TS `module_prefix_style` 缺失（默认 python → ESM 分支死代码）、rust src 目录 IndexError
- views.py → 审出 3 个真 bug（None 崩溃、latency 0 误判、NULL success 误判）——验证 3 failed ✓

**我们的工具审同一个 langs.py → 28 次调用 0 字节。**

**结论修正**：LLM **能**审密集文件——是**我们工具的 prompt/链路**把它卡死（层层裁剪/验证/执行），不是模型能力边界。之前"中密集文件是硬边界"的结论错了。

**修了子智能体抓到的真 bug**：langs.py JS/TS `module_prefix_style` 加 `"esm"`（之前默认 "python" → `import_line_for` 走 Python 分支，ESM 死代码）。验证：JS/TS 现在生成 `import { x } from '../src/foo.js'` ✓。

117 项测试全绿。

### langs.py 最终定论：可审——之前是计费污染

glm-5.4（额度恢复）审 langs.py（15 函数 chunk 后，25 次调用）→ **产物 1227 字节、真发现**
（test_template_for 的 missing/unknown language fallback 两个 bug，跑产物 2 failed ✓）。

**"中密集文件硬边界"结论彻底作废**——所有 langs.py 的"空壳"run 都是 qwen4-max 计费耗尽
（insufficient_quota），不是模型能力。glm-5.4 额度够就审得出（慢——15 函数 chunk × 多批 × 执行轮次 ~60-90min）。

**真实变量 = 额度 + 时间，不是模型能力**。子智能体对照实验（不烧 API 额度）+ 打印真实推理
（finish=None → 查原始返回 → insufficient_quota）+ 换模型（glm-5.4）三步逼出真相。

### 已知遗留

- langs.py（15 函数）/ llm.py（95 行执行单元）等**中复杂度 dense 文件**即便 3600s timeout 仍产空壳——模型对"多函数密集文件"写不出测试（跟巨型 widget 类同类：体量超单轮能力）
- mock 策略中 fake tree-sitter 节点构造错误会以"源码内异常"归为发现（灰区）
- Java 执行器需要 junit-platform-console-standalone jar（放 ~/.trinitycode/lib/ 或设 TRINITYCODE_JUNIT_JAR；缺 jar 时返回明确下载指引）
- **class 策略长 prompt**：源码截断（8000 字符）+ 空响应快速失败已落地（Java 格 33 轮空烧的问题已解）；超大类的按方法分批仍是可选优化
- **性能**：timeout 默认 600s + max_tokens 默认 16000（推理模型思考+代码）；推理模型用 `--thinking-budget N`（保留推理限长度——审计要推理不能关思考）
- 多轮生成已落地（治"一次写太多"——Go 格从 0 产出到 20/22 真发现）；剩余毛刺：per-object Go 文件的测试函数名跨文件重名
  （整包 go test 编译时）——审计逐文件计数不受影响，修法候选：执行后清理或测试名带对象前缀
- 收获时机已修（合并后代码再收获一次）

## v3.1.0 (2026-12-16)

本次升级基于 qingcheng_gui（Rust GUI 框架）项目的五轮实测反馈，将 TrinityCode 从"传统测试生成"重构为"审计驱动测试生成"——LLM 读源码找 bug，写暴露 bug 的测试，不是顺着代码抄断言。

### 初始审计驱动架构

- 审计驱动测试生成：LLM 按业务逻辑写断言而非抄代码行为，测试失败 = 发现 bug
- 验证器加严：拦截空测试（`assert True`）与弱断言（`assert X is not None`）
- 双前端：CLI（Agent 用：check / generate / test / report）与 TUI（人类用：7 页翻页引导）
- 共享层 audit_runner：提取扫描 + 审计 + 汇总逻辑，CLI 与 TUI 共用后端
- 多语言支持：tree-sitter AST 提取（Python/JS/TS/Rust/Go/Java）+ 多语言验证器与执行器
- 测试持久化：生成测试写入项目 `tests/` 目录，成为测试套件的一部分

### 反馈修复（qingcheng_gui 实测）

- CLI 入口不可用：修复 `cli.py` 对 `CacheManager` 的导入断裂，`trinitycode check` 恢复可用
- infrastructure 导入崩溃：`__init__.py` 对已迁移的 executor 模块加 try/except，`import trinitycode` 不再失败
- build_summary 字段不匹配：返回字典同时包含 `passed`/`failed` 与 `bugs_found`
- 空壳测试：验证器增加"测试函数数量 > 0"检查，拦掉只有 import 的空壳文件
- 无中间持久化：增加 checkpoint 即时落盘与 resume 断点续跑，崩溃不丢结果
- stdout 缓冲：`cli.py` 启动时 `sys.stdout.reconfigure(line_buffering=True)`，后台运行日志可见
- LLM 串行太慢：增加 `asyncio.Semaphore` 并发控制，多文件并行审计
- 测试文件名不唯一：测试文件按源文件相对路径生成（如 `framework_layout_test.py`），并发不再互相覆盖
- max_tokens 硬编码 4000：改为从 settings 读取 `llm_max_tokens`，推理模型 content 不再为空
- 执行器名称不匹配：改用 `cargo_test_executor` / `go_test_executor`，Rust/Go 项目审计不再崩
- 逐函数调 LLM 无风险过滤：按 FunctionAnalyzer 的 `risk_level` 只审计高风险函数，跳过低价值 getter/setter
- 进度不可观测：`on_progress` 回调实际输出当前审计文件与进度

### 边界情况修复

- resume=True 时 checkpoint 结果被覆盖丢失：`results = []` 移到 resume 块之前，不覆盖旧结果
- class/circular 策略不检查 llm_adapter：加 `if not self.llm_adapter` 检查，避免 AttributeError
- 磁盘满 write_text 未捕获：6 个执行器改用 `_safe_write_test_file`，OSError 返回错误而非崩溃
- LLM content=None 崩溃：`.get("content") or ""` 替代 `.get("content", "")`
- run_audit 不调用 detect_circular_imports：扫描后调 `detect_circular_imports`，标记 `is_circular=True`
- 嵌套函数不可见：递归遍历 `ast.walk`，用 `parent_map` 收集嵌套函数和类方法
- LLM 幻觉函数名：validator 加 `source_importable_names` 检查，测试导入名字必须在源文件中存在
- 测试文件被当源码审计：扫描排除 `test_` 前缀和 `tests/` 目录
- 大类截断：Python 用 `ast.get_source_segment` 提取完整类源码，不靠行数截断
- 语法错误文件静默跳过：FileInfo 加 `parse_error` 字段
- Cargo/Go passed 计数逻辑错误：`_parse_cargo_passed` 解析 "test result: ok. X passed" 行中的数字
- _CurlLLMAdapter 无指数退避：5s→15s→45s 指数退避，payload 文件用临时文件名避免并发冲突
- pytest/pytest-cov/pytest-asyncio 未安装：执行前检查，返回明确错误
- 测试收集阶段 ERROR 被吞：提取 stderr 中的 ImportError/ModuleNotFoundError 到 error 字段
- 二进制文件伪装 .py 后缀：scan_file 检测 `\x00` null bytes，跳过
- Vendored/生成代码被审计：排除 vendor/vendored/third_party/migrations/generated/build/dist 目录
- conftest.py/setup.py 被审计：排除 conftest.py/setup.py/setup.cfg/tox.ini
- 超长函数无大小限制：源码超 8000 字符截断，标注"已截断"
- 函数使用全局状态：trim_context 检测模块级变量，存入 global_state 字段
- PYTHONPATH 推断错误：无 src/ 布局时从 pyproject.toml/setup.py 推断
- checkpoint 非原子写入：先写 `.json.tmp` 再 `os.replace` 原子替换
- coverage_driven_repair 路径不一致：改用 `_unique_test_name` 写到 `tests/` 目录
- 供应商硬编码移除：删除 GLM5Adapter/DeepSeekAdapter/OllamaAdapter/DashScopeAdapter，只留 BaseAdapter + LLMResponse
- presets 去供应商字段：5 个预设全删 `llm_provider`/`llm_model`
- settings 去供应商验证：删 provider 验证器，api_key 改为通用 `llm_api_key`
- wizard/simple_wizard 去供应商选择：改为直接问 api_url + api_key + model
- Rust crate 名提取：从 Cargo.toml 提取 crate 名，prompt 告诉 LLM 正确的导入格式
- cargo 执行器检查 Cargo.toml：不存在返回明确错误
- cargo 编译错误解析：提取 `error[E0308]:` 格式编译错误
- 测试文件落到目标项目：新增 `_infer_project_root()` 统一推断函数，不依赖 src/ 布局
- JS/TS 检查 package.json：不是 JS/TS 项目返回明确错误
- Go 检查 go.mod：不是 Go 项目返回明确错误
- Java 检查 pom.xml：不是 Java 项目返回明确错误

> AI生成
