"""M3: video decoding is bounded, cancellable, cleans up after itself and reports honest timing."""

from __future__ import annotations

import time
from pathlib import Path

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient

from vision_lab.analysis import synthetic
from vision_lab.config import Limits, Settings
from vision_lab.core.video import MotionProcessor, SampleProcessor
from vision_lab.errors import ErrorCode, LabError, OperationCancelled
from vision_lab.io.video_source import VideoInfo, probe_video, read_sampled_frames, scratch_media

from .conftest import SAMPLES_DIR, submit, wait_for

MP4 = SAMPLES_DIR / "moving-blob.mp4"


def code_of(call, *args, **kwargs) -> ErrorCode:
    with pytest.raises(LabError) as caught:
        call(*args, **kwargs)
    return caught.value.code


def run_video(client: TestClient, parameters: dict | None = None, sample: str = "moving-blob") -> dict:
    created = submit(client, "video_motion", {"every_nth": 2, **(parameters or {})}, sample=sample)
    assert created.status_code == 202, created.text
    return wait_for(client, created.json()["experimentId"])


# Scenario [VID-04] (docs/test-scenarios.md)
def test_sample_processor_copies_frames() -> None:
    frame = np.arange(12, dtype=np.uint8).reshape(2, 2, 3)
    result = SampleProcessor().process(frame, 5)
    assert np.array_equal(result.output, frame)
    assert result.output is not frame
    assert result.measurements == {"index": 5}
    assert SampleProcessor().summary() == {}


# Scenario [VID-04] (docs/test-scenarios.md)
def test_motion_processor_tracks_the_disc_and_ignores_an_empty_scene() -> None:
    clip = synthetic.blob_clip()
    processor = MotionProcessor(60, 16.0, 3, 30)
    errors = []
    for index, frame in enumerate(clip.frames[:50]):
        found = processor.process(frame, index).measurements["centroid"]
        if index >= 15:
            assert found is not None, index
            errors.append(float(np.hypot(found[0] - clip.centers[index][0], found[1] - clip.centers[index][1])))
    assert max(errors) < 10
    assert float(np.mean(errors)) < 4
    assert processor.summary()["processedFrames"] == 50
    empty = MotionProcessor(30, 16.0, 3, 30)
    for index in range(40):
        quiet = synthetic._to_bgr(synthetic.add_noise(np.full((120, 160), 40, np.uint8), 2.5, 100 + index))
        found = empty.process(quiet, index).measurements["centroid"]
        assert index < 3 or found is None  # after the model has seen a few frames, noise alone is not motion


# Scenario [VID-05] (docs/test-scenarios.md)
def test_probe_reads_the_container_and_enforces_limits(limits: Limits) -> None:
    info = probe_video(MP4, limits)
    assert (info.width, info.height, info.frames) == (160, 120, 120)
    assert info.fps == 30.0
    assert info.duration == 4.0
    assert code_of(probe_video, MP4, Limits(max_video_seconds=3.0)) is ErrorCode.DURATION_TOO_LONG
    assert code_of(probe_video, MP4, Limits(max_video_frames=100)) is ErrorCode.DURATION_TOO_LONG
    assert code_of(probe_video, MP4, Limits(max_video_side=100)) is ErrorCode.DIMENSIONS_TOO_LARGE


# Scenario [UPL-09] (docs/test-scenarios.md)
def test_garbage_and_truncated_files_are_unsupported_codec(tmp_path: Path, limits: Limits) -> None:
    fake = tmp_path / "fake.mp4"
    fake.write_bytes(b"\x00\x00\x00\x18ftypisom" + b"\x00" * 64)
    assert code_of(probe_video, fake, limits) is ErrorCode.UNSUPPORTED_CODEC
    cut = tmp_path / "cut.mp4"
    cut.write_bytes(MP4.read_bytes()[:6000])
    assert code_of(probe_video, cut, limits) is ErrorCode.UNSUPPORTED_CODEC
    missing = tmp_path / "missing.mp4"
    assert code_of(probe_video, missing, limits) is ErrorCode.UNSUPPORTED_CODEC


# Scenario [VID-04] (docs/test-scenarios.md)
def test_sampling_yields_every_nth_frame_in_order(limits: Limits) -> None:
    info = probe_video(MP4, limits)
    indexes = [i for i, _ in read_sampled_frames(MP4, info, 30, limits, should_stop=lambda: False)]
    assert indexes == [0, 30, 60, 90]
    frame = next(iter(read_sampled_frames(MP4, info, 1, limits, should_stop=lambda: False)))[1]
    assert frame.shape == (120, 160, 3)


