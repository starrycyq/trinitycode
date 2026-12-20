"""
TrinityCode 高级示例 - 完整测试工作流

这个示例展示如何使用预设工作流生成测试。
"""
import sys
import asyncio
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent.parent / 'src'))

from trinitycode.core.trinity.workflow import TrinityEngine


async def main():
    engine = TrinityEngine()
    
    # 项目路径
    source_path = Path(__file__).parent.parent.parent / 'test_target' / 'sample.py'
    
    # 执行单元测试预设工作流
    # 注意: 需要配置 LLM adapter 才能真正执行
    result = await engine.execute_preset('preset_unit_test', {
        'source_path': str(source_path)
    })
    
    if result.get('success'):
        print("测试生成完成!")
        print(f"生成的测试:\n{result.get('test_code', 'N/A')}")
    else:
        print(f"工作流执行失败: {result.get('error')}")
    
    engine.close()


if __name__ == '__main__':
    asyncio.run(main())
