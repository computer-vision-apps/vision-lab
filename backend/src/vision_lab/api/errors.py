"""Uniform, sanitised error bodies: a stable code, small scalar parameters and a correlation ID."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from vision_lab.errors import HTTP_STATUS, ErrorCode, LabError

TOO_MANY_REQUESTS = 429
DEFAULT_RETRY_SECONDS = 30


def correlation_id_of(scope_or_request: Any) -> str:
    state = scope_or_request.get("state") if isinstance(scope_or_request, dict) else scope_or_request.scope.get("state")
    return str((state or {}).get("correlation_id", "unknown"))


def error_response(code: ErrorCode, params: dict[str, Any], correlation_id: str) -> JSONResponse:
    body = {"error": {"code": code.value, "params": params, "correlationId": correlation_id}}
    headers = {"Cache-Control": "no-store"}
    if code == ErrorCode.AUTHENTICATION_REQUIRED:
        headers["WWW-Authenticate"] = "Bearer"
    if HTTP_STATUS[code] == TOO_MANY_REQUESTS:  # every 429 says when to come back
        retry = params.get("retryAfter")
        headers["Retry-After"] = str(retry if isinstance(retry, int) and retry > 0 else DEFAULT_RETRY_SECONDS)
    return JSONResponse(body, status_code=HTTP_STATUS[code], headers=headers)


def install_error_handlers(app: FastAPI) -> None:
    # Handlers stay `async` without awaiting: Starlette awaits them directly instead of using a thread pool.
    @app.exception_handler(LabError)
    async def _lab_error(request: Request, exc: LabError) -> JSONResponse:  # ruff: ignore[unused-async]
        return error_response(exc.code, exc.params, correlation_id_of(request))

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError) -> JSONResponse:  # ruff: ignore[unused-async]
        first = exc.errors()[0] if exc.errors() else {}
        field = ".".join(str(part) for part in first.get("loc", ()) if part != "query")[:60]
        return error_response(ErrorCode.INVALID_REQUEST, {"field": field}, correlation_id_of(request))

    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, exc: StarletteHTTPException) -> JSONResponse:  # ruff: ignore[unused-async]
        code = ErrorCode.NOT_FOUND if exc.status_code in {404, 405} else ErrorCode.INVALID_REQUEST
        response = error_response(code, {}, correlation_id_of(request))
        response.status_code = exc.status_code if exc.status_code in {404, 405, 400} else response.status_code
        return response
