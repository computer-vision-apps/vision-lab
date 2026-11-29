"""M4: the comparison harness reports measured, reproducible numbers and its failure examples are real."""

from __future__ import annotations

import json
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient

from vision_lab.analysis import overlay, synthetic
from vision_lab.analysis.evaluation import SUITES, run_suite
from vision_lab.errors import ErrorCode, LabError


def table(result: dict[str, Any], table_id: str) -> list[dict[str, Any]]:
    found = next(t for t in result["tables"] if t["id"] == table_id)
    return [dict(zip(found["columns"], row, strict=True)) for row in found["rows"]]


@pytest.fixture(scope="module")
def results() -> dict[str, dict[str, Any]]:
    return {suite_id: run_suite(suite_id) for suite_id in SUITES}


# Scenario [CMP-05] (docs/test-scenarios.md)
def test_every_suite_is_deterministic_apart_from_elapsed_time(results: dict[str, dict[str, Any]]) -> None:
    for suite_id, first in results.items():
        again = run_suite(suite_id)
        assert again["tables"] == first["tables"], suite_id
        assert [g["id"] for g in again["gallery"]] == [g["id"] for g in first["gallery"]]
        assert first["environment"]["opencv"]
        assert first["generatedAtUtc"].endswith("Z")
        json.dumps({k: v for k, v in first.items() if k != "gallery"})  # JSON-serialisable


# Scenario [CMP-04] (docs/test-scenarios.md)
def test_blurring_before_canny_rescues_precision_on_noisy_input(results: dict[str, dict[str, Any]]) -> None:
    rows = {(r["noise"], r["detector"]): r for r in table(results["edges"], "edges_by_noise")}
    assert rows[0.0, "canny_raw"]["f1"] == 1.0
    assert rows[12.0, "canny_raw"]["precision"] < 0.2
    assert rows[12.0, "canny_blur5"]["precision"] >= 0.95
    assert all(r["recall"] == 1.0 for r in rows.values())  # blurring cost no recall on these straight lines
    assert rows[24.0, "canny_blur5"]["precision"] > 0.9
    assert [g["id"] for g in results["edges"]["gallery"]] == ["edges_canny_raw", "edges_canny_blur5"]
    assert all(g["dataUri"].startswith("data:image/png;base64,") for g in results["edges"]["gallery"])


# Scenario [CMP-04] (docs/test-scenarios.md)
def test_global_thresholds_fail_under_uneven_light_and_adaptive_does_not(results: dict[str, dict[str, Any]]) -> None:
    rows = {(r["scene"], r["method"]): r["iou"] for r in table(results["thresholds"], "threshold_by_scene")}
    for method in ("global_fixed_127", "global_otsu", "adaptive_mean", "adaptive_gaussian"):
        assert rows["even", method] > 0.99, method
    assert rows["uneven", "global_fixed_127"] < 0.5
    assert rows["uneven", "global_otsu"] < 0.5
    assert rows["uneven", "adaptive_mean"] > 0.99
    assert rows["uneven", "adaptive_gaussian"] > 0.99


# Scenario [CMP-04] (docs/test-scenarios.md)
def test_numpy_and_opencv_agree_and_a_wrong_border_does_not(results: dict[str, dict[str, Any]]) -> None:
    assert all(r["max_diff"] == 0 for r in table(results["convolution"], "convolution_by_border"))
    mismatch = {r["numpy_border"]: r for r in table(results["convolution"], "convolution_border_mismatch")}
    assert mismatch["reflect101"]["max_diff"] == 0
    assert mismatch["zero"]["max_diff"] > 100
    assert mismatch["replicate"]["max_diff"] > 20
    resize = table(results["resize"], "resize_agreement")
    assert all(r["max_diff"] == 0 for r in resize if r["method"] == "nearest")
    assert all(r["max_diff"] <= 1 for r in resize if r["method"] == "bilinear")


# Scenario [CMP-04] (docs/test-scenarios.md)
def test_perspective_needs_an_aspect_hint(results: dict[str, dict[str, Any]]) -> None:
    rows = {r["mode"]: r for r in table(results["perspective"], "perspective_shape")}
    assert abs(rows["auto"]["ratio"] - rows["auto"]["true_ratio"]) > 0.3
    assert abs(rows["hinted"]["ratio"] - rows["hinted"]["true_ratio"]) < 0.01
    assert all(r["content_error"] < 8 for r in rows.values())


