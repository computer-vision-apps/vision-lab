"""Hough lesson: line segments and circles found by voting, and texture that votes for lines that are not there."""

from __future__ import annotations

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient

from vision_lab.core.hough import hough_circles, hough_lines
from vision_lab.core.operators import get_operator
from vision_lab.errors import LabError

from .conftest import submit, wait_for

LINE_DEFAULTS = {"low": 80, "high": 200, "pre_blur": 5, "votes": 100, "min_length": 60, "max_gap": 5, "show": "overlay"}


def canvas_with_lines() -> np.ndarray:
    picture = np.zeros((240, 320, 3), np.uint8)
    cv2.line(picture, (20, 60), (300, 60), (255, 255, 255), 3)  # horizontal
    cv2.line(picture, (160, 90), (160, 230), (255, 255, 255), 3)  # vertical
    return picture


# Scenario [HGH-01] (docs/test-scenarios.md)
def test_lines_are_found_where_they_were_drawn_and_classified_by_angle() -> None:
    picture, measured = hough_lines(canvas_with_lines(), **LINE_DEFAULTS)
    assert measured["lineCount"] >= 2
    assert measured["nearHorizontal"] >= 1 and measured["nearVertical"] >= 1
    assert measured["otherAngles"] == 0
    assert picture.shape == (240, 320, 3)
    assert (picture[:, :, 2] == 255).sum() > 0  # segments are drawn in red over the picture


# Scenario [HGH-01] (docs/test-scenarios.md)
def test_the_edges_view_shows_the_votes_source_and_a_blank_picture_finds_nothing() -> None:
    edges_view, _ = hough_lines(canvas_with_lines(), **{**LINE_DEFAULTS, "show": "edges"})
    assert edges_view[5, 5].tolist() == [0, 0, 0]  # background of the edge map, not the original picture
    _, empty = hough_lines(np.full((100, 100), 128, np.uint8), **LINE_DEFAULTS)
    assert empty == {"lineCount": 0, "edgePixels": 0, "medianLengthPx": 0.0, "nearHorizontal": 0,
                     "nearVertical": 0, "otherAngles": 0}


# Scenario [HGH-02] (docs/test-scenarios.md)
def test_texture_votes_for_lines_that_are_not_there_when_the_settings_are_loose() -> None:
    """Failure case: random texture has no straight objects, yet loose settings report many segments."""
    texture = np.random.default_rng(3).integers(0, 256, size=(240, 320), dtype=np.uint8)
    texture = cv2.GaussianBlur(texture, (3, 3), 0)
    _, loose = hough_lines(texture, low=20, high=60, pre_blur=1, votes=15, min_length=10, max_gap=3, show="overlay")
    _, strict = hough_lines(texture, **LINE_DEFAULTS)
    assert loose["lineCount"] > 50
    assert strict["lineCount"] < loose["lineCount"] / 10


# Scenario [HGH-03] (docs/test-scenarios.md)
def test_circles_are_found_at_their_centres_and_radii() -> None:
    picture = np.full((240, 320, 3), 30, np.uint8)
    drawn = [(80, 120, 30), (220, 100, 45)]
    for x, y, r in drawn:
        cv2.circle(picture, (x, y), r, (230, 230, 230), -1)
    output, measured = hough_circles(
        picture, dp=1.2, min_dist=30, edge_threshold=120, votes=20, min_radius=20, max_radius=60, pre_blur=5
    )
    assert measured["circleCount"] == 2
    found = sorted(measured["circles"])  # type: ignore[type-var]
    for (x, y, r), (fx, fy, fr) in zip(sorted(drawn), found, strict=True):
        assert abs(fx - x) <= 2 and abs(fy - y) <= 2 and abs(fr - r) <= 3
    assert output.shape == picture.shape


def test_no_circles_gives_zero_counts() -> None:
    _, measured = hough_circles(
        np.zeros((50, 50), np.uint8), dp=1.2, min_dist=10, edge_threshold=100, votes=20, min_radius=5,
        max_radius=20, pre_blur=1,
    )  # fmt: skip
    assert measured == {"circleCount": 0, "medianRadiusPx": 0.0, "circles": []}


# Scenario [HGH-01] (docs/test-scenarios.md)
def test_hough_settings_are_validated() -> None:
    spec = get_operator("hough_lines")
    assert spec.validate({}) == LINE_DEFAULTS
    with pytest.raises(LabError):
        spec.validate({"pre_blur": 4})
    with pytest.raises(LabError):
        spec.validate({"show": "nothing"})
    assert get_operator("hough_circles").validate({})["dp"] == 1.2


# Scenario [HGH-01] (docs/test-scenarios.md)
def test_hough_runs_through_the_api(client: TestClient) -> None:
    created = submit(client, "hough_lines", {}, sample="card-perspective")
    body = wait_for(client, created.json()["experimentId"])
    assert body["status"] == "completed", body
    assert body["result"]["measurements"]["lineCount"] >= 4  # the card's four edges, at least
    created = submit(client, "hough_circles", {"min_radius": 10, "max_radius": 60, "votes": 20}, sample="shapes")
    body = wait_for(client, created.json()["experimentId"])
    assert body["status"] == "completed" and body["result"]["measurements"]["circleCount"] >= 1
