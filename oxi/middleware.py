# -*- coding: utf-8 -*-
"""Zero-dependency production ASGI 3.0 middlewares for Oxi.

Every middleware in this module works both standalone (wrapping any ASGI 3.0
app) and directly on an :class:`~oxi.oxiapp.OxiApp` via
:meth:`~oxi.oxiapp.OxiApp.add_middleware` or the convenience helpers
:func:`enable_cors`, :func:`enable_gzip`, :func:`enable_security_headers`, and
:func:`enable_rate_limit`:

* :class:`CORSMiddleware` — RFC/Fetch CORS preflight (``OPTIONS``) and response
  headers with origin allow-lists, credentials, exposed headers, and ``Vary``.
* :class:`GZipMiddleware` — automatic stdlib ``gzip`` compression for
  compressible responses above ``minimum_size`` while skipping SSE streams and
  pre-encoded payloads.
* :class:`SecurityHeadersMiddleware` — sensible security headers
  (``X-Content-Type-Options``, ``X-Frame-Options``, ``Referrer-Policy``,
  ``Permissions-Policy``, optional CSP, and HTTPS-only ``Strict-Transport-Security``).
* :class:`RateLimitMiddleware` — bounded-memory per-client fixed-window rate
  limiter emitting ``X-RateLimit-*`` headers and ``429 Too Many Requests`` +
  ``Retry-After``.
"""

from __future__ import annotations

import gzip
import math
import threading
import time
from typing import Any, Callable, Iterable, Sequence

_DEFAULT_COMPRESSIBLE_PREFIXES: tuple[str, ...] = (
    "text/",
    "application/json",
    "application/javascript",
    "application/xml",
    "application/xhtml+xml",
    "application/rss+xml",
    "image/svg+xml",
)


def _get_header(scope: dict[str, Any], name: bytes) -> str:
    target = name.lower()
    for rk, rv in scope.get("headers", []):
        k = bytes(rk).lower()
        if k == target:
            return bytes(rv).decode("latin-1")
    return ""


def _add_vary(headers: list[tuple[bytes, bytes]], token: str) -> list[tuple[bytes, bytes]]:
    token_low = token.lower()
    out: list[tuple[bytes, bytes]] = []
    found = False
    for k, v in headers:
        if k.lower() == b"vary":
            found = True
            existing = [p.strip() for p in v.decode("latin-1").split(",") if p.strip()]
            if not any(p.lower() == token_low for p in existing):
                existing.append(token)
            out.append((k, ", ".join(existing).encode("latin-1")))
        else:
            out.append((k, v))
    if not found:
        out.append((b"vary", token.encode("latin-1")))
    return out


