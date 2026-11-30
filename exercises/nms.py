"""Exercise 3: greedy non-maximum suppression."""

from __future__ import annotations

from collections.abc import Sequence

Box = tuple[float, float, float, float]  # x1, y1, x2, y2


def nms(boxes: Sequence[Box], scores: Sequence[float], iou_threshold: float) -> list[int]:
    """Indices of the boxes to keep, best score first.

    Repeat: take the remaining box with the highest score and keep it; drop every remaining box whose IoU with it is
    greater than `iou_threshold`. Stop when no box remains. (Use your `iou` from exercise 2.)

    Rules:

    - An empty input returns an empty list.
    - Do not change the inputs.
    - The result must keep the same boxes as `cv2.dnn.NMSBoxes(boxes_as_xywh, scores, 0.0, iou_threshold)`.

    Worked check: A (0, 0, 10, 10) scores 0.9, B (2, 0, 12, 10) 0.8, C (20, 20, 30, 30) 0.7. IoU(A, B) = 0.667, above
    0.45, so B is dropped; C overlaps nothing. The answer for threshold 0.45 is [0, 2].
    """
    raise NotImplementedError("write nms: see the docstring")
