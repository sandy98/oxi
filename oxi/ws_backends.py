# -*- coding: utf-8 -*-
"""Pluggable WebSocket protocol backends for OxiServer.

OxiServer ships with its own hardened, zero-dependency RFC 6455 WebSocket
engine (``--ws oxi``, the default) that runs identically across the C++,
Julia, and Python servers. Following Oxi's *"Batteries Included, Zero
Lock-In"* philosophy, users can switch the WebSocket protocol backend at
runtime via ``oxiserver --ws <backend>``, the ``OXI_WS_BACKEND`` environment
variable, or ``"ws_backend"`` in ``config.json``:

- ``oxi`` (alias ``native``): Built-in zero-dependency RFC 6455 handler.
- ``wsproto``: Sans-I/O ``wsproto`` protocol state machine (supports
  ``permessage-deflate`` when negotiated).
- ``websockets``: Sans-I/O ``websockets.server.ServerProtocol`` adapter
  (requires ``websockets >= 11.0``).
- ``none``: Disables WebSocket upgrades (responds with HTTP ``403 Forbidden``).
- ``module:callable``: Loads a user-supplied ``async def`` handler with
  signature ``(scope, reader, writer, app)``.
"""

from collections import deque
import asyncio
import importlib
import inspect
import os
import sys
from typing import Callable, Tuple

try:
    from .utils import to_bytes
except ImportError:
    from utils import to_bytes

# Kept in sync with oxi.server.MAX_WS_PAYLOAD (1 MiB default)
DEFAULT_MAX_WS_PAYLOAD = 1 * 1024 * 1024

BUILTIN_WS_BACKENDS = ("oxi", "native", "wsproto", "websockets", "none")


def _reconstruct_http_upgrade_request(scope: dict) -> bytes:
    """Reconstruct raw HTTP/1.1 upgrade request bytes from an ASGI WebSocket scope."""
    method = scope.get("method", "GET").upper()
    path = scope.get("path", "/")
    qs = scope.get("query_string", b"")
    if isinstance(qs, bytes):
        qs_str = qs.decode("latin-1")
    else:
        qs_str = str(qs)
    target = f"{path}?{qs_str}" if qs_str else path
    http_version = scope.get("http_version", "1.1")

    lines = [f"{method} {target} HTTP/{http_version}\r\n".encode("latin-1")]
    has_host = False
    for raw_k, raw_v in scope.get("headers", []):
        k = to_bytes(raw_k).strip()
        v = to_bytes(raw_v).strip()
        if k.lower() == b"host":
            has_host = True
        lines.append(k + b": " + v + b"\r\n")
    if not has_host:
        lines.append(b"host: localhost\r\n")
    lines.append(b"\r\n")
    return b"".join(lines)


async def ws_none_handler(scope: dict, reader: asyncio.StreamReader, writer: asyncio.StreamWriter, app) -> None:
    """Reject all WebSocket upgrade requests when ``--ws none`` is configured."""
    body = b"WebSocket connections are disabled (--ws none)."
    try:
        if not writer.is_closing():
            writer.write(
                b"HTTP/1.1 403 Forbidden\r\n"
                b"Content-Type: text/plain; charset=utf-8\r\n"
                + f"Content-Length: {len(body)}\r\n".encode("ascii")
                + b"Connection: close\r\n\r\n"
                + body
            )
            await writer.drain()
    except OSError:
        pass
    finally:
        if not writer.is_closing():
            writer.close()
        try:
            await writer.wait_closed()
        except Exception:
            pass


