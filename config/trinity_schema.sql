-- TrinityCode Step 数据库 Schema
-- 设计理念：每个 step 自包含 prompt + executor + validator，去掉原子层多余间接

-- ============================================================================
-- 1. Step 表 - 自包含的工作单元
-- ============================================================================

CREATE TABLE IF NOT EXISTS steps (
    -- 主键
    id TEXT PRIMARY KEY,

    -- 基本信息
    name TEXT NOT NULL,
    description TEXT DEFAULT '',

    -- prompt 模板（直接存模板内容，支持 {{ variable }} 变量替换）
    prompt_template TEXT DEFAULT '',

    -- 执行方式: llm | processor
    -- llm: 调用 LLM 适配器（用全局 llm_adapter 或 executor_config 指定的）
    -- processor: 调用本地执行器（executor_config.executor_name 指定函数名）
    executor TEXT NOT NULL DEFAULT 'llm',

    -- 执行配置（JSON）
    -- llm: {"model": "glm-4-flash", "max_tokens": 2000, "temperature": 0.3}
    -- processor: {"executor_name": "ast_collector", "exec_params": {...}}
    executor_config TEXT DEFAULT '{}',

    -- 校验规则（JSON，直接存规则，不再查 atoms 表）
    -- {"type": "json_schema", "schema": {...}} 或 {"type": "python_syntax", ...}
    validator_rules TEXT DEFAULT '{}',

    -- 最大修复轮次
    max_repair_rounds INTEGER DEFAULT 2,

    -- 超时时间（秒）
    timeout REAL DEFAULT 300.0,

    -- 额外配置（JSON）
    config TEXT DEFAULT '{}',

    -- 版本控制
    version TEXT DEFAULT '1.0.0',

    -- 是否启用
    enabled INTEGER DEFAULT 1,

    -- 创建和更新时间
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_steps_enabled ON steps(enabled);

-- ============================================================================
-- 2. 预设表 - step 序列工作流
-- ============================================================================

CREATE TABLE IF NOT EXISTS presets (
    -- 主键
    id TEXT PRIMARY KEY,

    -- 基本信息
    name TEXT NOT NULL,
    description TEXT DEFAULT '',

    -- 执行管道: step 序列及配置
    -- JSON array: [
    --   {"step": "function_analyzer", "output_key": "analysis"},
    --   {"step": "test_generator", "input_mapping": {"analysis": "$.analysis"}, "output_key": "tests"}
    -- ]
    pipeline TEXT NOT NULL DEFAULT '[]',

    -- 执行模式: sequential | parallel | conditional
    mode TEXT DEFAULT 'sequential' CHECK (mode IN ('sequential', 'parallel', 'conditional')),

    -- 全局配置
    config TEXT DEFAULT '{}',

    -- 版本控制
    version TEXT DEFAULT '1.0.0',

    -- 是否启用
    enabled INTEGER DEFAULT 1,

    -- 创建和更新时间
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_presets_enabled ON presets(enabled);

-- ============================================================================
-- 3. 模板表 - 保留（供 prompt_template 直接内联使用，也可外置引用）
-- ============================================================================

CREATE TABLE IF NOT EXISTS templates (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    content TEXT NOT NULL,
    enabled INTEGER DEFAULT 1,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- ============================================================================
-- 4. AI 说明书表 - 保留
-- ============================================================================

CREATE TABLE IF NOT EXISTS ai_instructions (
    id TEXT PRIMARY KEY,
    priority INTEGER DEFAULT 50,
    content TEXT NOT NULL,
    enabled INTEGER DEFAULT 1,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
