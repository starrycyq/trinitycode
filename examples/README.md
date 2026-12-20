# TrinityCode 示例

这个目录包含了展示如何使用 TrinityCode 的示例代码。

> 这些示例主要面向 **AI 助手**，展示如何调用 TrinityCode 完成各种任务。

## 目录结构

```
examples/
├── simple/           # 简单示例
│   ├── 01_analyze_function.py   # 分析单个函数
│   └── 02_security_check.py     # 安全检查
└── advanced/         # 高级示例
    ├── 01_test_workflow.py      # 测试工作流
    └── 02_ai_workflow.py        # AI助手完整工作流
```

## 快速开始

### 1. 基础用法

```python
from trinitycode.core.trinity.workflow import TrinityEngine

engine = TrinityEngine()

# 执行节点
result = engine.execute_node('node_function_analyzer', {
    'source_code': 'def add(a, b): return a + b',
    'function_name': 'add',
    'file_path': 'math.py'
})

if result.success:
    print(result.output)

engine.close()
```

### 2. 可用节点速查

| 节点 | 用途 |
|------|------|
| `node_function_analyzer` | 分析函数结构 |
| `node_security_checker` | 检查安全问题 |
| `node_test_generator` | 生成测试代码 |
| `node_code_fixer` | 修复代码问题 |
| `node_code_reviewer` | 代码审查 |

### 3. 可用预设速查

| 预设 | 用途 |
|------|------|
| `preset_unit_test` | 单元测试生成 |
| `preset_code_review` | 代码审查 |
| `preset_security_audit` | 安全审计 |
| `preset_project_analysis` | 项目分析 |

## AI 助手集成

AI 助手使用 TrinityCode 的推荐流程：

1. **读取说明书** - 从 `ai_instructions` 表获取系统说明书
2. **查询能力** - 使用 `list_nodes()` 和 `list_presets()` 了解可用能力
3. **选择节点/预设** - 根据任务选择合适的执行单元
4. **执行并处理** - 调用引擎执行，处理返回结果

## 注意事项

- 执行前需要配置 LLM Adapter（GLM5 或 DeepSeek）
- 变量名必须与模板中的占位符匹配
- 始终检查 `result.success` 判断执行是否成功