async def wsproto_handler(
    scope: dict,
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
    app,
    *,
    max_payload: int = DEFAULT_MAX_WS_PAYLOAD,
) -> None:
    """ASGI 3.0 WebSocket handler backed by the sans-I/O ``wsproto`` library."""
    from wsproto import ConnectionType, WSConnection
    from wsproto.events import (
        AcceptConnection,
        BytesMessage,
        CloseConnection,
        Ping,
        Pong,
        RejectConnection,
        RejectData,
        Request,
        TextMessage,
    )
    from wsproto.extensions import PerMessageDeflate
    from wsproto.utilities import RemoteProtocolError

    ws = WSConnection(ConnectionType.SERVER)
    raw_req = _reconstruct_http_upgrade_request(scope)

    handshake_request = None
    try:
        ws.receive_data(raw_req)
        for ev in ws.events():
            if isinstance(ev, Request):
                handshake_request = ev
    except RemoteProtocolError as exc:
        try:
            if getattr(exc, "event_hint", None) is not None and not writer.is_closing():
                writer.write(ws.send(exc.event_hint))
                await writer.drain()
        except Exception:
            pass
        if not writer.is_closing():
            writer.close()
        try:
            await writer.wait_closed()
        except Exception:
            pass
        return

    if handshake_request is None:
        try:
            if not writer.is_closing():
                writer.write(
                    b"HTTP/1.1 400 Bad Request\r\n"
                    b"Content-Type: text/plain; charset=utf-8\r\n"
                    b"Content-Length: 26\r\n"
                    b"Connection: close\r\n\r\n"
                    b"Invalid WebSocket request."
                )
                await writer.drain()
        except OSError:
            pass
        finally:
            if not writer.is_closing():
                writer.close()
            try:
                await writer.wait_closed()
            except Exception:
                pass
        return

    pending_events: deque = deque()
    connect_sent = False
    accepted = False
    closed = False
    disconnect_sent = False

    async def _write_bytes(data: bytes) -> None:
        if data and not writer.is_closing():
            writer.write(data)
            await writer.drain()

    async def receive() -> dict:
        nonlocal connect_sent, closed, disconnect_sent

        if not connect_sent:
            connect_sent = True
            return {"type": "websocket.connect"}

        if disconnect_sent:
            return {"type": "websocket.disconnect", "code": 1005}

        text_chunks: list[str] = []
        byte_chunks = bytearray()
        total_size = 0
        assembling_kind: str | None = None

        while True:
            if not pending_events:
                try:
                    chunk = await reader.read(65536)
                except (ConnectionResetError, BrokenPipeError, OSError):
                    disconnect_sent = True
                    return {"type": "websocket.disconnect", "code": 1006}

                if not chunk:
                    disconnect_sent = True
                    return {"type": "websocket.disconnect", "code": 1006}

                try:
                    ws.receive_data(chunk)
                    for ev in ws.events():
                        pending_events.append(ev)
                except RemoteProtocolError as exc:
                    if not closed and getattr(exc, "event_hint", None) is not None:
                        closed = True
                        try:
                            await _write_bytes(ws.send(exc.event_hint))
                        except Exception:
                            pass
                    disconnect_sent = True
                    return {"type": "websocket.disconnect", "code": 1002}
                continue

            ev = pending_events.popleft()

            if isinstance(ev, Ping):
                if not closed:
                    try:
                        await _write_bytes(ws.send(ev.response()))
                    except OSError:
                        disconnect_sent = True
                        return {"type": "websocket.disconnect", "code": 1006}
                continue

            if isinstance(ev, Pong):
                continue

            if isinstance(ev, CloseConnection):
                if not closed:
                    closed = True
                    try:
                        await _write_bytes(ws.send(ev.response()))
                    except Exception:
                        pass
                disconnect_sent = True
                return {
                    "type": "websocket.disconnect",
                    "code": ev.code,
                    "reason": ev.reason or "",
                }

            if isinstance(ev, TextMessage):
                if assembling_kind is None:
                    assembling_kind = "text"
                encoded_len = len(ev.data.encode("utf-8"))
                total_size += encoded_len
                if total_size > max_payload:
                    if not closed:
                        closed = True
                        try:
                            await _write_bytes(ws.send(CloseConnection(code=1009, reason="Message too big")))
                        except Exception:
                            pass
                    disconnect_sent = True
                    return {"type": "websocket.disconnect", "code": 1009}
                text_chunks.append(ev.data)
                if ev.message_finished:
                    return {"type": "websocket.receive", "text": "".join(text_chunks)}
                continue

            if isinstance(ev, BytesMessage):
                if assembling_kind is None:
                    assembling_kind = "bytes"
                total_size += len(ev.data)
                if total_size > max_payload:
                    if not closed:
                        closed = True
                        try:
                            await _write_bytes(ws.send(CloseConnection(code=1009, reason="Message too big")))
                        except Exception:
                            pass
                    disconnect_sent = True
                    return {"type": "websocket.disconnect", "code": 1009}
                byte_chunks.extend(ev.data)
                if ev.message_finished:
                    return {"type": "websocket.receive", "bytes": bytes(byte_chunks)}
                continue

    async def send(event: dict) -> None:
        nonlocal accepted, closed
        ev_type = event.get("type", "")

        if ev_type == "websocket.accept":
            subprotocol = event.get("subprotocol")
            extra_headers = [
                (to_bytes(k).strip(), to_bytes(v).strip())
                for k, v in (event.get("headers") or [])
            ]
            extensions = []
            for ext in getattr(handshake_request, "extensions", []):
                if isinstance(ext, PerMessageDeflate) or (
                    isinstance(ext, str) and "permessage-deflate" in ext.lower()
                ):
                    extensions.append(PerMessageDeflate())
                    break
            data = ws.send(
                AcceptConnection(
                    subprotocol=subprotocol,
                    extensions=extensions,
                    extra_headers=extra_headers,
                )
            )
            await _write_bytes(data)
            accepted = True

        elif ev_type == "websocket.send":
            if event.get("text") is not None:
                data = ws.send(TextMessage(data=event["text"]))
            elif event.get("bytes") is not None:
                data = ws.send(BytesMessage(data=to_bytes(event["bytes"])))
            else:
                raise ValueError("websocket.send event must contain 'text' or 'bytes'")
            await _write_bytes(data)

        elif ev_type == "websocket.ping":
            payload = to_bytes(event.get("bytes") or b"")[:125]
            await _write_bytes(ws.send(Ping(payload=payload)))

        elif ev_type == "websocket.pong":
            payload = to_bytes(event.get("bytes") or b"")[:125]
            await _write_bytes(ws.send(Pong(payload=payload)))

        elif ev_type == "websocket.close":
            code = int(event.get("code", 1000))
            reason = event.get("reason") or ""
            if not accepted:
                if not closed:
                    closed = True
                    try:
                        hdr = ws.send(
                            RejectConnection(
                                status_code=403,
                                headers=[
                                    (b"content-type", b"text/plain; charset=utf-8"),
                                    (b"content-length", b"9"),
                                ],
                                has_body=True,
                            )
                        )
                        body = ws.send(RejectData(data=b"Forbidden", body_finished=True))
                        await _write_bytes(hdr + body)
                    except Exception:
                        pass
            elif not closed:
                closed = True
                try:
                    await _write_bytes(ws.send(CloseConnection(code=code, reason=reason)))
                except Exception:
                    pass
            if not writer.is_closing():
                writer.close()
            try:
                await writer.wait_closed()
            except Exception:
                pass

    try:
        await app(scope, receive, send)
    except asyncio.CancelledError:
        if accepted and not closed and not writer.is_closing():
            closed = True
            try:
                writer.write(ws.send(CloseConnection(code=1001, reason="Server shutting down")))
            except Exception:
                pass
        raise
    finally:
        if not writer.is_closing():
            writer.close()
        try:
            await writer.wait_closed()
        except Exception:
            pass


