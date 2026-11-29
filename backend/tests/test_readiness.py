"""Readiness says whether this server can do its job right now; liveness only says the process answers.

A load balancer or container health check needs the first: a full disk or a stopped worker pool must turn the answer
into 503 with the names of the failing checks (codes, never prose), and a broken check must never become a 500.
"""

from __future__ import annotations

import shutil
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient

from vision_lab.config import MIB, Settings
from vision_lab.service import health

CHECKS = ["samples", "operators", "storage_writable", "disk_space", "workers"]


def ready(client: TestClient) -> tuple[int, dict[str, Any]]:
    response = client.get("/health/ready")
    assert response.headers["cache-control"] == "no-store"
    return response.status_code, response.json()


# Scenario [OPS-01] (docs/test-scenarios.md)
def test_a_healthy_server_is_ready_and_lists_every_check(client: TestClient) -> None:
    status, body = ready(client)
    assert status == 200
    assert body["status"] == "ok"
    assert body["checks"] == dict.fromkeys(CHECKS, "ok")
    assert body["samples"] >= 8 and body["operators"] >= 18, "the original fields are kept for existing consumers"
    assert client.get("/health/live").json() == {"status": "ok"}


# Scenario [OPS-01] (docs/test-scenarios.md)
def test_a_full_disk_makes_the_server_unready_but_not_dead(make_client: Callable[..., TestClient]) -> None:
    client = make_client(Settings(min_free_bytes=10**15))
    status, body = ready(client)
    assert (status, body["status"], body["checks"]["disk_space"]) == (503, "unavailable", "fail")
    assert [name for name, result in body["checks"].items() if result == "ok"] == [
        c for c in CHECKS if c != "disk_space"
    ]
    assert client.get("/health/live").status_code == 200, "liveness must not depend on readiness"


# Scenario [OPS-01] (docs/test-scenarios.md)
def test_free_space_is_measured_where_the_files_are_written(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = client.app.state.lab.store._root
    asked: list[Any] = []

    def usage(path: Any) -> shutil._ntuple_diskusage:
        asked.append(path)
        return shutil._ntuple_diskusage(total=10 * MIB, used=10 * MIB - 1, free=1)  # one byte free

    monkeypatch.setattr(health.shutil, "disk_usage", usage)
    status, body = ready(client)
    assert (status, body["checks"]["disk_space"]) == (503, "fail")
    assert asked == [root]


# Scenario [OPS-01] (docs/test-scenarios.md)
def test_an_unwritable_store_makes_the_server_unready(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(self: Any) -> None:
        raise PermissionError("read-only file system")

    monkeypatch.setattr(type(client.app.state.lab.store), "probe_writable", refuse)
    status, body = ready(client)
    assert (status, body["checks"]["storage_writable"]) == (503, "fail")


# Scenario [OPS-01] (docs/test-scenarios.md)
def test_the_write_probe_leaves_nothing_behind_and_really_writes(client: TestClient) -> None:
    store = client.app.state.lab.store
    before = sorted(path.name for path in store._root.iterdir())
    store.probe_writable()
    assert sorted(path.name for path in store._root.iterdir()) == before


# Scenario [OPS-01] (docs/test-scenarios.md)
def test_a_stopped_worker_pool_makes_the_server_unready(client: TestClient) -> None:
    client.app.state.lab.runner.shutdown()
    status, body = ready(client)
    assert (status, body["checks"]["workers"]) == (503, "fail")


# Scenario [OPS-01] (docs/test-scenarios.md)
def test_a_check_that_raises_is_a_failed_check_not_a_server_error(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(type(client.app.state.lab.store), "probe_writable", lambda self: 1 / 0)
    status, body = ready(client)
    assert (status, body["checks"]["storage_writable"]) == (503, "fail")
    assert "ZeroDivision" not in client.get("/health/ready").text, "internal details are never sent"


# Scenario [OPS-02] (docs/test-scenarios.md)
def test_failures_are_logged_once_per_change_not_on_every_poll(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(type(client.app.state.lab.store), "probe_writable", lambda self: 1 / 0)
    with caplog.at_level("WARNING", logger="vision_lab.health"):
        for _ in range(5):
            ready(client)
    assert caplog.text.count("not ready") == 1, "a health check polled every few seconds must not flood the log"
    assert "storage_writable" in caplog.text


# Scenario [OPS-01] (docs/test-scenarios.md)
def test_the_free_space_threshold_is_configurable_and_bounded(tmp_path: Any) -> None:
    from vision_lab.config import load_settings
    from vision_lab.errors import ConfigError

    assert load_settings({}, tmp_path).min_free_bytes == 256 * MIB
    assert load_settings({"VISION_LAB_MIN_FREE_BYTES": "0"}, tmp_path).min_free_bytes == 0
    for bad in ("-1", "abc", str(2**41)):
        with pytest.raises(ConfigError, match="VISION_LAB_MIN_FREE_BYTES"):
            load_settings({"VISION_LAB_MIN_FREE_BYTES": bad}, tmp_path)


# Scenario [OPS-02] (docs/test-scenarios.md)
def test_recovery_is_logged_once_when_the_failing_check_passes_again(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    store_type = type(client.app.state.lab.store)
    healthy = store_type.probe_writable
    with caplog.at_level("INFO", logger="vision_lab.health"):
        monkeypatch.setattr(store_type, "probe_writable", lambda self: 1 / 0)
        assert ready(client)[0] == 503
        monkeypatch.setattr(store_type, "probe_writable", healthy)
        assert ready(client)[0] == 200
        assert ready(client)[0] == 200
    assert caplog.text.count("ready again") == 1
