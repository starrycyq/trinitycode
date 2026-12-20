"""
TrinityCode 简单示例 - 安全检查

这个示例展示如何使用 TrinityCode 检查代码安全问题。
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent.parent / 'src'))

from trinitycode.core.trinity.workflow import TrinityEngine


def main():
    engine = TrinityEngine()
    
    # 包含潜在安全问题的代码
    vulnerable_code = '''
import os

def delete_file(filename):
    """删除文件 - 存在路径遍历漏洞"""
    os.system(f"rm {filename}")  # 命令注入风险

def get_user(user_id):
    """获取用户 - 存在SQL注入风险"""
    query = f"SELECT * FROM users WHERE id = {user_id}"
    return execute_query(query)
'''
    
    result = engine.execute_node('node_security_checker', {
        'source_code': vulnerable_code
    })
    
    if result.success:
        print("安全检查结果:")
        print(result.output)
    else:
        print(f"检查失败: {result.error}")
    
    engine.close()


if __name__ == '__main__':
    main()
