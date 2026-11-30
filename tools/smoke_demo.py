"""Black-box smoke test of a running public demo, over real HTTP, with the standard library only.

    python tools/smoke_demo.py --base-url http://127.0.0.1:8000
    python tools/smoke_demo.py --base-url https://demo.example.org --host demo.example.org

Checks what a stranger meets: the web app with its demo banner text, a refused foreign Host header, no session for
someone who only looks, a real run on a bundled sample, the neural-network lesson (its models ship in the image),
and the rate limit answering 429 with Retry-After once the burst is spent. It starts real runs, so point it only at a
demo you operate. Exit 0 when every check passes, 1 otherwise.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from typing import Any

from smoke_http import OK, Client, SmokeFailure, expect, submit, wait_until_done, wait_until_ready

BANNER = "Public demo. Don't upload private images. Files are deleted after processing."
TOO_MANY = 429
FORBIDDEN = 403
MAX_ATTEMPTS = 60


def check_page(client: Client, host: dict[str, str]) -> dict[str, Any]:
    status, limits = client.json("GET", "/api/v1/limits", headers=host)
    expect(status == OK and limits["mode"] == "demo", f"the server is not in demo mode: {status} {limits}")
    expect(limits["retentionMinutes"] <= 30, "demo results must not outlive 30 minutes")  # ruff: ignore[magic-value-comparison]
    status, _, raw = client.request("GET", "/vision-lab.model.json", headers=host)
    expect(status == OK and BANNER in raw.decode("utf-8"), "the banner text is missing from the served content")
    status, _, _ = client.request("GET", "/api/v1/limits", headers={"Host": "attacker.example"})
    expect(status == FORBIDDEN, f"a foreign Host header was answered with {status}")
    status, headers, raw = client.request("GET", "/api/v1/experiments", headers=host)
    expect(status == OK and json.loads(raw) == [], "a first look must show an empty list")
    expect("set-cookie" not in {k.lower() for k in headers}, "looking must not create a session")
    return {"mode": limits["mode"], "retentionMinutes": limits["retentionMinutes"]}


def check_runs(client: Client) -> dict[str, Any]:
    started = time.perf_counter()
    plain = wait_until_done(client, submit(client, {"operator": "canny", "parameters": {}, "repeats": 1,
                                                    "sampleId": "motorway-day"}))  # fmt: skip
    expect(plain["status"] == "completed", f"a canny run did not complete: {plain.get('error')}")
    network = wait_until_done(client, submit(client, {"operator": "nn_classify", "parameters": {}, "repeats": 1,
                                                      "sampleId": "cat"}))  # fmt: skip
    expect(network["status"] == "completed", f"the classifier did not run: {network.get('error')}")
    best = network["result"]["measurements"]["top5"][0]
    return {"cannyEdgePixels": plain["result"]["measurements"]["edgePixels"], "classifierTop1": best["label"],
            "classifierProbability": best["probability"], "secondsForBothRuns": round(time.perf_counter() - started, 2)}


def check_rate_limit(client: Client) -> dict[str, Any]:
    """Start cheap runs until the server says 429 (over the rate, or busy); it must say when to come back."""
    request = {"operator": "identity", "parameters": {}, "repeats": 1, "sampleId": "tiny-pattern"}
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            submit(client, request)
        except SmokeFailure as failure:
            expect(f"returned {TOO_MANY}" in str(failure), f"expected 429, got: {failure}")
            status, headers, raw = client.request(
                "POST", "/api/v1/experiments", body=b"x", headers={"X-Vision-Lab-Client": "web",
                                                                     "Content-Type": "text/plain"},
            )  # fmt: skip
            retry = {k.lower(): v for k, v in headers.items()}.get("retry-after")
            expect(status == TOO_MANY and retry is not None, f"a refused run must carry Retry-After ({status})")
            return {"acceptedBeforeLimit": attempt - 1, "retryAfterSeconds": int(str(retry)),
                    "refusal": json.loads(raw)["error"]["params"]}  # fmt: skip
    raise SmokeFailure(f"no rate limit after {MAX_ATTEMPTS} runs")


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Smoke-test a running public demo over HTTP.")
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--host", help="Host header to send (default: the one in --base-url)")
    parser.add_argument("--wait-seconds", type=float, default=60.0)
    args = parser.parse_args(argv)
    host = {"Host": args.host} if args.host else {}
    try:
        wait_until_ready(args.base_url, args.wait_seconds)
        client = Client(args.base_url)
        report = {**check_page(client, host), **check_runs(client), **check_rate_limit(client)}
    except SmokeFailure as failure:
        print(f"FAIL  {failure}", file=sys.stderr)
        return 1
    print(json.dumps({"status": "passed", **report}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