class CORSMiddleware:
    """ASGI 3.0 Cross-Origin Resource Sharing (CORS) middleware."""

    def __init__(
        self,
        app: Callable[..., Any],
        *,
        allow_origins: Sequence[str] = ("*",),
        allow_methods: Sequence[str] = ("GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"),
        allow_headers: Sequence[str] = ("*",),
        allow_credentials: bool = False,
        expose_headers: Sequence[str] = (),
        max_age: int = 600,
    ) -> None:
        self.app = app
        self.allow_all_origins = "*" in allow_origins
        self.allow_origins = set(allow_origins)
        self.allow_methods = ", ".join(m.upper() for m in allow_methods)
        self.allow_all_headers = "*" in allow_headers
        self.allow_headers = ", ".join(allow_headers)
        self.allow_credentials = bool(allow_credentials)
        self.expose_headers = ", ".join(expose_headers)
        self.max_age = int(max_age)

    def _allowed_origin(self, origin: str) -> str | None:
        if not origin:
            return None
        if self.allow_all_origins:
            return origin if self.allow_credentials else "*"
        if origin in self.allow_origins:
            return origin
        return None

    async def __call__(self, scope: dict[str, Any], receive: Callable[..., Any], send: Callable[..., Any]) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        origin = _get_header(scope, b"origin")
        if not origin:
            await self.app(scope, receive, send)
            return

        method = str(scope.get("method", "GET")).upper()
        acrm = _get_header(scope, b"access-control-request-method")
        allowed = self._allowed_origin(origin)

        # Preflight request
        if method == "OPTIONS" and acrm:
            if not allowed:
                await send({
                    "type": "http.response.start",
                    "status": 403,
                    "headers": [(b"content-length", b"0"), (b"vary", b"Origin")],
                })
                await send({"type": "http.response.body", "body": b"", "more_body": False})
                return

            req_hdrs = _get_header(scope, b"access-control-request-headers")
            allow_hdrs = req_hdrs if (self.allow_all_headers and req_hdrs) else self.allow_headers
            hdrs: list[tuple[bytes, bytes]] = [
                (b"access-control-allow-origin", allowed.encode("latin-1")),
                (b"access-control-allow-methods", self.allow_methods.encode("latin-1")),
                (b"access-control-max-age", str(self.max_age).encode("ascii")),
                (b"vary", b"Origin"),
                (b"content-length", b"0"),
            ]
            if allow_hdrs:
                hdrs.append((b"access-control-allow-headers", allow_hdrs.encode("latin-1")))
            if self.allow_credentials:
                hdrs.append((b"access-control-allow-credentials", b"true"))

            await send({"type": "http.response.start", "status": 204, "headers": hdrs})
            await send({"type": "http.response.body", "body": b"", "more_body": False})
            return

        async def send_with_cors(event: dict[str, Any]) -> None:
            if event.get("type") == "http.response.start" and allowed:
                hdrs = [(bytes(k), bytes(v)) for k, v in event.get("headers", [])]
                hdrs.append((b"access-control-allow-origin", allowed.encode("latin-1")))
                if self.allow_credentials:
                    hdrs.append((b"access-control-allow-credentials", b"true"))
                if self.expose_headers:
                    hdrs.append((b"access-control-expose-headers", self.expose_headers.encode("latin-1")))
                if allowed != "*":
                    hdrs = _add_vary(hdrs, "Origin")
                event = {**event, "headers": hdrs}
            await send(event)

        await self.app(scope, receive, send_with_cors)


class GZipMiddleware:
    """ASGI 3.0 GZip compression middleware using Python's stdlib ``gzip``."""

    def __init__(
        self,
        app: Callable[..., Any],
        *,
        minimum_size: int = 500,
        compresslevel: int = 6,
        compressible_prefixes: Sequence[str] = _DEFAULT_COMPRESSIBLE_PREFIXES,
    ) -> None:
        self.app = app
        self.minimum_size = max(0, int(minimum_size))
        self.compresslevel = int(compresslevel)
        self.compressible_prefixes = tuple(p.lower() for p in compressible_prefixes)

    def _is_compressible(self, headers: list[tuple[bytes, bytes]]) -> bool:
        ctype = ""
        for k, v in headers:
            kl = k.lower()
            if kl == b"content-encoding":
                return False
            if kl == b"content-type":
                ctype = v.decode("latin-1").split(";", 1)[0].strip().lower()
        if not ctype or ctype == "text/event-stream":
            return False
        return any(ctype.startswith(pref) for pref in self.compressible_prefixes)

    async def __call__(self, scope: dict[str, Any], receive: Callable[..., Any], send: Callable[..., Any]) -> None:
        if scope.get("type") != "http" or "gzip" not in _get_header(scope, b"accept-encoding").lower():
            await self.app(scope, receive, send)
            return

        if str(scope.get("method", "GET")).upper() == "HEAD":
            await self.app(scope, receive, send)
            return

        start_event: dict[str, Any] | None = None
        passthrough = False
        body_chunks: list[bytes] = []

        async def send_wrapper(event: dict[str, Any]) -> None:
            nonlocal start_event, passthrough
            etype = event.get("type")
            if etype == "http.response.start":
                status = int(event.get("status", 200))
                hdrs = [(bytes(k), bytes(v)) for k, v in event.get("headers", [])]
                if status < 200 or status in (204, 304) or not self._is_compressible(hdrs):
                    passthrough = True
                    await send(event)
                else:
                    start_event = {**event, "headers": hdrs}
                return

            if etype == "http.response.body":
                if passthrough or start_event is None:
                    await send(event)
                    return
                chunk = event.get("body", b"") or b""
                if chunk:
                    body_chunks.append(chunk)
                if event.get("more_body", False):
                    return

                full_body = b"".join(body_chunks)
                hdrs = list(start_event["headers"])
                if len(full_body) >= self.minimum_size:
                    compressed = gzip.compress(full_body, compresslevel=self.compresslevel)
                    if len(compressed) < len(full_body):
                        hdrs = [(k, v) for k, v in hdrs if k.lower() != b"content-length"]
                        hdrs.append((b"content-encoding", b"gzip"))
                        hdrs.append((b"content-length", str(len(compressed)).encode("ascii")))
                        hdrs = _add_vary(hdrs, "Accept-Encoding")
                        await send({**start_event, "headers": hdrs})
                        await send({"type": "http.response.body", "body": compressed, "more_body": False})
                        return

                await send(start_event)
                await send({"type": "http.response.body", "body": full_body, "more_body": False})
                return

            await send(event)

        await self.app(scope, receive, send_wrapper)


