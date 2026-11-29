"""GET /metrics, installed only when VISION_LAB_METRICS=on. Counts and sizes only; see service/metrics.py."""

from __future__ import annotations

import time

import psutil
from fastapi import APIRouter, Response

from vision_lab.api.deps import StateDep
from vision_lab.service.metrics import CONTENT_TYPE

router = APIRouter()


@router.get("/metrics")
def metrics(state: StateDep) -> Response:
    stats = state.store.stats()
    process = psutil.Process()
    gauges = {
        'vision_lab_jobs_in_flight{state="queued"}': ("Jobs waiting for a worker or running.", stats.queued),
        'vision_lab_jobs_in_flight{state="processing"}': ("Jobs waiting for a worker or running.", stats.processing),
        "vision_lab_sessions": ("Anonymous sessions currently held.", stats.sessions),
        "vision_lab_experiments_stored": ("Experiments currently stored.", stats.experiments),
        "vision_lab_store_bytes": ("Bytes of experiment files stored.", stats.bytes_used),
        "vision_lab_pending_upload_bytes": ("Upload bytes reserved by jobs not yet finished.", stats.pending_bytes),
        "vision_lab_process_resident_memory_bytes": (
            "Resident memory of the server process.",
            process.memory_info().rss,
        ),
        "vision_lab_uptime_seconds": ("Seconds since the server process started.", time.time() - process.create_time()),
    }
    return Response(state.metrics.render(gauges), headers={"Content-Type": CONTENT_TYPE, "Cache-Control": "no-store"})
