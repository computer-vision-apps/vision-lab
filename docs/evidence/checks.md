# Verification records

## 2026-12-02

Application checks at `757b6786cd8448204b2d3fb7840adca42ea11b14`, based on
`0f54c7fac9db129fffc7d561cd2187abf5877528`. The lesson measurements ran at
`63047a5b894284c3d3cf374430bf02e068417363`. Windows 11, AMD Ryzen 7 7840HS, Python 3.13.15,
Node 22.13.1, npm 10.9.2, Microsoft Edge 158.0.4370.45. This branch's checks ran locally.

| Finding | Check and result | Remaining limit |
|---|---|---|
| LAB-P0-1 | `npm ci`, `npm audit --json`, `npm audit --omit=dev --json`. The original Windows lock returned one critical development advisory. Both audits returned zero findings after the lock moved from cross-spawn 7.0.6 to 7.1.0. | npm warned that ESLint 9 is out of support. |
| LAB-P1-1 | `node tools/run-python.mjs tools/evaluate_lessons.py 5` and `test_evaluate_lessons.py`. See the comparison below and the [timing trials](lessons.json). | One real clip and five passes per operation on a shared CPU. |
| LAB-P1-2 | `test_api_experiments.py`, `test_demo_mode.py`, and `real-lessons.spec.ts`. Aligned the two strawberry exposures (281/295 matches), withheld the warp for the cat pair (4 matches), refused the wrong file kind, duplicate primary parts and a combined over-limit upload, and refused a second upload in demo mode. Edge exercised cancel and retry at 320 and 1280 px. | Real pairs lack independent correspondence labels. The local browser workbench accepts the second file. |
| LAB-P1-3 | `real-lessons.spec.ts` opened Gravel, verified a pixel coordinate and focused the Y field with Tab, then moved from operation selector to the explanation, repetitions, and Run. English and Spanish passed at 320 and 1280 px with Windows Edge. A run with an empty model directory returned four expected 503 responses with translated setup text. In a separate Edge run, the same page retried and classified Tabby cat after the registered model and labels were restored. | Native Spanish, a physical phone and an interactive screen reader still need manual review. |
| LAB-P1-4 | `gallery-reflow.spec.ts` confirmed 320 px page and viewport widths at 100% and 200% root text in both languages. Tab reached each of the 20 sample buttons and Enter opened the first source disclosure without widening the page. | Windows Edge viewport and text scaling. |
| LAB-P2-1 | Baseline and Node 26 passed the hardened container smoke test. Python 3.15 failed the runtime install at the ONNX Runtime pin. | Public deployment and candidate adoption are pending. [Container runs](container-and-demo.md). |
| LAB-P2-2 | Eleven-photo replay and desktop/narrow classifier tests. Gravel's top class was dung beetle, followed by ant, acorn, ground beetle and wolf spider. Cat and both strawberry photos still produced the expected subject labels. | The 11 photos provide examples without a labeled classification test set. |

The Windows clean checkout used both hash-checked Python locks, the editable backend, `npm ci`, `npm run build`
and the registered model downloads. The built workbench at port 8000 returned a result for Tabby cat. The Vite
development route at port 5173 initially refused writes because its proxy rewrote Host. An explicit proxy setting
now forwards Host. An Edge run through the development proxy returned 202 and rendered the result.

The expanded Edge suite began returning 429 after its fresh browser contexts filled the local server's default
session capacity. The suite now uses a test server with 64 session slots. The narrow photo test waits for the
output image to supply its full pixel bounds before testing the coordinate.

Focused browser command:
`node node_modules/@playwright/test/cli.js test tests/e2e/gallery-reflow.spec.ts tests/e2e/real-lessons.spec.ts`.
The backend cases also run under `npm run check` from the repository root.

