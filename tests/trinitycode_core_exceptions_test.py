import pytest

from trinitycode.core.exceptions import (
    handle_error,
    FileOperationError,
    TrinityCodeError,
    TrinityTimeoutError,
    ConfigurationError,
)


def test_handle_error_file_not_found_without_filename_keeps_message():
    # Bug: message 只拼 error.filename；手动 raise 的 FileNotFoundError 没有 filename
    # → 生成 "File not found: None"，原始错误信息被完全丢弃。
    err = FileNotFoundError("No such file or directory: 'missing.txt'")
    result = handle_error(err, {"op": "read"})

    assert isinstance(result, FileOperationError)
    assert result.cause is err
    assert result.details == {"op": "read"}
    assert "None" not in str(result)
    assert "missing.txt" in str(result)


def test_handle_error_permission_error_without_filename_keeps_message():
    # Bug: 同上，PermissionError 无 filename 时 message 变成 "Permission denied: None"，
    # 业务上应保留原始 strerror/描述。
    err = PermissionError("operation not permitted by sandbox policy")
    result = handle_error(err)

    assert isinstance(result, FileOperationError)
    assert result.cause is err
    assert "None" not in str(result)
    assert "sandbox policy" in str(result)


def test_handle_error_does_not_alias_caller_context():
    # Bug: details = context or {} 直接复用调用方 dict，错误对象后续写入 details
    # 会污染调用方的 context（共享可变状态）；应做拷贝。
    context = {"node": "n1"}
    result = handle_error(ValueError("boom"), context)

    assert result.details == {"node": "n1"}
    result.details["injected"] = True
    assert context == {"node": "n1"}

# === TrinityCodeError ===
import pytest
from trinitycode.core.exceptions import TrinityCodeError

def test_trinitycodeerror_accepts_valid_message_and_details():
    err = TrinityCodeError('boom', {'k': 'v'})
    assert err.message == 'boom'
    assert err.details == {'k': 'v'}

def test_trinitycodeerror_defaults_details_to_empty_dict():
    err = TrinityCodeError('boom')
    assert err.details == {}

def test_trinitycodeerror_str_without_cause():
    err = TrinityCodeError('boom')
    assert str(err) == 'boom'

def test_trinitycodeerror_str_with_cause():
    inner = ValueError('inner')
    err = TrinityCodeError('boom', cause=inner)
    assert str(err) == 'boom (caused by: inner)'

def test_trinitycodeerror_details_not_shared_after_construction():
    details = {'a': 1}
    err = TrinityCodeError('boom', details=details)
    details['b'] = 2
    assert err.details == {'a': 1}


def test_configurationerror_inherits_from_trinitycodeerror():
    err = ConfigurationError("msg")
    assert isinstance(err, TrinityCodeError)

def test_configurationerror_preserves_message():
    err = ConfigurationError("bad config value")
    assert str(err) == "bad config value"

def test_configurationerror_can_be_raised_and_caught():
    with pytest.raises(ConfigurationError) as exc_info:
        raise ConfigurationError("config failure")
    assert str(exc_info.value) == "config failure"

# === NodeError ===
import pytest
from trinitycode.core.exceptions import NodeError, TrinityCodeError

def test_nodeerror_inherits_trinitycode_error():
    # 不变量：NodeError 必须继承自 TrinityCodeError
    assert issubclass(NodeError, TrinityCodeError)

def test_nodeerror_is_exception_subclass():
    # 不变量：NodeError 必须是 Exception 的子类，才能被 raise/catch
    assert issubclass(NodeError, Exception)

def test_nodeerror_carries_message():
    # 不变量：NodeError 应该能携带并传递错误消息
    err = NodeError("node operation failed")
    assert str(err) == "node operation failed"

# === AnalyzerError ===
import pytest
from trinitycode.core.exceptions import AnalyzerError, NodeError

def test_analyzererror_inherits_nodeerror():
    # Invariant: AnalyzerError must be a subclass of NodeError
    assert issubclass(AnalyzerError, NodeError)

def test_analyzererror_is_exception_with_message():
    # Invariant: AnalyzerError must be an Exception carrying a message
    err = AnalyzerError("analyzer failure")
    assert isinstance(err, Exception)
    assert str(err) == "analyzer failure"

def test_analyzererror_preserves_message_in_args():
    # Invariant: AnalyzerError should store the message in args tuple
    msg = "missing reference"
    err = AnalyzerError(msg)
    assert err.args[0] == msg

# === GeneratorError ===
import pytest
from trinitycode.core.exceptions import GeneratorError

def test_generatorerror_repr_includes_message():
    # Defect: No __repr__ defined — error objects are undebuggable
    err = GeneratorError("generator failed")
    r = repr(err)
    assert "GeneratorError" in r
    assert "generator failed" in r

def test_generatorerror_stores_message_attribute():
    # Defect: No __init__ storing message — error carries no diagnostic info
    err = GeneratorError("boom")
    assert getattr(err, "message", None) == "boom"

# === WorkflowError ===
 
import pytest
from trinitycode.core.exceptions import WorkflowError, TrinityCodeError

def test_workflowerror_module_imports():
    # 不变量：模块必须可导入，且 WorkflowError 是类
    assert WorkflowError is not None
    assert isinstance(WorkflowError, type)

def test_workflowerror_carries_message():
    # 不变量：异常应能携带消息字符串
    err = WorkflowError("workflow failed")
    assert str(err) == "workflow failed"

def test_workflowerror_inherits_base():
    # 不变量：WorkflowError 必须继承 TrinityCodeError
    assert issubclass(WorkflowError, TrinityCodeError)

