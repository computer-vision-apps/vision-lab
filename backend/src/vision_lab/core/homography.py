"""Keypoints, matching and homographies.

The lesson needs two views of the same flat scene and the true transform between them, so that the estimate can be
scored. `virtual_view` makes the second view: it moves the four corners of picture A (rotation, scale, perspective
tilt), computes the exact homography for that move, and warps A with it. Brightness and noise can be changed too.
ORB then finds keypoints in both views, Hamming-distance matching with Lowe's ratio test pairs them, and
`cv2.findHomography` estimates the transform from the pairs, with or without RANSAC. Because the true homography is
known, the error of the estimate is measured in pixels at the image corners.

`dlt_homography` is the hand-written four-point direct linear transform, compared with `cv2.getPerspectiveTransform`.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import cv2
import numpy as np
from numpy.typing import NDArray

from vision_lab.core.cvtypes import f64, u8
from vision_lab.core.pixels import as_bgr, to_gray
from vision_lab.core.types import Image, JsonValue

Points = NDArray[np.float64]  # shape (n, 2): x, y in pixels
Matrix = NDArray[np.float64]  # shape (3, 3)

MAX_WORK_SIDE = 960  # larger pictures are scaled down first, so the lesson stays interactive
MAX_DRAWN_MATCHES = 150
DLT_TOLERANCE = 1e-3  # agreement required between the NumPy DLT and OpenCV, in pixels, on noise-free points
MIN_MATCHES = 4  # a homography has eight unknowns; each pair gives two equations
MIN_PHOTO_INLIERS = 12  # a transform fitted to the minimum four pairs is too easy to obtain by chance
MIN_PHOTO_AGREEMENT = 0.35
MAX_PHOTO_PROJECTION = 4  # maximum projected corner distance, in units of the reference's longer side
_INLIER = (60, 200, 60)
_OUTLIER = (40, 40, 230)
_TRUE = (255, 160, 0)
_ESTIMATE = (0, 220, 255)


# ---- the four-point direct linear transform, by hand --------------------------------------------------------------
def _normalizer(points: Points) -> Matrix:
    """Hartley normalisation: move the centroid to the origin and scale the mean distance to sqrt(2).

    Pixel coordinates in the hundreds make the DLT matrix badly conditioned; normalising first keeps the SVD accurate.
    """
    center = points.mean(axis=0)
    spread = float(np.mean(np.linalg.norm(points - center, axis=1)))
    scale = math.sqrt(2.0) / spread if spread > 0 else 1.0
    return np.array([[scale, 0.0, -scale * center[0]], [0.0, scale, -scale * center[1]], [0.0, 0.0, 1.0]])


def _homogeneous(points: Points) -> NDArray[np.float64]:
    return np.hstack([points, np.ones((len(points), 1))])


def dlt_homography(source: Points, target: Points) -> Matrix:
    """The homography H with target ~ H @ source, from exactly four point pairs (no three on one line).

    Each pair (x, y) -> (u, v) gives two rows of A in A @ h = 0, where h holds the nine entries of H. The solution is
    the right singular vector of A for the smallest singular value. H is then scaled so that H[2, 2] = 1.
    """
    if source.shape != (4, 2) or target.shape != (4, 2):
        raise ValueError("the four-point DLT needs exactly four source and four target points")
    t_src, t_dst = _normalizer(source), _normalizer(target)
    src = (t_src @ _homogeneous(source).T).T
    dst = (t_dst @ _homogeneous(target).T).T
    rows = []
    for (x, y, _), (u, v, _) in zip(src, dst, strict=True):
        rows.append([-x, -y, -1.0, 0.0, 0.0, 0.0, u * x, u * y, u])
        rows.append([0.0, 0.0, 0.0, -x, -y, -1.0, v * x, v * y, v])
    _, _, vt = np.linalg.svd(np.array(rows))
    normalized = vt[-1].reshape(3, 3)
    homography = np.linalg.inv(t_dst) @ normalized @ t_src
    scaled: Matrix = homography / homography[2, 2]
    return scaled


def project(homography: Matrix, points: Points) -> Points:
    """Apply a homography to points: multiply in homogeneous coordinates, then divide by the third coordinate."""
    mapped = (homography @ _homogeneous(points).T).T
    return mapped[:, :2] / mapped[:, 2:3]


def compare_with_opencv(source: Points, target: Points) -> dict[str, JsonValue]:
    """Hand-written DLT against `cv2.getPerspectiveTransform` on the same four noise-free point pairs.

    OpenCV takes float32 points, so both sides get the points rounded to float32 first; otherwise the comparison
    would measure that rounding, not the two solvers. Each solver's own error on the four exact points is reported
    too: the normalised DLT reproduces them to about 1e-12 px, while `getPerspectiveTransform`, which solves the
    system in raw pixel coordinates, is off by up to about 1e-4 px on a 1280 px picture.
    """
    source, target = source.astype(np.float32).astype(np.float64), target.astype(np.float32).astype(np.float64)
    mine = dlt_homography(source, target)
    reference = f64(cv2.getPerspectiveTransform(source.astype(np.float32), target.astype(np.float32)))
    reference /= reference[2, 2]
    reprojection = float(np.max(np.linalg.norm(project(mine, source) - project(reference, source), axis=1)))

    def residual(homography: Matrix) -> str:
        return f"{float(np.max(np.linalg.norm(project(homography, source) - target, axis=1))):.1e}"

    return {
        "dltVsOpenCvPx": f"{reprojection:.1e}",
        "dltTolerancePx": DLT_TOLERANCE,
        "dltWithinTolerance": reprojection <= DLT_TOLERANCE,
        "dltOwnErrorPx": residual(mine),
        "openCvOwnErrorPx": residual(reference),
    }


# ---- the second view, with a known answer ------------------------------------------------------------------------
@dataclass(frozen=True)
class ViewChange:
    rotate_deg: float
    scale: float
    tilt: float  # 0 = facing the camera; larger values lean the top edge away
    brightness: int
    noise: float


def corners_of(width: int, height: int) -> Points:
    return np.array([[0.0, 0.0], [width - 1.0, 0.0], [width - 1.0, height - 1.0], [0.0, height - 1.0]])


def moved_corners(width: int, height: int, change: ViewChange) -> Points:
    """Where the four corners of A land in B: tilt (top edge shrinks), then rotate and scale about the centre."""
    corners = corners_of(width, height)
    inset = change.tilt * width / 2.0
    corners[0, 0] += inset
    corners[1, 0] -= inset
    corners[0, 1] += change.tilt * height / 4.0
    corners[1, 1] += change.tilt * height / 4.0
    center = np.array([(width - 1) / 2.0, (height - 1) / 2.0])
    angle = math.radians(change.rotate_deg)
    rotation = np.array([[math.cos(angle), -math.sin(angle)], [math.sin(angle), math.cos(angle)]])
    moved: Points = (corners - center) @ rotation.T * change.scale + center
    return moved


def virtual_view(picture: Image, change: ViewChange, seed: int = 0) -> tuple[Image, Matrix]:
    """Picture B and the true homography that maps A's pixels onto B's."""
    height, width = picture.shape[:2]
    truth = dlt_homography(corners_of(width, height), moved_corners(width, height, change))
    warped = cv2.warpPerspective(picture, truth, (width, height), flags=cv2.INTER_LINEAR, borderValue=(0, 0, 0))
    shifted = warped.astype(np.float64) + change.brightness
    if change.noise > 0:
        shifted += np.random.default_rng(seed).normal(0.0, change.noise, size=shifted.shape)
    return u8(np.clip(np.rint(shifted), 0, 255).astype(np.uint8)), truth


# ---- features, matches, estimate -------------------------------------------------------------------------------
@dataclass
class Matches:
    source: Points
    target: Points
    keypoints_a: int
    keypoints_b: int
    candidate_pairs: int  # nearest-neighbour pairs before the ratio test


def orb_matches(a: Image, b: Image, *, features: int, ratio: float) -> Matches:
    """ORB keypoints in both pictures, brute-force Hamming matching, and Lowe's ratio test."""
    orb = cv2.ORB.create(nfeatures=features)
    keys_a, desc_a = orb.detectAndCompute(to_gray(a), None)
    keys_b, desc_b = orb.detectAndCompute(to_gray(b), None)
    empty = np.zeros((0, 2))
    if desc_a is None or desc_b is None or len(keys_a) < 2 or len(keys_b) < 2:  # ruff: ignore[magic-value-comparison] - knn needs 2
        return Matches(empty, empty, len(keys_a), len(keys_b), 0)
    pairs = cv2.BFMatcher(cv2.NORM_HAMMING).knnMatch(desc_a, desc_b, k=2)
    kept = [p[0] for p in pairs if len(p) == 2 and p[0].distance < ratio * p[1].distance]  # ruff: ignore[magic-value-comparison]
    source = np.array([keys_a[m.queryIdx].pt for m in kept], dtype=np.float64).reshape(-1, 2)
    target = np.array([keys_b[m.trainIdx].pt for m in kept], dtype=np.float64).reshape(-1, 2)
    return Matches(source, target, len(keys_a), len(keys_b), len(pairs))