# Scenario [VID-05] (docs/test-scenarios.md)
def test_reading_stops_on_cancel_and_on_lying_metadata(limits: Limits) -> None:
    info = probe_video(MP4, limits)
    stop_after, seen = 5, []

    def should_stop() -> bool:
        return len(seen) >= stop_after

    with pytest.raises(OperationCancelled):
        for index, _ in read_sampled_frames(MP4, info, 1, limits, should_stop=should_stop):
            seen.append(index)
    assert seen == [0, 1, 2, 3, 4]
    # The container claims 10 frames but holds 120: the limit is enforced on what is really read.
    liar = VideoInfo(160, 120, 30.0, 10)
    assert code_of(lambda: list(read_sampled_frames(MP4, liar, 1, Limits(max_video_frames=20), should_stop=lambda: False))) is (
        ErrorCode.DURATION_TOO_LONG
    )
    # The container promises 1000 frames but delivers 120: treated as truncated/corrupt.
    promised = VideoInfo(160, 120, 30.0, 1000)
    assert code_of(lambda: list(read_sampled_frames(MP4, promised, 1, limits, should_stop=lambda: False))) is ErrorCode.CORRUPT_MEDIA


# Scenario [UPL-10] (docs/test-scenarios.md)
def test_scratch_media_is_removed_even_when_decoding_fails(tmp_path: Path) -> None:
    folder = tmp_path / "scratch"
    with pytest.raises(RuntimeError), scratch_media(folder, b"data", "mp4") as path:
        assert path.read_bytes() == b"data"
        raise RuntimeError("decode blew up")
    assert not folder.exists()


# Scenario [VID-04] (docs/test-scenarios.md)
def test_a_video_experiment_end_to_end(client: TestClient) -> None:
    done = run_video(client)
    assert done["status"] == "completed"
    assert done["kind"] == "video"
    assert done["frameCount"] == 60
    assert done["input"]["fps"] == 30.0
    assert done["input"]["frames"] == 120
    assert done["input"]["durationSeconds"] == 4.0
    timing = done["result"]["timing"]
    assert timing["processedFrames"] == 60
    assert timing["sampledEvery"] == 2
    assert timing["sourceFps"] == 30.0
    assert timing["processedFps"] > 0
    assert timing["videoSecondsPerWallSecond"] > 0
    assert timing["rssPeakMb"] > 0
    assert timing["p95Ms"] is not None  # 60 samples is enough for a 95th percentile
    assert done["result"]["measurements"]["sampledFrames"] == 60
    base = f"/api/v1/experiments/{done['experimentId']}"
    frames = client.get(f"{base}/frames").json()
    assert [f["index"] for f in frames[:3]] == [0, 2, 4]
    assert frames[1]["timeSeconds"] == round(2 / 30, 4)
    assert frames[30]["measurements"]["centroid"] is not None
    first = cv2.imdecode(np.frombuffer(client.get(f"{base}/source?frame=0").content, np.uint8), cv2.IMREAD_COLOR)
    last = cv2.imdecode(np.frombuffer(client.get(f"{base}/output?frame=59").content, np.uint8), cv2.IMREAD_COLOR)
    assert first.shape == last.shape == (120, 160, 3)
    assert client.get(f"{base}/output", params={"frame": 60}).status_code == 404
    assert client.get(f"{base}/output").status_code == 200  # default is the first frame
    pixel = client.get(f"{base}/pixel", params={"x": 80, "y": 60, "layer": "source", "frame": 10}).json()
    assert max(pixel["bgr"]) - min(pixel["bgr"]) <= 8  # generated gray; the lossy MP4 codec adds slight chroma drift
    assert client.get(f"{base}/histogram", params={"frame": 3}).status_code == 200
    manifest = client.get(f"{base}/manifest").json()
    assert manifest["operator"]["id"] == "video_motion"
    assert manifest["input"]["fps"] == 30.0
    assert manifest["result"]["outputArraySha256"] == done["result"]["outputDigest"]
    assert "timing.not_camera_fps" in manifest["notes"]


# Scenario [VID-07] (docs/test-scenarios.md)
def test_video_runs_are_deterministic_and_webm_decodes(client: TestClient) -> None:
    first, second = run_video(client), run_video(client)
    assert first["result"]["outputDigest"] == second["result"]["outputDigest"]
    webm = run_video(client, sample="moving-blob-webm")
    assert webm["status"] == "completed"
    assert webm["input"]["frames"] == 120


# Scenario [UPL-10] (docs/test-scenarios.md)
def test_uploaded_video_leaves_no_temp_media_behind(client: TestClient) -> None:
    created = submit(client, "video_sample", {"every_nth": 6}, file=("clip.bin", MP4.read_bytes(), "video/mp4"))
    done = wait_for(client, created.json()["experimentId"])
    assert done["status"] == "completed"
    assert done["input"]["source"] == "upload"
    assert done["frameCount"] == 20
    root = client.app.state.lab.store._root
    assert not any(root.rglob("upload.*"))
    assert not any(root.rglob("scratch"))
    assert client.app.state.lab.store._pending_bytes == 0


