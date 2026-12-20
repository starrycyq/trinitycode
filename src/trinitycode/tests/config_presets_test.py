"""
Tests for trinitycode.config.presets.load_preset
Focus: exposing bugs in the implementation via business-logic assertions.
"""

import pytest
from unittest.mock import patch, MagicMock


# ---------------------------------------------------------------------------
# Bug 1: Non-string truthy types cause unhandled AttributeError instead of ValueError
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("bad_name", [123, [1, 2], {"key": "val"}, 3.14, b"binary"])
def test_load_preset_rejects_non_string_types_with_valueerror(bad_name):
    """
    BUG: Passing a truthy non-str (e.g. 123) skips `not name` (truthy),
    then calls `name.strip()` → AttributeError.
    Business logic: any non-string should be rejected with ValueError.
    """
    with pytest.raises(ValueError, match="cannot be empty|must be a string"):
        from trinitycode.config.presets import load_preset
        load_preset(bad_name)


def test_load_preset_none_raises_valueerror():
    """
    Boundary: None is falsy so `not name` is True → ValueError.
    This is the one non-str case that currently "works"; lock it in.
    """
    from trinitycode.config.presets import load_preset
    with pytest.raises(ValueError):
        load_preset(None)


# ---------------------------------------------------------------------------
# Bug 2: Whitespace-padded name is not stripped before lookup
# ---------------------------------------------------------------------------

def test_load_preset_strips_whitespace_before_lookup():
    """
    BUG: name='  my_preset  ' passes the empty-check, but the raw string
    (with spaces) is passed to get_preset, causing a miss.
    Business logic: name should be stripped before the lookup.
    """
    mock_preset = {"lr": 0.001, "epochs": 50}
    with patch("trinitycode.config.presets.PresetManager") as MockMgr:
        mgr = MockMgr.return_value
        mgr.get_preset.return_value = mock_preset

        from trinitycode.config.presets import load_preset
        result = load_preset("  my_preset  ")

        # The lookup MUST be called with the stripped name
        mgr.get_preset.assert_called_once_with("my_preset")
        assert result == mock_preset


# ---------------------------------------------------------------------------
# Bug 3: PresetManager constructor exception is not caught
# ---------------------------------------------------------------------------

def test_load_preset_returns_none_when_constructor_raises_oserror():
    """
    BUG: `manager = PresetManager()` is outside the try block.
    If the constructor raises OSError (e.g. missing preset dir), the
    exception propagates instead of returning None.
    """
    with patch("trinitycode.config.presets.PresetManager", side_effect=OSError("no preset dir")):
        from trinitycode.config.presets import load_preset
        result = load_preset("valid_name")
        assert result is None


def test_load_preset_returns_none_when_constructor_raises_keyerror():
    """
    Same class of bug: KeyError from constructor is also uncaught.
    """
    with patch("trinitycode.config.presets.PresetManager", side_effect=KeyError("missing")):
        from trinitycode.config.presets import load_preset
        result = load_preset("valid_name")
        assert result is None


# ---------------------------------------------------------------------------
# Bug 4: Exceptions other than KeyError/OSError from get_preset are uncaught
# ---------------------------------------------------------------------------

def test_load_preset_returns_none_on_yaml_parse_error():
    """
    BUG: If get_preset encounters a malformed YAML file, it raises
    yaml.YAMLError (or ValueError). Neither is in the except tuple,
    so it propagates. Business logic: unreadable/invalid preset → None.
    """
    with patch("trinitycode.config.presets.PresetManager") as MockMgr:
        mgr = MockMgr.return_value
        import yaml
        mgr.get_preset.side_effect = yaml.YAMLError("bad yaml")

        from trinitycode.config.presets import load_preset
        result = load_preset("broken_preset")
        assert result is None


def test_load_preset_returns_none_on_permission_error():
    """
    PermissionError is a subclass of OSError, so it IS caught here.
    Lock in correct behaviour.
    """
    with patch("trinitycode.config.presets.PresetManager") as MockMgr:
        mgr = MockMgr.return_value
        mgr.get_preset.side_effect = PermissionError("access denied")

        from trinitycode.config.presets import load_preset
        result = load_preset("restricted")
        assert result is None


# ---------------------------------------------------------------------------
# Bug 5: Return value type is not validated
# ---------------------------------------------------------------------------

def test_load_preset_rejects_non_dict_return_from_get_preset():
    """
    BUG: get_preset could return a list, string, or other non-dict.
    The function signature promises dict[str, Any] | None.
    If get_preset returns [1,2,3], load_preset should either raise
    a TypeError/ValueError or coerce; currently it returns the list as-is.
    """
    with patch("trinitycode.config.presets.PresetManager") as MockMgr:
        mgr = MockMgr.return_value
        mgr.get_preset.return_value = ["not", "a", "dict"]

        from trinitycode.config.presets import load_preset
        result = load_preset("weird_preset")

        # Business logic: must be dict or None, never a list
        assert result is None or isinstance(result, dict), (
            f"load_preset returned {type(result).__name__}, expected dict or None"
        )


