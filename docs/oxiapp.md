# OxiApp Framework

`OxiApp` is a fast, lightweight, batteries-included ASGI 3.0 micro-framework for Python. Built on top of **TinA** (`TinApp` — *Tiny Asynchronous*) and inspired by Bottle and Flask, `OxiApp` gives you an expressive decorator-based API while embracing modern `async`/`await`, WebSockets, Server-Sent Events (SSE), built-in SQLite sessions, form & file upload parsing, and seamless WSGI/ASGI composition.

Because `OxiApp` inherits from `TinApp` (`oxi.tina.tinapp.TinApp`), every routing decorator, session helper, cookie helper, form parser, and real-time primitive defined on `TinApp` is directly available on every `OxiApp` instance.

---

## Creating an Application

Instantiate `OxiApp` with an optional human-readable name (and an optional initial `state` dictionary):

```python
from oxi.oxiapp import OxiApp

app = OxiApp("My Awesome App")

@app.get("/")
async def index():
    return f"<h1>Welcome to {app.name} (Oxi v{app.version})</h1>"
```

Run it on any OxiServer engine without changing your code:

```bash
oxiserver app:app            # Auto-selects C++ engine if built, otherwise Python
oxiserver app:app --python   # Pure Python asyncio engine
oxiserver app:app --julia    # Julia engine with Unix socket IPC
```

---

## HTTP Routing Decorators

`OxiApp` provides dedicated decorators for all standard HTTP methods plus a general-purpose `@app.route` decorator:

| Decorator | HTTP Method(s) | Default `content_type` |
| :--- | :--- | :--- |
| `@app.get(path, ...)` | `GET` | `text/html; charset=utf-8` |
| `@app.post(path, ...)` | `POST` | `text/html; charset=utf-8` |
| `@app.put(path, ...)` | `PUT` | `text/html; charset=utf-8` |
| `@app.patch(path, ...)` | `PATCH` | `text/html; charset=utf-8` |
| `@app.delete(path, ...)` | `DELETE` | `text/html; charset=utf-8` |
| `@app.head(path, ...)` | `HEAD` | `text/plain; charset=utf-8` |
| `@app.route(path, methods=[...], ...)` | Any list of methods | `text/html; charset=utf-8` |

Every HTTP routing decorator also accepts:

- `content_type`: Sets the response `Content-Type` header (e.g., `"application/json"`, `"text/plain"`, `"image/jpeg"`).
- `content_disposition`: Sets the `Content-Disposition` header (defaults to `"inline"`; set to `'attachment; filename="report.csv"'` to trigger a file download).

### RESTful & Multi-Method Example

```python
import json
from oxi.oxiapp import OxiApp
from oxi.tina.tinapp import TinAException

app = OxiApp("Books API")
BOOKS = {1: {"id": 1, "title": "The Art of ASGI"}}

@app.get("/books", content_type="application/json")
async def list_books():
    return json.dumps(list(BOOKS.values()))

@app.post("/books", content_type="application/json")
async def create_book():
    title = app.form.get("title")
    if not title:
        raise TinAException(400)
    new_id = max(BOOKS, default=0) + 1
    BOOKS[new_id] = {"id": new_id, "title": title}
    return json.dumps(BOOKS[new_id])

@app.put("/books/<book_id:int>", content_type="application/json")
@app.patch("/books/<book_id:int>", content_type="application/json")
async def update_book(book_id: int):
    if book_id not in BOOKS:
        raise TinAException(404)
    BOOKS[book_id]["title"] = app.form.get("title", BOOKS[book_id]["title"])
    return json.dumps(BOOKS[book_id])

@app.delete("/books/<book_id:int>")
async def delete_book(book_id: int):
    if book_id not in BOOKS:
        raise TinAException(404)
    del BOOKS[book_id]
    await app.nocontent()
    return b""

@app.route("/contact", methods=["GET", "POST"])
async def contact():
    if app.method == "post":
        return f"Thanks for reaching out, {app.form.get('name', 'friend')}!"
    return '<form method="POST"><input name="name"><button>Send</button></form>'
```

### Sync and Async Handlers

Route handlers can be either `async def` coroutines or regular synchronous `def` functions. Synchronous handlers are automatically offloaded to a worker thread via `asyncio.to_thread()` so they do not block the event loop:

```python
@app.get("/sync-compute/<n:int>", content_type="text/plain")
def factorial(n: int):
    import math
    return str(math.factorial(n))
```

### Supported Return Values & File Downloads

Handlers may return `str`, `bytes`, `int`, `float`, or a `list`/`tuple` of chunks (streamed sequentially). Use `content_type` and `content_disposition` to serve binary files or downloads directly:

```python
@app.get("/download/photo", content_type="image/jpeg", content_disposition='attachment; filename="photo.jpg"')
def download_photo():
    with open("static/img/photo.jpg", "rb") as fp:
        return fp.read()
```

---

## Dynamic URLs & Path Parameters

### Explicit Placeholders

Define dynamic URL segments with `<name>` or typed placeholders `<name:type>` (supported types: `str`, `int`, `float`). You can stack multiple decorators on a single handler to support optional segments:

```python
@app.get("/hello")
@app.get("/hello/<name:str>")
async def hello(name: str = "Stranger"):
    return f"<h1>Hello, {name}!</h1>"

@app.get("/sum/<a:int>/<b:float>", content_type="text/plain")
async def add(a: int, b: float):
    return f"{a + b:.2f}"
```

Trailing slashes are normalized automatically (e.g. `/hello/` matches `/hello`).

### Automatic Signature Inference

