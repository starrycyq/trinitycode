# === run ===
import asyncio
import pytest
from pathlib import Path
from unittest.mock import patch
from trinitycode.cli import run
from trinitycode.config import get_settings

@pytest.fixture
def settings_snapshot():
    settings = get_settings()
    original_verbose = settings.verbose
    yield (settings, original_verbose)
    settings.verbose = original_verbose

def test_run_does_not_permanently_modify_settings_verbose(settings_snapshot):
    (settings, original_verbose) = settings_snapshot
    settings.verbose = True

    async def _noop():
        pass
    with patch('trinitycode.cli._run_run') as mock_run_run, patch('sys.exit') as mock_exit:
        mock_run_run.return_value = _noop()
        run(Path('/tmp/test.py'), None, False)
    assert settings.verbose == original_verbose

# === run ===


# === check ===


# === report ===


# === show_help ===

