#-*- coding: utf_8  -*-

import typing, json, asyncio
from time import time, strftime
from uuid import uuid4
try:
    from tina import __version__ as tina_version
except:
    from __init__ import __version__ as tina_version
       
CONNECTING = 0
CONNECTED = 1
DISCONNECTED = 2
RESPONSE = 3

class WSDisconnection(Exception):
    """Exception raised when a WebSocket client disconnects.

    Attributes:
        code (int): WebSocket close status code (RFC 6455, e.g., ``1000`` for
            normal closure or ``1006`` for abnormal closure).
        reason (str): Optional human-readable close reason string.
    """
    def __init__(self, code: int = 1000, reason= None) -> None:
        """Initialize a ``WSDisconnection`` exception.

        Args:
            code (int): WebSocket close code. Defaults to ``1000``.
            reason (str | None): Optional close reason.
        """
        self.code = code
        self.reason = reason or ""

class WebSocket:
    """Server-side ASGI WebSocket connection wrapper passed to ``@app.websocket`` handlers.

    Manages ASGI WebSocket state transitions (``CONNECTING``, ``CONNECTED``,
    ``DISCONNECTED``, ``RESPONSE``), automatic ping/pong heartbeats, and
    high-level helpers for exchanging text, binary, and JSON frames.

    Attributes:
        name (str): Optional connection identifier (customizable by application code).
        username (str): Optional username metadata (useful in chat/presence apps).
        color (str): Optional UI color metadata.
        client_state (int): Current state of the remote client connection.
        application_state (int): Current state of the server side of the connection.
    """

    def __init__(self, scope: dict, receive: typing.Callable, send: typing.Callable, *, heartbeat_rate = 6):
        """Initialize a ``WebSocket`` connection from ASGI primitives.

        Args:
            scope (dict): ASGI scope dictionary with ``scope["type"] == "websocket"``.
            receive (typing.Callable): ASGI receive coroutine.
            send (typing.Callable): ASGI send coroutine.
            heartbeat_rate (int): Number of ping frames sent per minute once
                accepted (interval is ``60 // heartbeat_rate`` seconds).
                Defaults to ``6`` (one ping every 10 seconds).
        """
        assert scope.get("type") == "websocket"
        self.name = "WebSocket"
        self.color = ""
        self.username = ""
        self._scope = scope
        self._receive = receive
        self._send = send
        self._heartbeat_rate  = heartbeat_rate
        self._pings_sent = 0
        self._ping_time = 0
        self._pong_time = 0
        self._pings = {}
        self._pongs = {}
        self._roundtrips = {}
        self._heartbeat_task: typing.Optional[asyncio.Task] = None
        self.client_state = CONNECTING
        self.application_state = CONNECTING

    async def start_heartbeat(self):
        """Periodically send WebSocket ping frames while the connection remains open.

        Started automatically as a background task when :meth:`accept` succeeds.
        Stops cleanly on task cancellation or disconnection, and closes the
        socket if sending a ping fails.
        """
        async def do_heartbeating(interval: int):
            while True:
                try:
                    await asyncio.sleep(interval)
                    if self.application_state != CONNECTED or self.client_state != CONNECTED:
                        break
                    await self.send_ping()
                    if self.application_state != CONNECTED or self.client_state != CONNECTED:
                        break
                except asyncio.CancelledError:
                    break
                except Exception:
                    if not self.closed:
                        try:
                            await self.close()
                        except Exception:
                            pass
                    break

        heartbeat_interval = 60 // self._heartbeat_rate
        await do_heartbeating(heartbeat_interval)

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
        """
        Receive ASGI websocket messages.
        """
        if self.client_state == CONNECTING:
            message = await self._receive()
            message_type = message.get("type")
            if message_type != "websocket.connect":
                raise RuntimeError(
                    'Expected ASGI message "websocket.connect", '
                    f"but got {message_type!r}"
                )
            self.client_state = CONNECTED
            return message
        elif self.client_state == CONNECTED:
            message = await self._receive()
            message_type = message.get("type", "websocket.receive")
            if message_type not in {"websocket.receive", "websocket.disconnect", "websocket.ping", "websocket.pong"}:
                raise RuntimeError(
                    'Expected ASGI message "websocket.receive" or '
                    f'"websocket.disconnect" or "websocket.ping" or "websocket.pong", but got {message_type!r}'
                )
            if message_type == "websocket.disconnect":
                self.client_state = DISCONNECTED
            elif message_type == "websocket.ping":
                await self.send_pong(message)
            elif message_type =="websocket.pong":
                payload = message.get('bytes').decode('utf_8')
                if payload in self._pings.keys():
                    start_time = self._pings.get(payload)
                    end_time = time()
                    self._pongs[payload] = end_time
                    roundtrip_time = end_time - start_time
                    self._roundtrips[payload] = roundtrip_time
                    # print(f"Roundtrip time for ping-pong '{payload}' is: {roundtrip_time} secs.") 
            return message
        else:
            raise RuntimeError(
                'Cannot call "receive" once a disconnect message has been received.'
            )

    async def send(self, message: dict) -> None:
        """
        Send ASGI websocket messages, ensuring valid state transitions.
        """
        if self.application_state == CONNECTING:
            message_type = message.get("type")
            if message_type not in {
                "websocket.accept",
                "websocket.close",
                "websocket.http.response.start",
            }:
                raise RuntimeError(
                    'Expected ASGI message "websocket.accept",'
                    '"websocket.close" or "websocket.http.response.start",'
                    f"but got {message_type!r}"
                )
            if message_type == "websocket.close":
                self.application_state = DISCONNECTED
            elif message_type == "websocket.http.response.start":
                self.application_state = RESPONSE
            else:
                self.application_state = CONNECTED
                # await self.start_heartbeat()
            await self._send(message)
        elif self.application_state == CONNECTED:
            message_type = message.get("type")
            if message_type not in {"websocket.send", "websocket.close", "websocket.ping", "websocket.pong"}:
                raise RuntimeError(
                    'Expected ASGI message "websocket.send" or "websocket.close" or "websocket.ping" or "websocket.pong"'
                    f"but got {message_type!r}"
                )
            if message_type == "websocket.close":
                self.application_state = DISCONNECTED
            try:
                await self._send(message)
            except OSError:
                self.application_state = DISCONNECTED
                raise WSDisconnection(code=1006)
            except Exception as exc:
                self.application_state = DISCONNECTED
                print(f"Exception inf {__file__}, line 115: {repr(exc)}")
        elif self.application_state == RESPONSE:
            message_type = message["type"]
            if message_type != "websocket.http.response.body":
                raise RuntimeError(
                    'Expected ASGI message "websocket.http.response.body", '
                    f"but got {message_type!r}"
                )
            if not message.get("more_body", False):
                self.application_state = DISCONNECTED
            await self._send(message)
        else:
            print(f"""{RuntimeError('Cannot call "send" once a close message has been sent.')}""")
            raise RuntimeError('Cannot call "send" once a close message has been sent.')

    async def accept(
        self,
        subprotocol= None,
        # headers: typing.Iterable[tuple[bytes, bytes]] | None = None,
        headers = None,
    ) -> None:
        """Complete the WebSocket handshake and start the background heartbeat task.

        Waits for the initial ``websocket.connect`` ASGI event if not already
        received, sends ``websocket.accept``, and schedules :meth:`start_heartbeat`.

        Args:
            subprotocol (str | None): Optional negotiated WebSocket subprotocol.
            headers (Iterable[tuple[bytes, bytes]] | None): Optional extra
                response headers to include in the handshake.
        """
        headers = headers or []

        if self.client_state == CONNECTING:
            # If we haven't yet seen the 'connect' message, then wait for it first.
            recvd = await self.receive()
            print(f"Received: {repr(recvd)}")
        await self.send(
            {"type": "websocket.accept", "subprotocol": subprotocol, "headers": headers}
        )
        try:
            self._heartbeat_task = asyncio.create_task(self.start_heartbeat())
        except Exception as exc:
            print(f"Exception {exc} happened in heartbeat coroutine.")

    def raise_disconnection(self, message: dict) -> None:
        message_type = message.get("type")
        if not message_type:
            return
        if message_type == "websocket.disconnect":
            # self.application_state = DISCONNECTED
            self._cancel_heartbeat()
            raise WSDisconnection(message.get("code", 1000), message.get("reason", ''))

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
        if msg_type== "websocket.ping" or msg_type == "websocket.pong":
            return ''
        self.raise_disconnection(message)
        # if self.application_state == DISCONNECTED:
        #     return ''
        return typing.cast(str, message.get("text"))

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
        if msg_type== "websocket.ping" or msg_type == "websocket.pong":
            return b''
        self.raise_disconnection(message)
        return typing.cast(bytes, message.get("bytes"))

    async def receive_json(self, mode: str = "text") -> typing.Any:
        """Receive and decode a JSON message from the client.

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
        if msg_type== "websocket.ping" or msg_type == "websocket.pong":
            return {}

        self.raise_disconnection(message)
        if not hasattr(message, 'get'):
            return
        keys = message.keys()
        if 'bytes' in keys:
            text = message.get('bytes', b'').decode('utf_8')
        elif 'text' in keys:
            text = message.get('text', '')
        else:
            return
        
        try:
            jsontxt = json.loads(text)
        except:
            jsontxt = ''
        return jsontxt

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
            await self.send({"type": "websocket.send", "bytes": text.encode("utf_8")})

    async def send_ping(self):
        """Send a WebSocket ``ping`` control frame with a unique payload and record its timestamp."""
        # await asyncio.sleep(0.1)
        if not self._pings_sent:
            print("\nStarting hearbeat.")
            print()
        self._pings_sent += 1
        self._ping_time = time()
        payload = uuid4().hex.encode('utf_8')
        # payload = b''
        # print(f"Sending ping number {self._pings_sent} at {strftime('%X')} with payload: '{payload.decode()}'")
        if len(self._pings) > 10:
            self._pings = {}
            self._pongs = {}
            self._roundtrips = {}
        self._pings[payload.decode('utf_8')] = time()    
        try:
            await self.send({"type": "websocket.ping", "bytes": payload})
        except asyncio.CancelledError:
            raise
        except Exception:
            if not self.closed:
                try:
                    await self.close()
                except Exception:
                    pass
    
    async def send_pong(self, message):
        """Reply to a client ``ping`` frame with a matching ``pong`` frame.

        Args:
            message (dict): Incoming ``websocket.ping`` ASGI event dictionary.
        """
        if hasattr(message, 'get'):
            payload = message.get('bytes', b'')
        else:
            payload = b''
        await self.send({"type": "websocket.pong", "bytes": payload})

    # async def close(self, code: int = 1000, reason: str | None = None) -> None:
    async def close(self, code: int = 1000, reason= None) -> None:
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
        try:
            await self.send(
                {"type": "websocket.close", "code": code, "reason": reason or ""}
            )
        finally:
            self.application_state = DISCONNECTED

    @property
    def closed(self):
        """bool: ``True`` if either the server or client side of the socket is disconnected."""
        return self.application_state == DISCONNECTED or self.client_state == DISCONNECTED