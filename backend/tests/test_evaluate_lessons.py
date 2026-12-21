"""Check that the offline performance report uses the correct denominators."""

from __future__ import annotations

import importlib.util

import pytest

from .conftest import REPO_ROOT

spec = importlib.util.spec_from_file_location("evaluate_lessons", REPO_ROOT / "tools" / "evaluate_lessons.py")
assert spec is not None and spec.loader is not None
evaluator = importlib.util.module_from_spec(spec)
spec.loader.exec_module(evaluator)


def test_pass_rates_distinguish_operator_time_and_decoding() -> None:
    assert evaluator.pass_rates([40.0, 60.0], 0.25) == (20.0, 8.0)
    assert evaluator.p50_p95([1.0, 2.0, 3.0, 4.0, 5.0]) == [3.0, 4.8]


def test_real_clip_exposure_change_retains_the_recorded_denominator(limits) -> None:
    record = evaluator.exposure_jump({"id": "motorway-clip", "file": "motorway-clip.mp4"}, limits)
    assert record["jumpAtFrame"] == 60
    assert record["medianErrorBefore"] == pytest.approx(2.45, abs=0.1)
    assert record["medianErrorAtJump"] == pytest.approx(26.146, abs=0.1)
    assert record["lostAtJump"] == 91
    assert record["trackedBeforeJump"] == 137
