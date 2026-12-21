"""Public demo mode: no accounts, short-lived files, admission checked before any decode, and a visible banner."""

from __future__ import annotations

import asyncio
import json
import threading
from collections.abc import Callable, Iterator
from ipaddress import ip_network
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from vision_lab.api import app as app_module
from vision_lab.api.middleware import client_address
from vision_lab.config import DemoSettings, Limits, Settings, load_settings
from vision_lab.errors import ConfigError, ErrorCode, LabError
from vision_lab.service import runner as runner_module
from vision_lab.service.admission import Admission
from vision_lab.service.store import ExperimentStore
from vision_lab.service.timing import CpuBudget

from .conftest import SAMPLES_DIR, submit, wait_for

HOST = "127.0.0.1:8000"  # what the test client sends as Host
PROXY = ip_network("10.0.0.0/8")


def demo(**changes: object) -> Settings:
    options = {"allowed_hosts": (HOST,), "trusted_proxies": (), "rate_per_minute": 60, "burst": 10,
               "max_active_jobs": 4, "max_clients": 100}  # fmt: skip
    options.update(changes)
    return Settings(workers=2, demo=DemoSettings(**options), limits=Limits(max_job_cpu_seconds=30))  # type: ignore[arg-type]


DEMO_ENV = {"VISION_LAB_MODE": "demo", "VISION_LAB_ALLOWED_HOSTS": "demo.example.org"}


# Scenario [DEMO-01] (docs/testing.md)
def test_demo_settings_are_required_and_bounded(tmp_path: Path) -> None:
    settings = load_settings(DEMO_ENV, tmp_path)
    assert settings.demo is not None and settings.demo.allowed_hosts == ("demo.example.org",)
    assert settings.limits.max_job_cpu_seconds == 30 and settings.service is None
    container = load_settings({**DEMO_ENV, "VISION_LAB_BIND_SCOPE": "container", "VISION_LAB_HOST": "0.0.0.0"}, tmp_path)
    assert container.host == "0.0.0.0"
    for env, message in [
        ({"VISION_LAB_MODE": "demo"}, "ALLOWED_HOSTS"),
        ({**DEMO_ENV, "VISION_LAB_ALLOWED_HOSTS": "bad host!"}, "ALLOWED_HOSTS"),
        ({**DEMO_ENV, "VISION_LAB_EXPERIMENT_TTL_SECONDS": "1801"}, "at most 1800"),
        ({**DEMO_ENV, "VISION_LAB_METRICS": "on"}, "METRICS must stay off"),
        ({**DEMO_ENV, "VISION_LAB_JOB_CPU_SECONDS": "0"}, "JOB_CPU_SECONDS must be set"),
        ({**DEMO_ENV, "VISION_LAB_TRUSTED_PROXIES": "not-a-network"}, "TRUSTED_PROXIES"),
        ({**DEMO_ENV, "VISION_LAB_HOST": "0.0.0.0"}, "loopback"),  # 0.0.0.0 still needs the container bind scope
    ]:
        with pytest.raises(ConfigError, match=message):
            load_settings(env, tmp_path)
    assert load_settings({}, tmp_path).demo is None


# Scenario [DEMO-03] (docs/testing.md)
def test_forwarded_addresses_are_believed_only_from_trusted_proxies() -> None:
    assert client_address("203.0.113.9", ["1.2.3.4"], ()) == "203.0.113.9"  # no proxy configured
    assert client_address("203.0.113.9", ["1.2.3.4"], (PROXY,)) == "203.0.113.9"  # peer is not a proxy
    assert client_address("10.0.0.2", ["198.51.100.7"], (PROXY,)) == "198.51.100.7"
    # the client wrote "1.1.1.1" itself; the proxy appended the real address on the right
    assert client_address("10.0.0.2", ["1.1.1.1, 198.51.100.7"], (PROXY,)) == "198.51.100.7"
    assert client_address("10.0.0.2", ["198.51.100.7, 10.0.0.9"], (PROXY,)) == "198.51.100.7"  # two proxies
    assert client_address("10.0.0.2", ["junk"], (PROXY,)) == "10.0.0.2"
    assert client_address("10.0.0.2", [], (PROXY,)) == "10.0.0.2"


