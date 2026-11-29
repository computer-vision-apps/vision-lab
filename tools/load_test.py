"""Measure the real server under concurrent load, over real HTTP, and write docs/evidence/load.json.

    python tools/load_test.py [--runs-per-client 12] [--machine "CPU name, RAM"] [--output path]

It starts its own server (`python -m vision_lab serve` on a free loopback port, metrics on), then for each scenario
and each concurrency level runs that many simulated users, each a separate anonymous session, each doing
create -> poll -> delete in a loop. It records per-run latency (create to finished), create-request latency,
throughput, failures and the server's peak resident memory, and finally cross-checks its own count of finished jobs
against the server's `/metrics`. Percentiles use the nearest-rank method; with few runs p99 is simply the slowest run,
and the output says how many runs each figure rests on. Numbers are for the machine named in the output only.
"""

# Scenario [OPS-05] (docs/test-scenarios.md): this tool is the proof.

from __future__ import annotations

import argparse
import http.client
import json
import math
import os
import platform
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import cv2
import psutil
from smoke_http import ACCEPTED, CLIENT_HEADER, Client, multipart
from verify_wheel import free_port, stop, wait_ready

from vision_lab.analysis import synthetic
from vision_lab.core.cvtypes import u8
from vision_lab.io.encode import encode_png
from vision_lab.service.manifest import environment

ROOT = Path(__file__).resolve().parent.parent
TARGET = ROOT / "docs" / "evidence" / "load.json"
CONCURRENCY = (1, 2, 4, 8)
TERMINAL = {"completed", "failed", "cancelled"}
RUN_DEADLINE_SECONDS = 180
API_SAMPLES = 300


@dataclass(frozen=True)
class Scenario:
    name: str
    operator: str
    parameters: dict[str, Any]
    input: str  # a label for the report
    sample_id: str | None = None
    upload: bytes | None = None


def picture(width: int, height: int) -> bytes:
    return encode_png(u8(cv2.resize(synthetic.shapes_scene(), (width, height), interpolation=cv2.INTER_NEAREST)))


def scenarios() -> list[Scenario]:
    hd, large = picture(1920, 1080), picture(4000, 3000)
    return [
        Scenario("grayscale", "grayscale", {}, "1920x1080", upload=hd),
        Scenario("gaussian_blur", "gaussian_blur", {"ksize": 9}, "1920x1080", upload=hd),
        Scenario("canny", "canny", {}, "1920x1080", upload=hd),
        Scenario("threshold_adaptive", "threshold_adaptive", {}, "1920x1080", upload=hd),
        Scenario("contours", "contours", {}, "1920x1080", upload=hd),
        Scenario("grayscale", "grayscale", {}, "4000x3000", upload=large),
        Scenario("canny", "canny", {}, "4000x3000", upload=large),
        Scenario("video_motion", "video_motion", {"every_nth": 2}, "sample clip, 120 frames", sample_id="moving-blob"),
    ]


def percentile(values: list[float], q: float) -> float:
    """Nearest-rank percentile, so the result is always a value that was actually measured."""
    ordered = sorted(values)
    return ordered[max(0, math.ceil(q / 100 * len(ordered)) - 1)]


def summary(values: list[float]) -> dict[str, float | int | None]:
    if not values:
        return {"n": 0, "p50": None, "p95": None, "p99": None, "max": None}
    return {
        "n": len(values),
        **{f"p{q}": round(percentile(values, q), 1) for q in (50, 95, 99)},
        "max": round(max(values), 1),
    }


class Persistent:
    """One simulated user: a single keep-alive connection and its own anonymous session cookie, like a browser tab.

    A new TCP connection per request (what urllib does) exhausts the operating system's ports at these request rates,
    which would measure the test tool, not the server."""

    def __init__(self, base_url: str) -> None:
        host, _, port = base_url.removeprefix("http://").partition(":")
        self._address = (host, int(port))
        self._cookie = ""
        self._connection = http.client.HTTPConnection(*self._address, timeout=60)

    def _send(
        self, method: str, path: str, body: bytes | None, headers: dict[str, str]
    ) -> tuple[int, dict[str, str], bytes]:
        sent = {**headers, **({"Cookie": self._cookie} if self._cookie else {})}
        self._connection.request(method, path, body=body, headers=sent)
        response = self._connection.getresponse()
        data = response.read()
        cookie = response.getheader("Set-Cookie")
        if cookie and cookie.startswith("vl_session="):
            self._cookie = cookie.split(";", 1)[0]
        return response.status, dict(response.getheaders()), data

    def request(
        self, method: str, path: str, *, body: bytes | None = None, headers: dict[str, str] | None = None
    ) -> tuple[int, dict[str, str], bytes]:
        try:
            return self._send(method, path, body, headers or {})
        except (http.client.HTTPException, ConnectionError):
            self._connection.close()  # the server closed an idle connection: reconnect
            self._connection = http.client.HTTPConnection(*self._address, timeout=60)
            if method == "POST":
                raise  # never replay a create: it might have been accepted
            return self._send(method, path, body, headers or {})

    def json(self, method: str, path: str, **kwargs: Any) -> tuple[int, Any]:
        status, _, raw = self.request(method, path, **kwargs)
        return status, json.loads(raw) if raw else None


