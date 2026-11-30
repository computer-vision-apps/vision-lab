"""Import the real photographs and the real video clip from Wikimedia Commons into samples/.

    python tools/import_real_samples.py            download (cached in .tmp/commons/), verify, process, update
                                                   samples/manifest.json
    python tools/import_real_samples.py --offline  reuse the cached originals only; fail if one is missing

For every file this tool:

1. asks the Commons API for the file page's license, author and SHA-1, and refuses anything that is not CC0, public
   domain or CC BY (no share-alike, no non-commercial), or whose license differs from the one recorded below;
2. downloads the original once and checks it against the SHA-1 pinned below;
3. resizes or crops it, re-encodes it without any metadata (no EXIF, GPS, XMP or ICC profile), and for the video
   trims and scales the clip with OpenCV;
4. writes samples/<id>.<ext> and replaces the matching entry in samples/manifest.json, keeping the synthetic entries.

Commons asks automated clients for a descriptive User-Agent and slows them down with HTTP 429; the requests here are
few, sequential and honour Retry-After.
"""

from __future__ import annotations

import hashlib
import io
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = ROOT / "samples"
CACHE = ROOT / ".tmp" / "commons"
API = "https://commons.wikimedia.org/w/api.php"
USER_AGENT = "vision-lab-sample-importer/2.0 (open-source computer-vision teaching app)"
ALLOWED_LICENSE = re.compile(r"^(CC0|Public domain|CC BY \d\.\d)$")
JPEG_QUALITY = 90
MAX_SAMPLE_BYTES = 2_000_000
ATTEMPTS = 6
MAX_WAIT_SECONDS = 1800


@dataclass(frozen=True)
class Spec:
    id: str
    title: str  # the Commons file page, without the "File:" prefix
    sha1: str  # of the original upload, as Commons reports it
    license: str  # what the file page states; the import stops if it changes
    suggested: dict[str, Any]
    long_side: int | None = 1280  # resize so the longer side is this many pixels (None: keep the size)
    crop: tuple[float, float, float, float] | None = None  # x, y, width, height as fractions, applied first
    frame_seconds: float | None = None  # a still taken from a video at this time
    clip: tuple[float, float] | None = None  # start and length in seconds, for a video sample
    clip_width: int = 480


SPECS: tuple[Spec, ...] = (
    Spec(
        id="letter-uneven-light",
        title="Free vintage handwritten letter texture for layers (2980933249).jpg",
        sha1="e470fed8ea3590892731c148099280d2b33de860",
        license="CC BY 2.0",
        suggested={"operator": "threshold_adaptive", "parameters": {"block_size": 51, "offset": 12}},
    ),
    Spec(
        id="gravel",
        title="Gravel texture.jpg",
        sha1="b0ebcd3f06a51ca84981107e4f279477f04aadf3",
        license="Public domain",
        suggested={"operator": "canny", "parameters": {"low": 50, "high": 150}},
    ),
    Spec(
        id="strawberries-iso12800",
        title="Strawberries ISO denoise test, ISO 12800 photo untouched JPEG from camera.jpg",
        sha1="ce06ad63c155ad95482ac6097d24107e33bb8b79",
        license="CC0",
        suggested={"operator": "median_blur", "parameters": {"ksize": 5}},
        long_side=None,  # cropped at full resolution, so the sensor noise is not averaged away
        crop=(0.25, 0.22, 0.5, 0.5),
    ),
    Spec(
        id="strawberries-iso125",
        title="Strawberries ISO denoise test, ISO 125 photo untouched JPEG from camera.jpg",
        sha1="5bce34f7204e9365ce78ae3dc947032893a482ab",
        license="CC0",
        suggested={"operator": "canny", "parameters": {"low": 50, "high": 150}},
        long_side=None,
        crop=(0.25, 0.22, 0.5, 0.5),
    ),
    Spec(
        id="arcade-lines",
        title="One point perspective.jpg",
        sha1="1e16e0be47ec352e44ba3f8eb49e5deb7e29a8f5",
        license="Public domain",
        suggested={"operator": "hough_lines", "parameters": {}},
    ),
    Spec(
        id="coins",
        title="Coins left on table.jpg",
        sha1="10baca62510cbee5ef187e3eed6cff9399bdde0b",
        license="Public domain",
        suggested={"operator": "hough_circles", "parameters": {  # tuned by hand for coins about 27 px across
            "dp": 1.2, "min_dist": 30, "edge_threshold": 150, "votes": 25, "min_radius": 15, "max_radius": 40,
        }},
        long_side=None,
    ),
    Spec(
        id="chess-boards",
        title="Chess demonstration board.jpg",
        sha1="8d81fdd210ee60d807c19c4b44b54786cf9672ce",
        license="CC BY 4.0",
        suggested={"operator": "perspective", "parameters": {  # the left board's 8 x 8 squares, which are square
            "tl_x": 0.0801, "tl_y": 0.3124, "tr_x": 0.3047, "tr_y": 0.3265, "br_x": 0.3074, "br_y": 0.6694,
            "bl_x": 0.0848, "bl_y": 0.6753, "aspect": 1.0,
        }},
    ),
    Spec(
        id="brick-wall",
        title="Surfaces vertical brick wall closeup view.JPG",
        sha1="80a8ee5652ac28901f94779ac640c5687dce10e1",
        license="CC0",
        suggested={"operator": "keypoints_homography", "parameters": {"outliers": 100}},
    ),
    Spec(
        id="cat",
        title="Tabby cat with blue eyes-3336579.jpg",
        sha1="181ba96777ca30bd43b6d49e1a794ebabc649d3a",
        license="CC0",
        suggested={"operator": "nn_classify", "parameters": {}},
        long_side=960,
    ),
    Spec(
        id="motorway-day",
        title="Berlin Bundesautobahn 100 2026-03-25 mov02.webm",
        sha1="41c586782876ed753e4c7d9d1878036648eb1ebb",
        license="CC0",
        suggested={"operator": "nn_detect", "parameters": {}},
        frame_seconds=3.0,
    ),
    Spec(
        id="motorway-dusk",
        title="Berlin Bundesautobahn 100 2026-03-25 mov03.webm",
        sha1="71ca6c93bebb57b4d1c82f9b0a44318cee6d0468",
        license="CC0",
        suggested={"operator": "threshold_global", "parameters": {"mode": "otsu"}},
        frame_seconds=3.0,
    ),
    Spec(
        id="motorway-clip",
        title="Berlin Bundesautobahn 100 2026-03-25 mov01.webm",
        sha1="6ba97831e62f411bcd270c1b7f187074533cac83",
        license="CC0",
        suggested={"operator": "flow_lucas_kanade", "parameters": {"every_nth": 3}},
        long_side=None,
        clip=(1.0, 8.0),
    ),
)


