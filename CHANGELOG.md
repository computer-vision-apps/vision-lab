# Changelog

All notable changes are recorded here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and the version is the single product version in `backend/pyproject.toml`, `package.json` and `vision_lab.__version__`
(a test keeps them equal). Nothing has been released or published yet.

## [Unreleased]

### Added (2026-11-29)

- 11 real photographs and an 8-second traffic clip from Wikimedia Commons (CC0, public domain, CC BY), imported with
  their license checked and their metadata removed; the gallery shows them apart from the synthetic samples, and 14
  operators explain what changes on real photos.
- Four lessons, each in the interface, the command line, the tests and both languages: Hough lines and circles;
  keypoints and homography (ORB, ratio test, RANSAC against least squares, a hand-written four-point DLT); optical flow
  (Lucas–Kanade and Farnebäck, with an exposure change that breaks brightness constancy); neural networks (MobileNetV2
  and YOLOX-Nano on onnxruntime, with every preprocessing step, softmax, and hand-written IoU and NMS).
- `models/register.json` and `tools/download_models.py`: model files are hash-checked and never committed.
- A public demo mode (`VISION_LAB_MODE=demo`), a demo profile in `compose.yaml` with Caddy for HTTPS,
  `tools/smoke_demo.py` and `docs/deploy.md`.
- `tools/evaluate_lessons.py` (measured results on real and synthetic samples) and `tools/capture_docs.mjs` (the
  documentation screenshots and animation, taken from the running app).
- The MIT license.
- `exercises/`: five algorithms to write yourself (convolution, IoU, NMS, four-point homography, Otsu) with tests
  that run only with `pytest exercises -m exercise`, and a real-photo failure to debug. `docs/learning.md` gains a page
  with worked numbers for each new lesson.

### Changed

- The documentation is rewritten for users and engineers: README, user guide, architecture, testing, deploy. The old
  guide and scenario catalogue were folded into them; superseded material is in `docs/history.md`.
- The multi-user service is frozen: still tested, no new features.
- The container image has four stages and includes the models (202 MiB).

### Fixed

- At 320 px, long operation names in the operation list widened the page.

### Earlier, unreleased

Hardening toward a program people other than the original author can install, run and operate.

### Added

