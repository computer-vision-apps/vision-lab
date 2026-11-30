"""Optical flow: how far each point moved between two frames.

Both methods rest on *brightness constancy*: a point keeps its brightness as it moves, so a change in brightness at a
place is explained by motion. When the light itself changes, that assumption breaks. `exposure` simulates a sudden
camera exposure change on purpose: from frame `light_at` on, every pixel is multiplied by (1 + exposure / 100).

Measured on the motorway clip (docs/learning.md): at the jump, Lucas-Kanade's matching error rises several-fold and it
loses most of its points, because the patch it searches for no longer exists. Farneback barely reacts: it fits a local
polynomial to each neighbourhood and compares the shapes of those fits, which a global change of gain or offset hardly
alters. It can still be fooled by uneven changes over weakly textured surfaces, such as a shadow sliding over a road.

A processor sees only the *sampled* frames (`every_nth`), so motion between two processed frames is `every_nth` times
the motion between neighbouring frames of the clip.
"""

from __future__ import annotations

from collections import deque

import cv2
import numpy as np
from numpy.typing import NDArray

from vision_lab.core.cvtypes import u8
from vision_lab.core.types import Image, JsonValue, OperatorResult

TRAIL_LENGTH = 12
MOVING_PIXELS = 1.0  # a pixel whose flow is longer than this many pixels counts as moving
_TRACK = (0, 255, 0)
_POINT = (0, 0, 255)


def relit(frame: Image, index: int, exposure: int, light_at: int) -> Image:
    """From frame `light_at` on, scale every pixel by (1 + exposure / 100): a sudden exposure change."""
    if exposure == 0 or index < light_at:
        return frame
    return u8(np.clip(np.rint(frame * (1.0 + exposure / 100.0)), 0, 255).astype(np.uint8))


class LucasKanadeProcessor:
    """Shi-Tomasi corners tracked with pyramidal Lucas-Kanade (`cv2.calcOpticalFlowPyrLK`); trails drawn per point."""

    def __init__(
        self, *, max_corners: int, quality: float, min_distance: int, window: int, levels: int,
        light: tuple[int, int],
    ) -> None:  # fmt: skip
        self._quality, self._min_distance = quality, min_distance
        self._lk_args = {"winSize": (window, window), "maxLevel": levels,
                         "criteria": (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 20, 0.03)}  # fmt: skip
        self._exposure, self._light_at = light
        self._max_corners = max_corners
        self._previous: Image | None = None
        self._points: NDArray[np.float32] = np.zeros((0, 1, 2), np.float32)
        self._trails: list[deque[tuple[int, int]]] = []
        self._frames = self._lost = self._reseeds = 0
        self._tracked_total = 0

    def _seed(self, gray: Image) -> None:
        found = cv2.goodFeaturesToTrack(gray, self._max_corners, self._quality, self._min_distance)
        self._points = np.zeros((0, 1, 2), np.float32) if found is None else found.astype(np.float32)
        self._trails = [deque([(round(float(p[0][0])), round(float(p[0][1])))], maxlen=TRAIL_LENGTH)
                        for p in self._points]  # fmt: skip
        self._reseeds += 1

    def _track(self, gray: Image) -> dict[str, JsonValue]:
        moved, status, error = cv2.calcOpticalFlowPyrLK(  # type: ignore[call-overload]  # None: let OpenCV allocate
            self._previous, gray, self._points, None, **self._lk_args
        )
        ok = status.ravel() == 1
        lost = int(np.count_nonzero(~ok))
        steps = np.linalg.norm(moved[ok] - self._points[ok], axis=-1).ravel()
        residual = error.ravel()[ok]
        self._trails = [trail for trail, keep in zip(self._trails, ok, strict=True) if keep]
        self._points = moved[ok].reshape(-1, 1, 2)
        for trail, point in zip(self._trails, self._points, strict=True):
            trail.append((round(float(point[0][0])), round(float(point[0][1]))))
        self._lost += lost
        return {
            "lost": lost,
            "medianStepPx": round(float(np.median(steps)), 3) if len(steps) else None,
            "medianTrackError": round(float(np.median(residual)), 3) if len(residual) else None,
        }

    def process(self, frame: Image, index: int) -> OperatorResult:
        picture = relit(frame, index, self._exposure, self._light_at)
        gray = u8(cv2.cvtColor(picture, cv2.COLOR_BGR2GRAY))
        measurements: dict[str, JsonValue] = {"index": index, "lost": 0, "medianStepPx": None,
                                              "medianTrackError": None}  # fmt: skip
        if self._previous is not None and len(self._points) > 0:
            measurements.update(self._track(gray))
        if len(self._points) < self._max_corners // 2:  # too few points left: find new corners
            self._seed(gray)
        self._previous = gray
        self._frames += 1
        self._tracked_total += len(self._points)
        measurements["tracked"] = len(self._points)
        canvas = picture.copy()
        for trail in self._trails:
            if len(trail) > 1:
                cv2.polylines(canvas, [np.array(trail, dtype=np.int32)], False, _TRACK, 1, cv2.LINE_AA)
            cv2.circle(canvas, trail[-1], 2, _POINT, -1)
        return OperatorResult(canvas, measurements)

    def summary(self) -> dict[str, JsonValue]:
        mean = self._tracked_total / self._frames if self._frames else 0.0
        return {"processedFrames": self._frames, "meanTracked": round(mean, 2), "lostTotal": self._lost,
                "reseeds": self._reseeds}  # fmt: skip


