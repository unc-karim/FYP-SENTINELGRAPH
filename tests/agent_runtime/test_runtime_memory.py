"""Versioned, scoped memory that survives session end and a real process restart."""

import subprocess
import sys
import threading

import pytest

from common.config.settings import ROOT
from agent_runtime.memory import VersionedMemory, memory_id, version_id


def test_writes_append_versions_and_never_overwrite(tmp_path):
    memory = VersionedMemory(tmp_path / "memory.db")
    first = memory.write("shared/plan", "v1", writer="a", run_id="r1", session_id="s1")
    second = memory.write("shared/plan", "v2", writer="b", run_id="r2", session_id="s2")
    assert (first["version"], second["version"]) == (1, 2)
    assert memory.read("shared/plan")["value"] == "v2"
    assert memory.read("shared/plan", 1)["value"] == "v1"
    assert [h["written_by"] for h in memory.history("shared/plan")] == ["a", "b"]
    assert version_id(second) == "shared/plan@v2"


def test_scopes_bind_identity_from_the_runtime_not_the_key():
    assert memory_id("agent", "notes", agent_id="research_agent", session_id="s") == "agent/research_agent/notes"
    assert memory_id("session", "tmp", agent_id="x", session_id="s-9") == "session/s-9/tmp"
    for key in ("../other", "a/b", "", "x" * 65):
        with pytest.raises(ValueError):
            memory_id("shared", key, agent_id="x", session_id="s")
    with pytest.raises(ValueError):
        memory_id("global", "k", agent_id="x", session_id="s")


def test_memory_survives_a_runtime_process_restart(tmp_path):
    path = tmp_path / "memory.db"
    code = ("import sys; from agent_runtime.memory import VersionedMemory; "
            "VersionedMemory(sys.argv[1]).write('shared/k', 'from-child', writer='child', run_id='r', session_id='s')")
    subprocess.run([sys.executable, "-c", code, str(path)], cwd=ROOT, check=True)
    record = VersionedMemory(path).read("shared/k")
    assert record["value"] == "from-child" and record["written_by"] == "child"


def test_concurrent_writers_get_distinct_versions(tmp_path):
    memory = VersionedMemory(tmp_path / "memory.db")
    errors = []

    def write(n):
        try:
            VersionedMemory(tmp_path / "memory.db").write("shared/counter", n, writer=f"w{n}", run_id="r", session_id="s")
        except Exception as error:  # pragma: no cover - reported below
            errors.append(error)

    threads = [threading.Thread(target=write, args=(n,)) for n in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert not errors
    assert [h["version"] for h in memory.history("shared/counter")] == list(range(1, 9))
