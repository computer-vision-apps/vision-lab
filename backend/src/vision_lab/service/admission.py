"""Demo-mode admission: how often one client may start work, decided before any request body is read.

Each client address has a token bucket: it holds up to `burst` tokens, every new run spends one, and tokens come back
at `rate_per_minute`. An empty bucket is refused with 429 and the number of seconds until the next token. The table
of buckets is bounded: when it is full, only buckets that have refilled completely are dropped (such a client is
indistinguishable from a new one, so no live budget is ever reset), and if none can be dropped a new address is
refused. The table lives in this process only; several replicas would each keep their own (docs/deploy.md).
"""

from __future__ import annotations

import math
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

from vision_lab.config import DemoSettings
from vision_lab.errors import ErrorCode, LabError

FULL_TABLE_RETRY_SECONDS = 60


@dataclass
class _Bucket:
    tokens: float
    updated: float


class Admission:
    def __init__(self, settings: DemoSettings, clock: Callable[[], float] = time.monotonic) -> None:
        self._rate = settings.rate_per_minute / 60.0  # tokens per second
        self._burst = float(settings.burst)
        self._limit = settings.rate_per_minute
        self._max_clients = settings.max_clients
        self._clock = clock
        self._buckets: dict[str, _Bucket] = {}
        self._lock = threading.Lock()

    def _refilled(self, bucket: _Bucket, now: float) -> float:
        return min(self._burst, bucket.tokens + (now - bucket.updated) * self._rate)

    def _make_room(self, now: float) -> None:
        for client in [c for c, b in self._buckets.items() if self._refilled(b, now) >= self._burst]:
            del self._buckets[client]
        if len(self._buckets) >= self._max_clients:
            raise LabError(ErrorCode.RESOURCE_LIMIT, what="clients", limit=self._max_clients,
                           retryAfter=FULL_TABLE_RETRY_SECONDS)  # fmt: skip

    def admit(self, client: str) -> None:
        """Spend one token for `client`, or raise LabError(resource_limit, what=rate) saying when to retry."""
        with self._lock:
            now = self._clock()
            bucket = self._buckets.get(client)
            if bucket is None:
                if len(self._buckets) >= self._max_clients:
                    self._make_room(now)
                bucket = self._buckets[client] = _Bucket(self._burst, now)
            tokens = self._refilled(bucket, now)
            if tokens < 1.0:
                wait = max(1, math.ceil((1.0 - tokens) / self._rate))
                raise LabError(ErrorCode.RESOURCE_LIMIT, what="rate", limit=self._limit, retryAfter=wait)
            bucket.tokens, bucket.updated = tokens - 1.0, now

    def tracked(self) -> int:
        with self._lock:
            return len(self._buckets)
