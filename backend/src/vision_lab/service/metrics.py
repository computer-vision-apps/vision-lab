"""Operational metrics in the Prometheus text exposition format, with no extra dependency.

What is counted is deliberately small and bounded: requests by method, route *template* and status class, request
latency per route template, and finished jobs by kind and status. Route templates (`/api/v1/experiments/{id}`),
never concrete paths, are the labels, so identifiers cannot leak and an attacker cannot create unlimited series;
beyond MAX_SERIES distinct routes everything is folded into `other`. Gauges (store size, sessions, jobs in flight,
memory) are supplied at scrape time by the caller. Nothing here records a cookie, header, query string or body.
"""

from __future__ import annotations

import threading
from collections.abc import Mapping

BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0)  # seconds
JOB_BUCKETS = (0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0, 60.0)  # seconds, from creation to the end
MAX_SERIES = 200
METHODS = frozenset({"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"})
CONTENT_TYPE = "text/plain; version=0.0.4; charset=utf-8"


def _escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def _labels(**labels: str) -> str:
    return "{" + ",".join(f'{name}="{_escape(value)}"' for name, value in labels.items()) + "}"


def _number(value: float) -> str:
    """Whole numbers without a decimal point or exponent (byte counts stay exact); others as Python prints them."""
    return str(int(value)) if value == int(value) else repr(float(value))


class Metrics:
    def __init__(self, version: str) -> None:
        self._version = version
        self._lock = threading.Lock()
        self._routes: set[str] = set()
        self._requests: dict[tuple[str, str, str], int] = {}
        self._latency: dict[str, list[float]] = {}  # route -> per-bucket counts, then [sum, count]
        self._jobs: dict[tuple[str, str], int] = {}
        self._job_time: dict[str, list[float]] = {}  # kind -> per-bucket counts, then [sum, count]

    def _route_label(self, route: str) -> str:
        if route in self._routes:
            return route
        if len(self._routes) >= MAX_SERIES:
            return "other"
        self._routes.add(route)
        return route

    def observe_request(self, method: str, route: str, status: int, seconds: float) -> None:
        method = method if method in METHODS else "other"
        with self._lock:
            label = self._route_label(route)
            key = (method, label, f"{status // 100}xx")
            self._requests[key] = self._requests.get(key, 0) + 1
            row = self._latency.setdefault(label, [0.0] * (len(BUCKETS) + 2))
            for index, bound in enumerate(BUCKETS):
                if seconds <= bound:
                    row[index] += 1
            row[-2] += seconds
            row[-1] += 1

    def job_finished(self, kind: str, status: str, seconds: float) -> None:
        """Count a finished job and record how long it took from creation, queue time included (what a user feels)."""
        with self._lock:
            self._jobs[kind, status] = self._jobs.get((kind, status), 0) + 1
            row = self._job_time.setdefault(kind, [0.0] * (len(JOB_BUCKETS) + 2))
            for index, bound in enumerate(JOB_BUCKETS):
                if seconds <= bound:
                    row[index] += 1
            row[-2] += seconds
            row[-1] += 1

    def render(self, gauges: Mapping[str, tuple[str, float]]) -> str:
        """The full exposition text. `gauges` maps a metric name to (help text, value); labelled gauges are passed
        as `name{label="value"}` keys that share one help line per base name."""
        with self._lock:
            requests, latency, jobs = (
                dict(self._requests),
                {k: list(v) for k, v in self._latency.items()},
                dict(self._jobs),
            )
            job_time = {k: list(v) for k, v in self._job_time.items()}
        out: list[str] = []
        out += ["# HELP vision_lab_http_requests_total HTTP requests by method, route template and status class.",
                "# TYPE vision_lab_http_requests_total counter"]  # fmt: skip
        out += [
            f"vision_lab_http_requests_total{_labels(method=m, route=r, status=c)} {n}"
            for (m, r, c), n in sorted(requests.items())
        ]
        name = "vision_lab_http_request_duration_seconds"
        out += [f"# HELP {name} HTTP request latency by route template.", f"# TYPE {name} histogram"]
        for route, row in sorted(latency.items()):
            out += [f"{name}_bucket{_labels(route=route, le=f'{b:g}')} {int(row[i])}" for i, b in enumerate(BUCKETS)]
            out += [f"{name}_bucket{_labels(route=route, le='+Inf')} {int(row[-1])}"]
            out += [
                f"{name}_sum{_labels(route=route)} {_number(row[-2])}",
                f"{name}_count{_labels(route=route)} {int(row[-1])}",
            ]
        out += [
            "# HELP vision_lab_jobs_total Finished jobs by kind and final status.",
            "# TYPE vision_lab_jobs_total counter",
        ]
        out += [f"vision_lab_jobs_total{_labels(kind=k, status=s)} {n}" for (k, s), n in sorted(jobs.items())]
        duration = "vision_lab_job_duration_seconds"
        out += [
            f"# HELP {duration} Time from creation to the end of a job, queue time included.",
            f"# TYPE {duration} histogram",
        ]
        for kind, row in sorted(job_time.items()):
            out += [
                f"{duration}_bucket{_labels(kind=kind, le=f'{b:g}')} {int(row[i])}" for i, b in enumerate(JOB_BUCKETS)
            ]
            out += [f"{duration}_bucket{_labels(kind=kind, le='+Inf')} {int(row[-1])}"]
            out += [
                f"{duration}_sum{_labels(kind=kind)} {_number(row[-2])}",
                f"{duration}_count{_labels(kind=kind)} {int(row[-1])}",
            ]
        out += ["# HELP vision_lab_build_info The running version (value is always 1)."]
        out += ["# TYPE vision_lab_build_info gauge", f"vision_lab_build_info{_labels(version=self._version)} 1"]
        described: set[str] = set()
        for series, (help_text, value) in sorted(gauges.items()):
            base = series.split("{", 1)[0]
            if base not in described:
                described.add(base)
                out += [f"# HELP {base} {help_text}", f"# TYPE {base} gauge"]
            out.append(f"{series} {_number(value)}")
        return "\n".join(out) + "\n"
