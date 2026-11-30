# Vision Lab

[![ci](https://github.com/computer-vision-apps/vision-lab/actions/workflows/ci.yml/badge.svg)](https://github.com/computer-vision-apps/vision-lab/actions/workflows/ci.yml)
[![dependency-audit](https://github.com/computer-vision-apps/vision-lab/actions/workflows/audit.yml/badge.svg)](https://github.com/computer-vision-apps/vision-lab/actions/workflows/audit.yml)

A workbench for developers learning computer vision: open a real photo or a short clip, run an operation, read any
pixel, and compare hand-written NumPy code with OpenCV, from classic filters to a first neural network.

![Vision Lab straightening a photographed chessboard, then classifying a photo of a cat](docs/screenshots/vision-lab.gif)

*The running app on two real photos: a chessboard straightened with a homography, then a cat named by MobileNetV2.*

## What you can do

- **Open** 11 real photos and a traffic clip, synthetic pictures whose right answer is known, or your own files.
- **Run** 25 operations: blurs, edges, thresholds, morphology, contours, perspective, Hough lines and circles, keypoint
  matching with RANSAC, optical flow, background subtraction, image classification and object detection.
- **Read** any pixel's values and its neighbourhood, in the source and the result.
- **Compare** hand-written NumPy (grayscale, resize, 3 × 3 convolution, four-point homography, IoU and NMS) with
  OpenCV, with the difference measured on every run.
- **Step** through video frames, with processing speed kept apart from the clip's frame rate.
- **Keep** a manifest of each run: input hash, settings, versions and timings. Use it in English or Spanish, in the
  browser or from the command line.

## Platforms and download

Developed and tested on Windows 11 (Python 3.13, Node 22, Microsoft Edge); the container runs on Linux (tested in
WSL2). macOS and Linux source runs are not tested. There is no published release or download yet: run it from source
or build the container.

## Quick start

From a fresh clone, in PowerShell (tested on 2026-11-29 on Windows 11):

```powershell
git clone https://github.com/computer-vision-apps/vision-lab.git
cd vision-lab
python -m venv .venv
.venv\Scripts\python -m pip install --require-hashes -r backend/requirements-build.lock.txt -r backend/requirements-dev.lock.txt
.venv\Scripts\python -m pip install --no-deps --no-build-isolation -e backend
npm ci
npm run build
.venv\Scripts\python tools/download_models.py     # the two models for the neural-network lesson, 18 MB
npm run serve                                     # then open http://127.0.0.1:8000
```

On macOS or Linux use `.venv/bin/python` (not tested). With Docker instead: `docker compose up --build vision-lab`.
From the command line: `.venv\Scripts\vision-lab run --op hough_lines --in samples/arcade-lines.jpg --out lines.png`.

## How it works

```mermaid
flowchart LR
  A["Browser: React app"] -->|"run request"| B["FastAPI server"]
  B --> C["Checks: size, type, settings, demo limits"]
  C --> D["Worker thread"]
  D --> E["Operator: NumPy, OpenCV or onnxruntime"]
  E --> F[("Result files, deleted after 30 minutes")]
  F -->|"pictures, pixels, numbers, manifest"| A
```

The browser sends an operation, its settings and a picture to a Python server on the same machine. The server checks
the file's real type and size before decoding it, then runs the operation on a worker thread and times it. Every
operation is a plain Python function, so the same code runs in the app, on the command line and in the tests. Results
are temporary files; nothing is kept after 30 minutes without use or after a restart. Details:
[architecture](docs/architecture.md).

## Results

Measured on the 11 real photos and the real clip on 2026-11-30 (UTC) with `python tools/evaluate_lessons.py 5`: AMD
Ryzen 7 7840HS laptop, Windows 11, Python 3.13, OpenCV 4.14, onnxruntime 1.32, one run at a time, median of 5.

| What | Result |
|---|---|
| NumPy against OpenCV: grayscale and 3 × 3 kernel | identical on all 11 photos |
| NumPy against OpenCV: bilinear resize | at most 1 gray level apart |
| Hand-written four-point DLT against OpenCV | within 0.00001 px on all 11 photos |
| Homography with 200 wrong pairs added: RANSAC / least squares | corner error at most 3.3 px / 306 to 671 px |
| MobileNetV2: cat; strawberries at ISO 12800 and ISO 125 | "tiger cat" 64%; "strawberry" 90% and 99.6% |
| YOLOX-Nano: motorway photo | 7 objects after NMS; hand-written NMS kept the same boxes as OpenCV on every photo |
| Optical flow on the 25 fps clip (480 × 270): Lucas–Kanade / Farnebäck | 641 / 46 frames per second |
| Lucas–Kanade when the exposure drops 40% | matching error 2.4 → 26; 91 of 137 points lost |

Full tables, including the synthetic samples: [docs/evidence/lessons.md](docs/evidence/lessons.md).

## Limitations

- Real photos have no single right answer, so their numbers show behaviour, not accuracy.
- The keypoint lesson builds its second view from the first with a known homography: no parallax or real lighting
  change between two photos.
- The neural-network lesson needs its models downloaded first (the container includes them).
- Timings come from one laptop. Screen readers, phones, Firefox and Safari have not been tested.
- The public demo's limits are per server process.
- The Spanish text has not been reviewed by a native speaker.

## Releases and CI

| Event | What runs | Status |
|---|---|---|
| Push to `main`, pull request | `.github/workflows/ci.yml`: gates, wheel, container, browser tests | the `ci` badge |
| Weekly, on demand | `.github/workflows/audit.yml`: dependency advisories | the `dependency-audit` badge |
| Release, deploy | none | no release is published; deploying the demo is described in [deploy.md](docs/deploy.md) |

## Development and tests

```powershell
npm run check                                   # types, lint, web and backend tests with coverage, build, scans
node tools/check.mjs --e2e --audit --package    # plus browser tests in Edge, dependency audit, wheel install test
npm run dev                                     # with `npm run api` in another terminal: hot reload on port 5173
```

How the tests are organised, and every behaviour they promise: [docs/testing.md](docs/testing.md).

## Project layout

```
backend/src/vision_lab/   core/ (operators)  io/  service/  api/  analysis/  models.py  cli.py
backend/tests/            pytest
src/                      React app: api/  lab/  content/  features/  components/  styles/
public/                   vision-lab.model.json (every sentence, English and Spanish)
samples/                  synthetic and real samples, manifest.json
models/                   register.json (the models are downloaded, never committed)
exercises/                five algorithms to write yourself and a failure to debug (not run in CI)
tools/                    sample import, model download, evaluation, checks, packaging, screenshots
deploy/, compose.yaml     the public demo behind Caddy
docs/                     user guide, architecture, testing, deploy, runbook, learning notes, measured results
```

## Documentation

[User guide](docs/user-guide.md) · [Architecture](docs/architecture.md) · [Testing](docs/testing.md) ·
[Deploying the demo](docs/deploy.md) · [Runbook](docs/runbook.md) · [Learning notes](docs/learning.md) ·
[Exercises](exercises/README.md) · [Measured results](docs/evidence/lessons.md) · [Contributing](CONTRIBUTING.md) ·
[Security](SECURITY.md) · [Changelog](CHANGELOG.md)

## License and credits

The code is under the [MIT license](LICENSE). The real samples come from Wikimedia Commons; each was resized and
re-encoded without metadata ([samples/manifest.json](samples/manifest.json) holds the full attribution):

| Sample | Author | License |
|---|---|---|
| [Handwritten letter](https://commons.wikimedia.org/wiki/File:Free_vintage_handwritten_letter_texture_for_layers_%282980933249%29.jpg) | Pink Sherbet Photography | CC BY 2.0 |
| [Chessboards](https://commons.wikimedia.org/wiki/File:Chess_demonstration_board.jpg) | Chessboart | CC BY 4.0 |
| [Strawberries at ISO 12800](https://commons.wikimedia.org/wiki/File:Strawberries_ISO_denoise_test,_ISO_12800_photo_untouched_JPEG_from_camera.jpg) and [ISO 125](https://commons.wikimedia.org/wiki/File:Strawberries_ISO_denoise_test,_ISO_125_photo_untouched_JPEG_from_camera.jpg) | Alexis Jazz | CC0 |
| [Brick wall](https://commons.wikimedia.org/wiki/File:Surfaces_vertical_brick_wall_closeup_view.JPG) | Tomwsulcer | CC0 |
| [Tabby cat](https://commons.wikimedia.org/wiki/File:Tabby_cat_with_blue_eyes-3336579.jpg) | AdinaVoicu | CC0 |
| Motorway clip and stills ([1](https://commons.wikimedia.org/wiki/File:Berlin_Bundesautobahn_100_2026-03-25_mov01.webm), [2](https://commons.wikimedia.org/wiki/File:Berlin_Bundesautobahn_100_2026-03-25_mov02.webm), [3](https://commons.wikimedia.org/wiki/File:Berlin_Bundesautobahn_100_2026-03-25_mov03.webm)) | LarsMueller | CC0 |
| [Gravel](https://commons.wikimedia.org/wiki/File:Gravel_texture.jpg), [arcade](https://commons.wikimedia.org/wiki/File:One_point_perspective.jpg), [coins](https://commons.wikimedia.org/wiki/File:Coins_left_on_table.jpg) | Titus Tscharntke, Laitche, miguesmart | public domain |

Models (downloaded, not committed; [models/register.json](models/register.json)): MobileNetV2 and the ImageNet class
names from the [OpenCV Zoo](https://huggingface.co/opencv/image_classification_mobilenet) (Apache-2.0); YOLOX-Nano
from [Megvii's YOLOX](https://github.com/Megvii-BaseDetection/YOLOX) (Apache-2.0), whose COCO class names are built in.
Libraries keep their own licenses: [docs/evidence/licenses.md](docs/evidence/licenses.md).
