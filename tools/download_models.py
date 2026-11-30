"""Download the pretrained models listed in models/register.json and check every file's SHA-256.

    python tools/download_models.py                 into models/ (or VISION_LAB_MODELS_DIR when set)
    python tools/download_models.py --dir PATH      into another folder
    python tools/download_models.py --check         verify what is already there; download nothing

A file is written under a temporary name and moved into place only after its size and SHA-256 match the register, so
an interrupted or tampered download never looks like a usable model. Weights are never committed to the repository.
The label list is the `LABELS_IMAGENET_1K` string in OpenCV Zoo's mobilenet.py: the file is hash-checked, the string
is cut out as text, and nothing from it is executed.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
REGISTER = ROOT / "models" / "register.json"
USER_AGENT = "vision-lab-model-download/1.0"
MAX_BYTES = 64 * 1024 * 1024  # no model in the register is near this; a larger answer is refused while streaming


def _fetch(url: str) -> bytes:
    if not url.startswith("https://"):
        raise SystemExit(f"refusing a non-HTTPS URL: {url}")
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})  # ruff: ignore[suspicious-url-open-usage] - https only, checked
    chunks, total = [], 0
    with urllib.request.urlopen(request, timeout=120) as response:  # ruff: ignore[suspicious-url-open-usage]
        while block := response.read(1 << 20):
            total += len(block)
            if total > MAX_BYTES:
                raise SystemExit(f"{url} is larger than {MAX_BYTES} bytes")
            chunks.append(block)
    return b"".join(chunks)


def _extract(source: bytes, name: str) -> bytes:
    match = re.search(rf"{name} = '''(.*?)'''", source.decode("utf-8"), re.DOTALL)
    if match is None:
        raise SystemExit(f"{name} not found in the downloaded file")
    lines = [line for line in match.group(1).splitlines() if line.strip()]
    return ("\n".join(lines) + "\n").encode("utf-8")


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _matches(path: Path, entry: dict[str, Any]) -> bool:
    return path.is_file() and path.stat().st_size == entry["bytes"] and _sha256(path.read_bytes()) == entry["sha256"]


def fetch_entry(entry: dict[str, Any], directory: Path) -> str:
    target = directory / entry["file"]
    if _matches(target, entry):
        return "already present"
    data = _fetch(entry["url"])
    if "extract" in entry:
        if _sha256(data) != entry["urlSha256"]:
            raise SystemExit(f"{entry['id']}: the source file's SHA-256 does not match the register")
        data = _extract(data, entry["extract"])
    if len(data) != entry["bytes"] or _sha256(data) != entry["sha256"]:
        raise SystemExit(f"{entry['id']}: SHA-256 {_sha256(data)} does not match the register; nothing was written")
    temporary = target.with_name(target.name + ".part")
    temporary.write_bytes(data)
    os.replace(temporary, target)
    return f"downloaded {len(data)} bytes"


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Download and verify the models for the neural-network lesson.")
    parser.add_argument("--dir", type=Path, help="target folder (default: VISION_LAB_MODELS_DIR or models/)")
    parser.add_argument("--check", action="store_true", help="only verify files that are already there")
    args = parser.parse_args(argv)
    directory = args.dir or Path(os.environ.get("VISION_LAB_MODELS_DIR") or ROOT / "models")
    directory.mkdir(parents=True, exist_ok=True)
    entries = json.loads(REGISTER.read_text(encoding="utf-8"))["models"]
    failures = 0
    for entry in entries:
        if args.check:
            ok = _matches(directory / entry["file"], entry)
            failures += not ok
            print(f"{entry['id']:16s} {'ok' if ok else 'MISSING OR CHANGED'}")
        else:
            print(f"{entry['id']:16s} {fetch_entry(entry, directory)}  ({entry['license']})")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
