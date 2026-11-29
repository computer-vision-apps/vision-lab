"""Smoothing and edge filters (OpenCV) used by the operator catalog."""

from __future__ import annotations

import cv2
import numpy as np

from vision_lab.core.cvtypes import u8
from vision_lab.core.pixels import to_gray
from vision_lab.core.types import Image
from vision_lab.errors import ErrorCode, LabError


def box_blur(img: Image, ksize: int) -> Image:
    return u8(cv2.blur(img, (ksize, ksize)))


def gaussian_blur(img: Image, ksize: int, sigma: float) -> Image:
    """sigma == 0 lets OpenCV derive it from the kernel size."""
    return u8(cv2.GaussianBlur(img, (ksize, ksize), sigma))


def median_blur(img: Image, ksize: int) -> Image:
    return u8(cv2.medianBlur(img, ksize))


def sobel_magnitude(img: Image, ksize: int) -> tuple[Image, float]:
    """Gradient magnitude of the grayscale image, scaled so the strongest edge is 255.

    Returns the picture and the raw (unscaled) maximum magnitude, which is the number worth quoting.
    """
    gray = to_gray(img)
    grad_x = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=ksize)
    grad_y = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=ksize)
    magnitude = np.hypot(grad_x, grad_y)
    peak = float(magnitude.max())
    if peak <= 0.0:
        return np.zeros_like(gray), 0.0
    return np.clip(np.rint(magnitude * (255.0 / peak)), 0, 255).astype(np.uint8), peak


def canny_edges(img: Image, low: int, high: int, aperture: int, *, l2_gradient: bool, pre_blur: int) -> Image:
    """Canny on grayscale. `pre_blur` is a Gaussian kernel size; 1 means no smoothing first."""
    if low >= high:
        raise LabError(ErrorCode.INVALID_PARAMETER, name="high", reason="order")
    gray = to_gray(img)
    if pre_blur > 1:
        gray = u8(cv2.GaussianBlur(gray, (pre_blur, pre_blur), 0))
    return u8(cv2.Canny(gray, low, high, apertureSize=aperture, L2gradient=l2_gradient))
