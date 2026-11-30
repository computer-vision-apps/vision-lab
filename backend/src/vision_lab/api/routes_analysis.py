"""Comparison-harness endpoints: deterministic suites over synthetic scenes (no user data involved)."""

from __future__ import annotations

import json

from fastapi import APIRouter, Request, Response

from vision_lab.api.deps import StateDep
from vision_lab.api.models import EvaluationView, SuiteInfo

router = APIRouter(prefix="/api/v1/analysis")


@router.get("/suites", response_model=list[SuiteInfo])
def suites(state: StateDep) -> list[SuiteInfo]:
    return [SuiteInfo(id=i, has_result=state.analysis.has_result(i)) for i in state.analysis.suite_ids()]


@router.post("/suites/{suite_id}/run", response_model=EvaluationView)
def run_suite(suite_id: str, request: Request, state: StateDep) -> EvaluationView:
    state.admit(request)  # demo mode: a suite is CPU work too, so it counts against the same rate
    return EvaluationView.model_validate(state.analysis.run(suite_id))


@router.get("/suites/{suite_id}/export")
def export_suite(suite_id: str, state: StateDep) -> Response:
    body = json.dumps({"schemaVersion": 1, **state.analysis.export(suite_id)}, indent=2)
    headers = {"Content-Disposition": f'attachment; filename="vision-lab-evaluation-{suite_id}.json"'}
    return Response(body, media_type="application/json", headers=headers)
