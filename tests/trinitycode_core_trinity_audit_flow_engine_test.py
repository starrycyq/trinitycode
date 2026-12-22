

import pytest
from trinitycode.core.trinity.audit_flow.engine import _truncate_source


def test__truncate_source_short_src():
    # src shorter than default limit: should return unchanged
    src = "def foo():\n    pass\n"
    result = _truncate_source(src)
    assert result == src


def test__truncate_source_long_src_truncated():
    # src longer than default limit (8000): should truncate and append message
    src = "x" * 9000
    result = _truncate_source(src)
    assert result == "x" * 8000 + "\n    # ⚠ 源码已截断（9000 字符，只展示前 8000）——完整源码见文件"


def test__truncate_source_mega_function_full_source():
    # complexity > 25 with src longer than limit: should return full src unchanged
    src = "x" * 9000
    result = _truncate_source(src, limit=8000, complexity=26)
    assert result == src


def test__truncate_source_mega_short_src():
    # complexity > 25 but src shorter than limit: should return src unchanged
    src = "x" * 100
    result = _truncate_source(src, limit=8000, complexity=30)
    assert result == src


def test__truncate_source_complexity_25_not_mega():
    # complexity exactly 25: should NOT trigger mega path, should truncate
    src = "x" * 9000
    result = _truncate_source(src, limit=8000, complexity=25)
    assert result == "x" * 8000 + "\n    # ⚠ 源码已截断（9000 字符，只展示前 8000）——完整源码见文件"


def test__truncate_source_custom_limit():
    # custom limit smaller than default: should truncate at custom limit
    src = "x" * 500
    result = _truncate_source(src, limit=100, complexity=0)
    assert result == "x" * 100 + "\n    # ⚠ 源码已截断（500 字符，只展示前 100）——完整源码见文件"


def test__truncate_source_empty_src():
    # empty src: should return empty string
    result = _truncate_source("")
    assert result == ""


def test__truncate_source_limit_zero():
    # limit=0 with non-empty src: should truncate to empty prefix + message
    src = "x" * 100
    result = _truncate_source(src, limit=0, complexity=0)
    assert result == "\n    # ⚠ 源码已截断（100 字符，只展示前 0）——完整源码见文件"


def test__truncate_source_message_content():
    # verify the truncation message contains correct lengths
    src = "a" * 10000
    result = _truncate_source(src, limit=5000, complexity=0)
    expected_msg = "\n    # ⚠ 源码已截断（10000 字符，只展示前 5000）——完整源码见文件"
    assert result == "a" * 5000 + expected_msg


def test__truncate_source_exact_limit():
    # src length exactly equals limit: should return src unchanged (boundary)
    src = "x" * 8000
    result = _truncate_source(src, limit=8000, complexity=0)
    assert result == src


def test__truncate_source_mega_with_custom_limit():
    # complexity > 25 with custom limit: mega path overrides, returns full src
    src = "x" * 20000
    result = _truncate_source(src, limit=5000, complexity=30)
    assert result == src


def test__truncate_source_mega_with_large_limit():
    # complexity > 25 and limit already >= len(src): no change needed
    src = "x" * 100
    result = _truncate_source(src, limit=200, complexity=30)
    assert result == src


def test__truncate_source_negative_limit():
    # negative limit: len(src) > negative limit, should truncate to empty + message
    src = "x" * 50
    result = _truncate_source(src, limit=-1, complexity=0)
    assert result == "\n    # ⚠ 源码已截断（50 字符，只展示前 -1）——完整源码见文件"

import pytest
from trinitycode.core.trinity.audit_flow.engine import _truncate_source


def test__truncate_source_exact_limit_boundary():
    # Boundary: src length exactly equals limit (non-mega) — len(src) <= limit is True,
    # should return src unchanged without truncation message.
    src = "x" * 8000
    result = _truncate_source(src, limit=8000, complexity=0)
    assert result == src
    assert "截断" not in result


def test__truncate_source_mega_short_source():
    # Path: complexity > 25 but src shorter than limit — max(limit, len(src)) stays at limit,
    # len(src) <= limit, src returned unchanged. Verifies mega branch doesn't corrupt short input.
    src = "def foo(): return 42"
    result = _truncate_source(src, limit=8000, complexity=30)
    assert result == src
    assert "截断" not in result


