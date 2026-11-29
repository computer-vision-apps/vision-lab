"""Perspective rectification from four user-chosen corners."""

from __future__ import annotations

import math

import cv2
import numpy as np

from vision_lab.core.cvtypes import f64, u8
from vision_lab.core.types import Image, JsonValue
from vision_lab.errors import ErrorCode, LabError

MAX_WARP_SIDE = 2048
MIN_AREA_FRACTION = 0.01
MIN_TURN = 1e-9  # a corner must turn clockwise by more than this
Corners = list[tuple[float, float]]  # top-left, top-right, bottom-right, bottom-left; each in 0..1


def _cross(o: tuple[float, float], a: tuple[float, float], b: tuple[float, float]) -> float:
    return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])


def _area(points: Corners) -> float:
    total = 0.0
    for i, (x1, y1) in enumerate(points):
        x2, y2 = points[(i + 1) % len(points)]
        total += x1 * y2 - x2 * y1
    return abs(total) / 2.0


def validate_corners(corners: Corners, width: int, height: int) -> Corners:
    """Corners must be convex, clockwise from top-left (image y points down) and not tiny."""
    pixels = [(x * width, y * height) for x, y in corners]
    signs = [_cross(pixels[i], pixels[(i + 1) % 4], pixels[(i + 2) % 4]) for i in range(4)]
    if not all(s > MIN_TURN for s in signs):
        raise LabError(ErrorCode.INVALID_PARAMETER, name="corners", reason="order")
    if _area(pixels) < MIN_AREA_FRACTION * width * height:
        raise LabError(ErrorCode.INVALID_PARAMETER, name="corners", reason="degenerate")
    return pixels


def _output_size(pixels: Corners, aspect: float) -> tuple[int, int]:
    """Size of the rectified picture.

    Automatic mode (aspect == 0) uses the longest image-space edge in each direction. That is NOT the
    true aspect ratio: a foreshortened edge looks shorter than it is, and the true ratio cannot be
    recovered from four points alone (it needs camera intrinsics or a known ratio). Pass `aspect`
    (width / height of the real object) to correct it.
    """
    top_left, top_right, bottom_right, bottom_left = pixels
    out_w = max(math.dist(top_left, top_right), math.dist(bottom_left, bottom_right))
    out_h = max(math.dist(top_left, bottom_left), math.dist(top_right, bottom_right))
    if aspect > 0:
        out_h = out_w / aspect
    shrink = min(1.0, MAX_WARP_SIDE / max(out_w, out_h))
    return max(2, round(out_w * shrink)), max(2, round(out_h * shrink))


def perspective_warp(img: Image, corners: Corners, aspect: float = 0.0) -> tuple[Image, dict[str, JsonValue]]:
    """Map the quadrilateral onto an upright rectangle (a bird's-eye view of the card or page)."""
    height, width = img.shape[:2]
    pixels = validate_corners(corners, width, height)
    out_w, out_h = _output_size(pixels, aspect)
    source = np.array(pixels, dtype=np.float32)
    target = np.array([[0, 0], [out_w - 1, 0], [out_w - 1, out_h - 1], [0, out_h - 1]], dtype=np.float32)
    matrix = f64(cv2.getPerspectiveTransform(source, target))
    warped = u8(cv2.warpPerspective(img, matrix, (out_w, out_h), flags=cv2.INTER_LINEAR))
    measurements: dict[str, JsonValue] = {
        "outputSize": [out_w, out_h],
        "homography": [[round(float(v), 6) for v in row] for row in matrix],
        "sourcePixels": [[round(x, 2), round(y, 2)] for x, y in pixels],
    }
    return warped, measurements
