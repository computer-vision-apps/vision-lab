"""M1: uploads are classified by bytes, bounded before decode, and never trusted by name."""

from __future__ import annotations

import cv2
import numpy as np
import pytest

from vision_lab.config import Limits
from vision_lab.errors import ErrorCode, LabError
from vision_lab.io import images
from vision_lab.io.encode import encode_png
from vision_lab.io.sniff import media_kind, sniff_format


def code_of(call, *args) -> ErrorCode:
    with pytest.raises(LabError) as caught:
        call(*args)
    return caught.value.code


# Scenario [UPL-06] (docs/test-scenarios.md)
def test_sniffing_identifies_allow_listed_formats(sample_bytes) -> None:
    assert sniff_format(sample_bytes("shapes.png")[:64]) == "png"
    assert sniff_format(sample_bytes("moving-blob.mp4")[:64]) == "mp4"
    assert sniff_format(sample_bytes("moving-blob-webm.webm")[:64]) == "webm"
    ok, jpeg = cv2.imencode(".jpg", np.zeros((8, 8, 3), np.uint8))
    assert ok
    assert sniff_format(bytes(jpeg[:64])) == "jpeg"
    assert [media_kind(f) for f in ("png", "jpeg", "mp4", "webm")] == ["image", "image", "video", "video"]


# Scenario [UPL-06] (docs/test-scenarios.md)
@pytest.mark.parametrize(
    "head",
    [b"", b"GIF89a" + b"\0" * 20, b"MZ\x90\x00" + b"\0" * 20, b"<svg xmlns=...>",
     b"\x1a\x45\xdf\xa3" + b"\x42\x82\x88matroska" + b"\0" * 40,  # Matroska shares the EBML magic but is not WebM
     b"\x1a\x45\xdf\xa3 the word webm alone is not enough" + b"\0" * 20,
     b"\0\0\0\x18ftyp"],  # an 'ftyp' box needs more than 8 bytes before it is believed
)  # fmt: skip
def test_unknown_or_unsafe_heads_are_refused(head: bytes) -> None:
    assert sniff_format(head) is None


# Scenario [UPL-06] (docs/test-scenarios.md)
def test_file_name_and_content_type_play_no_part(sample_bytes, limits: Limits) -> None:
    # decode_image takes only bytes: a PNG is a PNG whatever it was called.
    assert images.decode_image(sample_bytes("shapes.png"), limits).shape == (240, 320, 3)
    assert code_of(images.decode_image, b"MZ" + b"\0" * 100, limits) is ErrorCode.UNSUPPORTED_MEDIA_TYPE


# Scenario [SEC-07] (docs/test-scenarios.md)
def test_video_bytes_are_not_images(sample_bytes, limits: Limits) -> None:
    assert code_of(images.decode_image, sample_bytes("moving-blob.mp4"), limits) is ErrorCode.UNSUPPORTED_MEDIA_TYPE


# Scenario [SEC-06] (docs/test-scenarios.md)
def test_byte_cap_is_enforced_per_kind(sample_bytes) -> None:
    tiny = Limits(max_image_bytes=1024)
    assert code_of(images.decode_image, sample_bytes("lines-noise.png"), tiny) is ErrorCode.PAYLOAD_TOO_LARGE
    assert images.check_upload_head(sample_bytes("moving-blob.mp4"), tiny) == ("mp4", "video")
    assert code_of(images.check_upload_head, sample_bytes("moving-blob.mp4"), Limits(max_video_bytes=1024)) is (
        ErrorCode.PAYLOAD_TOO_LARGE
    )


@pytest.fixture
def forbid_decode(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("cv2.imdecode must not run for rejected input")

    monkeypatch.setattr(images.cv2, "imdecode", boom)


# Scenario [SEC-07] (docs/test-scenarios.md)
@pytest.mark.parametrize(("w", "h"), [(100_000, 100_000), (5000, 10), (10, 5000), (4001, 4000)])
def test_oversized_dimensions_are_rejected_from_the_header_before_decode(
    png_with_header, limits: Limits, forbid_decode: None, w: int, h: int
) -> None:
    assert code_of(images.decode_image, png_with_header(w, h), limits) is ErrorCode.DIMENSIONS_TOO_LARGE


# Scenario [SEC-07] (docs/test-scenarios.md)
def test_exactly_at_the_pixel_limit_passes_the_header_check(png_with_header, limits: Limits) -> None:
    assert images.probe_image_size(png_with_header(4000, 4000), limits) == (4000, 4000)  # 16,000,000 px: allowed
    assert images.probe_image_size(png_with_header(4096, 3906), limits) == (4096, 3906)


# Scenario [UPL-07] (docs/test-scenarios.md)
def test_corrupt_images_fail_cleanly(sample_bytes, limits: Limits) -> None:
    real = sample_bytes("shapes.png")
    assert code_of(images.decode_image, real[:8] + b"garbage" * 20, limits) is ErrorCode.CORRUPT_MEDIA
    assert code_of(images.decode_image, real[: len(real) // 2], limits) is ErrorCode.CORRUPT_MEDIA
    assert code_of(images.decode_image, b"\xff\xd8\xff\xe0" + b"\0" * 40, limits) is ErrorCode.CORRUPT_MEDIA


# Scenario [UPL-07] (docs/test-scenarios.md)
def test_pixel_decode_failure_after_a_valid_header_is_corrupt(png_with_header, limits: Limits) -> None:
    # The header says 4x4 but the pixel stream is one byte long: header probing passes, decoding fails.
    assert code_of(images.decode_image, png_with_header(4, 4), limits) is ErrorCode.CORRUPT_MEDIA


# Scenario [UPL-08] (docs/test-scenarios.md)
def test_jpeg_alpha_and_grey_inputs_become_bgr(limits: Limits) -> None:
    ok, jpeg = cv2.imencode(".jpg", np.full((20, 30, 3), 90, np.uint8))
    assert ok
    assert images.decode_image(bytes(jpeg), limits).shape == (20, 30, 3)
    gray_png = encode_png(np.full((6, 7), 33, np.uint8))
    decoded = images.decode_image(gray_png, limits)
    assert decoded.shape == (6, 7, 3)
    assert decoded.dtype == np.uint8
    assert int(decoded[0, 0, 0]) == 33
    rgba = np.zeros((5, 5, 4), np.uint8)
    rgba[..., 2] = 255
    rgba[..., 3] = 255
    ok, rgba_png = cv2.imencode(".png", rgba)
    assert ok
    assert images.decode_image(bytes(rgba_png), limits).shape == (5, 5, 3)


# Scenario [UPL-08] (docs/test-scenarios.md)
def test_exif_and_text_metadata_do_not_survive_output() -> None:
    """Derived output is a fresh encode: nothing from the source file is copied across."""
    data = encode_png(np.zeros((4, 4, 3), np.uint8))
    assert b"Exif" not in data
    assert b"tEXt" not in data
    assert b"GPS" not in data
    assert data.startswith(b"\x89PNG")
