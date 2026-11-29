"""3x3 convolution implemented with NumPy slices, so the arithmetic is visible.

Two facts that surprise people and that this module makes explicit:

* ``cv2.filter2D`` computes *correlation* (the kernel is not flipped). True convolution flips the
  kernel in both axes first. For symmetric kernels the two are identical.
* The default OpenCV border is ``BORDER_REFLECT_101`` (gfedcb|abcdefgh|gfedcba), which NumPy calls
  ``reflect``. NumPy's ``symmetric`` is OpenCV's ``BORDER_REFLECT`` (it repeats the edge pixel).
"""

from __future__ import annotations

from typing import Literal, get_args

import cv2
import numpy as np
from numpy.typing import NDArray

from vision_lab.core.cvtypes import u8
from vision_lab.core.types import GRAY_NDIM, FloatImage, Image

BorderMode = Literal["zero", "replicate", "reflect", "reflect101"]
BORDER_MODES: tuple[str, ...] = get_args(BorderMode)

_NUMPY_PAD: dict[str, str] = {"zero": "constant", "replicate": "edge", "reflect": "symmetric", "reflect101": "reflect"}
_OPENCV_BORDER: dict[str, int] = {
    "zero": cv2.BORDER_CONSTANT,
    "replicate": cv2.BORDER_REPLICATE,
    "reflect": cv2.BORDER_REFLECT,
    "reflect101": cv2.BORDER_REFLECT_101,
}

KERNELS: dict[str, NDArray[np.float64]] = {
    "identity": np.array([[0, 0, 0], [0, 1, 0], [0, 0, 0]], dtype=np.float64),
    "box": np.full((3, 3), 1.0 / 9.0),
    "gaussian": np.array([[1, 2, 1], [2, 4, 2], [1, 2, 1]], dtype=np.float64) / 16.0,
    "sharpen": np.array([[0, -1, 0], [-1, 5, -1], [0, -1, 0]], dtype=np.float64),
    "sobel_x": np.array([[-1, 0, 1], [-2, 0, 2], [-1, 0, 1]], dtype=np.float64),
    "sobel_y": np.array([[-1, -2, -1], [0, 0, 0], [1, 2, 1]], dtype=np.float64),
    "laplacian": np.array([[0, 1, 0], [1, -4, 1], [0, 1, 0]], dtype=np.float64),
    "emboss": np.array([[-2, -1, 0], [-1, 1, 1], [0, 1, 2]], dtype=np.float64),
}


def correlate3x3(img: Image, kernel: NDArray[np.float64], border: BorderMode) -> FloatImage:
    """Correlate every channel of `img` with a 3x3 kernel; returns unrounded float64 values."""
    if kernel.shape != (3, 3) or not np.all(np.isfinite(kernel)):
        raise ValueError("kernel must be a finite 3x3 array")
    data = img.astype(np.float64)
    planes = data[..., None] if data.ndim == GRAY_NDIM else data
    height, width = planes.shape[:2]
    padded = np.pad(planes, ((1, 1), (1, 1), (0, 0)), mode=_NUMPY_PAD[border])  # type: ignore[call-overload]
    total = np.zeros_like(planes)
    for dy in range(3):
        for dx in range(3):
            total += kernel[dy, dx] * padded[dy : dy + height, dx : dx + width, :]
    return total[..., 0] if data.ndim == GRAY_NDIM else total


def convolve3x3(img: Image, kernel: NDArray[np.float64], border: BorderMode) -> FloatImage:
    """True convolution: flip the kernel in both axes, then correlate."""
    return correlate3x3(img, kernel[::-1, ::-1], border)


def to_uint8(values: FloatImage, bias: float = 0.0) -> Image:
    """Add a display bias, round half-to-even like OpenCV, and saturate to 0..255."""
    return np.clip(np.rint(values + bias), 0, 255).astype(np.uint8)


def opencv_correlate(img: Image, kernel: NDArray[np.float64], border: BorderMode, bias: float = 0.0) -> Image:
    """cv2.filter2D with the same kernel, border and bias: the reference the NumPy code is compared to."""
    return u8(cv2.filter2D(img, -1, kernel, delta=bias, borderType=_OPENCV_BORDER[border]))