def _request(url: str) -> bytes:
    for attempt in range(ATTEMPTS):
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})  # ruff: ignore[suspicious-url-open-usage] - fixed https URLs
        try:
            with urllib.request.urlopen(request, timeout=120) as response:  # ruff: ignore[suspicious-url-open-usage]
                return bytes(response.read())
        except urllib.error.HTTPError as error:
            if error.code != 429:  # ruff: ignore[magic-value-comparison] - HTTP "Too Many Requests"
                raise
            wait = min(int(error.headers.get("Retry-After") or 0) or 60 * (attempt + 1), MAX_WAIT_SECONDS)
            print(f"  Commons asked to slow down; waiting {wait} s", file=sys.stderr, flush=True)
            time.sleep(wait + 5)  # waiting less than asked restarts the penalty
    raise RuntimeError(f"gave up after {ATTEMPTS} attempts: {url}")


def _strip_html(text: str | None) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", text or "")).strip()


def file_page(title: str) -> dict[str, Any]:
    """License, author and checksum of one file, read from its Commons file page through the API."""
    query = {
        "action": "query", "titles": f"File:{title}", "prop": "imageinfo", "iiprop": "url|size|mime|sha1|extmetadata",
        "format": "json", "formatversion": "2",
    }  # fmt: skip
    page = json.loads(_request(f"{API}?{urllib.parse.urlencode(query)}"))["query"]["pages"][0]
    info = page["imageinfo"][0]
    meta = info["extmetadata"]

    def value(key: str) -> str:
        return _strip_html(meta.get(key, {}).get("value"))

    return {
        "page": info["descriptionurl"], "url": info["url"], "sha1": info["sha1"], "license": value("LicenseShortName"),
        "licenseUrl": value("LicenseUrl") or None, "author": value("Artist"),
    }  # fmt: skip


def original(spec: Spec, page: dict[str, Any], *, offline: bool) -> Path:
    CACHE.mkdir(parents=True, exist_ok=True)
    path = CACHE / f"{spec.id}{Path(spec.title).suffix.lower()}"
    if not path.exists():
        if offline:
            raise SystemExit(f"{spec.id}: no cached original in {CACHE}; run without --offline")
        path.write_bytes(_request(page["url"]))
        time.sleep(5)
    digest = hashlib.sha1(path.read_bytes(), usedforsecurity=False).hexdigest()  # Commons publishes SHA-1
    expected = spec.sha1 or page["sha1"]
    if digest != expected:
        raise SystemExit(f"{spec.id}: the download does not match the SHA-1 Commons publishes ({digest})")
    return path


def _encode_jpeg(rgb: Image.Image) -> bytes:
    """Re-encode with no metadata at all: Pillow writes EXIF, XMP or ICC data only when asked to."""
    buffer = io.BytesIO()
    rgb.save(buffer, format="JPEG", quality=JPEG_QUALITY, optimize=True, progressive=False, subsampling="4:2:0")
    return buffer.getvalue()


def _shape(picture: Image.Image, spec: Spec) -> Image.Image:
    if spec.crop is not None:
        x, y, w, h = spec.crop
        width, height = picture.size
        picture = picture.crop((round(x * width), round(y * height), round((x + w) * width), round((y + h) * height)))
    if spec.long_side is not None and max(picture.size) > spec.long_side:
        scale = spec.long_side / max(picture.size)
        size = (round(picture.width * scale), round(picture.height * scale))
        picture = picture.resize(size, Image.Resampling.LANCZOS)
    return picture


