"""Checks for exercise 1: convolve3x3."""

from __future__ import annotations

import cv2
import numpy as np
import pytest
from convolve import convolve3x3

pytestmark = pytest.mark.exercise

PATCH = np.array([[10, 20, 30], [40, 50, 60], [70, 80, 90]], dtype=np.uint8)


def reference(image: np.ndarray, kernel: np.ndarray) -> np.ndarray:
    """OpenCV computes correlation, so flipping the kernel first gives convolution."""
    flipped = np.ascontiguousarray(kernel[::-1, ::-1])
    return cv2.filter2D(image.astype(np.float64), cv2.CV_64F, flipped, borderType=cv2.BORDER_REFLECT_101)


def test_box_blur_at_the_corner_uses_reflect_padding() -> None:
    out = convolve3x3(PATCH, np.full((3, 3), 1 / 9))
    assert out[0, 0] == pytest.approx(330 / 9)
    assert out[1, 1] == pytest.approx(50.0)


def test_the_kernel_is_flipped() -> None:
    ramp = np.tile(np.arange(0, 80, 10, dtype=np.uint8), (5, 1))
    take_left = np.array([[0, 0, 0], [1, 0, 0], [0, 0, 0]], dtype=np.float64)
    out = convolve3x3(ramp, take_left)
    # convolution flips the kernel, so the weight on the left picks the neighbour on the right
    assert np.array_equal(out[:, 2:5], ramp[:, 3:6].astype(np.float64))


def test_agrees_with_opencv_on_random_pictures_and_kernels() -> None:
    rng = np.random.default_rng(0)
    for _ in range(5):
        image = rng.integers(0, 256, size=(int(rng.integers(3, 40)), int(rng.integers(3, 40))), dtype=np.uint8)
        kernel = rng.normal(size=(3, 3))
        assert np.allclose(convolve3x3(image, kernel), reference(image, kernel), atol=1e-9)


def test_shape_type_and_inputs_are_kept() -> None:
    image, kernel = PATCH.copy(), np.arange(9, dtype=np.float64).reshape(3, 3)
    out = convolve3x3(image, kernel)
    assert out.shape == image.shape
    assert out.dtype == np.float64
    assert np.array_equal(image, PATCH)
    assert np.array_equal(kernel, np.arange(9).reshape(3, 3))


def test_refuses_the_wrong_shapes() -> None:
    with pytest.raises(ValueError):
        convolve3x3(PATCH, np.ones((5, 5)))
    with pytest.raises(ValueError):
        convolve3x3(np.zeros((3, 3, 3), np.uint8), np.ones((3, 3)))