async def websockets_handler(
    scope: dict,
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
    app,
    *,
    max_payload: int = DEFAULT_MAX_WS_PAYLOAD,
) -> None:
    """ASGI 3.0 WebSocket handler backed by ``websockets >= 11.0`` sans-I/O ``ServerProtocol``."""
    from websockets.frames import Opcode
    from websockets.http11 import Request as WSRequest
    from websockets.server import ServerProtocol

    proto = ServerProtocol(max_size=max_payload)
    raw_req = _reconstruct_http_upgrade_request(scope)
    proto.receive_data(raw_req)

    handshake_request = None
    for ev in proto.events_received():
        if isinstance(ev, WSRequest):
            handshake_request = ev

    async def _flush() -> None:
        for chunk in proto.data_to_send():
            if chunk and not writer.is_closing():
                writer.write(chunk)
        if not writer.is_closing():
            await writer.drain()

    if handshake_request is None:
        await _flush()
        if not writer.is_closing():
            writer.close()
        try:
            await writer.wait_closed()
        except Exception:
            pass
        return

    pending_frames: deque = deque()
    connect_sent = False
    accepted = False
    closed = False
    disconnect_sent = False

    async def receive() -> dict:
        nonlocal connect_sent, closed, disconnect_sent

        if not connect_sent:
            connect_sent = True
            return {"type": "websocket.connect"}

        if disconnect_sent:
            return {"type": "websocket.disconnect", "code": 1005}

        frag_opcode = None
        frag_chunks = bytearray()

        while True:
            if not pending_frames:
                try:
                    chunk = await reader.read(65536)
                except (ConnectionResetError, BrokenPipeError, OSError):
                    disconnect_sent = True
                    return {"type": "websocket.disconnect", "code": 1006}

                if not chunk:
                    proto.receive_eof()
                    await _flush()
                    disconnect_sent = True
                    return {"type": "websocket.disconnect", "code": 1006}

                proto.receive_data(chunk)
                # Flush any protocol-generated responses (auto-Pong, Close echo, error Close)
                try:
                    await _flush()
                except OSError:
                    disconnect_sent = True
                    return {"type": "websocket.disconnect", "code": 1006}

                for ev in proto.events_received():
                    pending_frames.append(ev)

                if proto.close_rcvd is not None and not pending_frames:
                    closed = True
                    disconnect_sent = True
                    return {
                        "type": "websocket.disconnect",
                        "code": proto.close_rcvd.code,
                        "reason": proto.close_rcvd.reason,
                    }
                continue

            frame = pending_frames.popleft()
            op = frame.opcode

            if op == Opcode.PING or op == Opcode.PONG:
                # ServerProtocol already queued automatic Pong on Ping
                continue

            if op == Opcode.CLOSE:
                closed = True
                disconnect_sent = True
                code = proto.close_rcvd.code if proto.close_rcvd else 1005
                reason = proto.close_rcvd.reason if proto.close_rcvd else ""
                return {"type": "websocket.disconnect", "code": code, "reason": reason}

            if op in (Opcode.TEXT, Opcode.BINARY):
                if not frame.fin:
                    frag_opcode = op
                    frag_chunks.extend(frame.data)
                    continue
                if op == Opcode.TEXT:
                    return {"type": "websocket.receive", "text": frame.data.decode("utf-8")}
                return {"type": "websocket.receive", "bytes": bytes(frame.data)}

            if op == Opcode.CONT:
                frag_chunks.extend(frame.data)
                if not frame.fin:
                    continue
                full = bytes(frag_chunks)
                msg_op = frag_opcode
                frag_opcode = None
                frag_chunks.clear()
                if msg_op == Opcode.TEXT:
                    return {"type": "websocket.receive", "text": full.decode("utf-8")}
                return {"type": "websocket.receive", "bytes": full}

    async def send(event: dict) -> None:
        nonlocal accepted, closed
        ev_type = event.get("type", "")

        if ev_type == "websocket.accept":
            response = proto.accept(handshake_request)
            subprotocol = event.get("subprotocol")
            if subprotocol:
                response.headers["Sec-WebSocket-Protocol"] = str(subprotocol)
            for k, v in (event.get("headers") or []):
                response.headers[to_bytes(k).decode("latin-1")] = to_bytes(v).decode("latin-1")
            proto.send_response(response)
            await _flush()
            accepted = True

        elif ev_type == "websocket.send":
            if event.get("text") is not None:
                proto.send_text(event["text"].encode("utf-8"))
            elif event.get("bytes") is not None:
                proto.send_binary(to_bytes(event["bytes"]))
            else:
                raise ValueError("websocket.send event must contain 'text' or 'bytes'")
            await _flush()

        elif ev_type == "websocket.ping":
            proto.send_ping(to_bytes(event.get("bytes") or b"")[:125])
            await _flush()

        elif ev_type == "websocket.pong":
            proto.send_pong(to_bytes(event.get("bytes") or b"")[:125])
            await _flush()

        elif ev_type == "websocket.close":
            code = int(event.get("code", 1000))
            reason = event.get("reason") or ""
            if not accepted:
                if not closed:
                    closed = True
                    try:
                        resp = proto.reject(403, "Forbidden\n")
                        proto.send_response(resp)
                        await _flush()
                    except Exception:
                        pass
            elif not closed:
                closed = True
                try:
                    proto.send_close(code, reason)
                    await _flush()
                except Exception:
                    pass
            if not writer.is_closing():
                writer.close()
            try:
                await writer.wait_closed()
            except Exception:
                pass

    try:
        await app(scope, receive, send)
    except asyncio.CancelledError:
        if accepted and not closed and not writer.is_closing():
            closed = True
            try:
                proto.send_close(1001, "Server shutting down")
                for chunk in proto.data_to_send():
                    if chunk:
                        writer.write(chunk)
            except Exception:
                pass
        raise
    finally:
        if not writer.is_closing():
            writer.close()
        try:
            await writer.wait_closed()
        except Exception:
            pass


