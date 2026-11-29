"""Per-frame video processors: plain frame sampling and background-subtraction motion tracking.

A processor is created once per video and sees only the *sampled* frames, in order. For the
motion processor that matters: MOG2's ``history`` counts frames it is shown, so with
``every_nth=2`` the background model forgets in twice the wall-clock time.
"""

from __future__ import annotations

from collections import deque

import cv2
import numpy as np

from vision_lab.core.cvtypes import u8
from vision_lab.core.types import Image, JsonValue, OperatorResult

_TRAIL_LENGTH = 30
_MASK_TINT = (0, 0, 255)
_CENTROID = (0, 255, 255)


class SampleProcessor:
    """Pass frames through unchanged: lets you browse a video at a chosen sampling rate."""

    def process(self, frame: Image, index: int) -> OperatorResult:  # ruff: ignore[no-self-use] - implements VideoProcessor
        return OperatorResult(frame.copy(), {"index": index})

    def summary(self) -> dict[str, JsonValue]:  # ruff: ignore[no-self-use] - implements VideoProcessor
        return {}


class MotionProcessor:
    """MOG2 background subtraction, morphological clean-up, then the largest blob's centroid."""

    def __init__(self, history: int, var_threshold: float, open_ksize: int, min_area: int) -> None:
        self._model = cv2.createBackgroundSubtractorMOG2(
            history=history, varThreshold=var_threshold, detectShadows=False
        )
        shape = (open_ksize, open_ksize)
        self._kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, shape) if open_ksize > 1 else None
        self._min_area = min_area
        self._trail: deque[tuple[int, int]] = deque(maxlen=_TRAIL_LENGTH)
        self._frames = 0
        self._detected = 0

    def _largest_blob(self, mask: Image) -> tuple[tuple[float, float] | None, int]:
        contours = [c for c in cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[-2]
                    if cv2.contourArea(c) >= self._min_area]
        if not contours:
            return None, 0
        biggest = max(contours, key=cv2.contourArea)
        moments = cv2.moments(biggest)
        if moments["m00"] <= 0:
            return None, len(contours)
        return (moments["m10"] / moments["m00"], moments["m01"] / moments["m00"]), len(contours)

    def process(self, frame: Image, index: int) -> OperatorResult:
        mask = u8(self._model.apply(frame))
        if self._kernel is not None:
            mask = u8(cv2.morphologyEx(mask, cv2.MORPH_OPEN, self._kernel))
        centroid, blobs = self._largest_blob(mask)
        picture = frame.copy()
        picture[mask > 0] = (0.5 * picture[mask > 0] + 0.5 * np.array(_MASK_TINT)).astype(np.uint8)
        measurements: dict[str, JsonValue] = {
            "index": index,
            "blobCount": blobs,
            "foregroundPixels": int(np.count_nonzero(mask)),
            "centroid": None,
        }
        self._frames += 1
        if centroid is not None:
            point = (round(centroid[0]), round(centroid[1]))
            self._trail.append(point)
            self._detected += 1
            measurements["centroid"] = [round(centroid[0], 2), round(centroid[1], 2)]
            cv2.drawMarker(picture, point, _CENTROID, cv2.MARKER_CROSS, 9, 1)
        if len(self._trail) > 1:
            cv2.polylines(picture, [np.array(self._trail, dtype=np.int32)], False, _CENTROID, 1)
        return OperatorResult(picture, measurements)

    def summary(self) -> dict[str, JsonValue]:
        return {"processedFrames": self._frames, "framesWithDetection": self._detected}
