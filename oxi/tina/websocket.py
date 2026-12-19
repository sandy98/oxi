# -*- coding: utf-8 -*-

import asyncio
import json
import logging
import typing
from time import time
from uuid import uuid4

try:
    from tina import __version__ as tina_version
except Exception:
    from __init__ import __version__ as tina_version

logger = logging.getLogger("oxi.websocket")
logger.addHandler(logging.NullHandler())

CONNECTING = 0
CONNECTED = 1
DISCONNECTED = 2
RESPONSE = 3


class WSDisconnection(Exception):
    """Exception raised when a WebSocket client disconnects or the connection breaks.

    Attributes:
        code (int): WebSocket close status code (RFC 6455, e.g., ``1000`` for
            normal closure or ``1006`` for abnormal closure).
        reason (str): Optional human-readable close reason string.
    """

    def __init__(self, code: int = 1000, reason: typing.Optional[str] = None) -> None:
        """Initialize a ``WSDisconnection`` exception.

        Args:
            code (int): WebSocket close code. Defaults to ``1000``.
            reason (str | None): Optional close reason.
        """
        self.code = code
        self.reason = reason or ""


def _server_supports_asgi_ping(scope: dict) -> bool:
    """Return True when the ASGI server supports Oxi/TinA ``websocket.ping`` events.

    Standard ASGI 3.0 servers (Uvicorn, Hypercorn, Daphne) handle WebSocket
    ping/pong frames natively at the transport layer and reject non-standard
    ``websocket.ping`` send events. OxiServer and TinA expose custom ping/pong
    events via the ASGI ``send``/``receive`` channels.
    """
    if "_oxi_version" in scope:
        return True
    server_name = str(scope.get("server_name", ""))
    if server_name.startswith(("OxiServer", "TinA")):
        return True
    extensions = scope.get("extensions")
    if isinstance(extensions, dict) and "websocket.ping" in extensions:
        return True
    return False