# Scenario [DEMO-04] (docs/testing.md)
def test_the_token_bucket_refills_and_never_evicts_a_live_budget() -> None:
    now = [0.0]
    settings = DemoSettings((HOST,), (), rate_per_minute=6, burst=2, max_active_jobs=4, max_clients=10)
    admission = Admission(settings, clock=lambda: now[0])
    admission.admit("a")
    admission.admit("a")
    with pytest.raises(LabError) as refused:
        admission.admit("a")
    assert refused.value.code == ErrorCode.RESOURCE_LIMIT
    assert refused.value.params == {"what": "rate", "limit": 6, "retryAfter": 10}  # 6 per minute: one every 10 s
    now[0] = 10.0
    admission.admit("a")  # one token came back
    for index in range(9):
        admission.admit(f"busy-{index}")  # fills the table: 10 clients, all with spent tokens
    with pytest.raises(LabError) as full:
        admission.admit("newcomer")
    assert full.value.params["what"] == "clients"
    now[0] = 1000.0  # everyone has refilled completely: their buckets carry no budget and can go
    admission.admit("newcomer")
    assert admission.tracked() == 1


@pytest.fixture
def demo_client(make_client: Callable[..., TestClient]) -> Callable[..., TestClient]:
    return lambda **changes: make_client(demo(**changes))


def test_demo_keeps_the_generated_pair_and_refuses_a_second_upload(demo_client: Callable[..., TestClient]) -> None:
    client = demo_client()
    photo = (SAMPLES_DIR / "cat.jpg").read_bytes()
    refused = submit(client, "keypoints_homography", sample="shapes", reference=("cat.jpg", photo, "image/jpeg"))
    assert refused.status_code == 400
    accepted = submit(client, "keypoints_homography", sample="shapes")
    assert accepted.status_code == 202
    done = wait_for(client, accepted.json()["experimentId"])
    assert done["status"] == "completed"
    assert done["result"]["measurements"]["homographyTrue"]


# Scenario [DEMO-02] (docs/testing.md)
def test_only_the_configured_host_names_are_answered(demo_client: Callable[..., TestClient]) -> None:
    client = demo_client(allowed_hosts=("demo.example.org", HOST))
    assert client.get("/api/v1/limits").status_code == 200
    assert client.get("/api/v1/limits", headers={"Host": "DEMO.example.org"}).status_code == 200
    for host in ("evil.example", "localhost:8000", "demo.example.org.evil.example"):
        refused = client.get("/api/v1/limits", headers={"Host": host})
        assert refused.status_code == 403 and refused.json()["error"]["code"] == "forbidden_origin"
    # the container health check runs inside the container against 127.0.0.1; only /health/ is open to it
    assert client.get("/health/ready", headers={"Host": "localhost:8000"}).status_code == 200
    assert client.get("/health/live", headers={"Host": "evil.example"}).status_code == 403


# Scenario [DEMO-04] (docs/testing.md)
def test_a_client_over_its_rate_gets_429_with_retry_after_before_the_body_is_read(
    demo_client: Callable[..., TestClient],
) -> None:
    client = demo_client(rate_per_minute=1, burst=2)
    for _ in range(2):
        assert submit(client, "identity", sample="tiny-pattern").status_code == 202
    refused = client.post("/api/v1/experiments", content=b"not multipart at all")  # would be a 400 if it were read
    assert refused.status_code == 429
    assert refused.headers["Retry-After"] == "60" and refused.headers["Cache-Control"] == "no-store"
    assert refused.json()["error"]["params"] == {"what": "rate", "limit": 1, "retryAfter": 60}
    assert len(client.get("/api/v1/experiments").json()) == 2  # the refused request created nothing
    assert client.post("/api/v1/analysis/suites/edges_vs_noise/run").status_code == 429  # suites count too


