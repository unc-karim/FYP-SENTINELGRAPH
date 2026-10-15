"""Exercise the actual PowerShell cleanup helper in a disposable repository copy."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from common.config.settings import ROOT

pytestmark = pytest.mark.skipif(os.name != "nt", reason="PowerShell maintenance helper is Windows-specific")


@pytest.mark.parametrize("mode", ["-SharedMemoryOnly", "-AllRuntime"])
def test_cleanup_helper_scope_and_dry_run(tmp_path, mode):
    sandbox = tmp_path / "sandbox"
    script = sandbox / "scripts/maintenance/clear_experiment_002.ps1"
    script.parent.mkdir(parents=True)
    shutil.copy2(ROOT / "scripts/maintenance/clear_experiment_002.ps1", script)
    files = ["memory/experiment_002/shared_memory.db", "memory/experiment_002/shared_memory.db-wal",
        "memory/experiment_002/conversations/session/context.json", "memory/experiment_002/conversations/session/history.jsonl",
        "experiments/experiment_002_stateful_multi_agent/outputs/.gitkeep",
        "experiments/experiment_002_stateful_multi_agent/outputs/run_old/events.jsonl",
        "experiments/experiment_002_stateful_multi_agent/outputs/sessions/session/runtime.json",
        ".runtime/experiment-002-old/result.json", ".runtime/pytest-e002-old/log.json",
        ".runtime/b2cw-preserved/before.zip", "resources/experiment_002/projects/project_alpha_42.json",
        "experiments/experiment_001_local_tool_call/outputs/run_old/result.json"]
    # Real Chrome test profiles can exceed legacy Win32 MAX_PATH. Inventory and
    # deletion must handle them while retaining the same ordinary absolute scope.
    long_relative = ".runtime/experiment-002-old/" + "/".join(["a" * 80, "b" * 80, "c" * 80]) + "/result.json"
    files.append(long_relative)
    for relative in files:
        path = Path("\\\\?\\" + str(sandbox / relative))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("test evidence", encoding="utf-8")
    # Process enumeration belongs to the disposable repository's environment.
    # An unrelated developer UI must not block this sandbox cleanup. The active
    # process refusal is exercised separately below, with an explicit process.
    invocation = "function Get-CimInstance { @() }; & '" + str(script).replace("'", "''") + "' " + mode
    command = ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", invocation]
    dry = subprocess.run([*command[:-1], invocation + " -DryRun"], capture_output=True, text=True, check=True)
    assert json.loads(dry.stdout)["Status"] == "planned"
    assert all(Path("\\\\?\\" + str(sandbox / relative)).exists() for relative in files)
    result = subprocess.run(command, capture_output=True, text=True, check=True)
    summary = json.loads(result.stdout)
    assert summary["Status"] == "completed"
    assert not (sandbox / files[0]).exists() and not (sandbox / files[1]).exists()
    assert (sandbox / "resources/experiment_002/projects/project_alpha_42.json").read_text() == "test evidence"
    assert (sandbox / ".runtime/b2cw-preserved/before.zip").exists()
    assert (sandbox / "experiments/experiment_001_local_tool_call/outputs/run_old/result.json").exists()
    assert (sandbox / "experiments/experiment_002_stateful_multi_agent/outputs/.gitkeep").exists()
    if mode == "-SharedMemoryOnly":
        assert Path("\\\\?\\" + str(sandbox / long_relative)).exists()
        assert (sandbox / "memory/experiment_002/conversations/session/history.jsonl").exists()
        assert (sandbox / "experiments/experiment_002_stateful_multi_agent/outputs/run_old/events.jsonl").exists()
    else:
        assert not Path("\\\\?\\" + str(sandbox / long_relative)).exists()
        assert not (sandbox / "memory/experiment_002/conversations").exists()
        assert not (sandbox / "experiments/experiment_002_stateful_multi_agent/outputs/run_old").exists()
        assert not (sandbox / "experiments/experiment_002_stateful_multi_agent/outputs/sessions").exists()
        assert not (sandbox / ".runtime/experiment-002-old").exists()
    manifest = json.loads(Path(summary["Inventory"]).read_text(encoding="utf-8-sig"))
    assert manifest["Entries"] and all(Path(item["Path"]).is_relative_to(sandbox) for item in manifest["Entries"])


def test_cleanup_refuses_active_ui_without_deleting_state(tmp_path):
    script = tmp_path / "sandbox/scripts/maintenance/clear_experiment_002.ps1"
    script.parent.mkdir(parents=True)
    shutil.copy2(ROOT / "scripts/maintenance/clear_experiment_002.ps1", script)
    resource = tmp_path / "sandbox/memory/experiment_002/shared_memory.db"
    resource.parent.mkdir(parents=True)
    resource.write_bytes(b"preserve this state")
    invocation = ("function Get-CimInstance { [pscustomobject]@{Name='python.exe';"
                  "CommandLine='python -m streamlit run experiments/experiment_002_stateful_multi_agent/ui.py'} }; & '" +
                  str(script).replace("'", "''") + "' -SharedMemoryOnly")
    result = subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", invocation],
                            capture_output=True, text=True)
    assert result.returncode != 0 and "Stop Experiment 002 Streamlit" in result.stderr
    assert resource.read_bytes() == b"preserve this state"
