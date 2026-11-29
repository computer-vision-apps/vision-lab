from __future__ import annotations

import pytest

from vision_lab.core.params import (
    bool_param,
    enum_param,
    float_param,
    int_param,
    p_bool,
    p_float,
    p_int,
    p_str,
    validate_parameters,
)
from vision_lab.errors import ErrorCode, LabError

SPECS = (
    int_param("ksize", 5, 3, 31, odd=True),
    float_param("sigma", 1.0, 0.0, 20.0),
    enum_param("mode", "a", ("a", "b")),
    bool_param("flag", default=False),
)


def fail_reason(raw: dict[str, object]) -> tuple[str, str]:
    with pytest.raises(LabError) as caught:
        validate_parameters(SPECS, raw)
    assert caught.value.code is ErrorCode.INVALID_PARAMETER
    return str(caught.value.params["name"]), str(caught.value.params["reason"])


# Scenario [SET-05] (docs/test-scenarios.md)
def test_defaults_fill_missing_values() -> None:
    assert validate_parameters(SPECS, {}) == {"ksize": 5, "sigma": 1.0, "mode": "a", "flag": False}


# Scenario [SET-05] (docs/test-scenarios.md)
def test_valid_values_round_trip() -> None:
    raw = {"ksize": 7, "sigma": 2, "mode": "b", "flag": True}
    assert validate_parameters(SPECS, raw) == {"ksize": 7, "sigma": 2.0, "mode": "b", "flag": True}


# Scenario [SET-04] (docs/test-scenarios.md)
@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ({"nope": 1}, ("nope", "unknown")),
        ({"ksize": 4}, ("ksize", "odd")),
        ({"ksize": 33}, ("ksize", "range")),
        ({"ksize": 1}, ("ksize", "range")),
        ({"ksize": True}, ("ksize", "type")),
        ({"ksize": "5"}, ("ksize", "type")),
        ({"ksize": 5.5}, ("ksize", "type")),
        ({"sigma": float("nan")}, ("sigma", "range")),
        ({"sigma": float("inf")}, ("sigma", "range")),
        ({"sigma": -0.1}, ("sigma", "range")),
        ({"sigma": False}, ("sigma", "type")),
        ({"mode": "c"}, ("mode", "choice")),
        ({"mode": 3}, ("mode", "choice")),
        ({"flag": 1}, ("flag", "type")),
        ({"flag": None}, ("flag", "type")),
        ({"mode": ["a"]}, ("mode", "type")),
    ],
)
def test_rejections(raw: dict[str, object], expected: tuple[str, str]) -> None:
    assert fail_reason(raw) == expected


# Scenario [SET-05] (docs/test-scenarios.md)
def test_integral_float_is_accepted_for_int_parameter() -> None:
    assert validate_parameters(SPECS, {"ksize": 7.0})["ksize"] == 7


# Scenario [SET-04] (docs/test-scenarios.md)
def test_unknown_name_is_truncated_in_error() -> None:
    name, _ = fail_reason({"x" * 500: 1})
    assert len(name) == 40


# Scenario [SET-04] (docs/test-scenarios.md)
def test_typed_accessors_reject_wrong_types() -> None:
    params = {"i": 3, "f": 1.5, "s": "x", "b": True}
    assert (p_int(params, "i"), p_float(params, "f"), p_float(params, "i"), p_str(params, "s")) == (3, 1.5, 3.0, "x")
    assert p_bool(params, "b") is True
    for accessor, key in ((p_int, "b"), (p_int, "f"), (p_float, "s"), (p_float, "b"), (p_str, "i"), (p_bool, "i")):
        with pytest.raises(TypeError):
            accessor(params, key)
