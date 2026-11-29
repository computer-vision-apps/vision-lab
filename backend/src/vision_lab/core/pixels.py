"""Pixels, colour spaces, histograms and the pixel inspector."""

from __future__ import annotations

from typing import Literal

import cv2
import numpy as np

from vision_lab.core.cvtypes import u8
from vision_lab.core.types import COLOR_NDIM, GRAY_NDIM, Image, JsonValue
from vision_lab.errors import ErrorCode, LabError

# BT.601 luma in 15-bit fixed point. 9798 + 19235 + 3735 == 32768 == 2**15, so the weights are
# about 0.299, 0.587 and 0.114. These are the integers OpenCV 4.14 uses for BGR2GRAY on uint8
# (verified bit-exact on 120,000 random pixels, see docs/evidence). Older OpenCV releases used
# 14-bit constants 4899/9617/1868, which differ from these by one level on ~0.25% of pixels.
_R_W, _G_W, _B_W, _SHIFT = 9798, 19235, 3735, 15

Channel = Literal["b", "g", "r", "h", "s", "v"]


def as_bgr(img: Image) -> Image:
    """Return a 3-channel BGR view of `img` (grey images are replicated across channels)."""
    if img.ndim == GRAY_NDIM:
        return u8(cv2.cvtColor(img, cv2.COLOR_GRAY2BGR))
    return img


def to_gray(img: Image) -> Image:
    """Grayscale from BGR with integer arithmetic only (no OpenCV call)."""
    if img.ndim == GRAY_NDIM:
        return img.copy()
    blue = img[..., 0].astype(np.int32)
    green = img[..., 1].astype(np.int32)
    red = img[..., 2].astype(np.int32)
    luma = (red * _R_W + green * _G_W + blue * _B_W + (1 << (_SHIFT - 1))) >> _SHIFT
    return luma.astype(np.uint8)


def to_gray_opencv(img: Image) -> Image:
    return u8(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY))


def channel_plane(img: Image, channel: Channel) -> Image:
    """One colour plane as a grey picture. h/s/v use OpenCV's 8-bit HSV (H is 0..179)."""
    if channel in {"b", "g", "r"}:
        return np.ascontiguousarray(img[..., "bgr".index(channel)])
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    return np.ascontiguousarray(hsv[..., "hsv".index(channel)])


def image_info(img: Image) -> dict[str, JsonValue]:
    channels = 1 if img.ndim == GRAY_NDIM else int(img.shape[2])
    return {
        "width": int(img.shape[1]),
        "height": int(img.shape[0]),
        "channels": channels,
        "dtype": str(img.dtype),
        "shape": [int(n) for n in img.shape],
        "bytes": int(img.nbytes),
    }


def histogram_counts(img: Image) -> dict[str, list[int]]:
    """256-bin counts per channel plus gray. Colour channels are named in BGR storage order."""
    result: dict[str, list[int]] = {}
    if img.ndim == COLOR_NDIM:
        for index, name in enumerate(("blue", "green", "red")):
            result[name] = np.bincount(img[..., index].ravel(), minlength=256).tolist()
    result["gray"] = np.bincount(to_gray(img).ravel(), minlength=256).tolist()
    return result


def _neighbourhood(window: Image, cx: int, cy: int) -> list[JsonValue]:
    """3x3 gray values around (cx, cy) in `window`; None where the picture ends."""
    rows: list[JsonValue] = []
    for dy in (-1, 0, 1):
        row: list[JsonValue] = []
        for dx in (-1, 0, 1):
            inside = 0 <= cy + dy < window.shape[0] and 0 <= cx + dx < window.shape[1]
            row.append(int(window[cy + dy, cx + dx]) if inside else None)
        rows.append(row)
    return rows


def pixel_info(img: Image, x: int, y: int) -> dict[str, JsonValue]:
    """Everything the inspector shows for one pixel, including its 3x3 gray neighbourhood."""
    height, width = img.shape[:2]
    if not (0 <= x < width and 0 <= y < height):
        raise LabError(ErrorCode.INVALID_PARAMETER, name="x/y", reason="range")
    top, left = max(y - 1, 0), max(x - 1, 0)
    window = to_gray(np.asarray(img[top : min(y + 2, height), left : min(x + 2, width)]))  # only the 3x3 patch
    cx, cy = x - left, y - top  # the pixel's position inside the window
    info: dict[str, JsonValue] = {
        "x": x, "y": y, "gray": int(window[cy, cx]), "neighbourhood": _neighbourhood(window, cx, cy),
    }  # fmt: skip
    if img.ndim == COLOR_NDIM:
        blue, green, red = (int(v) for v in img[y, x])
        hue, sat, val = (int(v) for v in cv2.cvtColor(img[y : y + 1, x : x + 1], cv2.COLOR_BGR2HSV)[0, 0])
        info.update({"bgr": [blue, green, red], "rgb": [red, green, blue], "hsv": [hue, sat, val]})
    return info