# Scenario [VID-06] (docs/test-scenarios.md)
def test_video_limits_become_error_codes_not_crashes(make_client) -> None:
    client = make_client()
    too_many = run_video(client, {"every_nth": 1})
    assert too_many["status"] == "failed"
    assert too_many["error"]["code"] == "resource_limit"
    assert too_many["error"]["params"] == {"what": "stored_frames", "limit": 90, "needed": 120}
    long_clip = make_client(Settings(limits=Limits(max_video_seconds=2.0)))
    assert run_video(long_clip)["error"]["code"] == "duration_too_long"
    fake = submit(client, "video_sample", file=("a.mp4", b"\x00\x00\x00\x18ftypisom" + b"\0" * 80, "video/mp4"))
    assert wait_for(client, fake.json()["experimentId"])["error"]["code"] == "unsupported_codec"
    assert not any(client.app.state.lab.store._root.rglob("upload.*"))


@pytest.fixture
def slow_frames(monkeypatch: pytest.MonkeyPatch) -> None:
    original = MotionProcessor.process

    def slow(self, frame, index):
        time.sleep(0.05)
        return original(self, frame, index)

    monkeypatch.setattr(MotionProcessor, "process", slow)


def wait_until(predicate, timeout: float = 10.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.02)
    raise AssertionError("condition not reached in time")


# Scenario [RUN-04] (docs/test-scenarios.md)
def test_cancelling_a_running_video_frees_everything(client: TestClient, slow_frames: None) -> None:
    created = submit(client, "video_motion", {"every_nth": 2}, sample="moving-blob").json()["experimentId"]
    base = f"/api/v1/experiments/{created}"
    wait_until(lambda: client.get(base).json()["progress"]["done"] >= 3)
    assert client.get(base).json()["status"] == "processing"
    assert client.post(f"{base}/cancel").status_code == 202
    done = wait_for(client, created)
    assert done["status"] == "cancelled"
    assert done["result"] is None
    root = client.app.state.lab.store._root
    assert not any(root.rglob("upload.*"))
    assert not any(root.rglob("*.png"))
    assert client.get(f"{base}/output").status_code == 404
    assert client.app.state.lab.store._pending_bytes == 0


# Scenario [RES-16] (docs/test-scenarios.md)
def test_deleting_a_running_video_stops_the_worker_and_removes_the_folder(client: TestClient, slow_frames: None) -> None:
    created = submit(client, "video_motion", {"every_nth": 2}, sample="moving-blob").json()["experimentId"]
    base = f"/api/v1/experiments/{created}"
    wait_until(lambda: client.get(base).json()["progress"]["done"] >= 2)
    assert client.delete(base).status_code == 204
    root = client.app.state.lab.store._root
    wait_until(lambda: not any(root.rglob(f"{created}*")))
    assert client.get(base).status_code == 404
    assert client.app.state.lab.store._pending_bytes == 0


# Scenario [STO-04] (docs/test-scenarios.md)
def test_shutdown_cancels_a_running_job_instead_of_waiting_for_it_and_leaves_no_files(
    make_client, slow_frames: None
) -> None:
    client = make_client()
    created = submit(client, "video_motion", {"every_nth": 2}, sample="moving-blob").json()["experimentId"]
    base = f"/api/v1/experiments/{created}"
    wait_until(lambda: client.get(base).json()["progress"]["done"] >= 3)
    store = client.app.state.lab.store
    root = store._root
    (experiment,) = (e for s in store._sessions.values() for e in s.experiments.values())
    started = time.monotonic()
    client.__exit__(None, None, None)
    elapsed = time.monotonic() - started
    # The outcome is the proof, so it holds on any machine: the run was stopped part-way, not allowed to finish.
    assert experiment.status == "cancelled"
    assert 3 <= experiment.progress_done < experiment.progress_total
    assert not root.exists()
    # The time bound only detects a hang. It is generous on purpose: with every core busy this took 15 s once.
    assert elapsed < 120
    client.__enter__()


# Scenario [RUN-09] (docs/test-scenarios.md)
def test_a_queued_experiment_cancelled_before_it_starts_is_never_run(make_client, slow_frames: None) -> None:
    client = make_client(Settings(workers=1))
    first = submit(client, "video_motion", {"every_nth": 2}, sample="moving-blob").json()["experimentId"]
    second = submit(client, "video_motion", {"every_nth": 2}, sample="moving-blob").json()["experimentId"]
    assert client.get(f"/api/v1/experiments/{second}").json()["status"] == "queued"
    client.post(f"/api/v1/experiments/{second}/cancel")
    client.post(f"/api/v1/experiments/{first}/cancel")
    assert wait_for(client, second)["status"] == "cancelled"
    assert wait_for(client, first)["status"] == "cancelled"
    assert not any(client.app.state.lab.store._root.rglob("*.png"))
