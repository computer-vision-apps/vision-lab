"""M2: the HTTP boundary refuses rebinding, cross-site calls, oversized streams and duplicate cookies."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from vision_lab.config import Limits, Settings

from .conftest import submit, wait_for

BASE = "http://127.0.0.1:8000"


def bare(client: TestClient) -> TestClient:
    """A client for the same app that sends no default headers at all (like a script or another site)."""
    return TestClient(client.app, base_url=BASE)


def code(response) -> str:
    return response.json()["error"]["code"]


# Scenario [SEC-01] (docs/test-scenarios.md)
@pytest.mark.parametrize("host", ["evil.example", "127.0.0.1.evil.example", "192.168.1.5:8000", "0.0.0.0:8000", ""])
def test_non_loopback_host_headers_are_refused(client: TestClient, host: str) -> None:
    response = client.get("/health/live", headers={"Host": host})
    assert response.status_code == 403
    assert code(response) == "forbidden_origin"


# Scenario [SEC-01] (docs/test-scenarios.md)
@pytest.mark.parametrize("host", ["127.0.0.1:8000", "localhost:5173", "[::1]:8000", "127.0.0.2"])
def test_loopback_host_headers_are_accepted(client: TestClient, host: str) -> None:
    assert client.get("/health/live", headers={"Host": host}).status_code == 200


# Scenario [SEC-02] (docs/test-scenarios.md)
def test_cross_site_requests_are_refused_for_reads_too(client: TestClient) -> None:
    assert client.get("/api/v1/samples", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
    for allowed in ("same-origin", "same-site", "none"):
        assert client.get("/api/v1/samples", headers={"Sec-Fetch-Site": allowed}).status_code == 200
    # A browser without Fetch Metadata still names a foreign page in Origin (QA probe over a real socket, 2026-11-18)
    for foreign in ("https://evil.example", "null", "http://127.0.0.1:9999"):
        refused = client.get("/api/v1/experiments", headers={"Origin": foreign})
        assert refused.status_code == 403 and code(refused) == "forbidden_origin", foreign
    assert client.get("/api/v1/experiments", headers={"Origin": BASE}).status_code == 200


# Scenario [SEC-02] (docs/test-scenarios.md)
def test_unsafe_methods_need_the_client_header_and_a_same_origin_origin(client: TestClient) -> None:
    anonymous = bare(client)
    missing = anonymous.delete("/api/v1/experiments/" + "0" * 32)
    assert missing.status_code == 403
    assert code(missing) == "missing_client_header"
    assert anonymous.get("/api/v1/samples").status_code == 200  # safe methods need no header
    wrong = {"X-Vision-Lab-Client": "web"}
    for origin in ("https://evil.example", "null", "http://127.0.0.1:9999", "http://localhost:8000"):
        refused = anonymous.delete("/api/v1/experiments/" + "0" * 32, headers={**wrong, "Origin": origin})
        assert refused.status_code == 403 and code(refused) == "forbidden_origin", origin
    ok = anonymous.delete("/api/v1/experiments/" + "0" * 32, headers={**wrong, "Origin": BASE})
    assert ok.status_code == 204
    other_header_value = anonymous.delete("/api/v1/experiments/" + "0" * 32, headers={"X-Vision-Lab-Client": "nope"})
    assert other_header_value.status_code == 403


# Scenario [SEC-03] (docs/test-scenarios.md)
def test_every_response_carries_hardening_headers_even_errors(client: TestClient) -> None:
    for response in (
        client.get("/health/live"),
        client.get("/api/v1/nope"),
        client.get("/health/live", headers={"Host": "evil.example"}),
        bare(client).post("/api/v1/experiments"),
    ):
        headers = response.headers
        assert "default-src 'self'" in headers["content-security-policy"]
        assert "frame-ancestors 'none'" in headers["content-security-policy"]
        assert "'unsafe-inline'" not in headers["content-security-policy"]
        assert headers["x-content-type-options"] == "nosniff"
        assert headers["referrer-policy"] == "no-referrer"
        assert "camera=()" in headers["permissions-policy"]
        assert headers["cross-origin-opener-policy"] == "same-origin"
        assert headers["x-request-id"]
    assert client.get("/api/v1/operators").headers["cache-control"] == "no-store"


# Scenario [SEC-03] (docs/test-scenarios.md)
def test_correlation_ids_are_accepted_when_well_formed_and_replaced_otherwise(client: TestClient) -> None:
    assert client.get("/health/live", headers={"X-Request-ID": "abcd-1234-efgh"}).headers["x-request-id"] == "abcd-1234-efgh"
    forged = client.get("/health/live", headers={"X-Request-ID": "x\r\ninjected: 1"})
    assert len(forged.headers["x-request-id"]) == 32
    missing = client.get("/api/v1/experiments/zzz")
    assert missing.json()["error"]["correlationId"] == missing.headers["x-request-id"]


# Scenario [SEC-04] (docs/test-scenarios.md)
def test_session_cookie_is_httponly_samesite_strict_and_secure_only_over_https(make_client) -> None:
    response = make_client().get("/api/v1/experiments")
    cookie = response.headers["set-cookie"].lower()
    assert "vl_session=" in cookie
    assert "httponly" in cookie
    assert "samesite=strict" in cookie
    assert "path=/" in cookie
    assert "secure" not in cookie
    secure_client = TestClient(make_client().app, base_url="https://127.0.0.1:8000", headers={"X-Vision-Lab-Client": "web"})
    assert "secure" in secure_client.get("/api/v1/experiments").headers["set-cookie"].lower()


# Scenario [SEC-04] (docs/test-scenarios.md)
def test_duplicate_session_cookies_are_rejected_and_unknown_tokens_get_a_fresh_session(client: TestClient) -> None:
    anonymous = bare(client)
    duplicated = anonymous.get("/api/v1/experiments", headers=[("Cookie", "vl_session=a"), ("Cookie", "vl_session=b")])
    assert duplicated.status_code == 400
    assert code(duplicated) == "invalid_request"
    same_header = anonymous.get("/api/v1/experiments", headers={"Cookie": "vl_session=a; vl_session=b"})
    assert same_header.status_code == 400
    forged = anonymous.get("/api/v1/experiments", headers={"Cookie": "vl_session=guess"})
    assert forged.status_code == 200
    assert forged.json() == []
    assert "vl_session=" in forged.headers["set-cookie"]
    assert "guess" not in forged.headers["set-cookie"]


# Scenario [SEC-06] (docs/test-scenarios.md)
def test_declared_oversize_bodies_are_refused_early(make_client) -> None:
    client = make_client(Settings(limits=Limits(max_image_bytes=2048, max_video_bytes=2048)))
    big = submit(client, "identity", file=("a.png", b"\x89PNG" + b"0" * 200_000, "image/png"))
    assert big.status_code == 413
    assert code(big) == "payload_too_large"
    assert big.json()["error"]["params"]["limit"] == 2048 + 64 * 1024
    assert client.get("/api/v1/experiments").json() == []


# Scenario [SEC-06] (docs/test-scenarios.md)
def test_undeclared_streams_are_cut_off_at_the_limit_not_after(make_client) -> None:
    """No Content-Length (chunked): the byte count on the stream itself must stop the upload."""
    # TestClient would read the whole generator before calling the app, so drive the ASGI app directly
    # with a receive() that hands out chunks lazily and counts how many the server actually pulled.
    import asyncio

    client = make_client(Settings(limits=Limits(max_image_bytes=2048, max_video_bytes=2048)))
    head = b'--b\r\nContent-Disposition: form-data; name="file"; filename="a.png"\r\nContent-Type: image/png\r\n\r\n'
    pulled = 0
    sent: list[dict] = []

    async def receive() -> dict:  # ruff: ignore[unused-async] - ASGI requires coroutines
        nonlocal pulled
        pulled += 1
        if pulled == 1:
            return {"type": "http.request", "body": head, "more_body": True}
        return {"type": "http.request", "body": b"A" * 1024, "more_body": pulled < 10_000}  # ~10 MB on offer

    async def send(message: dict) -> None:  # ruff: ignore[unused-async] - ASGI requires coroutines
        sent.append(message)

    scope = {
        "type": "http", "method": "POST", "path": "/api/v1/experiments", "raw_path": b"/api/v1/experiments",
        "query_string": b"", "root_path": "", "scheme": "http", "http_version": "1.1", "server": ("127.0.0.1", 8000),
        "client": ("127.0.0.1", 50000), "state": {},
        "headers": [
            (b"host", b"127.0.0.1:8000"), (b"x-vision-lab-client", b"web"),
            (b"content-type", b"multipart/form-data; boundary=b"),  # note: no content-length
        ],
    }  # fmt: skip
    asyncio.run(client.app(scope, receive, send))
    start = next(m for m in sent if m["type"] == "http.response.start")
    assert start["status"] == 413
    assert pulled < 200  # the ~67 KB limit was reached after ~66 chunks; the remaining ~9,900 were never read


# Scenario [SEC-08] (docs/test-scenarios.md)
def test_unexpected_exceptions_become_sanitised_500s(client: TestClient) -> None:
    def boom() -> None:
        raise RuntimeError(r"leak: C:\Users\someone\secret")

    client.app.add_api_route("/api/v1/boom", boom)
    response = client.get("/api/v1/boom")
    assert response.status_code == 500
    assert code(response) == "internal_error"
    assert "leak" not in response.text
    assert "someone" not in response.text
    assert "default-src 'self'" in response.headers["content-security-policy"]


# Scenario [SEC-08] (docs/test-scenarios.md)
def test_access_log_has_no_query_cookie_or_body(client: TestClient, caplog) -> None:
    caplog.set_level("INFO", logger="vision_lab.http")
    client.get("/api/v1/samples?token=hunter2", headers={"Cookie": "vl_session=topsecret"})
    text = caplog.text
    assert "GET /api/v1/samples -> 200" in text
    assert "hunter2" not in text
    assert "topsecret" not in text


# Scenario [SEC-03] (docs/test-scenarios.md)
def test_static_web_app_is_served_with_deliberate_caching(make_client, tmp_path: Path) -> None:
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<!doctype html><title>x</title>", encoding="utf-8")
    (dist / "vision-lab.model.json").write_text("{}", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("outside the web root", encoding="utf-8")
    client = make_client(Settings(static_dir=dist))
    index = client.get("/")
    assert index.status_code == 200
    assert "<title>x</title>" in index.text
    assert "content-security-policy" in index.headers
    assert client.get("/vision-lab.model.json").headers["cache-control"] == "no-cache"
    for attempt in ("/../secret.txt", "/%2e%2e/secret.txt", "/..%2fsecret.txt", "/nope.js"):
        assert client.get(attempt).status_code == 404, attempt
    assert code(client.get("/nope.js")) == "not_found"


# Scenario [STO-03] (docs/test-scenarios.md)
def test_experiments_expire_on_the_injected_clock_and_free_their_files(make_client) -> None:
    now = [1000.0]
    client = make_client(Settings(workers=1, experiment_ttl_seconds=10), clock=lambda: now[0])
    done = wait_for(client, submit(client, "identity", sample="tiny-pattern").json()["experimentId"])
    store = client.app.state.lab.store
    assert any(store._root.rglob(f"{done['experimentId']}*"))
    now[0] += 9
    assert client.get(f"/api/v1/experiments/{done['experimentId']}").status_code == 200  # touching renews it
    now[0] += 11
    assert client.get("/api/v1/experiments").json() == []  # purged by the next request
    assert not any(store._root.rglob(f"{done['experimentId']}*"))
    now[0] += 11
    store.purge_expired()
    assert store._sessions == {} or all(not s.experiments for s in store._sessions.values())