class SecurityHeadersMiddleware:
    """ASGI 3.0 middleware adding standard HTTP security headers."""

    def __init__(
        self,
        app: Callable[..., Any],
        *,
        x_content_type_options: str | None = "nosniff",
        x_frame_options: str | None = "SAMEORIGIN",
        referrer_policy: str | None = "strict-origin-when-cross-origin",
        permissions_policy: str | None = "geolocation=(), microphone=(), camera=()",
        content_security_policy: str | None = None,
        hsts_max_age: int = 31536000,
        hsts_include_subdomains: bool = True,
    ) -> None:
        self.app = app
        self._static_headers: list[tuple[bytes, bytes]] = []
        if x_content_type_options:
            self._static_headers.append((b"x-content-type-options", x_content_type_options.encode("latin-1")))
        if x_frame_options:
            self._static_headers.append((b"x-frame-options", x_frame_options.encode("latin-1")))
        if referrer_policy:
            self._static_headers.append((b"referrer-policy", referrer_policy.encode("latin-1")))
        if permissions_policy:
            self._static_headers.append((b"permissions-policy", permissions_policy.encode("latin-1")))
        if content_security_policy:
            self._static_headers.append((b"content-security-policy", content_security_policy.encode("latin-1")))
        self.hsts_value: bytes | None = None
        if hsts_max_age and hsts_max_age > 0:
            val = f"max-age={int(hsts_max_age)}"
            if hsts_include_subdomains:
                val += "; includeSubDomains"
            self.hsts_value = val.encode("latin-1")

    async def __call__(self, scope: dict[str, Any], receive: Callable[..., Any], send: Callable[..., Any]) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        is_https = (
            str(scope.get("scheme", "http")).lower() == "https"
            or _get_header(scope, b"x-forwarded-proto").lower() == "https"
        )

        async def send_with_sec(event: dict[str, Any]) -> None:
            if event.get("type") == "http.response.start":
                hdrs = [(bytes(k), bytes(v)) for k, v in event.get("headers", [])]
                existing = {k.lower() for k, _ in hdrs}
                for hk, hv in self._static_headers:
                    if hk not in existing:
                        hdrs.append((hk, hv))
                if is_https and self.hsts_value and b"strict-transport-security" not in existing:
                    hdrs.append((b"strict-transport-security", self.hsts_value))
                event = {**event, "headers": hdrs}
            await send(event)

        await self.app(scope, receive, send_with_sec)


