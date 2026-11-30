"""Exercise 5: Otsu's threshold."""

from __future__ import annotations

import numpy as np
from numpy.typing import NDArray


def otsu_threshold(gray: NDArray[np.uint8]) -> int:
    """The cut-off t (0 to 255) that best separates a gray picture into dark and bright pixels.

    Pixels with a value greater than t are "bright", the rest "dark". For every candidate t, compute from the
    256-bin histogram the share of dark pixels w0 and bright pixels w1, and their mean values m0 and m1. Choose the t
    that makes the between-class variance w0 * w1 * (m0 - m1) ** 2 largest; if several t tie, take the smallest.

    Rules:

    - Use the histogram, not a loop over pixels: a 12-megapixel picture must take well under a second.
    - A picture with a single gray value has no best split; return any t from 0 to 255 without failing.
    - The answer must be within one gray level of `cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)`.

    Worked check: if half the pixels are 60 and half are 180, every t from 60 to 179 splits them perfectly, so the
    smallest such t, 60, is the answer.
    """
    raise NotImplementedError("write otsu_threshold: see the docstring")
