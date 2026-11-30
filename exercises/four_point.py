"""Exercise 4: the homography from four point pairs (direct linear transform)."""

from __future__ import annotations

import numpy as np
from numpy.typing import NDArray


def four_point_homography(source: NDArray[np.float64], target: NDArray[np.float64]) -> NDArray[np.float64]:
    """The 3 x 3 matrix H that maps each source point onto its target point, scaled so that H[2, 2] == 1.

    `source` and `target` are 4 x 2 arrays of (x, y) pixel coordinates; no three source points lie on one line.
    A point (x, y) maps to (u / w, v / w), where (u, v, w) = H @ (x, y, 1).

    Each pair gives two linear equations in the nine entries of H. Stack the eight equations into a matrix A with
    A @ h = 0, and take h from the singular value decomposition of A. Normalising the coordinates first (move their
    centroid to 0 and scale their mean distance to sqrt(2)) makes the result much more accurate for pixel coordinates.

    Raise ValueError unless both arrays are 4 x 2.

    Worked check: the unit square (0,0), (1,0), (1,1), (0,1) onto (0,0), (4,0), (3,2), (1,2) gives
    [[4, 2, 0], [0, 4, 0], [0, 1, 1]].
    """
    raise NotImplementedError("write four_point_homography: see the docstring")
