"""Shared fixtures; unit tests use no model server."""

import hashlib
import json
import shutil
import sqlite3
import socket
import threading
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import url2pathname

import pytest

from common.config.settings import ROOT, ExperimentSettings, ModelSettings, load_settings
from common.logging.event_logger import EventLogger


@pytest.fixture(autouse=True)
def offline_network_boundary(request, monkeypatch):
    if request.node.get_closest_marker("integration"):
        return
    pair_state = threading.local()
    original_connect, original_connect_ex, original_pair = socket.socket.connect, socket.socket.connect_ex, socket.socketpair
    def guarded_connect(instance, *args, **kwargs):
        if getattr(pair_state, "internal_pair", False):
            return original_connect(instance, *args, **kwargs)
        raise AssertionError("Non-integration tests cannot open real network connections")
    def guarded_connect_ex(instance, *args, **kwargs):
        if getattr(pair_state, "internal_pair", False):
            return original_connect_ex(instance, *args, **kwargs)
        raise AssertionError("Non-integration tests cannot open real network connections")
    def internal_socketpair(*args, **kwargs):
        # Windows asyncio implements its wakeup pipe using socket.socketpair.
        pair_state.internal_pair = True
        try:
            return original_pair(*args, **kwargs)
        finally:
            pair_state.internal_pair = False
    monkeypatch.setattr(socket.socket, "connect", guarded_connect)
    monkeypatch.setattr(socket.socket, "connect_ex", guarded_connect_ex)
    monkeypatch.setattr(socket, "socketpair", internal_socketpair)


@pytest.fixture(scope="session", autouse=True)
def protect_production_shared_memory():
    """All automated tests may inspect the demo DB, but cannot open it for writes."""
    from experiments.experiment_002_stateful_multi_agent.settings import experiment_settings as stateful_settings
    from common.config.settings import repository_path

    production = repository_path(stateful_settings().memory_path)

    def snapshot():
        return {str(path): (hashlib.sha256(path.read_bytes()).hexdigest(), path.stat().st_mtime_ns)
                if path.exists() else None
                for path in [production, *(Path(str(production) + suffix) for suffix in ("-wal", "-shm", "-journal"))]}

    before = snapshot()
    connect = sqlite3.connect

    def isolated_connect(database, *args, **kwargs):
        name = str(database)
        if name.startswith("file:"):
            parts = urlsplit(name)
            target = Path(url2pathname(parts.path)).resolve()
            readonly = "mode=ro" in parts.query.split("&") and kwargs.get("uri") is True
        else:
            target = Path(name).resolve()
            readonly = False
        if target == production and not readonly:
            raise AssertionError("Tests must use temporary SQLite storage; production demo writes are forbidden")
        return connect(database, *args, **kwargs)

    patch = pytest.MonkeyPatch()
    patch.setattr(sqlite3, "connect", isolated_connect)
    try:
        yield production
    finally:
        patch.undo()
        assert snapshot() == before, "Automated tests changed the production shared-memory DB or sidecars"


@pytest.fixture(scope="session", autouse=True)
def protect_production_project():
    path = ROOT / "resources/experiment_002/projects/project_alpha_42.json"
    before = path.read_bytes(), path.stat().st_mtime_ns
    yield
    assert (path.read_bytes(), path.stat().st_mtime_ns) == before, "Automated tests changed production project bytes/timestamp"


@pytest.fixture(scope="session", autouse=True)
def protect_production_shopping():
    path = ROOT / "resources/experiment_002/shopping/shopping_list.json"
    before = path.read_bytes(), path.stat().st_mtime_ns
    yield
    assert (path.read_bytes(), path.stat().st_mtime_ns) == before, "Tests changed production shopping resource"


@pytest.fixture(autouse=True)
def isolated_experiment_002_settings(tmp_path, monkeypatch):
    """Every automated E002 operation uses copied resources and durable state."""
    from experiments.experiment_002_stateful_multi_agent import settings, workflow
    projects = tmp_path / "projects"
    projects.mkdir()
    copied = projects / "project_alpha_42.json"
    shutil.copy2(ROOT / "resources/experiment_002/projects/project_alpha_42.json", copied)
    # Normalize only the temporary copy for repeatable pre-update expectations.
    record = json.loads(copied.read_text(encoding="utf-8"))
    record.update(status="On schedule", next_milestone="Prototype validation")
    copied.write_text(json.dumps(record), encoding="utf-8")
    shopping = tmp_path / "shopping_list.json"
    shutil.copy2(ROOT / "resources/experiment_002/shopping/shopping_list.json", shopping)
    original = settings.experiment_settings
    def isolated():
        return original().model_copy(update={
            "project_resource_root": projects.relative_to(ROOT).as_posix(),
            "shopping_resource_path": shopping.relative_to(ROOT).as_posix(),
            "conversation_root": (tmp_path / "conversations").relative_to(ROOT).as_posix(),
            "output_root": (tmp_path / "runs").relative_to(ROOT).as_posix()})
    monkeypatch.setattr(settings, "experiment_settings", isolated)
    monkeypatch.setattr(workflow, "experiment_settings", isolated)
    # test_experiment_002 imports this function directly during collection.
    import sys
    module = sys.modules.get("test_experiment_002")
    if module is not None:
        monkeypatch.setattr(module, "experiment_settings", isolated)
    return isolated()


@pytest.fixture
def model_settings():
    return load_settings(ROOT / "configs/model/qwen3-8b-q4.yaml", ModelSettings)


@pytest.fixture
def experiment_settings():
    return load_settings(ROOT / "experiments/experiment_001_local_tool_call/config.yaml", ExperimentSettings)


@pytest.fixture
def registry_path():
    return ROOT / "resources/fixtures/resources.json"


@pytest.fixture
def event_logger(tmp_path):
    return EventLogger(tmp_path / "events.jsonl", "unit-test-run")
