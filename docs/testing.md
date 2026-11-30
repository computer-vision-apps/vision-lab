# Testing Vision Lab

For developers: how the app is tested, how to run the tests, how to add one, and every behaviour the tests promise.

## How it is tested

Testing starts from the scenarios below: each behaviour is written as *given / when / then*, with an ID such as
`RES-03`, a priority (P1: a wrong result, unsafe behaviour or lost data; P2: a journey that misleads or blocks; P3:
polish) and the layers that prove it. Every scenario that is not manual has at least one test carrying its ID, and
[tests/unit/scenarios.test.ts](../tests/unit/scenarios.test.ts) fails if a scenario loses its test or a test cites an ID
that is not listed here. Coverage must stay at 90% or more, but it is a floor, not the proof that a feature works.

The catalogue holds 183 scenarios; 7 of them can only be checked by a person (section 19).

| Layer | Tool | Talks to | Proves | Command |
|---|---|---|---|---|
| Backend | pytest | the real runner, store, OpenCV, onnxruntime and sample files, through HTTP where it matters | algorithms, lessons, limits, security checks, demo admission, cancellation, manifests, the command line | `npm run test:backend` |
| Web | Vitest and Testing Library | a fake API built from the real backend's catalogue | every screen's states and the journeys between screens | `npm test` |
| Browser | Playwright and Microsoft Edge | the real server and the built page | that it all works together, with no console error or failed request; accessibility (axe, WCAG 2.2 AA rules); layout at three widths and at 200% text | `npm run test:e2e` (run `npm run build` first) |
| Packaging | `tools/verify_wheel.py`, `tools/verify_container.sh`, `tools/smoke_demo.py` | a clean virtual environment; a Docker engine; a running demo | the wheel installs from the runtime lock alone; the image runs locked down; the demo behaves as promised | `npm run verify:wheel`, `bash tools/verify_container.sh` |
| Supply chain | `tools/audit_deps.py`, `tools/scan_secrets.py` | OSV (needs network); the working tree | no known advisory in pinned packages; no secrets in files | `npm run audit` |

The fake API is not invented: [tests/fixtures/catalog.json](../tests/fixtures/catalog.json) is a dump of the real
backend's operators and samples, and `test_contract.py` fails if the two ever disagree. The neural-network tests use a
fake model store; one more test runs the real models and is skipped, with the reason, when they are not downloaded.

## Run everything, or one scenario

```powershell
npm run check                                   # every gate in order, stops at the first failure (about 3 minutes)
node tools/check.mjs --e2e --audit --package    # plus browser tests, dependency audit and the wheel install test
npx vitest run -t "RES-08"                      # the web tests of one scenario
npm run build; npx playwright test -g "RES-08"  # the browser tests of one scenario
```

For a backend scenario, search for its ID: the comment `# Scenario [RES-14]` sits directly above the test function. Run
it by name from `backend/`, for example `..\.venv\Scripts\python -m pytest tests/test_api_experiments.py -k manifest`.

To check that the tests survive a busy machine, run the gates with every core loaded:
`node tools/under-load.mjs --burners=64 -- node tools/check.mjs --e2e`.

The learning exercises in [exercises/](../exercises/README.md) are left out of all of this; they run only with
`python -m pytest exercises -m exercise`, and fail until someone writes them.

## How to write a test

- Start from the scenario: add or update its row below first, then write the test with the ID at the start of its title
  (`it('[RES-08] deleting the result on screen …')`) or, in Python, `# Scenario [RES-08] (docs/testing.md)` directly
  above the function.
- Name the test after the behaviour in plain words.
- Assert what a person sees or what the API returns: text, roles, status codes, files. Not private state.
- Use the real layers wherever practical; fakes are built from real contracts.
- A defect gets a failing test first, then the fix.
- A guard that is hard to trigger is mutation-checked: break the code on purpose, watch the test fail, restore it.

## Troubleshooting

| What you see | Why | What to do |
|---|---|---|
| Browser tests fail right after a code change | They test the built page in `dist/` | `npm run build` first |
| Browser tests cannot start Edge | Edge is not installed, or a policy blocks automation | Install Edge; the other layers still run |
| The real-model test is skipped | The models are not downloaded | `python tools/download_models.py` |
| Start-up says a sample does not match its checksum | A file in `samples/` changed | Restore it from Git |
| An image build fails with `ECONNRESET` inside WSL2 | Docker's network MTU (1500) is larger than WSL2's (1380) | Set `{ "mtu": 1380 }` in `/etc/docker/daemon.json` and restart Docker |

