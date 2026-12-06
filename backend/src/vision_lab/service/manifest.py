"""The reproducible experiment manifest: what ran, on what, with which settings, and how long it took."""

from __future__ import annotations

import os
import platform
import sys
from dataclasses import asdict
from typing import Any

import cv2
import numpy as np

from vision_lab import __version__

MANIFEST_SCHEMA_VERSION = 1
NOTES = [
    "timing.wall_clock_single_machine",
    "timing.cpu_and_rss_are_process_wide",
    "timing.not_camera_fps",
    "measurements.synthetic_or_user_supplied_input",
]


def environment() -> dict[str, Any]:
    return {
        "python": sys.version.split()[0],
        "numpy": np.__version__,
        "opencv": cv2.__version__,
        "platform": platform.platform(),
        "machine": platform.machine(),
        "cpuCount": os.cpu_count(),
    }


def _iso(value: Any) -> str | None:
    return value.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z" if value is not None else None


def _decoded_fields(info: dict[str, Any]) -> dict[str, Any]:
    """What decoding learnt about the input. Its in-memory size is `decodedBytes`: `bytes` is the file's size, the
    same bytes the SHA-256 covers, so a reader can check a file against the manifest."""
    fields = dict(info)
    if "bytes" in fields:
        fields["decodedBytes"] = fields.pop("bytes")
    return fields


def build_manifest(snapshot: dict[str, Any]) -> dict[str, Any]:
    """Assemble the exportable record from an Experiment.snapshot()."""
    spec = snapshot["spec"]
    return {
        "schemaVersion": MANIFEST_SCHEMA_VERSION,
        "kind": "vision-lab-experiment",
        "experimentId": snapshot["id"],
        "createdAtUtc": _iso(snapshot["created_at"]),
        "completedAtUtc": _iso(snapshot["completed_at"]),
        "status": snapshot["status"],
        "app": {"name": "vision-lab", "version": __version__},
        "environment": environment(),
        "input": {
            **_decoded_fields(snapshot["input_info"]),
            "source": spec.input_source,  # the identity fields come last, so nothing decoded can replace them
            "name": spec.input_name,
            "sha256": spec.input_sha256,
            "bytes": spec.input_bytes,
            "kind": spec.kind,
        },
        **({"reference": asdict(spec.reference)} if spec.reference is not None else {}),
        "operator": {"id": spec.operator, "parameters": dict(spec.parameters)},
        "result": {
            "outputArraySha256": snapshot["output_digest"],
            "measurements": snapshot["measurements"],
        },
        "timing": snapshot["timing"],
        "notes": NOTES,
    }
