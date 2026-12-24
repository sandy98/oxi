# -*- coding: utf-8 -*-
"""Zero-dependency async FastCGI (FCGI 1.0) client for Oxi.

Implements the FastCGI 1.0 binary record protocol (``FCGI_BEGIN_REQUEST``,
``FCGI_PARAMS``, ``FCGI_STDIN``, ``FCGI_STDOUT``, ``FCGI_STDERR``, and
``FCGI_END_REQUEST``) using only Python's stdlib ``asyncio`` + ``struct``.

* Works out of the box with **PHP-FPM** and external FastCGI application pools
  over **TCP** (``"127.0.0.1:9000"``, ``"fcgi://127.0.0.1:9000"``, or
  ``("127.0.0.1", 9000)``) and **Unix domain sockets**
  (``"unix:///run/php/php-fpm.sock"`` or ``"/run/php/php-fpm.sock"``).
* Handles 1-byte and 4-byte FastCGI name-value lengths, automatic 64 KiB
  record chunking, streaming ``FCGI_STDOUT`` responses, ``FCGI_STDERR`` logging,
  round-robin pools, ``502``/``504`` errors, and :func:`mount_fcgi` onto any
  :class:`~oxi.oxiapp.OxiApp`.
"""

from __future__ import annotations

import asyncio
import itertools
import logging
import os
import struct
from typing import Any, Callable, Sequence
from urllib.parse import urlparse

from .scgi import parse_cgi_response_head

logger = logging.getLogger("oxi.fcgi")

FCGI_VERSION_1 = 1

# Record types
FCGI_BEGIN_REQUEST = 1
FCGI_ABORT_REQUEST = 2
FCGI_END_REQUEST = 3
FCGI_PARAMS = 4
FCGI_STDIN = 5
FCGI_STDOUT = 6
FCGI_STDERR = 7
FCGI_DATA = 8

# Roles & flags
FCGI_RESPONDER = 1
FCGI_KEEP_CONN = 1

_HEADER_STRUCT = struct.Struct("!BBHHBB")
_BEGIN_BODY_STRUCT = struct.Struct("!HB5x")
_END_BODY_STRUCT = struct.Struct("!IB3x")
_MAX_RECORD_PAYLOAD = 65535


def _parse_fcgi_address(address: str | tuple[str, int]) -> tuple[str, str, int]:
    """Normalize a FastCGI upstream address into ``(kind, host_or_path, port)``."""
    if isinstance(address, tuple):
        if len(address) != 2:
            raise ValueError(f"TCP FastCGI address tuple must be (host, port), got {address!r}")
        return ("tcp", str(address[0]), int(address[1]))

    addr = str(address).strip()
    if not addr:
        raise ValueError("FastCGI address cannot be empty")

    if addr.startswith("unix://"):
        sock_path = addr[len("unix://"):]
        if not sock_path:
            raise ValueError(f"Missing Unix socket path in {address!r}")
        return ("unix", sock_path, 0)

    if addr.startswith("/") or addr.startswith("./"):
        return ("unix", addr, 0)

    if "://" in addr:
        parsed = urlparse(addr)
        if parsed.scheme.lower() not in ("fcgi", "fastcgi"):
            raise ValueError(f"Unsupported FastCGI scheme in {address!r}")
        if not parsed.hostname or not parsed.port:
            raise ValueError(f"FastCGI URL must include host and port: {address!r}")
        return ("tcp", parsed.hostname, int(parsed.port))

    if ":" in addr:
        host, port_s = addr.rsplit(":", 1)
        return ("tcp", host.strip("[]") or "127.0.0.1", int(port_s))

    raise ValueError(f"Invalid FastCGI address {address!r}; expected host:port or unix:///path")


def encode_record(rec_type: int, request_id: int, content: bytes = b"") -> bytes:
    """Encode a single FastCGI 1.0 binary record with 8-byte padding alignment."""
    length = len(content)
    if length > _MAX_RECORD_PAYLOAD:
        raise ValueError(f"FastCGI record payload exceeds {_MAX_RECORD_PAYLOAD} bytes")
    padding_len = (8 - (length % 8)) % 8
    header = _HEADER_STRUCT.pack(FCGI_VERSION_1, rec_type, request_id, length, padding_len, 0)
    return header + content + (b"\x00" * padding_len)


