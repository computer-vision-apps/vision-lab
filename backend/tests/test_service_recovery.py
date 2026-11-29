"""Exercise actual Uvicorn, process termination, and a separate offline restore."""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import time
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

import pytest
from httpx2 import Client, TransportError

from .conftest import SAMPLES_DIR, wait_for
from .conftest import SERVICE_API as API
from .conftest import SERVICE_AUDIENCE as AUDIENCE
from .conftest import SERVICE_ISSUER as ISSUER

# Keep a deliberately interrupted worker in processing after it writes a partial artifact.
BLOCK_WORKER = """
import threading
from vision_lab.service import service_workers
from vision_lab.cli import main

def block(job, payload, fmt, *, store, limits):
    store.write_bytes(job, "output.png", b"partial")
    threading.Event().wait()

service_workers.run_experiment = block
raise SystemExit(main())
"""


def free_port() -> int:
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


def wait_until_ready(client: Client, process: subprocess.Popen) -> None:
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        if process.poll() is not None:
            pytest.fail(f"service process exited at startup ({process.returncode})")
        try:
            if client.get("/health/ready").status_code == 200:
                break
        except TransportError:
            pass
        time.sleep(0.05)
    else:
        pytest.fail("service process did not become ready")


@contextmanager
def running_service(environment: dict[str, str], *, block: bool = False) -> Generator[tuple[Client, subprocess.Popen]]:
    command = ["-c", BLOCK_WORKER] if block else ["-m", "vision_lab"]
    with subprocess.Popen(
        [sys.executable, *command], env=environment, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    ) as process:
        try:
            with Client(base_url=environment["VISION_LAB_PUBLIC_ORIGIN"], trust_env=False, timeout=2) as client:
                wait_until_ready(client, process)
                yield client, process
        finally:
            if process.poll() is None:
                process.kill()
            process.wait(timeout=10)


# [SVC-02] [SVC-09] A kill leaves a failed job instead of a partial PNG. Completed data restores by owner.
def test_service_process_interruption_and_isolated_restore(service_settings, alice, bob, tmp_path: Path) -> None:
    root = service_settings.service.directory
    port = free_port()
    environment = {
        **{key: value for key, value in os.environ.items() if not key.startswith("VISION_LAB_")},
        "VISION_LAB_MODE": "service",
        "VISION_LAB_PORT": str(port),
        "VISION_LAB_PUBLIC_ORIGIN": f"http://127.0.0.1:{port}",
        "VISION_LAB_ALLOWED_HOST": f"127.0.0.1:{port}",
        "VISION_LAB_TRUSTED_PROXY": "none",
        "VISION_LAB_OIDC_ISSUER": ISSUER,
        "VISION_LAB_OIDC_AUDIENCE": AUDIENCE,
        "VISION_LAB_OIDC_PUBLIC_KEY": str(service_settings.service.public_key),
        "VISION_LAB_DATA_DIR": str(root),
        "VISION_LAB_SAMPLES_DIR": str(SAMPLES_DIR),
        "VISION_LAB_MIN_FREE_BYTES": "0",
    }
    form = {"request": (None, json.dumps({"sampleId": "tiny-pattern", "operator": "identity", "repeats": 1}))}
    with running_service(environment) as (client, _):
        client.headers.update(alice)
        created = client.post(API, files=form)
        assert created.status_code == 202
        retained = created.headers["Location"]
        assert wait_for(client, created.json()["experimentId"])["status"] == "completed"
        png = client.get(retained + "/output").content
        assert png.startswith(b"\x89PNG")
        assert client.get(retained + "/output", headers=bob).status_code == 404
        assert client.delete(retained, headers=bob).status_code == 404

    with running_service(environment, block=True) as (client, process):
        client.headers.update(alice)
        created = client.post(API, files=form)
        assert created.status_code == 202
        interrupted = created.headers["Location"]
        partial = root / "artifacts" / created.json()["experimentId"]
        deadline = time.monotonic() + 5
        while not (partial / "output.png").is_file() and time.monotonic() < deadline:
            time.sleep(0.01)
        assert (partial / "output.png").read_bytes() == b"partial"
        assert client.get(interrupted).json()["status"] == "processing"
        assert client.get(interrupted + "/output").status_code == 404
        process.kill()
        process.wait(timeout=10)

    with running_service(environment) as (client, _):
        assert client.get(interrupted, headers=alice).json()["error"]["params"] == {"reason": "interrupted"}
        assert client.get(interrupted, headers=bob).status_code == 404
        assert not partial.exists()
        assert client.get(retained + "/output", headers=alice).content == png

    backup = tmp_path / "backup"
    restored = tmp_path / "restored"
    shutil.copytree(root, backup)
    shutil.copytree(backup, restored)
    with running_service({**environment, "VISION_LAB_DATA_DIR": str(restored)}) as (client, _):
        assert client.get(retained + "/output", headers=alice).content == png
        assert client.get(retained + "/output", headers=bob).status_code == 404
        assert client.delete(retained, headers=bob).status_code == 404
        assert client.delete(retained, headers=alice).status_code == 204
        assert client.get(retained + "/output", headers=alice).status_code == 404
    assert (root / "artifacts" / retained.rsplit("/", 1)[-1] / "output.png").read_bytes() == png
