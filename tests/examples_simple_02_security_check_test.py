# === main ===
import pytest
from unittest.mock import patch, MagicMock
security_check = pytest.importorskip('examples.simple.02_security_check')
main = security_check.main

def test_main_no_exception_handling(capsys):
    with patch.object(security_check, 'TrinityEngine') as MockEngine:
        engine = MockEngine.return_value
        engine.execute_node.side_effect = RuntimeError('engine internal error')
        main()
        assert '检查失败' in capsys.readouterr().out

def test_main_returns_result_object(capsys):
    with patch.object(security_check, 'TrinityEngine') as MockEngine:
        engine = MockEngine.return_value
        mock_result = MagicMock()
        mock_result.success = True
        mock_result.output = 'security check output'
        engine.execute_node.return_value = mock_result
        result = main()
        assert result is mock_result
        assert 'security check output' in capsys.readouterr().out
