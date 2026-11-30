"""Exercise 2: intersection over union of two boxes."""

from __future__ import annotations

Box = tuple[float, float, float, float]  # x1, y1, x2, y2 with x1 <= x2 and y1 <= y2; width = x2 - x1 (no "+1")


def iou(a: Box, b: Box) -> float:
    """The overlap of two boxes divided by the area they cover together, from 0.0 (apart) to 1.0 (identical).

    Rules:

    - Boxes that only touch along an edge do not overlap: IoU 0.0.
    - If both boxes have zero area, return 0.0 rather than dividing by zero.
    - iou(a, b) must equal iou(b, a).

    Worked check: (0, 0, 10, 10) and (5, 0, 15, 10) overlap in a 5 x 10 strip, 50 pixels, and cover 100 + 100 - 50 =
    150 pixels together, so IoU = 1/3.
    """
    raise NotImplementedError("write iou: see the docstring")
