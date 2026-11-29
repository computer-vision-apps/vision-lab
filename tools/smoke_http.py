"""Black-box smoke test of a running Vision Lab server, over real HTTP, with the standard library only.

    python tools/smoke_http.py --base-url http://127.0.0.1:8000

It needs nothing from this repository at run time, so it can check an installed wheel, a container or any
other deployment: health, the web app and its headers, a picture run, an upload, a video run, the manifest
download, delete, and three refusals (no client header, a disguised text file, a foreign Host header).
Waits are deadline-based polls, never fixed sleeps. Exit 0 when every check passes, 1 otherwise.
"""

from __future__ import annotations

import argparse
import http.cookiejar
import json
import sys
import time
import urllib.error
import urllib.request
import uuid
from typing import Any

CLIENT_HEADER = {"X-Vision-Lab-Client": "web"}
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
TIMEOUT_SECONDS = 30
OK, ACCEPTED, NO_CONTENT = 200, 202, 204
RUN_DEADLINE_SECONDS = 90
MAX_BODY_BYTES = 32 * 1024 * 1024


class SmokeFailure(Exception):
    pass


class Client:
    """A tiny HTTP client with a cookie jar, so the anonymous session survives between requests."""

    def __init__(self, base_url: str) -> None:
        self.base = base_url.rstrip("/")
        jar = http.cookiejar.CookieJar()
        self._opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))

    def request(
        self, method: str, path: str, *, body: bytes | None = None, headers: dict[str, str] | None = None
    ) -> tuple[int, dict[str, str], bytes]:
        request = urllib.request.Request(self.base + path, data=body, method=method, headers=headers or {})  # ruff: ignore[suspicious-url-open-usage] - the caller names the server under test
        try:
            with self._opener.open(request, timeout=TIMEOUT_SECONDS) as response:
                return response.status, dict(response.headers.items()), response.read(MAX_BODY_BYTES)
        except urllib.error.HTTPError as error:
            return error.code, dict(error.headers.items()), error.read(MAX_BODY_BYTES)

    def json(self, method: str, path: str, **kwargs: Any) -> tuple[int, Any]:
        status, _, raw = self.request(method, path, **kwargs)
        return status, json.loads(raw) if raw else None


def expect(condition: object, message: str) -> None:
    if not condition:
        raise SmokeFailure(message)


def multipart(request: dict[str, Any], file: bytes | None) -> tuple[bytes, dict[str, str]]:
    boundary = uuid.uuid4().hex
    parts = [
        f'--{boundary}\r\nContent-Disposition: form-data; name="request"\r\n\r\n{json.dumps(request)}\r\n'.encode()
    ]
    if file is not None:
        head = f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="x"\r\n\r\n'
        parts.append(head.encode() + file + b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode())
    return b"".join(parts), {"Content-Type": f"multipart/form-data; boundary={boundary}", **CLIENT_HEADER}


def submit(client: Client, request: dict[str, Any], file: bytes | None = None) -> str:
    body, headers = multipart(request, file)
    status, created = client.json("POST", "/api/v1/experiments", body=body, headers=headers)
    expect(status == ACCEPTED, f"create experiment returned {status}: {created}")
    return str(created["experimentId"])


def wait_until_done(client: Client, experiment_id: str) -> dict[str, Any]:
    deadline = time.monotonic() + RUN_DEADLINE_SECONDS
    while time.monotonic() < deadline:
        _, view = client.json("GET", f"/api/v1/experiments/{experiment_id}")
        if view["status"] in {"completed", "failed", "cancelled"}:
            expect(view["status"] == "completed", f"experiment ended as {view['status']}: {view.get('error')}")
            return dict(view)
        time.sleep(0.05)
    raise SmokeFailure(f"experiment {experiment_id} did not finish within {RUN_DEADLINE_SECONDS}s")


def check_health_and_web(client: Client) -> dict[str, Any]:
    expect(client.json("GET", "/health/live") == (OK, {"status": "ok"}), "liveness failed")
    status, ready = client.json("GET", "/health/ready")
    expect(status == OK and ready["status"] == "ok", f"readiness failed: {ready}")
    _, operators = client.json("GET", "/api/v1/operators")
    _, samples = client.json("GET", "/api/v1/samples")
    expect(len(operators) == ready["operators"] > 0, "operator catalog is empty or disagrees with readiness")
    expect(len(samples) == ready["samples"] > 0, "sample catalog is empty or disagrees with readiness")

    status, headers, page = client.request("GET", "/")
    lowered = {name.lower(): value for name, value in headers.items()}
    expect(status == OK and b'id="root"' in page, "the web app's index page is not being served")
    expect("default-src 'self'" in lowered.get("content-security-policy", ""), "missing Content-Security-Policy")
    expect(lowered.get("x-content-type-options") == "nosniff", "missing X-Content-Type-Options")
    expect("server" not in lowered, "the Server header should not be sent")
    _, model = client.json("GET", "/vision-lab.model.json")
    expect(sorted(model["locales"]) == ["en", "es"], "the content file is missing a language")
    return {"operators": len(operators), "samples": len(samples)}


