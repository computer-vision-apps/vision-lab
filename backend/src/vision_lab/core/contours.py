"""Contours, bounding boxes and simple shape measurements."""

from __future__ import annotations

from typing import Any

import cv2

from vision_lab.core.cvtypes import u8
from vision_lab.core.pixels import as_bgr, to_gray
from vision_lab.core.types import Image, JsonValue

MAX_REPORTED_SHAPES = 100
_OUTLINE = (60, 180, 60)
_BOX = (0, 140, 255)


def _binarize(gray: Image, threshold: int, *, invert: bool) -> Image:
    flag = cv2.THRESH_BINARY_INV if invert else cv2.THRESH_BINARY
    if threshold == 0:  # 0 means "let Otsu choose"
        flag |= cv2.THRESH_OTSU
    _, binary = cv2.threshold(gray, threshold, 255, flag)
    return u8(binary)


def _describe(contour: Any, index: int) -> dict[str, JsonValue]:
    moments = cv2.moments(contour)
    x, y, w, h = cv2.boundingRect(contour)
    centroid: list[JsonValue] = (
        [round(moments["m10"] / moments["m00"], 2), round(moments["m01"] / moments["m00"], 2)]
        if moments["m00"] > 0
        else [float(x), float(y)]
    )
    return {
        "index": index,
        "area": round(float(cv2.contourArea(contour)), 2),
        "perimeter": round(float(cv2.arcLength(contour, True)), 2),
        "bbox": [int(x), int(y), int(w), int(h)],
        "centroid": centroid,
    }


def analyze_shapes(
    img: Image, threshold: int, min_area: int, *, invert: bool
) -> tuple[Image, dict[str, JsonValue]]:
    """Find outer contours of the bright regions and draw them. Returns (picture, measurements)."""
    binary = _binarize(to_gray(img), threshold, invert=invert)
    found = cv2.findContours(binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    contours = [c for c in found[-2] if cv2.contourArea(c) >= min_area]  # [-2]: same index in OpenCV 3, 4 and 5
    contours.sort(key=cv2.contourArea, reverse=True)
    canvas = as_bgr(img).copy()
    shapes: list[JsonValue] = []
    for index, contour in enumerate(contours[:MAX_REPORTED_SHAPES]):
        x, y, w, h = cv2.boundingRect(contour)
        cv2.drawContours(canvas, [contour], -1, _OUTLINE, 1)
        cv2.rectangle(canvas, (x, y), (x + w, y + h), _BOX, 1)
        cv2.putText(canvas, str(index), (x, max(y - 2, 8)), cv2.FONT_HERSHEY_SIMPLEX, 0.35, _BOX, 1)
        shapes.append(_describe(contour, index))
    return canvas, {"shapeCount": len(contours), "reported": len(shapes), "shapes": shapes}
