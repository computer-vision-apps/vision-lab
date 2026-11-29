#!/usr/bin/env bash
# Prove the container image builds and behaves: run on Linux or inside WSL2, with a free Docker engine installed.
#
#   bash tools/verify_container.sh              build, run hardened, check, stop
#   IMAGE=vision-lab:test PORT=18000 bash tools/verify_container.sh
#
# Steps: build the image; start it the way compose.yaml does (read-only root, no capabilities, no new privileges,
# published on 127.0.0.1 only); wait for the image's own health check; run tools/smoke_http.py against it; check the
# unprivileged user, the read-only file system, the absence of test tools, JSON logs and the metrics default; stop it
# with SIGTERM and require a clean exit (status 0 or 143) inside the grace period. Nothing is pushed anywhere; the container and the
# test image tag are removed at the end. Exit status 0 only if every check passed.
# Scenario [PKG-10] (docs/test-scenarios.md): this tool is the proof (it needs a Docker engine; see docs/runbook.md section 8).
set -euo pipefail

cd "$(dirname "$0")/.."
IMAGE="${IMAGE:-vision-lab:verify}"
PORT="${PORT:-18000}"
NAME="vision-lab-verify-$$"
GRACE=30
failures=0

pass() { printf 'PASS  %s\n' "$1"; }
fail() { printf 'FAIL  %s\n' "$1" >&2; failures=$((failures + 1)); }
check() { # check "description" command...
  local description="$1"; shift
  if "$@" >/dev/null 2>&1; then pass "$description"; else fail "$description"; fi
}
in_container() { docker exec "$NAME" "$@"; }
# Seconds from a clock that cannot step backwards (the wall clock of a WSL2 VM can, after the host sleeps).
monotonic_seconds() { awk '{ print int($1) }' /proc/uptime; }

cleanup() {
  docker rm -f "$NAME" >/dev/null 2>&1 || true
  docker image rm -f "$IMAGE" >/dev/null 2>&1 || true
}
trap cleanup EXIT

echo "== build"
docker build --tag "$IMAGE" .
size_bytes="$(docker image inspect --format '{{.Size}}' "$IMAGE")"
echo "image size: $((size_bytes / 1024 / 1024)) MiB"

echo "== run (read-only, no capabilities, loopback publish)"
docker run --detach --name "$NAME" --read-only --tmpfs /tmp:size=2g --cap-drop ALL \
  --security-opt no-new-privileges:true --pids-limit 256 --memory 3g \
  --publish "127.0.0.1:${PORT}:8000" "$IMAGE" >/dev/null

echo "== health"
healthy=no
for _ in $(seq 1 45); do
  status="$(docker inspect --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}' "$NAME")"
  if [ "$status" = healthy ]; then healthy=yes; break; fi
  sleep 2
done
if [ "$healthy" = yes ]; then pass "the image's own health check reports healthy"; else fail "health check did not become healthy"; fi

echo "== black-box smoke test over HTTP"
if python3 tools/smoke_http.py --base-url "http://127.0.0.1:${PORT}" --wait-seconds 60; then
  pass "HTTP smoke test (health, web app, headers, runs, upload, video, manifest, refusals)"
else
  fail "HTTP smoke test"
fi

echo "== container properties"
[ "$(docker inspect --format '{{.Config.User}}' "$IMAGE")" = "10001:10001" ] && pass "image is configured to run as 10001:10001" || fail "image user"
[ "$(in_container id -u)" = 10001 ] && pass "the process runs as an unprivileged user (uid 10001)" || fail "process user"
check "the root file system is read-only (writing /app fails)" bash -c "! docker exec '$NAME' sh -c 'touch /app/x'"
check "scratch space is writable (/tmp)" in_container sh -c 'touch /tmp/ok && rm /tmp/ok'
check "no test or lint tools are installed (pytest, ruff, mypy)" bash -c \
  "! docker exec '$NAME' python -c 'import importlib.util as u,sys; sys.exit(0 if any(u.find_spec(n) for n in (\"pytest\",\"ruff\",\"mypy\")) else 1)'"
check "metrics are off by default (/metrics is 404)" python3 -c "
import sys, urllib.request, urllib.error
try:
    urllib.request.urlopen('http://127.0.0.1:${PORT}/metrics', timeout=5)
except urllib.error.HTTPError as error:
    sys.exit(0 if error.code == 404 else 1)
sys.exit(1)"
check "logs are one JSON object per line" bash -c "docker logs '$NAME' 2>&1 | tail -20 | python3 -c '
import json, sys
lines = [l for l in sys.stdin.read().splitlines() if l.strip()]
assert lines, \"no log lines\"
[json.loads(l) for l in lines]'"

echo "== graceful stop (SIGTERM, ${GRACE}s grace)"
started="$(monotonic_seconds)"
docker stop --time "$GRACE" "$NAME" >/dev/null
elapsed=$(($(monotonic_seconds) - started))
exit_code="$(docker inspect --format '{{.State.ExitCode}}' "$NAME")"
# uvicorn finishes its clean shutdown and then re-raises the signal it handled, so a SIGTERM stop reports 143 (128 + 15).
if { [ "$exit_code" = 0 ] || [ "$exit_code" = 143 ]; } && [ "$elapsed" -lt "$GRACE" ]; then
  pass "stopped cleanly in ${elapsed}s (exit code ${exit_code})"
else
  fail "stop took ${elapsed}s with exit code ${exit_code}"
fi

echo
if [ "$failures" -eq 0 ]; then echo "container verification passed"; else echo "container verification FAILED ($failures)" >&2; fi
exit "$([ "$failures" -eq 0 ] && echo 0 || echo 1)"
