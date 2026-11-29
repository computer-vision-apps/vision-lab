"""M1: a 3x3 convolution written with NumPy must agree with OpenCV under an explicit border rule."""

from __future__ import annotations

import numpy as np
import pytest

from vision_lab.core import convolution as conv
from vision_lab.core.diff import difference_stats
from vision_lab.core.types import Image

PATCH = np.array([[10, 20, 30], [40, 50, 60], [70, 80, 90]], dtype=np.uint8)


# Scenario [ALG-01] (docs/test-scenarios.md)
def test_identity_kernel_returns_the_picture(noise_image: Image) -> None:
    out = conv.to_uint8(conv.correlate3x3(noise_image, conv.KERNELS["identity"], "reflect101"))
    assert np.array_equal(out, noise_image)


# Scenario [ALG-01] (docs/test-scenarios.md)
def test_hand_computed_centre_pixel_of_sharpen() -> None:
    # centre: 5*50 - (20 + 40 + 60 + 80) = 50. Interior pixels do not depend on the border rule.
    for border in conv.BORDER_MODES:
        out = conv.correlate3x3(PATCH, conv.KERNELS["sharpen"], border)  # type: ignore[arg-type]
        assert out[1, 1] == 50.0


# Scenario [ALG-01] (docs/test-scenarios.md)
@pytest.mark.parametrize(
    ("border", "expected"),
    [("zero", 13), ("replicate", 23), ("reflect", 23), ("reflect101", 37)],
)
def test_corner_pixel_depends_on_the_border_rule(border: str, expected: int) -> None:
    """The (0, 0) pixel of a 3x3 box blur, worked out by hand for each rule.

    zero:       (0+0+0 + 0+10+20 + 0+40+50) / 9 = 120/9 = 13.3
    replicate:  rows/cols outside copy the edge: (10+10+20 + 10+10+20 + 40+40+50) / 9 = 210/9 = 23.3
    reflect101: index -1 mirrors to 1 without repeating the edge: 330/9 = 36.7
    """
    out = conv.to_uint8(conv.correlate3x3(PATCH, conv.KERNELS["box"], border))  # type: ignore[arg-type]
    assert out[0, 0] == expected


# Scenario [ALG-01] (docs/test-scenarios.md)
@pytest.mark.parametrize("border", conv.BORDER_MODES)
@pytest.mark.parametrize("name", list(conv.KERNELS))
def test_matches_opencv_filter2d_exactly(noise_image: Image, name: str, border: str) -> None:
    mine = conv.to_uint8(conv.correlate3x3(noise_image, conv.KERNELS[name], border))  # type: ignore[arg-type]
    reference = conv.opencv_correlate(noise_image, conv.KERNELS[name], border)  # type: ignore[arg-type]
    assert difference_stats(mine, reference)["maxAbsDiff"] == 0


# Scenario [ALG-01] (docs/test-scenarios.md)
def test_grayscale_input_and_bias_match_opencv(noise_image: Image) -> None:
    gray = noise_image[..., 0].copy()
    kernel = conv.KERNELS["emboss"]
    mine = conv.to_uint8(conv.correlate3x3(gray, kernel, "reflect101"), bias=128)
    assert mine.shape == gray.shape
    assert np.array_equal(mine, conv.opencv_correlate(gray, kernel, "reflect101", bias=128))


# Scenario [ALG-02] (docs/test-scenarios.md)
def test_filter2d_is_correlation_not_convolution(noise_image: Image) -> None:
    """With an asymmetric kernel, correlation and convolution differ; OpenCV does correlation."""
    kernel = conv.KERNELS["sobel_x"]
    corr = conv.to_uint8(conv.correlate3x3(noise_image, kernel, "reflect101"), 128)
    flipped = conv.to_uint8(conv.convolve3x3(noise_image, kernel, "reflect101"), 128)
    assert not np.array_equal(corr, flipped)
    assert np.array_equal(corr, conv.opencv_correlate(noise_image, kernel, "reflect101", 128))
    assert np.array_equal(flipped, conv.opencv_correlate(noise_image, kernel[::-1, ::-1], "reflect101", 128))


# Scenario [ALG-02] (docs/test-scenarios.md)
def test_symmetric_kernels_make_the_two_operations_identical(noise_image: Image) -> None:
    kernel = conv.KERNELS["gaussian"]
    assert np.array_equal(conv.correlate3x3(noise_image, kernel, "zero"), conv.convolve3x3(noise_image, kernel, "zero"))


# Scenario [ALG-02] (docs/test-scenarios.md)
def test_mismatched_border_is_a_visible_disagreement(noise_image: Image) -> None:
    """The failure the border rule exists to prevent: right kernel, wrong border, large edge error."""
    mine = conv.to_uint8(conv.correlate3x3(noise_image, conv.KERNELS["sharpen"], "zero"))
    reference = conv.opencv_correlate(noise_image, conv.KERNELS["sharpen"], "reflect101")
    stats = difference_stats(mine, reference)
    assert stats["maxAbsDiff"] > 100
    interior = (slice(1, -1), slice(1, -1))
    assert np.array_equal(mine[interior], reference[interior])


# Scenario [ALG-01] (docs/test-scenarios.md)
def test_rounding_is_half_to_even_and_saturating() -> None:
    values = np.array([[0.5, 1.5, 2.5, -3.0, 300.0]])
    assert conv.to_uint8(values).tolist() == [[0, 2, 2, 0, 255]]


# Scenario [ALG-01] (docs/test-scenarios.md)
@pytest.mark.parametrize("bad", [np.ones((2, 2)), np.full((3, 3), np.nan), np.full((3, 3), np.inf)])
def test_bad_kernels_are_rejected(noise_image: Image, bad: np.ndarray) -> None:
    with pytest.raises(ValueError, match="3x3"):
        conv.correlate3x3(noise_image, bad, "zero")
