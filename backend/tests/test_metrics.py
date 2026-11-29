"""Metrics in the Prometheus text format: off by default, bounded in size, and free of anything sensitive."""

from __future__ import annotations

import re
import threading
from collections.abc import Callable
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from vision_lab import __version__
from vision_lab.config import Settings, load_settings
from vision_lab.errors import ConfigError
from vision_lab.service.metrics import BUCKETS, JOB_BUCKETS, MAX_SERIES, Metrics

from .conftest import submit, wait_for


def sample_value(text: str, series: str) -> float:
    """The value of one exact series line, e.g. `vision_lab_jobs_total{kind="image",status="completed"}`."""
    for line in text.splitlines():
        if line.startswith(series + " "):
            return float(line.rsplit(" ", 1)[1])
    raise AssertionError(f"{series} not found in:\n{text}")


# ---- the collector ------------------------------------------------------------------------------------------


# Scenario [OPS-04] (docs/test-scenarios.md)
def test_requests_are_counted_by_method_route_and_status_class() -> None:
    metrics = Metrics("1.2.3")
    metrics.observe_request("GET", "/api/v1/samples", 200, 0.004)
    metrics.observe_request("GET", "/api/v1/samples", 304, 0.002)
    metrics.observe_request("POST", "/api/v1/experiments", 429, 0.05)
    text = metrics.render({})
    assert sample_value(text, 'vision_lab_http_requests_total{method="GET",route="/api/v1/samples",status="2xx"}') == 1
    assert sample_value(text, 'vision_lab_http_requests_total{method="GET",route="/api/v1/samples",status="3xx"}') == 1
    assert (
        sample_value(text, 'vision_lab_http_requests_total{method="POST",route="/api/v1/experiments",status="4xx"}')
        == 1
    )


# Scenario [OPS-04] (docs/test-scenarios.md)
def test_the_latency_histogram_is_cumulative_with_sum_count_and_an_infinite_bucket() -> None:
    metrics = Metrics("x")
    for seconds in (0.004, 0.02, 0.02, 30.0):
        metrics.observe_request("GET", "/r", 200, seconds)
    text = metrics.render({})
    name = "vision_lab_http_request_duration_seconds"
    assert sample_value(text, f'{name}_bucket{{route="/r",le="0.005"}}') == 1
    assert sample_value(text, f'{name}_bucket{{route="/r",le="0.025"}}') == 3
    assert sample_value(text, f'{name}_bucket{{route="/r",le="10"}}') == 3
    assert sample_value(text, f'{name}_bucket{{route="/r",le="+Inf"}}') == 4
    assert sample_value(text, f'{name}_count{{route="/r"}}') == 4
    assert sample_value(text, f'{name}_sum{{route="/r"}}') == pytest.approx(30.044)
    counts = [sample_value(text, f'{name}_bucket{{route="/r",le="{b:g}"}}') for b in BUCKETS]
    assert counts == sorted(counts), "histogram buckets never decrease"


# Scenario [OPS-04] (docs/test-scenarios.md)
def test_jobs_and_gauges_are_rendered_with_help_and_type_lines() -> None:
    metrics = Metrics("9.9.9")
    metrics.job_finished("image", "completed", 0.3)
    metrics.job_finished("image", "completed", 0.04)
    metrics.job_finished("video", "failed", 70.0)
    text = metrics.render({"vision_lab_store_bytes": ("Bytes of experiment files stored.", 1234.0)})
    assert sample_value(text, 'vision_lab_jobs_total{kind="image",status="completed"}') == 2
    assert sample_value(text, 'vision_lab_jobs_total{kind="video",status="failed"}') == 1
    assert sample_value(text, "vision_lab_store_bytes") == 1234
    assert sample_value(text, 'vision_lab_build_info{version="9.9.9"}') == 1
    assert "# TYPE vision_lab_http_requests_total counter" in text
    assert "# TYPE vision_lab_store_bytes gauge" in text
    assert "# HELP vision_lab_store_bytes Bytes of experiment files stored." in text
    assert text.endswith("\n")


# Scenario [OPS-04] (docs/test-scenarios.md)
def test_job_duration_is_a_histogram_per_kind_including_queue_time() -> None:
    metrics = Metrics("x")
    for seconds in (0.04, 0.3, 0.3, 70.0):
        metrics.job_finished("image", "completed", seconds)
    metrics.job_finished("video", "failed", 2.0)
    text = metrics.render({})
    name = "vision_lab_job_duration_seconds"
    assert "# TYPE vision_lab_job_duration_seconds histogram" in text
    assert sample_value(text, f'{name}_bucket{{kind="image",le="0.05"}}') == 1
    assert sample_value(text, f'{name}_bucket{{kind="image",le="0.5"}}') == 3
    assert sample_value(text, f'{name}_bucket{{kind="image",le="60"}}') == 3
    assert sample_value(text, f'{name}_bucket{{kind="image",le="+Inf"}}') == 4
    assert sample_value(text, f'{name}_count{{kind="image"}}') == 4
    assert sample_value(text, f'{name}_sum{{kind="image"}}') == pytest.approx(70.64)
    assert sample_value(text, f'{name}_count{{kind="video"}}') == 1
    counts = [sample_value(text, f'{name}_bucket{{kind="image",le="{b:g}"}}') for b in JOB_BUCKETS]
    assert counts == sorted(counts)


# Scenario [OPS-04] (docs/test-scenarios.md)
def test_label_values_are_escaped_so_a_hostile_route_cannot_break_the_format() -> None:
    metrics = Metrics("x")
    metrics.observe_request("GET", 'a"b\\c\nd', 200, 0.001)
    text = metrics.render({})
    assert 'route="a\\"b\\\\c\\nd"' in text
    assert all(
        re.fullmatch(r"#.*|[a-z_]+(\{.*\})? [-+0-9.eE]+|[a-z_]+(\{.*\})? \+?Inf|", line) for line in text.splitlines()
    )


