# Real-Time: WebSockets & Server-Sent Events (SSE)

`OxiApp` ships with first-class, decorator-driven support for both bidirectional **WebSockets** (`@app.websocket`) and unidirectional **Server-Sent Events** (`@app.sse`), with zero third-party dependencies.

---

## WebSockets (`@app.websocket`)

Decorate an `async def` coroutine with `@app.websocket(path)` to register a WebSocket endpoint. When a client upgrades to WebSocket at that path, `OxiApp` instantiates a `WebSocket` object (`oxi.tina.websocket.WebSocket`) and passes it to your handler.

### Quick Echo Server

```python
from datetime import datetime
from oxi.oxiapp import OxiApp
from oxi.tina.websocket import WebSocket, WSDisconnection

app = OxiApp("Echo Service")

@app.websocket("/echo")
async def echo(ws: WebSocket):
    await ws.accept()
    try:
        while True:
            data = await ws.receive_text()
            if not data:
                # Ping/pong control frames return "" so loops can simply continue
                continue
            now = datetime.now().strftime("%H:%M:%S")
            await ws.send_text(f"{data} [received {now}]")
    except WSDisconnection:
        pass
```

### The `WebSocket` Lifecycle & API

1. **Accept the handshake**: Call `await ws.accept(subprotocol=None, headers=None)` before sending or receiving data. Accepting automatically starts a background **ping/pong heartbeat** task (default: 6 pings per minute, i.e., one ping every 10 seconds) that detects dead peers and tracks round-trip latency.
2. **Receive messages**:
   - `await ws.receive_text() -> str` — Receives a UTF-8 text frame (returns `""` on ping/pong control frames).
   - `await ws.receive_bytes() -> bytes` — Receives a binary frame (returns `b""` on ping/pong control frames).
   - `await ws.receive_json(mode="text") -> Any` — Receives and parses JSON from text or binary frames (returns `{}` on ping/pong frames).
3. **Send messages**:
   - `await ws.send_text(data: str)`
   - `await ws.send_bytes(data: bytes)`
   - `await ws.send_json(data: Any, mode="text")`
4. **Disconnect handling & cleanup**:
   - When the client disconnects, `receive_*()` raises `WSDisconnection(code, reason)`.
   - Call `await ws.close(code=1000, reason=None)` to initiate closure from the server.
   - Check `ws.closed` or `ws.application_state == CONNECTED` before broadcasting.

```{tip}
Because `WebSocket` automatically responds to `ping`/`pong` control frames inside `receive_text()`, `receive_bytes()`, and `receive_json()`, those methods return empty values (`""`, `b""`, `{}`) when a control frame arrives. Always guard with `if not data: continue` in your receive loop.
```

### Multi-Client Broadcast Chatroom Pattern

Every `WebSocket` instance includes convenient metadata attributes (`ws.name`, `ws.username`, `ws.color`) that make chat and presence systems clean to write:

```python
from oxi.oxiapp import OxiApp
from oxi.tina.websocket import WebSocket, WSDisconnection, CONNECTED

app = OxiApp("Chatroom")
connections: list[WebSocket] = []

async def broadcast(payload: dict):
    stale = []
    for conn in connections:
        if conn.application_state == CONNECTED:
            try:
                await conn.send_json(payload)
            except Exception:
                stale.append(conn)
        else:
            stale.append(conn)
    for conn in stale:
        if conn in connections:
            connections.remove(conn)

@app.websocket("/chat")
async def chat(ws: WebSocket):
    await ws.accept()
    connections.append(ws)
    try:
        while True:
            msg = await ws.receive_json()
            if not isinstance(msg, dict) or not msg.get("type"):
                continue
            if msg["type"] == "register":
                ws.username = msg.get("user", "Anonymous")
                await broadcast({"type": "system", "text": f"{ws.username} joined"})
            elif msg["type"] == "chat":
                await broadcast({
                    "type": "chat",
                    "user": ws.username or "Anonymous",
                    "text": msg.get("text", ""),
                })
    except WSDisconnection:
        pass
    finally:
        if ws in connections:
            connections.remove(ws)
```

### Browser WebSocket Client

```javascript
const protocol = location.protocol === "https:" ? "wss:" : "ws:";
const ws = new WebSocket(`${protocol}//${location.host}/echo`);

