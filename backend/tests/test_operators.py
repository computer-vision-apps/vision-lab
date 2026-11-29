"""M1: the operator catalog is complete, validated, deterministic and bounded."""

from __future__ import annotations

import json

import cv2
import numpy as np
import pytest

from vision_lab.core.operators import get_operator, registry
from vision_lab.core.types import Image
from vision_lab.errors import ErrorCode, LabError
from vision_lab.io.images import decode_image

from .conftest import SAMPLES_DIR

EXPECTED_IMAGE_OPERATORS = {
    "identity", "grayscale", "channel", "resize", "crop", "convolve", "box_blur", "gaussian_blur",
    "median_blur", "sobel", "canny", "threshold_global", "threshold_adaptive", "morphology",
    "contours", "perspective",
}  # fmt: skip
IMAGE_SAMPLES = ["shapes", "lines-noise", "uneven-light", "card-perspective", "tiny-pattern", "gradient-ramp"]


def _sample(name: str, limits) -> Image:
    return decode_image((SAMPLES_DIR / f"{name}.png").read_bytes(), limits)


# Scenario [ALG-08] (docs/test-scenarios.md)
def test_registry_contains_every_documented_image_operator() -> None:
    image_ids = {op_id for op_id, spec in registry().items() if spec.kind == "image"}
    assert image_ids >= EXPECTED_IMAGE_OPERATORS


# Scenario [SET-05] (docs/test-scenarios.md)
@pytest.mark.parametrize("operator_id", sorted(EXPECTED_IMAGE_OPERATORS))
def test_defaults_are_valid_and_cover_every_declared_parameter(operator_id: str) -> None:
    spec = get_operator(operator_id)
    defaults = {p.name: p.default for p in spec.params}
    assert spec.validate({}) == defaults
    assert len({p.name for p in spec.params}) == len(spec.params)
    for param in spec.params:
        assert param.kind != "enum" or param.default in param.choices
        if param.minimum is not None and param.maximum is not None:
            assert param.minimum <= float(param.default) <= param.maximum  # type: ignore[arg-type]


# Scenario [ALG-08] (docs/test-scenarios.md)
@pytest.mark.parametrize("sample", IMAGE_SAMPLES)
@pytest.mark.parametrize("operator_id", sorted(EXPECTED_IMAGE_OPERATORS))
def test_every_operator_runs_on_every_sample_deterministically(operator_id: str, sample: str, limits) -> None:
    img = _sample(sample, limits)
    spec = get_operator(operator_id)
    assert spec.run is not None
    params = spec.validate({})
    first = spec.run(img, params)
    second = spec.run(img, params)
    assert first.output.dtype == np.uint8
    assert first.output.ndim in (2, 3)
    assert first.output.size > 0
    assert np.array_equal(first.output, second.output)
    assert json.dumps(first.measurements, sort_keys=True) == json.dumps(second.measurements, sort_keys=True)
    json.dumps(first.measurements)  # measurements must be JSON-serialisable


# Scenario [ALG-08] (docs/test-scenarios.md)
def test_operators_do_not_modify_their_input(limits) -> None:
    img = _sample("shapes", limits)
    snapshot = img.copy()
    for operator_id in EXPECTED_IMAGE_OPERATORS:
        spec = get_operator(operator_id)
        assert spec.run is not None
        spec.run(img, spec.validate({}))
    assert np.array_equal(img, snapshot)


# Scenario [ALG-08] (docs/test-scenarios.md)
def test_unknown_operator_is_a_stable_error() -> None:
    with pytest.raises(LabError) as caught:
        get_operator("x" * 100)
    assert caught.value.code is ErrorCode.UNKNOWN_OPERATOR
    assert len(str(caught.value.params["operator"])) == 40


# Scenario [ALG-03] (docs/test-scenarios.md)
def test_grayscale_and_resize_report_their_own_comparison(limits) -> None:
    img = _sample("shapes", limits)
    gray = get_operator("grayscale")
    assert gray.run is not None
    assert gray.run(img, gray.validate({})).measurements["numpyVsOpenCV"]["maxAbsDiff"] == 0  # type: ignore[index]
    resize = get_operator("resize")
    assert resize.run is not None
    result = resize.run(img, resize.validate({"scale": 2.0, "interpolation": "nearest_numpy"}))
    assert result.output.shape[:2] == (480, 640) and result.measurements["numpyVsOpenCV"]["maxAbsDiff"] == 0  # type: ignore[index]


# Scenario [ALG-08] (docs/test-scenarios.md)
def test_resize_refuses_absurd_output_sizes(limits) -> None:
    img = _sample("card-perspective", limits)
    spec = get_operator("resize")
    assert spec.run is not None
    with pytest.raises(LabError) as caught:
        spec.run(img, spec.validate({"scale": 8.0}) | {"scale": 40.0})
    assert caught.value.code is ErrorCode.DIMENSIONS_TOO_LARGE


# Scenario [ALG-08] (docs/test-scenarios.md)
def test_crop_validates_its_box_and_returns_pixels(limits) -> None:
    img = _sample("shapes", limits)
    spec = get_operator("crop")
    assert spec.run is not None
    result = spec.run(img, spec.validate({"x": 0.5, "y": 0.0, "width": 0.5, "height": 1.0}))
    assert result.output.shape[:2] == (240, 160)
    assert np.array_equal(result.output, img[:, 160:])
    with pytest.raises(LabError) as caught:
        spec.run(img, spec.validate({"x": 0.9, "width": 0.5}))
    assert caught.value.params["name"] == "width"
    tiny = spec.run(img, spec.validate({"x": 0.95, "y": 0.95, "width": 0.05, "height": 0.05}))
    assert tiny.output.shape[0] >= 1
    assert tiny.output.shape[1] >= 1


# Scenario [ALG-08] (docs/test-scenarios.md)
def test_channel_statistics_and_canny_range_rule(limits) -> None:
    img = _sample("shapes", limits)
    channel = get_operator("channel")
    assert channel.run is not None
    stats = channel.run(img, channel.validate({"channel": "h"})).measurements
    assert 0 <= stats["max"] <= 179  # type: ignore[operator]
    canny = get_operator("canny")
    assert canny.run is not None
    with pytest.raises(LabError):
        canny.run(img, canny.validate({"low": 200, "high": 100}))


# Scenario [ALG-01] (docs/test-scenarios.md)
def test_numpy_convolution_operator_reports_zero_difference_from_opencv(limits) -> None:
    img = _sample("lines-noise", limits)
    spec = get_operator("convolve")
    assert spec.run is not None
    for mode in ("correlation", "convolution"):
        out = spec.run(img, spec.validate({"kernel": "sobel_x", "mode": mode, "bias": 128}))
        assert out.measurements["numpyVsOpenCV"]["maxAbsDiff"] == 0  # type: ignore[index]
        assert cv2.__version__
