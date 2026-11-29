"""Identify uploads by their leading bytes. File names and Content-Type are never trusted."""

from __future__ import annotations

from typing import Literal

Format = Literal["png", "jpeg", "mp4", "webm"]
MediaKind = Literal["image", "video"]

_MIN_FTYP_BYTES = 12  # 4-byte size, 'ftyp', then a 4-byte brand
_PNG = b"\x89PNG\r\n\x1a\n"
_JPEG = b"\xff\xd8\xff"
_EBML = b"\x1a\x45\xdf\xa3"
_WEBM_DOCTYPE = b"\x42\x82\x84webm"  # EBML DocType element (id 0x4282, 4-byte string) saying "webm"


def sniff_format(head: bytes) -> Format | None:
    """Return the allow-listed format that `head` (the first ~64 bytes) matches, else None."""
    if head.startswith(_PNG):
        return "png"
    if head.startswith(_JPEG):
        return "jpeg"
    if len(head) >= _MIN_FTYP_BYTES and head[4:8] == b"ftyp":
        return "mp4"
    if head.startswith(_EBML) and _WEBM_DOCTYPE in head[:64]:  # Matroska shares the EBML magic
        return "webm"
    return None


def media_kind(fmt: Format) -> MediaKind:
    return "image" if fmt in {"png", "jpeg"} else "video"