ws.onopen = () => ws.send("Hello OxiApp!");
ws.onmessage = (event) => console.log("Server:", event.data);
```

### Pluggable Server WebSocket Backends (`--ws`)

By default, all three OxiServer engines (C++, Julia, and Python) use Oxi's built-in, zero-dependency RFC 6455 engine (`--ws oxi`). Following Oxi's *"Batteries Included, Zero Lock-In"* philosophy, you can swap the server's WebSocket backend at any time via `--ws`, `OXI_WS_BACKEND`, or `"ws_backend"` in `config.json`:

| Backend | Description |
| :--- | :--- |
| `oxi` *(default, alias `native`)* | Built-in RFC 6455 engine (fragmentation, large payloads, automatic Ping/Pong, close codes/reasons, zero dependencies). |
| `wsproto` | Uses the sans-I/O [`wsproto`](https://python-hyper.org/projects/wsproto/) state machine (enables `permessage-deflate` compression when negotiated). |
| `websockets` | Uses [`websockets`](https://websockets.readthedocs.io/) `>= 11.0` sans-I/O `ServerProtocol`. |
| `none` | Disables WebSocket upgrades (responds with HTTP `403 Forbidden`). |
| `module:callable` | Loads your own `async def handler(scope, reader, writer, app)` coroutine. |

```bash
# Built-in RFC 6455 engine (default)
oxiserver app:app

# Swap to wsproto across C++, Julia, or Python engines
oxiserver app:app --ws wsproto

# Disable WebSockets on an HTTP-only deployment
oxiserver app:app --ws none

# Load a custom async WebSocket handler
oxiserver app:app --ws my_ws:custom_handler
```

---

## Server-Sent Events (`@app.sse`)

For server-to-client push streams (live clocks, progress bars, stock tickers, activity feeds, AI token streams), decorate an **asynchronous generator** (`async def` using `yield`) with `@app.sse(path)`.

`OxiApp` automatically configures the HTTP response with:

- `Content-Type: text/event-stream`
- `Cache-Control: no-cache`
- `X-Accel-Buffering: no` (disables reverse-proxy buffering)

### Live Clock Stream Example

```python
import asyncio
import time
from oxi.oxiapp import OxiApp

app = OxiApp("Live Clock")

@app.sse("/events/clock")
async def clock_stream():
    while True:
        yield f"event: timeinfo\ndata: {time.strftime('%X')}\n\n"
        await asyncio.sleep(1)

@app.get("/")
async def index():
    return """
    <!DOCTYPE html>
    <html>
    <body>
        <h1 id="clock">Waiting for server time...</h1>
        <script>
            const source = new EventSource("/events/clock");
            source.addEventListener("timeinfo", (e) => {
                document.getElementById("clock").textContent = "Server time: " + e.data;
            });
            window.addEventListener("beforeunload", () => source.close());
        </script>
    </body>
    </html>
    """
```

### SSE Wire Format & Stream Lifecycle

- **Standard event format**: Each SSE message ends with a blank line (`\n\n`).
  - Named event: `f"event: update\ndata: {json.dumps(payload)}\n\n"` (listened to via `source.addEventListener("update", ...)`).
  - Default message: `f"data: {text}\n\n"` (listened to via `source.onmessage = ...`).
- **Closing a finite stream**: Yield an empty string (`""`) or empty bytes (`b""`) — or let the generator return — to terminate the HTTP response cleanly (`more_body: False`).
- **Client disconnects**: If the client closes the connection mid-stream, `OxiApp` signals the generator and invokes `await gen.aclose()`, allowing any `try ... finally` block in your generator to release resources (such as unsubscribing from a queue).

```python
@app.sse("/events/progress")
async def progress_stream():
    try:
        for pct in range(0, 101, 20):
            yield f"event: progress\ndata: {pct}\n\n"
            await asyncio.sleep(0.5)
        yield ""  # Cleanly finish the stream
    finally:
        print("Client disconnected or stream finished.")
```

```{note}
Any regular `@app.get` handler that returns an asynchronous generator is also automatically streamed as `text/event-stream`, while `@app.sse(path)` provides a dedicated, readable route registration specifically for SSE endpoints.
```
