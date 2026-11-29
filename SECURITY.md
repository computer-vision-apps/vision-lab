# Security policy

## Reporting a vulnerability

**Status: no private reporting channel has been set up yet.** The repository owner must add one (for example GitHub
private vulnerability reporting, or a monitored address) *before* this repository is made public, and replace this
paragraph. Until then, report privately to the repository owner directly and do not open a public issue.

When reporting, include the version (`vision-lab version`), how you ran it (source, wheel, container), the request or
file that triggers the problem, and what you expected. Please do not test against anyone else's installation.

## What is supported

Only the latest released version receives fixes. There is no released version yet: the repository is at `0.1.0` and
nothing has been published.

## What the application is, and is not, designed to defend against

Vision Lab is a **single-user tool that listens on the loopback address**. It has **no authentication**. Its
protections (see [docs/architecture.md](docs/architecture.md), section 11) are aimed at the realistic threats to such a
tool: other web pages in the same browser (DNS rebinding, cross-site requests), hostile or oversized media files, and
resource exhaustion by its own user's browser.

In scope for a report:

- A bypass of the Host, Origin, `Sec-Fetch-Site` or client-header checks.
- A way to read or delete another session's experiments.
- A file that makes the server read, write or execute outside its scratch folder, or to run unbounded work or memory
  despite the documented limits.
- Information leakage in errors, logs or manifests (stack traces, paths, cookies, secrets).
- A flaw in the shipped container or wheel configuration (privileges, writable paths, bundled secrets).

**Out of scope, by design:** reaching the server from another machine after binding it to a non-loopback address, or
publishing the container port on a network interface, is not supported and is not protected. Do not expose this version
to a network. The opt-in service API requires a signed bearer token and uses owner-scoped local storage. See the trust boundaries
and pending shared-access controls. [ADR-10](docs/architecture.md#adr-10-production-direction-a-second-profile-and-what-it-supersedes)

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

Reports are acknowledged by the owner, fixed on a private branch where practical, and released with a note in
[CHANGELOG.md](CHANGELOG.md). Credit is given if you want it.
