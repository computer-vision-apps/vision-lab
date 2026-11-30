"""Optical-flow lesson: Lucas-Kanade tracks and Farneback flow measure known motion, and a lighting change fools both."""

from __future__ import annotations

import cv2
import numpy as np
from fastapi.testclient import TestClient

from vision_lab.core.flow import FarnebackProcessor, LucasKanadeProcessor, flow_to_color, relit
from vision_lab.core.operators import get_operator

from .conftest import submit, wait_for

SHIFT = 3  # pixels per frame, to the right


def moving_texture(frames: int = 8) -> list[np.ndarray]:
    """A blurred random texture that slides SHIFT pixels to the right every frame (a camera pan)."""
    rng = np.random.default_rng(9)
    base = cv2.GaussianBlur(rng.integers(0, 256, size=(200, 300 + SHIFT * frames), dtype=np.uint8), (5, 5), 0)
    start = SHIFT * frames
    return [cv2.cvtColor(np.ascontiguousarray(base[:, start - SHIFT * i : start - SHIFT * i + 300]), cv2.COLOR_GRAY2BGR)
            for i in range(frames)]  # fmt: skip


def lucas_kanade(light: tuple[int, int] = (0, 0)) -> LucasKanadeProcessor:
    return LucasKanadeProcessor(max_corners=100, quality=0.01, min_distance=8, window=21, levels=2, light=light)


# Scenario [FLW-01] (docs/test-scenarios.md)
def test_lucas_kanade_measures_the_known_shift() -> None:
    tracker = lucas_kanade()
    results = [tracker.process(frame, index) for index, frame in enumerate(moving_texture())]
    first = results[0].measurements
    assert first["medianStepPx"] is None and int(first["tracked"]) > 20  # type: ignore[arg-type]
    for result in results[1:]:
        assert abs(float(result.measurements["medianStepPx"]) - SHIFT) < 0.3  # type: ignore[arg-type]
    summary = tracker.summary()
    assert summary["processedFrames"] == 8 and int(summary["reseeds"]) >= 1  # type: ignore[arg-type]
    assert results[-1].output.shape == (200, 300, 3)


# Scenario [FLW-02] (docs/test-scenarios.md)
def test_an_exposure_jump_breaks_brightness_constancy_for_lucas_kanade() -> None:
    """From frame 4 on the exposure drops by 40%: the patches no longer match, so the residual jumps."""
    tracker = lucas_kanade(light=(-40, 4))
    results = [tracker.process(frame, i).measurements for i, frame in enumerate(moving_texture())]
    steady = max(float(m["medianTrackError"]) for m in results[1:4])  # type: ignore[arg-type]
    assert float(results[4]["medianTrackError"]) > 3 * steady  # type: ignore[arg-type]
    assert int(results[4]["lost"]) > int(results[3]["lost"])  # type: ignore[arg-type]


# Scenario [FLW-01] (docs/test-scenarios.md)
def test_farneback_measures_the_shift_and_draws_it_as_colour() -> None:
    dense = FarnebackProcessor(window=15, levels=3, max_px=8.0, light=(0, 0))
    frames = moving_texture()
    first = dense.process(frames[0], 0)
    assert first.measurements["meanFlowPx"] is None and not first.output.any()
    second = dense.process(frames[1], 1)
    assert abs(float(second.measurements["meanFlowPx"]) - SHIFT) < 0.6  # type: ignore[arg-type]
    assert float(second.measurements["movingFraction"]) > 0.8  # type: ignore[arg-type]
    assert dense.summary()["processedFrames"] == 2


# Scenario [FLW-02] (docs/test-scenarios.md)
def test_farneback_absorbs_a_global_exposure_change_on_a_still_scene() -> None:
    """The measured contrast with Lucas-Kanade: the dense method's polynomial fit hardly reacts to a global gain."""
    still = moving_texture(1)[0]
    dense = FarnebackProcessor(window=15, levels=3, max_px=8.0, light=(-40, 1))
    dense.process(still, 0)
    after = dense.process(still, 1).measurements
    assert float(after["meanFlowPx"]) < 0.2  # type: ignore[arg-type]
    assert float(after["movingFraction"]) < 0.01  # type: ignore[arg-type]


def test_relit_and_the_colour_scale() -> None:
    frame = np.full((2, 2, 3), 200, np.uint8)
    assert relit(frame, 5, 0, 0) is frame and relit(frame, 2, -30, 3) is frame
    assert relit(frame, 3, -30, 3).max() == 140 and relit(frame, 3, 60, 3).max() == 255
    flow = np.zeros((1, 3, 2), np.float32)
    flow[0, 1] = (4.0, 0.0)  # half of max_px: half brightness
    flow[0, 2] = (0.0, 16.0)  # twice max_px: clipped to full brightness
    hsv = cv2.cvtColor(flow_to_color(flow, 8.0), cv2.COLOR_BGR2HSV)
    assert hsv[0, 0, 2] == 0 and 120 <= hsv[0, 1, 2] <= 135 and hsv[0, 2, 2] == 255


# Scenario [FLW-01] (docs/test-scenarios.md)
def test_flow_operators_run_on_a_video_through_the_api(client: TestClient) -> None:
    for operator in ("flow_lucas_kanade", "flow_farneback"):
        assert get_operator(operator).kind == "video"
        created = submit(client, operator, {"every_nth": 4}, sample="moving-blob")
        body = wait_for(client, created.json()["experimentId"], timeout=60)
        assert body["status"] == "completed", body
        assert body["result"]["timing"]["processedFrames"] == body["frameCount"] > 0
        frames = client.get(f"/api/v1/experiments/{body['experimentId']}/frames").json()
        assert frames[1]["measurements"]["index"] == 4
