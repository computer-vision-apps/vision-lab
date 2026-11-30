"""Keypoints and homography lesson: the hand-written DLT, a second view with a known answer, ORB matching, RANSAC."""

from __future__ import annotations

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient

from vision_lab.core import homography as hg
from vision_lab.core.operators import get_operator

from .conftest import submit, wait_for

TRUE_H = np.array([[0.9, -0.12, 30.0], [0.08, 1.05, -12.0], [0.0004, -0.0002, 1.0]])


def textured(seed: int = 4, size: tuple[int, int] = (360, 480)) -> np.ndarray:
    """A picture full of distinct corners: random filled rectangles and circles in random colours."""
    rng = np.random.default_rng(seed)
    picture = np.full((*size, 3), 40, np.uint8)
    for _ in range(140):
        x, y = int(rng.integers(0, size[1] - 20)), int(rng.integers(0, size[0] - 20))
        color = tuple(int(c) for c in rng.integers(60, 256, 3))
        if rng.random() < 0.5:
            cv2.rectangle(picture, (x, y), (x + int(rng.integers(6, 40)), y + int(rng.integers(6, 40))), color, -1)
        else:
            cv2.circle(picture, (x, y), int(rng.integers(3, 15)), color, -1)
    return picture


# Scenario [KPT-01] (docs/test-scenarios.md)
def test_the_four_point_dlt_recovers_a_known_homography() -> None:
    source = np.array([[0.0, 0.0], [479.0, 0.0], [479.0, 359.0], [0.0, 359.0]])
    target = hg.project(TRUE_H, source)
    found = hg.dlt_homography(source, target)
    assert np.allclose(found, TRUE_H, atol=1e-9)
    assert np.max(np.abs(hg.project(found, source) - target)) < 1e-9


# Scenario [KPT-01] (docs/test-scenarios.md)
@pytest.mark.parametrize(
    "change", [hg.ViewChange(12, 0.85, 0.2, 0, 0), hg.ViewChange(-45, 1.5, 0.6, 0, 0), hg.ViewChange(0, 1, 0, 0, 0)]
)
@pytest.mark.parametrize("size", [(1280, 853), (320, 240), (7, 5)])
def test_numpy_dlt_and_opencv_agree_within_the_stated_tolerance(change: hg.ViewChange, size: tuple[int, int]) -> None:
    report = hg.compare_with_opencv(hg.corners_of(*size), hg.moved_corners(*size, change))
    assert report["dltWithinTolerance"] is True
    assert report["dltTolerancePx"] == hg.DLT_TOLERANCE == 1e-3
    assert float(str(report["dltOwnErrorPx"])) < 1e-9  # normalised DLT: exact up to rounding
    assert float(str(report["dltVsOpenCvPx"])) <= hg.DLT_TOLERANCE


def test_the_dlt_needs_exactly_four_pairs() -> None:
    with pytest.raises(ValueError, match="exactly four"):
        hg.dlt_homography(np.zeros((3, 2)), np.zeros((3, 2)))


# Scenario [KPT-02] (docs/test-scenarios.md)
def test_the_virtual_view_moves_the_corners_exactly_where_the_true_homography_says() -> None:
    picture = textured()
    change = hg.ViewChange(rotate_deg=10, scale=0.9, tilt=0.3, brightness=20, noise=0)
    view, truth = hg.virtual_view(picture, change)
    height, width = picture.shape[:2]
    assert view.shape == picture.shape
    assert np.allclose(hg.project(truth, hg.corners_of(width, height)), hg.moved_corners(width, height, change))
    unchanged, identity = hg.virtual_view(picture, hg.ViewChange(0, 1, 0, 0, 0))
    assert np.allclose(identity, np.eye(3), atol=1e-12)
    assert np.array_equal(unchanged, picture)
    noisy, _ = hg.virtual_view(picture, hg.ViewChange(0, 1, 0, 0, 10.0))
    assert not np.array_equal(noisy, picture)
    assert np.array_equal(noisy, hg.virtual_view(picture, hg.ViewChange(0, 1, 0, 0, 10.0))[0])  # seeded


