# === run ===
import pytest
from trinitycode.cli import run
from pathlib import Path
from unittest.mock import patch, MagicMock
from click.testing import CliRunner


def test_run_mutates_global_settings_verbose(tmp_path):
    # run 命令把 verbose flag 写入全局 settings——验证设置被正确传递
    test_file = tmp_path / "test_dummy.py"
    test_file.write_text("def test_a():\n    pass\n")

    fake_settings = MagicMock()
    fake_settings.verbose = False

    async def fake_run_run(test_file, source, settings):
        return None

    with patch("trinitycode.cli.get_settings", return_value=fake_settings), \
         patch("trinitycode.cli._run_run", new=fake_run_run):
        runner = CliRunner()
        runner.invoke(run, [str(test_file), "--verbose"])

    assert fake_settings.verbose is True