# === CacheError ===
import pytest
from trinitycode.core.exceptions import CacheError, TrinityCodeError

def test_cacheerror_accepts_message():
    err = CacheError("cache miss")
    assert isinstance(err, CacheError)
    assert str(err) == "cache miss"

def test_cacheerror_is_subclass():
    assert issubclass(CacheError, TrinityCodeError)

def test_cacheerror_can_be_raised_and_caught():
    with pytest.raises(CacheError) as exc_info:
        raise CacheError("test")
    assert isinstance(exc_info.value, CacheError)
    assert str(exc_info.value) == "test"

def test_cacheerror_can_be_raised_as_base():
    with pytest.raises(TrinityCodeError) as exc_info:
        raise CacheError("test")
    assert isinstance(exc_info.value, CacheError)
    assert str(exc_info.value) == "test"

def test_cacheerror_default_construction():
    err = CacheError()
    assert isinstance(err, CacheError)
    assert str(err) == ""

# === LLMError ===
import pytest
from trinitycode.core.exceptions import LLMError, TrinityCodeError

def test_llmerror_instantiation_with_message():
    err = LLMError("provider down")
    assert isinstance(err, TrinityCodeError)
    assert str(err) == "provider down"

def test_llmerror_no_args():
    err = LLMError()
    assert isinstance(err, TrinityCodeError)
    assert str(err) == ""

def test_llmerror_is_exception_subclass():
    assert issubclass(LLMError, Exception)
    assert issubclass(LLMError, TrinityCodeError)

def test_llmerror_can_be_raised_and_caught():
    with pytest.raises(LLMError) as exc_info:
        raise LLMError("timeout")
    assert str(exc_info.value) == "timeout"

def test_llmerror_preserves_message_through_inheritance():
    base = TrinityCodeError("base msg")
    child = LLMError("child msg")
    assert child.args == ("child msg",)
    assert isinstance(child, TrinityCodeError)

# === FileOperationError ===
 
import pytest
from trinitycode.core.exceptions import FileOperationError

def test_fileoperationerror_carries_file_path():
    # Defect: no __init__ defined — FileOperationError cannot carry file_path context
    err = FileOperationError("read failed", file_path="/data/config.yaml")
    assert err.file_path == "/data/config.yaml"

def test_fileoperationerror_carries_operation_type():
    # Defect: no __init__ defined — FileOperationError cannot carry operation_type context
    err = FileOperationError("write failed", operation_type="delete")
    assert err.operation_type == "delete"

def test_fileoperationerror_basic_instantiation():
    # Normal path: basic construction and message preservation work
    err = FileOperationError("test error")
    assert str(err) == "test error"
    assert isinstance(err, FileOperationError)

# === SecurityError ===
import pickle
import pytest
from trinitycode.core.exceptions import SecurityError
from trinitycode.core.exceptions import TrinityCodeError


def test_SecurityError_preserves_message():
    # 不变量：异常构造后 .args 应包含传入的消息
    err = SecurityError("access denied")
    assert err.args[0] == "access denied"


def test_SecurityError_can_be_raised_and_caught():
    # 不变量：SecurityError 可抛出且可被捕获为 Exception 基类
    with pytest.raises(SecurityError) as exc_info:
        raise SecurityError("unauthorized")
    assert str(exc_info.value) == "unauthorized"

    with pytest.raises(Exception):
        raise SecurityError("unauthorized")


def test_SecurityError_isinstance_subclass():
    # 不变量：SecurityError 是 TrinityCodeError 的子类，也是 Exception 的子类
    err = SecurityError("x")
    assert isinstance(err, SecurityError)
    assert isinstance(err, Exception)
    assert isinstance(err, TrinityCodeError)


def test_SecurityError_no_args():
    # 不变量：构造时不传参应正常工作，args 为空元组
    err = SecurityError()
    assert err.args == ()


def test_SecurityError_str_conversion():
    # 不变量：str(SecurityError("msg")) 应返回 msg
    err = SecurityError("unauthorized access")
    assert str(err) == "unauthorized access"


def test_SecurityError_pickle_roundtrip():
    # 不变量：SecurityError 可 pickle 往返，保持消息不变
    err = SecurityError("forbidden path")
    data = pickle.dumps(err)
    restored = pickle.loads(data)
    assert restored.args[0] == "forbidden path"
    assert isinstance(restored, SecurityError)

# === APIError ===
import pytest
from trinitycode.core.exceptions import APIError

def test_apierror_preserves_empty_dict_reference():
    # Defect: response_data or {} discards caller's empty dict, replacing with new empty dict
    original = {}
    err = APIError("msg", response_data=original)
    assert err.response_data is original

def test_apierror_shows_zero_status_code():
    # Defect: if self.status_code treats 0 as falsy, omitting it from str representation
    err = APIError("msg", status_code=0)
    assert "status: 0" in str(err)

# === TrinityTimeoutError ===
import pytest
from trinitycode.core.exceptions import TrinityTimeoutError, TrinityCodeError

def test_TrinityTimeoutError_constructs_with_message():
    # 正常路径：构造应携带消息
    err = TrinityTimeoutError("operation timed out")
    assert str(err) == "operation timed out"
    assert isinstance(err, TrinityCodeError)

def test_TrinityTimeoutError_should_carry_timeout_metadata():
    # 缺陷：无 __init__ 接受 timeout_ms 等 kwargs，超时元数据被静默吞掉
    # 业务期望：应能携带超时元数据供调用方使用
    err = TrinityTimeoutError("timeout", timeout_ms=5000)
    assert getattr(err, 'timeout_ms', None) == 5000
