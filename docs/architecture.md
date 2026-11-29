# Vision Lab: architecture, decisions and evidence

Handoff updated 2026-11-27. Project: **CV-00 Vision Fundamentals Laboratory** (program order 01 of 12).
Status of this document: describes the code as it exists in this working tree (not committed).

## Next engineering milestone

The default workbench implements M0–M5. The opt-in service API implements the local ownership,
storage and recovery slice in ADR-10. The next service milestone is isolated media processing with
OS resource limits, followed by browser sign-in and the TLS ingress and abuse controls needed for
shared access. License choice, publication, hosting and learning sign-off remain with the owner.

**Code to read.** Trace a request through [service ingress](../backend/src/vision_lab/api/service_app.py),
[token verification](../backend/src/vision_lab/service/identity.py), the [experiment handlers](../backend/src/vision_lab/api/service_routes.py),
and [owner-scoped SQLite storage](../backend/src/vision_lab/service/durable_store.py). Follow the original
[workbench routes](../backend/src/vision_lab/api/routes_experiments.py) for the gallery workflow.

Run the focused check from this repository root after the README setup.

```powershell
node tools/run-python.mjs -m pytest -q backend/tests/test_api_security.py backend/tests/test_api_experiments.py backend/tests/test_service_profile.py backend/tests/test_service_storage.py backend/tests/test_service_recovery.py
```

For the wider local gate, run

```powershell
node tools/check.mjs --e2e --audit --package
```

For browser verification Vision Lab and Footfall both use 8765. Schedule those Edge runs separately. Local manual testing with the built UI uses port 8000. Record any deferred manual checks against the seven scenarios in the catalogue.

The [requirements](../../../portfolio_cv_backend_plan/projects/CV-00_VISION_LAB.md) define the product. The [app assignment](../../Handoffs/CV-00_VISION_LAB_PROMPT.md) gives current ownership and the external instruction paths. Record new measurements in the dated checks section, including the split, environment, command and unresolved owner checks.

## Contents