class RateLimitMiddleware:
    """ASGI 3.0 per-client fixed-window rate limiter with bounded memory."""

    def __init__(
        self,
        app: Callable[..., Any],
        *,
        requests_per_window: int = 60,
        window_seconds: float = 60.0,
        trust_proxy_headers: bool = False,
        key_func: Callable[[dict[str, Any]], str] | None = None,
        exclude_paths: Iterable[str] = ("/metrics",),
        max_keys: int = 10000,
    ) -> None:
        if requests_per_window < 1:
            raise ValueError("requests_per_window must be >= 1")
        if window_seconds <= 0:
            raise ValueError("window_seconds must be > 0")
        self.app = app
        self.limit = int(requests_per_window)
        self.window = float(window_seconds)
        self.trust_proxy_headers = bool(trust_proxy_headers)
        self.key_func = key_func
        self.exclude_paths = set(exclude_paths)
        self.max_keys = max(100, int(max_keys))
        self._lock = threading.Lock()
        # key -> (window_start_monotonic, count)
        self._buckets: dict[str, tuple[float, int]] = {}

    def _client_key(self, scope: dict[str, Any]) -> str:
        if self.key_func is not None:
            return str(self.key_func(scope))
        if self.trust_proxy_headers:
            xff = _get_header(scope, b"x-forwarded-for")
            if xff:
                return xff.split(",", 1)[0].strip()
        client = scope.get("client")
        if isinstance(client, (tuple, list)) and client:
            return str(client[0])
        return "unknown"

    def _check(self, key: str) -> tuple[bool, int, int]:
        now = time.monotonic()
        with self._lock:
            if len(self._buckets) >= self.max_keys:
                # Evict expired buckets to keep memory bounded
                expired = [k for k, (start, _) in self._buckets.items() if now - start >= self.window]
                for ek in expired:
                    self._buckets.pop(ek, None)
                if len(self._buckets) >= self.max_keys:
                    self._buckets.clear()

            start, count = self._buckets.get(key, (now, 0))
            if now - start >= self.window:
                start, count = now, 0
            count += 1
            self._buckets[key] = (start, count)
            reset_in = max(1, int(math.ceil(self.window - (now - start))))
            remaining = max(0, self.limit - count)
            return (count <= self.limit), remaining, reset_in

    async def __call__(self, scope: dict[str, Any], receive: Callable[..., Any], send: Callable[..., Any]) -> None:
        if scope.get("type") != "http" or str(scope.get("path", "/")) in self.exclude_paths:
            await self.app(scope, receive, send)
            return

        allowed, remaining, reset_in = self._check(self._client_key(scope))
        rl_headers = [
            (b"x-ratelimit-limit", str(self.limit).encode("ascii")),
            (b"x-ratelimit-remaining", str(remaining).encode("ascii")),
            (b"x-ratelimit-reset", str(reset_in).encode("ascii")),
        ]

        if not allowed:
            body = b"429 Too Many Requests\n"
            hdrs = [
                (b"content-type", b"text/plain; charset=utf-8"),
                (b"content-length", str(len(body)).encode("ascii")),
                (b"retry-after", str(reset_in).encode("ascii")),
                *rl_headers,
            ]
            await send({"type": "http.response.start", "status": 429, "headers": hdrs})
            await send({"type": "http.response.body", "body": body, "more_body": False})
            return

        async def send_with_rl(event: dict[str, Any]) -> None:
            if event.get("type") == "http.response.start":
                hdrs = [(bytes(k), bytes(v)) for k, v in event.get("headers", [])]
                hdrs.extend(rl_headers)
                event = {**event, "headers": hdrs}
            await send(event)

        await self.app(scope, receive, send_with_rl)


def enable_cors(app: Any, **kwargs: Any) -> Any:
    """Attach :class:`CORSMiddleware` to an :class:`~oxi.oxiapp.OxiApp`."""
    app.add_middleware(lambda next_app: CORSMiddleware(next_app, **kwargs))
    return app


def enable_gzip(app: Any, **kwargs: Any) -> Any:
    """Attach :class:`GZipMiddleware` to an :class:`~oxi.oxiapp.OxiApp`."""
    app.add_middleware(lambda next_app: GZipMiddleware(next_app, **kwargs))
    return app


def enable_security_headers(app: Any, **kwargs: Any) -> Any:
    """Attach :class:`SecurityHeadersMiddleware` to an :class:`~oxi.oxiapp.OxiApp`."""
    app.add_middleware(lambda next_app: SecurityHeadersMiddleware(next_app, **kwargs))
    return app


def enable_rate_limit(app: Any, **kwargs: Any) -> Any:
    """Attach :class:`RateLimitMiddleware` to an :class:`~oxi.oxiapp.OxiApp`."""
    app.add_middleware(lambda next_app: RateLimitMiddleware(next_app, **kwargs))
    return app
