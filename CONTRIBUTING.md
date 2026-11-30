# Contributing to Vision Lab

Read [docs/architecture.md](docs/architecture.md) (components, decisions) and [docs/testing.md](docs/testing.md) (how
to write a test) before changing anything. This file is the short, practical version.

## Set up

Python 3.12+ (3.13.15 is what the checks ran on) and Node 22.12+ (22.13.1 used).

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install --require-hashes -r backend/requirements-build.lock.txt -r backend/requirements-dev.lock.txt
.venv\Scripts\python -m pip install --no-deps --no-build-isolation -e backend
npm ci
```

On macOS and Linux use `.venv/bin/python`. Installs are **hash-checked** and use the exact versions in the lock files.
The editable install matters: the server finds the samples, the built web app and the content file relative to the
checkout, so run it from this checkout, not from a copy.

## Before you open a pull request

```powershell
node tools/check.mjs --e2e          # every gate, including the 17 Edge browser tests
node tools/check.mjs --audit        # adds the dependency audit (needs network)
node tools/check.mjs --package      # adds: build the wheel, install it in a clean venv, test it over HTTP
```

`check.mjs` stops at the first failure and prints which gate failed. A pull request needs the first command green; run
the others when you touched dependencies or packaging. Report what you ran and what you did not.

Rules that fail the build, so you do not find them in review:

- Coverage is at least 90 % on every metric, for web and backend. New auth or data-integrity logic needs 95 %.
- All authored, user-facing text lives in `public/vision-lab.model.json`, in **both** `en` and `es`, with matching keys
  and placeholders. The server returns codes and numbers, never sentences. The contract tests list anything missing.
- Limits are enforced while a body streams, before anything is decoded. New limits go in `config.Limits` and
  `/api/v1/limits`.
- Source lines up to 120 characters, functions up to 50 lines, files up to 300 lines, complexity up to 10 (Ruff and
  ESLint enforce what they can).
- No new network call, telemetry or remote font without a design decision and a row in the egress table (architecture
  section 8).
- Never commit model weights or third-party media. Models are listed in `models/register.json` and downloaded by
  `tools/download_models.py`; real photos are imported by `tools/import_real_samples.py`, which records their license.
- Never log, print or commit secrets. `tools/scan_secrets.py` runs in every check.

## Changing dependencies

Versions are exact and hash-locked, so a change is deliberate and reviewable.

**Python** (`backend/pyproject.toml` is the source; three lock files are generated from it). Use a separate throwaway
environment for the resolver so the project environment stays exactly what the locks describe:

```powershell
python -m venv $env:TEMP\locktools
$env:TEMP\locktools\Scripts\python -m pip install pip-tools==7.7.0
cd backend
# 1. edit the pin in pyproject.toml, then regenerate (runtime first: the dev lock is constrained by it)
$env:TEMP\locktools\Scripts\pip-compile --generate-hashes --strip-extras --no-emit-index-url -o requirements.lock.txt pyproject.toml
$env:TEMP\locktools\Scripts\pip-compile --generate-hashes --strip-extras --no-emit-index-url --extra dev -c requirements.lock.txt -o requirements-dev.lock.txt pyproject.toml
$env:TEMP\locktools\Scripts\pip-compile --generate-hashes --allow-unsafe --strip-extras --no-emit-index-url --only-build-deps --build-deps-for wheel -o requirements-build.lock.txt pyproject.toml
```

Set `CUSTOM_COMPILE_COMMAND` to `see CONTRIBUTING.md, section 'Changing dependencies'` first so the lock headers carry
no machine paths, and make sure the files end up with LF line endings. `backend/tests/test_locks.py` checks the result:
every pin hashed, runtime lock free of dev tools, dev lock a superset, build lock equal to `build-system.requires`.

**Web:** `npm install --save-exact <package>@<version>` (no `^` or `~`), commit `package-lock.json`.

After either: run `node tools/check.mjs --e2e --audit --package`. If the audit reports something, triage it with
evidence (reachable? shipped? fixed version?). A genuine, reviewed exception goes in `tools/audit-allowlist.json` with
the advisory id, the package, a reason that explains the decision and an **expiry date**; an expired entry stops
allowing anything, and an entry that matches nothing is itself reported. Never add a blanket suppression.

## Adding an operator

1. Write the algorithm in `backend/src/vision_lab/core/`: NumPy, OpenCV or onnxruntime only, no HTTP and no files.
2. Register an `OperatorSpec` with its parameter schema in a `core/catalog_*.py` file (`models=` if it needs a model).
   A new group also goes into `GROUP_ORDER` in `src/features/inspector/OperatorPanel.tsx`.
3. Add its text to `public/vision-lab.model.json` in English and Spanish: name, summary, explanation, the note on real
   photos, every setting's label and choice, and a label for every new measurement.
4. Regenerate the fixture: `python tools/dump_catalog.py`.
5. Add its scenarios to `docs/testing.md` and the tests that carry their IDs.

`vision-lab operators`, the API and the web app show it automatically, because they read the same registry.

## Git

Work on a feature branch and open a pull request; never commit to `main` directly. Keep commits focused, and write the
message about *why*. Do not commit `.env` files, `release/`, `dist/`, caches or anything under `.venv`.