def test__truncate_source_truncation_message_format():
    # Verify exact truncation message: correct total char count and shown count in the notice.
    src = "a" * 100
    result = _truncate_source(src, limit=50, complexity=0)
    expected = "a" * 50 + "\n    # ⚠ 源码已截断（100 字符，只展示前 50）——完整源码见文件"
    assert result == expected

import pytest
from trinitycode.core.trinity.audit_flow.engine import _truncate_source


def test__truncate_source_negative_limit():
    # 缺陷：limit 为负数时，len(src) <= limit 为 False，走截断分支
    # src[:-N] 对负数切片会从头截取，产生非预期结果
    src = "hello world"
    result = _truncate_source(src, limit=-1, complexity=0)
    # 期望：负数 limit 应被视为无效输入，函数应返回 src 原样或抛出异常
    # 当前 bug：src[:-1] = "hello worl" + 截断提示，语义错误
    assert "截断" not in result


def test__truncate_source_complexity_25_boundary():
    # 边界：complexity=25 不触发 mega（>25 才触发），应正常截断
    src = "x" * 10000
    result = _truncate_source(src, limit=8000, complexity=25)
    assert len(result) > 8000  # 含截断提示
    assert "截断" in result
    assert result.startswith("x" * 8000)


def test__truncate_source_complexity_26_boundary():
    # 边界：complexity=26 触发 mega，应返回完整源码不截断
    src = "x" * 10000
    result = _truncate_source(src, limit=8000, complexity=26)
    assert result == src
    assert "截断" not in result

import pytest
from unittest.mock import patch
from trinitycode.core.trinity.audit_flow.engine import _project_root_for


def test__project_root_for_python_calls_infer_module_path():
    # 缺陷/边界: language="python" 时应调用 infer_module_path 并直接返回其结果
    with patch(
        "trinitycode.core.trinity.audit_flow.engine.infer_module_path",
        return_value=("src", "mymodule"),
    ) as mock:
        result = _project_root_for("python", "/path/to/file.py")
        mock.assert_called_once_with("/path/to/file.py")
        assert result == ("src", "mymodule")


def test__project_root_for_non_python_returns_stem_and_root():
    # 缺陷/边界: 非 python 语言应返回 (file_stem, _infer_project_root(file_path))
    with patch(
        "trinitycode.core.trinity.local_executors._infer_project_root",
        return_value="/project/root",
    ) as mock:
        result = _project_root_for("javascript", "/project/root/src/components/App.tsx")
        mock.assert_called_once_with("/project/root/src/components/App.tsx")
        assert result == ("App", "/project/root")


def test__project_root_for_case_sensitive_language():
    # 缺陷/边界: language 参数大小写敏感——"Python" 不等于 "python"，会走非 python 分支
    with patch(
        "trinitycode.core.trinity.local_executors._infer_project_root",
        return_value="/root",
    ) as mock:
        result = _project_root_for("Python", "/root/src/App.tsx")
        mock.assert_called_once_with("/root/src/App.tsx")
        assert result == ("App", "/root")


def test__project_root_for_empty_file_path():
    # 边界: 空 file_path 时 stem 为空字符串
    with patch(
        "trinitycode.core.trinity.local_executors._infer_project_root",
        return_value="/root",
    ) as mock:
        result = _project_root_for("javascript", "")
        mock.assert_called_once_with("")
        assert result == ("", "/root")


def test__project_root_for_file_no_extension():
    # 边界: 无扩展名的文件路径，stem 就是文件名本身
    with patch(
        "trinitycode.core.trinity.local_executors._infer_project_root",
        return_value="/root",
    ) as mock:
        result = _project_root_for("go", "/root/Makefile")
        mock.assert_called_once_with("/root/Makefile")
        assert result == ("Makefile", "/root")


def test__project_root_for_nested_path():
    # 边界: 深层嵌套路径，stem 只取文件名不含目录
    with patch(
        "trinitycode.core.trinity.local_executors._infer_project_root",
        return_value="/deep/root",
    ) as mock:
        result = _project_root_for("rust", "/deep/root/src/main.rs")
        mock.assert_called_once_with("/deep/root/src/main.rs")
        assert result == ("main", "/deep/root")


def test__project_root_for_python_does_not_call_infer_project_root():
    # 缺陷/边界: python 分支不应调用 _infer_project_root
    with patch(
        "trinitycode.core.trinity.audit_flow.engine.infer_module_path",
        return_value=("src", "mod"),
    ), patch(
        "trinitycode.core.trinity.local_executors._infer_project_root",
        return_value="/root",
    ) as mock_root:
        result = _project_root_for("python", "/path/to/file.py")
        mock_root.assert_not_called()
        assert result == ("src", "mod")


