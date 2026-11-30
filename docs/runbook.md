# Vision Lab runbook

For whoever runs Vision Lab: on a desktop, in a container, or as the public demo. Last updated 2026-11-29.
Putting the demo online is in [deploy.md](deploy.md).

**Scope.** Sections 1–9 cover the workbench, its container and the public demo. Section 10 covers the experimental
multi-user service, which is frozen.

**Cost.** Everything this runbook uses is free and open source (Python, Docker Engine, Prometheus text format). Nothing
here needs an account, a paid service or a payment method.

## 1. Service targets

Measured with `python tools/load_test.py` on one machine (AMD Ryzen 7 7840HS, 16 threads, 31 GB, Windows 11), default
settings (2 workers), one keep-alive connection per simulated user. Raw data: [evidence/load.json](evidence/load.json);
tables: [evidence/RESULTS.md](evidence/RESULTS.md). The targets are **proposals** with headroom over what was measured.
They are not guarantees, and they are not field measurements (no real users exist yet).

| What users feel | Measured (worst p95 at up to 4 simultaneous users) | Target (p95) | Headroom |
|---|---|---|---|
| Cheap endpoints (`/health/ready`, `/api/v1/limits`) | 2.5 ms | 25 ms | 10x |
| One operation on a 1920x1080 picture, create to finished | 397 ms | 1 s | 2.5x |
| One operation on a 12-megapixel picture (4000x3000) | 2.3 s | 5 s | 2.2x |
| Motion tracking on the 120-frame sample clip | 1.13 s | 3 s | 2.7x |
| Jobs that end `failed` (not cancelled), of all finished | 0 of 1,440 | at most 0.1 % | n/a |
| Clean stop after SIGTERM or Ctrl+C | 0.2 s | within 30 s | 150x |

Capacity facts from the same run: throughput saturates at the worker count (about 10 to 14 jobs a second at 1080p, about
2 to 2.5 at 12 MP, about 3.5 for the video clip). Beyond 2 simultaneous users, latency grows in proportion to the queue
(8 users see about 4 to 5 times the single-user latency), so adding users past the worker count adds waiting, not
throughput. Peak server memory was about 190 MB for 1080p work and about 700 MB for 12 MP work with 2 workers, so roughly
350 MB per worker at the largest allowed picture (an estimate from two workers, not a measurement of more).

## 2. Run it

| How | Command | Notes |
|---|---|---|
| From source | `npm run build` then `npm run serve` | needs the dev environment (README) |
| From the wheel | `vision-lab` after `pip install` (README, "Install the wheel") | no Node needed; hash-locked runtime install |
| Container | `docker compose up --build vision-lab` | publishes `127.0.0.1:8000` only; read-only root; see section 8 for verifying it |
| Public demo | `docker compose --profile demo up --build -d demo caddy` | see [deploy.md](deploy.md) |

Configuration is real environment variables only (never a `.env` file); `.env.example` lists every name and default and a
test keeps it in step with the code. A bad value stops start-up with a one-line message and exit status 2.

## 3. Health

| Endpoint | Meaning | Use for |
|---|---|---|
| `GET /health/live` | The process answers. Always 200 while it runs | restart decisions |
| `GET /health/ready` | It can do its job now. 200 or 503 with `checks` | routing and container health |

`/health/ready` runs five checks and names the failing ones (never details): `samples`, `operators`, `storage_writable`,
`disk_space` (needs at least `VISION_LAB_MIN_FREE_BYTES`, default 256 MiB, free where files are written) and `workers`.
A failing set is logged once as `not ready: failing checks: ...` and once more when it recovers, so polling does not
flood the log. The container's `HEALTHCHECK` uses readiness.

## 4. Logs

`VISION_LAB_LOG_FORMAT=json` (the container default) writes one JSON object per line to standard error; `text` is for a
terminal. `VISION_LAB_LOG_LEVEL` is `DEBUG` to `CRITICAL`. Fields: `ts` (UTC), `level`, `logger`, `message`, and for
requests `correlation_id`, `method`, `path`, `status`, `duration_ms`; errors add `exc_type` and a bounded `stack`.

