# === _code_digest ===
import pytest
from trinitycode.core.trinity.audit_flow.units.llm import _code_digest

def test__code_digest_negative_omission_count():
    # Bug: when line count is between HEAD_LINES+1 and 2*HEAD_LINES,
    # omission count = len(lines) - 2*HEAD_LINES is negative.
    # e.g. 21 lines with HEAD_LINES=20 produces "省略 -19 行"
    code = "\n".join(f"line_{i}" for i in range(21))
    result = _code_digest(code)
    assert "省略 -" not in result

def test__code_digest_skeleton_full_signature():
    # Bug: skeleton entry includes full signature tokens like "foo(x,y):"
    # instead of just the bare symbol name "foo"
    code = "def foo(x,y):\n    pass\n"
    result = _code_digest(code)
    skeleton_section = result.split("## 代码骨架")[1] if "## 代码骨架" in result else ""
    assert "(" not in skeleton_section

def test__code_digest_nested_def_in_skeleton():
    # Bug: nested/indented definitions are included in skeleton.
    # docstring says "top-level symbol names" but strip() removes
    # indentation info, so nested defs pass the startswith check.
    code = "def outer():\n    def inner():\n        pass\n"
    result = _code_digest(code)
    skeleton_section = result.split("## 代码骨架")[1] if "## 代码骨架" in result else ""
    assert "inner" not in skeleton_section

def test__code_digest_empty_def_name():
    # Bug: "def " with no name after it produces skeleton entry "- def "
    # because name falls back to the whole stripped line "def "
    code = "def \n    pass\n"
    result = _code_digest(code)
    skeleton_section = result.split("## 代码骨架")[1] if "## 代码骨架" in result else ""
    assert "- def " not in skeleton_section

import pytest
from trinitycode.core.trinity.audit_flow.units.llm import _code_digest, _CODE_HEAD_LINES


def test__code_digest_negative_ellipsis_overlap():
    # Bug: 当 len(lines) 介于 _CODE_HEAD_LINES+1 与 2*_CODE_HEAD_LINES-1 之间时，
    # head 与 tail 重叠，省略行数 = len(lines) - 2*_CODE_HEAD_LINES 为负数
    n = _CODE_HEAD_LINES + 5
    code = "\n".join(f"line_{i}" for i in range(n))
    result = _code_digest(code)
    # 期望：省略行数不应为负；当前 bug 会输出 "省略 -15 行"
    assert "省略 -" not in result


def test__code_digest_skeleton_includes_nested_methods():
    # Bug: docstring 声明"顶层符号名列表"，但缩进的类方法也被捕获为顶层符号
    code = "class Foo:\n    def bar(self):\n        pass\n    def baz(self):\n        pass\n"
    result = _code_digest(code)
    # 期望：骨架只含顶层符号 Foo，不含方法 bar/baz
    assert "## 代码骨架" in result
    skeleton = result.split("## 代码骨架", 1)[1]
    assert "bar" not in skeleton
    assert "baz" not in skeleton
    assert "Foo" in skeleton


def test__code_digest_skeleton_name_includes_params():
    # Bug: def foo(self): 提取的 name 为 "foo(self):" 而非 "foo"——
    # lstrip 只去引号，不去括号和参数列表，导致骨架条目带噪声
    code = "def foo(self):\n    pass\n"
    result = _code_digest(code)
    # 期望：骨架条目为 "- foo"，不含 "(self):"
    assert "- foo(self):" not in result
    assert "## 代码骨架" in result
    skeleton = result.split("## 代码骨架", 1)[1]
    assert "- foo\n" in skeleton or skeleton.strip().splitlines()[-1] == "- foo"

# === feedback_fix ===
import pytest
import asyncio
from unittest.mock import AsyncMock, patch, MagicMock
from trinitycode.core.trinity.audit_flow.units.llm import feedback_fix


@pytest.mark.asyncio
async def test_feedback_fix_no_test_errors_keeps_original_code():
    # 边界: exec_result 无 error 且 classify 返回空 test_errors → 不进入循环，原样返回
    exec_result = {"passed": 1, "failed": 0, "stdout": "", "stderr": "", "error": ""}
    adapter = MagicMock()
    run_tests = MagicMock(return_value={"passed": 1, "failed": 0, "stdout": "", "stderr": "", "error": ""})
    with patch("trinitycode.core.trinity.audit_flow.units.llm.classify_failures_for",
               return_value=([], [])) as classify_mock:
        result = await feedback_fix(
            llm_adapter=adapter,
            prompt="p",
            test_code="original",
            exec_result=exec_result,
            validate_kwargs={},
            file_path="f.py",
            run_tests=run_tests,
            max_tokens=100,
        )
    assert result[0] == "original"
    assert result[1] == exec_result
    assert result[2] == []
    assert result[3] == []
    adapter.generate_with_metadata.assert_not_called()
    run_tests.assert_not_called()
    classify_mock.assert_called_once()