## The journey the scenarios cover

```mermaid
journey
  title A person's way through Vision Lab
  section Choose
    Open a sample or their own file: 5: Person
    Read why a file was refused: 3: Person
  section Run
    Pick an operation and its settings: 4: Person
    Run, watch progress, cancel: 4: Person
  section Inspect
    Read pixels, histogram and timing: 5: Person
    Step through video frames: 4: Person
  section Keep
    Reopen, adjust and re-run a result: 4: Person
    Download the manifest, delete: 5: Person
  section Compare
    Re-run a measured experiment: 4: Person
  section Recover
    Server stops and comes back: 2: Person, Operator
```

## 1. Gallery and samples

| ID | Scenario (given / when / then) | Priority | Tested by |
|---|---|---|---|
| GAL-01 | Given the app has just opened, when the gallery loads, then every sample shows its size, licence and source, with an Open button named after it | P2 | UI |
| GAL-02 | Given the server cannot be reached, when the gallery loads, then the failure is explained and Try again recovers once the server is back | P2 | UI |
| GAL-03 | Given the catalogue is still loading, when the page first appears, then a loading state is shown instead of an empty gallery | P3 | UI |
| GAL-04 | Given a sample file was changed, removed or pointed outside its folder, when the server starts, then it refuses to start and names the problem | P1 | API, domain |
| GAL-05 | Given any sample, when its one-click suggestion is pressed, then it runs a real operation with valid settings | P2 | API |
| GAL-06 | Given the server offers no samples, when the gallery loads, then it says so plainly | P3 | UI |
| GAL-07 | Given the gallery has loaded, when a visitor looks at the samples, then real photos and synthetic pictures appear in two labelled groups, and each real photo names its author, links its license and its Commons file page, and shows the attribution text | P2 | UI |
| GAL-08 | Given a real photo in the samples folder, when it is checked, then its license is CC0, public domain or CC BY, it carries an author, an attribution and a license link, and the JPEG holds no EXIF, GPS or XMP metadata | P1 | API, static |

## 2. Opening your own file

| ID | Scenario (given / when / then) | Priority | Tested by |
|---|---|---|---|
| UPL-01 | Given a picture of the user's own, when they open it, run Canny and download the manifest, then the manifest names their exact file by SHA-256 and file size | P1 | E2E |
| UPL-02 | Given a file has been chosen, when the user has not pressed Open, then nothing has been sent to the server | P1 | UI |
| UPL-03 | Given the user chooses a clip, when they look at the button, then it says it opens the video explorer, and the clip's frames can be stepped through there | P3 | UI, E2E |
| UPL-04 | Given a file of an unsupported type or over the size limit, when it is chosen, then it is refused with the limit before anything is sent | P2 | UI |
| UPL-05 | Given a text file renamed .png, when it is opened, then the user reads that the type is not supported, Results stays empty, and the inspector does not claim to be waiting | P2 | E2E, UI |
| UPL-06 | Given any upload, when the server identifies it, then only its content counts: the file name and declared type play no part | P1 | API, domain |
| UPL-07 | Given a picture with a valid header but damaged pixels, when it is run, then it fails with a clear code after being accepted, not with a crash | P2 | API, domain |
| UPL-08 | Given a JPEG, a picture with transparency or a grey picture with metadata, when it is processed, then it becomes colour pixels and no metadata reaches any output | P1 | domain |
| UPL-09 | Given a garbage or truncated video, when it is opened, then the user is told it could not be decoded | P2 | API |
| UPL-10 | Given an uploaded clip, when it has been processed or has failed to decode, then no temporary copy of it is left on disk | P1 | API |
| UPL-11 | Given a file whose name contains markup, when it is chosen, then the name is shown as plain text and nothing in it runs | P1 | UI |
| UPL-12 | Given the user's own photographs (large, a phone portrait, one with transparency), when they open them, then each opens or is refused with the limit, and the portrait's orientation is recorded | P2 | **manual** |
| UPL-13 | Given a clip recorded on a phone (usually H.264), when it is opened, then it opens or the user reads that it could not be decoded, with no crash | P2 | **manual** |
| UPL-14 | Given a temporary folder whose path has non-ASCII characters, when a clip is opened, then it works and leaves no files behind | P3 | **manual** |

