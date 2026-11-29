"""Global and adaptive thresholding."""

from __future__ import annotations

import cv2

from vision_lab.core.cvtypes import u8
from vision_lab.core.pixels import to_gray
from vision_lab.core.types import Image

GLOBAL_MODES: dict[str, int] = {
    "binary": cv2.THRESH_BINARY,
    "binary_inv": cv2.THRESH_BINARY_INV,
    "trunc": cv2.THRESH_TRUNC,
    "tozero": cv2.THRESH_TOZERO,
    "otsu": cv2.THRESH_BINARY | cv2.THRESH_OTSU,
    "triangle": cv2.THRESH_BINARY | cv2.THRESH_TRIANGLE,
}
ADAPTIVE_METHODS: dict[str, int] = {"mean": cv2.ADAPTIVE_THRESH_MEAN_C, "gaussian": cv2.ADAPTIVE_THRESH_GAUSSIAN_C}


def threshold_global(img: Image, mode: str, value: int) -> tuple[Image, float]:
    """One cut-off for the whole picture. Otsu/triangle choose the cut-off themselves; it is returned."""
    used, output = cv2.threshold(to_gray(img), value, 255, GLOBAL_MODES[mode])
    return u8(output), float(used)


def threshold_adaptive(img: Image, method: str, block_size: int, offset: float, *, invert: bool) -> Image:
    """A cut-off per pixel: the mean (or Gaussian-weighted mean) of its block, minus `offset`."""
    kind = cv2.THRESH_BINARY_INV if invert else cv2.THRESH_BINARY
    return u8(cv2.adaptiveThreshold(to_gray(img), 255, ADAPTIVE_METHODS[method], kind, block_size, offset))