@pytest.mark.asyncio
async def test_feedback_fix_exec_error_without_test_errors_enters_loop():
    # 缺陷路径: exec_error 非空但 classify 返回空 test_errors → 应补入 test_errors 并进入修复循环
    exec_result = {"passed": 0, "failed": 1, "stdout": "", "stderr": "", "error": "collect error msg"}
    adapter = MagicMock()
    adapter.generate_with_metadata.return_value = MagicMock(content="fixed code")
    run_tests = MagicMock(return_value={"passed": 1, "failed": 0, "stdout": "", "stderr": "", "error": ""})
    with patch("trinitycode.core.trinity.audit_flow.units.llm.classify_failures_for",
               return_value=([], [])) as classify_mock, \
         patch("trinitycode.core.trinity.audit_flow.units.llm._validate",
               return_value=(True, "")) as validate_mock, \
         patch("trinitycode.core.trinity.audit_flow.units.llm.strip_code_fences",
               side_effect=lambda t: t):
        result = await feedback_fix(
            llm_adapter=adapter,
            prompt="p",
            test_code="code",
            exec_result=exec_result,
            validate_kwargs={},
            file_path="f.py",
            run_tests=run_tests,
            max_tokens=100,
        )
    assert result[0] == "fixed code"
    assert result[1] == {"passed": 1, "failed": 0, "stdout": "", "stderr": "", "error": ""}
    assert result[2] == []
    assert result[3] == []
    assert adapter.generate_with_metadata.call_count == 1
    assert validate_mock.call_count == 1
    assert run_tests.call_count == 1
    assert classify_mock.call_count == 2
    sent_prompt = adapter.generate_with_metadata.call_args.kwargs["prompt"]
    assert "collect error msg" in sent_prompt


@pytest.mark.asyncio
async def test_feedback_fix_invalid_candidate_breaks_and_keeps_previous():
    # 边界: LLM 返回无效代码 → break，保留上一版已验证代码与旧 exec_result，不被无效响应覆盖
    exec_result = {"passed": 0, "failed": 1, "stdout": "", "stderr": "", "error": ""}
    adapter = MagicMock()
    adapter.generate_with_metadata.return_value = MagicMock(content="invalid code")
    run_tests = MagicMock(return_value={"passed": 0, "failed": 1, "stdout": "", "stderr": "", "error": ""})
    with patch("trinitycode.core.trinity.audit_flow.units.llm.classify_failures_for",
               return_value=([], ["test error"])), \
         patch("trinitycode.core.trinity.audit_flow.units.llm._validate",
               return_value=(False, "bad syntax")) as validate_mock, \
         patch("trinitycode.core.trinity.audit_flow.units.llm.strip_code_fences",
               side_effect=lambda t: t):
        result = await feedback_fix(
            llm_adapter=adapter,
            prompt="p",
            test_code="valid_v1",
            exec_result=exec_result,
            validate_kwargs={},
            file_path="f.py",
            run_tests=run_tests,
            max_tokens=100,
        )
    assert result[0] == "valid_v1"
    assert result[1] == exec_result
    assert result[2] == []
    assert result[3] == ["test error"]
    validate_mock.assert_called_once_with("python", "invalid code", {})
    run_tests.assert_not_called()


@pytest.mark.asyncio
async def test_feedback_fix_findings_preserved_across_rounds():
    # 缺陷: 循环内 classify 覆盖 findings，中间轮次发现的 bug 丢失；期望保留各轮 findings 的并集
    exec_result = {"passed": 0, "failed": 1, "stdout": "", "stderr": "", "error": ""}
    adapter = MagicMock()
    adapter.generate_with_metadata.return_value = MagicMock(content="fixed code")
    classify_calls = [
        (["bug A"], ["test error"]),
        (["bug B"], ["test error"]),
        ([], ["test error"]),
    ]
    with patch("trinitycode.core.trinity.audit_flow.units.llm.classify_failures_for",
               side_effect=classify_calls) as classify_mock, \
         patch("trinitycode.core.trinity.audit_flow.units.llm._validate",
               return_value=(True, "")), \
         patch("trinitycode.core.trinity.audit_flow.units.llm.strip_code_fences",
               side_effect=lambda t: t):
        result = await feedback_fix(
            llm_adapter=adapter,
            prompt="p",
            test_code="code",
            exec_result=exec_result,
            validate_kwargs={},
            file_path="f.py",
            run_tests=lambda c: {"passed": 0, "failed": 1, "stdout": "", "stderr": "", "error": ""},
            max_tokens=100,
            max_rounds=2,
        )
    assert classify_mock.call_count == 3
    prompts = [c.kwargs["prompt"] for c in adapter.generate_with_metadata.call_args_list]
    assert "bug A" in prompts[0]
    assert "bug B" in prompts[1]
    assert adapter.generate_with_metadata.call_count == 2
    # 期望值: 修复过程中各轮发现的 bug 应全部保留（并集）；当前实现只返回最后一轮 findings
    assert set(result[2]) == {"bug A", "bug B"}


@pytest.mark.asyncio
async def test_feedback_fix_async_run_tests_is_awaited():
    # 异步依赖: run_tests 返回协程时必须 await，结果正确合并进返回值
    exec_result = {"passed": 0, "failed": 1, "stdout": "", "stderr": "", "error": ""}
    adapter = MagicMock()
    adapter.generate_with_metadata.return_value = MagicMock(content="fixed code")
    run_tests = AsyncMock(return_value={"passed": 3, "failed": 0, "stdout": "", "stderr": "", "error": ""})
    with patch("trinitycode.core.trinity.audit_flow.units.llm.classify_failures_for",
               side_effect=[([], ["err"]), ([], [])]), \
         patch("trinitycode.core.trinity.audit_flow.units.llm._validate",
               return_value=(True, "")), \
         patch("trinitycode.core.trinity.audit_flow.units.llm.strip_code_fences",
               side_effect=lambda t: t):
        result = await feedback_fix(
            llm_adapter=adapter,
            prompt="p",
            test_code="code",
            exec_result=exec_result,
            validate_kwargs={},
            file_path="f.py",
            run_tests=run_tests,
            max_tokens=100,
        )
    assert result[0] == "fixed code"
    assert result[1] == {"passed": 3, "failed": 0, "stdout": "", "stderr": "", "error": ""}
    assert result[2] == []
    assert result[3] == []
    run_tests.assert_awaited_once_with("fixed code")

# === _code_digest ===


# === feedback_fix ===


# === generate_validated ===