If a route path contains **no** `<...>` placeholders, `Route` automatically inspects the handler's function signature and appends `/<param>` segments for its parameters:

```python
@app.get("/circle_area", content_type="text/plain")
def circle_area(r: float):
    import math
    return f"{math.pi * r * r:.2f}"
# Matches GET /circle_area/10.5 -> "346.36"
```

When a parameter has a default value (e.g., `async def teams(id: int = 0)`), both `/teams` (exact path match) and `/teams/1` (parameterized match) resolve to the same handler.

---

## Redirects, Status Responses & Error Handling

### Redirects and `204 No Content`

`OxiApp` provides response helpers that automatically flush any queued `Set-Cookie` headers:

- `await app.redirect(where)` — Sends an HTTP `303 See Other` redirect to `where`.
- `await app.reload(what)` — Sends an HTTP `303 See Other` redirect to reload `what`.
- `await app.nocontent()` — Sends an HTTP `204 No Content` response.

```python
@app.get("/old-home")
async def old_home():
    await app.redirect("/")
    return b""
```

### Raising `TinAException`

Raise `TinAException(status_code)` anywhere inside a route handler to immediately abort processing and send a styled HTML error page with the matching HTTP status code and reason phrase:

```python
from oxi.tina.tinapp import TinAException

@app.get("/secret")
async def secret():
    raise TinAException(403)
```

### Custom Error Pages with `app.error()`

You can also invoke `app.error(code=404, msg="")` directly from any route handler. The HTTP reason phrase is derived automatically via Python's `http.HTTPStatus` (and any unknown or non-standard status code is safely normalized to `400 Bad Request`), while `scope` and `send` are read automatically from the active request context:

```python
@app.get("/fail")
async def fail():
    await app.error(400, "Missing required parameter 'token'.")
    return b""
```

Unhandled exceptions raised inside route handlers are caught automatically and returned as HTTP `500` responses.

---

## Lifespan Hooks

`OxiApp` natively implements the ASGI Lifespan protocol. Register startup and shutdown hooks (either `async def` or regular `def`) using `@app.on_startup` and `@app.on_shutdown`:

```python
@app.on_startup
async def connect_db():
    print("🚀 Connecting to database...")
    # app.private_state["db"] = await db.connect()

@app.on_shutdown
async def disconnect_db():
    print("🔌 Closing database connection...")
    # await app.private_state["db"].disconnect()
```

Under OxiServer's C++, Julia, and Python engines:

- Startup hooks run **before** the server begins accepting client connections.
- If a startup hook raises an exception, `OxiApp` sends `lifespan.startup.failed` and the server exits cleanly with code `1`, preventing traffic from hitting a broken instance.
- Shutdown hooks are guaranteed to run on graceful termination (`Ctrl+C` / `SIGTERM`).

---

## Mounting Sub-Applications

Compose complex applications by mounting other ASGI or WSGI applications (such as Flask, FastAPI, Starlette, or another `OxiApp`) under a path prefix:

```python
from flask import Flask
from oxi.oxiapp import OxiApp

app = OxiApp("Main App")

@app.get("/")
async def home():
    return '<h1>Home</h1><p><a href="/flask">Visit Flask App</a></p>'

flask_app = Flask(__name__)

@flask_app.route("/")
def flask_index():
    return "Hello from Flask!"

@flask_app.route("/status")
def flask_status():
    return {"engine": "OxiServer", "framework": "Flask"}

# Mounts Flask at /flask (and automatically exposes its secondary routes like /status)
app.mount(flask_app, mounted_path="/flask", src_path="/")
```

WSGI callables are detected and adapted to ASGI automatically. When `src_path == "/"` (the default), `OxiApp.mount()` also discovers and mounts non-conflicting secondary routes from mounted `OxiApp` and Flask apps.

---

## Chaining a Fallback Application (`set_next`)

While `app.mount()` binds a sub-application to a specific URL prefix, `app.set_next(fallback_app)` sets the **next** application in the fallback chain: if no route in `app` matches an incoming request, control is delegated to the fallback app (WSGI callables are automatically adapted).

A common pattern is chaining `oxi.static.static_app` so static assets and CGI/PHP scripts are served even when running exclusively on the pure Python engine:

```python
from oxi.oxiapp import OxiApp
from oxi.static import static_app

app = OxiApp("Oxi Demo App")
app.set_next(static_app)
```

```{note}
You will also see `app.next = static_app` in some examples for pure ASGI callables; calling `app.set_next(...)` is recommended because it works uniformly for both ASGI and WSGI callables.
```

---

## Route Introspection

`OxiApp` exposes convenient read-only properties for inspecting registered routes at runtime:

- `app.routes`, `app.ws_routes`, `app.sse_routes` — Underlying route collections.
- `app.get_routes`, `app.post_routes`, `app.put_routes`, `app.patch_routes`, `app.delete_routes`, `app.head_routes` — Routes filtered by HTTP method.
- `app.paths` — List of registered URL path templates.
- `app.functions` — List of registered handler function names.
- `app.patterns` — List of compiled regex pattern strings.
- `app.routes_info` — List of `(function_name, path, pattern_str)` tuples.
- `app.links_list()` — Generates a quick HTML list of `<a href="...">` links for every registered route.

---

## Next Steps

- Build live interactive endpoints with {doc}`Real-Time: WebSockets & SSE <realtime>`.
- Handle form submissions, file uploads, SQLite sessions, cookies, flash messages, and authentication in {doc}`Forms, Sessions, Cookies & Auth <forms_sessions>`.
- Browse every method and signature in the {doc}`API Reference <api>`.