def still_from_photo(path: Path, spec: Spec) -> bytes:
    with Image.open(path) as opened:
        picture = ImageOps.exif_transpose(opened).convert("RGB")  # honour the camera's rotation, then drop the tag
    return _encode_jpeg(_shape(picture, spec))


def _frames(path: Path) -> tuple[cv2.VideoCapture, float]:
    capture = cv2.VideoCapture(str(path))
    if not capture.isOpened():
        raise SystemExit(f"OpenCV cannot open {path.name}")
    return capture, float(capture.get(cv2.CAP_PROP_FPS)) or 25.0


def still_from_video(path: Path, spec: Spec) -> bytes:
    capture, fps = _frames(path)
    try:
        capture.set(cv2.CAP_PROP_POS_FRAMES, round((spec.frame_seconds or 0.0) * fps))
        ok, frame = capture.read()
    finally:
        capture.release()
    if not ok:
        raise SystemExit(f"{spec.id}: no frame at {spec.frame_seconds} s")
    return _encode_jpeg(_shape(Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)), spec))


def clip_from_video(path: Path, spec: Spec, target: Path) -> tuple[int, int, int, float]:
    """Trim and scale the clip; returns width, height, frame count and frames per second of the result."""
    start, length = spec.clip or (0.0, 8.0)
    capture, fps = _frames(path)
    width = spec.clip_width
    height = round(capture.get(cv2.CAP_PROP_FRAME_HEIGHT) * width / capture.get(cv2.CAP_PROP_FRAME_WIDTH) / 2) * 2
    writer = cv2.VideoWriter(str(target), cv2.VideoWriter.fourcc(*"mp4v"), fps, (width, height))
    count = 0
    try:
        capture.set(cv2.CAP_PROP_POS_FRAMES, round(start * fps))
        while count < round(length * fps):
            ok, frame = capture.read()
            if not ok:
                break
            writer.write(cv2.resize(frame, (width, height), interpolation=cv2.INTER_AREA))
            count += 1
    finally:
        capture.release()
        writer.release()
    return width, height, count, fps


def _size(data: bytes) -> tuple[int, int]:
    decoded = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    return int(decoded.shape[1]), int(decoded.shape[0])


def import_one(spec: Spec, *, offline: bool) -> dict[str, Any]:
    page = file_page(spec.title)
    if not ALLOWED_LICENSE.match(page["license"]) or page["license"] != spec.license:
        raise SystemExit(f"{spec.id}: license on Commons is {page['license']!r}, expected {spec.license!r}")
    source = original(spec, page, offline=offline)
    if spec.clip is not None:
        target = SAMPLES / f"{spec.id}.mp4"
        width, height, frames, fps = clip_from_video(source, spec, target)
        data = target.read_bytes()
        media: dict[str, Any] = {"kind": "video", "width": width, "height": height, "frames": frames,
                                 "fps": round(fps, 3)}  # fmt: skip
        change = f"trimmed to {frames} frames from {spec.clip[0]} s, scaled to {width} px wide, re-encoded (MPEG-4)"
    else:
        data = still_from_video(source, spec) if spec.frame_seconds is not None else still_from_photo(source, spec)
        target = SAMPLES / f"{spec.id}.jpg"
        target.write_bytes(data)
        width, height = _size(data)
        media = {"kind": "image", "width": width, "height": height}
        change = (f"still frame at {spec.frame_seconds} s; " if spec.frame_seconds is not None else "") + (
            "cropped, " if spec.crop else ""
        ) + f"resized to {width} x {height}, re-encoded as JPEG without metadata"
    if len(data) > MAX_SAMPLE_BYTES:
        raise SystemExit(f"{spec.id}: {len(data)} bytes is over the {MAX_SAMPLE_BYTES} byte budget")
    author = page["author"] or "unknown"
    license_url = str(page["licenseUrl"] or page["page"]).replace("http://", "https://", 1)  # CC serves https
    attribution = f"“{spec.title}” by {author}, {page['license']}, via Wikimedia Commons. Changes: {change}."
    return {
        "id": spec.id, "file": target.name, **media, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(),
        "origin": "real", "license": page["license"], "licenseUrl": license_url,
        "author": author, "attribution": attribution, "source": page["page"], "originalSha1": page["sha1"],
        "suggested": spec.suggested,
    }  # fmt: skip


def main(argv: list[str]) -> int:
    offline = "--offline" in argv
    manifest_path = SAMPLES / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    imported = []
    for spec in SPECS:
        print(f"{spec.id} ...", flush=True)
        imported.append(import_one(spec, offline=offline))
    kept = [entry for entry in manifest["samples"] if entry.get("origin", "synthetic") != "real"]
    manifest["samples"] = kept + imported
    manifest["schemaVersion"] = 2
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    for entry in imported:
        print(f"{entry['id']:22s} {entry['kind']:5s} {entry['bytes']:>8d} B  {entry['license']:14s} {entry['author']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