def flow_to_color(flow: NDArray[np.float32], max_px: float) -> Image:
    """HSV picture of a flow field: hue = direction, brightness = speed (full brightness at `max_px` or more).

    The scale is fixed, not stretched per frame, so the same colour means the same speed in every frame.
    """
    magnitude, angle = cv2.cartToPolar(flow[..., 0], flow[..., 1], angleInDegrees=True)
    hsv = np.zeros((*flow.shape[:2], 3), dtype=np.uint8)
    hsv[..., 0] = (angle / 2).astype(np.uint8)  # OpenCV hue runs 0..179
    hsv[..., 1] = 255
    hsv[..., 2] = np.clip(magnitude / max_px * 255.0, 0, 255).astype(np.uint8)
    return u8(cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR))


class FarnebackProcessor:
    """Dense flow for every pixel (`cv2.calcOpticalFlowFarneback`), shown as colour."""

    def __init__(self, window: int, levels: int, max_px: float, *, light: tuple[int, int]) -> None:
        self._window, self._levels, self._max_px = window, levels, max_px
        self._exposure, self._light_at = light
        self._previous: Image | None = None
        self._frames = 0
        self._moving: list[float] = []

    def process(self, frame: Image, index: int) -> OperatorResult:
        gray = u8(cv2.cvtColor(relit(frame, index, self._exposure, self._light_at), cv2.COLOR_BGR2GRAY))
        self._frames += 1
        if self._previous is None:
            self._previous = gray
            return OperatorResult(np.zeros_like(frame), {"index": index, "meanFlowPx": None, "movingFraction": None})
        flow = cv2.calcOpticalFlowFarneback(  # type: ignore[call-overload]  # None: let OpenCV allocate the field
            self._previous, gray, None, 0.5, self._levels, self._window, 3, 5, 1.1, 0
        )
        self._previous = gray
        magnitude = np.linalg.norm(flow, axis=-1)
        moving = float(np.mean(magnitude > MOVING_PIXELS))
        self._moving.append(moving)
        return OperatorResult(flow_to_color(flow, self._max_px), {
            "index": index,
            "meanFlowPx": round(float(magnitude.mean()), 3),
            "p95FlowPx": round(float(np.percentile(magnitude, 95)), 3),
            "movingFraction": round(moving, 4),
        })

    def summary(self) -> dict[str, JsonValue]:
        mean = float(np.mean(self._moving)) if self._moving else 0.0
        return {"processedFrames": self._frames, "meanMovingFraction": round(mean, 4)}