# ---------------------------------------------------------------------------
# Additional boundary / sanity tests
# ---------------------------------------------------------------------------

def test_load_preset_empty_string_raises():
    """Boundary: empty string → ValueError."""
    from trinitycode.config.presets import load_preset
    with pytest.raises(ValueError):
        load_preset("")


def test_load_preset_whitespace_only_raises():
    """Boundary: '   ' → ValueError (correctly handled by current code)."""
    from trinitycode.config.presets import load_preset
    with pytest.raises(ValueError):
        load_preset("   ")


def test_load_preset_keyerror_returns_none():
    """Happy-path miss: get_preset raises KeyError → None."""
    with patch("trinitycode.config.presets.PresetManager") as MockMgr:
        mgr = MockMgr.return_value
        mgr.get_preset.side_effect = KeyError("no such preset")

        from trinitycode.config.presets import load_preset
        result = load_preset("nonexistent")
        assert result is None


def test_load_preset_valid_name_returns_dict():
    """Happy path: valid preset name returns its dict."""
    expected = {"batch_size": 32, "lr": 0.01}
    with patch("trinitycode.config.presets.PresetManager") as MockMgr:
        mgr = MockMgr.return_value
        mgr.get_preset.return_value = expected

        from trinitycode.config.presets import load_preset
        result = load_preset("production")
        mgr.get_preset.assert_called_once_with("production")
        assert result == expected


def test_load_preset_single_space_name_is_valid_but_not_empty():
    """
    ' ' (single space): not name is False, name.strip() is '' → falsy.
    Current code correctly raises ValueError. Lock in.
    """
    from trinitycode.config.presets import load_preset
    with pytest.raises(ValueError):
        load_preset(" ")

"""Tests for trinitycode.config.presets.get_preset_info – bug-exposing tests."""

from __future__ import annotations

import pytest
import yaml


# ── Bug #1: non-string input should raise TypeError, not AttributeError ──
# The docstring and type hint say name: str, but no isinstance check exists.
# Passing an int like 1: not(1) is False, then 1.strip() → AttributeError.
# Business logic: any non-string must be rejected with TypeError.

def test_get_preset_info_non_string_int_raises_typeerror():
    """Bug #1: passing int(1) should raise TypeError, not AttributeError."""
    with pytest.raises(TypeError):
        from trinitycode.config.presets import get_preset_info
        get_preset_info(1)


def test_get_preset_info_non_string_list_raises_typeerror():
    """Bug #1: passing a list should raise TypeError, not AttributeError."""
    with pytest.raises(TypeError):
        from trinitycode.config.presets import get_preset_info
        get_preset_info(["default"])


# ── Bug #2: name with surrounding whitespace should still resolve the preset ──
# "  default  " is not empty after strip, so it passes validation,
# but the raw name is passed to manager.get_preset_info → KeyError → None.
# Business logic: the name should be stripped before lookup.

def test_get_preset_info_name_with_surrounding_whitespace_still_finds_preset():
    """Bug #2: '  default  ' should find 'default' preset, not return None."""
    mock_manager = MagicMock()
    mock_manager.get_preset_info.return_value = {"key": "value"}

    with patch("trinitycode.config.presets.PresetManager", return_value=mock_manager):
        from trinitycode.config.presets import get_preset_info
        result = get_preset_info("  default  ")

    # Business logic: stripped name should be used for lookup
    mock_manager.get_preset_info.assert_called_once_with("default")
    assert result == {"key": "value"}


def test_get_preset_info_name_with_leading_newline_still_finds_preset():
    """Bug #2: '\\n default' should find 'default' preset."""
    mock_manager = MagicMock()
    mock_manager.get_preset_info.return_value = {"theme": "dark"}

    with patch("trinitycode.config.presets.PresetManager", return_value=mock_manager):
        from trinitycode.config.presets import get_preset_info
        result = get_preset_info("\n default")

    mock_manager.get_preset_info.assert_called_once_with("default")
    assert result == {"theme": "dark"}


# ── Bug #3: malformed YAML in custom preset → yaml.YAMLError not caught ──
# The except block only catches (KeyError, OSError).
# yaml.YAMLError is a subclass of Exception, NOT of KeyError or OSError.
# Business logic: unreadable/corrupt preset should return None, not crash.

