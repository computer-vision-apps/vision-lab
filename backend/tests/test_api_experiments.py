"""The experiment API end to end, against the real runner, store and sample files."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient

from vision_lab.config import Limits, Settings
from vision_lab.service.pipelines import array_digest

from .conftest import SAMPLES_DIR, submit, wait_for


def decode(png: bytes) -> np.ndarray:
    return cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_UNCHANGED)


def run_sample(client: TestClient, operator: str, parameters: dict | None = None, sample: str = "shapes") -> dict:
    created = submit(client, operator, parameters, sample=sample)
    assert created.status_code == 202, created.text
    return wait_for(client, created.json()["experimentId"])


@pytest.mark.parametrize(("sample", "filename", "aligned"), [
    ("strawberries-iso12800", "strawberries-iso125.jpg", True),
    ("strawberries-iso12800", "cat.jpg", False),
])
def test_match_independent_photographs(client: TestClient, sample: str, filename: str, aligned: bool) -> None:
    data = (SAMPLES_DIR / filename).read_bytes()
    created = submit(client, "keypoints_homography", sample=sample, reference=(filename, data, "image/jpeg"))
    assert created.status_code == 202, created.text
    done = wait_for(client, created.json()["experimentId"])
    assert done["status"] == "completed", done["error"]
    measurements = done["result"]["measurements"]
    assert measurements["alignmentFound"] is aligned
    assert (measurements["homographyEstimated"] is not None) is aligned
    assert "homographyTrue" not in measurements
    assert "cornerErrorPx" not in measurements
    base = f"/api/v1/experiments/{done['experimentId']}"
    manifest = client.get(f"{base}/manifest").json()
    assert manifest["reference"] == {"sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}
    output = decode(client.get(f"{base}/output").content)
    assert output.shape[:2] == ((1280, 1920) if aligned else (960, 1759))


def test_reference_must_be_an_image_for_the_matching_lesson(client: TestClient) -> None:
    picture = (SAMPLES_DIR / "cat.jpg").read_bytes()
    unexpected = submit(client, "identity", sample="shapes", reference=("cat.jpg", picture, "image/jpeg"))
    assert unexpected.status_code == 400
    clip = (SAMPLES_DIR / "moving-blob.mp4").read_bytes()
    wrong_type = submit(client, "keypoints_homography", sample="shapes", reference=("cat.jpg", clip, "image/jpeg"))
    assert wrong_type.status_code == 415
    assert client.get("/api/v1/experiments").json() == []


def test_pair_uploads_share_the_image_byte_limit(make_client) -> None:
    data = (SAMPLES_DIR / "cat.jpg").read_bytes()
    client = make_client(Settings(limits=Limits(max_image_bytes=len(data) * 2 - 1)))
    file = ("cat.jpg", data, "image/jpeg")
    refused = submit(client, "keypoints_homography", file=file, reference=file)
    assert refused.status_code == 413
    assert client.get("/api/v1/experiments").json() == []


def test_duplicate_primary_upload_is_rejected(client: TestClient) -> None:
    picture = ("cat.jpg", (SAMPLES_DIR / "cat.jpg").read_bytes(), "image/jpeg")
    request = (None, json.dumps({"operator": "keypoints_homography", "repeats": 1}))
    refused = client.post("/api/v1/experiments", files=[("request", request), ("file", picture), ("file", picture)])
    assert refused.status_code == 400
    assert client.get("/api/v1/experiments").json() == []


def test_health_catalog_and_samples(client: TestClient) -> None:
    assert client.get("/health/live").json() == {"status": "ok"}
    ready = client.get("/health/ready").json()
    assert ready["status"] == "ok"
    assert ready["samples"] >= 8
    assert ready["operators"] >= 18
    operators = {o["id"]: o for o in client.get("/api/v1/operators").json()}
    assert operators["gaussian_blur"]["params"][0] == {
        "name": "ksize", "kind": "int", "default": 5, "minimum": 3.0, "maximum": 31.0, "step": 2.0,
        "choices": [], "odd": True,
    }  # fmt: skip
    assert operators["convolve"]["params"][0]["choices"][0] == "identity"
    samples = {s["id"]: s for s in client.get("/api/v1/samples").json()}
    assert {"shapes", "lines-noise", "moving-blob"} <= set(samples)
    assert samples["shapes"]["suggested"]["operator"] == "contours"
    assert samples["moving-blob"]["fps"] == 30.0
    assert client.get("/api/v1/samples/shapes/file").content == (SAMPLES_DIR / "shapes.png").read_bytes()
    preview = decode(client.get("/api/v1/samples/moving-blob/preview").content)
    assert preview.shape == (120, 160, 3)
    assert client.get("/api/v1/samples/nope/file").status_code == 404


# Scenario [RUN-10] (docs/testing.md)
def test_run_a_sample_and_read_every_derived_artifact(client: TestClient) -> None:
    done = run_sample(client, "gaussian_blur", {"ksize": 7})
    assert done["status"] == "completed"
    assert done["kind"] == "image"
    assert done["operator"] == "gaussian_blur"
    assert done["parameters"] == {"ksize": 7, "sigma": 0.0}
    assert done["input"]["name"] == "shapes"
    assert done["input"]["width"] == 320
    assert done["input"]["channels"] == 3
    timing = done["result"]["timing"]
    assert timing["repeats"] == 2
    assert len(timing["samplesMs"]) == 2
    assert timing["rssPeakMb"] > 0
    base = f"/api/v1/experiments/{done['experimentId']}"
    source, output = decode(client.get(f"{base}/source").content), decode(client.get(f"{base}/output").content)
    assert source.shape == output.shape == (240, 320, 3)
    assert not np.array_equal(source, output)
    assert array_digest(output) == done["result"]["outputDigest"]
    pixel = client.get(f"{base}/pixel", params={"x": 10, "y": 20, "layer": "source"}).json()
    assert pixel["bgr"] == source[20, 10].tolist()
    assert len(pixel["neighbourhood"]) == 3
    histogram = client.get(f"{base}/histogram", params={"layer": "output"}).json()
    assert histogram["bins"] == 256
    assert histogram["total"] == 240 * 320
    assert sum(histogram["channels"]["gray"]) == 240 * 320
    manifest = client.get(f"{base}/manifest")
    assert "attachment" in manifest.headers["content-disposition"]
    assert manifest.headers["content-type"].startswith("application/json")
    body = manifest.json()
    assert body["input"]["sha256"] == done["input"]["sha256"]
    assert body["operator"]["parameters"]["ksize"] == 7
    assert body["result"]["outputArraySha256"] == done["result"]["outputDigest"]
    assert body["environment"]["opencv"] == cv2.__version__
    assert "timing.not_camera_fps" in body["notes"]


# Scenario [RES-14] (docs/testing.md)
def test_a_manifest_names_its_input_by_the_same_bytes_its_hash_covers(client: TestClient) -> None:
    """Scenario: someone holding only a manifest checks that a file on their disk is the input that was used.

    The size and the SHA-256 must describe the same bytes, the file. Found by QA on 2026-11-17: the decoded pixel
    size (400 x 300 x 3) silently replaced the file size, so a correct file looked like the wrong one.
    """
    data = (SAMPLES_DIR / "card-perspective.png").read_bytes()
    created = submit(client, "grayscale", file=("holiday.png", data, "image/png"))
    done = wait_for(client, created.json()["experimentId"])
    manifest = client.get(f"/api/v1/experiments/{done['experimentId']}/manifest").json()
    assert manifest["input"]["sha256"] == hashlib.sha256(data).hexdigest()
    assert manifest["input"]["bytes"] == len(data) == done["input"]["bytes"]
    assert manifest["input"]["decodedBytes"] == 400 * 300 * 3  # still recorded, under its own name
    assert (manifest["input"]["width"], manifest["input"]["height"]) == (400, 300)


# Scenario [RUN-08] (docs/testing.md)
def test_identical_runs_produce_identical_digests(client: TestClient) -> None:
    first, second = (run_sample(client, "canny", sample="lines-noise") for _ in range(2))
    assert first["result"]["outputDigest"] == second["result"]["outputDigest"]
    assert first["experimentId"] != second["experimentId"]


# Scenario [UPL-06] (docs/testing.md)
def test_uploads_ignore_the_filename_and_content_type(client: TestClient) -> None:
    data = (SAMPLES_DIR / "tiny-pattern.png").read_bytes()
    created = submit(client, "identity", file=("../../etc/passwd.exe", data, "application/x-msdownload"))
    done = wait_for(client, created.json()["experimentId"])
    assert done["status"] == "completed"
    assert done["input"]["name"] == "upload"
    assert done["input"]["source"] == "upload"
    assert done["input"]["width"] == 16


# Scenario [SEC-05] (docs/testing.md)
def test_listing_is_newest_first_and_scoped_to_the_session(make_client) -> None:
    mine, other = make_client(), make_client()
    ids = [run_sample(mine, "identity", sample="tiny-pattern")["experimentId"] for _ in range(3)]
    assert [e["experimentId"] for e in mine.get("/api/v1/experiments").json()] == ids[::-1]
    assert other.get("/api/v1/experiments").json() == []
    assert other.get(f"/api/v1/experiments/{ids[0]}").status_code == 404  # same answer as 'does not exist'
    assert other.delete(f"/api/v1/experiments/{ids[0]}").status_code == 204
    assert mine.get(f"/api/v1/experiments/{ids[0]}").status_code == 200  # the other session could not delete it


# Scenario [RUN-07] (docs/testing.md)
def test_failed_operator_run_reports_a_code_and_frees_files(client: TestClient) -> None:
    done = run_sample(client, "canny", {"low": 200, "high": 100})
    assert done["status"] == "failed"
    assert done["error"] == {"code": "invalid_parameter", "params": {"name": "high", "reason": "order"}}
    assert done["result"] is None
    assert client.get(f"/api/v1/experiments/{done['experimentId']}/output").status_code == 404
    state = client.app.state.lab
    assert not any(state.store._root.rglob("*.png"))  # nothing derived is left behind


# Scenario [SET-04] (docs/testing.md)
def test_validation_errors_are_codes_not_prose(client: TestClient) -> None:
    def code_of(response) -> tuple[int, str]:
        return response.status_code, response.json()["error"]["code"]

    assert code_of(submit(client, "nope", sample="shapes")) == (422, "unknown_operator")
    assert code_of(submit(client, "gaussian_blur", {"ksize": 4}, sample="shapes")) == (422, "invalid_parameter")
    assert code_of(submit(client, "gaussian_blur", {"bogus": 1}, sample="shapes")) == (422, "invalid_parameter")
    assert code_of(submit(client, "identity", sample="does-not-exist")) == (404, "unknown_sample")
    assert code_of(submit(client, "identity", repeats=500, sample="shapes")) == (400, "invalid_request")
    assert code_of(submit(client, "identity", repeats=21, sample="shapes")) == (422, "invalid_parameter")
    assert code_of(submit(client, "identity")) == (400, "invalid_request")  # neither file nor sample
    both = submit(client, "identity", sample="shapes", file=("a.png", b"x", "image/png"))
    assert code_of(both) == (400, "invalid_request")
    assert code_of(submit(client, "video_motion", sample="shapes")) == (415, "unsupported_media_type")
    assert code_of(submit(client, "identity", sample="moving-blob")) == (415, "unsupported_media_type")
    bad_json = client.post("/api/v1/experiments", files={"request": (None, "{not json")})
    assert code_of(bad_json) == (400, "invalid_request")
    assert code_of(client.post("/api/v1/experiments", files={"request": (None, json.dumps({"operator": "x", "extra": 1}))})) == (400, "invalid_request")
    assert code_of(client.post("/api/v1/experiments", json={"operator": "identity"})) == (400, "invalid_request")
    assert code_of(client.get("/api/v1/experiments/not-an-id")) == (404, "not_found")
    assert code_of(client.get("/api/v1/experiments/" + "0" * 32 + "/pixel", params={"x": 1, "y": 1})) == (404, "not_found")
    assert client.get("/api/v1/experiments/" + "0" * 32 + "/pixel").json()["error"]["code"] == "invalid_request"


# Scenario [SEC-07] (docs/testing.md)
def test_hostile_inputs_are_refused_before_any_decode(client: TestClient, png_with_header) -> None:
    huge = submit(client, "identity", file=("a.png", png_with_header(100_000, 100_000), "image/png"))
    assert huge.status_code == 413
    assert huge.json()["error"]["code"] == "dimensions_too_large"
    junk = submit(client, "identity", file=("a.png", b"MZ" + b"\0" * 500, "image/png"))
    assert junk.status_code == 415
    garbage = submit(client, "identity", file=("a.png", b"\x89PNG\r\n\x1a\n" + b"junk" * 50, "image/png"))
    assert garbage.status_code == 422
    assert garbage.json()["error"]["code"] == "corrupt_media"
    assert client.get("/api/v1/experiments").json() == []  # none of them created an experiment


# Scenario [UPL-07] (docs/testing.md)
def test_corrupt_pixels_after_a_valid_header_fail_asynchronously(client: TestClient, png_with_header) -> None:
    created = submit(client, "identity", file=("a.png", png_with_header(4, 4), "image/png"))
    assert created.status_code == 202
    done = wait_for(client, created.json()["experimentId"])
    assert done["status"] == "failed"
    assert done["error"]["code"] == "corrupt_media"


# Scenario [RES-15] (docs/testing.md)
def test_delete_is_idempotent_and_removes_the_files(client: TestClient) -> None:
    done = run_sample(client, "sobel")
    experiment_id = done["experimentId"]
    directory = client.app.state.lab.store._root
    assert any(directory.rglob(f"{experiment_id}/output.png"))
    assert client.delete(f"/api/v1/experiments/{experiment_id}").status_code == 204
    assert client.delete(f"/api/v1/experiments/{experiment_id}").status_code == 204
    assert client.get(f"/api/v1/experiments/{experiment_id}").status_code == 404
    assert not any(directory.rglob(f"{experiment_id}*"))


# Scenario [RES-15] (docs/testing.md)
def test_files_can_be_deleted_after_pixels_were_read_from_the_mapped_array(client: TestClient) -> None:
    """Windows cannot delete a memory-mapped file: the store must release its mapping promptly."""
    done = run_sample(client, "sobel", sample="card-perspective")
    base = f"/api/v1/experiments/{done['experimentId']}"
    assert client.get(f"{base}/pixel", params={"x": 5, "y": 5}).status_code == 200
    assert client.get(f"{base}/histogram").status_code == 200
    assert client.delete(base).status_code == 204
    assert not any(client.app.state.lab.store._root.rglob(f"{done['experimentId']}*"))


# Scenario [PIX-05] (docs/testing.md)
def test_pixel_reads_are_bounds_checked(client: TestClient) -> None:
    done = run_sample(client, "identity", sample="tiny-pattern")
    base = f"/api/v1/experiments/{done['experimentId']}"
    assert client.get(f"{base}/pixel", params={"x": 15, "y": 15}).status_code == 200
    out = client.get(f"{base}/pixel", params={"x": 16, "y": 0})
    assert out.status_code == 422
    assert out.json()["error"]["code"] == "invalid_parameter"
    assert client.get(f"{base}/pixel", params={"x": -1, "y": 0}).status_code == 400
    assert client.get(f"{base}/pixel", params={"x": 0, "y": 0, "layer": "other"}).status_code == 400
    assert client.get(f"{base}/source", params={"frame": 3}).status_code == 200  # frame is ignored for stills


# Scenario [STO-01] (docs/testing.md)
def test_quotas_are_enforced_and_refuse_rather_than_evict(make_client) -> None:
    small = make_client(Settings(workers=1, max_experiments_per_session=2, max_sessions=1))
    run_sample(small, "identity", sample="tiny-pattern")
    run_sample(small, "identity", sample="tiny-pattern")
    third = submit(small, "identity", sample="tiny-pattern")
    assert third.status_code == 429 and third.json()["error"] == {
        "code": "resource_limit", "params": {"what": "experiments", "limit": 2}, "correlationId": third.headers["x-request-id"],
    }  # fmt: skip
    assert len(small.get("/api/v1/experiments").json()) == 2  # nothing was evicted to make room
    stranger = TestClient(small.app, base_url="http://127.0.0.1:8000", headers={"X-Vision-Lab-Client": "web"})
    assert stranger.get("/api/v1/experiments").status_code == 429  # second session refused at capacity


# Scenario [STO-02] (docs/testing.md)
def test_pending_upload_bytes_are_bounded(client: TestClient, monkeypatch) -> None:
    from vision_lab.service import store as store_module

    monkeypatch.setattr(store_module, "MAX_PENDING_PAYLOAD_BYTES", 100)
    response = submit(client, "identity", sample="shapes")
    assert response.status_code == 429
    assert response.json()["error"]["params"]["what"] == "pending_uploads"
    assert client.app.state.lab.store._pending_bytes == 0  # the failed reservation was not leaked


# Scenario [RUN-07] (docs/testing.md)
def test_a_crash_inside_an_operator_becomes_a_sanitised_failure(client: TestClient, monkeypatch, caplog) -> None:
    from vision_lab.core import operators

    spec = operators.get_operator("identity")

    def explode(_img, _params):
        raise RuntimeError(r"secret C:\internal\path should never reach a client")

    monkeypatch.setattr(operators, "_REGISTRY", {**operators.registry(), "identity": type(spec)(**{**spec.__dict__, "run": explode})})
    done = run_sample(client, "identity", sample="tiny-pattern")
    assert done["status"] == "failed"
    assert done["error"] == {"code": "processing_failed", "params": {}}
    assert "secret" not in json.dumps(done)
    assert "experiment crashed" in caplog.text


# Scenario [STO-04] (docs/testing.md)
def test_temp_store_is_removed_at_shutdown(make_client, tmp_path: Path) -> None:
    client = make_client()
    run_sample(client, "identity", sample="tiny-pattern")
    root = client.app.state.lab.store._root
    assert root.exists()
    client.__exit__(None, None, None)
    assert not root.exists()
    client.__enter__()  # keep the fixture teardown symmetrical
