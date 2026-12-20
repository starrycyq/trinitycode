"""
TrinityCode 高级示例 - AI 助手完整工作流

这个示例展示 AI 助手如何使用 TrinityCode 完成复杂任务。

场景: 分析项目代码，识别问题，生成测试
"""
import sys
import json
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent.parent / 'src'))

from trinitycode.core.trinity.workflow import TrinityEngine


class AIAssistant:
    """模拟 AI 助手使用 TrinityCode"""
    
    def __init__(self):
        self.engine = TrinityEngine()
        self._load_manual()
    
    def _load_manual(self):
        """加载系统说明书"""
        # AI 助手应该首先读取自己的说明书
        # 从 ai_instructions 表获取
        self.available_nodes = self.engine.list_nodes()
        self.available_presets = self.engine.list_presets()
    
    def show_capabilities(self):
        """展示可用能力"""
        print("=" * 50)
        print("TrinityCode 可用节点:")
        print("=" * 50)
        for node_id in self.available_nodes[:10]:
            node = self.engine.get_node(node_id)
            print(f"  {node_id}: {node.get('name')}")
        print(f"  ... 共 {len(self.available_nodes)} 个节点")
        
        print("\n" + "=" * 50)
        print("TrinityCode 可用预设:")
        print("=" * 50)
        for preset_id in self.available_presets:
            preset = self.engine.get_preset(preset_id)
            print(f"  {preset_id}: {preset.get('name')}")
    
    def analyze_code(self, code: str, file_path: str):
        """分析代码"""
        # 步骤1: 函数分析
        result = self.engine.execute_node('node_function_analyzer', {
            'source_code': code,
            'function_name': self._extract_function_name(code),
            'file_path': file_path
        })
        
        if result.success:
            analysis = json.loads(result.output) if result.output.startswith('{') else result.output
            return analysis
        return None
    
    def check_security(self, code: str):
        """安全检查"""
        result = self.engine.execute_node('node_security_checker', {
            'source_code': code
        })
        return result.output if result.success else None
    
    def generate_tests(self, code: str, function_name: str):
        """生成测试"""
        result = self.engine.execute_node('node_test_generator', {
            'source_code': code,
            'function_name': function_name
        })
        return result.output if result.success else None
    
    def _extract_function_name(self, code: str) -> str:
        """简单提取函数名"""
        import re
        match = re.search(r'def\s+(\w+)\s*\(', code)
        return match.group(1) if match else 'unknown'
    
    def close(self):
        self.engine.close()


def main():
    # AI 助手初始化
    assistant = AIAssistant()
    
    # 展示能力
    assistant.show_capabilities()
    
    # 示例代码
    code = '''
def process_payment(amount, currency='USD'):
    """处理支付"""
    if amount <= 0:
        raise ValueError("金额必须大于0")
    
    # 模拟支付处理
    fee = amount * 0.02
    total = amount + fee
    
    return {
        'status': 'success',
        'amount': amount,
        'fee': fee,
        'total': total,
        'currency': currency
    }
'''
    
    print("\n" + "=" * 50)
    print("执行分析任务")
    print("=" * 50)
    
    # 1. 分析代码
    print("\n1. 代码分析...")
    analysis = assistant.analyze_code(code, 'payment.py')
    if analysis:
        print(f"   分析结果: {type(analysis)}")
    
    # 2. 安全检查
    print("\n2. 安全检查...")
    security = assistant.check_security(code)
    print(f"   检查完成")
    
    # 3. 生成测试
    print("\n3. 生成测试...")
    tests = assistant.generate_tests(code, 'process_payment')
    print(f"   测试生成完成")
    
    assistant.close()
    print("\n✓ 任务完成")


if __name__ == '__main__':
    main()