def test_get_preset_info_yaml_error_returns_none_not_propagates():
    """Bug #3: yaml.YAMLError from corrupt preset file should return None."""
    mock_manager = MagicMock()
    mock_manager.get_preset_info.side_effect = yaml.YAMLError("unusable yaml")

    with patch("trinitycode.config.presets.PresetManager", return_value=mock_manager):
        from trinitycode.config.presets import get_preset_info
        result = get_preset_info("broken_preset")

    assert result is None


def test_get_preset_info_yaml_parser_error_returns_none():
    """Bug #3: yaml.parser.ParserError should also be handled gracefully."""
    mock_manager = MagicMock()
    mock_manager.get_preset_info.side_effect = yaml.parser.ParserError(
        "found character that cannot start any token"
    )

    with patch("trinitycode.config.presets.PresetManager", return_value=mock_manager):
        from trinitycode.config.presets import get_preset_info
        result = get_preset_info("broken_preset")

    assert result is None


# ── Bug #4: PresetManager constructor raising is not guarded ──
# The constructor call is outside the try/except block.
# If the constructor raises OSError (e.g., config dir not writable),
# the exception propagates instead of returning None.

def test_get_preset_info_constructor_oserror_returns_none():
    """Bug #4: if PresetManager() raises OSError, should return None."""
    with patch("trinitycode.config.presets.PresetManager", side_effect=OSError("cannot init")):
        from trinitycode.config.presets import get_preset_info
        result = get_preset_info("default")

    assert result is None


def test_get_preset_info_constructor_permissionerror_returns_none():
    """Bug #4: PermissionError (subclass of OSError) from constructor should be handled."""
    with patch(
        "trinitycode.config.presets.PresetManager",
        side_effect=PermissionError("no access"),
    ):
        from trinitycode.config.presets import get_preset_info
        result = get_preset_info("default")

    assert result is None


# ── Boundary / correct-behaviour tests ──

def test_get_preset_info_empty_string_raises_valueerror():
    """Boundary: empty string must raise ValueError."""
    from trinitycode.config.presets import get_preset_info
    with pytest.raises(ValueError, match="cannot be empty"):
        get_preset_info("")


def test_get_preset_info_whitespace_only_raises_valueerror():
    """Boundary: spaces/tabs/newlines only must raise ValueError."""
    from trinitycode.config.presets import get_preset_info
    with pytest.raises(ValueError, match="cannot be empty"):
        get_preset_info("   \t\n  ")


def test_get_preset_info_none_raises_valueerror():
    """Boundary: None input hits `not name` → ValueError."""
    from trinitycode.config.presets import get_preset_info
    with pytest.raises(ValueError, match="cannot be empty"):
        get_preset_info(None)


def test_get_preset_info_nonexistent_returns_none():
    """Correct path: manager raises KeyError for unknown preset → None."""
    mock_manager = MagicMock()
    mock_manager.get_preset_info.side_effect = KeyError("no such preset")

    with patch("trinitycode.config.presets.PresetManager", return_value=mock_manager):
        from trinitycode.config.presets import get_preset_info
        result = get_preset_info("no_such_preset")

    assert result is None


def test_get_preset_info_file_not_found_returns_none():
    """Correct path: FileNotFoundError (OSError subclass) → None."""
    mock_manager = MagicMock()
    mock_manager.get_preset_info.side_effect = FileNotFoundError("missing file")

    with patch("trinitycode.config.presets.PresetManager", return_value=mock_manager):
        from trinitycode.config.presets import get_preset_info
        result = get_preset_info("missing")

    assert result is None


def test_get_preset_info_valid_returns_dict():
    """Correct path: valid preset returns the dict from manager."""
    expected = {"theme": "light", "font": "monospace", "size": "14"}
    mock_manager = MagicMock()
    mock_manager.get_preset_info.return_value = expected

    with patch("trinitycode.config.presets.PresetManager", return_value=mock_manager):
        from trinitycode.config.presets import get_preset_info
        result = get_preset_info("default")

    assert result is expected
    assert isinstance(result, dict)
    assert all(isinstance(v, str) for v in result.values())


def test_get_preset_info_single_char_name():
    """Boundary: single-character name is valid and should be looked up as-is."""
    mock_manager = MagicMock()
    mock_manager.get_preset_info.return_value = {"desc": "short"}

    with patch("trinitycode.config.presets.PresetManager", return_value=mock_manager):
        from trinitycode.config.presets import get_preset_info
        result = get_preset_info("x")

    mock_manager.get_preset_info.assert_called_once_with("x")
    assert result == {"desc": "short"}


def test_get_preset_info_unicode_name():
    """Boundary: unicode name should pass through without error."""
    mock_manager = MagicMock()
    mock_manager.get_preset_info.return_value = {"lang": "中文"}

    with patch("trinitycode.config.presets.PresetManager", return_value=mock_manager):
        from trinitycode.config.presets import get_preset_info
        result = get_preset_info("预设_αβγ")

    assert result == {"lang": "中文"}