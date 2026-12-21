# Vision Lab

[![ci](https://github.com/computer-vision-apps/vision-lab/actions/workflows/ci.yml/badge.svg)](https://github.com/computer-vision-apps/vision-lab/actions/workflows/ci.yml)
[![dependency-audit](https://github.com/computer-vision-apps/vision-lab/actions/workflows/audit.yml/badge.svg)](https://github.com/computer-vision-apps/vision-lab/actions/workflows/audit.yml)

A workbench for developers learning computer vision: open a real photo or a short clip, run an operation, read any
pixel, and compare hand-written NumPy code with OpenCV, from classic filters to a first neural network.

![Vision Lab straightening a photographed chessboard, then classifying a photo of a cat](docs/screenshots/vision-lab.gif)

*The running app on two real photos: a chessboard straightened with a homography, then a cat named by MobileNetV2.*

[Quick start](#quick-start) · [Measured results](#results) · [Limitations](#limitations)

## What you can do

- **Open** 11 real photos and a traffic clip, synthetic pictures whose right answer is known, or your own files.
- **Run** 25 operations: blurs, edges, thresholds, morphology, contours, perspective, Hough lines and circles, keypoint
  matching with RANSAC, optical flow, background subtraction, image classification and object detection.
- **Align** two photos of the same flat scene, or compare a generated view with its known answer.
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

From a fresh clone in PowerShell on Windows 11:

```powershell
git clone --branch v3/fixes https://github.com/computer-vision-apps/vision-lab.git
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

The published `v3/fixes` ref at `86c45e9` contains separate-photo alignment. For that lesson, open the ISO
12800 strawberry photo, select **Keypoints and homography**, then choose `samples/strawberries-iso125.jpg`
as the second photo. **Run** shows whether the fit found enough agreeing matches.

In the current local build, **Upload a picture or video** focuses the file picker from the top of Gallery.
Vision Lab checks whether the server is local or a public demo before offering the picker and before sending a
file. If the mode check fails, use **Retry server mode**. When only the samples fail to load, **Try again**
reloads the sample list independently. The public demo warning stays visible while the mode is verified.
For a first lesson, choose **Start with shapes**, then **Find the shapes**. The result outlines the circle,
rectangle and triangle. Change the zoom and choose Source or Result to inspect the same pixel, and download
the manifest from the input details or Results. Operations are grouped by task, with advanced choices marked.
The classifier's ranked scores describe the model's learned labels. Gravel at 55% for “dung beetle” is an example
of a confident-looking score for the wrong subject.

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

Measured on 2026-12-02 with `node tools/run-python.mjs tools/evaluate_lessons.py 5` on Windows 11, AMD Ryzen 7 7840HS.
The input set is 11 gallery photos and a 200-frame, 480 × 270 traffic clip at 25 source fps. Video medians use five
sequential passes of 67 kept frames per operation. [Full measurements and timing definitions](docs/evidence/lessons.md).

| What | Result |
|---|---|
| NumPy vs. OpenCV, 11 photos | Grayscale and 3 × 3 kernel identical on 11/11. Resize differed by at most 1 gray level. |
| Homography on 11 generated views | Four-point DLT within 0.00001 px of OpenCV. With 200 added wrong pairs per view, corner error was at most 3.3 px for RANSAC and 306–671 px for least squares. |
| Matching separate photos, two example pairs | 281/295 matches supported the strawberry pair. The strawberry-and-cat pair had four matches and was refused. |
| MobileNetV2, selected results from 11 photos | Gravel → “dung beetle” 55.0%. Cat → “tiger cat” 63.9%. Strawberry exposures → “strawberry” 90.4% and 99.6%. |
| YOLOX-Nano, 11 photos | Motorway by day produced 7 boxes after NMS. NumPy and OpenCV kept the same boxes on 11/11 photos. |
| Optical flow, Lucas–Kanade / Farnebäck | Operator medians 417 / 35.8 kept fps. Full offline pass medians 322 / 34.9 kept fps including decode. Median process CPU time 1.00 / 2.45 s per pass. |
| Lucas–Kanade, 40% darker from frame 60 | Median matching error 2.45 → 26.15. At the change, 91 of 137 previously tracked points were lost. |

## Limitations

- The photos lack independent reference labels for classification, detection and alignment accuracy.
- Separate-photo alignment works best with overlap and a flat scene. Repeating patterns can mislead the match.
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

[Test commands, coverage and manual checks](docs/testing.md).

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
