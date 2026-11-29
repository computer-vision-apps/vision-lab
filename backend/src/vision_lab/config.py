"""Runtime configuration, read from real environment variables only (never from a .env file)."""

from __future__ import annotations

import ipaddress
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from vision_lab.assets import AssetLocations, discover
from vision_lab.errors import ConfigError
from vision_lab.logging_setup import LOG_FORMATS, LOG_LEVELS, LogFormat
from vision_lab.service.profile import ServiceProfile, service_profile

PREFIX = "VISION_LAB_"
LOOPBACK_NAMES = frozenset({"localhost", "127.0.0.1", "::1"})
MIB = 1024 * 1024

BindScope = Literal["loopback", "container"]


@dataclass(frozen=True)
class Limits:
    """Bounds enforced while streaming input and again before any expensive decode."""

    max_image_bytes: int = 10 * MIB
    max_video_bytes: int = 25 * MIB
    max_image_side: int = 4096
    max_image_pixels: int = 16_000_000
    max_video_side: int = 960
    max_video_seconds: float = 10.0
    max_video_frames: int = 300
    max_stored_frames: int = 90
    max_timing_repeats: int = 20
    max_experiment_bytes: int = 128 * MIB
    max_store_bytes: int = 1024 * MIB

    @property
    def max_body_bytes(self) -> int:
        """Largest request body any route accepts: biggest media plus multipart overhead."""
        return max(self.max_image_bytes, self.max_video_bytes) + 64 * 1024


@dataclass(frozen=True)
class Settings:
    host: str = "127.0.0.1"
    port: int = 8000
    bind_scope: BindScope = "loopback"
    service: ServiceProfile | None = None
    max_sessions: int = 20
    max_experiments_per_session: int = 12
    experiment_ttl_seconds: int = 1800
    workers: int = 2
    min_free_bytes: int = 256 * MIB  # readiness fails when less than this is free where files are written
    log_format: LogFormat = "text"
    metrics: bool = False  # expose GET /metrics (counts and sizes only; see service/metrics.py)
    log_level: str = "INFO"
    static_dir: Path | None = None  # None: API only
    samples_dir: Path | None = None  # None: the default location found by vision_lab.assets
    limits: Limits = field(default_factory=Limits)


def _int(env: Mapping[str, str], name: str, default: int, *, low: int, high: int) -> int:
    raw = env.get(PREFIX + name)
    if raw is None:
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ConfigError(f"{PREFIX}{name} must be an integer") from exc
    if not low <= value <= high:
        raise ConfigError(f"{PREFIX}{name} must be between {low} and {high}")
    return value


def _choice(env: Mapping[str, str], name: str, default: str, allowed: tuple[str, ...]) -> str:
    """One of a fixed set of words (case-insensitive). An empty or unknown value stops start-up."""
    raw = env.get(PREFIX + name)
    if raw is None:
        return default
    value = raw.strip().lower()
    for candidate in allowed:
        if candidate.lower() == value:
            return candidate
    raise ConfigError(f"{PREFIX}{name} must be one of: {', '.join(allowed)}")


def _is_loopback(host: str) -> bool:
    if host in LOOPBACK_NAMES:
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _bind(env: Mapping[str, str]) -> tuple[str, BindScope]:
    """The listen address. Only loopback is accepted unless the operator states the process is in a container.

    `VISION_LAB_BIND_SCOPE=container` exists because a container's published port reaches the process on a
    non-loopback interface. It moves the network boundary to the publish address (`127.0.0.1:8000:8000`), so
    it is an explicit opt-in and never a default. See ADR-11.
    """
    scope = env.get(PREFIX + "BIND_SCOPE", "loopback").strip()
    host = env.get(PREFIX + "HOST", "127.0.0.1").strip()
    if scope == "loopback":
        if not _is_loopback(host):
            raise ConfigError(f"{PREFIX}HOST must be a loopback address (127.0.0.1, localhost or ::1)")
        return host, "loopback"
    if scope != "container":
        raise ConfigError(f"{PREFIX}BIND_SCOPE must be loopback or container")
    try:
        ipaddress.ip_address(host)
    except ValueError as exc:
        raise ConfigError(f"{PREFIX}HOST must be an IP address when {PREFIX}BIND_SCOPE is container") from exc
    return host, "container"


def _directory(env: Mapping[str, str], name: str, base: Path, *, marker: str, default: Path | None) -> Path | None:
    """An explicitly configured directory must exist and hold `marker`; otherwise the default applies."""
    raw = env.get(PREFIX + name, "").strip()
    if not raw:
        return default
    candidate = Path(raw)
    if not candidate.is_absolute():
        candidate = base / candidate
    if not (candidate / marker).is_file():
        raise ConfigError(f"{PREFIX}{name} must be a directory that contains {marker}")
    return candidate.resolve()


def _limits(env: Mapping[str, str]) -> Limits:
    base = Limits()
    return Limits(
        max_image_bytes=_int(env, "MAX_IMAGE_BYTES", base.max_image_bytes, low=1024, high=256 * MIB),
        max_video_bytes=_int(env, "MAX_VIDEO_BYTES", base.max_video_bytes, low=1024, high=512 * MIB),
        max_image_side=_int(env, "MAX_IMAGE_SIDE", base.max_image_side, low=16, high=16384),
        max_image_pixels=_int(env, "MAX_IMAGE_PIXELS", base.max_image_pixels, low=256, high=100_000_000),
        max_video_side=_int(env, "MAX_VIDEO_SIDE", base.max_video_side, low=16, high=4096),
        max_video_seconds=float(_int(env, "MAX_VIDEO_SECONDS", int(base.max_video_seconds), low=1, high=60)),
        max_video_frames=_int(env, "MAX_VIDEO_FRAMES", base.max_video_frames, low=2, high=3000),
        max_stored_frames=base.max_stored_frames,
        max_timing_repeats=base.max_timing_repeats,
        max_experiment_bytes=base.max_experiment_bytes,
        max_store_bytes=base.max_store_bytes,
    )


def load_settings(env: Mapping[str, str], base: Path, found: AssetLocations | None = None) -> Settings:
    """Build validated settings or raise ConfigError.

    `base` resolves relative paths in the environment (the working directory). `found` holds the default
    asset locations; it is discovered from the installed package or the source checkout when not given.
    """
    defaults = found if found is not None else discover()
    host, scope = _bind(env)
    port = _int(env, "PORT", 8000, low=1, high=65535)
    return Settings(
        service=service_profile(env, host=host, port=port, scope=scope),
        host=host,
        port=port,
        bind_scope=scope,
        max_sessions=_int(env, "MAX_SESSIONS", 20, low=1, high=1000),
        max_experiments_per_session=_int(env, "MAX_EXPERIMENTS_PER_SESSION", 12, low=1, high=200),
        experiment_ttl_seconds=_int(env, "EXPERIMENT_TTL_SECONDS", 1800, low=10, high=86400),
        workers=_int(env, "WORKERS", 2, low=1, high=8),
        min_free_bytes=_int(env, "MIN_FREE_BYTES", 256 * MIB, low=0, high=2**40),
        log_format=_choice(env, "LOG_FORMAT", "text", LOG_FORMATS),  # type: ignore[arg-type]
        log_level=_choice(env, "LOG_LEVEL", "INFO", LOG_LEVELS),
        metrics=_choice(env, "METRICS", "off", ("on", "off")) == "on",
        static_dir=_directory(env, "STATIC_DIR", base, marker="index.html", default=defaults.web),
        samples_dir=_directory(env, "SAMPLES_DIR", base, marker="manifest.json", default=defaults.samples),
        limits=_limits(env),
    )
