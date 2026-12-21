# === classify_node ===
import pytest
from trinitycode.tui.widgets import classify_node

def test_classify_node_none_input():
    # Bug: classify_node(None) crashes with AttributeError on .lower() call
    # Business logic: None is not a valid node ID, should return "other"
    result = classify_node(None)
    assert result == "other"

def test_classify_node_non_string_input():
    # Bug: classify_node(123) crashes with AttributeError on .lower() call
    # Business logic: non-string input should return "other" or raise clear error
    result = classify_node(123)
    assert result == "other"

def test_classify_node_empty_string():
    # Boundary: empty string has no keywords, should return "other"
    result = classify_node("")
    assert result == "other"