- Every response carries `X-Request-ID`. A user's error message shows the same id as `correlationId`: search the log for it.
- Only a fixed list of fields can appear in a JSON line, so a cookie, header or upload can never reach the log by accident.
  The request log has the path only: no query string, cookies or bodies (tested).

## 5. Metrics

Off by default. `VISION_LAB_METRICS=on` adds `GET /metrics` (Prometheus text format; counts and sizes only; the same Host
check as every other route, so a scraper must reach it as `127.0.0.1` or `localhost`). Series are bounded: labels use the
route *template*, never identifiers, and are capped at 200 routes.

| Metric | Type | Use |
|---|---|---|
| `vision_lab_http_requests_total{method,route,status}` | counter | error ratio (`status="5xx"`) |
| `vision_lab_http_request_duration_seconds{route}` | histogram | endpoint latency |
| `vision_lab_job_duration_seconds{kind}` | histogram | **the user-facing latency SLO** (creation to end, queue included) |
| `vision_lab_jobs_total{kind,status}` | counter | failure ratio |
| `vision_lab_jobs_in_flight{state}` | gauge | queue depth (`queued`) and busy workers (`processing`) |
| `vision_lab_sessions`, `_experiments_stored`, `_store_bytes`, `_pending_upload_bytes` | gauge | saturation against the limits |
| `vision_lab_process_resident_memory_bytes`, `_uptime_seconds`, `_build_info{version}` | gauge | memory and restarts |

Example alert rules. **Unverified:** written from the Prometheus documentation; no Prometheus was available to load them.

```yaml
groups:
  - name: vision-lab
    rules:
      - alert: VisionLabNotReady
        expr: probe_success{job="vision-lab-ready"} == 0   # from a blackbox probe of /health/ready
        for: 2m
      - alert: VisionLabServerErrors
        expr: sum(rate(vision_lab_http_requests_total{status="5xx"}[5m])) / sum(rate(vision_lab_http_requests_total[5m])) > 0.01
        for: 10m
      - alert: VisionLabJobsSlow
        expr: histogram_quantile(0.95, sum by (le) (rate(vision_lab_job_duration_seconds_bucket{kind="image"}[10m]))) > 5
        for: 15m
      - alert: VisionLabJobsFailing
        expr: sum(rate(vision_lab_jobs_total{status="failed"}[15m])) / sum(rate(vision_lab_jobs_total[15m])) > 0.001
        for: 15m
      - alert: VisionLabStoreNearlyFull
        expr: vision_lab_store_bytes > 0.8 * 1073741824    # the 1 GiB store limit
        for: 10m
```

## 6. Deploy, upgrade, roll back

Nothing is persisted (by design, in the workbench and the demo), so there is no data migration and no restore: **an
upgrade or a rollback is "install the other version and restart"**, and a restart starts empty. Experiments in flight are lost on restart and
the page shows that they no longer exist.

- **Wheel.** Keep the previous `vision_lab-X.Y.Z-py3-none-any.whl` and its `.sha256`. Upgrade: verify the checksum, then
  `pip install --no-deps <new wheel>` (runtime packages come from `backend/requirements.lock.txt` with `--require-hashes`).
  Roll back: `pip install --no-deps <old wheel>`. `tools/verify_wheel.py` does a full clean install and HTTP test.
- **Container.** Tag images by version, never `latest`. Roll back by starting the previous tag. Base images are pinned by
  digest in the `Dockerfile`; move them deliberately and re-run `tools/verify_container.sh`.
- **Backup and restore.** The workbench uses temporary files. See section 10 for the service data directory.
  What *is* tested: starting from an empty store, and cleaning up after a killed server (section 7).
- **Secrets.** None exist in the workbench or the demo, so there is nothing to rotate. Do not add any to the image or the
  wheel.

## 7. Incidents