def add_outliers(matches: Matches, count: int, size: tuple[int, int], seed: int = 1) -> Matches:
    """Append `count` deliberately wrong pairs: random points in A paired with random points in B."""
    if count == 0:
        return matches
    width, height = size
    rng = np.random.default_rng(seed)
    wrong_a = rng.uniform((0, 0), (width - 1, height - 1), size=(count, 2))
    wrong_b = rng.uniform((0, 0), (width - 1, height - 1), size=(count, 2))
    return Matches(
        np.vstack([matches.source, wrong_a]), np.vstack([matches.target, wrong_b]),
        matches.keypoints_a, matches.keypoints_b, matches.candidate_pairs,
    )  # fmt: skip


def estimate(matches: Matches, *, method: str, threshold: float) -> tuple[Matrix | None, NDArray[np.bool_]]:
    """`cv2.findHomography` with RANSAC, or plain least squares over every pair. Returns (H or None, inlier mask)."""
    if len(matches.source) < MIN_MATCHES:
        return None, np.zeros(len(matches.source), dtype=bool)
    flag = cv2.RANSAC if method == "ransac" else 0
    found, mask = cv2.findHomography(
        matches.source.astype(np.float32), matches.target.astype(np.float32), flag, threshold
    )
    if found is None:
        return None, np.zeros(len(matches.source), dtype=bool)
    inliers = np.ones(len(matches.source), dtype=bool) if mask is None else mask.ravel().astype(bool)
    if method != "ransac":  # least squares keeps every pair; report which ones it fits within the threshold
        error = np.linalg.norm(project(f64(found), matches.source) - matches.target, axis=1)
        inliers = error <= threshold
    return f64(found), inliers