def resolve_ws_backend(
    spec: str | None,
    native_handler: Callable | None = None,
) -> Tuple[str, Callable | None]:
    """Validate and resolve a WebSocket backend specification.

    Args:
        spec (str | None): Backend name (``"oxi"``, ``"native"``, ``"wsproto"``,
            ``"websockets"``, ``"none"``) or a custom ``"module:callable"``
            import path. ``None`` or empty string resolves to ``"oxi"``.
        native_handler (Callable | None): Reference to Oxi's built-in
            ``websocket_handler`` coroutine (optional during CLI pre-validation).

    Returns:
        tuple[str, Callable | None]: Normalized backend name and resolved
        coroutine handler callable.

    Raises:
        ValueError: If ``spec`` is unknown or does not point to an async callable.
        RuntimeError: If an optional third-party backend (``wsproto`` or
            ``websockets >= 11.0``) is missing or incompatible.
    """
    raw = (spec or "oxi").strip()
    if not raw:
        raw = "oxi"
    low = raw.lower()

    if low in ("oxi", "native"):
        return "oxi", native_handler

    if low == "none":
        return "none", ws_none_handler

    if low == "wsproto":
        try:
            import wsproto  # noqa: F401
        except ImportError as exc:
            raise RuntimeError(
                "WebSocket backend 'wsproto' requires the 'wsproto' package. "
                "Install it with 'pip install wsproto' or use '--ws oxi'."
            ) from exc
        return "wsproto", wsproto_handler

    if low == "websockets":
        try:
            import websockets
        except ImportError as exc:
            raise RuntimeError(
                "WebSocket backend 'websockets' requires the 'websockets' package (>= 11.0). "
                "Install it with 'pip install websockets' or use '--ws oxi' / '--ws wsproto'."
            ) from exc
        try:
            from websockets.server import ServerProtocol  # noqa: F401
            from websockets.http11 import Request as _WSReq  # noqa: F401
            from websockets.frames import Opcode as _WSOp  # noqa: F401
        except ImportError as exc:
            ws_ver = getattr(websockets, "__version__", "unknown")
            raise RuntimeError(
                f"Installed 'websockets' (v{ws_ver}) does not provide the sans-I/O "
                "ServerProtocol API (requires websockets >= 11.0). Upgrade with "
                "'pip install -U websockets' or use '--ws oxi' / '--ws wsproto'."
            ) from exc
        return "websockets", websockets_handler

    if ":" in raw:
        mod_name, attr_name = raw.split(":", 1)
        mod_name = mod_name.strip()
        attr_name = attr_name.strip()
        if not mod_name or not attr_name:
            raise ValueError(
                f"Invalid custom WebSocket backend '{raw}'. Expected 'module:callable'."
            )
        cwd = os.getcwd()
        if cwd not in sys.path:
            sys.path.insert(0, cwd)
        try:
            mod = importlib.import_module(mod_name)
        except ImportError as exc:
            raise RuntimeError(
                f"Could not import custom WebSocket backend module '{mod_name}': {exc}"
            ) from exc
        handler = getattr(mod, attr_name, None)
        if handler is None or not inspect.iscoroutinefunction(handler):
            raise ValueError(
                f"Custom WebSocket backend '{raw}' must resolve to an 'async def' callable "
                "accepting (scope, reader, writer, app)."
            )
        return raw, handler

    raise ValueError(
        f"Unknown WebSocket backend '{raw}'. Valid options: "
        "oxi (default), wsproto, websockets, none, or 'module:callable'."
    )
