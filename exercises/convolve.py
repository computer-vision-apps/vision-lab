"""Exercise 1: a 3 x 3 convolution with reflect padding, in NumPy."""

from __future__ import annotations

import numpy as np
from numpy.typing import NDArray


def convolve3x3(image: NDArray[np.uint8], kernel: NDArray[np.float64]) -> NDArray[np.float64]:
    """Convolve a gray picture with a 3 x 3 kernel and return the result as float64, the same shape as the picture.

    Rules:

    - True convolution: the kernel is flipped left-right and top-bottom before it slides over the picture.
      (Without the flip it is correlation, which is what `cv2.filter2D` computes.)
    - Every output pixel is the weighted sum of the input pixel and its eight neighbours.
    - Neighbours outside the picture come from reflect padding that does not repeat the edge pixel: the pixel at
      index -1 is the one at index 1 (NumPy's `mode="reflect"`, OpenCV's `BORDER_REFLECT_101`).
    - No rounding or clipping: return the exact sums.
    - Raise ValueError if the kernel is not 3 x 3 or the picture is not two-dimensional.
    - Do not change the input arrays.

    Worked check: the box blur (all weights 1/9) at the top-left corner of [[10, 20, 30], [40, 50, 60], [70, 80, 90]]
    averages [[50, 40, 50], [20, 10, 20], [50, 40, 50]], which is 330 / 9 = 36.67.
    """
    raise NotImplementedError("write convolve3x3: see the docstring")
