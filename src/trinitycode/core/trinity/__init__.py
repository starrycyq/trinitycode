"""核心模块（审计驱动 v3.2.0）。

审计路径：audit_flow（策略映射表 spec.py + 语言映射表 langs.py + 唯一编排器 engine.py + 调度 dispatch.py）
共享层：audit_runner — 扫描项目 + 并发跑审计 + checkpoint + 汇总
账本层：ledger — 单元级状态记录（完成即提交、只追加、hash 失效重审）
验证层：verify — 修复验证闭环（红/绿分账）
"""