def test__project_root_for_non_python_does_not_call_infer_module_path():
    # 缺陷/边界: 非 python 分支不应调用 infer_module_path
    with patch(
        "trinitycode.core.trinity.audit_flow.engine.infer_module_path",
        return_value=("src", "mod"),
    ) as mock_path, patch(
        "trinitycode.core.trinity.local_executors._infer_project_root",
        return_value="/root",
    ):
        result = _project_root_for("java", "/root/src/Main.java")
        mock_path.assert_not_called()
        assert result == ("Main", "/root")

import pytest
from unittest.mock import patch
from trinitycode.core.trinity.audit_flow.engine import _project_root_for


def test__project_root_for_language_case_sensitive_falls_through():
    # 缺陷: language == "python" 是大小写敏感的，"Python" 会落入非 Python 分支
    # 期望: 应不区分大小写，或至少文档说明行为——当前 "Python" 走非 Python 分支
    with patch('trinitycode.core.trinity.local_executors._infer_project_root', return_value='/fake/root'):
        result = _project_root_for("Python", "/path/to/module.py")
        assert result == ("module", "/fake/root")


def test__project_root_for_non_python_infer_project_root_receives_full_file_path():
    # 验证 _infer_project_root 收到完整 file_path 而非 stem——正确性检查
    with patch('trinitycode.core.trinity.local_executors._infer_project_root', return_value='/fake/root') as mock:
        result = _project_root_for("rust", "src/subdir/main.rs")
        mock.assert_called_once_with("src/subdir/main.rs")
        assert result == ("main", "/fake/root")


def test__project_root_for_python_branch_does_not_call_infer_project_root():
    # Python 分支不应调用 _infer_project_root——分支隔离检查
    with patch('trinitycode.core.trinity.audit_flow.engine.infer_module_path', return_value=('mod', '/root')):
        with patch('trinitycode.core.trinity.local_executors._infer_project_root') as mock_not_called:
            result = _project_root_for("python", "/path/to/mod.py")
            mock_not_called.assert_not_called()
            assert result == ('mod', '/root')


def test__project_root_for_file_path_without_extension():
    # 边界: 无扩展名的文件路径，.stem 应返回完整文件名
    with patch('trinitycode.core.trinity.local_executors._infer_project_root', return_value='/fake/root'):
        result = _project_root_for("go", "src/main")
        assert result == ("main", "/fake/root")


def test__project_root_for_file_path_with_multiple_dots():
    # 边界: 多点文件名，.stem 只去掉最后一个扩展名
    with patch('trinitycode.core.trinity.local_executors._infer_project_root', return_value='/fake/root'):
        result = _project_root_for("javascript", "lib/utils.tar.gz")
        assert result == ("utils.tar", "/fake/root")


def test__project_root_for_javascript_language():
    # 验证其他语言（javascript）走非 Python 分支，stem 正确提取
    with patch('trinitycode.core.trinity.local_executors._infer_project_root', return_value='/fake/root') as mock:
        result = _project_root_for("javascript", "src/app.js")
        mock.assert_called_once_with("src/app.js")
        assert result == ("app", "/fake/root")



import pytest
from unittest.mock import patch
from trinitycode.core.trinity.audit_flow.engine import classify_failures_if_needed

def test_classify_failures_if_needed_passes_correct_args():
    with patch('trinitycode.core.trinity.audit_flow.engine.classify_failures_for') as mock:
        mock.return_value = {'category': 'syntax_error'}
        exec_result = {'stdout': 'some output', 'stderr': 'some error'}
        result = classify_failures_if_needed(exec_result, '/path/to/file.py', 'python')
        mock.assert_called_once_with('python', 'some output', 'some error', '/path/to/file.py')
        assert result == {'category': 'syntax_error'}

def test_classify_failures_if_needed_missing_keys_defaults_to_empty():
    with patch('trinitycode.core.trinity.audit_flow.engine.classify_failures_for') as mock:
        mock.return_value = {'category': 'ok'}
        exec_result = {}
        result = classify_failures_if_needed(exec_result, '/a/b.py', 'python')
        mock.assert_called_once_with('python', '', '', '/a/b.py')
        assert result == {'category': 'ok'}

