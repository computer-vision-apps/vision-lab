from __future__ import annotations

import struct
import time
import zlib
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import jwt
import numpy as np
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from fastapi.testclient import TestClient

from vision_lab.api.app import create_app
from vision_lab.config import Limits, Settings
from vision_lab.core.types import Image
from vision_lab.service.profile import ServiceProfile

REPO_ROOT = Path(__file__).resolve().parents[2]
SAMPLES_DIR = REPO_ROOT / "samples"
CLIENT_HEADERS = {"X-Vision-Lab-Client": "web"}


@pytest.fixture
def limits() -> Limits:
    return Limits()


@pytest.fixture
def noise_image() -> Image:
    """Seeded random 37x53 BGR picture: odd sizes expose off-by-one mistakes."""
    return np.random.RandomState(7).randint(0, 256, size=(37, 53, 3)).astype(np.uint8)


@pytest.fixture
def sample_bytes() -> Callable[[str], bytes]:
    def read(name: str) -> bytes:
        return (SAMPLES_DIR / name).read_bytes()

    return read


def _chunk(kind: bytes, payload: bytes) -> bytes:
    body = kind + payload
    return struct.pack(">I", len(payload)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)


@pytest.fixture
def png_with_header() -> Callable[[int, int], bytes]:
    """Build a tiny PNG file whose IHDR *claims* any size. No pixel data is real."""

    def build(width: int, height: int) -> bytes:
        ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
        idat = zlib.compress(b"\x00")
        return b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", idat) + _chunk(b"IEND", b"")

    return build


@pytest.fixture
def make_client() -> Iterator[Callable[..., TestClient]]:
    """Factory for TestClients bound to a loopback host; every client is closed (and the store wiped) after."""
    opened: list[TestClient] = []

    def build(settings: Settings | None = None, **kwargs: Any) -> TestClient:
        app = create_app(settings or Settings(workers=2), **kwargs)
        client = TestClient(app, base_url="http://127.0.0.1:8000", headers=CLIENT_HEADERS)
        client.__enter__()
        opened.append(client)
        return client

    yield build
    for client in opened:
        client.__exit__(None, None, None)


@pytest.fixture
def client(make_client: Callable[..., TestClient]) -> TestClient:
    return make_client()


def wait_for(client: TestClient, experiment_id: str, *, timeout: float = 20.0) -> dict[str, Any]:
    """Poll until the experiment reaches a terminal state (deadline-based, never a fixed sleep)."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        body: dict[str, Any] = client.get(f"/api/v1/experiments/{experiment_id}").json()
        if body["status"] in ("completed", "failed", "cancelled"):
            return body
        time.sleep(0.02)
    raise AssertionError(f"experiment {experiment_id} did not finish within {timeout}s")


def submit(
    client: TestClient, operator: str, parameters: dict[str, Any] | None = None, *, sample: str | None = None,
    file: tuple[str, bytes, str] | None = None, repeats: int = 2,
    reference: tuple[str, bytes, str] | None = None,
) -> Any:  # fmt: skip
    import json

    request: dict[str, Any] = {"operator": operator, "parameters": parameters or {}, "repeats": repeats}
    if sample is not None:
        request["sampleId"] = sample
    files: dict[str, Any] = {"request": (None, json.dumps(request))}  # always multipart, like the web app
    if file is not None:
        files["file"] = file
    if reference is not None:
        files["reference"] = reference
    return client.post("/api/v1/experiments", files=files)


SERVICE_API = "/api/v1/experiments"
SERVICE_ORIGIN = "http://127.0.0.1:8010"
SERVICE_ISSUER = "https://vision-lab-issuer.example"
SERVICE_AUDIENCE = "vision-lab-api"


@pytest.fixture(scope="module")
def signing_key() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture
def service_settings(tmp_path: Path, signing_key: rsa.RSAPrivateKey) -> Settings:
    public = tmp_path / "issuer.pem"
    public.write_bytes(signing_key.public_key().public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo))
    profile = ServiceProfile(SERVICE_ORIGIN, SERVICE_ISSUER, SERVICE_AUDIENCE, public, tmp_path / "service", 256 * 1024**2)
    return Settings(port=8010, service=profile, experiment_ttl_seconds=60, min_free_bytes=0)


def bearer(key: rsa.RSAPrivateKey, subject: str, *, token_type: str = "at+jwt", **claims: Any) -> dict[str, str]:
    issued = int(time.time())
    payload = {
        "iss": SERVICE_ISSUER, "sub": subject, "aud": SERVICE_AUDIENCE, "iat": issued, "exp": issued + 600,
        "client_id": "vision-test-client", "jti": "test-token", **claims,
    }  # fmt: skip
    return {"Authorization": "Bearer " + jwt.encode(payload, key, algorithm="RS256", headers={"typ": token_type})}


@pytest.fixture
def alice(signing_key: rsa.RSAPrivateKey) -> dict[str, str]:
    return bearer(signing_key, "alice")


@pytest.fixture
def bob(signing_key: rsa.RSAPrivateKey) -> dict[str, str]:
    return bearer(signing_key, "bob")
