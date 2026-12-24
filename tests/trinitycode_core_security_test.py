# === SensitiveDataMasker.def __init__(self, custom_patterns: list[tuple[str, str]] | None=None) -> None ===
import pytest
from trinitycode.core.security import SensitiveDataMasker

def test_SensitiveDataMasker_init_accepts_valid_custom_patterns():
    custom = [('mykey\\s*=\\s*\\S+', 'MYKEY=***')]
    obj = SensitiveDataMasker(custom_patterns=custom)
    assert obj.patterns[-1] == ('mykey\\s*=\\s*\\S+', 'MYKEY=***')
    assert len(obj.patterns) == len(SensitiveDataMasker.SENSITIVE_PATTERNS) + 1

# === SensitiveDataMasker.def mask_string(self, text: str) -> str ===
import pytest
from trinitycode.core.security import SensitiveDataMasker

def test_mask_string_empty_returns_empty():
    obj = SensitiveDataMasker()
    assert obj.mask_string('') == ''

def test_mask_string_sk_key_longer_than_32_leaks_tail():
    key = 'sk-' + 'a' * 48
    obj = SensitiveDataMasker()
    result = obj.mask_string(key)
    assert 'a' * 16 not in result
    assert result == 'sk-***'

def test_mask_string_embedded_sk_key_leaks_preceding_chars():
    text = 'prefix-' + 'sk-' + 'a' * 48
    obj = SensitiveDataMasker()
    result = obj.mask_string(text)
    assert 'sk-***' in result
    assert 'prefix-' in result
    assert 'a' * 16 not in result

def test_mask_string_email_and_ip_and_phone_masked():
    obj = SensitiveDataMasker()
    assert obj.mask_string('user@example.com') == '***@***.***'
    assert obj.mask_string('192.168.1.1') == '***.***.***.***'
    assert obj.mask_string('+1-555-123-4567') == '***-***-****'

# === SensitiveDataMasker.def mask_list(self, data: list[Any]) -> list[Any] ===
import pytest
from trinitycode.core.security import SensitiveDataMasker

def test_mask_list_bytes_items_not_masked():
    obj = SensitiveDataMasker()
    raw = b'sk-abcdefghijklmnopqrstuvwxyz0123456789'
    result = obj.mask_list([raw])
    assert result == [raw]

def test_mask_list_nested_structures_masked():
    obj = SensitiveDataMasker()
    result = obj.mask_list([{'api_key': 'sk-1234567890abcdefghijklmnop'}, ['user@example.com', ['password=secret123']]])
    assert result[0]['api_key'] == 'sk-***'
    assert result[1][0] == '***@***.***'
    assert result[1][1] == ['password=***']

# === SensitiveDataMasker.def mask_any(self, data: Any) -> Any ===
import pytest
from trinitycode.core.security import SensitiveDataMasker

def test_mask_any_bytes_is_masked():
    obj = SensitiveDataMasker()
    result = obj.mask_any(b'api_key=sk-abc123secret')
    assert result == 'api_key=***'

# === SensitiveDataMasker.def is_sensitive(self, text: str) -> bool ===
import pytest
from trinitycode.core.security import SensitiveDataMasker

def test_SensitiveDataMasker_def_is_sensitive_self__text__str_____bool_detects_standard_phone():
    obj = SensitiveDataMasker()
    assert obj.is_sensitive('123-456-7890') is True

# === SecureLogger ===
import logging
import pytest
from trinitycode.core.security import SecureLogger

def test_SecureLogger_logs_message_successfully(caplog):
    obj = SecureLogger()
    with caplog.at_level(logging.INFO):
        obj.info('hello world')
    assert 'hello world' in caplog.text

def test_SecureLogger_logs_kwargs_when_provided(caplog):
    obj = SecureLogger()
    with caplog.at_level(logging.INFO):
        obj.info('test', extra='secret')
    assert 'Data:' in caplog.text