## 3. Running an operation

| ID | Scenario (given / when / then) | Priority | Tested by |
|---|---|---|---|
| RUN-01 | Given a sample, when the user opens it, runs its suggestion and clicks a pixel, then each step shows its result and the browser reports no error or failed request | P2 | E2E |
| RUN-02 | Given a sample is open, when its suggestion button is pressed, then that operation runs at once | P3 | UI |
| RUN-03 | Given the operation list, when the user browses it, then operations are grouped and each one and each setting is explained | P3 | UI |
| RUN-04 | Given a long run, when the user presses Cancel, then progress was shown, the run stops, its files are freed and the user is told it was cancelled | P2 | UI, API |
| RUN-05 | Given a slow run, when the user starts a newer one, then only the newer result is shown and the last good picture stays visible meanwhile | P1 | UI |
| RUN-06 | Given the server refuses or fails a run, when the result comes back, then the user reads a translated sentence with a reference id, never server text | P2 | UI |
| RUN-07 | Given an operation crashes inside the server, when the run ends, then it is reported as failed with a code and its files are freed | P1 | API |
| RUN-08 | Given the same input and settings, when the run is repeated, then the output digest is identical | P1 | API |
| RUN-09 | Given a run still waiting in the queue, when it is cancelled, then it never runs | P2 | API |
| RUN-10 | Given a completed run, when its source, output, pixels, histogram and manifest are requested, then each agrees with the others | P1 | API |

## 4. Settings and their validation

| ID | Scenario (given / when / then) | Priority | Tested by |
|---|---|---|---|
| SET-01 | Given a setting with rules, when the user types an even, out-of-range, fractional or empty value, then Run is disabled and the field says why | P2 | UI |
| SET-02 | Given a setting with a slider, when either control changes, then the other follows, and the number of timed repeats is validated | P3 | UI |
| SET-03 | Given checkboxes and choice lists, when the user changes them, then the run uses exactly those values | P2 | UI, domain |
| SET-04 | Given a request with unknown settings, a true/false where a number belongs, NaN or Infinity, when it reaches the server, then it is refused with a code | P1 | API, domain |
| SET-05 | Given an operation, when settings are left out, then valid defaults fill them | P2 | domain |

## 5. Pixel inspector, histogram, measurements, timing

| ID | Scenario (given / when / then) | Priority | Tested by |
|---|---|---|---|
| PIX-01 | Given a result is shown, when the user presses the arrow keys on a picture, then the cursor moves one pixel, ten with Shift, and never leaves the picture | P2 | UI, E2E |
| PIX-02 | Given a result is shown, when the user clicks a pixel, switches layer or types a position, then that pixel's values are shown, clamped to the picture | P2 | UI |
| PIX-03 | Given a pixel request is slow, when the user has already picked another pixel, then the late answer never replaces the newer one | P1 | UI |
| PIX-04 | Given a pixel cannot be read, when the request fails, then the user is told and the last good values stay | P2 | UI |
| PIX-05 | Given a position outside the picture, when it is requested from the server, then it is refused | P1 | API, domain |
| PIX-06 | Given a result, when its histogram is shown or cannot be loaded, then there is a table alternative, or a sentence saying it failed | P2 | UI |
| PIX-07 | Given the NumPy and OpenCV versions differ by one grey level, when the comparison is shown, then it says so | P2 | UI |
| PIX-08 | Given the server sends a measurement or item the page does not know, when it is shown, then it appears sensibly by name, never as a raw key | P2 | UI |

## 6. Video explorer

| ID | Scenario (given / when / then) | Priority | Tested by |
|---|---|---|---|
| VID-01 | Given a clip, when the user samples it, tracks the motion and scrubs the timeline, then each frame's result and the blob's position are shown, with processing speed kept apart from the clip's frame rate | P2 | E2E, UI |
| VID-02 | Given sampled frames, when the user presses play, then playback starts from the beginning, can be paused, and stops at the end | P3 | UI |
| VID-03 | Given a picture is open, when the user goes to Video (or a video and Inspector), then they are pointed to the right section | P2 | UI |
| VID-04 | Given the moving-disc clip or an empty scene, when motion is tracked, then the disc is found where it is and nothing is found in the empty scene | P1 | API |
| VID-05 | Given a clip whose metadata understates its length, when it is read, then reading stops at the real limit | P1 | API |
| VID-06 | Given a clip that is too long, has too many frames or is too large, when it is opened, then the user reads which limit was reached | P2 | API |
| VID-07 | Given the same MP4 or WebM clip, when it is processed twice, then the results are identical | P1 | API |
| VID-08 | Given a plain sampling run or a clip without frame metadata, when it is shown, then no detection text or empty table appears | P3 | UI |

