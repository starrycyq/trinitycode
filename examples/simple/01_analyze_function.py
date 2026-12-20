"""
TrinityCode 简单示例 - 执行单个节点

这个示例展示如何使用 TrinityCode 分析一个函数。
"""
import sys
from pathlib import Path

# 添加项目路径
sys.path.insert(0, str(Path(__file__).parent.parent.parent / 'src'))

from trinitycode.core.trinity.workflow import TrinityEngine


def main():
    # 1. 创建引擎
    engine = TrinityEngine()
    
    # 2. 准备输入数据
    source_code = '''
def calculate_discount(price, customer_type):
    """计算折扣价格"""
    if customer_type == 'vip':
        return price * 0.8
    elif customer_type == 'member':
        return price * 0.9
    else:
        return price
'''
    
    # 3. 执行函数分析节点
    result = engine.execute_node('node_function_analyzer', {
        'source_code': source_code,
        'function_name': 'calculate_discount',
        'file_path': 'pricing.py'
    })
    
    # 4. 处理结果
    if result.success:
        print("分析结果:")
        print(result.output)
    else:
        print(f"执行失败: {result.error}")
    
    engine.close()


if __name__ == '__main__':
    main()