class WebSocket:
    """Server-side ASGI 3.0 WebSocket connection wrapper passed to ``@app.websocket`` handlers.

    Manages ASGI WebSocket state transitions (``CONNECTING``, ``CONNECTED``,
    ``DISCONNECTED``, ``RESPONSE``) and provides high-level helpers for
    exchanging text, binary, and JSON frames across any compliant ASGI server
    (OxiServer, Uvicorn, Hypercorn, Daphne).

    Broken connections raise :class:`WSDisconnection`; all other application
    or protocol exceptions propagate cleanly to the ASGI server. No output is
    written to ``stdout``; optional diagnostics are emitted via the
    ``oxi.websocket`` Python logger.

    Attributes:
        name (str): Optional connection identifier (customizable by application code).
        username (str): Optional username metadata (useful in chat/presence apps).
        color (str): Optional UI color metadata.
        client_state (int): Current state of the remote client connection.
        application_state (int): Current state of the server side of the connection.
    """

    def __init__(
        self,
        scope: dict,
        receive: typing.Callable,
        send: typing.Callable,
        *,
        heartbeat_rate: typing.Optional[int] = None,
    ):
        """Initialize a ``WebSocket`` connection from ASGI primitives.

        Args:
            scope (dict): ASGI scope dictionary with ``scope["type"] == "websocket"``.
            receive (typing.Callable): ASGI receive coroutine.
            send (typing.Callable): ASGI send coroutine.
            heartbeat_rate (int | None): Number of app-level ``websocket.ping``
                frames sent per minute once accepted (interval is
                ``60 // heartbeat_rate`` seconds). When ``None`` (the default),
                heartbeats are automatically enabled at ``6`` pings/minute on
                servers supporting ``websocket.ping`` (OxiServer/TinA) and
                disabled (``0``) on standard ASGI 3.0 servers such as Uvicorn
                that handle ping/pong natively at the transport layer. Pass
                ``0`` to disable app-level heartbeats explicitly.
        """
        assert scope.get("type") == "websocket"
        self.name = "WebSocket"
        self.color = ""
        self.username = ""
        self._scope = scope
        self._receive = receive
        self._send = send
        if heartbeat_rate is None:
            self._heartbeat_rate = 6 if _server_supports_asgi_ping(scope) else 0
        else:
            self._heartbeat_rate = heartbeat_rate
        self._pings_sent = 0
        self._ping_time = 0.0
        self._pong_time = 0.0
        self._pings: dict[str, float] = {}
        self._pongs: dict[str, float] = {}
        self._roundtrips: dict[str, float] = {}
        self._heartbeat_task: typing.Optional[asyncio.Task] = None
        self.client_state = CONNECTING
        self.application_state = CONNECTING

    async def start_heartbeat(self) -> None:
        """Periodically send WebSocket ping frames while the connection remains open.

        Started automatically as a background task when :meth:`accept` succeeds
        and ``heartbeat_rate > 0``. Exits silently on task cancellation or
        connection closure.
        """
        if not self._heartbeat_rate or self._heartbeat_rate <= 0:
            return

        interval = max(1, 60 // self._heartbeat_rate)
        while True:
            try:
                await asyncio.sleep(interval)
                if self.application_state != CONNECTED or self.client_state != CONNECTED:
                    break
                await self.send_ping()
                if self.application_state != CONNECTED or self.client_state != CONNECTED:
                    break
            except (asyncio.CancelledError, WSDisconnection, OSError):
                break
            except Exception as exc:
                logger.debug("Stopping WebSocket heartbeat: %r", exc)
                break

    def _cancel_heartbeat(self) -> None:
        """Cancel the background heartbeat task if it is still running."""
        task = self._heartbeat_task
        self._heartbeat_task = None
        if task is not None and not task.done():
            try:
                current = asyncio.current_task()
            except RuntimeError:
                current = None
            if task is not current:
                task.cancel()

    async def receive(self) -> dict:
        """Receive the next raw ASGI WebSocket event.

        Returns:
            dict: Incoming ASGI event dictionary.

        Raises:
            RuntimeError: If called in an invalid connection state or if an
                unexpected ASGI message type is received.
            WSDisconnection: If the underlying socket breaks during receive.
        """
        if self.client_state == CONNECTING:
            try:
                message = await self._receive()
            except OSError as exc:
                self.client_state = DISCONNECTED
                self._cancel_heartbeat()
                raise WSDisconnection(code=1006) from exc
            message_type = message.get("type")
            if message_type != "websocket.connect":
                raise RuntimeError(
                    'Expected ASGI message "websocket.connect", '
                    f"but got {message_type!r}"
                )
            self.client_state = CONNECTED
            return message
        elif self.client_state == CONNECTED:
            try:
                message = await self._receive()
            except OSError as exc:
                self.client_state = DISCONNECTED
                self._cancel_heartbeat()
                raise WSDisconnection(code=1006) from exc
            message_type = message.get("type", "websocket.receive")
            if message_type not in {"websocket.receive", "websocket.disconnect", "websocket.ping", "websocket.pong"}:
                raise RuntimeError(
                    'Expected ASGI message "websocket.receive" or '
                    f'"websocket.disconnect" or "websocket.ping" or "websocket.pong", but got {message_type!r}'
                )
            if message_type == "websocket.disconnect":
                self.client_state = DISCONNECTED
                self._cancel_heartbeat()
            elif message_type == "websocket.ping":
                await self.send_pong(message)
            elif message_type == "websocket.pong":
                raw_bytes = message.get("bytes") or b""
                payload = raw_bytes.decode("utf-8", errors="replace") if isinstance(raw_bytes, bytes) else str(raw_bytes)
                if payload in self._pings:
                    start_time = self._pings[payload]
                    end_time = time()
                    self._pongs[payload] = end_time
                    self._roundtrips[payload] = end_time - start_time
                    logger.debug("WebSocket pong RTT for %s: %.4fs", payload, end_time - start_time)
            return message
        else:
            raise RuntimeError(
                'Cannot call "receive" once a disconnect message has been received.'
            )

    async def send(self, message: dict) -> None:
        """Send an ASGI WebSocket event, enforcing valid state transitions.

        Broken network writes (``OSError``) are translated to
        :class:`WSDisconnection` with code ``1006``. All other exceptions
        propagate untouched to the caller / ASGI server.

        Args:
            message (dict): Outgoing ASGI WebSocket event dictionary.

        Raises:
            RuntimeError: On invalid ASGI state transitions or message types.
            WSDisconnection: If the peer socket broke while sending.
        """
        if self.application_state == CONNECTING:
            message_type = message.get("type")
            if message_type not in {
                "websocket.accept",
                "websocket.close",
                "websocket.http.response.start",
            }:
                raise RuntimeError(
                    'Expected ASGI message "websocket.accept", '
                    '"websocket.close" or "websocket.http.response.start", '
                    f"but got {message_type!r}"
                )
            if message_type == "websocket.close":
                self.application_state = DISCONNECTED
            elif message_type == "websocket.http.response.start":
                self.application_state = RESPONSE
            else:
                self.application_state = CONNECTED
            try:
                await self._send(message)
            except OSError as exc:
                self.application_state = DISCONNECTED
                self._cancel_heartbeat()
                raise WSDisconnection(code=1006) from exc
        elif self.application_state == CONNECTED:
            message_type = message.get("type")
            if message_type not in {"websocket.send", "websocket.close", "websocket.ping", "websocket.pong"}:
                raise RuntimeError(
                    'Expected ASGI message "websocket.send", "websocket.close", '
                    f'"websocket.ping" or "websocket.pong", but got {message_type!r}'
                )
            if message_type == "websocket.close":
                self.application_state = DISCONNECTED
            try:
                await self._send(message)
            except OSError as exc:
                self.application_state = DISCONNECTED
                self._cancel_heartbeat()
                raise WSDisconnection(code=1006) from exc
        elif self.application_state == RESPONSE:
            message_type = message["type"]
            if message_type != "websocket.http.response.body":
                raise RuntimeError(
                    'Expected ASGI message "websocket.http.response.body", '
                    f"but got {message_type!r}"
                )
            if not message.get("more_body", False):
                self.application_state = DISCONNECTED
            try:
                await self._send(message)
            except OSError as exc:
                self.application_state = DISCONNECTED
                raise WSDisconnection(code=1006) from exc
        else:
            raise RuntimeError('Cannot call "send" once a close message has been sent.')

    async def accept(
        self,
        subprotocol: typing.Optional[str] = None,
        headers: typing.Optional[typing.Iterable[tuple[bytes, bytes]]] = None,
    ) -> None:
        """Complete the WebSocket handshake and optionally start the heartbeat task.

        Waits for the initial ``websocket.connect`` ASGI event if not already
        received, sends ``websocket.accept``, and starts :meth:`start_heartbeat`
        when ``heartbeat_rate > 0``.

        Args:
            subprotocol (str | None): Optional negotiated WebSocket subprotocol.
            headers (Iterable[tuple[bytes, bytes]] | None): Optional extra
                response headers to include in the handshake.
        """
        headers_list = list(headers) if headers is not None else []

        if self.client_state == CONNECTING:
            await self.receive()

        accept_event: dict[str, typing.Any] = {
            "type": "websocket.accept",
            "subprotocol": subprotocol,
            "headers": headers_list,
        }
        await self.send(accept_event)

        if self._heartbeat_rate and self._heartbeat_rate > 0:
            self._heartbeat_task = asyncio.create_task(self.start_heartbeat())

    def raise_disconnection(self, message: dict) -> None:
        """Raise :class:`WSDisconnection` if ``message`` is a ``websocket.disconnect`` event."""
        message_type = message.get("type")
        if message_type == "websocket.disconnect":
            self._cancel_heartbeat()
            raise WSDisconnection(message.get("code", 1000), message.get("reason", ""))

    async def receive_text(self) -> str:
        """Receive the next UTF-8 text message from the client.

        Returns an empty string ``""`` when a control frame (``ping``/``pong``)
        is received so caller loops can safely ``continue``.

        Returns:
            str: Text payload sent by the client, or ``""`` for ping/pong frames.

        Raises:
            RuntimeError: If :meth:`accept` has not been called yet.
            WSDisconnection: If the client disconnected.
        """
        if self.application_state != CONNECTED:
            raise RuntimeError(
                'WebSocket is not connected. Need to call "accept" first.'
            )
        message = await self.receive()
        msg_type = message.get("type")
        if msg_type in {"websocket.ping", "websocket.pong"}:
            return ""
        self.raise_disconnection(message)
        return typing.cast(str, message.get("text") or "")

    async def receive_bytes(self) -> bytes:
        """Receive the next binary frame from the client.

        Returns:
            bytes: Binary payload sent by the client, or ``b""`` for ping/pong frames.

        Raises:
            RuntimeError: If :meth:`accept` has not been called yet.
            WSDisconnection: If the client disconnected.
        """
        if self.application_state != CONNECTED:
            raise RuntimeError(
                'WebSocket is not connected. Need to call "accept" first.'
            )
        message = await self.receive()
        msg_type = message.get("type")
        if msg_type in {"websocket.ping", "websocket.pong"}:
            return b""
        self.raise_disconnection(message)
        return typing.cast(bytes, message.get("bytes") or b"")

    async def receive_json(self, mode: str = "text") -> typing.Any:
        """Receive and decode a JSON message from the client.

        Compatible with both standard ASGI 3.0 servers (where ``bytes`` may be
        present with value ``None`` on text frames) and OxiServer.

        Args:
            mode (str): Expected frame mode, either ``"text"`` or ``"binary"``.
                Defaults to ``"text"``.

        Returns:
            Any: Deserialized JSON object, ``{}`` on ping/pong frames, or ``""``
            if the payload is not valid JSON.

        Raises:
            RuntimeError: If ``mode`` is invalid or :meth:`accept` was not called.
            WSDisconnection: If the client disconnected.
        """
        if mode not in {"text", "binary"}:
            raise RuntimeError('The "mode" argument should be "text" or "binary".')
        if self.application_state != CONNECTED:
            raise RuntimeError(
                'WebSocket is not connected. Need to call "accept" first.'
            )
        message = await self.receive()
        msg_type = message.get("type")
        if msg_type in {"websocket.ping", "websocket.pong"}:
            return {}

        self.raise_disconnection(message)
        if not hasattr(message, "get"):
            return None

        raw_text = message.get("text")
        raw_bytes = message.get("bytes")
        if mode == "text":
            if raw_text is not None:
                text = raw_text
            elif raw_bytes is not None:
                text = raw_bytes.decode("utf-8")
            else:
                return None
        else:
            if raw_bytes is not None:
                text = raw_bytes.decode("utf-8")
            elif raw_text is not None:
                text = raw_text
            else:
                return None

        try:
            return json.loads(text)
        except (json.JSONDecodeError, ValueError):
            return ""

    async def send_text(self, data: str) -> None:
        """Send a UTF-8 text frame to the client.

        Args:
            data (str): Text message to transmit.
        """
        await self.send({"type": "websocket.send", "text": data})

    async def send_bytes(self, data: bytes) -> None:
        """Send a binary frame to the client.

        Args:
            data (bytes): Raw binary payload to transmit.
        """
        await self.send({"type": "websocket.send", "bytes": data})

    async def send_json(self, data: typing.Any, mode: str = "text") -> None:
        """Serialize ``data`` to compact UTF-8 JSON and send it to the client.

        Args:
            data (Any): JSON-serializable Python object.
            mode (str): Frame mode, ``"text"`` or ``"binary"``.
                Defaults to ``"text"``.

        Raises:
            RuntimeError: If ``mode`` is neither ``"text"`` nor ``"binary"``.
        """
        if mode not in {"text", "binary"}:
            raise RuntimeError('The "mode" argument should be "text" or "binary".')
        text = json.dumps(data, separators=(",", ":"), ensure_ascii=False)
        if mode == "text":
            await self.send({"type": "websocket.send", "text": text})
        else:
            await self.send({"type": "websocket.send", "bytes": text.encode("utf-8")})

    async def send_ping(self) -> None:
        """Send a WebSocket ``ping`` control frame with a unique payload and record its timestamp."""
        if not self._pings_sent:
            logger.debug("Starting WebSocket heartbeat for %s.", self.name)
        self._pings_sent += 1
        self._ping_time = time()
        payload = uuid4().hex.encode("utf-8")
        if len(self._pings) > 10:
            self._pings.clear()
            self._pongs.clear()
            self._roundtrips.clear()
        self._pings[payload.decode("utf-8")] = self._ping_time
        await self.send({"type": "websocket.ping", "bytes": payload})

    async def send_pong(self, message: dict) -> None:
        """Reply to a client ``ping`` frame with a matching ``pong`` frame.

        Args:
            message (dict): Incoming ``websocket.ping`` ASGI event dictionary.
        """
        payload = message.get("bytes", b"") if hasattr(message, "get") else b""
        await self.send({"type": "websocket.pong", "bytes": payload or b""})

    async def close(self, code: int = 1000, reason: typing.Optional[str] = None) -> None:
        """Close the WebSocket connection cleanly.

        Cancels any active background heartbeat task and sends a
        ``websocket.close`` frame if the connection has not already been closed.

        Args:
            code (int): RFC 6455 close status code. Defaults to ``1000``
                (Normal Closure).
            reason (str | None): Optional human-readable close reason.
        """
        self._cancel_heartbeat()
        if self.application_state == DISCONNECTED:
            return
        close_event: dict[str, typing.Any] = {"type": "websocket.close", "code": code}
        if reason:
            close_event["reason"] = reason
        try:
            await self.send(close_event)
        except WSDisconnection:
            pass
        finally:
            self.application_state = DISCONNECTED

    @property
    def closed(self) -> bool:
        """bool: ``True`` if either the server or client side of the socket is disconnected."""
        return self.application_state == DISCONNECTED or self.client_state == DISCONNECTED