- `vision-lab` command line: `serve` (the default), `run` (one operation on one file, same pipeline and manifest as the
  server), `operators`, `check-samples`, `version`. Help text comes from `public/vision-lab.model.json` in English
  and Spanish (`--lang`, or the environment's language).
- Installable wheel with the sample fixtures and the built web app inside (`tools/build_package.py`), found at run time
  by `vision_lab.assets`, so an installed copy needs neither the repository nor Node.js.
- `tools/verify_wheel.py`: installs the wheel into a clean virtual environment from the hash-checked runtime lock only,
  outside the repository, and drives the CLI and a real server over HTTP (`tools/smoke_http.py`).
- `Dockerfile`, `compose.yaml`, `.dockerignore`: three-stage build, base images pinned by digest, non-root, read-only
  root file system, no capabilities, readiness health check, port published on `127.0.0.1` only.
  Built and run on 2026-11-23 inside WSL2 (`tools/verify_container.sh` and `docker compose up --build`); that first
  build found two defects, listed under Fixed.
- `VISION_LAB_SAMPLES_DIR` and `VISION_LAB_BIND_SCOPE` (`loopback` default, `container` for a published container port).
  A configured directory that does not exist or lacks its marker file now stops start-up instead of being ignored.
- Dependency audit against OSV (`tools/audit_deps.py`, `node tools/check.mjs --audit`) with a positive control, an
  expiring allow-list and a weekly workflow; `tools/check_workflows.mjs` machine-checks the workflow files.
- `SECURITY.md`, `CONTRIBUTING.md`, this file, `.github/dependabot.yml` (inert until pushed).
- `tools/under-load.mjs`, which runs any command while every core is busy, to expose timing-sensitive tests early.
- CI jobs for the wheel (Linux) and the container image, and hash-checked installs everywhere. None has run on GitHub.

- Operations (ADR-12): real readiness (`/health/ready` answers 503 with the names of failing checks; new
  `VISION_LAB_MIN_FREE_BYTES`), structured JSON logs with correlation ids and a field whitelist (`VISION_LAB_LOG_FORMAT`,
  `VISION_LAB_LOG_LEVEL`; the container uses JSON), an optional Prometheus-format `GET /metrics` with bounded series
  (`VISION_LAB_METRICS=on`, off by default), a job-duration histogram, `docs/runbook.md` (service targets, incident table,
  upgrade and rollback), `tools/load_test.py` and its evidence (`docs/evidence/load.json`), and `tools/verify_container.sh`.

- Reopening a result from Results now restores its input (the sample, or your file while the page holds it) and starts
  the form from the run's own operation and settings, so it can be adjusted and run again.
- `docs/guide.md` (understand, run and test the app, with a tour that names its scenarios) and `docs/test-scenarios.md`
  (144 user scenarios with IDs and priorities, the manual ones, and the QA pass against the running app); every
  automated scenario's tests carry its ID, and `tests/unit/scenarios.test.ts` fails when one has none.
  `src/App.journeys.test.tsx` and `tests/e2e/journeys.spec.ts` add cross-screen journeys, including a server outage.
- `tests/unit/diagrams.test.ts` parses every Mermaid diagram in the documentation (new dev dependency `mermaid` 12.2.0).
- Results warns, with Try again, when its list could not be refreshed, instead of showing old rows as current.
- `tsconfig.build.json` (the code that ships) and `tests/unit/webStage.test.ts`, which rebuilds the container web stage's
  file tree from the Dockerfile's own COPY lines and type-checks it without Docker.
- The manifest records the decoded array size as `input.decodedBytes`.

### Changed

- Python dependencies are split into three hash-locked files: `requirements.lock.txt` (runtime only, 19 packages),
  `requirements-dev.lock.txt` (runtime plus test, lint and type tools) and `requirements-build.lock.txt` (the build
  backend, now pinned exactly in `pyproject.toml`). A production install no longer ships pytest, ruff or mypy.
- The server no longer assumes it lives four directories below the repository root (`REPO_ROOT`); that assumption
  made it unrunnable outside a source checkout.
- The sample catalog now names the sample that failed its checksum instead of a generic "manifest unusable".
- The operator catalog description, request validation and run pipeline each have one owner shared by the HTTP routes
  and the command line.
- `typescript-eslint` 8.72.2 to 8.73.0 (advisory GHSA-g3hv-75wg-m249 in `minimatch`, dev tooling only).

### Fixed

- **The container image could not be built.** Its web stage type-checked every test, and one imports a file from
  `tools/`, which that stage does not copy (`TS2307`, found by the first real build). The stage now copies and checks only
  what ships; `npm run build` uses the same `tsconfig.build.json`, and `npm run typecheck` still checks everything.
- `tools/verify_container.sh` measured the grace period with the wall clock, which stepped back inside WSL2
  ("stopped cleanly in -2s"); it now uses `/proc/uptime`.
- Opening a picture result while a video was open showed "this source is a video" instead of the result, and Run used
  the previous input.
- Deleting the result on screen left it displayed, with failing pixel and histogram requests.
- A failed delete did nothing visible (an unhandled promise rejection); it is now reported in the row.
- Results did not list a run that was still working.
- Results showed a video's busy-time speed; it now shows the speed including decoding and saving.
- After a refused first run the inspector said "Waiting for the first result…" indefinitely.
- The manifest's `input.bytes` held the decoded array size instead of the file size that its SHA-256 covers.
- Choosing a clip showed an "Open in the inspector" button that opened the video explorer.
- A web test that failed on a busy machine: Testing Library's own 1,000 ms wait window was shorter than the test
  budget. Reproduced under CPU load (64 and 128 busy threads), fixed, and re-run under the same load. Test budgets are
  now 60 s and Vitest uses half the cores.
- **Layout defect at 200% text size:** the pixel readout's label column could not shrink, so a long label pushed the
  page 20 px wider than the screen (horizontal scrolling). The browser test that claimed to check this measured the
  page before the readout had rendered, so it passed. It now waits for the settled page (readout included), failed
  on the old CSS on an idle machine (red), and passes with the fix (`.kv` in `layout.css`). The 320/768/1280 reflow
  tests and the keyboard test got the same wait; no further overflow was found.
- A server that was killed (power loss, crash, a test runner) left its experiment folder in the temp directory
  forever: about 8 MB per browser-test run, 34 folders on the development machine. Each store folder now carries an
  owner marker, and the next start removes folders whose owner process is gone, with narrow rules (exact name, real
  directory, readable marker, owner not running; links and unmarked folders are never touched).
- A pixel request that had been replaced by a newer one (arrow key pressed while the first was in flight) could still
  deliver its late answer and overwrite the newer pixel. The success handler now ignores answers to aborted requests,
  with a test that failed first. The test that exposed it (`reports a pixel that could not be read…`) also had a race:
  it armed its one-shot failure while an earlier request was still in flight; it now waits for the cursor's own pixel.
- Browser-test time limits were too tight for a busy machine (5 s default `expect` window, 60 s per test); they are
  now 30 s and 120 s, as hang detectors only.
- Server shutdown waited for a running experiment to finish instead of cancelling it, because the worker pool was
  drained before cancellation was requested. It now cancels first (measured on a 60-frame clip: 3.4 s down to 0.26 s,
  the run ends `cancelled` part-way). Found by running the whole check under CPU load, where the old test's 15 s limit
  was exceeded; the test now asserts the outcome, and keeps a 120 s limit only to detect a hang.
- `.env.example` said the default video side limit was 1280; the code, README and tests say 960. A parity test now
  keeps the file and the loader in step, including the variable names.

### Security

- A request naming another site in `Origin` is now refused for reads too, not only for changes, so a browser without
  Fetch Metadata is covered (found by an API probe over a real socket, 2026-11-18; SameSite=Strict cookies and the
  absence of CORS already kept data from leaving, so this is defence in depth).
- The dependency audit's one exception (picomatch, GHSA-fc5q-39xc-vjpf) was **withdrawn** by the advisory database on
  2026-11-18. The audit reported the entry as stale and it was removed; `tools/audit-allowlist.json` is empty and the
  audit finds nothing in 37 PyPI and 511 npm packages.
