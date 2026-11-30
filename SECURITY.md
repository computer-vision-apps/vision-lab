# Security policy

## Reporting a vulnerability

**No private reporting channel has been set up yet** (for example GitHub private vulnerability reporting). Until one
exists, contact the maintainer privately through their GitHub profile and do not open a public issue.

When reporting, include the version (`vision-lab version`), how you ran it (source, wheel, container), the request or
file that triggers the problem, and what you expected. Please do not test against anyone else's installation.

## What is supported

Only the latest released version receives fixes. There is no released version yet: the repository is at `0.1.0` and
nothing has been published.

## What the application is, and is not, designed to defend against

Vision Lab runs in two ways, neither with accounts:

- **The workbench** (default) answers only your own computer. Its protections are aimed at other web pages in the same
  browser (DNS rebinding, cross-site requests), hostile or oversized media files, and runaway work.
- **The public demo** (`VISION_LAB_MODE=demo`) faces the internet behind an HTTPS proxy. On top of the workbench's
  checks it answers only its configured host names, limits each client address and the whole server before reading
  any upload, caps CPU time per job, and deletes everything within 30 minutes.

Details: [docs/architecture.md](docs/architecture.md), section 8.

In scope for a report:

- A bypass of the Host, Origin, `Sec-Fetch-Site` or client-header checks.
- A way around the demo's rate, busy or CPU limits, or a way to choose another client's rate-limit address.
- A way to read or delete another session's experiments.
- A file that makes the server read, write or execute outside its scratch folder, or to run unbounded work or memory
  despite the documented limits.
- Information leakage in errors, logs or manifests (stack traces, paths, cookies, secrets).
- A flaw in the shipped container or wheel configuration (privileges, writable paths, bundled secrets).

**Out of scope, by design:** exposing the *workbench* to a network (it has no limits for strangers; use the demo mode
instead), and the frozen multi-user service beyond what [docs/runbook.md](docs/runbook.md) section 10 describes.

## Dependencies and supply chain

- Every dependency is pinned to an exact version and hash-locked. Installs use `--require-hashes`.
- `node tools/check.mjs --audit` (and the weekly `dependency-audit` workflow, once hosted) checks every pinned package,
  development tools included, against the OSV database. Reviewed exceptions are listed, with a reason and an expiry
  date, in `tools/audit-allowlist.json`.
- OpenCV wheels bundle their own image and video codec libraries. A package audit does **not** cover those native
  binaries or the Python and Node runtimes; they are tracked by pinning the exact OpenCV version and re-testing when
  it changes (architecture ADR-2).
- Secrets are never read from a file in the repository; configuration is real environment variables only, and the
  repository scan (`tools/scan_secrets.py`) runs in every check.

## Disclosure

Reports are acknowledged by the maintainer, fixed on a private branch where practical, and released with a note in
[CHANGELOG.md](CHANGELOG.md). Credit is given if you want it.
