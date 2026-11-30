"""Assemble the README animation from the frames tools/capture_docs.mjs saved.

    python tools/make_gif.py .tmp/gif-frames docs/screenshots/vision-lab.gif

Frames are shown in name order, each for FRAME_MS milliseconds (the last one longer), scaled to WIDTH pixels and
reduced to one shared 128-colour palette so the file stays small. Refuses to write a file larger than 5 MB.
"""

from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image

WIDTH = 880
FRAME_MS = 1600
LAST_FRAME_MS = 3500
MAX_BYTES = 5 * 1024 * 1024


def main(argv: list[str]) -> int:
    frames_dir, target = Path(argv[1]), Path(argv[2])
    paths = sorted(frames_dir.glob("frame-*.png"))
    if not paths:
        raise SystemExit(f"no frames in {frames_dir}")
    frames = []
    for path in paths:
        with Image.open(path) as opened:
            picture = opened.convert("RGB")
        height = round(picture.height * WIDTH / picture.width)
        frames.append(picture.resize((WIDTH, height), Image.Resampling.LANCZOS))
    palette = frames[-1].quantize(colors=128, method=Image.Quantize.MEDIANCUT)
    quantized = [frame.quantize(palette=palette, dither=Image.Dither.NONE) for frame in frames]
    durations = [FRAME_MS] * (len(quantized) - 1) + [LAST_FRAME_MS]
    quantized[0].save(target, save_all=True, append_images=quantized[1:], duration=durations, loop=0, optimize=True)
    size = target.stat().st_size
    if size > MAX_BYTES:
        target.unlink()
        raise SystemExit(f"the animation is {size} bytes, over the {MAX_BYTES} byte budget")
    print(f"wrote {target}: {len(quantized)} frames, {size} bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
