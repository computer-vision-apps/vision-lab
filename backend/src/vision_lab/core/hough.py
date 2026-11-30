"""Hough transforms: straight line segments and circles found by voting.

Every edge pixel votes for all the lines (or circles) that could pass through it; shapes that collect many votes
win. Texture also produces edges, and edges that happen to line up collect votes too, so a gravel path or a brick wall
yields "lines" that are not objects. The measurements report how many shapes were found and how the line angles are
spread, so that failure is visible as numbers and not only in the picture.
"""

from __future__ import annotations

import math

import cv2
import numpy as np

from vision_lab.core.cvtypes import u8
from vision_lab.core.pixels import as_bgr, to_gray
from vision_lab.core.types import Image, JsonValue

MAX_REPORTED_CIRCLES = 50
NEAR_AXIS_DEGREES = 15.0  # a segment within this many degrees of horizontal or vertical counts as "near" that axis
_LINE = (0, 0, 255)
_CIRCLE = (0, 200, 255)
_CENTER = (255, 0, 255)


def _stroke(img: Image) -> int:
    """Line thickness that stays visible when a large photo is shown scaled down."""
    return max(1, round(int(max(img.shape[:2])) / 640))


def _edges(gray: Image, low: int, high: int, pre_blur: int) -> Image:
    if pre_blur > 1:
        gray = u8(cv2.GaussianBlur(gray, (pre_blur, pre_blur), 0))
    return u8(cv2.Canny(gray, low, high))


def _orientation_counts(segments: np.ndarray) -> dict[str, JsonValue]:
    """How many segments lie near horizontal, near vertical, or at another angle (0 degrees = horizontal)."""
    near_h = near_v = other = 0
    for x1, y1, x2, y2 in segments:
        angle = abs(math.degrees(math.atan2(float(y2 - y1), float(x2 - x1)))) % 180.0
        angle = min(angle, 180.0 - angle)  # 0..90: distance from horizontal
        if angle <= NEAR_AXIS_DEGREES:
            near_h += 1
        elif angle >= 90.0 - NEAR_AXIS_DEGREES:
            near_v += 1
        else:
            other += 1
    return {"nearHorizontal": near_h, "nearVertical": near_v, "otherAngles": other}


def hough_lines(  # ruff: ignore[too-many-arguments] - one argument per user-facing setting, all keyword-only
    img: Image, *, low: int, high: int, pre_blur: int, votes: int, min_length: int, max_gap: int, show: str
) -> tuple[Image, dict[str, JsonValue]]:
    """Probabilistic Hough transform (`cv2.HoughLinesP`) on Canny edges; draws the segments it finds."""
    edges = _edges(to_gray(img), low, high, pre_blur)
    found = cv2.HoughLinesP(edges, 1, np.pi / 180, votes, minLineLength=min_length, maxLineGap=max_gap)
    segments = np.zeros((0, 4), dtype=np.int32) if found is None else found.reshape(-1, 4).astype(np.int32)
    canvas = cv2.cvtColor(edges, cv2.COLOR_GRAY2BGR) if show == "edges" else as_bgr(img).copy()
    thickness = _stroke(img)
    for x1, y1, x2, y2 in segments:
        cv2.line(canvas, (int(x1), int(y1)), (int(x2), int(y2)), _LINE, thickness, cv2.LINE_AA)
    lengths = np.hypot(segments[:, 2] - segments[:, 0], segments[:, 3] - segments[:, 1])
    measurements: dict[str, JsonValue] = {
        "lineCount": len(segments),
        "edgePixels": int(np.count_nonzero(edges)),
        "medianLengthPx": round(float(np.median(lengths)), 2) if len(segments) else 0.0,
        **_orientation_counts(segments),
    }
    return u8(canvas), measurements


def hough_circles(  # ruff: ignore[too-many-arguments] - one argument per user-facing setting, all keyword-only
    img: Image, *, dp: float, min_dist: int, edge_threshold: int, votes: int, min_radius: int, max_radius: int,
    pre_blur: int,
) -> tuple[Image, dict[str, JsonValue]]:
    """Circle Hough transform (`cv2.HoughCircles`, gradient method). Reports centre and radius of each circle."""
    gray = to_gray(img)
    if pre_blur > 1:
        gray = u8(cv2.medianBlur(gray, pre_blur))
    found = cv2.HoughCircles(
        gray, cv2.HOUGH_GRADIENT, dp=dp, minDist=min_dist, param1=edge_threshold, param2=votes,
        minRadius=min_radius, maxRadius=max_radius,
    )  # fmt: skip
    circles = np.zeros((0, 3), dtype=np.float32) if found is None else found.reshape(-1, 3)
    canvas = as_bgr(img).copy()
    thickness = _stroke(img)
    for x, y, r in circles:
        center = (round(float(x)), round(float(y)))
        cv2.circle(canvas, center, round(float(r)), _CIRCLE, thickness, cv2.LINE_AA)
        cv2.drawMarker(canvas, center, _CENTER, cv2.MARKER_CROSS, 4 + 3 * thickness, thickness)
    reported: list[JsonValue] = [
        [round(float(x), 1), round(float(y), 1), round(float(r), 1)] for x, y, r in circles[:MAX_REPORTED_CIRCLES]
    ]
    radii = circles[:, 2] if len(circles) else np.zeros(1)
    return u8(canvas), {
        "circleCount": len(circles),
        "medianRadiusPx": round(float(np.median(radii)), 2) if len(circles) else 0.0,
        "circles": reported,
    }