The [reviewed commit on GitHub](https://github.com/computer-vision-apps/vision-lab/actions/runs/46359443325) passed
four jobs: **Lint, types, unit tests, coverage, build, secret scan, workflow lint**; **Wheel, clean install and HTTP
smoke test (Linux)**; **Container image build and HTTP smoke test**; and **Browser tests (Microsoft Edge, Windows)**.
The Node candidate passed all four. The Python candidate passed the other three and failed the container job.
[Candidate runs](container-and-demo.md#2026-12-02-replay).

### Build and package

- `npm run check` passed in the first local run. The final `node tools/check.mjs --e2e --audit --package` run
  passed 629 Python tests, 198 web tests and 27 Edge tests. The Windows account cannot create symbolic links, so
  one Python test was skipped. Python's combined line and branch coverage was 98.10%. Web coverage was 98.47% statements,
  91.43% branches, 97.95% functions and 99.05% lines.
- The secret scanner found zero matches across 324 files and nine patterns. The history scan checked distinct
  UTF-8 blobs with those same patterns. OSV checked 44 Python packages and 511 npm packages with zero findings and
  detected the positive control.
- The 6,246,994-byte wheel was installed into a clean Windows virtual environment and passed HTTP smoke tests.
  The tested SHA-256 was `94c2167a0e30f6cceeab13cb6a5703dca10dcfb7b12a5bc7c421f00fe2575bd5`.
  The build still reports a production chunk over 500 kB. The image passed a separate hardened Linux smoke test.

### Results comparison

All rows use the [December replay](lessons.md), with the SHA-256 of each photo in the
[sample register](../../samples/manifest.json). The gallery was inspected to select examples of a good fit and a
failed fit. There was no detector training or adjustment using evaluation labels. The exact generated homography
and imposed exposure step are program-derived. The example subjects and wrong-class descriptions are the author's
observations. Independent human classification, detection and alignment labels are absent.

| Earlier result | December replay | Outcome |
|---|---|---|
| Grayscale and 3 × 3 kernel identical; resize within 1 gray level | Identical for grayscale and kernel on 11/11; maximum resize difference 1 over 11 photos | Reproduced |
| Four-point DLT within 0.00001 px | Maximum 0.0000087 px on 11 generated views | Reproduced |
| RANSAC 3.3 px worst, least squares 306–671 px with 200 wrong pairs per view | 3.286 px worst and 305.963–671.298 px across 11 generated views | Reproduced within rounding |
| Cat 64%; strawberries 90% and 99.6% | 63.9%, 90.4% and 99.6%, three named photos among 11 | Reproduced within rounding |
| Motorway 7 boxes; NumPy and OpenCV NMS agree | 7 for the named photo, agreement on 11/11 photos | Reproduced |
| Lucas–Kanade and Farnebäck at 641 / 46 operator fps | 417.0 / 35.8 operator fps p50 and 321.9 / 34.9 end-to-end offline fps p50. Five passes each, 67 retained frames per pass, 66.8% / 51.4% average host CPU during timed passes. Input 25 fps. | Timing changed; source rate reproduced |
| Exposure change: error 2.4 → 26 and 91/137 points lost | Median error 2.45 across the three retained frames before frame 60; 26.146 at the change; 91/137 lost | Reproduced within rounding |

### Dependency and media records

The Windows development override follows [the cross-spawn advisory](https://github.com/advisories/GHSA-ghv9-86vm-4v8m).
The patched npm tarball is by André Cruz, under MIT, with SHA-256
`45f2ecc5c1000c8043132b2b69fede0148a67d90ff07ce3eac8da7c74c2d3aa2`. npm verifies its SHA-512 from the
lockfile. The project's MIT license and per-file media attributions still apply. The model downloader checked the
existing Apache-2.0 files against [the model register](../../models/register.json). Training images are outside
the distributed files. [Installed package license inventory](licenses.md).

The four new captures show bundled gallery inputs or their numeric results. The arcade overlay has no
recognizable face or plate in the recorded view. The letter is a credited vintage texture sample, with no financial
record shown. The source photos and screenshots were decoded and checked for EXIF and GPS. For the motorway clip,
the license, source and content hash are recorded in the sample register. An all-frame privacy review is pending.

### Earlier checks

Date: 2026-11-29. Machine: Windows 11 Home, AMD Ryzen 7 7840HS, 31 GB RAM. Python 3.13.15, Node 22.13.1,
Microsoft Edge. Branch
`v2/real-product`.

## All gates

Command: `node tools/check.mjs --e2e --audit --package`. Result: all gates passed.

| Gate | Result |
|---|---|
| TypeScript, ESLint | passed |
| Vitest with coverage | 197 tests passed; statements 99.08%, branches 92.62%, functions 98.69%, lines 99.51% |
| Production build | passed |
| Ruff, mypy (strict) | passed |
| pytest with coverage | 621 passed, 1 skipped (a symbolic-link test this Windows account cannot run); 98% combined |
| Catalog contract fixture | passed |
| Secret scan | 300 files, 9 rules, 0 findings |
| Workflow files | passed |
| Wheel build, clean install and HTTP smoke test | passed |
| Dependency audit (OSV) | 44 PyPI and 511 npm packages, 0 findings, positive control detected |
| Playwright in Edge | 17 passed |

Each development commit was also checked on its own, in a clean worktree without the downloaded models, with
`node tools/check.mjs`: all gates passed every time, and the real-model test was skipped with its reason.

## README quick start

The README's commands, run in order from a fresh clone of the branch in PowerShell: setup took 49 seconds with warm
package caches, the server became ready, the page and its 20 samples were served, and the command-line example wrote
`lines.png`.

## Exercises

`python -m pytest exercises -m exercise`: 29 tests fail against the stubs (each raises `NotImplementedError`), pass
against reference solutions kept outside the repository, and are skipped without `-m exercise`.

## Links and text

Every relative link and heading anchor in the Markdown files resolves; 16 of 17 external links answered 200 and the
seventeenth failed only in the checker's URL parsing (its parentheses are now percent-encoded). The search for the
terms the documentation standard excludes leaves only code, folder names and architecture decision numbers.

Container and demo: [container-and-demo.md](container-and-demo.md). Lessons: [lessons.md](lessons.md).
