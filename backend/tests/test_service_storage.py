"""Exercise data-integrity branches around quotas, cancellation and disk recovery."""

from __future__ import annotations

import sqlite3
import time
from dataclasses import replace
from threading import Event

import pytest
from fastapi.testclient import TestClient

from vision_lab.api import service_app
from vision_lab.api.app import create_app
from vision_lab.config import Limits
from vision_lab.errors import ConfigError, OperationCancelled
from vision_lab.service import durable_store, service_workers
from vision_lab.service.durable_store import DurableStore
from vision_lab.service.job_database import SCHEMA_VERSION
from vision_lab.service.service_workers import ServiceWorkers

from .conftest import SERVICE_API as API
from .conftest import SERVICE_ORIGIN as ORIGIN
from .conftest import submit, wait_for


# [SVC-05] Upload slots are bounded globally and by principal, including jobs in progress.
def test_cancelled_job_releases_owner_slot(service_settings, alice, bob, monkeypatch) -> None:
    wait = Event()
    started = Event()

    def blocked(job, payload, fmt, *, store, limits):
        store.write_bytes(job, "output.png", b"partial")
        started.set()
        if not wait.wait(10):
            raise AssertionError("test did not release worker")
        if job.cancel_event.is_set():
            raise OperationCancelled

    monkeypatch.setattr(service_workers, "run_experiment", blocked)
    settings = replace(service_settings, workers=1)
    with TestClient(create_app(settings), base_url=ORIGIN, headers=alice) as client:
        try:
            response = submit(client, "identity", sample="tiny-pattern")
            assert started.wait(3)
            location = response.headers["Location"]
            assert client.get(location + "/manifest").status_code == 404
            queued = submit(client, "identity", sample="tiny-pattern")
            assert queued.status_code == 202
            assert submit(client, "identity", sample="tiny-pattern").status_code == 429
            client.headers.update(bob)
            assert submit(client, "identity", sample="tiny-pattern").status_code == 202
            assert submit(client, "identity", sample="tiny-pattern").status_code == 429
            client.headers.update(alice)
            assert client.delete(API).status_code == 204
            assert client.get(location).status_code == 404
            assert client.get(queued.headers["Location"]).status_code == 404
        finally:
            wait.set()
        root = client.app.state.service.store.root
        deadline = time.monotonic() + 4
        while (root / location.rsplit("/", 1)[-1]).exists() and time.monotonic() < deadline:
            time.sleep(0.01)
        assert not (root / location.rsplit("/", 1)[-1]).exists()
        assert submit(client, "identity", sample="tiny-pattern").status_code == 202


# [SVC-05]
def test_global_record_and_storage_caps(service_settings, alice, bob) -> None:
    settings = replace(service_settings, max_sessions=1, max_experiments_per_session=1)
    with TestClient(create_app(settings), base_url=ORIGIN, headers=alice) as client:
        assert submit(client, "identity", sample="tiny-pattern").status_code == 202
        client.headers.update(bob)
        assert submit(client, "identity", sample="tiny-pattern").status_code == 429
    assert settings.service is not None
    settings = replace(
        service_settings,
        service=replace(settings.service, directory=settings.service.directory / "bytes-test"),
        limits=replace(Limits(), max_store_bytes=100),
    )
    with TestClient(create_app(settings), base_url=ORIGIN, headers=bob) as client:
        created = submit(client, "identity", sample="tiny-pattern")
        status = wait_for(client, created.json()["experimentId"])
        assert status["status"] == "failed"
        assert status["error"]["params"] == {"what": "storage", "limit": 100}


# [SVC-07] The owner can retrieve a stored video frame. Startup verifies the completed artifact set.
def test_missing_video_artifact_and_abandoned_directory_are_recovered(service_settings, alice) -> None:
    with TestClient(create_app(service_settings), base_url=ORIGIN, headers=alice) as client:
        response = submit(client, "video_motion", {"every_nth": 20}, sample="moving-blob", repeats=1)
        assert response.status_code == 202, response.text
        job_id = response.json()["experimentId"]
        status = wait_for(client, job_id)
        assert status["status"] == "completed", status
        location = response.headers["Location"]
        assert client.get(location + "/output", params={"frame": 2}).content.startswith(b"\x89PNG")
        assert client.get(location + "/output", params={"frame": 99}).status_code == 404
        root = client.app.state.service.store.root
        (root / job_id / "frames" / "o-0002.png").unlink()
        assert client.get(location + "/output", params={"frame": 2}).status_code == 404
    orphan = root / ("0" * 32)
    orphan.mkdir()
    (orphan / "output.png").write_bytes(b"abandoned")
    with TestClient(create_app(service_settings), base_url=ORIGIN, headers=alice) as client:
        status = client.get(location).json()
        assert status["status"] == "failed"
        assert status["error"]["params"] == {"reason": "interrupted"}
        assert client.get(location + "/output").status_code == 404
        assert list(root.iterdir()) == []


