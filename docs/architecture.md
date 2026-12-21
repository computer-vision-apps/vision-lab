# Vision Lab architecture

For engineers who will change the code. What the app does for its users is in the [user guide](user-guide.md); how it
is tested is in [testing.md](testing.md); how to put it online is in [deploy.md](deploy.md).

## Contents

1. [Scope](#1-scope)
2. [Overview](#2-overview)
3. [Components](#3-components)
4. [Data flow](#4-data-flow)
5. [API reference](#5-api-reference)
6. [Data model](#6-data-model)
7. [Design decisions](#7-design-decisions)
8. [Security and privacy](#8-security-and-privacy)
9. [Testing](#9-testing)
10. [Deployment and operation](#10-deployment-and-operation)
11. [Limits and risks](#11-limits-and-risks)

Appendices: [A. Requirements traceability](#appendix-a-requirements-traceability),
[B. Checks](#appendix-b-checks).

## 1. Scope

**Users.** Developers learning computer vision, and engineers or recruiters judging the project. They open a picture
or a short clip, run a named operation, inspect pixels and frames, and compare hand-written NumPy code with OpenCV.

**In scope.** Classical operators (pixels, colour, resize, kernels, blurs, edges, thresholds, morphology, contours,
perspective, Hough), keypoints and homography, optical flow, background subtraction, CPU inference with two small
pretrained networks, a comparison harness with known answers, an experiment manifest, a command line, English and
Spanish text, and a public demo mode.

**Not in scope.** Accounts or sign-in (the frozen multi-user service is the exception, see ADR-6), cloud storage,
analytics, model training, GPU requirements, identity recognition.

**Platforms.** The server runs on Python 3.12+ (tested: 3.13 on Windows 11, and in a Linux container). The web app
targets current Chromium browsers (tested: Microsoft Edge), at 320 to 1280+ CSS pixels and 200% text. macOS and Linux
source runs, Firefox, Safari, phones and screen readers are not tested.

## 2. Overview

```mermaid
flowchart LR
  subgraph Browser["Browser: React 19 app"]
    UI["Gallery, Inspector, Video, Results, Comparisons, Help"]
    CLIENT["API client, zod-validated"]
    TEXT["vision-lab.model.json (en, es)"]
  end
  subgraph Server["Python: FastAPI"]
    MW["Middleware: headers, request id, Host and Origin guard, body limit, client address"]
    ADMIT["Demo admission: rate per address, busy limit"]
    ROUTES["Routes: meta, experiments, analysis"]
    STORE["Store: sessions, quotas, temp files"]
    RUN["Runner: worker threads, CPU budget, cancel"]
    CORE["core: operators in NumPy, OpenCV, onnxruntime"]
  end
  MODELS[("models/: ONNX weights, hash-checked")]
  DISK[("temp folder: results, deleted on TTL and shutdown")]
  UI --> CLIENT -->|"same origin /api/v1"| MW --> ROUTES
  ROUTES --> ADMIT
  ROUTES --> STORE --> DISK
  ROUTES --> RUN --> CORE
  CORE --> MODELS
  UI --- TEXT
  CLI["vision-lab run (CLI)"] --> CORE
```

The `core` package holds the algorithms and imports nothing from `api` or `service`, so the same operators run in
HTTP experiments, the command line, the evaluation tools and the unit tests. `service` knows nothing about HTTP.

## 3. Components

The backend is one deployable application with modules by capability. Modules call each other in process through the
functions listed; none reaches into another's internals.

| Module | Responsibility | Public contract | Owned data | Depends on |
|---|---|---|---|---|
| `core/` ([operators.py](../backend/src/vision_lab/core/operators.py)) | Operators, their parameter schemas and the registry | `get_operator(id)`, `OperatorSpec.validate`, `run(image, params)`, `make_video(...)` | none | NumPy, OpenCV, `models` |
| `models.py` | Model register, hash check, onnxruntime sessions | `store().path/run/labels`, `configure(dir)` | `models/` folder (read-only) | onnxruntime |
| `io/` | Type sniffing, bounded decode, scratch video, PNG encode | `check_upload_head`, `decode_image`, `read_sampled_frames` | scratch copies of video | OpenCV |
| `service/` | Store, runner, pipelines, manifest, timing, samples, admission | `ExperimentStore`, `ExperimentRunner`, `run_experiment`, `Admission` | the temp store folder | `core`, `io` |
| `api/` | Routes, DTOs, middleware, error mapping | HTTP (section 5) | none | `service` |
| `analysis/` | Synthetic scenes with known answers, comparison suites | `run_suite(id)` | none | `core` |
| `cli.py` | Command line | `vision-lab` commands | output files the user names | `service.local` |
| `service/durable_store.py`, `api/service_*.py` | Frozen multi-user service (ADR-6) | separate app, `VISION_LAB_MODE=service` | its own SQLite folder | `service`, PyJWT |

Extraction constraint: the store and the runner share in-memory state, so the app runs as one process. Running more
than one copy needs a shared store and a shared rate limiter, which do not exist.

The web app ([src/](../src)) has one module per concern: `api/` (typed client), `lab/` (catalog data, server policy,
current source and runs), `content/` (text loading and validation), `features/` (one folder per screen), `styles/` (tokens).

`lab/useCatalog.ts` loads samples, operators and server limits independently. Only a validated `/api/v1/limits`
response establishes the mode used by the banner, Gallery and Privacy and help. Sample errors and retries leave
that policy in place. Unknown mode uses neutral copy in English and Spanish and keeps file controls unavailable.
A new read cancels and supersedes an older read for the same resource.

Before an experiment sends a file, including a repeat run or a second photo, `LabProvider` checks that the
server policy still matches the notice the visitor saw. A failed or changed policy ends the attempt before the
multipart request. The visitor must act again after the policy is verified. Built-in samples can still be opened
when the sample catalog is reachable.

## 4. Data flow

```mermaid
sequenceDiagram
  participant B as Browser
  participant A as API
  participant S as Store
  participant W as Worker thread
  B->>A: POST /api/v1/experiments (request JSON, primary input, optional reference)
  A->>A: demo mode: rate and busy check, before reading the body
  A->>A: stream-limit the body, sniff the type, read dimensions from the header, validate settings
  A->>S: create (quota checks under the store lock)
  A-->>B: 202 experimentId
  A->>W: submit
  W->>W: decode, run the operator (timed, CPU budget), write PNG and .npy atomically
  opt user presses Cancel
    B->>A: POST /api/v1/experiments/{id}/cancel (after the run ID arrives)
  end
  loop until finished
    B->>A: GET /api/v1/experiments/{id}
  end
  B->>A: GET source and output PNG, pixel, histogram, frames, manifest
  Note over S: deleted on delete, after the TTL, and at shutdown
```

A failed or cancelled run deletes its files. Every failure the user can cause becomes a stable error code; an
unexpected exception becomes `internal_error` with a correlation id, and the trace goes to the server log only.

## 5. API reference

JSON is camelCase. Every response carries `X-Request-ID`; API responses are `Cache-Control: no-store`. Requests that
change state need the header `X-Vision-Lab-Client: web` and a same-origin `Origin`, or none.

| Method and path | Purpose | Answers |
|---|---|---|
| `GET /health/live` | The process is up | 200 |
| `GET /health/ready` | Samples, operators, scratch folder, disk space and workers are all fine | 200, or 503 with the failing check names |
| `GET /api/v1/operators` | Every operator and its parameter schema | 200 |
| `GET /api/v1/samples` | Samples with size, checksum, origin, license and suggested run | 200 |
| `GET /api/v1/samples/{id}/file`, `/preview` | The sample's bytes; a preview (first frame for video) | 200, 404 `unknown_sample` |
| `GET /api/v1/limits` | Upload and store limits, the mode (`local` or `demo`) and retention | 200 |
| `POST /api/v1/experiments` | Start a run (multipart: a `request` JSON part and a `file` part, or a `sampleId`) | 202; 400, 413, 415, 422, 429, 503 |
| `GET /api/v1/experiments`, `/{id}` | List this browser's runs, newest first; one run's status | 200; 404 for another browser's id |
| `POST /api/v1/experiments/{id}/cancel`, `DELETE /{id}` | Cancel; delete (idempotent) | 202; 204 |
| `GET /api/v1/experiments/{id}/source`, `/output` | Source and result as PNG (`?frame=` for video) | 200; 404 until finished |
| `GET /api/v1/experiments/{id}/pixel`, `/histogram`, `/frames` | Pixel values, histogram, per-frame numbers | 200; 422 out of range |
| `GET /api/v1/experiments/{id}/manifest` | The run's manifest as a download | 200 |
| `GET /api/v1/analysis/suites`, `POST /{id}/run`, `GET /{id}/export` | Comparison suites with known answers | 200; 429 while one runs |
| `GET /metrics` | Prometheus text, only with `VISION_LAB_METRICS=on` (refused in demo mode) | 200 or 404 |

**Start a run.** Example multipart request:

```text
request = {"operator":"hough_circles","parameters":{"min_radius":15,"max_radius":40},"repeats":3,"sampleId":"coins"}
```

Response `202`, header `Location: /api/v1/experiments/491a8e4e…`:

```json
{"experimentId": "491a8e4ebb03d149aa2e912c51bd28fe", "status": "queued"}
```

In the local workbench, `operator: "keypoints_homography"` accepts a second multipart file part named
`reference`. For example, set `sampleId: "strawberries-iso12800"` and attach `strawberries-iso125.jpg` in that part.
When both photos are uploaded, their combined file bytes share the normal image limit. The existing streaming body
cap still applies. Both photographs must pass the image signature and header-dimension checks before decoding.
With a reference, RANSAC uses `features`, `ratio`, and `ransac_px`. Generated-view settings apply only when
`reference` is absent. The demo and experimental authenticated endpoint reject the second file part.

The finished result includes `alignmentFound`, inliers, and either the estimated matrix or `null`. For example, a
pair without a reliable fit returns `"measurements": {"alignmentFound": false, "homographyEstimated": null, ...}`,
with a picture of the attempted matches. The manifest adds `"reference": {"sha256": "...", "bytes": 480986}`.

**Poll a run** (`GET /api/v1/experiments/{id}`, abridged):

```json
{"experimentId": "491a8e4e…", "status": "completed", "kind": "image", "operator": "hough_circles",
 "parameters": {"dp": 1.2, "min_dist": 30, "edge_threshold": 120, "votes": 40, "min_radius": 15, "max_radius": 40,
                "pre_blur": 5},
 "input": {"source": "sample", "name": "coins", "sha256": "b63f3dea…", "bytes": 37822, "width": 640, "height": 488},
 "result": {"measurements": {"circleCount": 0, "medianRadiusPx": 0.0, "circles": []},
            "timing": {"repeats": 3, "warmupMs": 13.914, "medianMs": 6.293, "cpuSeconds": 0.0625},
            "outputDigest": "e369fa40…"},
 "error": null, "frameCount": 0}
```

**Read a pixel** (`GET …/pixel?x=10&y=20&layer=output`):

```json
{"x": 10, "y": 20, "gray": 110, "neighbourhood": [[95, 104, 115], [99, 110, 120], [106, 117, 124]],
 "bgr": [57, 111, 128], "rgb": [128, 111, 57], "hsv": [23, 141, 128]}
```

**Errors** are a code and scalar parameters; the web app turns them into sentences:

```json
{"error": {"code": "invalid_parameter", "params": {"name": "low", "reason": "range"}, "correlationId": "0a5436a6…"}}
```

A 429 also carries `Retry-After`, for example `{"code": "resource_limit", "params": {"what": "rate", "limit": 12,
"retryAfter": 5}}`. A lesson whose model is missing answers 503 `model_missing` with `{"model": "yolox-nano"}`.
All codes and their statuses are in [errors.py](../backend/src/vision_lab/errors.py).

Other requests and illustrative responses (large response bodies are abbreviated):

| Request | Response |
|---|---|
| `GET /health/live`, `GET /health/ready` | `{"status":"ok"}`; readiness also includes the sample and operator counts and named checks |
| `GET /api/v1/operators` | `[{"id":"grayscale","kind":"image","group":"pixels","params":[]}]` (one entry) |
| `GET /api/v1/samples`, `GET /api/v1/samples/gravel/file`, `GET /api/v1/samples/gravel/preview` | Sample records with `id: "gravel"` and provenance; original JPEG; PNG preview |
| `GET /api/v1/limits` | `{"mode":"local","imageBytes":10485760,"retentionMinutes":30,...}` |
| `GET /api/v1/experiments` | `[]` in a fresh browser |
| `POST /api/v1/experiments/{id}/cancel`, `DELETE /api/v1/experiments/{id}` | 202 with the current run object (poll for the terminal state); 204 with an empty body |
| `GET /api/v1/experiments/{id}/source?frame=0`, `GET /api/v1/experiments/{id}/output?frame=0` | `Content-Type: image/png` with the matching source or derived frame |
| `GET /api/v1/experiments/{id}/histogram?layer=output`, `GET /api/v1/experiments/{id}/frames` | `{"bins":256,"total":76800,"channels":{...}}`; `[{"position":0,"index":0,"timeSeconds":0,"measurements":{...}}]` |
| `GET /api/v1/experiments/{id}/manifest` | Attachment named `vision-lab-experiment-491a8e4e.json`, with `schemaVersion: 1` and the input hash |
| `GET /api/v1/analysis/suites`, `POST /api/v1/analysis/suites/edges_vs_noise/run`, `GET /api/v1/analysis/suites/edges_vs_noise/export` | `[{"id":"edges_vs_noise","hasResult":false}]` (one entry); comparison tables and image data; the saved result as a JSON attachment |
| `GET /metrics` with metrics enabled | Prometheus lines such as `vision_lab_sessions 0` |

## 6. Data model

There is no database in the workbench and the demo. Everything lives in memory and in one temporary folder per server
process.

| Record | Fields | Lifetime |
|---|---|---|
| Session | random token (cookie `vl_session`, HttpOnly, SameSite=Strict, Secure over HTTPS), folder id, last seen | until idle for the TTL (default 30 min) |
| Experiment | id, operator, parameters, repeats, input source, SHA-256 and size, optional second file hash and size, status, progress, measurements, timing, output digest, error | until deleted, idle for the TTL, or shutdown |
| Experiment files | `source.npy`, `output.npy` (stills, for O(1) pixel reads), `source.png`, `output.png`; video frames as PNG | same as the experiment |
| Sample | `samples/manifest.json` schema 2: id, file, kind, size, SHA-256, origin, license, license URL, author, attribution, source, original SHA-1, suggested run | committed |
| Model | `models/register.json`: id, file, URL, SHA-256, bytes, input size, preprocessing, license | committed; weights downloaded |
| Manifest | input hash and size, operator and parameters, versions, timing, output digest | downloaded by the user |

Bounds: 20 sessions, 12 experiments per session, 128 MiB per experiment, 1 GiB in total, 100 MiB of uploads in
flight. Demo mode sets its own session count (500 in `compose.yaml`) and caps retention at 30 minutes.

## 7. Design decisions

Each entry: context, decision, alternatives, consequences. Earlier decisions that no longer apply are listed in
[history.md](history.md).

**ADR-1. React and FastAPI, not Streamlit.** *Context:* the pixel inspector needs keyboard-operable custom panes and
focus control, and all text must come from one JSON file. *Decision:* a React app over a typed FastAPI API.
*Alternatives:* Streamlit (less code, no control over accessibility), notebooks (no comparison interface).
*Consequences:* two toolchains; a contract test keeps them in step.

**ADR-2. OpenCV 4.14 pinned.** *Decision:* `opencv-python-headless==4.14.0.94`. *Alternative:* 5.0, tested once on
2026-11-11 (348 of 349 tests passed), not adopted because nothing needs it. *Consequences:* `findContours` is read in
a way that works with both.

**ADR-3. No database; an in-memory store over a temporary folder.** *Context:* results are disposable by design.
*Decision:* `ExperimentStore` with quotas and a TTL, files in a folder the process owns and deletes; a folder left by
a killed process is removed at the next start. *Consequences:* nothing survives a restart, and one process is the
unit of scale.

**ADR-4. Raw arrays for stills.** *Decision:* store `.npy` beside the PNG so a pixel read does not decode the picture.
*Consequences:* on Windows a mapped file must be released before deletion; a test guards it.

**ADR-5. One content file.** *Decision:* every sentence lives in `public/vision-lab.model.json` (English and Spanish,
ICU messages); the server sends codes and numbers only. *Consequences:* a test fails if an operator, parameter, error
code or sample has no text, or if the languages differ in keys or placeholders.

**ADR-6. The multi-user service is frozen (2026-11-29).** *Context:* an opt-in mode with OIDC tokens and SQLite storage
(about 790 lines and 32 test cases) grew while the computer-vision content did not. *Decision:* keep it working and
tested, add nothing ([runbook.md](runbook.md#10-advanced-multi-user-service-experimental)). *Alternatives:* delete it
(the maintainer decides), or keep building it (rejected: not the product's purpose). *Consequences:* it remains a separate
app behind `VISION_LAB_MODE=service`.

**ADR-7. Real photos from Wikimedia Commons beside synthetic samples (2026-11-29).** *Context:* classical operators
behave differently on texture, noise, compression and uneven light, and that difference is the main lesson.
*Decision:* 11 photos and one clip under CC0, public domain or CC BY, imported by a tool that checks each license on
its file page and the original's SHA-1, strips metadata and records the attribution. *Alternatives:* the maintainer's own
photos (welcome later), stock sites (licenses less clear). *Consequences:* real samples have no ground truth; the
gallery says so.

**ADR-8. Generated views and separate photographs.** *Context:* the keypoint lesson needs both an exact reference
and examples of real exposure and perspective changes. *Decision:* keep the generated pair, and allow a second
image in the local workbench. The uploaded pair uses RANSAC with a minimum of 12 inliers and 35% agreement,
and checks that the projected outline is bounded and convex before drawing a warp. These are plausibility checks
and can still accept a wrong fit in a repeating pattern. *Alternative:* use only generated pairs, which provide
known geometry while leaving out differences between captures. *Consequences:* real pairs expose matches and the
fit, while only generated pairs expose corner error against a known answer.

**ADR-9. onnxruntime on the CPU, weights not committed (2026-11-29).** *Decision:* MobileNetV2 (OpenCV Zoo) and
YOLOX-Nano (official release), both Apache-2.0, listed with URL, SHA-256 and size in
[models/register.json](../models/register.json), downloaded by [tools/download_models.py](../tools/download_models.py)
and checked again on first use. *Alternatives:* `cv2.dnn` (one dependency fewer, but the brief asks for onnxruntime);
Ultralytics models (AGPL-3.0, excluded). *Consequences:* the lesson answers `model_missing` until the download runs;
the container downloads the models at build time.

**ADR-10. Public demo mode (2026-11-29).** *Context:* nobody outside the author's machine could try the app.
*Decision:* `VISION_LAB_MODE=demo` with no accounts, a 30-minute maximum retention, per-address and global admission
before any decode, a CPU budget per job, an allow-list of host names and a banner. *Alternatives:* adding sign-in
(rejected: not the product's purpose), a static site (cannot run the operators). *Consequences:* limits are per
process; behind a proxy only configured proxies may set `X-Forwarded-For`.

**ADR-11. Packaging and the container bind scope.** *Decision:* a wheel with samples, web app and model register
inside; an image in four stages, pinned by digest, running as uid 10001 on a read-only root. Listening on 0.0.0.0 needs
`VISION_LAB_BIND_SCOPE=container`; the workbench image is then published on the host's 127.0.0.1 only, and only demo
mode is meant to face other machines. *Consequences:* the brief asked that only demo mode bind 0.0.0.0; the workbench
container still must, inside the container, for Docker's port publishing to reach it.

## 8. Security and privacy

**Assets:** uploaded files and derived pictures. **Actors:** the user, other web pages in the same browser, and in demo
mode anyone on the internet.

| Risk | Control | Proof |
|---|---|---|
| Another site calls the API | `Sec-Fetch-Site`, `Origin` and the custom header checked; SameSite=Strict cookie | `test_api_security.py` |
| DNS rebinding | Host must name this computer, or in demo mode a configured public name | `test_api_security.py`, `test_demo_mode.py` |
| Oversized or hostile upload | Bytes counted while streaming; type from magic bytes; dimensions from the header before decode; frame, duration and side limits while reading | `test_api_experiments.py`, `test_io_images.py` |
| One visitor exhausts the demo | Token bucket per address and a busy limit before the body is read; sessions only created by a run; CPU budget per job | `test_demo_mode.py`, `tools/smoke_demo.py` |
| Spoofed client address | `X-Forwarded-For` believed only from `VISION_LAB_TRUSTED_PROXIES`, rightmost untrusted entry | `test_demo_mode.py` |
| Cross-session access | Unguessable token; another session's id is the same 404 as a missing one | `test_api_experiments.py` |
| Tampered model file | Size and SHA-256 checked against the register before loading | `test_lesson_nn.py` |
| Error or log leakage | Coded errors; sanitised 500 with a correlation id; logs hold method, path, status and duration only | `test_logging.py` |
| Leftover files | Atomic writes; deletion confined to the store folder; cleanup on cancel, failure, TTL, shutdown and next start | `test_scratch.py`, `test_demo_mode.py` |
| Secrets in the repository | `tools/scan_secrets.py` with positive and negative controls | `test_scan_secrets.py` |

**Egress.**

| Data | Destination | Trigger | Retention |
|---|---|---|---|
| Uploaded picture or clip | The server only | Open or Run | memory; video in a scratch file while decoding; results until delete, TTL or shutdown |
| Optional second photo | Local workbench server | Run | compressed bytes and decoded pixels in memory during the run; the result can show both photos and expires with the experiment |
| Manifest | The user's downloads | Manifest button | the user's |
| Language choice | Browser storage | Choosing a language | until cleared |
| Model weights | Downloaded from Hugging Face and GitHub | `tools/download_models.py` or the image build, never by the running server | on disk |
| Anything else | None: no analytics, fonts or CDNs; CSP `default-src 'self'` | | |

Pictures are re-encoded, so EXIF and GPS data in an upload never reach a result. The real samples were stripped of all
metadata when imported.

## 9. Testing

Scenario-first, at four layers (pytest through the real app, Vitest with a fake API built from the real catalogue,
Playwright in Edge, and tools that install the wheel or run the container). Coverage must stay at 90% or more. Details
and the full scenario catalogue: [testing.md](testing.md).

## 10. Deployment and operation

| Mode | How it runs | Reachable from |
|---|---|---|
| Workbench (default) | `npm run serve`, the wheel, or `docker compose up vision-lab` | this computer only |
| Public demo | `docker compose --profile demo up -d demo caddy` on a server, or a Hugging Face Space | the internet, through HTTPS |
| Multi-user service (frozen) | `VISION_LAB_MODE=service` | this computer only |

Steps, checks and rollback: [deploy.md](deploy.md). Health, logs, metrics and incidents: [runbook.md](runbook.md).
Rollback is redeploying the previous image: nothing is stored, so there is no data to migrate.

## 11. Limits and risks

- Real samples have no ground truth; their numbers show behaviour, not accuracy.
- Admission and the store are per process; several replicas would multiply the limits.
- One operator call cannot be interrupted; image-size limits and the CPU budget bound it.
- The CPU budget counts the worker thread, not OpenCV's or onnxruntime's helper threads.
- Untrusted media is decoded in the server process, not in a sandbox.
- Timings come from one laptop.
- No release, signature or published image exists.

## Appendix A. Requirements traceability

| Feature | Done when | Code | Status | How it was checked | Risk |
|---|---|---|---|---|---|
| Real photos and video | 8 to 12 licensed photos and one clip, credited, metadata-free; grouped in the gallery | `tools/import_real_samples.py`, `service/samples.py`, `features/gallery/` | done | `test_samples_config.py`, `App.gallery.test.tsx` | a license page could change later; the import tool re-checks it |
| Real-photo notes | Operators explain what changes on photos | `vision-lab.model.json` (`operators.*.realPhotos`) | done | `App.lessons.test.tsx` | Spanish not reviewed by a native speaker |
| Keypoints and homography | Compare RANSAC and least squares with generated geometry, then match or refuse a second photo | `core/homography.py`, `api/routes_experiments.py` | done locally | `test_lesson_homography.py`, `test_api_experiments.py`, `real-lessons.spec.ts` | overlapping, mostly flat scenes; no independently measured geometry |
| Optical flow | Lucas–Kanade tracks and Farnebäck colours; exposure failure and distinct frame rate, CPU and wall time | `core/flow.py`, `tools/evaluate_lessons.py` | done locally | `test_lesson_flow.py`, `test_evaluate_lessons.py`, [lesson measurements](evidence/lessons.md) | measured on one real clip |
| Hough transforms | Lines and circles with the texture failure case | `core/hough.py` | done | `test_lesson_hough.py` | defaults tuned on a few photos |
| Neural networks | Preprocessing as numbers, softmax top 5, boxes before and after NMS, NumPy NMS equals OpenCV | `core/nn.py`, `core/catalog_neural.py`, `models.py` | done | `test_lesson_nn.py`, `App.lessons.test.tsx` | needs the models downloaded |
| Gallery reflow and lessons | 20 samples reachable by keyboard at 320 px and 200% text in English and Spanish; photo and classifier exercised at 320 and 1280 px | `styles/layout.css`, `features/inspector/` | checked in Edge | `gallery-reflow.spec.ts`, `real-lessons.spec.ts` | physical phone, screen reader and native Spanish review pending |
| Frozen service | Tests green, out of the README | `service/durable_store.py` and related | frozen | 32 service tests | the maintainer decides to keep or delete it |
| Public demo | Admission before decode, TTL of 30 min or less, CPU budget, banner, Compose setup with Caddy | `service/admission.py`, `api/middleware.py`, `compose.yaml` | done locally | `test_demo_mode.py`, `App.demo.test.tsx`; container and Caddy runs | not deployed |
| Documentation | README, user guide, architecture, testing, deploy | `docs/` | done | link and term checks (appendix B) | |
| Exercises | Five stubs and a debugging exercise, excluded from CI | `exercises/` | done | the tests pass against reference solutions kept outside the repository, fail against the stubs, and are skipped without `-m exercise` | |

### Gallery and inspector update, 2026-12-13

- Gallery places the upload shortcut and starter lesson before the sample lists. The shortcut moves focus
  to the native file picker. Choosing a file leaves it in the browser until the user opens it. File selection
  errors are associated with the input, and a valid replacement clears the error.
- The shapes lesson uses the catalog's contour preset with automatic threshold, dark foreground and minimum
  area 50. It detects three outlines, explains the filter and offers a manifest with the input digest,
  validated parameters, output digest and three shape measurements.
- Operator choice stays in the server's task groups. Starter operations appear first within each group
  and advanced options carry a localized label. Requests and stored manifests use the existing IDs.
- The still inspector places layer, comparison layout, coordinate and zoom controls above the images.
  Keyboard activation selects a layer at the current coordinate, and the zoomed viewport follows the cursor.
  Coordinates clamp to each image's decoded size. A new experiment starts with its own dimensions and viewport.
- Model asset checks reuse a verified file signature and invalidate the cached session when it changes.
  An absent ImageNet label file returns a model-specific recovery message before a classification is queued.
  Classifier measurements explain that the displayed scores rank the labels in the model's vocabulary.
- A shallow clone of published `v3/fixes` at `86c45e9` contained the separate-photo field, reference photos
  and install lockfiles. Published `main` was `0f54c7f`. The gallery and inspector updates are local.
- Fresh MobileNetV2 inference on the gravel sample returned “dung beetle” at 54.98%. The two strawberry photos
  aligned with 281 inliers out of 295 matches. The strawberry and cat photos had four matches and no fit.
  The Edge workflow also exercised refusal, cancellation, retry, video and switching the interface language.

## Appendix B. Checks

Measured results: [evidence/lessons.md](evidence/lessons.md) (lessons on real and synthetic samples),
[evidence/RESULTS.md](evidence/RESULTS.md) (comparison suites and benchmarks), [evidence/container-and-demo.md](evidence/container-and-demo.md)
(image and demo). Test scenarios and manual checks are in [testing.md](testing.md).

| Date | Command | Environment | Result |
|---|---|---|---|
| 2026-12-13 | `npm run check -- --e2e` | Windows, Node 22.13.1, Python 3.13.15 and Edge on 8765 | 198 frontend, 630 backend and 29 browser checks passed. One Windows symlink test skipped. Frontend branch coverage 90.94%, backend combined coverage 98.03%. |
| 2026-12-13 | `python tools/download_models.py --check` and weights-only browser checks | Separate model folders, loopback 8000 for the partial-asset check | Three assets matched their hashes. With labels absent, English and Spanish reported `imagenet-labels`, then completed a classical operation. |
| 2026-12-13 | `npm run check -- --e2e` | Windows, Node 22.13.1, Python 3.13.15 and Edge on 8765 | 201 frontend, 630 backend and 33 browser checks passed. Frontend branch coverage was 90.83%. The Windows symlink test was skipped because the account cannot create symlinks. |
| 2026-12-13 | `npm run test:e2e -- tests/e2e/server-mode.spec.ts` | Verified demo mode on loopback, fresh Edge browser contexts | All four checks passed. |

At reviewed base `86c45e9` with the existing working-tree changes, a sample-list 503 hid the public notice
even though `/api/v1/limits` succeeded. The fixed build kept the notice and retried samples independently.
When the mode check failed, the English and Spanish screens paused file processing. Recovery sent nothing
until the visitor acted again. Uploaded-image results and the selected language survived reload. The full
browser suite also verified three contours, pixel position at 4× zoom, a downloadable manifest, video frame
stepping and two-photo alignment on desktop and at 320 px. The model integrity check passed for
`mobilenetv2`, `imagenet-labels` and `yolox-nano`. The evidence is local. Hosted behavior and independent
alignment accuracy were outside these checks.
| 2026-12-02 | `npm run check`, `node tools/check.mjs --e2e --audit --package`, and container smoke checks | Windows 11 / Edge; WSL2 with Docker 29.1.3 | Delivery checks and their scope are recorded in [checks.md](evidence/checks.md) and [container-and-demo.md](evidence/container-and-demo.md). |
| 2026-11-29 | `node tools/check.mjs --e2e --audit --package` | Windows 11, Python 3.13.15, Node 22.13.1, Edge | all gates passed: 197 web tests, 621 backend tests (1 skipped), wheel clean install and HTTP smoke test, OSV audit 0 findings in 44 PyPI and 511 npm packages, 17 browser tests; see [evidence/checks.md](evidence/checks.md) |
| 2026-11-29 | README quick start from a fresh clone | Windows 11, PowerShell | passed: server ready, 20 samples, CLI run |
| 2026-11-29 | `bash tools/verify_container.sh` | WSL2, Docker 29.1.3 | passed; image 202 MiB |
| 2026-11-29 | `python3 tools/smoke_demo.py` | demo container, with and without Caddy | passed |
| 2026-11-30 (UTC) | `python tools/evaluate_lessons.py 5` | AMD Ryzen 7 7840HS, Windows 11 | see evidence/lessons.md |
