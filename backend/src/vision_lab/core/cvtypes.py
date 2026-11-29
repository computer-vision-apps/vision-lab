"""The boundary between OpenCV and typed code.

OpenCV's type stubs declare almost every result as ``MatLike`` (an array of *any* numeric type). The lab
only ever works on 8-bit pictures, so results are narrowed here, with a runtime check, instead of
silencing the type checker at each call site.
"""

from __future__ import annotations

from typing import cast

import numpy as np

from vision_lab.core.types import FloatImage, Image


def u8(value: object) -> Image:
    """Return `value` as a uint8 array, or raise TypeError if OpenCV produced anything else."""
    array = np.asarray(value)
    if array.dtype != np.uint8:
        raise TypeError(f"expected a uint8 picture from OpenCV, got {array.dtype}")
    return cast("Image", array)


def f64(value: object) -> FloatImage:
    """Return `value` as a float64 array (copying only when the type differs)."""
    return np.asarray(value, dtype=np.float64)