# [SVC-10] A sharing violation delays physical cleanup but access is revoked and the sweep retries.
def test_cleanup_retries_under_existing_tombstone(service_settings, alice, monkeypatch) -> None:
    with TestClient(create_app(service_settings), base_url=ORIGIN, headers=alice) as client:
        response = submit(client, "identity", sample="tiny-pattern")
        job_id = response.json()["experimentId"]
        assert wait_for(client, job_id)["status"] == "completed"
        store = client.app.state.service.store

        def sharing_violation(path):
            raise PermissionError("locked")

        with monkeypatch.context() as patch:
            patch.setattr(durable_store.shutil, "rmtree", sharing_violation)
            assert client.delete(API).status_code == 204
            assert client.get(response.headers["Location"]).status_code == 404
            assert (store.root / job_id).is_dir()

        store.sweep()
        assert not (store.root / job_id).exists()


def test_unknown_schema_is_refused(service_settings) -> None:
    root = service_settings.service.directory
    root.mkdir()
    with sqlite3.connect(root / "jobs.sqlite3") as db:
        db.execute(f"PRAGMA user_version = {SCHEMA_VERSION + 1}")
    db.close()
    with pytest.raises(ConfigError, match="unsupported"):
        DurableStore(service_settings)


def test_unready_storage_keeps_liveness(service_settings, monkeypatch) -> None:
    settings = replace(service_settings, min_free_bytes=2**60)
    with TestClient(create_app(settings), base_url=ORIGIN) as client:
        assert client.get("/health/ready").status_code == 503
        assert client.get("/health/live").status_code == 200

        def probe(_store):
            raise OSError("test disk failure")

        monkeypatch.setattr(DurableStore, "probe_writable", probe)
        assert client.get("/health/ready").status_code == 503


@pytest.mark.parametrize("per_owner", [True, False])
def test_full_byte_budget_refuses_next_admission(service_settings, alice, bob, monkeypatch, per_owner) -> None:
    maximum = 64
    profile = replace(service_settings.service, owner_bytes=maximum) if per_owner else service_settings.service
    limits = Limits() if per_owner else replace(Limits(), max_store_bytes=maximum)
    settings = replace(service_settings, service=profile, limits=limits)

    def at_capacity(job, payload, fmt, *, store, limits):
        store.write_bytes(job, "output.png", b"x" * maximum)

    monkeypatch.setattr(service_workers, "run_experiment", at_capacity)
    with TestClient(create_app(settings), base_url=ORIGIN, headers=alice) as client:
        response = submit(client, "identity", sample="tiny-pattern")
        assert wait_for(client, response.json()["experimentId"])["status"] == "completed"
        if not per_owner:
            client.headers.update(bob)
        denied = submit(client, "identity", sample="tiny-pattern")
        assert denied.status_code == 429
        assert denied.json()["error"]["params"] == {"what": "storage", "limit": maximum}


def test_retention_timer_retries_tombstones(service_settings, alice, monkeypatch, caplog) -> None:
    now = [1_800_000_000.0]
    monkeypatch.setattr(service_app, "SWEEP_SECONDS", 0.01)
    original_sweep = DurableStore.sweep
    error_seen = Event()

    def sweep(store):
        if now[0] > 1_800_000_000 and not error_seen.is_set():
            error_seen.set()
            raise OSError("test storage disruption")
        original_sweep(store)

    monkeypatch.setattr(DurableStore, "sweep", sweep)
    with TestClient(create_app(service_settings, clock=lambda: now[0]), base_url=ORIGIN, headers=alice) as client:
        response = submit(client, "identity", sample="tiny-pattern")
        job_id = response.json()["experimentId"]
        assert wait_for(client, job_id)["status"] == "completed"
        folder = client.app.state.service.store.root / job_id
        assert folder.is_dir()
        now[0] += 60
        assert error_seen.wait(2)
        deadline = time.monotonic() + 2
        while folder.exists() and time.monotonic() < deadline:
            time.sleep(0.01)
        assert not folder.exists()
        assert client.get(response.headers["Location"]).status_code == 404
        assert "service retention sweep failed" in caplog.text


