# Vision Lab: understand it, run it, test it

This guide is for someone meeting Vision Lab for the first time: the owner, a reviewer, or a new contributor. It explains
what the application does, how its parts fit together, how to run it on your own computer, and how it is tested. Read
it top to bottom once; afterwards the section headings work as a reference.

Deeper material lives elsewhere: decisions and evidence in [architecture.md](architecture.md), operating the server in
[runbook.md](runbook.md), the concepts behind each operation in [learning.md](learning.md), and every user scenario with the test
that proves it, plus the latest QA pass, in [test-scenarios.md](test-scenarios.md).

## Contents

1. [What Vision Lab is](#1-what-vision-lab-is)
2. [What a user does with it](#2-what-a-user-does-with-it)
3. [How it works inside](#3-how-it-works-inside)
4. [Run it on your computer](#4-run-it-on-your-computer)
5. [A ten-minute tour that is also a smoke test](#5-a-ten-minute-tour-that-is-also-a-smoke-test)
6. [How it is tested](#6-how-it-is-tested)
7. [Troubleshooting](#7-troubleshooting)

## 1. What Vision Lab is

Vision Lab is a workbench for looking at how computers process pictures and video. You open a picture or a short
clip, apply a named operation (blur, edge detection, thresholds, shape finding, perspective correction, motion
tracking and others), and then inspect the result pixel by pixel, with numbers, timings and a downloadable record of
exactly what ran.

Three properties shape everything else:

- **It runs entirely on your machine.** The browser page talks to a Python server on the same computer
  (`127.0.0.1`). Nothing is uploaded to the internet; there is no account, analytics, camera access or remote font.
- **Every number is measured, not invented.** Timings come from running the operation; the comparisons re-run real
  experiments on scenes whose right answers are known; the manifest records the input's SHA-256.
- **It is honest about failure.** A refused file, a run that failed, a server that went away: each produces a
  translated sentence and, where useful, a reference id you can find in the server log.

This tour uses the default workbench. Its results live in temporary storage and expire when the
server stops. The opt-in service API has its own setup and retention policy.
[Service runbook](runbook.md#10-advanced-multi-user-service-experimental)

## 2. What a user does with it

The page has six sections, reached from the bar at the top. These are the journeys the tests are written around.

| Section | What you do there | What you should see |
|---|---|---|
| **Gallery** | Pick one of eight generated samples, or open your own PNG/JPEG picture or MP4/WebM clip | Each sample's size, licence and source; a clear refusal for the wrong type or size before anything is sent |
| **Inspector** | Choose an operation, adjust its settings, press **Run**; click or arrow-key to any pixel | Source and result side by side, pixel values (RGB, HSV, gray, 3×3 neighbourhood), measurements, timing, histogram |
| **Video** | Sample a clip's frames or run motion detection; scrub or play the timeline | Each frame's source and result, the tracked blob's position, processing speed separated from the clip's frame rate |
| **Results** | See every run of this session; reopen one, download its manifest, delete it | Status (working, completed, failed, cancelled), speed, and a two-step delete |
| **Comparisons** | Re-run one of six measured experiments | Tables and pictures computed on your machine, with the library versions used, and a JSON export |
| **Privacy and help** | Read the privacy model, the limits the server enforces, keyboard help | The real limits, read from the server |

Each sample suggests one operation with a one-click button: *Find the shapes* (contours), *Detect edges* (Canny),
*Threshold adaptively*, *Straighten the card* (perspective), *Enlarge with nearest-neighbour*, *Threshold at 127*, and
*Track the motion* for both clips.

The operations are grouped as the interface groups them:

| Group | Operations |
|---|---|
| Pixels | No change (copy), Grayscale, Colour channel, Resize, Crop |
| Filters | 3 × 3 kernel (hand-written NumPy), Box blur, Gaussian blur, Median blur, Sobel edges, Canny edges |
| Regions | Global threshold, Adaptive threshold, Morphology, Contours |
| Geometry | Perspective correction |
| Video | Frame sampling, Motion detection |

**Going back to an earlier result.** In Results, **Open** shows that result again *with the operation and settings
that produced it*, and switches Run's input back to the picture or clip it came from. A sample is always available
again. Your own file is available again while the page stays open; after a reload the result is still shown, and the
page says to choose the file in the gallery to run anything new on it.

**Everything is in English and Spanish.** All text on screen, and the command line's help, comes from one file,
`public/vision-lab.model.json`. The language choice is remembered in the browser.

## 3. How it works inside

```
 Browser (React app)                         Python server (FastAPI)                      Disk (temporary)
 ───────────────────                         ───────────────────────                      ────────────────
 Gallery / Inspector / Video /   HTTP on     api/        routes, security checks,         one folder per server,
 Results / Comparisons / Help ─ 127.0.0.1 ─▶ service/    sessions, store, worker threads ─▶ one sub-folder per
 src/api/client.ts                           core/       the image algorithms (NumPy,      experiment: source and
 (validates every response)                  io/         OpenCV) and decoding               output arrays and PNGs
```

**One run, step by step.**

1. The page sends `POST /api/v1/experiments`: the operation, its settings, the number of timed repeats, and either a
   sample id or your file. The server counts the bytes as they arrive (and stops at the limit), identifies the file
   by its content (the name and declared type are ignored), and reads a picture's dimensions from its header before
   decoding anything. Bad settings are refused with a code, never with prose.
2. The server answers **202** with an experiment id. A worker thread (two by default) decodes the input, runs the
   operation once to warm up and then the requested number of times, and writes the results to the temporary folder.
3. The page asks for the experiment's status every 150 ms (`queued → processing → completed | failed | cancelled`).
   Cancel stops a run at its next checkpoint and deletes its files.
4. When it is completed, the page loads the source and result pictures, then the pixel readout, histogram, frames and
   measurements, each from its own endpoint. If you start a newer run, any late answer for the older one is ignored.
5. **Manifest** (`GET /api/v1/experiments/{id}/manifest`) is the record of that run: app and library versions, the
   input's SHA-256 and file size (`bytes`; the decoded size is `decodedBytes`), the operation and settings, the
   measurements, the timing, and a digest of the output pixels.

**Sessions and limits.** Your browser gets an anonymous session cookie (`vl_session`, HttpOnly, SameSite=Strict).
Results belong to that session and expire after 30 minutes without use. The server holds at most 20 sessions and 12
results per session; when full it refuses with a clear message rather than deleting anyone's work. Pictures are limited
to 10 MiB, 4096 px per side and 16 megapixels; clips to 25 MiB, 10 seconds, 300 frames and 960 px per side. All of these
can be changed with environment variables (README, "Container" table).

**Security model, in one paragraph.** The server only listens on loopback and refuses to start on any other address
(except inside a container, where you must ask for it explicitly). Every request must carry a loopback `Host`;
requests from another site (marked by `Sec-Fetch-Site` or by a foreign `Origin`) are refused, even for reads; changing
requests also need the app's own header. Responses carry a strict content security policy. Uploaded media is untrusted until it passes the checks in
step 1. Details and the reasoning are in [architecture.md](architecture.md), sections 9 and 11.

**Where things are in the code.**

| You want to change… | Look in |
|---|---|
| Text on screen, in any language | `public/vision-lab.model.json` (never in components) |
| A screen | `src/features/<section>/` |
| What is shown and what Run uses after choosing or reopening | `src/lab/LabProvider.tsx`, `src/lab/shownResult.ts` |
| How the page talks to the server | `src/api/client.ts`, `src/api/schemas.ts` |
| An HTTP endpoint | `backend/src/vision_lab/api/` |
| Running, storing, cancelling, the manifest | `backend/src/vision_lab/service/` |
| An algorithm | `backend/src/vision_lab/core/` |
| Limits and configuration | `backend/src/vision_lab/config.py` and `.env.example` |

## 4. Run it on your computer

### What you need

- **Python 3.12 or newer** (developed with 3.13.15).
- **Node.js 22.12 or newer** (developed with 22.13.1), only to build the web page from source.
- **Microsoft Edge**, only for the browser tests (they use the Edge already installed; nothing is downloaded).
- About 1 GB of free disk for the dependencies. Everything used is free and open source; nothing needs an account.

### First time: install

From the repository folder, in PowerShell (on macOS or Linux use `.venv/bin/python` instead of `.venv\Scripts\python`):

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install --require-hashes -r backend/requirements-build.lock.txt -r backend/requirements-dev.lock.txt
.venv\Scripts\python -m pip install --no-deps --no-build-isolation -e backend
npm ci
npm run build
```

`--require-hashes` means every package is checked against the hash recorded in the lock file; an altered package
fails the install instead of being used.

### Every day: start it

```powershell
npm run serve        # then open http://127.0.0.1:8000 ; stop with Ctrl+C
```

The server prints one line per request with a reference id. Stopping it cancels running work and deletes its
temporary folder.

### While changing the web page

```powershell
npm run api          # terminal 1: the Python server on port 8000
npm run dev          # terminal 2: Vite on http://127.0.0.1:5173 with instant reload
```

Open port **5173**; Vite forwards `/api` to the server. After changing Python code, restart `npm run api`.

### Without the source: the installable package

```powershell
npm run package      # builds release/vision_lab-0.1.0-py3-none-any.whl and its .sha256
python -m venv app
app\Scripts\python -m pip install --require-hashes -r backend/requirements.lock.txt
app\Scripts\python -m pip install --no-deps release/vision_lab-0.1.0-py3-none-any.whl
app\Scripts\vision-lab          # same server, http://127.0.0.1:8000
```

### From the command line, no browser

```powershell
vision-lab run --op canny --in photo.png --out edges.png --param low=60 --manifest run.json
vision-lab run --op video_motion --in clip.mp4 --out frames\ --param every_nth=4
vision-lab operators              # every operation and its settings, as JSON
vision-lab check-samples          # verify the samples against their recorded checksums
vision-lab serve --port 8100      # the server on another port
vision-lab --lang es --help       # help in Spanish
```

Inside the source checkout, `.venv\Scripts\vision-lab` is the same command. It uses the same checks and produces the
same manifest as the web page; it never overwrites an existing output unless you add `--overwrite`.

### In a container

`docker compose up --build` then open `http://127.0.0.1:8000`. It was built and run on 2026-11-23 (see the README) inside
WSL2 with the free Docker Engine; the one-time setup on Windows, including a network setting without which image builds
fail, is in [runbook.md](runbook.md) section 8. `bash tools/verify_container.sh` builds the image and checks it. Do not
publish the port beyond `127.0.0.1`: the app has no sign-in.

### Configuration

The server reads environment variables only, never a `.env` file. `.env.example` lists every variable with its real
default, and a test keeps that list in step with the code. The most useful ones: `VISION_LAB_PORT`,
`VISION_LAB_MAX_IMAGE_BYTES`, `VISION_LAB_WORKERS`, `VISION_LAB_LOG_FORMAT=json`, `VISION_LAB_METRICS=on`. A wrong value
stops the server at start-up with a message naming the variable.

## 5. A ten-minute tour that is also a smoke test

Do this after installing, or after any change you want to see with your own eyes. Each step says what you should see
and names the scenario it belongs to in [test-scenarios.md](test-scenarios.md), where the automated test that checks
the same thing is listed. Anything else on screen is a defect worth reporting. The pictures below were captured by the
browser tests from the running app.

1. `npm run serve`, open `http://127.0.0.1:8000`. **Gallery** shows eight samples with their sizes and licences
   (GAL-01).

   ![The gallery](screenshots/gallery.png)

2. Open **Shapes on a gradient**. **Inspector** opens with two panes: *Source* and *Result: No change (copy)* (RUN-01).
3. Press **Find the shapes**. You see *Finished: Contours.* and a table *3 shapes found*; three tiny specks are
   correctly ignored as smaller than the minimum area (RUN-02, ALG-06).
4. Click inside the source picture. The pixel inspector shows the position, RGB, HSV, gray and the 3×3 neighbourhood.
   Press the arrow keys on the picture: the position moves by one pixel, by ten with Shift (PIX-01, PIX-02).

   ![The inspector after Find the shapes](screenshots/inspector-1280.png)

5. Choose **Median blur**, type `4` as the window size. Run is disabled and the field says *Enter an odd number.*
   Type `5` and press **Run** (SET-01).
6. Open **Moving disc (MP4)** from the Gallery. **Video** opens; press **Track the motion**, then drag the frame
   timeline. A sentence gives the moving blob's position on most frames (VID-01).

   ![The video explorer after motion tracking](screenshots/video-explorer.png)

7. Open **Results**. Every run is listed, newest first, with the speed you actually waited for (RES-01, RES-11). Press
   **Open** on the *Contours* row: the Inspector shows that result again with *Contours* selected, and **Run** works on
   the shapes picture, not on the clip (RES-03).

   ![Results after going back to an earlier result and running it again](screenshots/results.png)

8. Press **Manifest** on any row: a file named `vision-lab-experiment-xxxxxxxx.json` downloads (RES-13). Its
   `input.bytes` and `input.sha256` describe the exact file that was used (RES-14). Delete a row with **Delete**, then
   **Confirm delete**; if it was on screen, the Inspector now says there is no result to show (RES-08).
9. Open **Comparisons**, choose *Edge detection under noise*, press **Run the experiment**: a table with ten rows and
   two pictures appears, stating the OpenCV, NumPy and Python versions used (CMP-01).

   ![The edge experiment](screenshots/comparisons-edges.png)

10. Switch **Language** to *Español*: every word changes. Reload the page: it stays in Spanish (LANG-01).
11. In **Gallery**, choose a text file renamed to `something.png` and open it. The page says the file type is not
    supported and says what to do next; Results stays empty (UPL-05).

    ![A refused file](screenshots/refused-file.png)

12. Stop the server with Ctrl+C while the page is open, then open **Results**: it warns that the list could not be
    refreshed and may be out of date. Start the server again and press **Try again**: the list is empty, because this
    version keeps nothing across a restart (RES-18, OPS-06).

## 6. How it is tested

### Scenarios first

Testing starts from [test-scenarios.md](test-scenarios.md): every behaviour the app promises, written as *given / when /
then*, grouped by feature, with an ID (`RES-03`), a priority (P1 wrong result, unsafe or lost data; P2 misleading or
blocking; P3 polish) and the layers that prove it. Every scenario that is not manual has at least one test carrying its
ID, and `tests/unit/scenarios.test.ts` fails the build if a scenario loses its test or a test cites an unknown ID.
Coverage is still measured and must stay at 90 % or more, but it is a floor, not the evidence that a feature works.

The same file records the latest **QA pass against the running app**: the method (real-browser journeys, hostile input,
two tabs, killing the server mid-run, API probes over a real socket), every defect found with its steps and fix, and what
was checked and found correct.

### The layers, and what each one proves

| Layer | Tool | Talks to | Proves | Command |
|---|---|---|---|---|
| Backend scenarios | pytest | the real runner, store, OpenCV and sample files, through HTTP where it matters | algorithms, limits, security checks, cancellation, manifests, the command line | `npm run test:backend` |
| Web scenarios | Vitest + Testing Library | a fake API built from the real backend's catalog | every screen's states and the journeys between screens | `npm test` |
| Browser journeys | Playwright + Microsoft Edge | the real server and the built page | that it all works together, with no console error or failed request; accessibility (axe, WCAG 2.2 AA tags); layout at three widths and at 200 % text | `npm run test:e2e` (run `npm run build` first) |
| Packaging | `tools/verify_wheel.py` | a clean virtual environment outside the repository | the wheel installs from the runtime lock alone and serves | `npm run verify:wheel` |
| Supply chain | `tools/audit_deps.py`, `tools/scan_secrets.py` | OSV (needs network); the working tree | no known advisory in pinned packages; no secrets in files | see README "Checks" |

The fake API used by the web tests is not invented: `tests/fixtures/catalog.json` is a dump of the real backend's
operators and samples, and `test_contract.py` fails if the running backend and that file ever disagree.

### Run everything, or one scenario

```powershell
npm run check                                   # every gate in order, stops at the first failure (a few minutes)
node tools/check.mjs --e2e --audit --package    # plus browser tests, dependency audit, wheel install test

npx vitest run -t "RES-08"                      # the web tests of one scenario
npm run build; npx playwright test -g "RES-08"  # the browser tests of one scenario
```

For a backend scenario, search for its ID (`[RES-14]`): the comment `# Scenario [RES-14]` sits directly above the test
function. Run that function by name from `backend/`, for example
`..\.venv\Scripts\python -m pytest tests/test_api_experiments.py -k manifest_names_its_input`.

To check that the tests survive a busy machine, run the gates with every core loaded:
`node tools/under-load.mjs --burners=64 -- node tools/check.mjs --e2e`. Several real defects were found only this way.

### How a test is written here

- **Start from the scenario.** Add or update its row in `test-scenarios.md` first, then write the test with the ID at
  the start of its title (`it('[RES-08] deleting the result on screen …')`) or, in Python, as
  `# Scenario [RES-08] (docs/test-scenarios.md)` directly above the test.
- **The title is the scenario in plain words.** Never `test1` or `works`.
- **Multi-step journeys carry Given / When / Then comments**, so a failure reads as a story.
- **Assert what a person sees or what the API returns**: text, roles, status codes, files. Not private state.
- **Use the real layers** whenever practical; fakes are built from real contracts.
- **A defect gets a failing scenario first**, then the fix, then the same journey again on the running app.
- **A guard that is hard to trigger is mutation-checked**: break the code on purpose, watch the test fail, restore the
  exact bytes. If the test still passes with the code broken, it was not testing anything.

### What only a person can check

Automated tests cannot prove these, and **none has been done yet**. They are the scenarios marked manual in
[test-scenarios.md](test-scenarios.md), section 17:

- A11Y-06: a real screen reader (NVDA is free on Windows) through the tour above.
- A11Y-07: a real phone or tablet (touch on the pictures, the frame timeline, the layout).
- A11Y-08: Firefox and Safari (the browser tests use Edge only).
- UPL-12 and UPL-13: your own photographs and phone videos. Phone video is usually H.264, which this OpenCV build may
  refuse; the expected outcome is the sentence *This video could not be decoded. Its codec may not be supported.*, not
  a crash.
- UPL-14: a temporary folder with non-ASCII characters in its path.
- LANG-09: a native Spanish speaker reading every screen.

## 7. Troubleshooting

| What you see | Why | What to do |
|---|---|---|
| The page says *Could not reach the Vision Lab server* | The Python server is not running, or (in development) `npm run api` was stopped | Start it again; in development check terminal 1 |
| Start-up stops with a message about a variable | A `VISION_LAB_*` value is invalid or not a loopback address | Fix or unset the variable named in the message |
| Start-up says a sample does not match its checksum | A file in `samples/` was changed | Restore it from version control, or regenerate with `tools/generate_samples.py` |
| Port 8000 is already in use | Another program, or a server you started earlier | Stop the other one, or `vision-lab serve --port 8100` |
| A file is refused as *too large* or *too many pixels* | The limits in section 3 | Use a smaller file, or raise the matching `VISION_LAB_MAX_*` variable |
| *This video could not be decoded. Its codec may not be supported.* | This OpenCV build decodes MP4 (`mp4v`) and WebM (VP8); H.264, common on phones, is not guaranteed | Convert the clip, for example to WebM |
| *A limit was reached: too many results are stored; delete some first.* | 12 results per session | Delete some in Results, or wait 30 minutes for unused results to expire |
| Browser tests cannot start Edge | Edge is not installed, or a policy blocks automation | Install Edge; the other test layers still run |
| Browser tests fail right after a code change | They test the built page in `dist/` | `npm run build` (or `npx vite build`) first |
| `WinError 10048` in a load test | Windows ran out of client ports | Use the load tool's defaults (one connection per user), or wait a minute |
| Image build fails after many minutes with `ECONNRESET` or "Exit handler never called" (Docker inside WSL2) | The network MTU inside Docker (1500) is larger than WSL2's (1380) | Set `{ "mtu": 1380 }` in `/etc/docker/daemon.json` and restart Docker: [runbook.md](runbook.md) section 8 |
| `Cannot connect to the Docker daemon` inside WSL2 | The engine is not running (WSL2 does not start it for you) | `sudo service docker start` |
| Everything is gone after a restart | By design: nothing is persisted in this profile | Download manifests you want to keep |

A reference id shown with an error (`Reference: 3f2c…`) is the request's correlation id. Search the server's output
for it to find the matching log line.