# Scenario [KPT-03] (docs/test-scenarios.md)
def test_ransac_survives_outliers_that_ruin_plain_least_squares() -> None:
    a = textured()
    height, width = a.shape[:2]
    b, truth = hg.virtual_view(a, hg.ViewChange(8, 0.9, 0.15, 0, 0))
    matches = hg.orb_matches(a, b, features=1500, ratio=0.75)
    assert len(matches.source) >= 50
    clean, _ = hg.estimate(matches, method="ransac", threshold=3.0)
    assert (hg.corner_error(clean, truth, width, height) or 99.0) < 2.0
    polluted = hg.add_outliers(matches, 200, (width, height))
    assert len(polluted.source) == len(matches.source) + 200
    robust, inliers = hg.estimate(polluted, method="ransac", threshold=3.0)
    naive, naive_fit = hg.estimate(polluted, method="least_squares", threshold=3.0)
    robust_error = hg.corner_error(robust, truth, width, height)
    naive_error = hg.corner_error(naive, truth, width, height)
    assert robust_error is not None and robust_error < 3.0
    assert naive_error is not None and naive_error > 20.0
    assert inliers.sum() >= len(matches.source) * 0.8  # RANSAC keeps the real matches as inliers
    assert naive_fit.sum() < inliers.sum()


def test_too_few_matches_give_no_homography() -> None:
    flat = np.full((120, 160, 3), 128, np.uint8)
    matches = hg.orb_matches(flat, flat, features=500, ratio=0.75)
    assert matches.keypoints_a == 0 and len(matches.source) == 0
    found, inliers = hg.estimate(matches, method="ransac", threshold=3.0)
    assert found is None and inliers.size == 0
    assert hg.corner_error(None, np.eye(3), 160, 120) is None
    assert hg.add_outliers(matches, 0, (160, 120)) is matches


def test_large_pictures_are_scaled_to_the_work_size() -> None:
    big = np.zeros((1000, 2000), np.uint8)
    work = hg.work_copy(big)
    assert work.shape == (480, 960, 3)
    small = np.zeros((10, 20, 3), np.uint8)
    assert hg.work_copy(small).shape == (10, 20, 3)


# Scenario [KPT-02] (docs/test-scenarios.md)
def test_the_operator_reports_every_stage_and_draws_four_panels() -> None:
    spec = get_operator("keypoints_homography")
    picture = textured()
    result = spec.run(picture, spec.validate({"outliers": 50}))  # type: ignore[misc]
    m = result.measurements
    assert result.output.shape == (2 * 360, 2 * 480, 3)
    assert m["workSize"] == [480, 360]
    assert m["addedOutliers"] == 50
    assert int(m["inliers"]) <= int(m["matchesAfterRatioTest"]) + 50  # type: ignore[arg-type]
    assert m["cornerErrorPx"] is not None and float(m["cornerErrorPx"]) < 3.0  # type: ignore[arg-type]
    assert m["dltWithinTolerance"] is True
    assert len(m["homographyTrue"]) == 3  # type: ignore[arg-type]
    flat = spec.run(np.full((100, 100, 3), 90, np.uint8), spec.validate({}))  # type: ignore[misc]
    assert flat.measurements["homographyEstimated"] is None and flat.measurements["cornerErrorPx"] is None


# Scenario [KPT-02] (docs/test-scenarios.md)
def test_keypoints_run_through_the_api(client: TestClient) -> None:
    created = submit(client, "keypoints_homography", {"outliers": 20}, sample="card-perspective", repeats=1)
    body = wait_for(client, created.json()["experimentId"])
    assert body["status"] == "completed", body
    assert body["result"]["measurements"]["keypointsA"] > 0
