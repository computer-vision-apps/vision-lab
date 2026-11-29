"""ADR-10 tests with the real signed-token verifier, SQLite, synthetic media, and two principals."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from time import time

import pytest
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from fastapi.testclient import TestClient

from vision_lab.api.app import create_app
from vision_lab.config import Limits, load_settings
from vision_lab.errors import ConfigError
from vision_lab.service.job_database import MIGRATIONS, SCHEMA_VERSION

from .conftest import SERVICE_API as API
from .conftest import SERVICE_AUDIENCE as AUDIENCE
from .conftest import SERVICE_ISSUER as ISSUER
from .conftest import SERVICE_ORIGIN as ORIGIN
from .conftest import bearer, submit, wait_for


# [SVC-01] [SVC-02] [SVC-10] Verified identity, owner selection, cross-owner indistinguishability and physical deletion.
def test_owner_can_read_and_delete_and_second_verified_user_cannot(service_settings, alice, bob) -> None:
    app = create_app(service_settings)
    with (
        TestClient(app, base_url=ORIGIN, headers=alice) as owner,
        closing(TestClient(app, base_url=ORIGIN, headers=bob)) as other,
    ):
        assert other.get(API).json() == []
        response = submit(owner, "identity", sample="tiny-pattern", repeats=1)
        assert response.status_code == 202, response.text
        job = response.headers["Location"]
        job_id = response.json()["experimentId"]
        assert wait_for(owner, job_id)["status"] == "completed"
        assert owner.get(job).json()["input"]["name"] == "tiny-pattern"
        output = owner.get(job + "/output")
        assert output.status_code == 200
        assert output.content.startswith(b"\x89PNG\r\n\x1a\n")
        assert output.headers["Cache-Control"] == "no-store"
        assert owner.get(job + "/manifest").json()["experimentId"] == job_id

        other.headers["X-Owner-Id"] = "alice"
        other.cookies.set("vl_session", "alice")
        for suffix in ("", "/output", "/manifest"):
            denied = other.get(job + suffix, params={"ownerId": "alice"})
            missing = other.get(API + "/" + "0" * 32 + suffix)
            assert denied.status_code == missing.status_code == 404
            assert denied.json()["error"]["code"] == missing.json()["error"]["code"] == "not_found"
        assert other.delete(job, params={"owner": "alice"}).status_code == 404
        assert other.get(API).json() == []
        other_result = submit(other, "identity", sample="tiny-pattern")
        assert other_result.status_code == 202
        assert wait_for(other, other_result.json()["experimentId"])["status"] == "completed"
        assert other.delete(API).status_code == 204
        assert other.get(other_result.headers["Location"] + "/output").status_code == 404

        assert owner.get(job + "/output").content == output.content
        assert owner.delete(job).status_code == 204
        assert owner.get(job).status_code == owner.get(job + "/output").status_code == 404
        assert owner.delete(job).status_code == 404
        assert owner.get(API).json() == []
        assert not (service_settings.service.directory / "artifacts" / job_id).exists()


# [SVC-02] Real multipart upload uses the signed owner and preserves the exact input digest.
def test_verified_upload_uses_real_media_bytes(service_settings, alice, bob, sample_bytes) -> None:
    raw = sample_bytes("tiny-pattern.png")
    with TestClient(create_app(service_settings), base_url=ORIGIN, headers=alice) as client:
        created = submit(client, "grayscale", file=("test.png", raw, "image/png"), repeats=1)
        assert created.status_code == 202, created.text
        job_id = created.json()["experimentId"]
        assert wait_for(client, job_id)["status"] == "completed"
        path = created.headers["Location"]
        manifest = client.get(path + "/manifest").json()
        assert manifest["input"]["sha256"] == hashlib.sha256(raw).hexdigest()
        assert manifest["input"]["bytes"] == len(raw)
        assert client.get(path + "/output").content.startswith(b"\x89PNG")
        assert client.get(path + "/output", headers=bob).status_code == 404


@pytest.mark.parametrize(
    "claims", [{"iss": "https://other.example"}, {"aud": "other"}, {"exp": 1}, {"iat": 4_000_000_000},
               {"sub": ""}, {"sub": None}, {"nbf": 4_000_000_000}, {"client_id": None}],
)
def test_invalid_claims_are_denied(service_settings, signing_key, claims) -> None:
    with TestClient(create_app(service_settings), base_url=ORIGIN) as client:
        response = client.get(API, headers=bearer(signing_key, "alice", **claims))
        assert response.status_code == 401
        assert response.headers["WWW-Authenticate"] == "Bearer"


# [SVC-01] [SVC-03]
def test_access_token_and_ingress_are_required(service_settings, signing_key, alice) -> None:
    foreign_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    with TestClient(create_app(service_settings), base_url=ORIGIN) as client:
        assert client.get("/health/live").status_code == client.get("/health/ready").status_code == 200
        assert client.get("/").status_code == 404
        for headers in (
            {}, {"Cookie": "vl_session=alice"}, {"Authorization": "Bearer malformed"},
            {"Authorization": "Basic vulnerable"}, bearer(foreign_key, "alice"),
            bearer(signing_key, "alice", token_type="JWT"),
        ):
            assert client.get(API, headers=headers).status_code == 401
            assert client.post(API, headers=headers, content=b"bad multipart").status_code == 401
        for headers in (
            {"Host": "localhost:8010"}, {"Origin": "https://evil.example"},
            {"Forwarded": "host=127.0.0.1:8010"}, {"X-Forwarded-For": "127.0.0.1"}, {"Sec-Fetch-Site": "cross-site"},
        ):
            assert client.get(API, headers={**alice, **headers}).status_code == 403
        repeated = [("Authorization", alice["Authorization"])] * 2
        assert client.get(API, headers=repeated).status_code == 401
        assert client.get(API, headers={**alice, "Origin": ORIGIN}).status_code == 200
        too_big = str(Limits().max_body_bytes + 1)
        assert client.post(API, headers={**alice, "Content-Length": too_big}).status_code == 413
        response = client.post(API, headers=alice, files={"request": (None, '{"owner":"alice","operator":"identity"}')})
        assert response.status_code == 400


# [SVC-04] Concurrent retries use the same row, without cross-owner collisions.
def test_idempotency_is_owner_scoped_and_bound_to_input(service_settings, alice, bob) -> None:
    client_headers = {**alice, "Idempotency-Key": "replay.1"}
    with TestClient(create_app(service_settings), base_url=ORIGIN, headers=client_headers) as client:
        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(lambda _: submit(client, "identity", sample="tiny-pattern"), range(2)))
        one, two = responses
        assert one.status_code == two.status_code == 202
        assert one.headers["Location"] == two.headers["Location"]
        assert submit(client, "identity", sample="shapes").status_code == 409
        request = {"request": (None, json.dumps({"operator": "identity", "sampleId": "tiny-pattern"}))}
        three = client.post(API, headers=bob, files=request)
        assert three.status_code == 202
        assert three.headers["Location"] != one.headers["Location"]
        assert len(client.get(API).json()) == len(client.get(API, headers=bob).json()) == 1
        assert client.post(API, headers={"Idempotency-Key": "!"}, files=request).status_code == 400


# [SVC-05] Per-owner count and byte caps. Limits never evict an existing result.
def test_quota_keeps_other_owners_available(service_settings, alice, bob) -> None:
    settings = replace(service_settings, max_experiments_per_session=1)
    with TestClient(create_app(settings), base_url=ORIGIN, headers=alice) as client:
        first = submit(client, "identity", sample="tiny-pattern")
        assert wait_for(client, first.json()["experimentId"])["status"] == "completed"
        assert submit(client, "identity", sample="tiny-pattern").status_code == 429
        assert client.get(first.headers["Location"] + "/output").status_code == 200
        client.headers.update(bob)
        assert submit(client, "identity", sample="tiny-pattern").status_code == 202
    assert settings.service is not None
    byte_settings = replace(settings, service=replace(settings.service, owner_bytes=100, directory=settings.service.directory / "byte-test"))
    with TestClient(create_app(byte_settings), base_url=ORIGIN, headers=alice) as client:
        attempt = submit(client, "identity", sample="tiny-pattern")
        failure = wait_for(client, attempt.json()["experimentId"])
        assert failure["status"] == "failed"
        assert failure["error"] == {"code": "resource_limit", "params": {"what": "storage", "limit": 100}}
        assert client.get(attempt.headers["Location"] + "/output").status_code == 404


# [SVC-06] Simulate a dropped connection after part of a multipart stream was received.
@pytest.mark.parametrize("failure", ["disconnect", "limit"])
def test_aborted_upload_releases_slots_and_creates_no_record(service_settings, alice, monkeypatch, failure) -> None:
    from vision_lab.service import service_workers

    limits = replace(Limits(), max_image_bytes=16_384, max_video_bytes=16_384)
    settings = replace(service_settings, limits=limits)
    monkeypatch.setattr(service_workers, "MAX_PENDING_PAYLOAD_BYTES", limits.max_body_bytes)
    app = create_app(settings)
    with TestClient(app, base_url=ORIGIN, headers=alice) as client:
        async def send_aborted_request() -> int:
            messages = []
            part = (
                b'--boundary\r\nContent-Disposition: form-data; name="file"; filename="test.png"\r\n'
                b'Content-Type: image/png\r\n\r\n' + b"x" * 8192
            )
            final = (
                {"type": "http.disconnect"} if failure == "disconnect"
                else {"type": "http.request", "body": b"x" * limits.max_body_bytes, "more_body": False}
            )
            stream = iter([{"type": "http.request", "body": part, "more_body": True}, final])

            async def receive():  # ruff: ignore[unused-async] - ASGI receive is asynchronous
                return next(stream)

            async def send(message):  # ruff: ignore[unused-async] - ASGI send is asynchronous
                messages.append(message)

            await app(
                {
                    "type": "http", "http_version": "1.1", "scheme": "http", "method": "POST",
                    "root_path": "", "path": API, "query_string": b"", "headers": [
                        (b"host", b"127.0.0.1:8010"),
                        (b"authorization", alice["Authorization"].encode()),
                        (b"content-type", b"multipart/form-data; boundary=boundary"),
                    ],
                },
                receive, send,
            )
            return messages[0]["status"]

        assert client.portal.call(send_aborted_request) == (400 if failure == "disconnect" else 413)
        assert client.get(API).json() == []
        assert submit(client, "identity", sample="tiny-pattern").status_code == 202


# [SVC-07] Expiry uses the completion time and does not refresh on a read.
def test_ttl_and_restart_keep_only_live_results(service_settings, alice) -> None:
    now = [1_800_000_000.0]
    with TestClient(create_app(service_settings, clock=lambda: now[0]), base_url=ORIGIN, headers=alice) as client:
        run = submit(client, "identity", sample="tiny-pattern")
        assert wait_for(client, run.json()["experimentId"])["status"] == "completed"
        path = run.headers["Location"]
        png = client.get(path + "/output").content
    with TestClient(create_app(service_settings, clock=lambda: now[0]), base_url=ORIGIN, headers=alice) as client:
        now[0] += 59
        assert client.get(path + "/output").content == png
        now[0] += 1
        assert client.get(path + "/output").status_code == 404
        assert client.get(API).json() == []
        client.app.state.service.store.sweep()
        assert list(client.app.state.service.store.root.iterdir()) == []


# [SVC-08] Empty schema is exercised by the API tests. This copy starts at v1.
def test_v1_upgrade_and_single_instance(service_settings, alice) -> None:
    root = service_settings.service.directory
    root.mkdir()
    with sqlite3.connect(root / "jobs.sqlite3") as db:
        db.executescript(MIGRATIONS[0] + "PRAGMA user_version=1;")
        db.execute(
            "INSERT INTO jobs (id, owner, status, spec, created) VALUES (?, 'fixture', 'queued', '{}', ?)",
            ("a" * 32, time()),
        )
    db.close()
    with TestClient(create_app(service_settings), base_url=ORIGIN, headers=alice) as client:
        store = client.app.state.service.store
        assert store.db.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
        assert store.db.execute("SELECT status FROM jobs WHERE owner='fixture'").fetchone()[0] == "failed"
        with pytest.raises(ConfigError, match="exclusively"), TestClient(create_app(service_settings), base_url=ORIGIN):
            pytest.fail("second process acquired the data directory")
        assert submit(client, "identity", sample="tiny-pattern").status_code == 202


def test_configured_service_is_explicit_and_fails_closed(tmp_path, service_settings) -> None:
    env = {
        "VISION_LAB_MODE": "service",
        "VISION_LAB_PORT": "8010",
        "VISION_LAB_PUBLIC_ORIGIN": ORIGIN,
        "VISION_LAB_ALLOWED_HOST": "127.0.0.1:8010",
        "VISION_LAB_TRUSTED_PROXY": "none",
        "VISION_LAB_OIDC_ISSUER": ISSUER,
        "VISION_LAB_OIDC_AUDIENCE": AUDIENCE,
        "VISION_LAB_OIDC_PUBLIC_KEY": str(service_settings.service.public_key),
        "VISION_LAB_DATA_DIR": str(service_settings.service.directory),
    }
    assert load_settings(env, tmp_path).service == service_settings.service
    assert load_settings({**env, "VISION_LAB_MODE": "local"}, tmp_path).service is None
    for name in ("PUBLIC_ORIGIN", "ALLOWED_HOST", "TRUSTED_PROXY", "OIDC_PUBLIC_KEY", "OIDC_AUDIENCE", "DATA_DIR"):
        with pytest.raises(ConfigError):
            load_settings({**env, "VISION_LAB_" + name: ""}, tmp_path)
    for key, value in (
        ("MODE", "anything"), ("BIND_SCOPE", "container"), ("OIDC_ISSUER", "http://example.test"),
        ("OIDC_ISSUER", "https://["), ("OWNER_BYTES", "many"), ("OWNER_BYTES", "0"),
    ):
        with pytest.raises(ConfigError):
            load_settings({**env, "VISION_LAB_" + key: value}, tmp_path)
    service_settings.service.public_key.write_bytes(b"wrong")
    with pytest.raises(ConfigError, match="cannot load"):
        create_app(service_settings)
    invalid_public = ec.generate_private_key(ec.SECP256R1()).public_key()
    service_settings.service.public_key.write_bytes(invalid_public.public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo))
    with pytest.raises(ConfigError, match="RSA"):
        create_app(service_settings)
