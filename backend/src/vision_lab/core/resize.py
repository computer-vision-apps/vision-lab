"""Nearest-neighbour and bilinear resizing written with NumPy, plus the OpenCV counterparts.

Both NumPy versions follow OpenCV's pixel-centre convention so they can be compared numerically:
nearest uses floor(dst * 1/fx) (OpenCV's INTER_NEAREST quirk) and bilinear samples at
(dst + 0.5) * scale - 0.5. OpenCV's bilinear uses 11-bit fixed-point weights on uint8, so the two
agree to within one grey level rather than bit-for-bit; the tolerance is part of the comparison.
"""

from __future__ import annotations

import cv2
import numpy as np
from numpy.typing import NDArray

from vision_lab.core.cvtypes import u8
from vision_lab.core.types import Image

MAX_OUTPUT_SIDE = 4096
MAX_OUTPUT_PIXELS = 16_000_000


def resize_nearest(img: Image, out_w: int, out_h: int) -> Image:
    in_h, in_w = img.shape[:2]
    inv_fx = 1.0 / (out_w / in_w)
    inv_fy = 1.0 / (out_h / in_h)
    cols = np.minimum(np.floor(np.arange(out_w) * inv_fx).astype(np.intp), in_w - 1)
    rows = np.minimum(np.floor(np.arange(out_h) * inv_fy).astype(np.intp), in_h - 1)
    return np.ascontiguousarray(img[rows[:, None], cols[None, :]])


def _axis_weights(n_in: int, n_out: int) -> tuple[NDArray[np.intp], NDArray[np.intp], NDArray[np.float64]]:
    scale = 1.0 / (n_out / n_in)
    coords = (np.arange(n_out) + 0.5) * scale - 0.5
    base = np.floor(coords).astype(np.intp)
    frac = coords - base
    frac = np.where((base < 0) | (base >= n_in - 1), 0.0, frac)  # edges clamp, as in OpenCV
    low = np.clip(base, 0, n_in - 1)
    high = np.minimum(low + 1, n_in - 1).astype(np.intp)
    return low, high, frac.astype(np.float64)


def _expand(weights: NDArray[np.float64], ndim: int, axis: int) -> NDArray[np.float64]:
    shape = [1] * ndim
    shape[axis] = -1
    return weights.reshape(shape)


def resize_bilinear(img: Image, out_w: int, out_h: int) -> Image:
    in_h, in_w = img.shape[:2]
    y_low, y_high, y_frac = _axis_weights(in_h, out_h)
    x_low, x_high, x_frac = _axis_weights(in_w, out_w)
    wy = _expand(y_frac, img.ndim, 0)
    wx = _expand(x_frac, img.ndim, 1)
    data = img.astype(np.float64)
    vertical = data[y_low] * (1.0 - wy) + data[y_high] * wy
    blended = vertical[:, x_low] * (1.0 - wx) + vertical[:, x_high] * wx
    return np.clip(np.rint(blended), 0, 255).astype(np.uint8)


def resize_opencv(img: Image, out_w: int, out_h: int, *, nearest: bool) -> Image:
    flag = cv2.INTER_NEAREST if nearest else cv2.INTER_LINEAR
    return u8(cv2.resize(img, (out_w, out_h), interpolation=flag))
