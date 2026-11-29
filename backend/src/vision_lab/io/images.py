"""Safe image decoding: classify, bound the header dimensions, only then decode."""

from __future__ import annotations

import io

import cv2
import numpy as np
from PIL import Image as PilImage
from PIL import UnidentifiedImageError

from vision_lab.config import Limits
from vision_lab.core.cvtypes import u8
from vision_lab.core.types import Image
from vision_lab.errors import ErrorCode, LabError
from vision_lab.io.sniff import media_kind, sniff_format


def check_upload_head(data: bytes, limits: Limits) -> tuple[str, str]:
    """Cheap pre-decode checks on the whole upload. Returns (format, kind) or raises LabError."""
    fmt = sniff_format(data[:64])
    if fmt is None:
        raise LabError(ErrorCode.UNSUPPORTED_MEDIA_TYPE)
    kind = media_kind(fmt)
    cap = limits.max_image_bytes if kind == "image" else limits.max_video_bytes
    if len(data) > cap:
        raise LabError(ErrorCode.PAYLOAD_TOO_LARGE, limit=cap)
    return fmt, kind


def probe_image_size(data: bytes, limits: Limits) -> tuple[int, int]:
    """Read width/height from the file header only (no pixel decode) and enforce the limits."""
    try:
        with PilImage.open(io.BytesIO(data)) as handle:
            width, height = handle.size
    except PilImage.DecompressionBombError as exc:
        raise LabError(ErrorCode.DIMENSIONS_TOO_LARGE, limit=limits.max_image_pixels) from exc
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError) as exc:
        raise LabError(ErrorCode.CORRUPT_MEDIA) from exc
    if max(width, height) > limits.max_image_side or width * height > limits.max_image_pixels:
        raise LabError(ErrorCode.DIMENSIONS_TOO_LARGE, width=width, height=height)
    return width, height


def decode_image(data: bytes, limits: Limits) -> Image:
    """Decode an allow-listed PNG/JPEG into 8-bit BGR. Oversize inputs fail before OpenCV sees them."""
    fmt, kind = check_upload_head(data, limits)
    if kind != "image":
        raise LabError(ErrorCode.UNSUPPORTED_MEDIA_TYPE, format=fmt)
    width, height = probe_image_size(data, limits)
    decoded = cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_COLOR)
    if decoded is None or decoded.shape[:2] != (height, width):
        raise LabError(ErrorCode.CORRUPT_MEDIA)
    return u8(decoded)