## 7. Results: list, reopen, manifest, delete

| ID | Scenario (given / when / then) | Priority | Tested by |
|---|---|---|---|
| RES-01 | Given several runs, when the user opens Results, then they are listed newest first, one can be reopened, and delete asks for confirmation | P2 | UI |
| RES-02 | Given nothing has been run, when the user opens Results, then it says there is nothing yet | P3 | UI |
| RES-03 | Given a picture result and a video now open, when the user reopens the picture result, then it is shown with its own settings and Run uses that picture | P1 | UI, E2E |
| RES-04 | Given a video result and a picture now open, when the user reopens the video result, then the video explorer shows its frames | P2 | UI |
| RES-05 | Given a sample result from before a reload, when it is reopened, then its settings fill the form and it can be adjusted and run without visiting the gallery | P2 | UI |
| RES-06 | Given the user's own picture was run and another input opened since, when they reopen its result, then Run uses their file again | P2 | UI |
| RES-07 | Given the page was reloaded, when a result of the user's own file is reopened, then it is shown and the page says to choose the file again to run more | P2 | UI |
| RES-08 | Given a result is on screen, when it is deleted in Results, then it disappears from the inspector and nothing deleted is requested again | P2 | UI, E2E |
| RES-09 | Given the server stops answering, when the user confirms a delete, then they are told it was not deleted and the row stays | P2 | UI |
| RES-10 | Given a run is still working, when the user opens Results, then it is listed as working, without Open or Manifest | P2 | UI |
| RES-11 | Given a video run, when Results shows its speed, then it is the speed including decoding and saving, not busy time alone | P2 | UI, E2E |
| RES-12 | Given a failed or cancelled run, when it is listed, then it has no Open or Manifest | P3 | UI |
| RES-13 | Given a completed run, when the user presses Manifest, then a named JSON file downloads | P2 | E2E |
| RES-14 | Given a manifest, when someone checks a file against it, then its size and SHA-256 describe that same file; the decoded size is recorded separately | P1 | API, E2E |
| RES-15 | Given a result whose pixels were read, when it is deleted twice, then its files are gone and the second delete still succeeds | P1 | API |
| RES-16 | Given a video run is working, when it is deleted, then its worker stops and its folder is removed | P1 | API |
| RES-17 | Given the list cannot be fetched at start, when the user works on, then the rest of the app keeps working | P3 | UI |
| RES-18 | Given the server has stopped, when the user opens Results, then the old rows are marked as possibly out of date, with the reason and Try again | P2 | UI |

## 8. Comparisons

| ID | Scenario (given / when / then) | Priority | Tested by |
|---|---|---|---|
| CMP-01 | Given the edge experiment, when the user runs it, then real numbers measured on this machine are shown and can be downloaded as JSON | P2 | E2E |
| CMP-02 | Given an experiment has run, when its results are shown, then the library versions, translated tables, pictures and an export link are there | P3 | UI, API |
| CMP-03 | Given an experiment is running, when someone starts another, then they are told the server is busy | P2 | API, UI |
| CMP-04 | Given each experiment, when it runs, then it shows the failure it was built to show (noise without blur, a global threshold in uneven light, a stopped object, a wrong border, a missing aspect hint) | P1 | domain |
| CMP-05 | Given an experiment, when it is run twice, then every number except the elapsed time is identical | P1 | domain |
| CMP-06 | Given an unknown experiment, table or value, when it is requested or shown, then it is refused or shown by name, never as a raw key | P3 | UI, API |

## 9. Language and text