| Symptom | Check | Action |
|---|---|---|
| `/health/ready` is 503 | `checks` in the body, and the log line `not ready: failing checks` | see the next rows |
| `disk_space` fails | free space where the temp folder is (container: the `/tmp` tmpfs size) | free disk, or raise `tmpfs` size; lower `VISION_LAB_MIN_FREE_BYTES` only knowingly |
| `storage_writable` fails | permissions on the temp folder; read-only mount | restore a writable temp folder (the container needs its `/tmp` tmpfs) |
| `workers` fails | the server is shutting down or its pool was stopped | restart it; this check should only fail during shutdown |
| Users see "too many people are using this server" (429 `resource_limit`) | `vision_lab_sessions` against `VISION_LAB_MAX_SESSIONS` (20; 500 in the demo) | wait for the 30-minute idle expiry or restart. On a desktop, any process on the machine can hold all sessions. Large uploads refused at this stage can reach the browser as a connection reset |
| Demo visitors see "too many runs from your address" (429 `rate`) | the visitor's rate: a burst of 6, then 12 runs a minute by default | expected under heavy use; raise `VISION_LAB_DEMO_RATE_PER_MINUTE` only if the server has room. If everyone sees it, check that `VISION_LAB_TRUSTED_PROXIES` names your proxy: otherwise all visitors share the proxy's address |
| Demo visitors see "the demo server is busy" (429 `busy`) | queued and running jobs against `VISION_LAB_DEMO_MAX_ACTIVE_JOBS` (4) | wait; or raise it together with `VISION_LAB_WORKERS` and the container's CPU limit |
| A demo run fails with "more processing time than the server allows" | `VISION_LAB_JOB_CPU_SECONDS` (30) | expected for very large inputs; raise it only knowingly |
| Memory high or container restarted (OOM) | `vision_lab_process_resident_memory_bytes`; about 350 MB per worker at 12 MP | lower `VISION_LAB_WORKERS` or `VISION_LAB_MAX_IMAGE_PIXELS`, or raise the container memory limit |
| Jobs slow | `vision_lab_job_duration_seconds`, `vision_lab_jobs_in_flight{state="queued"}` | queue depth above the worker count means waiting, not slowness; see section 1 |
| A job never ends | the experiment's status | cancel it in the UI, or delete it; a single operator call cannot be interrupted, so very large inputs take their full time |
| `vision-lab-xxxxxxxx` folders in the temp directory | each holds an `.owner.json` | a killed server leaves one; the next start removes folders whose process is gone. Folders without the marker (from older versions) are never removed automatically |
| Someone wants to reach the workbench from another machine | n/a | **Do not** expose the workbench: it has no limits for strangers. Run the public demo instead ([deploy.md](deploy.md)) |

## 8. Verifying the container (free, on Windows)

The container needs a free engine, not Docker Desktop (whose free use has conditions). On Windows 11 (done on 2026-11-23):
`wsl --install -d Ubuntu-24.04 --web-download --no-launch` (WSL2 itself needs one restart of Windows the first time), then
inside Ubuntu `sudo apt-get install -y docker.io docker-buildx docker-compose-v2 python3`. `docker-buildx` makes builds use
BuildKit, which is what CI uses; without it Docker prints a legacy-builder warning but still builds.

