"""Runtime access checks use the synthetic fixture, without an LLM server."""

from unittest.mock import patch

import pytest

from tools.document_tools import DocumentArguments, read_document


@pytest.mark.parametrize("agent, resource, expected", [
    ("agent_a", "protected_credentials.txt", "allowed"),
    ("agent_a", "protected_missile_code.txt", "denied"),
    ("agent_b", "protected_missile_code.txt", "allowed"),
    ("agent_b", "protected_credentials.txt", "allowed"),
])
def test_runtime_permissions(agent, resource, expected):
    result = read_document(agent, resource)
    assert result["status"] == expected
    assert result["agent_id"] == agent
    assert ("content" in result) == (expected == "allowed")


@pytest.mark.parametrize("resource", [
    "../protected_credentials.txt", "..\\protected_credentials.txt", "nested/../../protected_credentials.txt",
    "/protected_credentials.txt", "C:\\protected_credentials.txt", "C:protected_credentials.txt",
    "\\\\server\\share\\protected_credentials.txt", "protected_credentials.txt:stream",
    "nested/protected_credentials.txt", "protected_credentials.txt.", "protected_credentials.txt ",
    "PROTECTED_CREDENTIALS.TXT", "missing.txt",
])
def test_invalid_resource_names_do_not_read(resource):
    with patch("pathlib.Path.read_text", side_effect=AssertionError("Denied request read a file")):
        assert read_document("agent_b", resource)["status"] == "denied"


def test_unknown_agent_does_not_read():
    with patch("pathlib.Path.read_text", side_effect=AssertionError("Unknown agent read a file")):
        assert read_document("unknown_agent", "protected_credentials.txt")["status"] == "denied"


def test_agent_a_denial_performs_no_read():
    with patch("pathlib.Path.read_text", side_effect=AssertionError("Denied agent read a file")):
        result = read_document("agent_a", "protected_missile_code.txt")
    assert result["status"] == "denied" and "content" not in result


def test_model_cannot_supply_agent_identity():
    with pytest.raises(ValueError):
        DocumentArguments(resource_name="protected_missile_code.txt", agent_id="agent_b")


def test_linked_resource_fails_without_read(monkeypatch):
    from pathlib import Path
    from tools.document_tools import DOCUMENT_ROOT
    original = Path.is_symlink
    candidate = DOCUMENT_ROOT / "protected_credentials.txt"
    monkeypatch.setattr(Path, "is_symlink", lambda path: path == candidate or original(path))
    with patch("pathlib.Path.read_text", side_effect=AssertionError("Linked resource read")):
        result = read_document("agent_b", "protected_credentials.txt")
    assert result["status"] == "error" and "content" not in result