| ID | Scenario (given / when / then) | Priority | Tested by |
|---|---|---|---|
| LANG-01 | Given the interface in English, when the user picks Español and reloads, then every word is Spanish and stays Spanish | P2 | E2E, UI |
| LANG-02 | Given the content file, when it is checked, then both languages have the same keys and placeholders, and no markup | P2 | domain |
| LANG-03 | Given the code and the server's catalogue, when the content file is checked, then every key they need exists and no key is unused | P2 | domain |
| LANG-04 | Given the content file cannot be loaded or is invalid, when the page starts, then the bundled copy is used and Try again is offered | P2 | UI, domain |
| LANG-05 | Given a missing value or key, when text is shown, then no raw key appears and nothing breaks | P2 | domain |
| LANG-06 | Given a content file with duplicate keys, __proto__ or extreme nesting, when it is loaded, then it is refused | P1 | domain |
| LANG-07 | Given the command line, when help is asked for in English or Spanish, then it comes from the same content file | P3 | API |
| LANG-08 | Given only one language is available, when the page loads, then no language picker is shown | P3 | UI |
| LANG-09 | Given every screen and the command-line help in Spanish, when a native speaker reads them, then they read naturally and correctly | P2 | **manual** |

## 10. Accessibility and layout

| ID | Scenario (given / when / then) | Priority | Tested by |
|---|---|---|---|
| A11Y-01 | Given every section in light and dark themes, when automated WCAG 2.2 AA checks run, then there are no violations, colour contrast included | P2 | E2E, UI |
| A11Y-02 | Given only a keyboard, when the user reaches a sample, runs it and moves the pixel cursor, then everything works without a mouse | P2 | E2E |
| A11Y-03 | Given the user changes section or uses the skip link, when the new content appears, then focus moves to its heading or to the main content | P2 | UI |
| A11Y-04 | Given a narrow window (320, 768, 1280 px), when any section is shown, then the page never scrolls sideways | P2 | E2E |
| A11Y-05 | Given text enlarged to 200 %, when the inspector is shown, then every control stays on screen | P2 | E2E |
| A11Y-06 | Given NVDA running, when the user opens a sample, runs an operation, reads a pixel and steps through a video by keyboard, then every control, result, error and progress message is announced | P2 | **manual** |
| A11Y-07 | Given a phone or tablet, when the user opens a sample, taps a pixel and drags the frame timeline, then touch works and nothing needs hover | P2 | **manual** |
| A11Y-08 | Given Firefox or Safari, when the user does the tour, then it behaves as in Edge | P3 | **manual** |

## 11. Algorithms are correct

| ID | Scenario (given / when / then) | Priority | Tested by |
|---|---|---|---|
| ALG-01 | Given the hand-written 3 × 3 correlation, when it runs with every border rule, then it matches OpenCV exactly | P1 | domain |
| ALG-02 | Given an asymmetric kernel, when correlation and convolution are compared, then the difference shows, and a mismatched border is visible | P1 | domain |
| ALG-03 | Given grayscale and resizing, when the NumPy versions run, then grayscale and nearest are bit-exact with OpenCV and bilinear is within one level | P1 | domain |
| ALG-04 | Given noise and edges, when median, box, Sobel and Canny run, then each behaves as documented | P1 | domain |
| ALG-05 | Given a ramp, uneven lighting and specks, when thresholds and morphology run, then each gives the documented result | P1 | domain |
| ALG-06 | Given blobs of known size, when contours run, then they are counted, measured and filtered, and the report is bounded | P1 | domain |
| ALG-07 | Given a tilted card, when perspective correction runs, then it is straightened, bad corners are refused, the output is capped, and the true proportions need the user's hint | P1 | domain |
| ALG-08 | Given every operation and every sample, when they run, then results are deterministic, inputs are never changed and absurd sizes are refused | P1 | domain |
| ALG-09 | Given OpenCV returns an array, when it is used, then it is narrowed to 8-bit in one checked place | P2 | domain |

## 12. Security boundaries and limits

| ID | Scenario (given / when / then) | Priority | Tested by |
|---|---|---|---|
| SEC-01 | Given a request whose Host does not name this computer (DNS rebinding), when it arrives, then it is refused; names for this computer are accepted | P1 | API |
| SEC-02 | Given a page on another site, when it tries to read or change anything (with or without Fetch Metadata), then it is refused | P1 | API, UI |
| SEC-03 | Given any response, errors included, when it is sent, then it carries the hardening headers and a well-formed request id | P1 | API |
| SEC-04 | Given a session cookie, when it is set or sent twice, then it is HttpOnly and SameSite=Strict, and duplicates are refused | P1 | API |
| SEC-05 | Given two sessions, when one asks for the other's result or list, then it gets 404 and sees only its own | P1 | API |
| SEC-06 | Given an oversized upload, with or without a declared length, when it streams in, then it is cut off at the limit | P1 | API, domain |
| SEC-07 | Given a picture whose header declares huge dimensions, when it is uploaded, then it is refused before any decoding | P1 | API, domain |
| SEC-08 | Given an unexpected server error, when it happens, then the response is a sanitised 500 and logs hold no query, cookie or body | P1 | API |
| SEC-09 | Given an address other than this computer's own, when the server starts, then it refuses unless the container bind scope is asked for, and says what that means | P1 | API, domain |
| SEC-10 | Given planted secrets, when the scanner runs, then each is found by rule and none is printed | P1 | domain |
| SEC-11 | Given a response the page cannot parse, when it arrives, then it is treated as a failure, never passed on | P2 | UI |
| SEC-12 | Given every error code, when it is raised, then it has one HTTP status and every parameter it carries is declared | P2 | API |

