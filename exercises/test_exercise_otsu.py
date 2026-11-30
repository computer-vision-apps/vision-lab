"""Checks for exercise 5: otsu_threshold."""

from __future__ import annotations

import time
from pathlib import Path

import cv2
import numpy as np
import pytest
from otsu import otsu_threshold

pytestmark = pytest.mark.exercise

SAMPLES = Path(__file__).resolve().parent.parent / "samples"


def opencv_otsu(gray: np.ndarray) -> int:
    value, _ = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)
    return int(value)


def test_the_worked_example() -> None:
    gray = np.array([[60, 180] * 50] * 10, dtype=np.uint8)
    assert otsu_threshold(gray) == 60


def test_a_noisy_two_level_picture() -> None:
    rng = np.random.default_rng(1)
    dark, bright = rng.normal(60, 12, size=5000), rng.normal(180, 15, size=3000)
    gray = np.clip(np.concatenate([dark, bright]), 0, 255).astype(np.uint8).reshape(80, 100)
    found = otsu_threshold(gray)
    assert isinstance(found, int)
    assert abs(found - opencv_otsu(gray)) <= 1


@pytest.mark.parametrize("name", ["letter-uneven-light.jpg", "coins.jpg", "motorway-dusk.jpg", "uneven-light.png"])
def test_real_and_synthetic_samples(name: str) -> None:
    gray = cv2.imread(str(SAMPLES / name), cv2.IMREAD_GRAYSCALE)
    assert abs(otsu_threshold(gray) - opencv_otsu(gray)) <= 1


def test_a_flat_picture_and_a_large_one() -> None:
    assert 0 <= otsu_threshold(np.full((10, 10), 128, np.uint8)) <= 255
    big = np.random.default_rng(2).integers(0, 256, size=(3000, 4000), dtype=np.uint8)
    started = time.perf_counter()
    otsu_threshold(big)
    assert time.perf_counter() - started < 2.0, "use the histogram, not a loop over pixels"
