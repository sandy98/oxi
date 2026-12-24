# -*- coding: utf-8 -*-
"""Zero-dependency async SCGI (Simple Common Gateway Interface) gateway for Oxi.

Implements the SCGI 1.0 specification (netstring-framed CGI/1.1 header block
with ``CONTENT_LENGTH`` first and ``SCGI=1``, followed by raw request body and
CGI-style response parsing) using only Python's stdlib ``asyncio``.

* Supports **TCP** (``"127.0.0.1:4000"``, ``"scgi://127.0.0.1:4000"``, or
  ``("127.0.0.1", 4000)``) and **Unix domain sockets** (``"unix:///run/app.sock"``
  or ``"/run/app.sock"``).
* Streams response bodies directly over ASGI 3.0 without buffering.
* Supports round-robin pools across multiple SCGI workers, clean ``502`` /
  ``504`` error handling, and mounting directly onto any :class:`~oxi.oxiapp.OxiApp`
  via :func:`mount_scgi`.
"""

from __future__ import annotations

import asyncio
import itertools
from typing import Any, Callable, Sequence
from urllib.parse import urlparse


def _parse_scgi_address(address: str | tuple[str, int]) -> tuple[str, str, int]:
    """Normalize an SCGI upstream address into ``(kind, host_or_path, port)``.

    ``kind`` is ``"tcp"`` or ``"unix"``.
    """
    if isinstance(address, tuple):
        if len(address) != 2:
            raise ValueError(f"TCP SCGI address tuple must be (host, port), got {address!r}")
        return ("tcp", str(address[0]), int(address[1]))

    addr = str(address).strip()
    if not addr:
        raise ValueError("SCGI address cannot be empty")

    if addr.startswith("unix://"):
        sock_path = addr[len("unix://"):]
        if not sock_path:
            raise ValueError(f"Missing Unix socket path in {address!r}")
        return ("unix", sock_path, 0)

    if addr.startswith("/") or addr.startswith("./"):
        return ("unix", addr, 0)

    if "://" in addr:
        parsed = urlparse(addr)
        if parsed.scheme.lower() != "scgi":
            raise ValueError(f"Unsupported SCGI scheme in {address!r}")
        if not parsed.hostname or not parsed.port:
            raise ValueError(f"SCGI URL must include host and port: {address!r}")
        return ("tcp", parsed.hostname, int(parsed.port))

    if ":" in addr:
        host, port_s = addr.rsplit(":", 1)
        return ("tcp", host.strip("[]") or "127.0.0.1", int(port_s))

    raise ValueError(f"Invalid SCGI address {address!r}; expected host:port or unix:///path")


def encode_netstring(payload: bytes) -> bytes:
    """Encode ``payload`` as a DJB netstring (``<len>:<payload>,``)."""
    return f"{len(payload)}:".encode("ascii") + payload + b","


def build_scgi_headers(
    scope: dict[str, Any],
    content_length: int,
    *,
    script_name: str = "",
    path_info: str | None = None,
    document_root: str = "",
    extra_params: dict[str, str] | None = None,
) -> bytes:
    """Build the SCGI 1.0 netstring-encoded header block from an ASGI HTTP scope.

    Per the SCGI specification, ``CONTENT_LENGTH`` is always emitted first
    (even when ``0``), followed immediately by ``SCGI=1`` and standard CGI/1.1
    meta-variables.
    """
    method = str(scope.get("method", "GET")).upper()
    raw_path = str(scope.get("path", "/"))
    p_info = raw_path if path_info is None else path_info
    qs_raw = scope.get("query_string", b"") or b""
    qs = qs_raw.decode("latin-1") if isinstance(qs_raw, (bytes, bytearray)) else str(qs_raw)
    req_uri = f"{raw_path}?{qs}" if qs else raw_path
    http_ver = str(scope.get("http_version", "1.1"))
    scheme = str(scope.get("scheme", "http")).lower()

    server = scope.get("server")
    server_name = str(server[0]) if isinstance(server, (tuple, list)) and len(server) >= 1 else "localhost"
    server_port = str(server[1]) if isinstance(server, (tuple, list)) and len(server) >= 2 and server[1] else ("443" if scheme == "https" else "80")

    client = scope.get("client")
    remote_addr = str(client[0]) if isinstance(client, (tuple, list)) and len(client) >= 1 else "127.0.0.1"
    remote_port = str(client[1]) if isinstance(client, (tuple, list)) and len(client) >= 2 else "0"

    content_type = ""
    http_headers: dict[str, list[str]] = {}
    for rk, rv in scope.get("headers", []):
        k = (rk.decode("latin-1") if isinstance(rk, (bytes, bytearray)) else str(rk)).lower()
        v = rv.decode("latin-1") if isinstance(rv, (bytes, bytearray)) else str(rv)
        if k == "content-type":
            content_type = v
        elif k == "content-length":
            continue
        else:
            env_key = "HTTP_" + k.upper().replace("-", "_")
            http_headers.setdefault(env_key, []).append(v)

    # SCGI spec requires CONTENT_LENGTH first, then SCGI="1"
    pairs: list[tuple[str, str]] = [
        ("CONTENT_LENGTH", str(int(content_length))),
        ("SCGI", "1"),
        ("GATEWAY_INTERFACE", "CGI/1.1"),
        ("REQUEST_METHOD", method),
        ("REQUEST_URI", req_uri),
        ("SCRIPT_NAME", script_name),
        ("PATH_INFO", p_info),
        ("QUERY_STRING", qs),
        ("SERVER_PROTOCOL", f"HTTP/{http_ver}"),
        ("SERVER_NAME", server_name),
        ("SERVER_PORT", server_port),
        ("SERVER_SOFTWARE", "OxiServer"),
        ("REMOTE_ADDR", remote_addr),
        ("REMOTE_PORT", remote_port),
        ("REQUEST_SCHEME", scheme),
    ]
    if content_type:
        pairs.append(("CONTENT_TYPE", content_type))
    if scheme == "https":
        pairs.append(("HTTPS", "on"))
    if document_root:
        pairs.append(("DOCUMENT_ROOT", document_root))

    for env_key, vals in http_headers.items():
        sep = "; " if env_key == "HTTP_COOKIE" else ", "
        pairs.append((env_key, sep.join(vals)))

    if extra_params:
        for ek, ev in extra_params.items():
            if ek not in ("CONTENT_LENGTH", "SCGI"):
                pairs.append((str(ek), str(ev)))

    parts: list[bytes] = []
    for k, v in pairs:
        parts.append(k.encode("latin-1") + b"\x00" + v.encode("latin-1") + b"\x00")
    return encode_netstring(b"".join(parts))