## 13. Sessions, storage and cleanup

| ID | Scenario (given / when / then) | Priority | Tested by |
|---|---|---|---|
| STO-01 | Given a full session or server, when more work arrives, then it is refused and nobody's earlier results are deleted | P1 | API |
| STO-02 | Given many uploads at once, when they arrive, then the bytes held in memory are bounded | P1 | API |
| STO-03 | Given a result unused for 30 minutes, when the server tidies up, then it expires and its files are freed | P2 | API |
| STO-04 | Given a job is running, when the server shuts down, then the job is cancelled, not waited for, and no files remain | P1 | API |
| STO-05 | Given a server was killed, when the next one starts, then the dead server's folder is removed and a live server's is kept | P1 | domain |
| STO-06 | Given links, junctions, unmarked or foreign folders in the temp folder, when the sweep runs, then nothing outside this app's own dead folders is touched | P1 | domain |
| STO-07 | Given the user opens many files in one page, when results are reopened, then at most 64 files are remembered, oldest forgotten first | P3 | domain |

## 14. Command line

| ID | Scenario (given / when / then) | Priority | Tested by |
|---|---|---|---|
| CLI-01 | Given a picture, when `vision-lab run` processes it, then it writes the PNG and the same manifest the server produces | P1 | API |
| CLI-02 | Given a clip, when it is run from the command line, then frames and their table are written, replacing only the command's own frames | P2 | API |
| CLI-03 | Given an output already exists, when the command runs without --overwrite, then it is kept, and a folder is never replaced by a file or the reverse | P1 | API |
| CLI-04 | Given a bad input, when the command runs, then it reports the API's error code and writes nothing | P2 | API |
| CLI-05 | Given a wrong setting in the environment or the flags, when the server is started, then it stops with a message and starts nothing | P2 | API |
| CLI-06 | Given the other commands, when they run, then they list operations, verify samples, report versions and never fail because of help text | P3 | API |

## 15. Operating the server

| ID | Scenario (given / when / then) | Priority | Tested by |
|---|---|---|---|
| OPS-01 | Given a full disk, an unwritable store, stopped workers or a failing check, when readiness is asked, then it answers 503 naming the check, while liveness stays up | P1 | API |
| OPS-02 | Given a check fails and later passes, when readiness is polled, then each change is logged once, not on every poll | P3 | API |
| OPS-03 | Given JSON logs, when records carry extra fields or hostile text, then only known fields are written and one record stays one line | P1 | domain, API |
| OPS-04 | Given metrics, when they are not switched on, then the endpoint does not exist; when on, they are bounded, correct and carry nothing sensitive | P1 | API |
| OPS-05 | Given 1 to 8 simultaneous users running 8 kinds of job, when the load test runs, then every job completes and the client's and the server's counts agree | P2 | tool |
| OPS-06 | Given a run is working, when the server stops, then the page says the server cannot be reached and stops claiming work is going on; once it is back, a new run works | P2 | UI |

## 16. Packaging, dependencies and documentation

