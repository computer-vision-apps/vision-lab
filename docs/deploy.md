# Deploying the public demo

Use these steps to run Vision Lab as a **public demo**. Visitors can open it without an account and see a banner
explaining where their files go.

The container and the demo were tested on a local machine. The hosted commands, real DNS and public TLS
certificate steps are **not tested**. [Local checks](#checked-locally).

## What demo mode does

Set `VISION_LAB_MODE=demo` and the server:

- shows the banner "Public demo. Don't upload private images. Files are deleted after processing." on every page;
- answers only the host names in `VISION_LAB_ALLOWED_HOSTS`;
- keeps no accounts and no database: results live in a temporary folder and are deleted 30 minutes after their last
  use at the latest (a timer sweeps them even when nobody visits), and when the server stops;
- checks, before reading an upload, that the visitor's address has runs left (a burst of 6, then 12 per minute by
  default) and that fewer than 4 jobs are queued or running across everyone; otherwise it answers 429 with
  `Retry-After`;
- keeps the usual upload limits (10 MB pictures, 25 MB and 10 s videos, checked while the upload streams) and stops
  any job that uses more than 30 seconds of CPU time;
- refuses to start with the metrics route switched on, or with results kept longer than 30 minutes.

The limits live in this one process. If you run several copies of the demo behind one address, each keeps its own
counts, so the totals multiply.

## Option A: a Linux server with Docker Compose and Caddy

**You need:** a Linux server with 2 CPU cores and 4 GB of memory or more, Docker Engine with the Compose plugin, a
domain name, and ports 80 and 443 open to the internet. Prices vary by provider; check them yourself.

1. Point a DNS `A` (and, if you have IPv6, `AAAA`) record for your demo name, for example `vision.example.org`, at
   the server's address. Wait until `nslookup vision.example.org` returns that address.
2. On the server, get the code and say which name to serve:

   ```bash
   git clone https://github.com/computer-vision-apps/vision-lab.git
   cd vision-lab
   echo "VISION_LAB_DOMAIN=vision.example.org" > .env    # read by Docker Compose only, never by the app
   ```

3. Build and start the demo and Caddy (the first build downloads and checks the two models, about 18 MB):

   ```bash
   docker compose --profile demo up --build -d demo caddy
   ```

   Name both services. `--profile demo up` without names would also start the private workbench on the same port.

4. Check it from the server, then from your own computer:

   ```bash
   python3 tools/smoke_demo.py --base-url http://127.0.0.1:8000           # on the server, before DNS settles
   python3 tools/smoke_demo.py --base-url https://vision.example.org       # anywhere
   ```

   The smoke test starts a handful of runs and ends by hitting the rate limit on purpose.

Caddy gets the HTTPS certificate by itself the first time someone visits. Keep the `caddy-data` volume: it holds the
certificates, and asking Let's Encrypt for new ones too often gets you rate-limited.

**Hosting more apps on the same server (not tested).** Add one site block per app to `deploy/Caddyfile`, each with its
own name and `reverse_proxy` target, and give each app its own compose project and port. Only one Caddy may own ports
80 and 443.

**Update.** `git pull`, then `docker compose --profile demo up --build -d demo caddy`. Uploads are temporary, so
nothing is lost except results people were looking at.

**Roll back.** `git checkout <previous tag or commit>` and the same command. Nothing in demo mode is stored, so there
is no data to migrate back.

**Logs.** `docker compose logs -f demo`. One JSON object per line: method, path, status and duration. No query
strings, headers, cookies or uploads are logged.

**Change a limit.** Edit the `demo` service's `environment` in `compose.yaml` (for example
`VISION_LAB_DEMO_RATE_PER_MINUTE`) and run the `up` command again. `.env.example` lists every setting.

## Option B: Hugging Face Spaces with the Docker SDK (not tested)

Spaces builds the repository's `Dockerfile` and runs it behind Hugging Face's own HTTPS proxy.

**Check the plan first.** Review the current Docker Space creation requirements and hardware limits before opening
an account. [Hugging Face Spaces hardware](https://huggingface.co/docs/hub/spaces-overview).

1. Create a new Space, choose **Docker** as the SDK and a blank template.
2. A Space reads its settings from a YAML block at the top of its own `README.md`. In your clone of the Space, copy
   this repository's files, then put this block above the first line of `README.md`:

   ```yaml
   ---
   title: Vision Lab
   sdk: docker
   app_port: 8000
   ---
   ```

3. In the Space's **Settings → Variables**, add:

   | Name | Value |
   |---|---|
   | `VISION_LAB_MODE` | `demo` |
   | `VISION_LAB_ALLOWED_HOSTS` | your Space's address, for example `yourname-vision-lab.hf.space` |
   | `VISION_LAB_TRUSTED_PROXIES` | `0.0.0.0/0,::/0` |

   Trusting every address is acceptable here only because a Space's container cannot be reached except through
   Hugging Face's proxy. Never set it that way on a server that is reachable directly.

4. Push. The build downloads the models; when the Space shows **Running**, open it and check the banner, or run
   `python tools/smoke_demo.py --base-url https://yourname-vision-lab.hf.space`.

The image runs as an unprivileged user and writes only to `/tmp`.

## Checked locally

The 2026-12-02 replay used Docker Engine 29.1.3 in WSL2. The hardened image passed and measured 202 MiB.
The demo reached HTTP readiness in 2.78 s at 2 vCPU and a 4 GiB cap, with 54.49 MiB idle and 147.7 MiB after the
sample smoke test. These are point readings from one local run. [Container checks](evidence/container-and-demo.md).

| What | Result |
|---|---|
| `bash tools/verify_container.sh`: build, read-only unprivileged run, health, HTTP smoke test, clean stop | passed; image 202 MiB |
| The demo without Caddy, `tools/smoke_demo.py --base-url http://127.0.0.1:8000` | passed: banner text served, foreign Host refused, no session for lookers, classifier ran, 7th run in a burst got 429 with `Retry-After` |
| The demo behind Caddy with `VISION_LAB_DOMAIN=localhost` (Caddy's local certificate) | on 2026-11-29, HTTPS worked, HTTP redirected to HTTPS, and the session cookie was `Secure` |
| Caddy with a real domain and certificate; Hugging Face Spaces | not run: needs a server, a domain or an account |
