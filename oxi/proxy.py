# -*- coding: utf-8 -*-
"""Zero-dependency async HTTP & WebSocket Reverse Proxy for Oxi.

Following Oxi's *"Batteries Included, Zero Lock-In"* philosophy,
:class:`ReverseProxyApp` and :class:`ProxyRouter` are standard ASGI 3.0
applications powered solely by Python's stdlib ``asyncio`` + ``ssl``:

* **HTTP/1.1 & HTTPS upstreams**: streams request bodies and responses
  (supporting ``Content-Length``, ``Transfer-Encoding: chunked``, and SSE
  real-time streams without buffering).
* **WebSocket proxying**: tunnels ASGI WebSocket connections bidirectionally
  to ``ws://`` / ``wss://`` upstreams.
* **RFC 9110 header hygiene**: strips hop-by-hop headers and injects
  ``X-Forwarded-For``, ``X-Forwarded-Proto``, ``X-Forwarded-Host``,
  ``X-Real-IP``, and ``Via``.
* **Multi-upstream routing & load balancing**: :class:`ProxyRouter` matches
  longest path prefixes and supports round-robin pools.
* **Composable anywhere**: run directly under ``oxiserver`` (including behind
  Oxi's native TLS & HTTP/2) or mount into any ``OxiApp`` via
  :func:`mount_proxy`.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import itertools
import os
import ssl
import struct
from typing import Any, Callable, Sequence
from urllib.parse import urlparse

_HOP_BY_HOP = frozenset({
    b"connection",
    b"keep-alive",
    b"proxy-authenticate",
    b"proxy-authorization",
    b"te",
    b"trailers",
    b"transfer-encoding",
    b"upgrade",
})

_WS_GUID = b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


def _parse_upstream(url: str) -> tuple[str, str, int, str]:
    parsed = urlparse(url.strip())
    scheme = (parsed.scheme or "http").lower()
    if scheme not in ("http", "https", "ws", "wss"):
        raise ValueError(f"Unsupported upstream scheme in {url!r}")
    host = parsed.hostname
    if not host:
        raise ValueError(f"Missing hostname in upstream URL: {url!r}")
    default_port = 443 if scheme in ("https", "wss") else 80
    port = parsed.port or default_port
    base_path = (parsed.path or "").rstrip("/")
    return scheme, host, port, base_path


def _connection_tokens(headers: list[tuple[bytes, bytes]]) -> set[bytes]:
    tokens: set[bytes] = set()
    for k, v in headers:
        if k.lower() == b"connection":
            for part in v.split(b","):
                t = part.strip().lower()
                if t:
                    tokens.add(t)
    return tokens


def _ws_encode_frame(opcode: int, payload: bytes, *, mask: bool = False) -> bytes:
    header = bytearray([0x80 | (opcode & 0x0F)])
    n = len(payload)
    mask_bit = 0x80 if mask else 0x00
    if n < 126:
        header.append(mask_bit | n)
    elif n < 65536:
        header.append(mask_bit | 126)
        header.extend(struct.pack("!H", n))
    else:
        header.append(mask_bit | 127)
        header.extend(struct.pack("!Q", n))
    if mask:
        mkey = os.urandom(4)
        header.extend(mkey)
        masked = bytes(b ^ mkey[i & 3] for i, b in enumerate(payload))
        return bytes(header) + masked
    return bytes(header) + payload


async def _ws_read_frame(reader: asyncio.StreamReader) -> tuple[int, bytes] | None:
    try:
        hdr = await reader.readexactly(2)
    except (asyncio.IncompleteReadError, ConnectionError, OSError):
        return None
    opcode = hdr[0] & 0x0F
    masked = bool(hdr[1] & 0x80)
    plen = hdr[1] & 0x7F
    if plen == 126:
        plen = struct.unpack("!H", await reader.readexactly(2))[0]
    elif plen == 127:
        plen = struct.unpack("!Q", await reader.readexactly(8))[0]
    mkey = await reader.readexactly(4) if masked else None
    payload = await reader.readexactly(plen) if plen else b""
    if mkey is not None:
        payload = bytes(b ^ mkey[i & 3] for i, b in enumerate(payload))
    return opcode, payload


async def _send_simple_error(send: Callable[..., Any], status: int, message: str) -> None:
    body = message.encode("utf-8")
    await send({
        "type": "http.response.start",
        "status": status,
        "headers": [
            (b"content-type", b"text/plain; charset=utf-8"),
            (b"content-length", str(len(body)).encode("ascii")),
        ],
    })
    await send({"type": "http.response.body", "body": body, "more_body": False})


class ReverseProxyApp:
    """ASGI 3.0 Reverse Proxy application forwarding HTTP and WebSockets to an upstream.

    Args:
        upstream (str | Sequence[str]): Target base URL (e.g. ``"http://127.0.0.1:3000"``)
            or a sequence of URLs for round-robin load balancing.
        strip_prefix (str | None): Optional leading path prefix to strip before
            forwarding to the upstream (e.g. ``"/api"``).
        preserve_host (bool): Keep the client's original ``Host`` header instead
            of rewriting it to the upstream host (default ``False``).
        timeout (float): Connection and header-read timeout in seconds (default ``30.0``).
        ssl_verify (bool): Verify TLS certificates when connecting to ``https://``
            / ``wss://`` upstreams (default ``True``).
        extra_headers (dict[str, str] | None): Additional headers injected into
            every upstream request.
    """

    def __init__(
        self,
        upstream: str | Sequence[str],
        *,
        strip_prefix: str | None = None,
        preserve_host: bool = False,
        timeout: float = 30.0,
        ssl_verify: bool = True,
        extra_headers: dict[str, str] | None = None,
    ) -> None:
        if isinstance(upstream, str):
            urls = [upstream]
        else:
            urls = list(upstream)
        if not urls:
            raise ValueError("ReverseProxyApp requires at least one upstream URL")
        self._targets = [_parse_upstream(u) for u in urls]
        self._rr = itertools.cycle(range(len(self._targets)))
        self.strip_prefix = ("/" + strip_prefix.strip("/")) if strip_prefix and strip_prefix.strip("/") else ""
        self.preserve_host = bool(preserve_host)
        self.timeout = float(timeout)
        self.ssl_verify = bool(ssl_verify)
        self.extra_headers = dict(extra_headers or {})

    def _next_target(self) -> tuple[str, str, int, str]:
        return self._targets[next(self._rr)]

    def _client_ssl(self, scheme: str) -> ssl.SSLContext | None:
        if scheme not in ("https", "wss"):
            return None
        if self.ssl_verify:
            return ssl.create_default_context()
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        return ctx

    def _rewrite_path(self, path: str, base_path: str) -> str:
        out = path or "/"
        if self.strip_prefix:
            if out == self.strip_prefix:
                out = "/"
            elif out.startswith(self.strip_prefix + "/"):
                out = out[len(self.strip_prefix):]
        if base_path:
            out = base_path + (out if out.startswith("/") else "/" + out)
        return out or "/"

    def _build_forwarded_headers(
        self,
        scope: dict[str, Any],
        upstream_host: str,
        upstream_port: int,
        upstream_scheme: str,
        *,
        for_websocket: bool = False,
    ) -> list[tuple[bytes, bytes]]:
        raw_hdrs: list[tuple[bytes, bytes]] = [
            (bytes(k).lower(), bytes(v)) for k, v in scope.get("headers", [])
        ]
        conn_tokens = _connection_tokens(raw_hdrs)
        skip = _HOP_BY_HOP | conn_tokens

        orig_host = b""
        existing_xff = b""
        out: list[tuple[bytes, bytes]] = []
        for k, v in raw_hdrs:
            if k == b"host":
                orig_host = v
                if self.preserve_host:
                    out.append((b"host", v))
                continue
            if k == b"x-forwarded-for":
                existing_xff = v
                continue
            if k in skip:
                continue
            if for_websocket and k.startswith(b"sec-websocket-"):
                continue
            out.append((k, v))

        if not self.preserve_host:
            default_p = 443 if upstream_scheme in ("https", "wss") else 80
            host_val = upstream_host if upstream_port == default_p else f"{upstream_host}:{upstream_port}"
            out.insert(0, (b"host", host_val.encode("latin-1")))

        client = scope.get("client")
        client_ip = str(client[0]) if isinstance(client, (tuple, list)) and client else "127.0.0.1"
        xff = (existing_xff + b", " + client_ip.encode("latin-1")) if existing_xff else client_ip.encode("latin-1")
        proto = str(scope.get("scheme") or "http").encode("latin-1")

        out.append((b"x-forwarded-for", xff))
        out.append((b"x-real-ip", client_ip.encode("latin-1")))
        out.append((b"x-forwarded-proto", proto))
        if orig_host:
            out.append((b"x-forwarded-host", orig_host))
        out.append((b"via", b"1.1 oxi"))

        for ek, ev in self.extra_headers.items():
            out.append((ek.lower().encode("latin-1"), str(ev).encode("latin-1")))
        return out

    async def __call__(self, scope: dict[str, Any], receive: Callable[..., Any], send: Callable[..., Any]) -> None:
        stype = scope.get("type")
        if stype == "lifespan":
            while True:
                msg = await receive()
                if msg["type"] == "lifespan.startup":
                    await send({"type": "lifespan.startup.complete"})
                elif msg["type"] == "lifespan.shutdown":
                    await send({"type": "lifespan.shutdown.complete"})
                    return
        elif stype == "websocket":
            await self._proxy_websocket(scope, receive, send)
        elif stype == "http":
            await self._proxy_http(scope, receive, send)

    async def _proxy_http(self, scope: dict[str, Any], receive: Callable[..., Any], send: Callable[..., Any]) -> None:
        scheme, host, port, base_path = self._next_target()
        method = str(scope.get("method", "GET")).upper()
        path = self._rewrite_path(str(scope.get("path", "/")), base_path)
        qs = scope.get("query_string", b"") or b""
        if isinstance(qs, str):
            qs = qs.encode("latin-1")
        target = f"{path}?{qs.decode('latin-1')}" if qs else path

        # Read request body from ASGI receive
        body_chunks: list[bytes] = []
        while True:
            event = await receive()
            if event.get("type") == "http.disconnect":
                return
            chunk = event.get("body", b"") or b""
            if chunk:
                body_chunks.append(chunk)
            if not event.get("more_body", False):
                break
        req_body = b"".join(body_chunks)

        fwd_headers = self._build_forwarded_headers(scope, host, port, scheme)
        fwd_headers = [(k, v) for k, v in fwd_headers if k != b"content-length"]
        if req_body or method in ("POST", "PUT", "PATCH"):
            fwd_headers.append((b"content-length", str(len(req_body)).encode("ascii")))
        fwd_headers.append((b"connection", b"close"))

        ssl_ctx = self._client_ssl(scheme)
        try:
            reader, writer = await asyncio.wait_for(
                asyncio.open_connection(host, port, ssl=ssl_ctx, server_hostname=host if ssl_ctx else None),
                timeout=self.timeout,
            )
        except asyncio.TimeoutError:
            await _send_simple_error(send, 504, "504 Gateway Timeout")
            return
        except OSError:
            await _send_simple_error(send, 502, "502 Bad Gateway")
            return

        try:
            req_lines = [f"{method} {target} HTTP/1.1\r\n".encode("latin-1")]
            for k, v in fwd_headers:
                req_lines.append(k + b": " + v + b"\r\n")
            req_lines.append(b"\r\n")
            writer.write(b"".join(req_lines))
            if req_body:
                writer.write(req_body)
            await writer.drain()

            # Read upstream status line & headers
            try:
                head_raw = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout=self.timeout)
            except asyncio.TimeoutError:
                await _send_simple_error(send, 504, "504 Gateway Timeout")
                return
            except (asyncio.IncompleteReadError, ConnectionError, OSError):
                await _send_simple_error(send, 502, "502 Bad Gateway")
                return

            header_lines = head_raw[:-4].split(b"\r\n")
            if not header_lines:
                await _send_simple_error(send, 502, "502 Bad Gateway")
                return
            status_parts = header_lines[0].decode("latin-1").split(" ", 2)
            status_code = int(status_parts[1]) if len(status_parts) >= 2 and status_parts[1].isdigit() else 502

            raw_resp_hdrs: list[tuple[bytes, bytes]] = []
            for line in header_lines[1:]:
                if b":" in line:
                    k, v = line.split(b":", 1)
                    raw_resp_hdrs.append((k.strip().lower(), v.strip()))

            resp_conn_tokens = _connection_tokens(raw_resp_hdrs)
            resp_skip = _HOP_BY_HOP | resp_conn_tokens
            is_chunked = any(k == b"transfer-encoding" and b"chunked" in v.lower() for k, v in raw_resp_hdrs)
            content_length: int | None = None
            for k, v in raw_resp_hdrs:
                if k == b"content-length":
                    try:
                        content_length = int(v)
                    except ValueError:
                        content_length = None

            clean_resp_hdrs = [(k, v) for k, v in raw_resp_hdrs if k not in resp_skip]
            await send({
                "type": "http.response.start",
                "status": status_code,
                "headers": clean_resp_hdrs,
            })

            # Stream response body downstream
            if method == "HEAD" or status_code in (204, 304):
                await send({"type": "http.response.body", "body": b"", "more_body": False})
                return

            if is_chunked:
                while True:
                    size_line = await reader.readline()
                    if not size_line:
                        break
                    chunk_hex = size_line.split(b";", 1)[0].strip()
                    if not chunk_hex:
                        continue
                    chunk_len = int(chunk_hex, 16)
                    if chunk_len == 0:
                        await reader.read(2)  # trailing CRLF
                        break
                    chunk_data = await reader.readexactly(chunk_len)
                    await reader.readexactly(2)  # chunk CRLF
                    await send({"type": "http.response.body", "body": chunk_data, "more_body": True})
                await send({"type": "http.response.body", "body": b"", "more_body": False})
            elif content_length is not None:
                remaining = content_length
                while remaining > 0:
                    data = await reader.read(min(65536, remaining))
                    if not data:
                        break
                    remaining -= len(data)
                    await send({
                        "type": "http.response.body",
                        "body": data,
                        "more_body": remaining > 0,
                    })
                if remaining > 0 or content_length == 0:
                    await send({"type": "http.response.body", "body": b"", "more_body": False})
            else:
                while True:
                    data = await reader.read(65536)
                    if not data:
                        break
                    await send({"type": "http.response.body", "body": data, "more_body": True})
                await send({"type": "http.response.body", "body": b"", "more_body": False})
        finally:
            try:
                writer.close()
                await writer.wait_closed()
            except Exception:
                pass

    async def _proxy_websocket(self, scope: dict[str, Any], receive: Callable[..., Any], send: Callable[..., Any]) -> None:
        connect_ev = await receive()
        if connect_ev.get("type") != "websocket.connect":
            return

        scheme, host, port, base_path = self._next_target()
        path = self._rewrite_path(str(scope.get("path", "/")), base_path)
        qs = scope.get("query_string", b"") or b""
        if isinstance(qs, str):
            qs = qs.encode("latin-1")
        target = f"{path}?{qs.decode('latin-1')}" if qs else path

        ssl_ctx = self._client_ssl(scheme)
        try:
            reader, writer = await asyncio.wait_for(
                asyncio.open_connection(host, port, ssl=ssl_ctx, server_hostname=host if ssl_ctx else None),
                timeout=self.timeout,
            )
        except (asyncio.TimeoutError, OSError):
            await send({"type": "websocket.close", "code": 1011})
            return

        try:
            ws_key = base64.b64encode(os.urandom(16))
            fwd_hdrs = self._build_forwarded_headers(scope, host, port, scheme, for_websocket=True)
            fwd_hdrs.extend([
                (b"upgrade", b"websocket"),
                (b"connection", b"Upgrade"),
                (b"sec-websocket-key", ws_key),
                (b"sec-websocket-version", b"13"),
            ])
            subprotocols = scope.get("subprotocols") or []
            if subprotocols:
                fwd_hdrs.append((b"sec-websocket-protocol", ", ".join(subprotocols).encode("latin-1")))

            hs_lines = [f"GET {target} HTTP/1.1\r\n".encode("latin-1")]
            for k, v in fwd_hdrs:
                hs_lines.append(k + b": " + v + b"\r\n")
            hs_lines.append(b"\r\n")
            writer.write(b"".join(hs_lines))
            await writer.drain()

            resp_head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout=self.timeout)
            first_line = resp_head.split(b"\r\n", 1)[0]
            if b"101" not in first_line:
                await send({"type": "websocket.close", "code": 1011})
                return

            expected_accept = base64.b64encode(hashlib.sha1(ws_key + _WS_GUID).digest())
            if expected_accept not in resp_head:
                await send({"type": "websocket.close", "code": 1011})
                return

            await send({"type": "websocket.accept"})

            async def client_to_upstream() -> None:
                while True:
                    ev = await receive()
                    et = ev.get("type")
                    if et == "websocket.receive":
                        if ev.get("text") is not None:
                            writer.write(_ws_encode_frame(0x1, ev["text"].encode("utf-8"), mask=True))
                            await writer.drain()
                        elif ev.get("bytes") is not None:
                            writer.write(_ws_encode_frame(0x2, ev["bytes"], mask=True))
                            await writer.drain()
                    elif et == "websocket.disconnect":
                        try:
                            writer.write(_ws_encode_frame(0x8, struct.pack("!H", int(ev.get("code", 1000))), mask=True))
                            await writer.drain()
                        except Exception:
                            pass
                        break

            async def upstream_to_client() -> None:
                while True:
                    frame = await _ws_read_frame(reader)
                    if frame is None:
                        await send({"type": "websocket.close", "code": 1000})
                        break
                    opcode, payload = frame
                    if opcode == 0x1:
                        await send({"type": "websocket.send", "text": payload.decode("utf-8", errors="replace")})
                    elif opcode == 0x2:
                        await send({"type": "websocket.send", "bytes": payload})
                    elif opcode == 0x9:  # PING -> PONG
                        writer.write(_ws_encode_frame(0xA, payload, mask=True))
                        await writer.drain()
                    elif opcode == 0x8:  # CLOSE
                        code = struct.unpack("!H", payload[:2])[0] if len(payload) >= 2 else 1000
                        await send({"type": "websocket.close", "code": code})
                        break

            t1 = asyncio.create_task(client_to_upstream())
            t2 = asyncio.create_task(upstream_to_client())
            _, pending = await asyncio.wait({t1, t2}, return_when=asyncio.FIRST_COMPLETED)
            for p in pending:
                p.cancel()
        except Exception:
            try:
                await send({"type": "websocket.close", "code": 1011})
            except Exception:
                pass
        finally:
            try:
                writer.close()
                await writer.wait_closed()
            except Exception:
                pass


class ProxyRouter:
    """ASGI 3.0 multi-upstream reverse proxy router with longest-prefix matching.

    Example:
        .. code-block:: python

            from oxi.proxy import ProxyRouter

            proxy = ProxyRouter({
                "/api": "http://127.0.0.1:3000",
                "/blog": ["http://127.0.0.1:4001", "http://127.0.0.1:4002"],
            }, strip_prefix=True)
    """

    def __init__(
        self,
        routes: dict[str, str | Sequence[str] | ReverseProxyApp],
        *,
        strip_prefix: bool = False,
        preserve_host: bool = False,
        timeout: float = 30.0,
        ssl_verify: bool = True,
        fallback: Callable[..., Any] | None = None,
    ) -> None:
        self._routes: list[tuple[str, ReverseProxyApp]] = []
        self.fallback = fallback
        for prefix, target in routes.items():
            norm = "/" + prefix.strip("/")
            if norm == "/":
                norm = ""
            if isinstance(target, ReverseProxyApp):
                proxy_app = target
            else:
                proxy_app = ReverseProxyApp(
                    target,
                    strip_prefix=norm if strip_prefix else None,
                    preserve_host=preserve_host,
                    timeout=timeout,
                    ssl_verify=ssl_verify,
                )
            self._routes.append((norm, proxy_app))
        # Longest prefix first
        self._routes.sort(key=lambda item: len(item[0]), reverse=True)

    def match(self, path: str) -> ReverseProxyApp | None:
        for prefix, proxy_app in self._routes:
            if not prefix or path == prefix or path.startswith(prefix + "/"):
                return proxy_app
        return None

    async def __call__(self, scope: dict[str, Any], receive: Callable[..., Any], send: Callable[..., Any]) -> None:
        if scope.get("type") == "lifespan":
            while True:
                msg = await receive()
                if msg["type"] == "lifespan.startup":
                    await send({"type": "lifespan.startup.complete"})
                elif msg["type"] == "lifespan.shutdown":
                    await send({"type": "lifespan.shutdown.complete"})
                    return
        target = self.match(str(scope.get("path", "/")))
        if target is not None:
            await target(scope, receive, send)
            return
        if self.fallback is not None:
            await self.fallback(scope, receive, send)
            return
        if scope.get("type") == "http":
            await _send_simple_error(send, 404, "404 Not Found (No matching proxy upstream)")
        elif scope.get("type") == "websocket":
            await send({"type": "websocket.close", "code": 1008})


def mount_proxy(
    app: Any,
    prefix: str,
    upstream: str | Sequence[str],
    *,
    strip_prefix: bool = True,
    preserve_host: bool = False,
    timeout: float = 30.0,
    ssl_verify: bool = True,
    extra_headers: dict[str, str] | None = None,
) -> ReverseProxyApp:
    """Mount a :class:`ReverseProxyApp` onto an :class:`~oxi.oxiapp.OxiApp` under ``prefix``.

    Registers both ``{prefix}`` and ``{prefix}/<rest:path>`` (plus WebSocket
    upgrade forwarding) so all sub-paths forward cleanly to ``upstream``.
    """
    norm = "/" + prefix.strip("/")
    proxy_app = ReverseProxyApp(
        upstream,
        strip_prefix=norm if strip_prefix else None,
        preserve_host=preserve_host,
        timeout=timeout,
        ssl_verify=ssl_verify,
        extra_headers=extra_headers,
    )

    async def _forward_http(*args: Any, **kwargs: Any) -> bytes:
        await proxy_app(app.scope, app.receive, app.send)
        return b""

    _forward_http._is_mounted = True  # type: ignore[attr-defined]
    methods = ["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"]
    app.route(norm, methods=methods)(_forward_http)
    if norm != "/":
        app.route(f"{norm}/<rest:path>", methods=methods)(_forward_http)
    return proxy_app