**Set the bridge MTU first.** WSL2's network MTU is 1380 and Docker's bridge defaults to 1500; without matching them
every download inside an image build is reset and `npm ci` dies after many minutes (`ECONNRESET`, "Exit handler never
called"). Check with `cat /sys/class/net/eth0/mtu`, then:

```bash
echo '{ "mtu": 1380 }' | sudo tee /etc/docker/daemon.json   # use your host's number
sudo service docker restart
```

Then, from the repository inside WSL (the Windows drives appear under `/mnt/`):

```bash
sudo service docker start
bash tools/verify_container.sh      # about a minute once the base images are cached
docker compose up --build vision-lab   # stop with Ctrl+C, then `docker compose down`
```

The script builds the image, runs it read-only with no capabilities, waits for the health check, runs the same HTTP smoke
test as the wheel, checks the user, the read-only root, the absence of test tools, JSON logs and the metrics default, and
requires a clean stop. A SIGTERM stop exits with status 143 (the server re-raises the signal it handled after shutting
down cleanly); the script accepts 0 or 143.

## 9. Routine

- Weekly: the `dependency-audit` workflow (or `node tools/check.mjs --audit`). Triage every finding (is it reachable, shipped, fixed in a
  newer version?); a genuine exception goes in `tools/audit-allowlist.json` with a reason and an **expiry date**.
- On each OpenCV update: re-run the whole suite. The audit does not cover OpenCV's bundled codec libraries, so read the
  OpenCV release notes for codec fixes by hand.
- Before a release: `node tools/check.mjs --e2e --audit --package`, then the container script and, for the demo,
  `tools/smoke_demo.py`. Record dated results in the architecture guide's appendix B.

## 10. Advanced: multi-user service (experimental)

**Frozen.** This mode is kept working and tested, but it gets no new features: no browser sign-in, no TLS ingress and
no process isolation. It stores results per user in SQLite and needs an external identity provider, and it only
accepts connections from your own computer. To share the lab publicly, use the demo mode instead (docs/deploy.md).

From the repository root, in a fresh PowerShell session, set these values for a provider that issues
RS256 JWT API access tokens with the `at+jwt` header type. Set the issuer and audience to the exact
token claim values. Place the issuer's RSA public key at the configured path. Keep private keys and
credentials with the identity provider. Choose a private data directory with access restricted to the
Windows user or POSIX service account that operates this instance.

```powershell
$env:VISION_LAB_MODE = 'service'
$env:VISION_LAB_PORT = '8010'
$env:VISION_LAB_PUBLIC_ORIGIN = 'http://127.0.0.1:8010'
$env:VISION_LAB_ALLOWED_HOST = '127.0.0.1:8010'
$env:VISION_LAB_TRUSTED_PROXY = 'none'
$env:VISION_LAB_OIDC_ISSUER = 'https://issuer.example'
$env:VISION_LAB_OIDC_AUDIENCE = 'vision-lab-api'
$env:VISION_LAB_OIDC_PUBLIC_KEY = (Resolve-Path -LiteralPath '.tmp/issuer-public.pem').Path
$env:VISION_LAB_DATA_DIR = Join-Path (Get-Location).Path 'data/service'
node tools/run-python.mjs -m vision_lab
```

Use an `Authorization: Bearer` header for every experiment request. `POST /api/v1/experiments`
accepts the workbench multipart schema, for example a `request` part with
`{"operator":"identity","sampleId":"tiny-pattern","repeats":1}`. Set an optional `Idempotency-Key`
header. Poll the returned `Location`, then fetch `/output` (PNG, optionally `?frame=N` for video)
or `/manifest` (JSON attachment). `DELETE` to the job location revokes it. `DELETE /api/v1/experiments`
clears the signed-in user's experiment history. Status 401 indicates an invalid or missing token.
Status 404 covers missing or inaccessible jobs. To run the workbench and this service at once, use a separate process and port for each.

Run the two-identity, forced-stop and offline restore drill without a provider account. Tests generate and
verify real signatures from an ephemeral key. The test database and outputs are disposable.

```powershell
node tools/run-python.mjs -m pytest -q backend/tests/test_service_profile.py backend/tests/test_service_storage.py backend/tests/test_service_recovery.py
```

**Backup and restore.** Stop the service before copying the entire `DATA_DIR` (SQLite and artifacts)
to a private location. Restart the live instance after the copy completes. For verification, copy the
backup into a fresh directory and start a separate instance, reachable only from this computer, with that directory and an unused
port. Use the same issuer and audience, and retain the public key configuration. Confirm a user can
read and delete a known result on the restored instance and a second verified user gets 404. Keep
backup retention aligned with the privacy policy. A copy captured before deletion can contain the
deleted output. The live restore drill takes place on a disposable copy.

**Failure recovery.** The exclusive database lock requires the first instance to stop before another
process opens the same directory. A restart changes unfinished jobs to `failed` with reason `interrupted`.
The client can submit a new job with a fresh idempotency key. Expiry remains enforceable after restore.
Use a fresh PowerShell session and `node tools/run-python.mjs -m vision_lab` for the default workbench.