def parse_cgi_response_head(raw_head: bytes) -> tuple[int, list[tuple[bytes, bytes]]]:
    """Parse a CGI/SCGI response header block into ``(status_code, headers)``.

    Accepts both ``\\r\\n`` and ``\\n`` line endings, extracts the optional
    ``Status: <code> <reason>`` pseudo-header (defaulting to ``200``), and
    preserves duplicate headers such as ``Set-Cookie``.
    """
    status_code = 200
    headers: list[tuple[bytes, bytes]] = []
    text = raw_head.replace(b"\r\n", b"\n")
    for line in text.split(b"\n"):
        if not line or b":" not in line:
            continue
        k, v = line.split(b":", 1)
        k_low = k.strip().lower()
        v_clean = v.strip()
        if k_low == b"status":
            parts = v_clean.decode("latin-1").split(" ", 1)
            if parts and parts[0].isdigit():
                status_code = int(parts[0])
            continue
        headers.append((k_low, v_clean))
    return status_code, headers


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


class SCGIApp:
    """ASGI 3.0 gateway application forwarding HTTP requests to an SCGI backend.

    Args:
        address (str | tuple[str, int] | Sequence[str | tuple[str, int]]):
            SCGI backend address (e.g. ``"127.0.0.1:4000"``, ``"scgi://127.0.0.1:4000"``,
            ``"unix:///run/app.sock"``) or a sequence of addresses for round-robin
            load balancing.
        strip_prefix (str | None): Optional leading path prefix stripped into
            ``SCRIPT_NAME`` while the remainder becomes ``PATH_INFO``.
        script_name (str | None): Explicit ``SCRIPT_NAME`` override.
        document_root (str): Optional ``DOCUMENT_ROOT`` CGI variable.
        timeout (float): Connection and header-read timeout in seconds (default ``30.0``).
        extra_params (dict[str, str] | None): Additional SCGI/CGI meta-variables.
    """

    def __init__(
        self,
        address: str | tuple[str, int] | Sequence[str | tuple[str, int]],
        *,
        strip_prefix: str | None = None,
        script_name: str | None = None,
        document_root: str = "",
        timeout: float = 30.0,
        extra_params: dict[str, str] | None = None,
    ) -> None:
        if isinstance(address, (str, tuple)):
            raw_addrs: list[str | tuple[str, int]] = [address]
        else:
            raw_addrs = list(address)
        if not raw_addrs:
            raise ValueError("SCGIApp requires at least one backend address")
        self._targets = [_parse_scgi_address(a) for a in raw_addrs]
        self._rr = itertools.cycle(range(len(self._targets)))
        self.strip_prefix = ("/" + strip_prefix.strip("/")) if strip_prefix and strip_prefix.strip("/") else ""
        self.script_name = script_name
        self.document_root = document_root
        self.timeout = float(timeout)
        self.extra_params = dict(extra_params or {})

    def _next_target(self) -> tuple[str, str, int]:
        return self._targets[next(self._rr)]

    def _split_paths(self, raw_path: str) -> tuple[str, str]:
        p = raw_path or "/"
        if self.strip_prefix:
            if p == self.strip_prefix:
                return (self.script_name if self.script_name is not None else self.strip_prefix), "/"
            if p.startswith(self.strip_prefix + "/"):
                return (
                    self.script_name if self.script_name is not None else self.strip_prefix,
                    p[len(self.strip_prefix):],
                )
        return (self.script_name or ""), p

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
        elif stype != "http":
            return

        # Read full request body (SCGI requires exact CONTENT_LENGTH up front)
        body_chunks: list[bytes] = []
        while True:
            ev = await receive()
            if ev.get("type") == "http.disconnect":
                return
            chunk = ev.get("body", b"") or b""
            if chunk:
                body_chunks.append(chunk)
            if not ev.get("more_body", False):
                break
        req_body = b"".join(body_chunks)

        script_name, path_info = self._split_paths(str(scope.get("path", "/")))
        header_block = build_scgi_headers(
            scope,
            len(req_body),
            script_name=script_name,
            path_info=path_info,
            document_root=self.document_root,
            extra_params=self.extra_params,
        )

        kind, host_or_path, port = self._next_target()
        try:
            if kind == "unix":
                reader, writer = await asyncio.wait_for(
                    asyncio.open_unix_connection(host_or_path),
                    timeout=self.timeout,
                )
            else:
                reader, writer = await asyncio.wait_for(
                    asyncio.open_connection(host_or_path, port),
                    timeout=self.timeout,
                )
        except asyncio.TimeoutError:
            await _send_simple_error(send, 504, "504 Gateway Timeout (SCGI)")
            return
        except OSError:
            await _send_simple_error(send, 502, "502 Bad Gateway (SCGI)")
            return

        try:
            writer.write(header_block)
            if req_body:
                writer.write(req_body)
            await writer.drain()

            # Read CGI response header block (supports \r\n\r\n or \n\n)
            buf = bytearray()
            delim_pos = -1
            delim_len = 0
            try:
                while delim_pos == -1:
                    chunk = await asyncio.wait_for(reader.read(4096), timeout=self.timeout)
                    if not chunk:
                        break
                    buf.extend(chunk)
                    idx_crlf = buf.find(b"\r\n\r\n")
                    idx_lf = buf.find(b"\n\n")
                    if idx_crlf != -1 and (idx_lf == -1 or idx_crlf < idx_lf):
                        delim_pos, delim_len = idx_crlf, 4
                    elif idx_lf != -1:
                        delim_pos, delim_len = idx_lf, 2
                    if len(buf) > 131072 and delim_pos == -1:
                        await _send_simple_error(send, 502, "502 Bad Gateway (SCGI headers too large)")
                        return
            except asyncio.TimeoutError:
                await _send_simple_error(send, 504, "504 Gateway Timeout (SCGI)")
                return
            except (ConnectionError, OSError):
                await _send_simple_error(send, 502, "502 Bad Gateway (SCGI)")
                return

            if delim_pos == -1:
                await _send_simple_error(send, 502, "502 Bad Gateway (Malformed SCGI response)")
                return

            raw_head = bytes(buf[:delim_pos])
            initial_body = bytes(buf[delim_pos + delim_len:])
            status_code, resp_headers = parse_cgi_response_head(raw_head)

            await send({
                "type": "http.response.start",
                "status": status_code,
                "headers": resp_headers,
            })

            if str(scope.get("method", "GET")).upper() == "HEAD" or status_code in (204, 304):
                await send({"type": "http.response.body", "body": b"", "more_body": False})
                return

            if initial_body:
                await send({"type": "http.response.body", "body": initial_body, "more_body": True})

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


def mount_scgi(
    app: Any,
    prefix: str,
    address: str | tuple[str, int] | Sequence[str | tuple[str, int]],
    *,
    strip_prefix: bool = True,
    script_name: str | None = None,
    document_root: str = "",
    timeout: float = 30.0,
    extra_params: dict[str, str] | None = None,
) -> SCGIApp:
    """Mount an :class:`SCGIApp` onto an :class:`~oxi.oxiapp.OxiApp` under ``prefix``."""
    norm = "/" + prefix.strip("/")
    scgi_app = SCGIApp(
        address,
        strip_prefix=norm if strip_prefix else None,
        script_name=script_name,
        document_root=document_root,
        timeout=timeout,
        extra_params=extra_params,
    )

    async def _forward_scgi(*args: Any, **kwargs: Any) -> bytes:
        await scgi_app(app.scope, app.receive, app.send)
        return b""

    _forward_scgi._is_mounted = True  # type: ignore[attr-defined]
    methods = ["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"]
    app.route(norm, methods=methods)(_forward_scgi)
    if norm != "/":
        app.route(f"{norm}/<rest:path>", methods=methods)(_forward_scgi)
    return scgi_app