class MemorySampler:
    """Samples resident memory of the server's whole process tree in the background and keeps the peak.

    On Windows the virtual-environment `python.exe` is a small launcher that starts the real interpreter as a child,
    so the launcher's own memory (about 4 MB) says nothing; the tree is summed. Pages shared between processes are
    counted once per process, so the figure is an upper bound."""

    def __init__(self, pid: int) -> None:
        self._process = psutil.Process(pid)
        self._stop = threading.Event()
        self.peak = self._tree_rss()
        self._thread = threading.Thread(target=self._poll, daemon=True)

    def _tree_rss(self) -> int:
        total = 0
        for process in [self._process, *self._process.children(recursive=True)]:
            try:
                total += process.memory_info().rss
            except psutil.Error:
                continue  # exited between listing and reading
        return total

    def _poll(self) -> None:
        while not self._stop.wait(0.05):
            self.peak = max(self.peak, self._tree_rss())

    def __enter__(self) -> MemorySampler:
        self._thread.start()
        return self

    def __exit__(self, *_: object) -> None:
        self._stop.set()
        self._thread.join(timeout=2)

    @property
    def peak_mb(self) -> float:
        return float(round(self.peak / (1024 * 1024), 1))


def one_run(client: Persistent, scenario: Scenario) -> tuple[float, float, str]:
    """Create, wait for the end, delete. Returns (create ms, total ms, final status or HTTP status)."""
    request = {"operator": scenario.operator, "parameters": scenario.parameters, "repeats": 1}
    if scenario.sample_id:
        request["sampleId"] = scenario.sample_id
    body, headers = multipart(request, scenario.upload)
    started = time.perf_counter()
    try:
        status, created = client.json("POST", "/api/v1/experiments", body=body, headers=headers)
    except OSError:  # connection reset or timeout: a failure of the server under test, not of this tool
        return (time.perf_counter() - started) * 1000, (time.perf_counter() - started) * 1000, "connection error"
    create_ms = (time.perf_counter() - started) * 1000
    if status != ACCEPTED:
        return create_ms, create_ms, f"http {status}"
    experiment_id = created["experimentId"]
    deadline = time.monotonic() + RUN_DEADLINE_SECONDS
    final = "timeout"
    while time.monotonic() < deadline:
        _, view = client.json("GET", f"/api/v1/experiments/{experiment_id}")
        if view["status"] in TERMINAL:
            final = view["status"]
            break
        time.sleep(0.02)
    total_ms = (time.perf_counter() - started) * 1000
    client.request("DELETE", f"/api/v1/experiments/{experiment_id}", headers=CLIENT_HEADER)
    return create_ms, total_ms, final


def user(base_url: str, scenario: Scenario, runs: int) -> list[tuple[float, float, str]]:
    client = Persistent(base_url)  # its own connection and cookie: its own anonymous session
    return [one_run(client, scenario) for _ in range(runs)]


def run_level(base_url: str, scenario: Scenario, users: int, runs_each: int, *, server_pid: int) -> dict[str, Any]:
    with MemorySampler(server_pid) as memory:
        started = time.perf_counter()
        with ThreadPoolExecutor(max_workers=users) as pool:
            results = [
                r for batch in pool.map(lambda _: user(base_url, scenario, runs_each), range(users)) for r in batch
            ]
        wall = time.perf_counter() - started
    done = [r for r in results if r[2] == "completed"]
    failures: dict[str, int] = {}
    for _, _, outcome in results:
        if outcome != "completed":
            failures[outcome] = failures.get(outcome, 0) + 1
    return {
        "scenario": scenario.name,
        "input": scenario.input,
        "concurrentUsers": users,
        "runs": len(results),
        "completed": len(done),
        "failures": failures,
        "totalLatencyMs": summary([r[1] for r in done]),
        "createLatencyMs": summary([r[0] for r in done]),
        "throughputPerSecond": round(len(done) / wall, 2),
        "serverRssPeakMb": memory.peak_mb,
    }


