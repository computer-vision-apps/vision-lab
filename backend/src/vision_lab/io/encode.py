"""Derived pictures leave the system as freshly encoded PNGs, so source metadata never travels."""

from __future__ import annotations

import cv2

from vision_lab.core.types import Image
from vision_lab.errors import ErrorCode, LabError


def encode_png(img: Image) -> bytes:
    ok, buffer = cv2.imencode(".png", img, [cv2.IMWRITE_PNG_COMPRESSION, 3])
    if not ok:
        raise LabError(ErrorCode.PROCESSING_FAILED, stage="encode")
    return bytes(buffer)