def test_classify_failures_if_needed_none_stdout_value():
    # 显式 None 与缺失键同样规范化为空串（与 normalizes_explicit_none_output 统一）
    with patch('trinitycode.core.trinity.audit_flow.engine.classify_failures_for') as mock:
        mock.return_value = {'category': 'ok'}
        exec_result = {'stdout': None, 'stderr': None}
        classify_failures_if_needed(exec_result, '/a/b.py', 'python')
        args = mock.call_args[0]
        assert args[1] == ''
        assert args[2] == ''
        assert args[0] == 'python'
        assert args[3] == '/a/b.py'

def test_classify_failures_if_needed_none_stdout_passes_none_not_empty():
    # 同上：None 规范化为空串（轮间矛盾裁决——空串语义更稳，None 会让分类器崩溃）
    with patch('trinitycode.core.trinity.audit_flow.engine.classify_failures_for') as mock:
        mock.return_value = {'category': 'ok'}
        exec_result = {'stdout': None, 'stderr': None}
        classify_failures_if_needed(exec_result, '/a/b.py', 'python')
        args = mock.call_args[0]
        assert args[1] == ''
        assert args[2] == ''

import pytest
from unittest.mock import patch
from trinitycode.core.trinity.audit_flow.engine import classify_failures_if_needed

def test_classify_failures_if_needed_normalizes_explicit_none_output():
    # 缺陷：stdout/stderr 显式为 None 时 get 的默认值不会生效，应按空串传给分类器。
    with patch("trinitycode.core.trinity.audit_flow.engine.classify_failures_for") as mock:
        classify_failures_if_needed({"stdout": None, "stderr": None}, "mod.py")
        mock.assert_called_once_with("python", "", "", "mod.py")
        assert mock.call_args[0] == ("python", "", "", "mod.py")

def test_classify_failures_if_needed_forwards_custom_language_and_returns_result():
    # 边界：非默认 language/file_path 必须原样转发，且分类器返回值要透传。
    with patch("trinitycode.core.trinity.audit_flow.engine.classify_failures_for") as mock:
        mock.return_value = {"category": "syntax"}
        result = classify_failures_if_needed(
            {"stdout": "x", "stderr": "y"}, "src/a.js", language="javascript"
        )
        assert result == {"category": "syntax"}
        mock.assert_called_once_with("javascript", "x", "y", "src/a.js")

def test_classify_failures_if_needed_ignores_extra_exec_result_keys():
    # 边界：exec_result 中与输出无关的键不应改变分类入参。
    with patch("trinitycode.core.trinity.audit_flow.engine.classify_failures_for") as mock:
        classify_failures_if_needed(
            {"stdout": "o", "stderr": "e", "returncode": 1, "tests": []},
            "f.py",
        )
        mock.assert_called_once_with("python", "o", "e", "f.py")
        assert mock.call_args[0] == ("python", "o", "e", "f.py")

def test_classify_failures_if_needed_missing_keys_default_to_empty():
    # 边界：exec_result 缺少 stdout/stderr 键时，get 默认空串。
    with patch("trinitycode.core.trinity.audit_flow.engine.classify_failures_for") as mock:
        classify_failures_if_needed({}, "no_keys.py")
        mock.assert_called_once_with("python", "", "", "no_keys.py")
        assert mock.call_args[0] == ("python", "", "", "no_keys.py")

def test_classify_failures_if_needed_returns_classifier_result_identity():
    # 边界：分类器返回的对象必须原样透传（同一对象引用）。
    with patch("trinitycode.core.trinity.audit_flow.engine.classify_failures_for") as mock:
        sentinel = {"category": "runtime", "detail": "boom"}
        mock.return_value = sentinel
        result = classify_failures_if_needed({"stdout": "", "stderr": "err"}, "id.py")
        assert result is sentinel

def test_classify_failures_if_needed_default_language_is_python():
    # 边界：不传 language 时默认 "python"。
    with patch("trinitycode.core.trinity.audit_flow.engine.classify_failures_for") as mock:
        classify_failures_if_needed({"stdout": "s", "stderr": ""}, "d.py")
        mock.assert_called_once_with("python", "s", "", "d.py")
        assert mock.call_args[0][0] == "python"

import pytest
from unittest.mock import patch, MagicMock
from trinitycode.core.trinity.audit_flow.engine import classify_failures_if_needed