# Scenario [OPS-04] (docs/test-scenarios.md)
def test_the_number_of_series_is_bounded_whatever_the_traffic() -> None:
    metrics = Metrics("x")
    for index in range(MAX_SERIES * 3):
        metrics.observe_request("GET", f"/route-{index}", 200, 0.001)
    text = metrics.render({})
    routes = set(re.findall(r'vision_lab_http_requests_total\{method="GET",route="([^"]+)"', text))
    assert len(routes) <= MAX_SERIES + 1 and "other" in routes
    assert (
        sample_value(text, 'vision_lab_http_requests_total{method="GET",route="other",status="2xx"}') >= MAX_SERIES * 2
    )


# Scenario [OPS-04] (docs/test-scenarios.md)
def test_counting_from_many_threads_loses_nothing() -> None:
    metrics = Metrics("x")

    def work() -> None:
        for _ in range(500):
            metrics.observe_request("GET", "/r", 200, 0.001)
            metrics.job_finished("image", "completed", 0.1)

    threads = [threading.Thread(target=work) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    text = metrics.render({})
    assert sample_value(text, 'vision_lab_http_requests_total{method="GET",route="/r",status="2xx"}') == 4000
    assert sample_value(text, 'vision_lab_jobs_total{kind="image",status="completed"}') == 4000


# ---- the endpoint -------------------------------------------------------------------------------------------


# Scenario [OPS-04] (docs/test-scenarios.md)
def test_the_endpoint_does_not_exist_unless_it_is_switched_on(client: TestClient) -> None:
    response = client.get("/metrics")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


@pytest.fixture
def metered(make_client: Callable[..., TestClient]) -> TestClient:
    return make_client(Settings(metrics=True))


# Scenario [OPS-04] (docs/test-scenarios.md)
def test_the_endpoint_reports_requests_jobs_and_the_state_of_the_store(metered: TestClient) -> None:
    created = submit(metered, "grayscale", sample="shapes").json()["experimentId"]
    assert wait_for(metered, created)["status"] == "completed"
    metered.get(f"/api/v1/experiments/{created}")
    metered.get("/api/v1/does-not-exist")
    response = metered.get("/metrics")
    assert response.status_code == 200
    assert response.headers["content-type"] == "text/plain; version=0.0.4; charset=utf-8"
    assert response.headers["cache-control"] == "no-store"
    text = response.text
    assert sample_value(text, 'vision_lab_jobs_total{kind="image",status="completed"}') == 1
    assert (
        sample_value(text, 'vision_lab_http_requests_total{method="POST",route="/api/v1/experiments",status="2xx"}')
        == 1
    )
    route = "/api/v1/experiments/{experiment_id}"
    assert sample_value(text, f'vision_lab_http_requests_total{{method="GET",route="{route}",status="2xx"}}') >= 1
    assert sample_value(text, 'vision_lab_http_requests_total{method="GET",route="unmatched",status="4xx"}') == 1
    assert created not in text, "identifiers never become label values"
    assert sample_value(text, "vision_lab_experiments_stored") == 1
    assert sample_value(text, "vision_lab_sessions") == 1
    assert sample_value(text, "vision_lab_store_bytes") > 0
    assert sample_value(text, 'vision_lab_jobs_in_flight{state="processing"}') == 0
    assert sample_value(text, f'vision_lab_build_info{{version="{__version__}"}}') == 1
    assert sample_value(text, "vision_lab_process_resident_memory_bytes") > 0
    assert sample_value(text, "vision_lab_uptime_seconds") >= 0


# Scenario [OPS-04] (docs/test-scenarios.md)
def test_a_failed_and_a_cancelled_run_are_counted_by_status(metered: TestClient) -> None:
    bad = submit(metered, "video_motion", {"every_nth": 2}, sample="moving-blob").json()["experimentId"]
    metered.post(f"/api/v1/experiments/{bad}/cancel")
    wait_for(metered, bad)
    text = metered.get("/metrics").text
    done = sum(float(line.rsplit(" ", 1)[1]) for line in text.splitlines() if line.startswith("vision_lab_jobs_total{"))
    assert done == 1, "exactly one job finished, whichever way it ended"


# Scenario [OPS-04] (docs/test-scenarios.md)
def test_nothing_sensitive_reaches_the_metrics(metered: TestClient) -> None:
    metered.get(
        "/api/v1/samples?token=hunter2", headers={"Cookie": "vl_session=topsecret", "X-Request-ID": "trace-0001"}
    )
    text = metered.get("/metrics").text
    for secret in ("hunter2", "topsecret", "vl_session", "trace-0001"):
        assert secret not in text


# Scenario [OPS-04] (docs/test-scenarios.md)
def test_the_endpoint_is_subject_to_the_same_host_check_as_everything_else(metered: TestClient) -> None:
    response = metered.get("/metrics", headers={"Host": "attacker.example"})
    assert response.status_code == 403 and response.json()["error"]["code"] == "forbidden_origin"


# Scenario [OPS-04] (docs/test-scenarios.md)
def test_the_switch_is_read_from_the_environment_and_validated(tmp_path: Path) -> None:
    assert load_settings({}, tmp_path).metrics is False
    assert load_settings({"VISION_LAB_METRICS": "on"}, tmp_path).metrics is True
    assert load_settings({"VISION_LAB_METRICS": "OFF"}, tmp_path).metrics is False
    with pytest.raises(ConfigError, match="VISION_LAB_METRICS"):
        load_settings({"VISION_LAB_METRICS": "yes"}, tmp_path)