1. [Scope and boundaries](#1-scope-and-boundaries)
2. [Overview](#2-overview)
3. [Architecture decisions (ADRs)](#3-architecture-decisions-adrs)
4. [Source ownership](#4-source-ownership)
5. [Platform adapters](#5-platform-adapters)
6. [Screens and navigation](#6-screens-and-navigation)
7. [Flows: success, failure, cancel, retry](#7-flows-success-failure-cancel-retry)
8. [Domain and persistence](#8-domain-and-persistence)
9. [API contracts](#9-api-contracts)
10. [Native integration](#10-native-integration)
11. [Privacy, security and egress](#11-privacy-security-and-egress)
12. [Design and accessibility](#12-design-and-accessibility)
13. [Build, test and release](#13-build-test-and-release)
14. [Requirements traceability](#14-requirements-traceability)
15. [Known limits and residual risks](#15-known-limits-and-residual-risks)
16. [Dated checks](#16-dated-checks)
17. [Extension rules](#17-extension-rules)

## 1. Scope and boundaries

**Users and jobs.** One primary user: a developer studying computer vision. They load a licensed sample or their
own picture or short clip, run a named transformation, inspect pixels and frames, compare before and after, compare
a hand-written NumPy implementation with OpenCV, and export a reproducible experiment manifest. It is a local
learning workbench, not a public service.

**Success** is capability the developer can explain (see [learning.md](learning.md)), measured behaviour including
failures, and tests that would catch regressions. It is not feature count.

**In scope:** NumPy/OpenCV image operators (pixels, colour spaces, resize, convolution, blur, Sobel/Canny,
global/adaptive thresholds, morphology, contours, perspective), short-video sampling and background-subtraction
tracking, a pixel/frame inspector, a comparison harness with ground-truthed synthetic scenes, an experiment
manifest, English and Spanish interface text.

**Non-goals (from the project spec):** identity recognition, cloud uploads, a large media library, model training,
authentication, queues, payments, mandatory GPU. No camera or network access is requested at any point.

**Trust boundary.** The browser page and the Python server run on the same machine and talk over loopback HTTP.
Everything a user uploads is untrusted bytes until it passes the checks in section 11.

**Scope direction of 2026-11-16.** ADR-10 adds a second profile for provider-verified identities and
persistent experiments. The first slice runs on loopback. Section 2 depicts the default workbench.

## 2. Overview

```mermaid
flowchart LR
  subgraph Browser["Browser (React 19, Vite build)"]
    UI[Screens: Gallery, Inspector, Video, Results, Comparisons, Help]
    CLIENT["API client (zod-validated)"]
    CONTENT["Content loader: public/vision-lab.model.json + bundled fallback"]
  end
  subgraph Server["Python server (FastAPI, loopback only)"]
    MW["Middleware: security headers, request id, Host/Origin guard, body limit"]
    API["Routes: meta, experiments, analysis"]
    SVC["Service: store, runner (thread pool), manifest, timing"]
    IO["io: sniff, bounded decode, scratch video"]
    CORE["core: pure NumPy/OpenCV operators"]
    ANALYSIS["analysis: synthetic scenes, comparisons, evaluation suites"]
  end
  UI --> CLIENT -->|"same-origin /api/v1"| MW --> API --> SVC
  SVC --> IO --> CORE
  API --> ANALYSIS --> CORE
  UI --- CONTENT
  SVC -->|"temp dir, deleted on delete/TTL/shutdown"| DISK[("Experiment files (.npy, .png)")]
```

```mermaid
sequenceDiagram
  participant U as User
  participant W as Web app
  participant A as API
  participant R as Runner thread
  U->>W: choose sample / file, press Run
  W->>A: POST /api/v1/experiments (multipart: request JSON + file or sampleId)
  A->>A: stream-limit body, sniff bytes, header-only size check, validate parameters
  A-->>W: 202 {experimentId}
  A->>R: submit(payload)
  loop until terminal
    W->>A: GET /api/v1/experiments/{id}
    A-->>W: status + progress
  end
  R->>R: decode, run operator (timed), write derived files atomically
  W->>A: GET source/output PNG, pixel, histogram, manifest
  U->>W: Cancel
  W->>A: POST .../cancel
  R->>R: next checkpoint raises OperationCancelled, closes the video, deletes files
```

The pure `core` layer imports nothing from `api` or `service`; `service` knows nothing about HTTP types. That is
what lets the same operators run in the HTTP experiments, the evaluation suites, the benchmark and the unit tests.

## 3. Architecture decisions (ADRs)

Format: context, decision, alternatives, consequence, exit strategy. Dates are 2026-11-10 unless noted.

### ADR-1: React + Vite front end with a FastAPI back end (not Streamlit)

- *Context.* The spec allows Streamlit (fastest learner UI) or React + FastAPI, chosen by ADR. The rulebook requires
  WCAG 2.2 AA behaviour, keyboard operation, a single JSON content file, and responsive reflow.
- *Decision.* React + FastAPI. The pixel inspector needs a custom keyboard-operable pane, a 3×3 neighbourhood
  readout and focus control, which Streamlit does not expose; the content contract maps naturally to a static JSON
  file; the program plan explicitly wants React + Python skills demonstrated.
- *Alternatives.* Streamlit: less code, but custom a11y and focus management are not possible, and the content
  contract would need an adapter. Jupyter only: great for learning, not a usable comparison UI.
- *Consequence.* Two toolchains and a typed API contract to maintain; mitigated by a contract test (section 13).
- *Exit.* Operators are plain Python functions; a Streamlit or CLI front end could call `core` directly.

### ADR-2: OpenCV 4.14 is the pinned baseline; OpenCV 5.0 is tested, not adopted

- *Context.* The spec says OpenCV 4 and 5 differ. PyPI offered 4.14.0.94 and 5.0.0.93 (checked 2026-11-10).
- *Decision.* Pin `opencv-python-headless==4.14.0.94`. Re-ran the whole backend suite on 5.0.0.93 in a throwaway
  virtual environment: 348 of 349 passed; the one difference is documented in section 16.
- *Why.* 4.x is what most tutorials and employers still use; 5.0 is months old; nothing in this lab needs 5.0
  features. `findContours` is read with `result[-2]` so it works with either return shape.
- *Exit.* Change the pin and regenerate the sample fixtures and `tests/fixtures/catalog.json`.

### ADR-3: No database; an in-memory session store over an owned temporary directory

- *Context.* The spec says SQLite only if persistence is useful. Experiments are disposable by design.
- *Decision.* `ExperimentStore` keeps records in memory, scoped to a session cookie, with files under a
  `tempfile.mkdtemp` directory that the app owns and deletes at shutdown. Bounded: 20 sessions, 12 experiments per
  session, 128 MiB per experiment, 1 GiB total, 100 MiB of in-flight uploads, 30-minute idle TTL.
- *Consequence.* Nothing survives a server restart. Stated in the interface (Help section).
- *Exit.* Replace `ExperimentStore` with a SQLite-backed implementation behind the same methods.
- *Update 2026-11-17.* Superseded for the planned `service` profile by [ADR-10](#adr-10-production-direction-a-second-profile-and-what-it-supersedes); still the rule for `local`.

### ADR-4: Raw `.npy` + memory mapping for stills; PNG files for video frames

- *Decision.* A still picture's pixels are stored as `.npy` so the pixel inspector reads one pixel in O(1) without
  decoding a 16-megapixel PNG on every click. Video frames are small PNGs decoded on demand.
- *Consequence.* On Windows a memory-mapped file cannot be deleted while mapped, so `open_layer` releases the
  mapping promptly; `test_files_can_be_deleted_after_pixels_were_read_from_the_mapped_array` guards it.

### ADR-5: One strict JSON content file, bundled fallback, no inline copy

- *Decision.* Every user-facing sentence lives in `public/vision-lab.model.json` (locales `en` and `es`, flat dotted
  keys, ICU message syntax). A strict parser rejects duplicate keys; validation checks key parity, placeholder
  parity and markup per locale at runtime and in CI. The same file is imported into the bundle as the fallback.
  The server returns codes and numbers, never prose.
- *Consequence.* Operator parameter specs come from the backend while their labels come from the content file; a
  contract test checks every backend operator, parameter, choice, error code and table column has text.

### ADR-6: Loopback security model instead of authentication

- *Context.* A local single-user tool must not be reachable by other machines or abused by other websites.
- *Decision.* Bind only to loopback addresses (startup refuses anything else); reject non-loopback `Host`
  (DNS rebinding), `Sec-Fetch-Site: cross-site`, a cross-origin `Origin` on any method (reads included since
  2026-11-18), and unsafe methods that lack
  the custom `X-Vision-Lab-Client` header; scope experiments to an `HttpOnly`, `SameSite=Strict` session cookie.
- *Not claimed.* This is not authentication and is not safe to expose beyond loopback.
- *Update 2026-11-17.* Superseded for the planned `service` profile by ADR-10; still the rule for `local`. The container may listen on a non-loopback address only through the explicit `container` bind scope of ADR-11.

### ADR-7: Background thread pool with cooperative cancellation (no queue broker)

- *Decision.* `ThreadPoolExecutor` (default 2 workers); cancellation is a per-experiment `threading.Event` checked
  between frames and before each file write. A queue broker is out of scope for CV-00 (it is the next-but-one
  project).
- *Consequence.* A long single-image operator cannot be interrupted mid-call; image size limits bound that.

### ADR-8: Synthetic samples only

- *Decision.* All fixtures are generated by `tools/generate_samples.py` with seeded `RandomState` noise. No
  third-party media, no faces, no employer material. The owner has not chosen a repository licence, so the
  fixtures' `license` field says exactly that instead of naming one.
- *Consequence.* Results show algorithm behaviour on idealised scenes, not performance on real photographs.
- *Update 2026-11-17.* Amended by ADR-10: a licensed real-image pack is planned beside, not instead of, these fixtures. Nothing has been added yet.

### ADR-9: Test through the real layers, with fakes built from real contracts

- *Decision.* Backend tests use the real runner, store, OpenCV and sample files through the ASGI app. Front-end
  component tests use a fake API built from the backend's dumped catalog. Browser tests drive the real server.

### ADR-10: Production direction: a second profile, and what it supersedes

Recorded 2026-11-17 and updated 2026-11-27. The owner delegated the profile, storage and identity decisions.
The workbench serves the existing learning workflow. The service profile establishes a separate trust and data boundary.

| Decision | Default workbench | Opt-in service |
|---|---|---|
| Startup and network | Loopback browser UI and API. Container uses its explicit bind scope. | Single instance on an exact loopback Host and origin. Forwarded headers are refused. |
| Identity | Anonymous, HTTP-only session cookie. | Verified RS256 bearer access token from one configured issuer and API audience. The caller owns the token acquisition flow. |
| Storage | In-memory session state and a disposable scratch directory. | Versioned SQLite job records and private files with fixed retention and owner-scoped deletion. |
| Admission and recovery | Session cap, bounded payloads, in-process workers. | Bounded uploads, per-owner and global quotas, idempotency keys and interrupted-job recovery. |
| Media | Synthetic samples and explicitly supplied images or clips. | Same media bounds and operators, with output and manifest available to the verified owner. |

Two profiles share the pipeline, catalog and API request model so algorithm behaviour can be tested
in one place. A separate fork would duplicate the core. Keeping local as the default preserves the
single-user quick start. Removing the opt-in app leaves the workbench and CLI entry points.

#### Local service acceptance boundary (2026-11-27)

The local service profile is a single-process API on an explicitly configured loopback origin.
The installed workbench continues to use its own anonymous session and temporary storage.
A client obtains an API access token from its OIDC provider. The operator configures that issuer,
the API audience and its RSA verification key. Client-provided owner fields and cookies confer no authority.

| Actor | Resource | Permitted actions and enforcement |
|---|---|---|
| Anonymous client | Liveness and readiness | Read process health. Experiment requests require a bearer token, including list and upload. |
| Verified user A | A's experiments | Create from a sample or upload, list, read status, retrieve output/manifest and delete one or all owned experiments. Quotas apply at admission and during artifact writes. |
| Verified user B | A's experiment ID | Every lookup includes the authenticated owner. Reads and deletes return the same 404 as an unknown ID. |
| Operator | Issuer, local keys, private data directory and offline backups | Configure trust, stop/start one process and restore an isolated copy. There is no HTTP administrator override. |
| Worker and retention sweep | Admitted jobs and server-named files | Write bounded outputs, publish completion, discard scratch, expire jobs and reclaim their files. |

**Trust boundaries.** A request crosses the loopback HTTP boundary before any multipart parsing. Only the
configured Host is required. A supplied Origin must match the configured origin. The service trusts no proxy and serves no workbench cookie or
static directory. Token verification binds the issuer, subject and audience to the request. The server
derives a storage owner from issuer and subject. Experiment IDs and idempotency keys identify resources
within that owner. The operator's local filesystem and OS account are trusted. A user with filesystem
access can read user data and must be governed by OS permissions. Backup copies share this boundary.

**Authentication.** The API pins one PEM public key and validates RFC 9068 access tokens using
PyJWT. It verifies the signature, issuer, audience and time claims and requires a subject, client ID and token ID.
An operator updates the PEM and restarts to rotate the key. Existing identity ownership remains tied to
the issuer and subject. This profile uses direct bearer requests over loopback. Browser authorization-code
login with state, nonce and PKCE, issuer discovery, TLS termination and key rotation automation remain
follow-on work. [RFC 9068](https://www.rfc-editor.org/rfc/rfc9068.html)

**Storage and failure handling.** SQLite schema v2 owns metadata, quotas and idempotency. Its exclusive
lock prevents two app instances from sharing a directory. A create reserves an upload slot before parsing
and commits a queued row before handing work to the worker. The body read is limited to 30 seconds.
Files are charged to their owner and stored via atomic replacement. The service retains decoded source
artifacts alongside output for the lifetime of the job. Multipart uploads may spool to disk until
parsing finishes. Workers process images in memory and use a private scratch copy for video. Completion commits the metadata,
manifest and expiry. A restart reports unfinished work as failed with reason `interrupted`, removes partial or
unreferenced artifacts, and retains completed files that still exist. A successful delete revokes access
before reclaiming files. SQLite zeroes deleted record content in the live database. Backups retain
their own copies until their retention period ends. Cleanup failures are retried during the periodic sweep and on restart.

**Limits and retention.** The existing 12-experiment default applies per principal. The global count
defaults to 240. Derived output defaults to 256 MiB per owner, 128 MiB per experiment and 1 GiB total.
At most two uploads or jobs per principal hold slots. Global slots are sized from the configured
maximum body and the 100 MiB pending-payload budget. Scratch media for video is removed after
processing. Fixed expiry starts at job completion or interruption recovery and defaults to 30 minutes.
Reads enforce expiry immediately. The cleanup sweep runs every 30 seconds. Keys deduplicate creates
for the lifespan of their row. The same key with different input or parameters returns 409.

**Residual exposure.** Bearer theft permits acting as that owner until token expiry. An actor with access
to the OS account or backup can read the files. The upload admission caps bound concurrency on this
machine. Shared deployment still needs request-rate controls, a dedicated security audit stream,
TLS and OS-enforced limits around decoder processes. The restart drill models abrupt process loss.
An offline restore needs the key configuration and the entire stopped data directory.

### ADR-11: Packaging, the container and the bind scope

Recorded 2026-11-17. Implemented and verified for the wheel; the container was written then and **built and run for the
first time on 2026-11-23** (section 16).

- *Context.* The server found its sample files and built web app with `REPO_ROOT = parents[4]`, which only works inside
  an editable checkout (brief gap B1). It also refused every non-loopback bind, which is correct for a process on a
  desktop and wrong inside a container, where a published port reaches the process on a non-loopback interface.
- *Decision.*
  1. `vision_lab.assets.discover()` is the one place that finds files. Order: files bundled in the installed package
     (`vision_lab/_assets/`), then the checkout's `samples/`, `dist/` and `public/vision-lab.model.json`, else nothing.
     A bundled copy always wins over a surrounding checkout, and a look-alike folder next to an installed package is never
     trusted. `VISION_LAB_STATIC_DIR` and `VISION_LAB_SAMPLES_DIR` override discovery and must exist and contain
     `index.html` / `manifest.json`, or start-up fails.
  2. `tools/build_package.py` builds a wheel from a temporary copy of the source with the fixtures and the web build staged
     inside, refuses a missing or stale `dist/`, then opens the wheel and checks its contents and hashes. The source tree is
     never modified.
  3. `VISION_LAB_BIND_SCOPE=container` is the only way to listen on a non-loopback address. It exists for a container
     whose port is published on the host's `127.0.0.1`; the Host-header guard still rejects any name that is not loopback,
     so the app stays unreachable by another host name or machine. The server logs a warning that the published port is
     now the only network boundary. It is never a default.
  4. The image is three stages (build the web app, build the wheel, install the runtime lock plus the wheel), base images
     pinned by digest, runs as UID 10001, with a read-only root file system, a `tmpfs` scratch folder, all capabilities
     dropped, a readiness health check and a graceful stop.
- *Alternatives.* A zip with a launcher script or PyInstaller (rejected: more moving parts, no hash-locked install, and the
  owner's recommended publication form is image plus source); serving the web app from a separate static host (rejected:
  breaks the same-origin security model).
- *Consequence.* An installed copy needs neither the repository nor Node.js. The container removes the need for Python on
  the host but is **not** a way to expose the app: the compose file publishes `127.0.0.1:8000` only and a test pins that.
- *Verified.* On 2026-11-23 inside WSL2 (free Docker Engine 29.1.3 and BuildKit 0.30.1 from Ubuntu's repository):
  the build, the image's own health check, the HTTP smoke test, the unprivileged read-only run and the clean stop, with
  `tools/verify_container.sh`; and the compose file with `docker compose up --build`. The first build found two defects
  (section 16).
- *Not done.* Nothing is published, pushed or signed. The CI `container` job has never run; the image has not been
  scanned for OS-package vulnerabilities; one machine, one day.
- *Exit.* Delete `Dockerfile`, `compose.yaml` and the `container` CI job; the wheel and the discovery code stand alone.

### ADR-12: Operability for the local and container profiles

Recorded 2026-11-17. Implemented and tested; applies to both profiles.

- *Context.* Brief gaps E1 to E5: logs were plain text, there were no metrics, readiness only counted samples, shutdown
  waited for running work, and nothing said how to run or sustain the program.
- *Decision.*
  1. **Readiness is real.** `/health/ready` runs five bounded checks (samples, operators, a write-read-delete probe of the
     scratch folder, free disk against `VISION_LAB_MIN_FREE_BYTES`, worker pool running) and answers 503 with only the
     *names* of failing checks. A check that raises is a failed check. Liveness stays independent. State changes, not
     every poll, are logged.
  2. **Logs are structured by whitelist.** `VISION_LAB_LOG_FORMAT=json` writes one object per line with a fixed list of
     fields (correlation id, method, path, status, duration). Anything else attached to a record is dropped, so a cookie
     or header cannot be logged by accident. The module replaces only its own handler.
  3. **Metrics without a dependency.** A small collector renders the Prometheus text format: request counts and latency by
     route *template*, finished jobs and their duration (creation to end, queue included), and gauges for sizes and
     memory. Series are bounded (200 routes, known methods only). It is **off by default** and, when on, is subject to the
     same Host check as every route.
  4. **Shutdown cancels first**, then drains the workers, then deletes the scratch folder; a killed server's folder is
     removed at the next start by an ownership marker (process id and start time).
  5. **Targets come from measurement.** `tools/load_test.py` drives the real server over HTTP and `docs/runbook.md` states
     targets with their headroom. The targets are proposals; no field data exists.
- *Alternatives.* A metrics or logging library (rejected: more supply-chain surface for a few hundred lines; the format is
  stable and tested); tracing (rejected: nothing distributed to trace); metrics always on (rejected: an endpoint nobody
  asked for); readiness that only checks the process (rejected: it is what the original did).
- *Consequence.* An operator can tell whether the server is healthy, find a request by its id, and see queue depth, memory
  and job latency, without adding software. The alert rules in the runbook are examples, not loaded anywhere.
- *Exit.* Delete the metrics route and collector; readiness and logs stand alone.

## 4. Source ownership

| Path | Owns | Must not |
|---|---|---|
| `backend/src/vision_lab/core/` | Pure algorithms and the operator registry (`catalog_*.py`) | Touch HTTP, files, global state |
| `backend/src/vision_lab/core/cvtypes.py` | The one place OpenCV results are narrowed to `uint8` | Be bypassed with `type: ignore` |
| `backend/src/vision_lab/io/` | Sniffing, bounded decode, scratch video files, PNG encode | Trust file names or Content-Type |
| `backend/src/vision_lab/service/` | Experiment store, runner, pipelines, manifest, timing, samples, analysis service | Import FastAPI |
| `backend/src/vision_lab/api/` | Routes, DTOs, middleware, error mapping | Contain domain rules |
| `backend/src/vision_lab/assets.py` | Where samples, the built web app and the content file are (ADR-11) | Guess a path; trust a folder beside an installed package |
| `backend/src/vision_lab/config.py` | Every environment variable and its validation | Be bypassed by reading `os.environ` elsewhere |
| `backend/src/vision_lab/logging_setup.py`, `service/health.py`, `service/metrics.py`, `service/scratch.py`, `api/routes_metrics.py` | Log formats, readiness checks, the metrics collector, scratch-folder ownership, the `/metrics` route (ADR-12) | Log anything outside the field whitelist; put identifiers in metric labels |
| `backend/src/vision_lab/cli.py`, `content.py` | The `vision-lab` command; its help text read from the content file | Hold a sentence of its own, or import the HTTP layer's routes |
| `backend/src/vision_lab/service/intake.py`, `local.py` | Admission checks and the synchronous run shared by the server and the command line | Import FastAPI |
| `backend/src/vision_lab/analysis/` | Synthetic scenes, NumPy-vs-OpenCV tables, evaluation suites | Import from `api` |
| `src/content/` | Strict JSON parser, validator, translator, provider | Contain copy |
| `src/api/` | Typed, zod-validated client | Hold UI state |
| `src/lab/` | Catalog loading, run polling (stale-response guard), error text; what is shown and what Run uses (`shownResult.ts`: one reducer for choose, open, finished, removed) | Render markup |
| `src/features/*` | Gallery, inspector, video, results, harness, help | Fetch directly (use `useLab().api`) |
| `public/vision-lab.model.json` | All authored text | Contain code or HTML |
| `samples/` | Generated fixtures and `manifest.json` (SHA-256, source, licence note) | Be edited by hand |
| `tools/` | Sample generation, evidence, benchmark, secret scan, licence inventory, gate runner, dependency audit, wheel build and verification, HTTP smoke test, workflow checker, load runner | Be imported by the app |
| `Dockerfile`, `compose.yaml` | The container image and its run settings (ADR-11) | Publish beyond `127.0.0.1` |
| `backend/requirements*.lock.txt` | Hash-locked installs: runtime, dev, build | Be edited by hand (see CONTRIBUTING.md) |
| `docs/evidence/` | Raw measured JSON and the generated `RESULTS.md`, `licenses.md` | Hold typed-in numbers |

## 5. Platform adapters

Not applicable beyond the two process boundaries above. The only OS-specific code is the retry in
`io/video_source.py::_unlink_with_retry` (Windows refuses to delete a file a codec still holds) and the
Windows-aware cleanup ordering in `service/pipelines.py`.

## 6. Screens and navigation

| Section | Purpose | States handled |
|---|---|---|
| Gallery | Choose a sample (provenance visible) or upload | loading, load failure + retry, empty, unsupported type, too large |
| Inspector | Operation + settings, two panes, pixel tools, measurements, timing, histogram | no source, loading, running + progress, cancelled, failed (coded sentence), stale result kept while a new run is busy |
| Video | Frame timeline, play/pause, per-frame readout and table, motion tracking | no video, running + progress, cancel, missing detection, missing frame list |
| Results | Session runs (refreshed when the section opens), open with the run's own input and settings, manifest download, two-step delete | empty, running, failed, cancelled, delete failed |
| Comparisons | Six measured experiments, tables, pictures, JSON export | idle, running, busy server, unknown identifiers |
| Privacy and help | Privacy model, limits from the server, keyboard help, limitations | limits unavailable |

Navigation is a `<nav>` of buttons with `aria-current="page"`; changing section moves focus to that section's
heading; a skip link focuses `<main>`. Still pictures and video each open in their own section after choosing a source.

## 7. Flows: success, failure, cancel, retry

- **Create.** Body is counted as it streams (413 as soon as the limit is crossed, even without `Content-Length`);
  bytes are sniffed; image dimensions are read from the header only; parameters are validated (unknown names rejected,
  `bool` is not a number, NaN/Infinity rejected, odd-only enforced). Failures are 4xx codes with scalar params.
- **Process.** A worker decodes, times the operator (one warm-up then N runs), writes derived files atomically, and
  records measurements. Corrupt pixels after a valid header fail asynchronously as `corrupt_media`.
- **Cancel / delete.** Cancel sets the event; the worker raises `OperationCancelled` at the next checkpoint, the frame
  generator is closed (releasing the video file), the scratch copy is removed, derived files are deleted, and the
  status becomes `cancelled`. Deleting a running experiment removes it from the session immediately and the worker
  removes its folder on the way out. Shutdown cancels everything and deletes the store directory.
- **Reopen.** Opening a result from Results shows it and makes Run use the same input: the sample by id, or the user's
  file while this page still holds it (at most 64 remembered); otherwise the page says to choose the input again. The
  operator form starts from the run's own operation and settings. Deleting the result on screen clears it, and its
  status line, from every section; a delete the server did not perform is reported in its row.
- **Retry.** The catalog and content loaders expose a retry button; a failed run is retried by pressing Run again.
  A run started while another is in flight abandons the older one; its late responses are ignored.
- **Unknown outcome.** Not applicable: no remote side effects.

## 8. Domain and persistence

- **Operator** = `OperatorSpec(id, kind, group, params, run | make_video)`; parameters are `ParamSpec`s.
- **Experiment** = operator + validated parameters + input identity (sample id or "upload", SHA-256, bytes) +
  status (`queued → processing → completed | failed | cancelled`) + measurements + timing + output digest.
- **Manifest** (`GET /experiments/{id}/manifest`, schema version 1): app/environment versions, input hash with the
  file size it covers (`bytes`; the decoded array size is `decodedBytes` since 2026-11-18, it had overwritten `bytes`), operator,
  parameters, measurements, timing, `outputArraySha256` (shape + dtype + pixel bytes, stable across PNG encoders),
  and note codes. Timing notes say it is wall-clock on one machine, CPU/RSS are process-wide, and processed FPS is
  not camera FPS.
- **Persistence.** Section 8 of ADR-3. Files: `source.npy/png`, `output.npy/png` for stills; `frames/s-NNNN.png` and
  `frames/o-NNNN.png` for video; a video upload exists on disk only inside `scratch/` while decoding.
- **Units/time.** Timestamps are UTC ISO-8601; durations in ms (images) and seconds (video); sizes in pixels.

## 9. API contracts

All JSON is camelCase. Errors: `{"error": {"code", "params", "correlationId"}}` with a stable code and scalar params.
Every response carries `X-Request-ID`; API responses are `Cache-Control: no-store`.

| Method and path | Purpose | Notable statuses |
|---|---|---|
| `GET /health/live`, `/health/ready` | Liveness; readiness: five named checks (`samples`, `operators`, `storage_writable`, `disk_space`, `workers`) plus the sample and operator counts | 200; ready answers **503** with `checks` when any fails |
| `GET /metrics` | Prometheus text format; **only when `VISION_LAB_METRICS=on`**, otherwise 404 | 200 |
| `GET /api/v1/operators`, `/samples`, `/limits` | Catalog, fixtures, server limits | 200 |
| `GET /api/v1/samples/{id}/file`, `/preview` | Fixture bytes; PNG preview (first frame for video) | 404 `unknown_sample` |
| `POST /api/v1/experiments` | multipart: `request` JSON + `file` **or** `sampleId` | 202; 400, 413, 415, 422, 429 |
| `GET /api/v1/experiments`, `/{id}` | List (newest first), poll | 200; 404 (also for another session's id) |
| `POST /api/v1/experiments/{id}/cancel`, `DELETE /{id}` | Cancel; idempotent delete | 202; 204 |
| `GET /{id}/source`, `/output` (`?frame=`) | Derived PNGs only | 404 until completed |
| `GET /{id}/pixel`, `/histogram`, `/frames`, `/manifest` | Inspector data; export | 200; 422 out of range |
| `GET /api/v1/analysis/suites`, `POST /{id}/run`, `GET /{id}/export` | Comparison harness | 429 `analysis_busy` while one runs |

Codes: `invalid_request`, `invalid_parameter`, `unknown_operator`, `unknown_sample`, `unsupported_media_type`,
`corrupt_media`, `unsupported_codec`, `payload_too_large`, `dimensions_too_large`, `duration_too_long`,
`resource_limit`, `not_found`, `cancelled`, `processing_failed`, `forbidden_origin`, `missing_client_header`,
`internal_error`; the web app adds `network` and `bad_response`. Status mapping lives in `errors.py` and is tested.

## 10. Native integration

Not applicable (web app). No camera, microphone, geolocation or payment permission is requested; the CSP
`Permissions-Policy` header explicitly disables them.

## 11. Privacy, security and egress

**Assets:** the user's uploaded files and derived pictures. **Actors:** the local user; any other web page open in
the same browser; any process that can reach loopback.

**Controls and the tests that exercise them** (control IDs informal; this is not an ASVS certification):

| Risk | Control | Negative test |
|---|---|---|
| Other site calls the API | `Sec-Fetch-Site`, `Origin`, custom header, SameSite=Strict cookie | `test_cross_site_requests_are_refused_for_reads_too`, `test_unsafe_methods_need_the_client_header_and_a_same_origin_origin` |
| DNS rebinding | Loopback-only `Host` | `test_non_loopback_host_headers_are_refused` |
| Oversized upload | Count bytes on the stream; per-kind caps; header-only dimension check; frame/duration/side caps re-checked while reading | `test_undeclared_streams_are_cut_off_at_the_limit_not_after` (server pulled < 200 of 10,000 offered chunks), `test_oversized_dimensions_are_rejected_from_the_header_before_decode` (decode proven not called) |
| Decompression-bomb image | Dimensions read from the header; limit 4096 px side / 16 MP | same test, 100,000 × 100,000 header |
| Spoofed type / path | Magic-byte allow-list (PNG, JPEG, MP4, WebM DocType); file names never used | `test_file_name_and_content_type_play_no_part` |
| Cross-session access | Experiments keyed by an unguessable session token; same 404 as "missing" | `test_listing_is_newest_first_and_scoped_to_the_session` |
| Duplicate auth cookie | Request refused | `test_duplicate_session_cookies_are_rejected_and_unknown_tokens_get_a_fresh_session` |
| Error leakage | Coded errors; unexpected exceptions become a sanitised 500 with correlation id | `test_a_crash_inside_an_operator_becomes_a_sanitised_failure`, `test_unexpected_exceptions_become_sanitised_500s` |
| Log leakage | Access log has path only | `test_access_log_has_no_query_cookie_or_body` |
| Resource exhaustion | Quotas (section ADR-3); single analysis run; pending-upload byte cap | `test_quotas_are_enforced_and_refuse_rather_than_evict`, `test_only_one_suite_runs_at_a_time` |
| Leftover files | Atomic writes; safe delete verifies the resolved path is inside the store root; cleanup on cancel/fail/delete/TTL/shutdown; **a killed server cannot clean up, so each store folder carries an owner marker (process id and start time) and the next start removes folders whose owner is gone** (exact name pattern, real directory, readable marker, owner not running; links and unmarked folders are never touched) | `test_cancelling_a_running_video_frees_everything`, `test_temp_store_is_removed_at_shutdown`, `test_scratch.py` (live owner kept, reused pid, no or bad marker, wrong names, plain files, junction, oversize marker, redirection) |
| Content tampering | Strict JSON, schema, parity, no markup; bundled fallback | `src/content/*.test.ts` |
| Secrets in repo | `tools/scan_secrets.py` (9 rules) with positive and negative controls | `test_scan_secrets.py` |

Metadata: derived pictures are freshly encoded, so EXIF/GPS from a source file never reaches output.

**Egress inventory** (`data | destination | purpose | trigger | retention | control`):

| Data | Destination | Purpose | Trigger | Retention | Control |
|---|---|---|---|---|---|
| Uploaded picture/video | Local server process only | Processing | User presses "Open" / "Run" | Image: memory only. Video: scratch file during decode. Derived output: until delete / 30 min idle / shutdown | Delete button, TTL, shutdown cleanup |
| Derived pictures, numbers | Same browser, via loopback | Display | Opening a result | As above | Same |
| Manifest | User's downloads folder | Reproducibility record | User clicks Manifest | User-owned | Contains hash, not contents |
| Service token, media and result | Loopback API and operator-controlled data directory | Verify identity, run an owned experiment, retrieve its output | Authenticated client requests | Token checked per request, derived files retained until delete or fixed TTL | Bearer validation, owner-scoped queries, offline backup policy |
| Language choice | Browser `localStorage` | Convenience | User picks a language | Until cleared | Wrapped in try/catch; app works without it |
| Anything else | **None.** No analytics, telemetry, fonts, CDNs or remote calls; CSP is `default-src 'self'` | | | | Verified: Edge console, network and CSP showed no violation or external request in the browser tests |
| Package names and versions (not the app, not user data) | `api.osv.dev` over HTTPS | Dependency audit | A developer or CI runs `tools/audit_deps.py` (never the server) | Not stored by this project | Standard library only, bounded response, nothing else is sent |
| Package files | PyPI, npm registry, Docker Hub | Installing and building | A developer or CI installs or builds (never at run time of the server) | n/a | Hash-checked installs; base images pinned by digest |

HTTPS and HSTS are not used because the server is loopback HTTP; `Secure` is set on the cookie only when the request
scheme is HTTPS.

**Container (built and run locally, 2026-11-23).** Inside the image the server listens on all interfaces (`VISION_LAB_BIND_SCOPE=container`),
so the **published port is the only network boundary**: `compose.yaml` publishes `127.0.0.1:8000` and a test pins it. The
Host guard still refuses any non-loopback host name. Nothing here makes the app safe to expose to a network; it has no
sign-in (ADR-10).

## 12. Design and accessibility

**Discovery record** (rulebook section 10). References were found with web search on 2026-11-10; only the search
summaries were read, the pages were not opened or fetched. Nothing was copied; they informed layout ideas only.

| Reference | Pattern taken | Fit | Accessibility note | Reuse |
|---|---|---|---|---|
| [Image Kernels Explained Visually](https://setosa.io/ev/image-kernels/) | 3×3 kernel beside the pixel neighbourhood it acts on | Exactly the CV-00 teaching job | Grayscale only, pointer-driven: this app adds colour, keyboard and text | Ideas only |
| [ImageJ Pixel Inspection Tool](https://imagej.net/ij/plugins/pixel-tool/index.html) | Values of the pixel and its surroundings; arrow keys nudge the cursor | Same readout, keyboard first | Desktop tool; keyboard nudging is the model for the pane buttons | Ideas only |
| [OpenCV 5.x imgproc tutorials](https://docs.opencv.org/5.x/d7/da8/tutorial_table_of_content_imgproc.html) | Operation described next to its parameters | Basis of the per-operation explanations | Static docs | Ideas only |

**Two directions compared.** *A, instrument console*: dark, dense, panels everywhere; strong for experts, hard to
read at 320 px and for long explanations. *B, lab notebook*: light-first with automatic dark, explanation next to the
control, generous spacing, monospace only for numbers. **Chosen: B** because the user's job is learning, and B makes the
"what is happening" text first-class.

**System.** Semantic tokens in `src/styles/tokens.css` (light and dark, plus `prefers-reduced-motion` handling in
`base.css`); system font stacks only (no remote fonts); 44 px minimum targets; visible `:focus-visible` outline;
`aria-current` for the active section; status messages use `role="status"`/`alert`; every derived picture has a text
alternative, every chart a table alternative; colour is never the only signal (evaluation overlays use white / orange /
cyan and say so in the caption).

**Verified in a real browser** (Edge 157, Windows 11): axe-core with the WCAG 2.0/2.1/2.2 A and AA tags, including
colour contrast, on the gallery, inspector (with its histogram table open), results, help, video, comparisons, in
light and dark; no horizontal page scroll at 320, 768 and 1280 px; 44 px target for the Run button; 200% text zoom
keeps controls on screen; a keyboard-only path (skip link → sample → arrow keys on the picture) with a visible focus
indicator. **Not verified:** real screen readers, real phones, high-contrast mode, RTL (no RTL locale ships).

## 13. Build, test and release

`node tools/check.mjs` runs, in order: `tsc --noEmit`, ESLint (size, complexity, a11y and hooks rules), Vitest with
coverage thresholds of 90% on all four metrics, the production build, Ruff, strict mypy, pytest with line and branch
coverage (fail under 90), the catalog-fixture contract check, and the secret scan. `--e2e` adds Playwright. Latest
measured results are in section 16. Product version `0.1.0` lives in `package.json` and `backend/pyproject.toml`
(and `vision_lab.__version__`); there is no installer, release or deployment. CI is defined in
`.github/workflows/ci.yml` with SHA-pinned actions and minimum permissions but **has never run**.

Operation is described in [runbook.md](runbook.md): service targets with their measured basis, health, logs, metrics,
deploy and rollback, and an incident table. `tools/load_test.py` produces `docs/evidence/load.json`;
`tools/verify_container.sh` is the single definition of "the image works", used locally (inside WSL2 or Linux) and by CI.

Since 2026-11-17 there are also: `--audit` (dependency advisories from OSV, with an expiring allow-list), `--package`
(build the wheel, install it from the runtime lock into a clean virtual environment outside the checkout, then drive the
`vision-lab` command and a real server over HTTP), and a workflow-file check that runs in every `check.mjs`. Python
installs are hash-checked from three lock files (runtime, dev, build). The CI file gained a Linux wheel job and a
container job; **neither has run**. There is still no release process: nothing is signed, published or deployed, and
the repository has no licence (an owner decision).

## 14. Requirements traceability

Statuses: **verified** (executed, evidence named), **partial**, **unverified**, **N/A**.

| Capability | Acceptance | Owner / path | Status | Evidence | Risk |
|---|---|---|---|---|---|
| Fixtures with licence/source/checksums | Register + SHA-256, verified at startup | `samples/manifest.json`, `service/samples.py` | verified | `test_every_fixture_matches_its_recorded_checksum_and_has_provenance`; startup refuses a mismatch | WebM bytes not reproducible across regeneration (muxer data); committed bytes are authoritative |
| Deterministic transforms, numerical tests | Expected outputs, tolerances stated | `core/*`, `tests/test_convolution.py`, `test_pixels_resize.py` | verified | 8 kernels × 4 borders bit-exact vs `cv2.filter2D`; NumPy grayscale bit-exact vs OpenCV 4.14; nearest bit-exact; bilinear ≤ 1 level | Constants differ in older OpenCV (documented) |
| One transform in NumPy, compared numerically | Hand-written correlation, grayscale, resize | `core/convolution.py`, `resize.py`, `pixels.py` | verified | Comparison panel + harness suites | None |
| Oversized/invalid input refused without expensive decode | Header-only checks, stream limits | `io/images.py`, `api/middleware.py` | verified | Decode proven not called; stream cut-off test | Container metadata can lie: re-checked while reading |
| Cancellation frees owned resources; no leftover temp media | Cancel, delete, shutdown, queued cancel | `service/runner.py`, `pipelines.py`, `store.py` | verified | Four tests in `test_video.py`; found and fixed a Windows file-lock defect | Single image ops are not interruptible mid-call |
| Comparison export has input hash, version, parameters, timing | Manifest | `service/manifest.py` | verified | `test_run_a_sample_and_read_every_derived_artifact` | Timing is one machine |
| Keyboard-operable local UI, responsive widths | Real browser | `src/features/*` | verified (automated) | `tests/e2e/sections.spec.ts`, axe, three widths | No real AT or devices |
| README, architecture/ADR, 3 failed examples, learning notes, real screenshots | Docs | `README.md`, this file, `docs/learning.md`, `docs/screenshots/` | verified | Screenshots captured by the browser tests | Learning notes need the developer's review |
| Image pipeline; filters; thresholds; morphology; contours; perspective | Slices 1–3 | `core/catalog_*.py` | verified | 16 operators × 6 samples run deterministically | Real photographs untested |
| Video: FPS, sampling, background subtraction, centroid tracking, timeline | Slice 4 | `core/video.py`, `features/video/` | verified | 349/141/12 tests; evaluation suite `motion` | MOG2 loses stopped objects (measured) |
| Comparison harness with failure examples and downloadable manifest | Slice 5 | `analysis/`, `features/harness/` | verified | `docs/evidence/RESULTS.md` | Synthetic scenes only |
| Content in one `public/vision-lab.model.json`, locale parity, fallback | Rulebook 12 | `src/content/`, `public/` | verified | Contract test; failure → bundled copy + retry | Spanish unreviewed by a native speaker; RTL untested |
| Coverage ≥ 90% each metric; ≥ 95% critical logic | Rulebook 16 | Vitest, pytest | verified (with caveat) | Section 16; critical modules 100% | Python function coverage is not measurable with coverage.py |
| Web vitals p75, field performance | Rulebook 15 | n/a | unverified | Not measured | No field data exists |
| Hosted CI run | Rulebook 17 | `.github/workflows/ci.yml` | unverified | File only; YAML not machine-parsed locally | May need fixes on first run |
| Learning checkpoints M0–M5 | Developer teach-back | `docs/learning.md` | **pending the developer** | Questions written; no answers recorded | Cannot be certified by the agent |
| Installable package (wheel) runs outside the checkout | Clean venv from the runtime lock; CLI and HTTP smoke test | `tools/build_package.py`, `verify_wheel.py`, `smoke_http.py`, `assets.py` | verified (Windows, one run) | Section 16, 2026-11-17 | Linux and macOS untried; CI job unobserved |
| Command line: one operation on one file | Same pipeline and manifest as the server | `cli.py`, `service/local.py`, `service/intake.py` | verified | `test_cli.py`; digest equals the server's for the same input | Video codecs as limited as the server's |
| Container image | Builds, runs read-only, passes the smoke test | `Dockerfile`, `compose.yaml`, `tools/verify_container.sh`, `tsconfig.build.json` | verified (WSL2, one machine, 2026-11-23) | Section 16; static policy tests; `webStage.test.ts` | CI job never run; no vulnerability scan of the image; BuildKit and the legacy builder both built it |
| Dependency vulnerability gate | Every pinned package checked against OSV, with a positive control | `tools/audit_deps.py`, `audit-allowlist.json` | verified (online, one date) | Section 16 | Does not cover bundled native codecs or runtimes |
| Hash-locked, split dependency locks | Runtime lock has no dev tools; installs use `--require-hashes` | `backend/requirements*.lock.txt`, `test_locks.py` | verified | Clean-room install, section 16 | Lock regeneration is manual |
| Service ownership, storage, retention and recovery | ADR-10 | service API and SQLite store | implemented locally | `test_service_profile.py`, `test_service_recovery.py` | External provider integration and shared ingress pending |
| Real readiness; graceful shutdown that cancels first | Brief E3, E5 | `service/health.py`, `service/runner.py`, `api/app.py` | verified | `test_readiness.py`, `test_video.py`; 0.26 s stop of a running job | A single operator call cannot be interrupted |
| Structured logs with correlation ids and a field whitelist | Brief E1 | `logging_setup.py`, `api/middleware.py` | verified | `test_logging.py` | Stack text may name server paths: logs are for the operator, not the user |
| Metrics endpoint, bounded and off by default | Brief E2 | `service/metrics.py`, `api/routes_metrics.py` | verified | `test_metrics.py` (format, cardinality bound, threads, no secrets, off by default) | Never scraped by a real Prometheus; alert rules unverified |
| Load and capacity numbers | Brief Phase 3 | `tools/load_test.py`, `docs/evidence/load.json` | verified (one machine, one run) | Section 16; client and server counted 1,440 jobs each | Not a capacity guarantee; no other hardware |
| Runbook and service targets | Brief E4 | `docs/runbook.md` | partial | Targets derived from the load data | Proposals, not field data; rollback by reinstalling the previous version was not rehearsed |
| Backup, restore, secret rotation | Brief D4, E4 | n/a | **N/A** for this profile | Nothing is persisted and there are no secrets | Required for the service profile |
| User scenarios, each with a tagged test | Program QA standard (05); owner request 2026-11-17 | [test-scenarios.md](test-scenarios.md), `tests/unit/scenarios.test.ts` | verified | 144 scenarios, all 137 automated ones tagged, checked on every run | 7 manual scenarios not done |
| Cross-screen user journeys (reopen, delete, upload, refusals, server outage) | Rulebook 12, 16; owner request 2026-11-17 | `src/lab/shownResult.ts`, `LabProvider.tsx`, `features/results/` | verified | `App.journeys.test.tsx` (12), `tests/e2e/journeys.spec.ts` (5) | Real devices and other browsers untried |
| Commit / push / release | Authorisation | n/a | **not done** | Repository has no commits | Work exists only in the working tree |

## 15. Known limits and residual risks

- Samples are synthetic: the algorithms' behaviour on real footage is not measured. Tracking accuracy figures apply to one
  clip with one moving disc.
- Timings are from one AMD Ryzen 7 7840HS / 31 GB machine; they vary by run and say nothing about other hardware.
- MP4 (`mp4v`) and WebM (VP8) decode were verified with this OpenCV wheel only; H.264/HEVC/AV1 are not claimed.
- `VideoCapture` needs a path, so uploads are written to a scratch file during decode; non-ASCII temp-directory paths
  are not tested.
- Node 22.13.1 is below what `jsdom` 31 needs, so `jsdom` 29.1.1 is pinned. ESLint 9 is flagged end-of-life by npm;
  ESLint 10 is blocked by `eslint-plugin-jsx-a11y` peer ranges (checked 2026-11-10).
- Three dev-only dependencies are MPL-2.0 (`certifi`, `pathspec`, `axe-core`): not shipped, listed in
  `docs/evidence/licenses.md` for review.
- The repository licence has not been chosen by the owner.
- The local profile has opt-in metrics and an [operator runbook](runbook.md). The authenticated service API also runs on loopback. ADR-10 records the controls pending for shared exposure. The wheel and CLI support single-user local operation.
- Decoding of untrusted media still happens in the server process (an operator call cannot be interrupted, ADR-7).
- The 20-session cap is global and anonymous: a process on the machine can hold every session until the 30-minute idle expiry.
  A refusal sent before a large upload has been read can reach the client as a connection reset rather than a readable 429
  (seen on Windows during the load test).
- Load figures are one machine, one run, loopback; one forced (not graceful) server stop was seen once during tool development
  and could not be reproduced in three later runs.
- Scratch folders left by servers that ran **before** the owner marker existed carry no marker and are never swept; a symbolic-link test is skipped on accounts that cannot create links, and the explicit junction guards are defence in depth (`shutil.rmtree` also refuses a junction), so they are proven by the outcome, not individually.
- The dependency audit covers package versions only: not OpenCV's bundled codecs, not the Python or Node runtimes.
- The dependency audit has no exceptions. The one it carried (picomatch, GHSA-fc5q-39xc-vjpf) was withdrawn upstream on
  2026-11-18 and the audit flagged the entry as stale. Advisories change; the audit is re-run on every `--audit` gate and weekly in CI.
- The container needs the Docker bridge's MTU set to the host's where the host's is below 1500 (WSL2 reports 1380): without
  it every download inside an image build is reset (`runbook.md` section 8).
- `mermaid` 12.2.0 (MIT, development only: it parses the documentation's diagrams in a test) brings `elkjs` (EPL-2.0) and
  `khroma` (no licence field; its own licence file is MIT). None of them is in the wheel or the web build; they are
  listed for review in `docs/evidence/licenses.md`.
- A forced stop (Playwright stops its server that way on Windows, as does a crash) leaves the server's temporary folder
  until the next start removes it (STO-05); a stop with Ctrl+C removes it at once.

## 16. Dated checks

All on 2026-11-11 unless noted, Windows 11 Home 10.0.26300, Python 3.13.15, Node 22.13.1, Microsoft Edge 157.0.4341.46,
revision: working tree on `main` with **no commits yet**.

| Check | Command | Result |
|---|---|---|
| Type check | `tsc --noEmit` | passed |
| Lint (web) | `eslint .` | passed (0 warnings) |
| Unit/component tests (web) | `vitest run --coverage` | 141 passed in 11 files; statements 98.99%, branches 92.31%, functions 98.56%, lines 99.46% |
| Production build | `vite build` | passed; JS 495.96 kB (147.81 kB gzip) |
| Lint (Python) | `ruff check src tests ../tools` | passed |
| Types (Python) | `mypy src` (strict) | passed, 51 files |
| Backend tests | `pytest --cov --cov-branch` | 349 passed; lines 98.56%, branches 92.21%; function coverage: not supported by coverage.py |
| Critical modules | same run | `api/middleware`, `config`, `core/convolution`, `core/geometry`, `core/params`, `core/pixels`, `io/images`, `io/sniff`, `service/runner`: 100% lines and branches; `io/video_source` 92.6% / 79.2%; `service/store` 95.2% / 80.8% |
| Contract fixture | `dump_catalog.py --check` | up to date |
| Secret scan | `scan_secrets.py` | 168 files, 9 rules, 0 findings; working tree only (no Git history exists) |
| Browser tests | `playwright test` (Edge) | 12 passed: image flow, video, comparisons, results download, axe light+dark, keyboard path, 320/768/1280 reflow, 200% zoom, Spanish |
| Clean-room install | fresh venv from `requirements.lock.txt` (`pip install -r` then `pip install --no-deps -e backend`), then pytest | 349 passed |
| OpenCV 5.0.0.93 | pytest in a throwaway venv | 348 passed, 1 failed: `test_committed_pictures_equal_a_fresh_generation` for `card-perspective`: `warpPerspective` with `BORDER_TRANSPARENT` differs in 3,359 of 120,000 pixels (max 138, mean 0.32). All numeric assertions, including the 15-bit grayscale constants, held. |
| Licence inventory | `licenses.py` | 40 Python and 356 npm packages; 6 entries flagged for human review (MPL-2.0, dev only) |
| Benchmark / evaluation | `benchmark.py`, `evaluate.py` | `docs/evidence/RESULTS.md` |

Headline measured results (full tables in `docs/evidence/RESULTS.md`): hand-written NumPy 3×3 correlation took 217.6 ms
against `cv2.filter2D` at 2.2 ms on a 1920×1080×3 picture (97× slower, bit-identical output); motion tracking processed
1,400 fps of busy time (131 fps including saving) on a 30 fps clip. These are measurements of this machine, not
targets.

Defects found by the tests during this build (kept as evidence the tests are doing work): NumPy grayscale used the older
14-bit constants and differed from OpenCV 4.14 by 1 level; the `shapes` sample's gradient overlapped the shapes so
"find the shapes" found the background; cancelling a video on Windows left the scratch file locked and masked the
cancellation; the "try this" button only filled the form instead of running; failures before an experiment existed named a
parameter by its raw id; the content validator threw a raw `SyntaxError` on a bad default-locale message; the
duplicate-cookie error carried a reason that no translation handled.

### 2026-11-17: hardening, phases 0 and 1 (packaging, command line, locks, audit)

Windows 11 Home 10.0.26300, Python 3.13.15, Node 22.13.1, Microsoft Edge (channel `msedge`; version not re-read),
16 logical cores. Revision: working tree on `main`, **no commits**. Every row was executed on this machine on this date
unless it says "not run". Coverage of `tools/` is not measured (they have tests for their decisions, not a coverage gate).

| Check | Command | Result |
|---|---|---|
| Baseline before any change | `node tools/check.mjs --e2e` | exit 0: 141 web, 349 backend (97.62 % combined), 12 Edge, secret scan 0 |
| F1 reproduced under load | `node tools/under-load.mjs --burners=N -- vitest run --coverage` | 32 busy threads: passed (45 s against 19 s idle). 64: **1 failed** (15 s test timeout). 128: **4 failed** (three timeouts and the original 1 s `findBy` wait) |
| F1 fixed, same load | same | 64: 141 passed in 149 s. 128: 141 passed in 230 s |
| **Final code, three runs in a row** | `node tools/check.mjs --e2e --audit --package` | **A** idle 18:53, exit 0 (1 m 46 s). **B** under 64 busy threads 18:55 to 19:14, exit 0 (19 m 1 s). **C** idle 19:14, exit 0 (1 m 50 s). Five full series were run in total; each of the first four, on earlier code, found a defect (below) and the fifth is the one recorded here. The load run is not a performance claim: it shows nothing times out or races on a saturated machine |
| Gate detail (run C) | same | 155 web tests (statements 98.99 %, branches 92.33 %, functions 98.56 %, lines 99.46 %); 489 backend tests (1 skipped: the symbolic-link case, this account cannot create links), 98.17 % combined (new modules `assets`, `cli`, `config`, `content`, `intake`, `local`, `scratch`: 100 %); ruff and strict mypy clean; 12 Edge tests; secret scan 208 files, 9 rules, 0 findings; 3 workflow files parsed |
| Defects the load runs found (none showed on an idle machine) | see CHANGELOG "Fixed" | (1) shutdown waited for a running job instead of cancelling it (3.4 s to 0.26 s after the fix); (2) a 20 px horizontal overflow at 200 % text size that the old test measured too early to see (red on the old CSS, green on the fix); (3) a replaced pixel request could overwrite the newer pixel with its late answer (test failed first); (4) test windows too short for a busy machine (1 s Testing Library, 5 s Playwright `expect`, 15 s shutdown); (5) a killed server left its scratch folder in the temp directory for ever (about 8 MB per browser-test run; 34 folders found), now removed by an owner marker and a start-up sweep: after three Playwright runs only the last run's folder remained |
| Clean-room install, dev lock | new venv from `requirements-build.lock.txt` + `requirements-dev.lock.txt` with `--require-hashes`, `pip check`, pytest | passed: 358 tests at that point, before the new command-line tests were added |
| Wheel | `python tools/build_package.py` | `vision_lab-0.1.0-py3-none-any.whl`, 882,063 bytes, 76 files (9 sample files, 5 web files), sha256 `73fa88c6…dbb82` for the last build. Builds are not claimed reproducible byte for byte |
| Wheel in a clean environment | `python tools/verify_wheel.py` | passed on every run above: runtime lock only (19 packages, no pytest, ruff or mypy), imported from the new environment not the checkout; `vision-lab` version, check-samples (8), operators (18), run; Spanish help read from the bundled content file; server on a free loopback port; HTTP smoke test (health, web app and headers, picture run, pixel, manifest download, delete, upload, video run, three refusals); graceful shutdown |
| Command line equals server | `test_cli.py` | the same input gives the same output digest by both routes, and the same error codes for 15 bad inputs |
| Dependency audit | `python tools/audit_deps.py` against api.osv.dev | 37 PyPI and 395 npm packages, positive control detected. Found `minimatch` GHSA-g3hv-75wg-m249 (fixed by `typescript-eslint` 8.73.0) and `picomatch` GHSA-fc5q-39xc-vjpf (no fixed release; triaged, expires 2026-12-17). `npm audit` agreed on both. Does **not** cover OpenCV's bundled codecs or the runtimes |
| Workflow files | `node tools/check_workflows.mjs` | 3 files parse and meet the rules (SHA-pinned actions, minimum permissions, timeouts, no `pull_request_target`, no untrusted text in scripts); an unpinned action in a test copy is rejected. Action SHAs re-verified against their tags with `git ls-remote` |
| Base-image digests | Docker Hub registry API | `python:3.13.15-slim-bookworm` and `node:22.13.1-bookworm-slim` resolved to the digests pinned in the Dockerfile. This proves the tags exist, nothing more |
| **Not run** | | `docker build` and the container (no Docker, no WSL); hosted CI, including the Linux wheel job (nothing pushed); macOS and Linux anywhere; Firefox and WebKit; a real screen reader or phone; field web vitals; non-ASCII temp paths; decoder fuzzing; OpenCV 5 against the new code; a native review of the Spanish `cli.*` help sentences |

### 2026-11-17 (later): phase 3, operability (ADR-12)

Same machine and environment as the block above; revision still the uncommitted working tree.

| Check | Command | Result |
|---|---|---|
| **Final code, three runs in a row** | `node tools/check.mjs --e2e --audit --package` | **A** idle 20:04, exit 0 (1 m 53 s). **B** under 64 busy threads 20:06 to 20:19, exit 0 (13 m 29 s). **C** idle 20:19, exit 0 (1 m 52 s) |
| Gate detail (run C) | same | 155 web tests (statements 98.99 %, branches 92.33 %, functions 98.56 %, lines 99.46 %); 521 backend tests (1 skipped, the symbolic-link case), 98.21 % combined, new modules `health`, `metrics`, `logging_setup`, `routes_metrics`, `scratch` at 100 %; ruff and strict mypy clean; 12 Edge tests; secret scan 219 files, 0 findings; 3 workflow files parsed; wheel built and verified in a clean environment; OSV audit 0 findings (one reviewed exception) |
| Readiness | `test_readiness.py` | healthy lists five checks; a full disk, an unwritable store, a stopped worker pool and a check that raises each give 503 naming the check and never the cause; liveness stays 200; failures logged once per change, recovery once |
| Logs | `test_logging.py` | one JSON line per record; only whitelisted fields (cookie, authorization and body attached to a record never appear); a message with a newline and a forged JSON object stays one line; stack bounded; installing the handler twice does not duplicate lines and does not remove someone else's handler (a first version did; the tests caught it) |
| Metrics | `test_metrics.py` | text format and cumulative histograms; label escaping; series bounded at 200 routes with unknown methods folded; 8 threads lose nothing; route templates not identifiers; no cookie, query or request id in the output; 404 unless switched on; same Host check as other routes |
| Load test | `python tools/load_test.py --runs-per-client 12` | 8 scenarios x 1, 2, 4 and 8 simultaneous users = 1,440 jobs, all completed; the client counted 1,440 and the server's own `/metrics` counted 1,440; server stopped gracefully. Table in `docs/evidence/RESULTS.md` |
| Defects in my own tool, found and fixed while building it | see CHANGELOG | (1) it opened a new TCP connection per request and exhausted Windows' ports at 8 users (now one keep-alive connection per user, as a browser does); (2) it sampled the memory of the virtual-environment launcher (4.1 MB) instead of the server (74 MB idle): the column was wrong and would have been published, caught by reading the table; (3) it reused the default 20-session cap and ended its own test |
| Observed, not fixed | | a refusal sent before a large upload is read (session cap) reached the client as a connection reset on Windows; one server stop during tool development was forced rather than graceful and did not recur in three later runs. Both are recorded in section 15 |
| WSL2 for the container check | one Windows permission prompt, approved by the owner | WSL 3.0.5 installed (free, built into Windows) and enabled the Virtual Machine Platform feature, **which needs a reboot that has not happened** (last boot 19:21, install 19:33). Ubuntu and Docker Engine are therefore not installed and `tools/verify_container.sh` has **never run**: the image remains unbuilt |

### 2026-11-18: user scenarios and a QA pass against the running app

Same machine and environment as above; revision still the uncommitted working tree. The owner asked for the app to be
tested as a QA engineer would, by user journeys rather than coverage, with a guide ([guide.md](guide.md)); the
program's `05_QA_SCENARIO_TESTING_STANDARD.md` sets the format ([test-scenarios.md](test-scenarios.md)).

| Check | Command | Result |
|---|---|---|
| **User scenarios** | `npx vitest run tests/unit/scenarios.test.ts` | **144 scenarios** (60 P1, 63 P2, 21 P3) in 16 features; all **136 automated** ones are cited by at least one test (`[ID]` in 112 test titles, `# Scenario [ID]` above 243 pytest tests, 2 tools), in 44 files; no test cites an unknown ID; positive control passes. **8 manual** scenarios: none done |
| **QA pass against the running app** | scratch scripts against real servers on free loopback ports (not kept) | 11 browser journeys in Edge; hostile file names; two tabs; the server killed mid-run (`Working… 0 of 60 frames`) and restarted with the page open; 17 API probes over a real socket. **11 defects found** (2 P1, 6 P2, 3 P3), each reproduced by a failing scenario test, fixed, and the journey repeated on the rebuilt app; detail in test-scenarios.md section 18 |
| Mutation check | loosen the remembered-files bound by one, run `shownResult.test.ts`, restore | the bound test failed; restored bytes identical |
| Diagrams | `npx vitest run tests/unit/diagrams.test.ts` (Mermaid 12.2.0 parser, new dev dependency) | the two architecture diagrams, parsed for the first time, and the journey diagram are valid; positive control refused |
| **Full gate** | `node tools/check.mjs --e2e --audit --package` | **exit 0 in 2 min 40 s**: web 185 tests in 16 files (statements 99.04 %, branches 92.68 %, functions 98.61 %, lines 99.48 %); backend 522 passed, 1 skipped, 98.21 % (`service/manifest.py` 100 %); ruff, strict mypy, ESLint, TypeScript clean; 17 Edge tests; secret scan 227 files, 0 findings; wheel built, installed clean and smoke-tested; OSV audit of 37 PyPI and 511 npm packages, 0 findings, positive control detected |
| Not done | | the manual scenarios (screen reader, phone, Firefox/Safari, real photographs and phone video, non-ASCII temp path, native Spanish review, container); Windows has still not restarted, so Docker cannot run (firmware virtualization is enabled, so the restart should be enough) |

### 2026-11-23: the container, built and run for the first time

Windows had restarted (boot 17:08), so WSL2 could start. Everything installed is free: Ubuntu 24.04 (Microsoft's WSL
distribution), then from Ubuntu's own repository `docker.io` 29.1.3, `docker-buildx` 0.30.1 and `docker-compose-v2` 2.40.3.
No account, no paid product, nothing pushed or published. Revision still the uncommitted working tree.

| Step | Command | Result |
|---|---|---|
| Engine | `docker run hello-world`, `docker info` | Docker 29.1.3, overlayfs, cgroup v2, 16 CPUs, 15.2 GiB |
| Run 1 | `bash tools/verify_container.sh` | **failed after 17 minutes** in `npm ci`: every npm download inside the build was reset (`ECONNRESET`, "Exit handler never called"). Cause: WSL2's network MTU is 1380 and Docker's bridge uses 1500. Proved before fixing: a download from a container timed out; after setting `{"mtu": 1380}` in `/etc/docker/daemon.json` the same 728 KB file took 0.47 s and `npm ci` took 11 s. An environment setting, not a project change |
| Run 2 | same | **failed in the web stage**: `TS2307`, the stage type-checked a test that imports `tools/check_workflows.mjs`, which it does not copy. **A real defect in the Dockerfile**, invisible until the first real build |
| Fix, test first | `npx vitest run tests/unit/webStage.test.ts` | the test rebuilds the stage's file tree from the Dockerfile's COPY lines and type-checks it; it reproduced the exact error without Docker, then passed after the stage was changed to copy and check only what ships (`tsconfig.build.json`); a positive control proves it can fail |
| Run 3 | same | **passed** on the legacy builder: image 141 MiB; healthy; HTTP smoke test; uid 10001; read-only root (writing `/app` fails); `/tmp` writable; no pytest, ruff or mypy; `/metrics` 404; JSON logs; stop exit code 0. It printed "stopped cleanly in **-2s**": the VM's wall clock stepped back, so the grace-period check measured nothing (exit code 0 still proved a clean stop) |
| Fix, test first | `pytest tests/test_packaging.py` | the script test now requires `/proc/uptime` and forbids `date +%s`; it failed first; the script was fixed |
| Run 4 | same, after installing `docker-buildx` so the builder matches CI's (BuildKit) | **passed**: same checks, same 141 MiB, stopped in 0 s, exit 0, no "legacy builder" warning |
| Compose | `docker compose up --build`, then `down --rmi local` | `compose.yaml` validates; the service is healthy; **user 10001:10001, read-only root, `cap_drop ALL`, `no-new-privileges`, 256 pids, 3 GiB**; `8000/tcp -> 127.0.0.1:8000`; the HTTP smoke test passes; `down` stops it in 1 s. Leftovers from my own failed builds were found and removed (container IDs checked against the build log) |
| Dependency audit | `python tools/audit_deps.py` | the gate **failed**: `allow-list entry GHSA-fc5q-39xc-vjpf for picomatch matches nothing; remove it`. Checked, not assumed: OSV shows that advisory *withdrawn on 2026-11-18*, and four raw queries for the installed picomatch 4.0.7 return no advisory (a control, 4.0.3, returns the two older ones). Entry removed; audit: 0 findings, 0 allow-list problems, 37 PyPI and 511 npm packages, positive control detected. (My own first query was wrong: PowerShell's case-insensitive `-replace 'VER'` also rewrote the word "version" in the JSON, which listed every advisory ever filed; the raw queries settled it) |
| **Full gate** | `node tools/check.mjs --e2e --audit --package` | **exit 0 in 2 min 21 s**: web 188 tests in 17 files (statements 99.04 %, branches 92.68 %, functions 98.61 %, lines 99.48 %); backend 522 passed, 1 skipped, 98.21 %; ruff, strict mypy, ESLint, TypeScript clean; 17 Edge tests; secret scan 229 files, 0 findings; wheel built, installed clean and smoke-tested; audit 0 findings |
| Not done | | the container job in hosted CI (nothing is pushed); a vulnerability scan of the image; behaviour of the container under load or over time; macOS and Docker Desktop; the 7 manual scenarios |

### 2026-11-27: local service ownership and recovery

Windows 11, Python 3.13.15 and Node.js 22.13.1. The repository was on an unborn `main` with no
remote. The tests used the repository's synthetic samples and ephemeral RSA-signed access tokens
for two distinct test subjects. No provider account was needed.

| Check | Command or procedure | Result |
|---|---|---|
| Workbench baseline and compatibility | `node node_modules/@playwright/test/cli.js test --grep 'RUN-01\|RES-13\|RES-14'` before edits, then the full Edge gate | Three baseline checks passed. The final image scenario found three contours, inspected pixel `(29, 29)` and parsed the downloaded manifest for that same run. |
| Focused API tests | The focused command in the next-milestone section | 70 passed. Covered signed identity, owner denial despite forged owner fields, real uploads, idempotency, per-owner and global quotas, stream abort, retention and cleanup retry. |
| Forced interruption and restored ownership | `node tools/run-python.mjs -m pytest -q backend/tests/test_service_recovery.py` | Over real HTTP, the owner read a PNG while the other subject's read and delete returned 404. The test killed a server after an active job wrote a partial PNG. Restart reported `failed` with reason `interrupted` and removed the partial output. An isolated offline restore served byte-identical completed output to its owner. Owner deletion returned 204 and subsequent read returned 404. |
| Firefox and non-ASCII scratch | Local Firefox 159.0 through geckodriver 0.37.1 and the built UI | Passed the workbench tour including restart, language persistence and the invalid file path. The synthetic MP4 sampled and tracked under `vidéo-ñ`. Raw scratch media was reclaimed after processing and shutdown emptied the scratch root. |
| Full local gate | `node tools/check.mjs --e2e --audit --package`, exit 0 | 554 backend passed and 1 skipped (Windows symbolic-link privilege), 98.20% combined coverage. Identity, service routes and worker coverage reached 100%. Durable store combined coverage reached 95%. 188 web tests and 17 Edge 158 tests passed. Ruff, strict mypy, ESLint, TypeScript, scenario and catalog contracts and workflow files passed. Secret scan reported 0 findings. OSV reported 0 findings across 41 PyPI and 511 npm packages, with the positive control detected. The wheel built, installed from its runtime lock and passed the HTTP smoke test. |

Earlier full-gate runs reached the secret scan and picked up files from a temporary dependency resolver and browser profile.
The tools moved to an excluded virtual environment. The final scan passed with its source scope and rules intact.

**For the program ledger.** CV-00 remains in hardening. The local ADR-10 milestone covers verified
identity, ownership, SQLite and file retention, quotas and recoverable job records. The owner still
has five manual scenarios (own photos, phone clip, native Spanish, NVDA and touch on a physical device),
M0–M5 and ADR-10 teach-backs, and license, hosting and first-commit decisions. External provider
integration, browser sign-in, shared ingress and OS-enforced decoder isolation remain open.

## 17. Extension rules

1. A new operator is one `OperatorSpec` in a `catalog_*.py`; add its text to **both** locales (the contract test lists what is
   missing) and regenerate `tests/fixtures/catalog.json`.
2. Compute in Python; the web app never recomputes numbers.
3. Any new limit goes in `config.Limits`, is enforced before the expensive step, and is surfaced through `/api/v1/limits`.
4. Any new file the server writes goes through `ExperimentStore.write_bytes` (atomic, capped, cancellable).
5. New user-facing text only in `public/vision-lab.model.json`; keys stay stable, placeholders match across locales.
6. Do not add a network call, telemetry or a remote font without an ADR and an egress-table row.
7. CV-01 and later projects get their own repositories; nothing here should grow into them.
