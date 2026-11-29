"""M1: pixels, colour spaces, histograms, the inspector and NumPy resizing."""

from __future__ import annotations

import cv2
import numpy as np
import pytest

from vision_lab.analysis import synthetic
from vision_lab.core import pixels, resize
from vision_lab.core.diff import difference_stats
from vision_lab.core.types import Image
from vision_lab.errors import ErrorCode, LabError


# Scenario [ALG-03] (docs/test-scenarios.md)
def test_numpy_grayscale_is_bit_exact_with_opencv() -> None:
    big = np.random.RandomState(1).randint(0, 256, size=(300, 400, 3)).astype(np.uint8)
    assert np.array_equal(pixels.to_gray(big), pixels.to_gray_opencv(big))


# Scenario [ALG-03] (docs/test-scenarios.md)
def test_gray_of_known_colours() -> None:
    bgr = np.array([[[0, 0, 255], [0, 255, 0], [255, 0, 0], [255, 255, 255], [0, 0, 0]]], dtype=np.uint8)
    assert pixels.to_gray(bgr).tolist() == [[76, 150, 29, 255, 0]]  # red, green, blue, white, black
    gray = pixels.to_gray(bgr)
    assert pixels.to_gray(gray).tolist() == gray.tolist()


# Scenario [ALG-03] (docs/test-scenarios.md)
def test_channel_planes_follow_bgr_storage_order() -> None:
    img = np.zeros((2, 2, 3), np.uint8)
    img[..., 0], img[..., 1], img[..., 2] = 10, 20, 30
    assert [int(pixels.channel_plane(img, c)[0, 0]) for c in ("b", "g", "r")] == [10, 20, 30]  # type: ignore[arg-type]
    pure_red = np.zeros((1, 1, 3), np.uint8)
    pure_red[0, 0] = (0, 0, 255)
    assert [int(pixels.channel_plane(pure_red, c)[0, 0]) for c in ("h", "s", "v")] == [0, 255, 255]  # type: ignore[arg-type]
    pure_green = np.zeros((1, 1, 3), np.uint8)
    pure_green[0, 0] = (0, 255, 0)
    assert int(pixels.channel_plane(pure_green, "h")[0, 0]) == 60  # OpenCV hue is 0..179, so 120 degrees -> 60


def test_image_info_and_histogram_counts(noise_image: Image) -> None:
    info = pixels.image_info(noise_image)
    assert (info["width"], info["height"], info["channels"], info["dtype"]) == (53, 37, 3, "uint8")
    hist = pixels.histogram_counts(noise_image)
    assert set(hist) == {"blue", "green", "red", "gray"}
    assert all(sum(counts) == 53 * 37 and len(counts) == 256 for counts in hist.values())
    gray_only = pixels.histogram_counts(pixels.to_gray(noise_image))
    assert set(gray_only) == {"gray"}
    assert pixels.image_info(pixels.to_gray(noise_image))["channels"] == 1


def test_pixel_info_reports_every_colour_space_and_neighbourhood() -> None:
    img = np.zeros((3, 3, 3), np.uint8)
    img[1, 1] = (10, 20, 30)
    info = pixels.pixel_info(img, 1, 1)
    # gray = (30*9798 + 20*19235 + 10*3735 + 16384) >> 15 = 22 (0.299*30 + 0.587*20 + 0.114*10 = 21.85)
    assert info["bgr"] == [10, 20, 30]
    assert info["rgb"] == [30, 20, 10]
    assert info["gray"] == 22
    assert info["neighbourhood"] == [[0, 0, 0], [0, 22, 0], [0, 0, 0]]
    corner = pixels.pixel_info(img, 0, 0)
    assert corner["neighbourhood"] == [[None, None, None], [None, 0, 0], [None, 0, 22]]
    assert "bgr" not in pixels.pixel_info(pixels.to_gray(img), 1, 1)


# Scenario [PIX-05] (docs/test-scenarios.md)
@pytest.mark.parametrize(("x", "y"), [(-1, 0), (0, -1), (3, 0), (0, 3)])
def test_pixel_info_rejects_out_of_range(x: int, y: int) -> None:
    with pytest.raises(LabError) as caught:
        pixels.pixel_info(np.zeros((3, 3, 3), np.uint8), x, y)
    assert caught.value.code is ErrorCode.INVALID_PARAMETER


def test_as_bgr_replicates_grey() -> None:
    gray = np.arange(4, dtype=np.uint8).reshape(2, 2)
    assert pixels.as_bgr(gray).shape == (2, 2, 3)
    color = np.zeros((2, 2, 3), np.uint8)
    assert pixels.as_bgr(color) is color


# Scenario [ALG-03] (docs/test-scenarios.md)
def test_nearest_upscale_repeats_pixels_exactly() -> None:
    img = np.array([[1, 2], [3, 4]], dtype=np.uint8)
    assert resize.resize_nearest(img, 4, 4).tolist() == [[1, 1, 2, 2], [1, 1, 2, 2], [3, 3, 4, 4], [3, 3, 4, 4]]


# Scenario [ALG-03] (docs/test-scenarios.md)
@pytest.mark.parametrize("size", [(106, 74), (20, 11), (53, 37), (160, 100), (7, 5), (1, 1)])
def test_nearest_is_bit_exact_with_opencv(noise_image: Image, size: tuple[int, int]) -> None:
    mine = resize.resize_nearest(noise_image, *size)
    assert np.array_equal(mine, resize.resize_opencv(noise_image, *size, nearest=True))


# Scenario [ALG-03] (docs/test-scenarios.md)
@pytest.mark.parametrize("size", [(106, 74), (20, 11), (53, 37), (160, 100), (7, 5), (1, 1)])
def test_bilinear_agrees_with_opencv_within_one_level(noise_image: Image, size: tuple[int, int]) -> None:
    """OpenCV uses 11-bit fixed-point weights on uint8, so exact equality is not expected."""
    mine = resize.resize_bilinear(noise_image, *size)
    assert difference_stats(mine, resize.resize_opencv(noise_image, *size, nearest=False))["maxAbsDiff"] <= 1


# Scenario [ALG-03] (docs/test-scenarios.md)
def test_bilinear_of_a_ramp_is_linear_and_grayscale_works() -> None:
    ramp = np.array([[0, 100]], dtype=np.uint8)
    assert resize.resize_bilinear(ramp, 4, 1).tolist() == [[0, 25, 75, 100]]
    assert resize.resize_bilinear(ramp, 2, 1).tolist() == ramp.tolist()


# Scenario [ALG-03] (docs/test-scenarios.md)
def test_resizing_tiny_pattern_shows_why_interpolation_matters() -> None:
    tiny = synthetic.tiny_pattern()
    nearest = resize.resize_nearest(tiny, 128, 128)
    smooth = resize.resize_bilinear(tiny, 128, 128)
    assert len(np.unique(nearest.reshape(-1, 3), axis=0)) == 5  # red, green, blue, white, black: nothing new
    assert len(np.unique(smooth.reshape(-1, 3), axis=0)) > 50  # blending invents new colours
    assert cv2.__version__  # OpenCV is the reference; the comparison above is against its own results