def test_failed_worker_does_not_keep_its_slot_or_partial_output(service_settings, alice, monkeypatch) -> None:
    attempts = 0
    run = service_workers.run_experiment

    def fail_once(job, payload, fmt, *, store, limits):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            store.write_bytes(job, "output.png", b"partial")
            raise RuntimeError("test worker failure")
        run(job, payload, fmt, store=store, limits=limits)

    monkeypatch.setattr(service_workers, "run_experiment", fail_once)
    monkeypatch.setattr(service_workers, "MAX_PENDING_PAYLOAD_BYTES", service_settings.limits.max_body_bytes)
    with TestClient(create_app(service_settings), base_url=ORIGIN, headers=alice) as client:
        created = submit(client, "identity", sample="tiny-pattern")
        job_id = created.json()["experimentId"]
        assert wait_for(client, job_id)["error"]["code"] == "processing_failed"
        folder = client.app.state.service.store.root / job_id
        deadline = time.monotonic() + 2
        while folder.exists() and time.monotonic() < deadline:
            time.sleep(0.01)
        assert not folder.exists()
        retried = submit(client, "identity", sample="tiny-pattern")
        while retried.status_code == 429 and time.monotonic() < deadline:
            time.sleep(0.01)
            retried = submit(client, "identity", sample="tiny-pattern")
        assert retried.status_code == 202
        assert wait_for(client, retried.json()["experimentId"])["status"] == "completed"


def test_unreachable_configuration_and_incompatible_upload_budget(service_settings) -> None:
    with pytest.raises(ConfigError, match="service settings"):
        DurableStore(replace(service_settings, service=None))
    with pytest.raises(ConfigError, match="service settings"):
        service_app.create_service_app(replace(service_settings, service=None), None, time.time)
    store = DurableStore(service_settings)
    try:
        too_large = replace(service_settings, limits=replace(Limits(), max_video_bytes=500 * 1024**2))
        with pytest.raises(ConfigError, match="upload budget"):
            ServiceWorkers(store, too_large)
    finally:
        store.close()


def test_submission_failure_keeps_failed_status_and_frees_admission(service_settings, alice, monkeypatch) -> None:
    with TestClient(create_app(service_settings), base_url=ORIGIN, headers=alice) as client:
        workers = client.app.state.service.workers

        def stopped(*args):
            raise RuntimeError("test worker pool rejected submission")

        with monkeypatch.context() as patch:
            patch.setattr(workers.pool, "submit", stopped)
            assert submit(client, "identity", sample="tiny-pattern").status_code == 500
        status, = client.get(API).json()
        assert status["status"] == "failed"
        assert status["error"]["code"] == "processing_failed"
        retry = submit(client, "identity", sample="tiny-pattern")
        assert wait_for(client, retry.json()["experimentId"])["status"] == "completed"


def test_finish_failure_releases_slots_and_recovers_uncommitted_output(service_settings, alice, monkeypatch, caplog) -> None:
    monkeypatch.setattr(service_workers, "MAX_PENDING_PAYLOAD_BYTES", service_settings.limits.max_body_bytes)
    with TestClient(create_app(service_settings), base_url=ORIGIN, headers=alice) as client:
        store = client.app.state.service.store
        attempted = Event()

        def fail_commit(_job):
            attempted.set()
            raise sqlite3.OperationalError("test metadata write failure")

        with monkeypatch.context() as patch:
            patch.setattr(store, "finish", fail_commit)
            created = submit(client, "identity", sample="tiny-pattern")
            assert attempted.wait(3)
            assert client.get(created.headers["Location"] + "/output").status_code == 404
    assert "could not persist service experiment outcome" in caplog.text

    with TestClient(create_app(service_settings), base_url=ORIGIN, headers=alice) as client:
        status = client.get(created.headers["Location"]).json()
        assert status["error"]["params"] == {"reason": "interrupted"}
        retry = submit(client, "identity", sample="tiny-pattern")
        assert wait_for(client, retry.json()["experimentId"])["status"] == "completed"
