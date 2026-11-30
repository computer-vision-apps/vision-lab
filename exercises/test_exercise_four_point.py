"""Checks for exercise 4: four_point_homography."""

from __future__ import annotations

import cv2
import numpy as np
import pytest
from four_point import four_point_homography

pytestmark = pytest.mark.exercise

SQUARE = np.array([[0, 0], [1, 0], [1, 1], [0, 1]], dtype=np.float64)
TRAPEZOID = np.array([[0, 0], [4, 0], [3, 2], [1, 2]], dtype=np.float64)


def project(h: np.ndarray, points: np.ndarray) -> np.ndarray:
    mapped = (h @ np.hstack([points, np.ones((len(points), 1))]).T).T
    return mapped[:, :2] / mapped[:, 2:3]


def test_the_worked_example() -> None:
    h = four_point_homography(SQUARE, TRAPEZOID)
    assert h.shape == (3, 3)
    assert np.allclose(h, [[4, 2, 0], [0, 4, 0], [0, 1, 1]], atol=1e-9)
    assert np.allclose(project(h, np.array([[0.5, 0.5]])), [[2.0, 4 / 3]], atol=1e-9)


def test_maps_pixel_corners_exactly_and_agrees_with_opencv() -> None:
    rng = np.random.default_rng(5)
    corners = np.array([[0, 0], [1279, 0], [1279, 853], [0, 853]], dtype=np.float64)
    for _ in range(5):
        moved = corners + rng.uniform(-150, 150, size=(4, 2))
        h = four_point_homography(corners, moved)
        assert h[2, 2] == pytest.approx(1.0)
        assert np.max(np.abs(project(h, corners) - moved)) < 1e-6  # pixels
        opencv = cv2.getPerspectiveTransform(corners.astype(np.float32), moved.astype(np.float32))
        assert np.max(np.abs(project(h, corners) - project(opencv / opencv[2, 2], corners))) < 1e-3


def test_refuses_the_wrong_shapes() -> None:
    with pytest.raises(ValueError):
        four_point_homography(SQUARE[:3], TRAPEZOID[:3])
    with pytest.raises(ValueError):
        four_point_homography(SQUARE, TRAPEZOID.T)