def api_overhead(base_url: str) -> dict[str, Any]:
    client, out = Persistent(base_url), {}
    for path in ("/health/ready", "/api/v1/limits"):
        times = []
        for _ in range(API_SAMPLES):
            started = time.perf_counter()
            client.request("GET", path)
            times.append((time.perf_counter() - started) * 1000)
        out[path] = summary(times)
    return out


def metrics_cross_check(base_url: str, expected_jobs: int) -> dict[str, Any]:
    _, _, raw = Client(base_url).request("GET", "/metrics")
    counted = sum(
        float(line.rsplit(" ", 1)[1]) for line in raw.decode().splitlines() if line.startswith("vision_lab_jobs_total{")
    )
    return {
        "clientCountedRuns": expected_jobs,
        "serverCountedJobs": int(counted),
        "agree": int(counted) == expected_jobs,
    }


class ServerProcess:
    """The server under test, started the way a user would start it, with its log kept for diagnosis."""

    def __init__(self) -> None:
        self.port = free_port()
        self.base_url = f"http://127.0.0.1:{self.port}"
        # Every simulated user is a new anonymous session and sessions live for the idle TTL, so the default cap of 20
        # would end the test, not measure the server. The cap itself is a documented property of the local profile.
        self._env = {
            **os.environ,
            "VISION_LAB_METRICS": "on",
            "VISION_LAB_PORT": str(self.port),
            "VISION_LAB_MAX_SESSIONS": "500",
        }
        self._cleanup = ExitStack()
        self._log = self._cleanup.enter_context(tempfile.TemporaryFile())  # ruff: ignore[open-file-with-context-handler]
        self.process: subprocess.Popen[bytes] | None = None

    def __enter__(self) -> ServerProcess:
        flags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
        command = [sys.executable, "-m", "vision_lab", "serve"]
        self.process = subprocess.Popen(
            command, env=self._env, stdout=self._log, stderr=subprocess.STDOUT, creationflags=flags
        )
        wait_ready(self.base_url, self.process)
        return self

    @property
    def pid(self) -> int:
        assert self.process is not None
        return self.process.pid

    def finish(self) -> str:
        """Stop it the way Ctrl+C or `docker stop` would. Shows the server's own log if that was not graceful."""
        assert self.process is not None
        outcome = stop(self.process)
        if outcome != "graceful":
            self._log.seek(0)
            tail = self._log.read()[-3000:].decode(errors="replace")
            print(f"server log tail after a shutdown that was not graceful:\n{tail}")
        return outcome

    def __exit__(self, *_: object) -> None:
        if self.process is not None and self.process.poll() is None:
            self.process.kill()
        self._cleanup.close()


def measure_all(server: ServerProcess, runs_each: int) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for scenario in scenarios():
        for users in CONCURRENCY:
            row = run_level(server.base_url, scenario, users, runs_each, server_pid=server.pid)
            rows.append(row)
            latency = row["totalLatencyMs"]
            print(
                f"{scenario.name:20} {scenario.input:24} users={users} p50={latency['p50']} ms "
                f"p95={latency['p95']} ms failures={row['failures']}"
            )
    return rows


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--runs-per-client", type=int, default=12)
    parser.add_argument("--machine", default="", help="a description of the hardware, e.g. 'CPU model, 32 GB RAM'")
    parser.add_argument("--output", type=Path, default=TARGET)
    args = parser.parse_args(argv)
    with ServerProcess() as server:
        rows = measure_all(server, args.runs_per_client)
        report: dict[str, Any] = {
            "generatedAtUtc": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "machine": {
                **environment(),
                "description": args.machine,
                "totalMemoryGb": round(psutil.virtual_memory().total / 2**30, 1),
                "processor": platform.processor(),
            },
            "config": {
                "workers": 2,
                "runsPerClient": args.runs_per_client,
                "repeats": 1,
                "concurrentUsers": list(CONCURRENCY),
                "server": "python -m vision_lab serve; metrics on and 500 sessions, otherwise defaults",
            },
            "apiOverhead": api_overhead(server.base_url),
            "scenarios": rows,
            "metricsCrossCheck": metrics_cross_check(server.base_url, sum(r["runs"] for r in rows)),
            "note": "Single machine, single run of the tool, anonymous sessions on loopback. Not a capacity guarantee.",
        }
        report["shutdown"] = server.finish()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    check = report["metricsCrossCheck"]
    print(
        f"wrote {args.output}; jobs counted: server {check['serverCountedJobs']}, client {check['clientCountedRuns']}"
    )
    mean_ok = statistics.fmean(r["completed"] / r["runs"] for r in rows)
    print(f"mean completion rate {mean_ok:.3f}; server shutdown: {report['shutdown']}")
    return 0 if check["agree"] else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
