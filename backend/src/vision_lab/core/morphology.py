"""Erosion, dilation and their compositions."""

from __future__ import annotations

import cv2

from vision_lab.core.cvtypes import u8
from vision_lab.core.pixels import to_gray
from vision_lab.core.types import Image

OPERATIONS: dict[str, int] = {
    "erode": cv2.MORPH_ERODE,
    "dilate": cv2.MORPH_DILATE,
    "open": cv2.MORPH_OPEN,
    "close": cv2.MORPH_CLOSE,
    "gradient": cv2.MORPH_GRADIENT,
}
SHAPES: dict[str, int] = {"rect": cv2.MORPH_RECT, "ellipse": cv2.MORPH_ELLIPSE, "cross": cv2.MORPH_CROSS}


def morphology(img: Image, operation: str, shape: str, ksize: int, *, iterations: int, binarize: bool) -> Image:
    """Apply a morphological operation. With `binarize`, Otsu first turns the picture into black and white."""
    gray = to_gray(img)
    if binarize:
        gray = u8(cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)[1])
    element = cv2.getStructuringElement(SHAPES[shape], (ksize, ksize))
    return u8(cv2.morphologyEx(gray, OPERATIONS[operation], element, iterations=iterations))
