# Container and public demo: local checks

Date: 2026-11-29. Machine: Windows 11 Home, AMD Ryzen 7 7840HS, 31 GB RAM, Docker Engine 29.1.3 and Docker Compose
2.40.3 inside WSL2 (Ubuntu 24.04). Code: branch `v2/real-product`, while the demo mode was built. Nothing was pushed or published.

## 1. Hardened container (local workbench mode)

Command: `bash tools/verify_container.sh` (inside WSL2, from the repository root).

```
== build
image size: 202 MiB
== health
PASS  the image's own health check reports healthy
== black-box smoke test over HTTP
PASS  HTTP smoke test (health, web app, headers, runs, upload, video, manifest, refusals)
== container properties
PASS  image is configured to run as 10001:10001
PASS  the process runs as an unprivileged user (uid 10001)
PASS  the root file system is read-only (writing /app fails)
PASS  scratch space is writable (/tmp)
PASS  no test or lint tools are installed (pytest, ruff, mypy)
PASS  metrics are off by default (/metrics is 404)
PASS  logs are one JSON object per line
== graceful stop (SIGTERM, 30s grace)
PASS  stopped cleanly in 1s (exit code 0)
```

The first attempt failed, and the failure was fixed before the run above: the runtime stage set
`VISION_LAB_MODELS_DIR` before copying the models in, so `vision-lab check-samples` refused the missing folder.

The image grew from 141 MiB (2026-11-23) to 202 MiB: onnxruntime and the two models (about 18 MB) for the
neural-network lesson.

## 2. The demo, without Caddy

Commands: `docker compose --profile demo up --build -d demo`, wait for `healthy`, then
`python3 tools/smoke_demo.py --base-url http://127.0.0.1:8000`.

```json
{
  "status": "passed",
  "mode": "demo",
  "retentionMinutes": 30,
  "cannyEdgePixels": 162318,
  "classifierTop1": "tiger cat",
  "classifierProbability": 0.638812,
  "secondsForBothRuns": 0.4,
  "acceptedBeforeLimit": 4,
  "retryAfterSeconds": 5,
  "refusal": {"what": "rate", "limit": 12, "retryAfter": 5}
}
```

The burst is 6 runs: the two runs in the middle of the test plus 4 more were accepted, and the 7th was refused with
429 and `Retry-After: 5`. Inside the container: `uid=10001(vision)`, `VISION_LAB_MODE=demo`, `VISION_LAB_HOST=0.0.0.0`
with `VISION_LAB_BIND_SCOPE=container`, models in `/opt/vision-lab/models`. The page is served with the usual
Content-Security-Policy, `X-Content-Type-Options: nosniff` and `Referrer-Policy: no-referrer`.

The classifier gave 0.6388 for "tiger cat" here and 0.6349 on Windows with the same model: the Linux and Windows
builds of onnxruntime differ slightly in floating-point results.

## 3. The demo behind Caddy

Commands: `VISION_LAB_DOMAIN=localhost docker compose --profile demo up -d demo caddy` (Caddy issues a certificate
from its own local authority for `localhost`), then requests with `curl -k`.

| Check | Result |
|---|---|
| `GET https://localhost/api/v1/limits` | `mode demo`, `retentionMinutes 30` |
| `GET http://localhost/` | 308 redirect to `https://localhost/` |
| `POST https://localhost/api/v1/experiments` | HTTP/2 202; the session cookie is `HttpOnly; Max-Age=1800; Path=/; SameSite=strict; Secure` (the app saw `https` through `X-Forwarded-Proto` from the trusted proxy) |
| `GET https://localhost/api/v1/limits` with `Host: attacker.example` | 200 with an empty body (0 bytes): Caddy's own answer, because no site matches; the app's refusal would have a JSON body |
| Caddy log lines at level `error` | 0 |

Afterwards: `docker compose --profile demo down` (all containers and the network this test created were removed).

## Not checked

- A real domain with a Let's Encrypt certificate, and a server reachable from the internet.
- Hugging Face Spaces.
- Load from many client addresses at once; the rate limit was exercised from one address.