# Scenario [CMP-04] (docs/test-scenarios.md)
def test_the_motion_model_forgets_an_object_that_stops(results: dict[str, dict[str, Any]]) -> None:
    rows = {r["history"]: r for r in table(results["motion"], "motion_by_history")}
    assert rows[15]["moving_found"] < rows[30]["moving_found"]
    assert rows[30]["moving_found"] >= 65
    assert rows[200]["mean_error_px"] < rows[15]["mean_error_px"]
    for row in rows.values():
        assert row["still_found"] < row["still_frames"] / 2
        assert row["false_detections"] == 0
        assert row["first_lost_frame"] is not None
        assert row["first_lost_frame"] >= 50
    assert rows[15]["first_lost_frame"] < rows[200]["first_lost_frame"]  # longer memory holds on longer
    trace = table(results["motion"], "motion_trace_history_30")
    assert trace[0]["error_px"] < 2 and any(r["found_x"] is None for r in trace)  # absorbed during the stop


def test_metric_helpers_handle_undefined_rates() -> None:
    assert overlay.ratio(1, 0) is None
    assert overlay.ratio(1, 4) == 0.25
    assert overlay.f1(None, 1.0) is None
    assert overlay.f1(0.0, 0.0) is None
    assert overlay.f1(0.5, 0.5) == 0.5
    truth = np.zeros((20, 20), np.uint8)
    truth[10, 5:15] = 255
    perfect = overlay.edge_metrics(truth, truth)
    assert (perfect["precision"], perfect["recall"], perfect["f1"]) == (1.0, 1.0, 1.0)
    nothing = overlay.edge_metrics(np.zeros_like(truth), truth)
    assert nothing["precision"] is None
    assert nothing["recall"] == 0.0
    assert nothing["f1"] is None
    shifted = np.zeros_like(truth)
    shifted[14, 5:15] = 255  # four rows away: outside a 2 px tolerance
    assert overlay.edge_metrics(shifted, truth)["precision"] == 0.0
    assert overlay.edge_metrics(np.roll(truth, 1, axis=0), truth)["precision"] == 1.0  # one row away: within tolerance


def test_overlay_colours_hits_false_alarms_and_misses() -> None:
    truth = np.zeros((20, 20), np.uint8)
    truth[5, 2:8] = 255
    predicted = np.zeros_like(truth)
    predicted[5, 2:5] = 255  # hits
    predicted[15, 10:12] = 255  # false alarm
    picture = overlay.edge_overlay(np.full((20, 20), 100, np.uint8), predicted, truth)
    assert tuple(picture[5, 3]) == overlay.HIT
    assert tuple(picture[15, 10]) == overlay.FALSE_ALARM
    assert tuple(picture[5, 7]) == overlay.MISS


def test_scenes_have_the_properties_the_experiments_rely_on() -> None:
    scene, mask = synthetic.even_light_scene(3)
    assert scene.shape == (240, 320, 3)
    assert 0 < np.count_nonzero(mask) < mask.size / 2


# Scenario [CMP-06] (docs/test-scenarios.md)
def test_unknown_suite_is_not_found() -> None:
    with pytest.raises(LabError) as caught:
        run_suite("nope")
    assert caught.value.code is ErrorCode.NOT_FOUND


# Scenario [CMP-02] (docs/test-scenarios.md)
def test_analysis_api_lists_runs_and_exports(client: TestClient) -> None:
    listed = client.get("/api/v1/analysis/suites").json()
    assert [s["id"] for s in listed] == list(SUITES)
    assert not any(s["hasResult"] for s in listed)
    assert client.get("/api/v1/analysis/suites/edges/export").status_code == 404  # nothing to export yet
    result = client.post("/api/v1/analysis/suites/edges/run").json()
    assert result["suite"] == "edges"
    assert result["tables"][0]["columns"][0] == "noise"
    assert len(result["gallery"]) == 2
    assert result["gallery"][0]["dataUri"].startswith("data:image/png;base64,")
    assert next(s["hasResult"] for s in client.get("/api/v1/analysis/suites").json()) is True
    export = client.get("/api/v1/analysis/suites/edges/export")
    assert "attachment" in export.headers["content-disposition"]
    assert "base64" not in export.text
    body = export.json()
    assert body["schemaVersion"] == 1
    assert body["gallery"] == [{"id": "edges_canny_raw"}, {"id": "edges_canny_blur5"}]
    assert client.post("/api/v1/analysis/suites/nope/run").status_code == 404


# Scenario [CMP-03] (docs/test-scenarios.md)
def test_only_one_suite_runs_at_a_time(client: TestClient) -> None:
    service = client.app.state.lab.analysis
    assert service._running.acquire(blocking=False)
    try:
        busy = client.post("/api/v1/analysis/suites/resize/run")
        assert busy.status_code == 429
        assert busy.json()["error"]["params"] == {"what": "analysis_busy", "limit": 1}
    finally:
        service._running.release()
    assert client.post("/api/v1/analysis/suites/resize/run").status_code == 200  # and it recovers afterwards
