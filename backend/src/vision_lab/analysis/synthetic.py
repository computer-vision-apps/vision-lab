"""Deterministic synthetic scenes. Everything here is original, generated, and seed-controlled.

Noise comes from ``numpy.random.RandomState``: NumPy freezes that legacy stream across releases,
whereas the newer ``Generator`` streams may change, which would silently alter committed fixtures.
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from vision_lab.core.cvtypes import u8
from vision_lab.core.types import Image

FloatPoint = tuple[float, float]
LINE_LEVEL_SPLIT = 140  # between the 70 background and the 210 lines


def add_noise(gray: Image, sigma: float, seed: int) -> Image:
    """Add zero-mean Gaussian noise (in grey levels) and clip back to uint8."""
    if sigma <= 0:
        return gray.copy()
    noise = np.random.RandomState(seed).normal(0.0, sigma, gray.shape)
    return np.clip(np.rint(gray.astype(np.float64) + noise), 0, 255).astype(np.uint8)


def _to_bgr(gray: Image) -> Image:
    return u8(cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR))


def shapes_scene() -> Image:
    """Dark shapes (grey levels ~80-125) on a light gradient background (~205-240), plus three tiny specks.

    The background stays brighter than every shape on purpose: a gradient that overlaps the shapes'
    brightness makes a single global threshold pick out the background instead (that failure is
    demonstrated with the dedicated uneven-light sample).
    """
    height, width = 240, 320
    ramp = np.linspace(240, 205, height).astype(np.uint8)
    img = np.repeat(ramp[:, None, None], width, axis=1).repeat(3, axis=2)
    img[..., 0] = np.clip(img[..., 0].astype(np.int16) - 12, 0, 255).astype(np.uint8)
    cv2.circle(img, (80, 85), 42, (40, 40, 220), -1)
    cv2.rectangle(img, (160, 45), (285, 125), (200, 80, 30), -1)
    cv2.fillPoly(img, [np.array([[60, 215], [150, 215], [105, 150]], dtype=np.int32)], (50, 170, 60))
    for center in ((220, 175), (250, 200), (290, 160)):
        cv2.circle(img, center, 2, (20, 20, 20), -1)
    return img


def edge_ground_truth(mask: Image) -> Image:
    """One-pixel inner boundary of a binary mask: the edges a perfect detector would report."""
    return u8(cv2.subtract(mask, cv2.erode(mask, np.ones((3, 3), np.uint8))))


def lines_scene(noise_sigma: float, seed: int) -> tuple[Image, Image]:
    """Bright lines and a box on a dark field, plus noise. Returns (picture, filled line mask)."""
    clean = np.full((240, 320), 70, np.uint8)
    cv2.line(clean, (20, 60), (300, 60), 210, 3)
    cv2.line(clean, (100, 20), (100, 220), 210, 3)
    cv2.line(clean, (150, 200), (300, 80), 210, 3)
    cv2.rectangle(clean, (200, 130), (280, 190), 210, 2)
    mask = np.where(clean > LINE_LEVEL_SPLIT, 255, 0).astype(np.uint8)
    return _to_bgr(add_noise(clean, noise_sigma, seed)), mask


# Four 'letters' made of filled rectangles, as (top-left, bottom-right) offsets: block, L, plus, T.
_GLYPHS: tuple[tuple[tuple[tuple[int, int], tuple[int, int]], ...], ...] = (
    (((0, 0), (10, 22)),),
    (((0, 0), (4, 22)), ((0, 18), (12, 22))),
    (((4, 0), (8, 22)), ((-1, 9), (13, 13))),
    (((0, 0), (12, 4)), ((4, 0), (8, 22))),
)


def _glyph_mask(shape: tuple[int, int]) -> Image:
    mask = np.zeros(shape, np.uint8)
    for row in range(6):
        for col in range(14):
            x0, y0 = 18 + col * 21, 20 + row * 35
            for (ax, ay), (bx, by) in _GLYPHS[(row * 14 + col) % len(_GLYPHS)]:
                cv2.rectangle(mask, (x0 + ax, y0 + ay), (x0 + bx, y0 + by), 255, -1)
    return mask


def uneven_light_scene(seed: int = 3) -> tuple[Image, Image]:
    """Dark 'ink' glyphs on paper lit from the left. Returns (picture, ink mask).

    Paper brightness falls from 230 to 80 across the width and ink is always 40% as bright as the
    paper beside it, so ink on the bright side is brighter than paper on the dark side: no single
    global threshold can separate them, but a per-pixel (adaptive) one can.
    """
    height, width = 240, 320
    mask = _glyph_mask((height, width))
    paper = np.tile(230.0 - 150.0 * np.linspace(0.0, 1.0, width), (height, 1))
    clean = np.where(mask > 0, paper * 0.4, paper)
    noisy = add_noise(np.rint(clean).astype(np.uint8), 3.0, seed)
    return _to_bgr(noisy), mask


def even_light_scene(seed: int = 3) -> tuple[Image, Image]:
    """The `uneven_light_scene` glyphs under constant light: the control where a global threshold works."""
    mask = _glyph_mask((240, 320))
    clean = np.where(mask > 0, 70, 190).astype(np.uint8)
    return _to_bgr(add_noise(clean, 3.0, seed)), mask


@dataclass(frozen=True)
class CardScene:
    picture: Image
    flat_card: Image
    corners_norm: list[FloatPoint]


def _flat_card() -> Image:
    card = np.zeros((240, 320, 3), np.uint8)
    for row in range(6):
        for col in range(8):
            color = (160, 60, 30) if (row + col) % 2 == 0 else (235, 230, 230)
            cv2.rectangle(card, (col * 40, row * 40), (col * 40 + 39, row * 40 + 39), color, -1)
    cv2.rectangle(card, (0, 0), (319, 239), (30, 30, 200), 6)
    cv2.fillPoly(card, [np.array([[10, 10], [70, 10], [10, 70]], dtype=np.int32)], (0, 140, 255))
    return card


def card_scene() -> CardScene:
    """A checkerboard card photographed from an angle; the true corners are known."""
    flat = _flat_card()
    corners = np.array([[70, 50], [340, 80], [360, 260], [50, 230]], dtype=np.float32)
    flat_corners = np.array([[0, 0], [319, 0], [319, 239], [0, 239]], dtype=np.float32)
    matrix = cv2.getPerspectiveTransform(flat_corners, corners)
    backdrop = np.full((300, 400, 3), 150, np.uint8)
    backdrop[:, :, 1] = np.linspace(140, 175, 400).astype(np.uint8)[None, :]
    warped = cv2.warpPerspective(
        flat, matrix, (400, 300), dst=backdrop, flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_TRANSPARENT
    )
    norm = [(float(x) / 400.0, float(y) / 300.0) for x, y in corners]
    return CardScene(u8(warped), flat, norm)


def tiny_pattern() -> Image:
    """16x16: four colour bars above a 2-pixel checkerboard. Ideal for seeing interpolation."""
    img = np.zeros((16, 16, 3), np.uint8)
    for index, color in enumerate(((0, 0, 255), (0, 255, 0), (255, 0, 0), (255, 255, 255))):
        img[0:8, index * 4 : index * 4 + 4] = color
    for y in range(8, 16):
        for x in range(16):
            img[y, x] = 255 if ((y // 2) + (x // 2)) % 2 == 0 else 0
    return img


def gradient_ramp() -> Image:
    """256x64 ramp where the pixel value equals its x coordinate."""
    return _to_bgr(np.tile(np.arange(256, dtype=np.uint8), (64, 1)))


@dataclass(frozen=True)
class BlobClip:
    frames: list[Image]
    centers: list[tuple[int, int]]
    fps: float
    still_range: tuple[int, int]


STILL_START, STILL_END = 50, 90


def _progress(index: int) -> int:
    """How far along its path the disc is: it stops at STILL_START and resumes at STILL_END."""
    if index < STILL_START:
        return index
    if index < STILL_END:
        return STILL_START
    return index - (STILL_END - STILL_START)


def _blob_path(index: int) -> tuple[int, int]:
    progress = _progress(index)
    cx = 80 + 55 * np.sin(2 * np.pi * progress / 80)
    cy = 60 + 30 * np.sin(2 * np.pi * progress / 53)
    return round(float(cx)), round(float(cy))


def blob_clip(frame_count: int = 120, seed: int = 5, noise_sigma: float = 2.5) -> BlobClip:
    """A bright disc crossing a noisy, slowly brightening dark scene; it stands still mid-clip."""
    frames: list[Image] = []
    centers: list[tuple[int, int]] = []
    for index in range(frame_count):
        base = np.full((120, 160), 40 + 8 * index // max(frame_count, 1), np.uint8)
        center = _blob_path(index)
        cv2.circle(base, center, 10, 200, -1)
        frames.append(_to_bgr(add_noise(base, noise_sigma, seed + index)))
        centers.append(center)
    return BlobClip(frames, centers, 30.0, (STILL_START, STILL_END))
