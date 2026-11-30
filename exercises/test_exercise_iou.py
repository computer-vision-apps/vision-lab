"""Checks for exercise 2: iou."""

from __future__ import annotations

import pytest
from iou import iou

pytestmark = pytest.mark.exercise


@pytest.mark.parametrize(
    ("a", "b", "expected"),
    [
        ((0, 0, 10, 10), (0, 0, 10, 10), 1.0),  # identical
        ((0, 0, 10, 10), (5, 0, 15, 10), 1 / 3),  # half overlap: 50 / 150
        ((0, 0, 10, 10), (2, 2, 4, 4), 4 / 100),  # one inside the other
        ((0, 0, 10, 10), (20, 20, 30, 30), 0.0),  # apart
        ((0, 0, 1, 1), (1, 0, 2, 1), 0.0),  # touching along an edge
        ((0, 0, 4, 4), (2, 2, 6, 6), 4 / 28),
        ((0.5, 0.5, 2.5, 1.5), (1.5, 0.5, 3.5, 1.5), 1 / 3),  # fractional coordinates
    ],
)
def test_known_values(a: tuple[float, ...], b: tuple[float, ...], expected: float) -> None:
    assert iou(a, b) == pytest.approx(expected)  # type: ignore[arg-type]
    assert iou(b, a) == pytest.approx(expected)  # type: ignore[arg-type]


def test_zero_area_boxes_do_not_divide_by_zero() -> None:
    assert iou((3, 3, 3, 3), (3, 3, 3, 3)) == 0.0
    assert iou((0, 0, 0, 5), (0, 0, 10, 10)) == 0.0