@pytest.fixture
def held_jobs(monkeypatch: pytest.MonkeyPatch) -> Iterator[threading.Event]:
    """Jobs wait in 'processing' until the test releases them."""
    release = threading.Event()
    original = runner_module.run_experiment

    def held(*args: object, **kwargs: object) -> None:
        release.wait(10)
        original(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(runner_module, "run_experiment", held)
    yield release
    release.set()


# Scenario [DEMO-05] (docs/testing.md)
def test_the_server_refuses_new_work_while_its_global_job_limit_is_reached(
    demo_client: Callable[..., TestClient], held_jobs: threading.Event
) -> None:
    client = demo_client(max_active_jobs=1)
    first = submit(client, "identity", sample="tiny-pattern")
    assert first.status_code == 202
    busy = submit(client, "identity", sample="tiny-pattern")
    assert busy.status_code == 429
    assert busy.json()["error"]["params"] == {"what": "busy", "limit": 1, "retryAfter": 5}
    assert busy.headers["Retry-After"] == "5"
    held_jobs.set()
    assert wait_for(client, first.json()["experimentId"])["status"] == "completed"
    assert submit(client, "identity", sample="tiny-pattern").status_code == 202  # free again


def test_the_store_rechecks_capacity_atomically_when_a_job_is_created(tmp_path: Path) -> None:
    store = ExperimentStore(tmp_path / "store", demo(max_active_jobs=1))
    from vision_lab.service.intake import new_experiment, validated_request

    spec, parameters = validated_request("identity", {}, 1, Limits())
    token, _ = store.resolve_session(None)
    store.create(token, new_experiment(b"x", spec, parameters, repeats=1, source="sample", name="x"))
    with pytest.raises(LabError) as busy:
        store.create(token, new_experiment(b"x", spec, parameters, repeats=1, source="sample", name="x"))
    assert busy.value.params["what"] == "busy"
    store.close()


# Scenario [DEMO-06] (docs/testing.md)
def test_reading_never_creates_a_session_in_demo_mode(demo_client: Callable[..., TestClient]) -> None:
    client = demo_client()
    listed = client.get("/api/v1/experiments")
    assert listed.status_code == 200 and listed.json() == []
    assert "set-cookie" not in listed.headers
    assert client.get("/api/v1/experiments/" + "a" * 32).status_code == 404
    assert client.app.state.lab.store.stats().sessions == 0  # type: ignore[attr-defined]
    created = submit(client, "identity", sample="tiny-pattern")
    assert created.status_code == 202 and "set-cookie" in created.headers  # starting a run creates one


# Scenario [DEMO-07] (docs/testing.md)
def test_a_job_over_its_cpu_time_fails_with_a_stable_code(make_client: Callable[..., TestClient]) -> None:
    settings = demo()
    tight = Settings(workers=1, demo=settings.demo, limits=Limits(max_job_cpu_seconds=0.000_001))
    client = make_client(tight)
    created = submit(client, "video_motion", {"every_nth": 2}, sample="moving-blob")
    body = wait_for(client, created.json()["experimentId"], timeout=60)
    assert body["status"] == "failed"
    assert body["error"] == {"code": "resource_limit", "params": {"what": "cpu_time", "limit": 0}}
    budget = CpuBudget(0)
    budget.check()  # 0 means no limit


# Scenario [DEMO-08] (docs/testing.md)
def test_expired_results_are_deleted_on_a_timer_without_any_request(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    now = [0.0]
    store = ExperimentStore(tmp_path / "store", Settings(experiment_ttl_seconds=60), clock=lambda: now[0])
    token, _ = store.resolve_session(None)
    from vision_lab.service.intake import new_experiment, validated_request

    spec, parameters = validated_request("identity", {}, 1, Limits())
    experiment = store.create(token, new_experiment(b"x", spec, parameters, repeats=1, source="sample", name="x"))
    experiment.set_status("completed")
    now[0] = 1000.0  # well past the 60-second time to live
    monkeypatch.setattr(app_module, "SWEEP_SECONDS", 0.01)

    async def sweep_once() -> None:
        stop = asyncio.Event()
        task = asyncio.create_task(app_module._sweep_expired(store, stop))
        await asyncio.sleep(0.2)
        stop.set()
        await task

    asyncio.run(sweep_once())
    assert store.stats().experiments == 0 and not experiment.directory.exists()
    store.close()


# Scenario [DEMO-09] (docs/testing.md)
def test_the_limits_tell_the_page_it_is_a_public_demo(demo_client: Callable[..., TestClient], client: TestClient) -> None:
    body = demo_client().get("/api/v1/limits").json()
    assert body["mode"] == "demo" and body["retentionMinutes"] == 30
    assert client.get("/api/v1/limits").json()["mode"] == "local"
    assert json.loads(client.get("/api/v1/limits").text)["retentionMinutes"] == 30