def encode_stream_records(rec_type: int, request_id: int, data: bytes) -> bytes:
    """Split ``data`` into <= 65535-byte FastCGI stream records plus an empty terminator."""
    out: list[bytes] = []
    if data:
        for i in range(0, len(data), _MAX_RECORD_PAYLOAD):
            out.append(encode_record(rec_type, request_id, data[i : i + _MAX_RECORD_PAYLOAD]))
    out.append(encode_record(rec_type, request_id, b""))
    return b"".join(out)


def _encode_nv_len(n: int) -> bytes:
    if n < 128:
        return bytes([n])
    return struct.pack("!I", n | 0x80000000)


def encode_nv_pair(name: bytes, value: bytes) -> bytes:
    """Encode a single FastCGI 1.0 Name-Value pair (1-byte or 4-byte length prefixes)."""
    return _encode_nv_len(len(name)) + _encode_nv_len(len(value)) + name + value


def decode_nv_pairs(data: bytes) -> list[tuple[bytes, bytes]]:
    """Decode a FastCGI 1.0 Name-Value byte stream into ``[(name, value), ...]``."""
    pairs: list[tuple[bytes, bytes]] = []
    i = 0
    n = len(data)
    while i < n:
        b0 = data[i]
        if b0 & 0x80:
            name_len = struct.unpack("!I", data[i : i + 4])[0] & 0x7FFFFFFF
            i += 4
        else:
            name_len = b0
            i += 1
        b1 = data[i]
        if b1 & 0x80:
            val_len = struct.unpack("!I", data[i : i + 4])[0] & 0x7FFFFFFF
            i += 4
        else:
            val_len = b1
            i += 1
        name = data[i : i + name_len]
        i += name_len
        val = data[i : i + val_len]
        i += val_len
        pairs.append((name, val))
    return pairs


async def read_record(reader: asyncio.StreamReader) -> tuple[int, int, bytes] | None:
    """Read a single FastCGI 1.0 record, returning ``(rec_type, request_id, content)`` or ``None`` on EOF."""
    try:
        hdr = await reader.readexactly(8)
    except (asyncio.IncompleteReadError, ConnectionError, OSError):
        return None
    _ver, rec_type, request_id, content_len, padding_len, _res = _HEADER_STRUCT.unpack(hdr)
    content = await reader.readexactly(content_len) if content_len else b""
    if padding_len:
        await reader.readexactly(padding_len)
    return rec_type, request_id, content


def build_fcgi_params(
    scope: dict[str, Any],
    content_length: int,
    *,
    script_name: str = "",
    path_info: str | None = None,
    document_root: str = "",
    script_filename: str = "",
    extra_params: dict[str, str] | None = None,
) -> list[tuple[bytes, bytes]]:
    """Build FastCGI/CGI 1.1 parameter pairs from an ASGI HTTP scope."""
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

    pairs: list[tuple[str, str]] = [
        ("GATEWAY_INTERFACE", "CGI/1.1"),
        ("SERVER_SOFTWARE", "OxiServer"),
        ("SERVER_PROTOCOL", f"HTTP/{http_ver}"),
        ("REQUEST_METHOD", method),
        ("REQUEST_URI", req_uri),
        ("SCRIPT_NAME", script_name),
        ("PATH_INFO", p_info),
        ("QUERY_STRING", qs),
        ("CONTENT_TYPE", content_type),
        ("CONTENT_LENGTH", str(int(content_length))),
        ("SERVER_NAME", server_name),
        ("SERVER_PORT", server_port),
        ("REMOTE_ADDR", remote_addr),
        ("REMOTE_PORT", remote_port),
        ("REQUEST_SCHEME", scheme),
        ("REDIRECT_STATUS", "200"),
    ]
    if scheme == "https":
        pairs.append(("HTTPS", "on"))
    if document_root:
        pairs.append(("DOCUMENT_ROOT", document_root))
    if script_filename:
        pairs.append(("SCRIPT_FILENAME", script_filename))

    for env_key, vals in http_headers.items():
        sep = "; " if env_key == "HTTP_COOKIE" else ", "
        pairs.append((env_key, sep.join(vals)))

    if extra_params:
        for ek, ev in extra_params.items():
            pairs.append((str(ek), str(ev)))

    return [(k.encode("latin-1"), v.encode("latin-1")) for k, v in pairs]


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


