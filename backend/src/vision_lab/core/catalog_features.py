"""Operators for the Hough and keypoint lessons."""

from __future__ import annotations

from vision_lab.core import homography as hg
from vision_lab.core.hough import hough_circles, hough_lines
from vision_lab.core.operators import OperatorSpec
from vision_lab.core.params import enum_param, float_param, int_param, p_float, p_int, p_str
from vision_lab.core.types import Image, JsonValue, OperatorResult, Params

MATCH_OPERATOR = "keypoints_homography"


def _run_hough_lines(img: Image, params: Params) -> OperatorResult:
    picture, measurements = hough_lines(
        img, low=p_int(params, "low"), high=p_int(params, "high"), pre_blur=p_int(params, "pre_blur"),
        votes=p_int(params, "votes"), min_length=p_int(params, "min_length"), max_gap=p_int(params, "max_gap"),
        show=p_str(params, "show"),
    )  # fmt: skip
    return OperatorResult(picture, measurements)


def _run_hough_circles(img: Image, params: Params) -> OperatorResult:
    picture, measurements = hough_circles(
        img, dp=p_float(params, "dp"), min_dist=p_int(params, "min_dist"),
        edge_threshold=p_int(params, "edge_threshold"), votes=p_int(params, "votes"),
        min_radius=p_int(params, "min_radius"), max_radius=p_int(params, "max_radius"),
        pre_blur=p_int(params, "pre_blur"),
    )  # fmt: skip
    return OperatorResult(picture, measurements)


def _rounded(matrix: hg.Matrix | None) -> JsonValue:
    if matrix is None:
        return None
    return [[round(float(v), 5) for v in row] for row in matrix]


def _run_keypoints(img: Image, params: Params) -> OperatorResult:
    a = hg.work_copy(img)
    height, width = a.shape[:2]
    change = hg.ViewChange(
        rotate_deg=p_float(params, "rotate"), scale=p_float(params, "scale"), tilt=p_float(params, "tilt"),
        brightness=p_int(params, "brightness"), noise=p_float(params, "noise"),
    )  # fmt: skip
    b, truth = hg.virtual_view(a, change)
    found = hg.orb_matches(a, b, features=p_int(params, "features"), ratio=p_float(params, "ratio"))
    matches = hg.add_outliers(found, p_int(params, "outliers"), (width, height))
    method = p_str(params, "method")
    estimated, inliers = hg.estimate(matches, method=method, threshold=p_float(params, "ransac_px"))
    error = hg.corner_error(estimated, truth, width, height)
    corners = hg.corners_of(width, height)
    measurements: dict[str, JsonValue] = {
        "workSize": [width, height],
        "keypointsA": found.keypoints_a,
        "keypointsB": found.keypoints_b,
        "pairsBeforeRatioTest": found.candidate_pairs,
        "matchesAfterRatioTest": len(found.source),
        "addedOutliers": len(matches.source) - len(found.source),
        "inliers": int(inliers.sum()),
        "inlierFraction": round(float(inliers.mean()), 4) if len(inliers) else 0.0,
        "cornerErrorPx": None if error is None else round(error, 3),
        "homographyEstimated": _rounded(estimated),
        "homographyTrue": _rounded(truth),
        **hg.compare_with_opencv(corners, hg.moved_corners(width, height, change)),
    }
    picture = hg.lesson_picture(a, b, matches=matches, inliers=inliers, estimated=estimated, truth=truth)
    return OperatorResult(picture, measurements)


def match_photographs(source: Image, reference: Image, params: Params) -> OperatorResult:
    """Fit the first photograph to the second without a known transform to score against."""
    a, b = hg.work_copy(source), hg.work_copy(reference)
    height, width = a.shape[:2]
    target_height, target_width = b.shape[:2]
    found = hg.orb_matches(a, b, features=p_int(params, "features"), ratio=p_float(params, "ratio"))
    estimated, inliers = hg.estimate_photos(found, a, b, threshold=p_float(params, "ransac_px"))
    measurements: dict[str, JsonValue] = {
        "alignmentFound": estimated is not None,
        "workSize": [width, height],
        "referenceWorkSize": [target_width, target_height],
        "keypointsA": found.keypoints_a,
        "keypointsB": found.keypoints_b,
        "pairsBeforeRatioTest": found.candidate_pairs,
        "matchesAfterRatioTest": len(found.source),
        "inliers": int(inliers.sum()),
        "inlierFraction": round(float(inliers.mean()), 4) if len(inliers) else 0.0,
        "homographyEstimated": _rounded(estimated),
    }
    picture = hg.lesson_picture(a, b, matches=found, inliers=inliers, estimated=estimated, truth=None)
    return OperatorResult(picture, measurements)


OPERATORS: tuple[OperatorSpec, ...] = (
    OperatorSpec(
        "hough_lines",
        "image",
        "hough",
        (
            int_param("low", 80, 0, 500),
            int_param("high", 200, 0, 1000),
            int_param("pre_blur", 5, 1, 15, odd=True),
            int_param("votes", 100, 5, 500),
            int_param("min_length", 60, 1, 2000),
            int_param("max_gap", 5, 0, 200),
            enum_param("show", "overlay", ("overlay", "edges")),
        ),
        _run_hough_lines,
    ),
    OperatorSpec(
        "hough_circles",
        "image",
        "hough",
        (
            float_param("dp", 1.2, 1.0, 3.0, step=0.1),
            int_param("min_dist", 30, 1, 1000),
            int_param("edge_threshold", 120, 10, 400),
            int_param("votes", 40, 5, 300),
            int_param("min_radius", 10, 0, 1000),
            int_param("max_radius", 80, 0, 2000),
            int_param("pre_blur", 5, 1, 15, odd=True),
        ),
        _run_hough_circles,
    ),
    OperatorSpec(
        MATCH_OPERATOR,
        "image",
        "features",
        (
            float_param("rotate", 12.0, -45.0, 45.0, step=1.0),
            float_param("scale", 0.85, 0.5, 1.5, step=0.05),
            float_param("tilt", 0.2, 0.0, 0.6, step=0.05),
            int_param("brightness", 0, -80, 80),
            float_param("noise", 0.0, 0.0, 40.0, step=1.0),
            int_param("features", 1000, 100, 5000),
            float_param("ratio", 0.75, 0.5, 1.0, step=0.01),
            int_param("outliers", 0, 0, 500),
            enum_param("method", "ransac", ("ransac", "least_squares")),
            float_param("ransac_px", 3.0, 0.5, 20.0, step=0.5),
        ),
        _run_keypoints,
    ),
)
