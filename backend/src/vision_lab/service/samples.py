"""The committed sample fixtures. Startup refuses to run if any file does not match its checksum."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cv2

from vision_lab.core.cvtypes import u8
from vision_lab.core.types import JsonValue
from vision_lab.errors import ConfigError, ErrorCode, LabError
from vision_lab.io.encode import encode_png

_SAFE_NAME = re.compile(r"[a-z0-9][a-z0-9.-]*")


@dataclass(frozen=True)
class Sample:
    id: str
    file: Path
    kind: str
    width: int
    height: int
    frames: int | None
    fps: float | None
    size: int
    sha256: str
    license: str
    source: str
    suggested: dict[str, JsonValue]


class SampleCatalog:
    def __init__(self, samples: dict[str, Sample]) -> None:
        self._samples = samples

    @classmethod
    def load(cls, directory: Path) -> SampleCatalog:
        try:
            manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
            entries: list[dict[str, Any]] = manifest["samples"]
            samples = {entry["id"]: cls._verify(directory, entry) for entry in entries}
        except ConfigError:
            raise  # already says which sample is wrong; ConfigError is a ValueError, so it must not be re-wrapped
        except (OSError, KeyError, TypeError, ValueError) as exc:
            raise ConfigError(f"sample manifest unusable: {type(exc).__name__}") from exc
        return cls(samples)

    @staticmethod
    def _verify(directory: Path, entry: dict[str, Any]) -> Sample:
        name = str(entry["file"])
        if not _SAFE_NAME.fullmatch(name):
            raise ConfigError(f"unsafe sample file name: {name[:40]}")
        path = directory / name
        data = path.read_bytes()
        if len(data) != entry["bytes"] or hashlib.sha256(data).hexdigest() != entry["sha256"]:
            raise ConfigError(f"sample {entry['id']} does not match its recorded checksum")
        return Sample(
            id=str(entry["id"]), file=path, kind=str(entry["kind"]), width=int(entry["width"]),
            height=int(entry["height"]), frames=entry.get("frames"), fps=entry.get("fps"), size=len(data),
            sha256=str(entry["sha256"]), license=str(entry["license"]), source=str(entry["source"]),
            suggested=dict(entry["suggested"]),
        )  # fmt: skip

    def all(self) -> list[Sample]:
        return list(self._samples.values())

    def get(self, sample_id: str) -> Sample:
        sample = self._samples.get(sample_id)
        if sample is None:
            raise LabError(ErrorCode.UNKNOWN_SAMPLE)
        return sample

    def read(self, sample_id: str) -> bytes:
        return self.get(sample_id).file.read_bytes()

    def preview_png(self, sample_id: str) -> bytes:
        """PNG thumbnail source: the image itself, or the first frame of a video."""
        sample = self.get(sample_id)
        if sample.kind == "image":
            return sample.file.read_bytes()
        capture = cv2.VideoCapture(str(sample.file))
        try:
            ok, frame = capture.read()
        finally:
            capture.release()
        if not ok:
            raise LabError(ErrorCode.UNSUPPORTED_CODEC)
        return encode_png(u8(frame))
