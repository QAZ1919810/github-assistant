"""
github-assistant 项目的测试运行脚本。
以统一配置运行全部测试并输出结果报告。
"""

import unittest
import sys
import os
from io import StringIO

# 将项目根目录加入模块搜索路径
project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, project_root)

def run_all_tests():
    """运行测试套件中的全部测试。"""
    # 自动发现并运行所有测试
    loader = unittest.TestLoader()
    start_dir = os.path.dirname(__file__)
    suite = loader.discover(start_dir, pattern='test_*.py')
    
    # 以详细模式运行测试
    runner = unittest.TextTestRunner(
        verbosity=2,
        stream=sys.stdout,
        buffer=True
    )
    
    result = runner.run(suite)
    
    # 打印汇总信息
    print("\n" + "="*50)
    print("TEST SUMMARY")
    print("="*50)
    print(f"Tests run: {result.testsRun}")
    print(f"Failures: {len(result.failures)}")
    print(f"Errors: {len(result.errors)}")
    print(f"Skipped: {len(result.skipped) if hasattr(result, 'skipped') else 0}")
    
    if result.failures:
        print("\nFAILURES:")
        for test, traceback in result.failures:
            print(f"- {test}: {traceback}")
    
    if result.errors:
        print("\nERRORS:")
        for test, traceback in result.errors:
            print(f"- {test}: {traceback}")
    
    # 返回是否全部通过
    return len(result.failures) == 0 and len(result.errors) == 0

def run_specific_test(test_module):
    """运行指定的测试模块。"""
    try:
        module = __import__(f'tests.{test_module}', fromlist=[test_module])
        suite = unittest.TestLoader().loadTestsFromModule(module)
        runner = unittest.TextTestRunner(verbosity=2)
        result = runner.run(suite)
        return len(result.failures) == 0 and len(result.errors) == 0
    except ImportError as e:
        print(f"Error importing test module {test_module}: {e}")
        return False

if __name__ == '__main__':
    if len(sys.argv) > 1:
        # 运行指定测试模块
        test_module = sys.argv[1]
        success = run_specific_test(test_module)
    else:
        # 运行全部测试
        success = run_all_tests()
    
    sys.exit(0 if success else 1)
