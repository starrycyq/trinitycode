# 贡献指南

感谢你对 TrinityCode 项目的关注！

## 如何贡献

1. **报告问题** - 在 Issues 中提交 Bug 报告或功能建议
2. **提交代码** - Fork → 修改 → Pull Request
3. **改进文档** - 修正错误或补充内容

## 开发流程

```bash
# 克隆项目
git clone https://github.com/your-repo/TrinityCode.git

# 安装依赖
pip install -e ".[dev]"

# 引擎首次连接自动建表；种子数据见 scripts/migrate_to_steps.py
# 运行测试
pytest tests/
```

## 代码规范

- 使用 Python 3.10+ 语法
- 遵循 PEP 8 风格
- 编写有意义的提交信息

## 数据库贡献

TrinityCode 是数据驱动的系统，你可以通过修改数据库配置来贡献：

1. **添加模板** - 在 `templates` 表添加新的提示词模板
2. **添加节点** - 在 `nodes` 表组合原子形成新节点
3. **添加预设** - 在 `presets` 表定义新的工作流

详见数据库 Schema: `config/trinity_schema.sql`

## 获取帮助

- 查看 `ai_instructions` 表中的系统说明书
- 阅读源码中的注释
- 提交 Issue

> AI生成