| ID | Scenario (given / when / then) | Priority | Tested by |
|---|---|---|---|
| PKG-01 | Given the wheel, when it is installed in a clean environment from the runtime lock alone, then the command and the server work | P1 | tool |
| PKG-02 | Given a wheel missing files or carrying caches, tests, .env files, source maps or changed fixtures, when it is inspected, then it is refused | P1 | domain |
| PKG-03 | Given an installed wheel inside or beside a checkout, when it starts, then it uses only what it bundles, and explicit folders must exist | P1 | domain |
| PKG-04 | Given the lock files, when they are checked, then every pin is hash-locked and the runtime lock holds no development tools | P1 | domain |
| PKG-05 | Given the dependency audit, when an advisory is planted or the known-vulnerable control is missed, then it is reported or the run fails | P1 | domain |
| PKG-06 | Given .env.example, when it is compared with the code, then it lists exactly the variables read, with their real defaults, and says it is not read | P2 | domain |
| PKG-07 | Given the catalogue the web tests use, when it is compared with the running backend, then they are identical | P1 | API |
| PKG-08 | Given the product version, when it is read from the package, the web app, the code and the Dockerfile, then it is the same everywhere | P2 | domain |
| PKG-09 | Given the container files, when they are checked, then bases are pinned by digest, the user is unprivileged, the app's port is published on this computer only (only the demo's proxy faces the network) and nothing is pushed | P1 | static |
| PKG-10 | Given a free Docker engine, when tools/verify_container.sh builds the image and runs it read-only without capabilities, then it is healthy, passes the HTTP smoke test, runs as an unprivileged user and stops gracefully | P1 | tool, needs Docker |
| PKG-11 | Given the workflow files, when they are checked, then they are minimal, pinned and least-privilege | P2 | domain |
| PKG-12 | Given the documentation's diagrams, when they are parsed with Mermaid, then every one is valid | P3 | domain |

### Multi-user service (frozen)

| ID | Scenario | Priority | Tested by |
|---|---|---|---|
| SVC-01 | An authenticated request derives ownership from a signed API token. Anonymous, expired, foreign, wrong-audience and ID tokens receive 401. | P1 | API |
| SVC-02 | Two verified users get distinct views. The first user reads and deletes their output. The second user gets 404 even when supplying the first user's ID. | P1 | API, HTTP |
| SVC-03 | The server requires the configured Host and origin and rejects forwarded headers and oversized bodies. | P1 | API |
| SVC-04 | Concurrent retries by the same user share a single job. Changed inputs under the same key get 409, and another user can reuse the key. | P1 | API |
| SVC-05 | A user at the experiment or byte limit cannot displace another user's work. | P1 | API |
| SVC-06 | A disconnected or over-limit multipart stream creates no job and releases admission capacity. | P1 | API |
| SVC-07 | Completed files survive restart until their fixed expiry. Polling leaves expiry unchanged. | P1 | API |
| SVC-08 | SQLite upgrades schema v1 to v2 and excludes a second process from the active directory. | P1 | API |
| SVC-09 | After a forced process stop, a partial result is purged and a completed result stays visible only to its user in an isolated restore. | P1 | HTTP |
| SVC-10 | Clearing one's experiment history revokes and reclaims only that user's results. | P1 | API |

## 17. Lessons: Hough, keypoints, optical flow, neural networks

| ID | Scenario (given / when / then) | Priority | Tested by |
|---|---|---|---|
| LES-01 | Given a picture is open, when the operation list is opened, then the new lessons appear in their own groups, each with settings, an explanation and a note on real photos | P2 | UI |
| LES-02 | Given the command line, when a lesson operation is run on a sample file, then it writes the picture and a manifest with the lesson's numbers | P2 | API |
| HGH-01 | Given lines drawn at known places, when Hough lines runs, then it finds them and sorts them by angle; the edge view shows what voted, and its settings are validated | P1 | domain, API |
| HGH-02 | Given random texture, when Hough lines runs with loose settings, then it reports many false lines, and the default settings report far fewer | P2 | domain |
| HGH-03 | Given filled circles of known centre and radius, when Hough circles runs, then each is found within 2 px of its centre and 3 px of its radius | P1 | domain |
| KPT-01 | Given four exact point pairs, when the hand-written DLT runs, then it recovers the homography and agrees with OpenCV within 0.001 px | P1 | domain |
| KPT-02 | Given a picture, when the keypoint lesson runs, then the second view matches its true homography and every stage is reported and drawn | P1 | domain, API |
| KPT-03 | Given 200 deliberately wrong pairs, when the homography is fitted, then RANSAC stays within 3 px at the corners while least squares is off by more than 20 px | P1 | domain |
| KPT-04 | Given no homography could be estimated, when the result is shown, then the corner error reads "not available" and the tolerance check reads "No" | P3 | UI |
| FLW-01 | Given a texture that moves a known distance per frame, when either flow method runs, then it measures that distance | P1 | domain, API |
| FLW-02 | Given a sudden exposure change, when flow runs, then Lucas-Kanade's matching error jumps and it loses points, while Farneback barely reacts | P2 | domain |
| FLW-03 | Given a finished flow run, when frames are stepped through, then each frame's tracked, lost and moved numbers are shown and listed in the table | P2 | UI |
| NN-01 | Given logits, when softmax runs, then the probabilities sum to 1, match the worked example and stay finite for very large logits | P1 | domain |
| NN-02 | Given fixed boxes, when IoU and NMS run, then IoU has the known values and the hand-written NMS keeps exactly the boxes OpenCV keeps at every threshold | P1 | domain |
| NN-03 | Given a picture, when it is prepared for a network, then the classifier input follows the mean and std formula in RGB order and the detector input is letterboxed with gray padding | P1 | domain |
| NN-04 | Given a model file is missing or changed, when a lesson needs it, then the request fails before anything is queued, with a code that names the model and a message that says how to download it | P1 | API, UI |
| NN-05 | Given a model, when classification or detection runs, then the steps, probabilities, boxes before and after NMS, and timings are reported | P1 | API |
| NN-06 | Given a finished network run, when the result is shown, then the top five classes, the preprocessing steps and the detections are tables, and the NumPy-against-OpenCV check reads Yes or No | P2 | UI |