class FastCGIApp:
    """ASGI 3.0 client application forwarding HTTP requests to a FastCGI 1.0 backend.

    Args:
        address (str | tuple[str, int] | Sequence[str | tuple[str, int]]):
            FastCGI backend address (e.g. ``"127.0.0.1:9000"``, ``"fcgi://127.0.0.1:9000"``,
            ``"unix:///run/php/php-fpm.sock"``) or a sequence of addresses for
            round-robin load balancing.
        document_root (str): Filesystem root used to resolve ``SCRIPT_FILENAME``
            when ``script_filename`` is not explicitly provided.
        script_filename (str): Optional fixed ``SCRIPT_FILENAME`` (e.g. a front
            controller such as ``"/var/www/app/public/index.php"``).
        index_file (str): Default script name when the request path ends with
            ``"/"`` (default ``"index.php"``).
        strip_prefix (str | None): Optional leading path prefix stripped into
            ``SCRIPT_NAME`` while the remainder becomes ``PATH_INFO``.
        timeout (float): Connection and response-header timeout in seconds
            (default ``30.0``).
        extra_params (dict[str, str] | None): Additional FastCGI parameters.
    """

    def __init__(
        self,
        address: str | tuple[str, int] | Sequence[str | tuple[str, int]],
        *,
        document_root: str = "",
        script_filename: str = "",
        index_file: str = "index.php",
        strip_prefix: str | None = None,
        timeout: float = 30.0,
        extra_params: dict[str, str] | None = None,
    ) -> None:
        if isinstance(address, (str, tuple)):
            raw_addrs: list[str | tuple[str, int]] = [address]
        else:
            raw_addrs = list(address)
        if not raw_addrs:
            raise ValueError("FastCGIApp requires at least one backend address")
        self._targets = [_parse_fcgi_address(a) for a in raw_addrs]
        self._rr = itertools.cycle(range(len(self._targets)))
        self.document_root = os.path.abspath(document_root) if document_root else ""
        self.script_filename = script_filename
        self.index_file = index_file
        self.strip_prefix = ("/" + strip_prefix.strip("/")) if strip_prefix and strip_prefix.strip("/") else ""
        self.timeout = float(timeout)
        self.extra_params = dict(extra_params or {})

    def _next_target(self) -> tuple[str, str, int]:
        return self._targets[next(self._rr)]

    def _resolve_script(self, raw_path: str) -> tuple[str, str, str]:
        p = raw_path or "/"
        script_name = ""
        path_info = p
        if self.strip_prefix:
            if p == self.strip_prefix:
                script_name, path_info = self.strip_prefix, "/"
            elif p.startswith(self.strip_prefix + "/"):
                script_name, path_info = self.strip_prefix, p[len(self.strip_prefix):]

        if self.script_filename:
            return script_name or path_info, path_info, self.script_filename

        if self.document_root:
            rel = path_info.lstrip("/")
            if not rel or path_info.endswith("/"):
                rel = os.path.join(rel, self.index_file) if rel else self.index_file
            cand = os.path.abspath(os.path.join(self.document_root, rel))
            if cand.startswith(self.document_root + os.sep) or cand == self.document_root:
                return script_name or ("/" + rel), path_info, cand

        return script_name, path_info, ""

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

        script_name, path_info, script_filename = self._resolve_script(str(scope.get("path", "/")))
        param_pairs = build_fcgi_params(
            scope,
            len(req_body),
            script_name=script_name,
            path_info=path_info,
            document_root=self.document_root,
            script_filename=script_filename,
            extra_params=self.extra_params,
        )
        params_payload = b"".join(encode_nv_pair(k, v) for k, v in param_pairs)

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
            await _send_simple_error(send, 504, "504 Gateway Timeout (FastCGI)")
            return
        except OSError:
            await _send_simple_error(send, 502, "502 Bad Gateway (FastCGI)")
            return

        request_id = 1
        try:
            begin_rec = encode_record(FCGI_BEGIN_REQUEST, request_id, _BEGIN_BODY_STRUCT.pack(FCGI_RESPONDER, 0))
            params_recs = encode_stream_records(FCGI_PARAMS, request_id, params_payload)
            stdin_recs = encode_stream_records(FCGI_STDIN, request_id, req_body)
            writer.write(begin_rec + params_recs + stdin_recs)
            await writer.drain()

            is_head = str(scope.get("method", "GET")).upper() == "HEAD"
            headers_sent = False
            skip_body = False
            head_buf = bytearray()
            stderr_chunks: list[bytes] = []

            while True:
                try:
                    rec = await asyncio.wait_for(read_record(reader), timeout=self.timeout)
                except asyncio.TimeoutError:
                    if not headers_sent:
                        await _send_simple_error(send, 504, "504 Gateway Timeout (FastCGI)")
                    else:
                        await send({"type": "http.response.body", "body": b"", "more_body": False})
                    return

                if rec is None:
                    break

                rec_type, rec_id, content = rec
                if rec_id != request_id:
                    continue

                if rec_type == FCGI_STDERR:
                    if content:
                        stderr_chunks.append(content)
                    continue

                if rec_type == FCGI_STDOUT:
                    if not content:
                        continue
                    if not headers_sent:
                        head_buf.extend(content)
                        idx_crlf = head_buf.find(b"\r\n\r\n")
                        idx_lf = head_buf.find(b"\n\n")
                        delim_pos, delim_len = -1, 0
                        if idx_crlf != -1 and (idx_lf == -1 or idx_crlf < idx_lf):
                            delim_pos, delim_len = idx_crlf, 4
                        elif idx_lf != -1:
                            delim_pos, delim_len = idx_lf, 2
                        if delim_pos != -1:
                            raw_head = bytes(head_buf[:delim_pos])
                            initial_body = bytes(head_buf[delim_pos + delim_len:])
                            status_code, resp_headers = parse_cgi_response_head(raw_head)
                            await send({
                                "type": "http.response.start",
                                "status": status_code,
                                "headers": resp_headers,
                            })
                            headers_sent = True
                            skip_body = is_head or status_code in (204, 304)
                            if not skip_body and initial_body:
                                await send({"type": "http.response.body", "body": initial_body, "more_body": True})
                        elif len(head_buf) > 131072:
                            await _send_simple_error(send, 502, "502 Bad Gateway (FastCGI headers too large)")
                            return
                    elif not skip_body:
                        await send({"type": "http.response.body", "body": content, "more_body": True})
                    continue

                if rec_type == FCGI_END_REQUEST:
                    if len(content) >= 8:
                        _app_status, proto_status = _END_BODY_STRUCT.unpack(content[:8])
                        if proto_status != 0 and not headers_sent:
                            await _send_simple_error(send, 502, f"502 Bad Gateway (FastCGI protocol status {proto_status})")
                            return
                    break

            if stderr_chunks:
                err_text = b"".join(stderr_chunks).decode("utf-8", errors="replace").strip()
                if err_text:
                    logger.warning("FastCGI stderr: %s", err_text)

            if not headers_sent:
                await _send_simple_error(send, 502, "502 Bad Gateway (Malformed FastCGI response)")
                return

            await send({"type": "http.response.body", "body": b"", "more_body": False})
        finally:
            try:
                writer.close()
                await writer.wait_closed()
            except Exception:
                pass


def mount_fcgi(
    app: Any,
    prefix: str,
    address: str | tuple[str, int] | Sequence[str | tuple[str, int]],
    *,
    document_root: str = "",
    script_filename: str = "",
    index_file: str = "index.php",
    strip_prefix: bool = True,
    timeout: float = 30.0,
    extra_params: dict[str, str] | None = None,
) -> FastCGIApp:
    """Mount a :class:`FastCGIApp` onto an :class:`~oxi.oxiapp.OxiApp` under ``prefix``."""
    norm = "/" + prefix.strip("/")
    fcgi_app = FastCGIApp(
        address,
        document_root=document_root,
        script_filename=script_filename,
        index_file=index_file,
        strip_prefix=norm if strip_prefix else None,
        timeout=timeout,
        extra_params=extra_params,
    )

    async def _forward_fcgi(*args: Any, **kwargs: Any) -> bytes:
        await fcgi_app(app.scope, app.receive, app.send)
        return b""

    _forward_fcgi._is_mounted = True  # type: ignore[attr-defined]
    methods = ["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"]
    app.route(norm, methods=methods)(_forward_fcgi)
    if norm != "/":
        app.route(f"{norm}/<rest:path>", methods=methods)(_forward_fcgi)
    return fcgi_app
