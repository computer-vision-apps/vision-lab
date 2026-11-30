"""Pure-ASGI middleware (no BaseHTTPMiddleware, so request bodies stream and are never buffered)."""

from __future__ import annotations

import logging
import re
import time
import uuid
from ipaddress import IPv4Network, IPv6Network, ip_address
from urllib.parse import urlsplit

from starlette.datastructures import Headers, MutableHeaders
from starlette.routing import Route
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from vision_lab.api.errors import correlation_id_of, error_response
from vision_lab.errors import ErrorCode, LabError
from vision_lab.service.metrics import Metrics

LOG = logging.getLogger("vision_lab.http")
CLIENT_HEADER = "x-vision-lab-client"
CLIENT_HEADER_VALUE = "web"
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
_REQUEST_ID = re.compile(r"[A-Za-z0-9-]{8,64}")

CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data: blob:; connect-src 'self'; "
    "font-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
)
SECURITY_HEADERS = {
    "Content-Security-Policy": CSP,
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=()",
}


def is_loopback_hostname(hostname: str | None) -> bool:
    if not hostname:
        return False
    if hostname == "localhost":
        return True
    try:
        return ip_address(hostname).is_loopback
    except ValueError:
        return False


class SecurityHeadersMiddleware:
    """Adds browser hardening headers to every response, including error responses."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                for name, value in SECURITY_HEADERS.items():
                    headers.setdefault(name, value)
                if scope["path"].startswith(("/api/", "/health/")):
                    headers.setdefault("Cache-Control", "no-store")
                elif scope["path"].endswith(".model.json"):
                    headers["Cache-Control"] = "no-cache"  # always revalidate the content file (ETag supplies 304s)
            await send(message)

        await self.app(scope, receive, send_with_headers)


class RequestContextMiddleware:
    """Correlation ID, one access-log line per request, and a sanitised 500 for unexpected failures."""

    def __init__(self, app: ASGIApp, metrics: Metrics | None = None) -> None:
        self.app = app
        self.metrics = metrics

    @staticmethod
    def _route_label(scope: Scope) -> str:
        """The matched route's template (never the concrete path, which holds identifiers), for metrics."""
        route = scope.get("route")
        if isinstance(route, Route):
            return route.path
        return "unmatched" if route is None else "static"

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        inbound = Headers(scope=scope).get("x-request-id", "")
        correlation_id = inbound if _REQUEST_ID.fullmatch(inbound) else uuid.uuid4().hex
        scope.setdefault("state", {})["correlation_id"] = correlation_id
        status = 500
        started = time.perf_counter()

        async def send_with_id(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                MutableHeaders(scope=message)["X-Request-ID"] = correlation_id
            await send(message)

        try:
            await self.app(scope, receive, send_with_id)
        except Exception:
            LOG.exception("unhandled error", extra={"correlation_id": correlation_id})
            response = error_response(ErrorCode.INTERNAL, {}, correlation_id)
            await response(scope, receive, send_with_id)
        finally:
            elapsed = (time.perf_counter() - started) * 1000.0
            if self.metrics is not None:
                self.metrics.observe_request(scope["method"], self._route_label(scope), status, elapsed / 1000.0)
            LOG.info(
                "%s %s -> %s in %.1f ms [%s]", scope["method"], scope["path"], status, elapsed, correlation_id,
                extra={"correlation_id": correlation_id, "method": scope["method"], "path": scope["path"],
                       "status": status, "duration_ms": round(elapsed, 1)},
            )  # fmt: skip  (path only: no query string, headers, cookies or bodies are ever logged)


def _in_networks(address: str, networks: tuple[IPv4Network | IPv6Network, ...]) -> bool:
    try:
        parsed = ip_address(address)
    except ValueError:
        return False
    return any(parsed in network for network in networks)


def client_address(peer: str, forwarded_for: list[str], trusted: tuple[IPv4Network | IPv6Network, ...]) -> str:
    """The client's address: the TCP peer, unless the peer is a trusted proxy.

    Behind trusted proxies, X-Forwarded-For is read from the right (the end the nearest proxy appended) and the first
    address that is not a trusted proxy is the client. Anything to its left was written by the client and is ignored,
    so a client cannot choose its own rate-limit key by sending the header.
    """
    if not trusted or not _in_networks(peer, trusted):
        return peer
    hops = [hop.strip() for value in forwarded_for for hop in value.split(",") if hop.strip()]
    client = peer
    for hop in reversed(hops):
        try:
            ip_address(hop)
        except ValueError:
            break  # a malformed entry ends the trusted chain; keep the last address that was valid
        client = hop
        if not _in_networks(hop, trusted):
            break
    return client


class ClientAddressMiddleware:
    """Demo mode: record the client address (and the original scheme) once, for admission control and cookies."""

    def __init__(self, app: ASGIApp, trusted: tuple[IPv4Network | IPv6Network, ...]) -> None:
        self.app = app
        self.trusted = trusted

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            peer = scope["client"][0] if scope.get("client") else "unknown"
            headers = Headers(scope=scope)
            scope.setdefault("state", {})["client_ip"] = client_address(
                peer, headers.getlist("x-forwarded-for"), self.trusted
            )
            proto = headers.get("x-forwarded-proto", "")
            if proto in {"http", "https"} and _in_networks(peer, self.trusted):
                scope["scheme"] = proto  # the proxy terminated TLS: cookies must still be marked Secure
        await self.app(scope, receive, send)


class LoopbackGuardMiddleware:
    """DNS-rebinding and CSRF defence for a server that only ever talks to its own page.

    * Host must be a loopback name (a rebinding attack arrives with the attacker's hostname); in demo mode it must be
      one of the configured public host names instead.
    * Browsers mark cross-site requests with Sec-Fetch-Site; those are refused for every method.
    * An Origin naming another page is refused for every method too: browsers without Fetch Metadata
      still send it on cross-origin requests. The app's own requests omit it or name this host.
    * Unsafe methods also need a custom header, which a cross-origin page cannot add without a CORS
      preflight that this server never approves.
    """

    def __init__(self, app: ASGIApp, allowed_hosts: tuple[str, ...] | None = None) -> None:
        self.app = app
        self.allowed_hosts = allowed_hosts

    def _host_allowed(self, host: str, path: str) -> bool:
        name = urlsplit("//" + host).hostname
        if self.allowed_hosts is None or (path.startswith("/health/") and is_loopback_hostname(name)):
            return is_loopback_hostname(name)  # the container's own health check calls 127.0.0.1 in demo mode too
        lowered = host.lower()
        return any(lowered == entry or (":" not in entry and name == entry) for entry in self.allowed_hosts)

    def _verdict(self, scope: Scope) -> ErrorCode | None:
        headers = Headers(scope=scope)
        host = headers.get("host", "")
        if not self._host_allowed(host, scope["path"]):
            return ErrorCode.FORBIDDEN_ORIGIN
        if headers.get("sec-fetch-site") == "cross-site":
            return ErrorCode.FORBIDDEN_ORIGIN
        origin = headers.get("origin")
        if origin is not None and urlsplit(origin).netloc != host:
            return ErrorCode.FORBIDDEN_ORIGIN
        if scope["method"] in SAFE_METHODS:
            return None
        if headers.get(CLIENT_HEADER) != CLIENT_HEADER_VALUE:
            return ErrorCode.MISSING_CLIENT_HEADER
        return None

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            verdict = self._verdict(scope)
            if verdict is not None:
                await error_response(verdict, {}, correlation_id_of(scope))(scope, receive, send)
                return
        await self.app(scope, receive, send)


class BodyLimitMiddleware:
    """Counts request-body bytes as they stream in and stops at the limit.

    Content-Length is only a hint (clients can lie or omit it), so it is used for a fast early
    refusal while the byte count on the stream is what actually enforces the bound.
    """

    def __init__(self, app: ASGIApp, max_bytes: int) -> None:
        self.app = app
        self.max_bytes = max_bytes

    def _too_large(self, scope: Scope) -> LabError:
        return LabError(ErrorCode.PAYLOAD_TOO_LARGE, limit=self.max_bytes)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        declared = Headers(scope=scope).get("content-length")
        if declared is not None and (not declared.isdigit() or int(declared) > self.max_bytes):
            response = error_response(ErrorCode.PAYLOAD_TOO_LARGE, {"limit": self.max_bytes}, correlation_id_of(scope))
            await response(scope, receive, send)
            return
        received = 0

        async def limited_receive() -> Message:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_bytes:
                    raise self._too_large(scope)
            return message

        await self.app(scope, limited_receive, send)