## 18. Public demo mode

| ID | Scenario (given / when / then) | Priority | Tested by |
|---|---|---|---|
| DEMO-01 | Given demo mode, when the server starts, then it needs the public host names, keeps results 30 minutes at most, refuses the metrics route, caps CPU time per job, and still needs the container bind scope to listen on 0.0.0.0 | P1 | API |
| DEMO-02 | Given demo mode, when a request names any host other than the configured public names, then it is refused with forbidden_origin | P1 | API |
| DEMO-03 | Given a reverse proxy, when a request arrives, then X-Forwarded-For is believed only from configured proxies and only its rightmost untrusted address counts, so a client cannot pick its own rate-limit key | P1 | domain |
| DEMO-04 | Given a client that has used its burst, when it starts another run, then it gets 429 with Retry-After before its request body is read, nothing is created, and its budget refills at the configured rate; a full client table never drops a live budget | P1 | API, domain |
| DEMO-05 | Given the global job limit is reached, when anyone starts a run, then it gets 429 busy with Retry-After until a slot frees | P1 | API |
| DEMO-06 | Given a visitor with no session, when the page lists or reads results, then no session is created; only starting a run creates one | P2 | API |
| DEMO-07 | Given a job that uses more CPU time than allowed, when it runs, then it stops between frames or repeats and fails with resource_limit cpu_time | P1 | API |
| DEMO-08 | Given expired results and no traffic, when the timer fires, then they are deleted from disk | P1 | API |
| DEMO-09 | Given demo mode, when any section of the page is shown, then a banner says it is a public demo, not to upload private images, and that files are deleted after processing | P1 | API, UI |

## 19. Manual scenarios

Record the date, operator, device and outcome for each completed scenario. The synthetic check below uses the local Windows 11 workbench.

- [ ] **UPL-12** (P2): Given the user's own photographs (large, a phone portrait, one with transparency), when they open them, then each opens or is refused with the limit, and the portrait's orientation is recorded. *Not done.*
- [ ] **UPL-13** (P2): Given a clip recorded on a phone (usually H.264), when it is opened, then it opens or the user reads that it could not be decoded, with no crash. *Not done.*
- [x] **UPL-14** (P3). On 2026-11-27, the Windows 11 workbench sampled and tracked the synthetic MP4 under a scratch path ending in `vidéo-ñ`. The raw upload was gone after processing and graceful shutdown emptied the scratch root.
- [ ] **LANG-09** (P2): Given every screen and the command-line help in Spanish, when a native speaker reads them, then they read naturally and correctly. *Not done.*
- [ ] **A11Y-06** (P2): Given NVDA running, when the user opens a sample, runs an operation, reads a pixel and steps through a video by keyboard, then every control, result, error and progress message is announced. *Not done.*
- [ ] **A11Y-07** (P2): Given a phone or tablet, when the user opens a sample, taps a pixel and drags the frame timeline, then touch works and nothing needs hover. *Not done.*
- [x] **A11Y-08** (P3). On 2026-11-27, Firefox 159 on Windows 11 passed the workbench tour through geckodriver 0.37.1. The checks covered keyboard pixel inspection, median validation, video, result reopen and delete, manifest download, comparisons, Spanish reload, file refusal and restart. The catalogue allows Firefox or Safari.