def estimate_photos(
    matches: Matches, source: Image, reference: Image, *, threshold: float,
) -> tuple[Matrix | None, NDArray[np.bool_]]:
    estimated, inliers = estimate(matches, method="ransac", threshold=threshold)
    if estimated is None or inliers.sum() < MIN_PHOTO_INLIERS or inliers.mean() < MIN_PHOTO_AGREEMENT:
        return None, inliers
    corners = corners_of(source.shape[1], source.shape[0])
    mapped = (estimated @ _homogeneous(corners).T).T
    denominators = mapped[:, 2]
    # A perspective horizon through the image makes its projected outline unbounded.
    if not (np.all(denominators > 0) or np.all(denominators < 0)):
        return None, inliers
    with np.errstate(divide="ignore", invalid="ignore", over="ignore"):
        outline = mapped[:, :2] / denominators[:, None]
    if not np.all(np.abs(outline) <= MAX_PHOTO_PROJECTION * max(reference.shape[:2])):
        return None, inliers
    if not cv2.isContourConvex(outline.astype(np.float32)):
        return None, inliers
    return estimated, inliers


def corner_error(estimated: Matrix | None, truth: Matrix, width: int, height: int) -> float | None:
    """Mean distance, in pixels of B, between where the estimate and the truth put A's four corners."""
    if estimated is None:
        return None
    corners = corners_of(width, height)
    return float(np.mean(np.linalg.norm(project(estimated, corners) - project(truth, corners), axis=1)))


# ---- the picture ---------------------------------------------------------------------------------------------------
def work_copy(picture: Image) -> Image:
    """A colour copy no larger than MAX_WORK_SIDE on its longer side."""
    bgr = as_bgr(picture)
    longest = max(bgr.shape[:2])
    if longest <= MAX_WORK_SIDE:
        return bgr.copy()
    scale = MAX_WORK_SIDE / longest
    size = (max(2, round(bgr.shape[1] * scale)), max(2, round(bgr.shape[0] * scale)))
    return u8(cv2.resize(bgr, size, interpolation=cv2.INTER_AREA))


def _outline(canvas: Image, homography: Matrix, size: tuple[int, int], *, color: tuple[int, int, int]) -> None:
    """Draw where `homography` puts A's corners, on the right half (picture B) of the top row."""
    offset = size[0]
    corners = project(homography, corners_of(*size)) + np.array([offset, 0])
    cv2.polylines(canvas, [np.rint(corners).astype(np.int32)], True, color, 2, cv2.LINE_AA)


def lesson_picture(
    a: Image, b: Image, *, matches: Matches, inliers: NDArray[np.bool_], estimated: Matrix | None,
    truth: Matrix | None,
) -> Image:
    """Two rows: A | B with the matches (green inliers, red outliers) and both outlines, then A warped onto B | the
    absolute difference between that warp and B (black where the two agree)."""
    height, width = a.shape[:2]
    target_height, target_width = b.shape[:2]
    top = np.zeros((max(height, target_height), width + target_width, 3), dtype=np.uint8)
    top[:height, :width] = a
    top[:target_height, width:] = b
    step = max(1, len(matches.source) // MAX_DRAWN_MATCHES)
    for index in range(0, len(matches.source), step):
        start = tuple(int(v) for v in np.rint(matches.source[index]))
        end = (round(matches.target[index][0]) + width, round(matches.target[index][1]))
        cv2.line(top, start, end, _INLIER if inliers[index] else _OUTLIER, 1, cv2.LINE_AA)
    if truth is not None:
        _outline(top, truth, (width, height), color=_TRUE)
    if estimated is None:
        return top if truth is None else u8(np.vstack([top, np.zeros_like(top)]))
    _outline(top, estimated, (width, height), color=_ESTIMATE)
    warped = u8(cv2.warpPerspective(a, estimated, (target_width, target_height)))
    blend = u8(cv2.addWeighted(warped, 0.5, b, 0.5, 0))
    bottom = np.hstack([blend, u8(cv2.absdiff(warped, b))])
    padding = abs(top.shape[1] - bottom.shape[1])
    if top.shape[1] < bottom.shape[1]:
        top = np.pad(top, ((0, 0), (0, padding), (0, 0)))
    elif padding:
        bottom = np.pad(bottom, ((0, 0), (0, padding), (0, 0)))
    return u8(np.vstack([top, bottom]))