def check_picture_run(client: Client) -> dict[str, Any]:
    experiment_id = submit(client, {"operator": "canny", "parameters": {"pre_blur": 5}, "sampleId": "lines-noise"})
    view = wait_until_done(client, experiment_id)
    status, _, picture = client.request("GET", f"/api/v1/experiments/{experiment_id}/output")
    expect(status == OK and picture.startswith(PNG_MAGIC), "the derived picture is not a PNG")
    status, pixel = client.json("GET", f"/api/v1/experiments/{experiment_id}/pixel?x=3&y=4")
    expect(status == OK and "gray" in pixel, f"pixel read failed: {pixel}")
    status, headers, raw = client.request("GET", f"/api/v1/experiments/{experiment_id}/manifest")
    manifest = json.loads(raw)
    disposition = {name.lower(): value for name, value in headers.items()}.get("content-disposition", "")
    expect(status == OK and disposition.startswith("attachment;"), "the manifest is not a download")
    expect(manifest["result"]["outputArraySha256"] == view["result"]["outputDigest"], "manifest digest mismatch")

    status, _, _ = client.request("DELETE", f"/api/v1/experiments/{experiment_id}", headers=CLIENT_HEADER)
    gone, _ = client.json("GET", f"/api/v1/experiments/{experiment_id}")
    expect((status, gone) == (NO_CONTENT, 404), f"delete returned {status}, then the experiment answered {gone}")
    return {"version": manifest["app"]["version"], "opencv": manifest["environment"]["opencv"]}


def check_upload_and_video(client: Client) -> dict[str, Any]:
    status, _, shapes = client.request("GET", "/api/v1/samples/shapes/file")
    expect(status == OK and shapes.startswith(PNG_MAGIC), "could not fetch a sample to upload")
    uploaded = wait_until_done(client, submit(client, {"operator": "contours", "parameters": {"invert": True}}, shapes))
    expect(uploaded["input"]["source"] == "upload", "an upload was not recorded as an upload")

    video_id = submit(client, {"operator": "video_motion", "parameters": {"every_nth": 4}, "sampleId": "moving-blob"})
    video = wait_until_done(client, video_id)
    status, _, frame = client.request("GET", f"/api/v1/experiments/{video_id}/output?frame=0")
    expect(status == OK and frame.startswith(PNG_MAGIC), "the first video frame is not a PNG")
    expect(video["frameCount"] > 0, "the video run stored no frames")
    return {"shapesFound": uploaded["result"]["measurements"], "videoFrames": video["frameCount"]}


def check_refusals(client: Client) -> None:
    body, headers = multipart({"operator": "identity", "sampleId": "shapes"}, None)
    without_header = {name: value for name, value in headers.items() if name not in CLIENT_HEADER}
    status, answer = client.json("POST", "/api/v1/experiments", body=body, headers=without_header)
    expect((status, answer["error"]["code"]) == (403, "missing_client_header"), f"no client header: {status} {answer}")

    body, headers = multipart({"operator": "identity"}, b"this is not a picture, whatever its name says")
    status, answer = client.json("POST", "/api/v1/experiments", body=body, headers=headers)
    expect((status, answer["error"]["code"]) == (415, "unsupported_media_type"), f"text upload: {status} {answer}")

    status, answer = client.json("GET", "/api/v1/samples", headers={"Host": "attacker.example"})
    expect((status, answer["error"]["code"]) == (403, "forbidden_origin"), f"foreign Host header: {status} {answer}")


def wait_until_ready(base_url: str, seconds: float) -> None:
    """Poll /health/ready until it answers 200 or the deadline passes (for a server that is still starting)."""
    deadline = time.monotonic() + seconds
    client = Client(base_url)
    while True:
        try:
            if client.request("GET", "/health/ready")[0] == OK:
                return
        except OSError:
            pass  # connection refused while the server starts
        if time.monotonic() >= deadline:
            raise SmokeFailure(f"{base_url} was not ready within {seconds:g}s")
        time.sleep(0.25)


def run(base_url: str) -> dict[str, Any]:
    """Run every check against `base_url` and return what was observed. Raises SmokeFailure on the first miss."""
    client = Client(base_url)
    observed = check_health_and_web(client)
    observed.update(check_picture_run(client))
    observed.update(check_upload_and_video(client))
    check_refusals(client)
    return observed


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--wait-seconds", type=float, default=0, help="wait this long for readiness before testing")
    args = parser.parse_args(argv)
    try:
        if args.wait_seconds > 0:
            wait_until_ready(args.base_url, args.wait_seconds)
        observed = run(args.base_url)
    except (SmokeFailure, OSError, ValueError, KeyError) as error:
        print(f"smoke test FAILED: {type(error).__name__}: {error}", file=sys.stderr)
        return 1
    print(f"smoke test passed: {json.dumps(observed)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
