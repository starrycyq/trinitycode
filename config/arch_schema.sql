-- TrinityCode 架构元数据 Schema
-- 设计理念：系统自描述，AI 助手可快速理解系统架构
-- 对应"经验总结节点"的概念

-- ============================================================================
-- 1. 架构模块表 (arch_modules) - 系统模块定义
-- ============================================================================

CREATE TABLE IF NOT EXISTS arch_modules (
    -- 主键
    id TEXT PRIMARY KEY,
    
    -- 基本信息
    name TEXT NOT NULL,
    description TEXT NOT NULL,
    
    -- 模块路径 (相对于 src/trinitycode)
    path TEXT NOT NULL,
    
    -- 模块层级: core | infrastructure | domain | utils | cli
    layer TEXT NOT NULL CHECK (layer IN ('core', 'infrastructure', 'domain', 'utils', 'cli', 'config')),
    
    -- 模块职责 (一句话概括)
    responsibility TEXT NOT NULL,
    
    -- 三元闭包映射 (该模块对应三元中的哪个角色)
    -- tian | ren | di | none | mixed
    trinity_role TEXT DEFAULT 'none' CHECK (trinity_role IN ('tian', 'ren', 'di', 'none', 'mixed')),
    
    -- 状态: active | deprecated | planned | experimental
    status TEXT DEFAULT 'active' CHECK (status IN ('active', 'deprecated', 'planned', 'experimental')),
    
    -- 关键文件列表
    key_files TEXT,  -- JSON array
    
    -- 额外元数据
    metadata TEXT,  -- JSON
    
    -- 创建和更新时间
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_arch_modules_layer ON arch_modules(layer);
CREATE INDEX IF NOT EXISTS idx_arch_modules_status ON arch_modules(status);
CREATE INDEX IF NOT EXISTS idx_arch_modules_trinity_role ON arch_modules(trinity_role);

-- ============================================================================
-- 2. 架构组件表 (arch_components) - 类、函数、接口定义
-- ============================================================================

CREATE TABLE IF NOT EXISTS arch_components (
    -- 主键
    id TEXT PRIMARY KEY,
    
    -- 所属模块 ID
    module_id TEXT NOT NULL,
    
    -- 基本信息
    name TEXT NOT NULL,
    description TEXT NOT NULL,
    
    -- 组件类型: class | function | interface | enum | dataclass
    type TEXT NOT NULL CHECK (type IN ('class', 'function', 'interface', 'enum', 'dataclass', 'protocol')),
    
    -- 文件路径
    file_path TEXT NOT NULL,
    
    -- 代码位置 (行号)
    line_start INTEGER,
    line_end INTEGER,
    
    -- 三元闭包角色
    trinity_role TEXT DEFAULT 'none' CHECK (trinity_role IN ('tian', 'ren', 'di', 'none', 'mixed')),
    
    -- 输入类型 (泛型参数)
    input_types TEXT,  -- JSON array
    
    -- 输出类型 (泛型参数)
    output_types TEXT,  -- JSON array
    
    -- 关键方法列表 (如果是类)
    methods TEXT,  -- JSON array: [{"name": "execute", "description": "..."}]
    
    -- 使用示例
    examples TEXT,  -- JSON
    
    -- 状态
    status TEXT DEFAULT 'active' CHECK (status IN ('active', 'deprecated', 'planned', 'experimental')),
    
    -- 额外元数据
    metadata TEXT,  -- JSON
    
    -- 创建和更新时间
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    
    -- 外键
    FOREIGN KEY (module_id) REFERENCES arch_modules(id)
);

CREATE INDEX IF NOT EXISTS idx_arch_components_module ON arch_components(module_id);
CREATE INDEX IF NOT EXISTS idx_arch_components_type ON arch_components(type);
CREATE INDEX IF NOT EXISTS idx_arch_components_status ON arch_components(status);

-- ============================================================================
-- 3. 架构依赖表 (arch_dependencies) - 模块/组件依赖关系
-- ============================================================================

CREATE TABLE IF NOT EXISTS arch_dependencies (
    -- 主键
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    
    -- 依赖方 (模块或组件 ID)
    from_type TEXT NOT NULL CHECK (from_type IN ('module', 'component')),
    from_id TEXT NOT NULL,
    
    -- 被依赖方 (模块或组件 ID)
    to_type TEXT NOT NULL CHECK (to_type IN ('module', 'component')),
    to_id TEXT NOT NULL,
    
    -- 依赖类型: import | inherit | implement | compose | call
    dep_type TEXT NOT NULL CHECK (dep_type IN ('import', 'inherit', 'implement', 'compose', 'call')),
    
    -- 依赖强度: strong | weak | optional
    strength TEXT DEFAULT 'strong' CHECK (strength IN ('strong', 'weak', 'optional')),
    
    -- 描述
    description TEXT,
    
    -- 创建时间
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_arch_dependencies_from ON arch_dependencies(from_type, from_id);
CREATE INDEX IF NOT EXISTS idx_arch_dependencies_to ON arch_dependencies(to_type, to_id);
CREATE INDEX IF NOT EXISTS idx_arch_dependencies_type ON arch_dependencies(dep_type);

-- ============================================================================
-- 4. 设计决策表 (arch_decisions) - 记录重要设计决策
-- ============================================================================

CREATE TABLE IF NOT EXISTS arch_decisions (
    -- 主键
    id TEXT PRIMARY KEY,
    
    -- 决策标题
    title TEXT NOT NULL,
    
    -- 决策描述
    description TEXT NOT NULL,
    
    -- 背景/问题
    context TEXT NOT NULL,
    
    -- 决策内容
    decision TEXT NOT NULL,
    
    -- 决策原因
    rationale TEXT NOT NULL,
    
    -- 考虑过的替代方案
    alternatives TEXT,  -- JSON array: [{"name": "...", "why_rejected": "..."}]
    
    -- 影响范围 (模块 ID 列表)
    affected_modules TEXT,  -- JSON array
    
    -- 决策状态: proposed | accepted | deprecated | superseded
    status TEXT DEFAULT 'accepted' CHECK (status IN ('proposed', 'accepted', 'deprecated', 'superseded')),
    
    -- 决策日期
    decision_date TEXT DEFAULT CURRENT_TIMESTAMP,
    
    -- 创建和更新时间
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_arch_decisions_status ON arch_decisions(status);

-- ============================================================================
-- 5. 演进计划表 (arch_evolution) - 重构/改进计划
-- ============================================================================

CREATE TABLE IF NOT EXISTS arch_evolution (
    -- 主键
    id TEXT PRIMARY KEY,
    
    -- 计划标题
    title TEXT NOT NULL,
    
    -- 计划描述
    description TEXT NOT NULL,
    
    -- 计划类型: refactor | migration | enhancement | deprecation
    type TEXT NOT NULL CHECK (type IN ('refactor', 'migration', 'enhancement', 'deprecation')),
    
    -- 优先级: critical | high | medium | low
    priority TEXT DEFAULT 'medium' CHECK (priority IN ('critical', 'high', 'medium', 'low')),
    
    -- 影响模块
    affected_modules TEXT,  -- JSON array
    
    -- 实施步骤
    steps TEXT,  -- JSON array: [{"step": 1, "description": "...", "status": "pending"}]
    
    -- 当前状态: planned | in_progress | completed | blocked
    status TEXT DEFAULT 'planned' CHECK (status IN ('planned', 'in_progress', 'completed', 'blocked')),
    
    -- 风险评估
    risks TEXT,  -- JSON
    
    -- 预期收益
    benefits TEXT,
    
    -- 相关决策 ID
    decision_id TEXT,
    
    -- 创建和更新时间
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    
    -- 外键
    FOREIGN KEY (decision_id) REFERENCES arch_decisions(id)
);

CREATE INDEX IF NOT EXISTS idx_arch_evolution_type ON arch_evolution(type);
CREATE INDEX IF NOT EXISTS idx_arch_evolution_priority ON arch_evolution(priority);
CREATE INDEX IF NOT EXISTS idx_arch_evolution_status ON arch_evolution(status);

-- ============================================================================
-- 6. 变更历史表 (arch_changes) - 记录架构变更
-- ============================================================================

CREATE TABLE IF NOT EXISTS arch_changes (
    -- 主键
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    
    -- 变更类型: add | modify | remove | deprecate
    change_type TEXT NOT NULL CHECK (change_type IN ('add', 'modify', 'remove', 'deprecate')),
    
    -- 变更目标类型: module | component | decision | evolution
    target_type TEXT NOT NULL,
    
    -- 变更目标 ID
    target_id TEXT NOT NULL,
    
    -- 变更描述
    description TEXT NOT NULL,
    
    -- 变更原因
    reason TEXT,
    
    -- 关联演进计划 ID
    evolution_id TEXT,
    
    -- 创建时间
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    
    -- 外键
    FOREIGN KEY (evolution_id) REFERENCES arch_evolution(id)
);

CREATE INDEX IF NOT EXISTS idx_arch_changes_type ON arch_changes(change_type);
CREATE INDEX IF NOT EXISTS idx_arch_changes_target ON arch_changes(target_type, target_id);
CREATE INDEX IF NOT EXISTS idx_arch_changes_created ON arch_changes(created_at);

-- ============================================================================
-- 7. AI 助手指引表 (arch_ai_guide) - 专门为 AI 助手准备的快速入门指南
-- ============================================================================

CREATE TABLE IF NOT EXISTS arch_ai_guide (
    -- 主键
    id TEXT PRIMARY KEY,
    
    -- 指引类型: overview | quickstart | pattern | convention | faq
    guide_type TEXT NOT NULL CHECK (guide_type IN ('overview', 'quickstart', 'pattern', 'convention', 'faq')),
    
    -- 标题
    title TEXT NOT NULL,
    
    -- 内容
    content TEXT NOT NULL,
    
    -- 关键词 (用于检索)
    keywords TEXT,  -- JSON array
    
    -- 相关模块
    related_modules TEXT,  -- JSON array
    
    -- 优先级 (检索排序用)
    priority INTEGER DEFAULT 100,
    
    -- 创建和更新时间
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_arch_ai_guide_type ON arch_ai_guide(guide_type);
CREATE INDEX IF NOT EXISTS idx_arch_ai_guide_priority ON arch_ai_guide(priority);

-- ============================================================================
-- 8. 触发器：自动更新 updated_at
-- ============================================================================

CREATE TRIGGER IF NOT EXISTS update_arch_modules_timestamp 
AFTER UPDATE ON arch_modules
BEGIN
    UPDATE arch_modules SET updated_at = CURRENT_TIMESTAMP WHERE id = NEW.id;
END;

CREATE TRIGGER IF NOT EXISTS update_arch_components_timestamp 
AFTER UPDATE ON arch_components
BEGIN
    UPDATE arch_components SET updated_at = CURRENT_TIMESTAMP WHERE id = NEW.id;
END;

CREATE TRIGGER IF NOT EXISTS update_arch_decisions_timestamp 
AFTER UPDATE ON arch_decisions
BEGIN
    UPDATE arch_decisions SET updated_at = CURRENT_TIMESTAMP WHERE id = NEW.id;
END;

CREATE TRIGGER IF NOT EXISTS update_arch_evolution_timestamp 
AFTER UPDATE ON arch_evolution
BEGIN
    UPDATE arch_evolution SET updated_at = CURRENT_TIMESTAMP WHERE id = NEW.id;
END;

CREATE TRIGGER IF NOT EXISTS update_arch_ai_guide_timestamp 
AFTER UPDATE ON arch_ai_guide
BEGIN
    UPDATE arch_ai_guide SET updated_at = CURRENT_TIMESTAMP WHERE id = NEW.id;
END;

-- ============================================================================
-- 9. 视图：模块依赖关系图
-- ============================================================================

CREATE VIEW IF NOT EXISTS v_module_dependency_graph AS
SELECT 
    m_from.id as from_module_id,
    m_from.name as from_module_name,
    d.dep_type,
    d.strength,
    m_to.id as to_module_id,
    m_to.name as to_module_name,
    d.description
FROM arch_dependencies d
JOIN arch_modules m_from ON d.from_id = m_from.id
JOIN arch_modules m_to ON d.to_id = m_to.id
WHERE d.from_type = 'module' AND d.to_type = 'module';

-- ============================================================================
-- 10. 视图：组件概览
-- ============================================================================

CREATE VIEW IF NOT EXISTS v_component_overview AS
SELECT 
    c.id,
    c.name,
    c.type,
    c.trinity_role,
    c.status,
    m.name as module_name,
    m.layer as module_layer,
    c.description
FROM arch_components c
JOIN arch_modules m ON c.module_id = m.id
WHERE c.status = 'active'
ORDER BY m.layer, m.name, c.type;