def test_classify_failures_if_needed_none_stdout_stderr():
    exec_result = {'stdout': None, 'stderr': None}
    with patch('trinitycode.core.trinity.audit_flow.engine.classify_failures_for') as mock_classify:
        mock_classify.return_value = {'category': 'ok'}
        classify_failures_if_needed(exec_result, 'test.py', 'python')
        call_args = mock_classify.call_args
        assert call_args[0][1] == '', f'stdout 应为空字符串，实际收到 {call_args[0][1]!r}'
        assert call_args[0][2] == '', f'stderr 应为空字符串，实际收到 {call_args[0][2]!r}'

def test_classify_failures_if_needed_missing_keys_defaults_to_empty():
    exec_result = {}
    with patch('trinitycode.core.trinity.audit_flow.engine.classify_failures_for') as mock_classify:
        mock_classify.return_value = {'category': 'ok'}
        classify_failures_if_needed(exec_result, 'test.py', 'python')
        call_args = mock_classify.call_args
        assert call_args[0][1] == '', f'缺失 stdout 键时应返回空字符串，实际 {call_args[0][1]!r}'
        assert call_args[0][2] == '', f'缺失 stderr 键时应返回空字符串，实际 {call_args[0][2]!r}'

def test_classify_failures_if_needed_argument_order():
    exec_result = {'stdout': 'out', 'stderr': 'err'}
    with patch('trinitycode.core.trinity.audit_flow.engine.classify_failures_for') as mock_classify:
        mock_classify.return_value = {'category': 'ok'}
        classify_failures_if_needed(exec_result, 'test.py', 'python')
        call_args = mock_classify.call_args
        assert call_args[0][0] == 'python', f"第一个参数应为 language='python'，实际 {call_args[0][0]!r}"
        assert call_args[0][1] == 'out', f"第二个参数应为 stdout='out'，实际 {call_args[0][1]!r}"
        assert call_args[0][2] == 'err', f"第三个参数应为 stderr='err'，实际 {call_args[0][2]!r}"
        assert call_args[0][3] == 'test.py', f"第四个参数应为 file_path='test.py'，实际 {call_args[0][3]!r}"

def test_classify_failures_if_needed_default_language_is_python():
    exec_result = {'stdout': 'out', 'stderr': 'err'}
    with patch('trinitycode.core.trinity.audit_flow.engine.classify_failures_for') as mock_classify:
        mock_classify.return_value = {'category': 'ok'}
        classify_failures_if_needed(exec_result, 'test.py')
        call_args = mock_classify.call_args
        assert call_args[0][0] == 'python', f"默认 language 应为 'python'，实际 {call_args[0][0]!r}"

def test_classify_failures_if_needed_return_value_passthrough():
    exec_result = {'stdout': 'out', 'stderr': 'err'}
    expected = {'category': 'syntax_error', 'detail': 'IndentationError'}
    with patch('trinitycode.core.trinity.audit_flow.engine.classify_failures_for') as mock_classify:
        mock_classify.return_value = expected
        result = classify_failures_if_needed(exec_result, 'test.py', 'python')
        assert result == expected, f'应原样返回 classify_failures_for 结果，实际 {result!r}'
        assert result is not None, '返回值不应为 None'

def test_classify_failures_if_needed_called_exactly_once():
    exec_result = {'stdout': 'out', 'stderr': 'err'}
    with patch('trinitycode.core.trinity.audit_flow.engine.classify_failures_for') as mock_classify:
        mock_classify.return_value = {'category': 'ok'}
        classify_failures_if_needed(exec_result, 'test.py', 'python')
        assert mock_classify.call_count == 1, f'classify_failures_for 应被调用 1 次，实际 {mock_classify.call_count} 次'

def test_classify_failures_if_needed_empty_string_stdout_stderr():
    exec_result = {'stdout': '', 'stderr': ''}
    with patch('trinitycode.core.trinity.audit_flow.engine.classify_failures_for') as mock_classify:
        mock_classify.return_value = {'category': 'ok'}
        classify_failures_if_needed(exec_result, 'test.py', 'python')
        call_args = mock_classify.call_args
        assert call_args[0][1] == '', f'空字符串 stdout 应原样传递，实际 {call_args[0][1]!r}'
        assert call_args[0][2] == '', f'空字符串 stderr 应原样传递，实际 {call_args[0][2]!r}'