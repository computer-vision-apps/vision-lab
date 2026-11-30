"""Operator-controlled trust and storage configuration for the loopback resource server.

Frozen: the multi-user service is kept working and tested but gets no new features (docs/runbook.md, section 10).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from vision_lab.errors import ConfigError


@dataclass(frozen=True)
class ServiceProfile:
    origin: str
    issuer: str
    audience: str
    public_key: Path
    directory: Path
    owner_bytes: int


def service_profile(env: Mapping[str, str], *, host: str, port: int, scope: str) -> ServiceProfile | None:
    mode = env.get("VISION_LAB_MODE", "local")
    names = ("PUBLIC_ORIGIN", "ALLOWED_HOST", "TRUSTED_PROXY", "OIDC_ISSUER", "OIDC_AUDIENCE",
             "OIDC_PUBLIC_KEY", "DATA_DIR", "OWNER_BYTES")
    origin, allowed, proxy, issuer, audience, key, directory, budget = (
        env.get("VISION_LAB_" + name, "").strip() for name in names
    )
    if mode in {"local", "demo"}:
        return None
    if mode != "service" or scope != "loopback":
        raise ConfigError("service requires loopback bind scope and mode must be local, demo or service")
    authority = f"[{host}]:{port}" if ":" in host else f"{host}:{port}"
    if origin != "http://" + authority or allowed != authority or proxy != "none":
        raise ConfigError("service needs an exact loopback PUBLIC_ORIGIN, ALLOWED_HOST and TRUSTED_PROXY=none")
    try:
        location = urlsplit(issuer)
        limit = int(budget or 256 * 1024**2)
    except ValueError as exc:
        raise ConfigError("invalid OIDC_ISSUER or OWNER_BYTES") from exc
    if (
        location.scheme != "https" or not location.hostname or location.username is not None
        or location.query or location.fragment
    ):
        raise ConfigError("configure an HTTPS OIDC issuer identifier")
    if not audience or not Path(key).is_file() or not directory or not Path(directory).is_absolute():
        raise ConfigError("service requires OIDC_AUDIENCE, OIDC_PUBLIC_KEY and an absolute private DATA_DIR")
    if not 1 <= limit <= 1024**3:
        raise ConfigError("OWNER_BYTES must be between 1 byte and 1 GiB")
    return ServiceProfile(origin, issuer, audience, Path(key), Path(directory), limit)
