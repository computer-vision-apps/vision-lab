"""The OpenCV boundary refuses pictures of the wrong type instead of passing them on silently."""

from __future__ import annotations

import numpy as np
import pytest

from vision_lab.core.cvtypes import f64, u8


# Scenario [ALG-09] (docs/test-scenarios.md)
def test_u8_accepts_uint8_without_copying() -> None:
    picture = np.zeros((2, 2), np.uint8)
    assert u8(picture) is picture


# Scenario [ALG-09] (docs/test-scenarios.md)
@pytest.mark.parametrize("dtype", [np.float32, np.int16, np.uint16, np.bool_])
def test_u8_refuses_anything_else(dtype: type) -> None:
    with pytest.raises(TypeError, match="expected a uint8 picture"):
        u8(np.zeros((2, 2), dtype))


# Scenario [ALG-09] (docs/test-scenarios.md)
def test_f64_converts_only_when_needed() -> None:
    already = np.ones(3, np.float64)
    assert f64(already) is already
    assert f64(np.ones(3, np.float32)).dtype == np.float64
