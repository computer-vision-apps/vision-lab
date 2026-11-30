"""Checks for exercise 3: nms."""

from __future__ import annotations

import cv2
import numpy as np
import pytest
from nms import nms

pytestmark = pytest.mark.exercise


def opencv_keeps(boxes: list[tuple[float, ...]], scores: list[float], threshold: float) -> set[int]:
    xywh = [[x1, y1, x2 - x1, y2 - y1] for x1, y1, x2, y2 in boxes]
    return {int(i) for i in np.asarray(cv2.dnn.NMSBoxes(xywh, scores, 0.0, threshold)).ravel()}


def test_the_worked_example() -> None:
    boxes = [(0, 0, 10, 10), (2, 0, 12, 10), (20, 20, 30, 30)]
    assert nms(boxes, [0.9, 0.8, 0.7], 0.45) == [0, 2]  # type: ignore[arg-type]
    assert nms(boxes, [0.9, 0.8, 0.7], 0.7) == [0, 1, 2]  # type: ignore[arg-type]  # 0.667 is not above 0.7


def test_best_score_first_whatever_the_input_order() -> None:
    boxes = [(20, 20, 30, 30), (0, 0, 10, 10), (2, 0, 12, 10)]
    assert nms(boxes, [0.7, 0.9, 0.8], 0.45) == [1, 0]  # type: ignore[arg-type]


@pytest.mark.parametrize("threshold", [0.2, 0.45, 0.7])
def test_keeps_the_same_boxes_as_opencv(threshold: float) -> None:
    rng = np.random.default_rng(3)
    corners = rng.uniform(0, 100, size=(40, 2))
    sizes = rng.uniform(5, 30, size=(40, 2))
    boxes = [(float(x), float(y), float(x + w), float(y + h)) for (x, y), (w, h) in zip(corners, sizes, strict=True)]
    scores = [float(s) for s in rng.uniform(0, 1, size=40)]
    kept = nms(boxes, scores, threshold)  # type: ignore[arg-type]
    assert set(kept) == opencv_keeps(boxes, scores, threshold)
    assert kept == sorted(kept, key=lambda i: -scores[i])


def test_empty_input_and_untouched_inputs() -> None:
    assert nms([], [], 0.5) == []
    boxes, scores = [(0, 0, 10, 10), (1, 1, 11, 11)], [0.4, 0.6]
    nms(boxes, scores, 0.5)  # type: ignore[arg-type]
    assert boxes == [(0, 0, 10, 10), (1, 1, 11, 11)]
    assert scores == [0.4, 0.6]
