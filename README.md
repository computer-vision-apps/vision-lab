# Vision Lab

[![ci](https://github.com/computer-vision-apps/vision-lab/actions/workflows/ci.yml/badge.svg)](https://github.com/computer-vision-apps/vision-lab/actions/workflows/ci.yml)
[![dependency-audit](https://github.com/computer-vision-apps/vision-lab/actions/workflows/audit.yml/badge.svg)](https://github.com/computer-vision-apps/vision-lab/actions/workflows/audit.yml)

A workbench for learning and checking how computers see. Open a synthetic sample, or your own picture or short video,
run a named operation (grayscale, convolution, blur, Sobel/Canny, thresholds, morphology, contours, perspective,
background-subtraction tracking), click or arrow-key to any pixel, compare a hand-written NumPy version with OpenCV,
and download a manifest that records exactly what ran. The same operations run from a **command line** and can be
installed as a **wheel** without the source or Node.js. It is **project CV-00** of a twelve-project computer-vision and
backend portfolio program.

**Profiles.** Start the local workbench for the gallery, inspector and exports. An optional loopback
service API verifies provider-issued access tokens and stores results by owner. See the threat model
and operating instructions. [ADR-10](docs/architecture.md#adr-10-production-direction-a-second-profile-and-what-it-supersedes)
[Service runbook](docs/runbook.md#10-opt-in-loopback-service)

![Gallery of the eight generated samples](docs/screenshots/gallery.png)

![Inspector showing the contours operation, the pixel inspector and the measurements](docs/screenshots/inspector-1280.png)

All screenshots in `docs/screenshots/` were captured by the browser tests (Microsoft Edge) from the running app.

Planned work is described in the [next engineering milestone](docs/architecture.md#next-engineering-milestone).

## Platforms and version

Version `0.1.0`. Developed and checked on Windows 11 with Python 3.13.15, Node 22.13.1 and Microsoft Edge 157.
The container was verified under WSL2. Native Linux and macOS source runs remain unverified. The CI workflow targets Ubuntu and Windows.
Python 3.12+ and Node 22.12+ are the declared minimums (Node is needed only to build the web app from source).

## Download

**There is no published download.** No wheel, container image or release has been published or signed. You can build
the installable wheel yourself (below); `release/vision_lab-0.1.0-py3-none-any.whl` and its `.sha256` file appear after
`npm run package`. The container image has been built and run locally (see "Container" below); it is not published.

## What it does

- **16 image operations**, each with a plain-language explanation and validated settings: grayscale, colour channel
  (BGR and HSV), resize (nearest/bilinear), crop, 3×3 kernels with four border rules and correlation vs convolution,
  box/Gaussian/median blur, Sobel, Canny, global and adaptive thresholds, morphology, contours, perspective correction.
- **Hand-written NumPy** grayscale, resize and 3×3 convolution, compared live with OpenCV (`difference` shown with every run).
- **Pixel inspector:** click, arrow keys (Shift = 10 px) or type a position; BGR, RGB, HSV, gray and the 3×3 neighbourhood.
- **Video:** frame sampling and MOG2 motion tracking with a frame timeline, play/pause, per-frame table, and timing that
  separates *processing speed* from the clip's frame rate.
- **Comparisons:** six measured experiments on synthetic scenes with known answers (edge precision under noise, global
  vs adaptive thresholds, NumPy vs OpenCV agreement, perspective shape, motion tracking of a stopped object).
- **Experiment manifest** (JSON): input hash and file size, operator, parameters, versions, timing, output digest.
- **Results** of the session: reopen one with the operation and settings that produced it and run it again, download
  its manifest, or delete it.
- **English and Spanish** interface text from one file, `public/vision-lab.model.json`.
- Local only: nothing leaves your machine; no camera, analytics or remote fonts.

New to the project? [docs/guide.md](docs/guide.md) explains what it does, how it works, how to run it and how it is
tested, with a ten-minute tour that doubles as a smoke test.

## Quick start (from source)

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install --require-hashes -r backend/requirements-build.lock.txt -r backend/requirements-dev.lock.txt
.venv\Scripts\python -m pip install --no-deps --no-build-isolation -e backend
npm ci
npm run build
npm run serve          # then open http://127.0.0.1:8000
```

Development with hot reload: `npm run api` in one terminal and `npm run dev` in another, then open
`http://127.0.0.1:5173` (Vite proxies `/api` to port 8000). On macOS/Linux use `.venv/bin/python`.

## Install the wheel (no source, no Node.js)

```powershell
npm run package        # builds the web app, then release/vision_lab-0.1.0-py3-none-any.whl (+ .sha256)
python -m venv app
app\Scripts\python -m pip install --require-hashes -r backend/requirements.lock.txt   # runtime packages only
app\Scripts\python -m pip install --no-deps release/vision_lab-0.1.0-py3-none-any.whl
app\Scripts\vision-lab                                    # serves http://127.0.0.1:8000
```

`npm run verify:wheel` does exactly this in a throw-away folder outside the repository and then tests the installed
server over HTTP, so the steps above are executed, not assumed.

## Command line

```powershell
vision-lab run --op canny --in photo.png --out edges.png --param low=60 --param pre_blur=5 --manifest run.json
vision-lab run --op video_motion --in clip.mp4 --out frames\ --param every_nth=4     # a folder of PNG frames + frames.json
vision-lab operators            # every operation and its settings, as JSON
vision-lab check-samples        # verify the built-in samples against their recorded checksums
vision-lab --lang es --help     # help text is English or Spanish, from the same content file as the web app
```

It uses the same validation, limits and manifest as the web app (a test compares the two outputs bit for bit).
Results are JSON on standard output; failures are the API's `{"error": {"code", "params"}}` on standard error, exit 1
(the work failed) or 2 (bad usage or configuration). An existing output is never replaced without `--overwrite`.

## Container

```powershell
docker compose up --build       # then open http://127.0.0.1:8000
```

Base images are pinned by digest; the container runs as an unprivileged user with a read-only file system, no added
capabilities and a readiness health check, and `compose.yaml` publishes `127.0.0.1:8000` only. **Built and run on
2026-11-23** inside WSL2 (Ubuntu 24.04, the free Docker Engine 29.1.3, BuildKit 0.30.1, Compose 2.40.3), both with
`bash tools/verify_container.sh` and with the command above: a 141 MiB image that is healthy, passes the HTTP smoke test,
runs as uid 10001 on a read-only root with no test tools and JSON logs, and stops cleanly. That is one machine and one
day; the CI `container` job builds it on GitHub (see the badge above), and the image has not been scanned for
OS-package vulnerabilities. Setting up the
free engine on Windows: [docs/runbook.md](docs/runbook.md) section 8. Do not publish the port on a network interface:
the app has no sign-in.

The backend reads **real environment variables only, never a `.env` file**; `.env.example` documents the names:

| Variable | Default | Meaning |
|---|---|---|
| `VISION_LAB_HOST` / `_PORT` | `127.0.0.1` / `8000` | Loopback addresses only; anything else is refused at startup |
| `VISION_LAB_BIND_SCOPE` | `loopback` | `container` allows `0.0.0.0` for a published container port (ADR-11); never a default |
| `VISION_LAB_STATIC_DIR` / `_SAMPLES_DIR` | unset | Override where the web app and samples are; must exist, or start-up fails |
| `VISION_LAB_MAX_IMAGE_BYTES` / `_MAX_VIDEO_BYTES` | 10 MiB / 25 MiB | Enforced while the upload streams |
| `VISION_LAB_MAX_IMAGE_SIDE` / `_MAX_IMAGE_PIXELS` | 4096 / 16,000,000 | Checked from the header before decode |
| `VISION_LAB_MAX_VIDEO_SECONDS` / `_FRAMES` / `_SIDE` | 10 / 300 / 960 | Re-checked while frames are read |
| `VISION_LAB_MAX_SESSIONS` / `_EXPERIMENTS_PER_SESSION` / `_EXPERIMENT_TTL_SECONDS` | 20 / 12 / 1800 | Store bounds |
| `VISION_LAB_WORKERS` | 2 | Background threads |
| `VISION_LAB_METRICS` | `off` | `on` serves `GET /metrics` (Prometheus text; counts and sizes only; same Host check as every route) |
| `VISION_LAB_LOG_FORMAT` / `_LOG_LEVEL` | `text` / `INFO` | `json` gives one JSON object per line with a correlation id (the container uses it) |
| `VISION_LAB_MIN_FREE_BYTES` | 268435456 (256 MiB) | `/health/ready` answers 503 when less than this is free |

The opt-in API uses `VISION_LAB_MODE=service` and requires `VISION_LAB_PUBLIC_ORIGIN`,
`VISION_LAB_ALLOWED_HOST`, `VISION_LAB_TRUSTED_PROXY`, `VISION_LAB_OIDC_ISSUER`,
`VISION_LAB_OIDC_AUDIENCE`, `VISION_LAB_OIDC_PUBLIC_KEY` and `VISION_LAB_DATA_DIR`.
`VISION_LAB_OWNER_BYTES` defaults to 256 MiB. [Complete setup and test commands](docs/runbook.md#10-opt-in-loopback-service)

## Regenerating things

```powershell
.venv\Scripts\python tools/generate_samples.py     # fixtures + samples/manifest.json
.venv\Scripts\python tools/dump_catalog.py         # tests/fixtures/catalog.json (contract fixture)
.venv\Scripts\python tools/evaluate.py             # docs/evidence/evaluation.json
.venv\Scripts\python tools/benchmark.py 10         # docs/evidence/benchmark.json
.venv\Scripts\python tools/summarize_evidence.py   # docs/evidence/RESULTS.md
.venv\Scripts\python tools/licenses.py             # docs/evidence/licenses.md
```

## Checks

`npm run check` runs every gate in order and stops at the first failure. Flags add more: `--e2e` the browser tests (they
use the Edge already installed on the machine), `--audit` the dependency advisories (needs network), `--package` the wheel
build and clean-install smoke test. Results of the latest run are in
[docs/architecture.md](docs/architecture.md) section 16; contributors should read [CONTRIBUTING.md](CONTRIBUTING.md).

| Gate | Command | Last result (2026-11-18, this machine, Windows 11) |
|---|---|---|
| Types, lint (web) | `npm run typecheck`, `npm run lint` | passed |
| User scenarios | `npx vitest run tests/unit/scenarios.test.ts` | 144 scenarios (60 P1, 63 P2, 21 P3): all 137 automated ones have a test carrying their ID; 7 manual ones not done |
| Web tests + coverage | `npm run test:coverage` | 188 passed; statements 99.04%, branches 92.68%, functions 98.61%, lines 99.48% |
| Backend tests + coverage | `npm run test:backend` | 522 passed, 1 skipped; 98.21% lines and branches combined (Python function coverage is not measurable) |
| Backend lint, types | `npm run lint:backend`, `npm run types:backend` | passed (ruff; mypy strict) |
| Browser tests | `npm run test:e2e` | 17 passed in Edge, including five user journeys, and axe (WCAG 2.2 A/AA tags, contrast) in light and dark |
| Wheel in a clean environment | `npm run verify:wheel` | passed: runtime lock only, outside the checkout, CLI and HTTP smoke test, graceful shutdown |
| Dependency audit | `python tools/audit_deps.py` | 0 findings in 37 PyPI and 511 npm packages, positive control detected; needs network |
| Under CPU load | `node tools/under-load.mjs --burners=64 -- node tools/check.mjs --e2e --audit --package` | passed (19 minutes instead of 2) |
| Secret scan | `python tools/scan_secrets.py` | 0 findings in 229 files of the working tree (run before the first commit) |
| Container image | `bash tools/verify_container.sh` (WSL2 or Linux); `docker compose up --build` | passed 2026-11-23 in WSL2: 141 MiB, healthy, smoke test, uid 10001, read-only root, clean stop; the same with Compose. First run found two defects (fixed). Hosted result: CI badge |
| OpenCV 5.0.0.93 | same suite, throwaway venv | last run 2026-11-11 on earlier code: 348 of 349 (architecture §16); **not re-run** |

**Testing starts from scenarios.** [docs/test-scenarios.md](docs/test-scenarios.md) lists every behaviour as *given /
when / then* with an ID, a priority and the layers that prove it; each test carries its scenario's ID, and a check fails
when a scenario has no test. Run one scenario with `npx vitest run -t "RES-03"` or `npx playwright test -g "RES-03"`.
The same file records the latest QA pass against the running app. Automated checks do not prove WCAG conformance. Real screen readers, real phones and field performance have **not**
been tested.

## Releases and CI

| Event | What runs | Status |
|---|---|---|
| push to `main`, pull request | `.github/workflows/ci.yml`: `gates` and `package` (Ubuntu), `container` (Ubuntu, Docker), `e2e` (Windows, Edge) | runs on GitHub Actions; current result in the `ci` badge above |
| weekly, on demand, lock-file pull requests | `.github/workflows/audit.yml`: OSV dependency audit | runs on GitHub Actions; current result in the `dependency-audit` badge |
| weekly | `.github/dependabot.yml`: update proposals | active: opens update pull requests for review; pip lock handling unverified |
| release, deploy | none exist | N/A: no release is published, signed or deployed |

## Layout

```
backend/src/vision_lab/   core/ (pure algorithms)  io/  service/  api/  analysis/  cli.py  assets.py  config.py
backend/tests/            pytest (real runner, store, OpenCV, sample files)
backend/requirements*.lock.txt   hash-locked: runtime, dev, build
src/                      React app: content/  api/  lab/  features/  components/  styles/
public/                   vision-lab.model.json (all text), favicon
samples/                  generated fixtures + manifest.json
tests/                    e2e/ (Playwright)  fixtures/ (backend catalog dump)
tools/                    generators, evaluation, benchmark, scanners, gate runner, audit, wheel build + verify
Dockerfile, compose.yaml  container (built and run locally)
docs/                     guide.md  test-scenarios.md  architecture.md  runbook.md  learning.md  evidence/  screenshots/
```

## Documentation

- [docs/guide.md](docs/guide.md): start here. What it is, how it works, running it locally, testing it, troubleshooting.
- [docs/test-scenarios.md](docs/test-scenarios.md): every user scenario by feature, the manual ones, and the QA pass with its defects.
- [docs/architecture.md](docs/architecture.md): scope, diagrams, ADRs, contracts, security and egress, traceability, dated checks.
- [docs/learning.md](docs/learning.md): the concept behind each milestone, failure studies and teach-back questions.
- [docs/runbook.md](docs/runbook.md): running it, health, logs, metrics, service targets, upgrades, incidents.
- [CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md), [CHANGELOG.md](CHANGELOG.md).
- [docs/evidence/RESULTS.md](docs/evidence/RESULTS.md): every measured number, generated from raw JSON.

## Honest limitations

- All samples are synthetic and generated here; behaviour on real photographs and footage is not measured.
- Timings are one machine's wall-clock numbers; "processed fps" is not a camera frame rate.
- Motion tracking loses an object that stays still (measured: 1 of 40 still frames found with a 15-frame memory, 11 of 40 with 200).
- Perspective correction cannot recover true proportions from four corners; the app asks for the real width ÷ height.
- Workbench results are temporary and disappear at restart. The opt-in service API uses durable storage,
  requires an RSA-signed JWT access token and supports loopback only.
- Untrusted pictures and video are decoded inside the server process (an operator call cannot be interrupted).
- The container passed the WSL2 smoke test on November 23. Native Linux and macOS source runs, screen-reader journeys and physical phone checks still need verification.
- The Spanish text is the author's own translation and has not been reviewed by a native speaker.
- The learning checkpoints in `docs/learning.md` are **pending the developer's own teach-back**.

## Licences and notices

The repository **has no licence yet**: the owner has not chosen one. Sample fixtures are generated by this repository's
code and contain no third-party media. Runtime libraries (NumPy, OpenCV, FastAPI, React and others) keep their own
licences. The inventory flags dependencies and licences for owner review. [Dependency licences](docs/evidence/licenses.md)
