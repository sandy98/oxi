# Forms, Sessions, Cookies, Auth & Templating

`OxiApp` uses Python's `contextvars.ContextVar` to provide clean, Bottle/Flask-style access to per-request state directly on the `app` instance (`app.form`, `app.forms`, `app.session`, `app.scope`, `app.method`, `app.path`) while keeping every concurrent `async` request completely isolated.

---

## Request Context Properties

Inside any route handler, the following request-scoped properties are populated automatically:

| Property | Type | Description |
| :--- | :--- | :--- |
| `app.method` | `str` | Lowercase HTTP method (e.g., `"get"`, `"post"`). |
| `app.path` | `str` | Normalized request URL path. |
| `app.req_type` | `str` | ASGI scope type (`"http"` or `"websocket"`). |
| `app.scope` | `dict` | Raw ASGI `scope` dictionary (client IP, headers, query string, protocol, etc.). |
| `app.receive` | `Callable` | ASGI `receive` coroutine. |
| `app.send` | `Callable` | ASGI `send` coroutine. |
| `app.form` | `dict` | Merged query string + parsed body fields (or first uploaded file for multipart). |
| `app.forms` | `list[dict]` | All parsed form parts (essential for `multipart/form-data` uploads). |
| `app.files` | `list[dict]` | Subset of `app.forms` containing only uploaded file parts with a non-empty `"filename"`. |
| `app.session` | `SmartDict` | Persistent SQLite-backed session dictionary for the current client. |
| `app.session_id` | `str` | Hex session token from the `session_id` cookie. |

### Reading Request Headers

Access HTTP request headers from `app.scope` using `TinaHandler.get_request_header()` (case-insensitive) or directly from the ASGI `headers` list:

```python
from oxi.tina.tinaserver import TinaHandler

@app.get("/whoami", content_type="text/plain")
async def whoami():
    user_agent = TinaHandler.get_request_header(app.scope, "user-agent")
    return f"User-Agent: {user_agent.decode('utf-8') if user_agent else 'unknown'}"
```

---

## Form & File Upload Handling (`app.form` and `app.forms`)

`OxiApp` automatically parses incoming query parameters and request bodies before invoking your route handler, supporting three encodings out of the box:

1. **Query strings** (`GET`, `DELETE`, `HEAD`, and URLs with `?key=val` on any method)
2. **`application/x-www-form-urlencoded`** (`POST`, `PUT`, `PATCH`)
3. **`application/json`** (`POST`, `PUT`, `PATCH`)
4. **`multipart/form-data`** (`POST`, `PUT`, `PATCH` — including binary file uploads)

### URL-Encoded Forms, Query Strings & JSON (`app.form`)

For query strings, `application/x-www-form-urlencoded`, and `application/json`, `app.form` is a flat Python `dict` combining URL query parameters with the parsed body payload:

```python
import json
from oxi.oxiapp import OxiApp

app = OxiApp("Form Demo")

# GET /search?q=asgi&page=2
@app.get("/search", content_type="application/json")
async def search():
    query = app.form.get("q", "")
    page = int(app.form.get("page", 1))
    return json.dumps({"query": query, "page": page})

# Works identically for application/x-www-form-urlencoded AND application/json POST bodies
@app.post("/subscribe", content_type="application/json")
async def subscribe():
    email = app.form.get("email", "").strip()
    return json.dumps({"subscribed": bool(email), "email": email})
```

### Multipart Forms & File Uploads (`app.forms` and `app.files`)

When a client submits a `multipart/form-data` form (such as an HTML form with `<input type="file">`), `OxiApp` parses every part into `app.forms` and populates `app.files` with all uploaded file parts (those with a non-empty `"filename"`):

- `app.files` is a `list[dict]` of uploaded files only (empty `[]` on non-multipart requests or when optional `<input type="file">` fields are left blank), making `for f in app.files:` the cleanest way to handle single or multi-file uploads.
- `app.forms[0]` is a `dict` of any URL query string parameters.
- Each subsequent element in `app.forms` is a `dict` representing a multipart field with:
  - `"name"`: Form field name (`str`).
  - `"content"`: Raw field or file bytes (`bytes`).
  - `"content-length"`: Byte length of `"content"` (`int`).
  - `"content-disposition"`: Parsed disposition value (e.g., `"form-data"`).
  - `"filename"`: Original uploaded filename (`str`, present only for file inputs).
  - `"content-type"`: Uploaded file's MIME type (`str`, present for file inputs).
- Meanwhile, `app.form` is set to the **first uploaded file entry** (the first dict containing `"filename"`), or `app.forms[0]` if no file was uploaded.

```python
import os
from oxi.oxiapp import OxiApp
from oxi.utils import safe_filename

app = OxiApp("Uploader")

@app.post("/upload")
async def handle_upload():
    summary = []
    for part in app.forms:
        if "filename" in part:
            filename = safe_filename(part["filename"])
            data: bytes = part["content"]
            size: int = part["content-length"]
            os.makedirs("uploads", exist_ok=True)
            with open(os.path.join("uploads", filename), "wb") as fp:
                fp.write(data)
            summary.append(f"<p>Saved <b>{filename}</b> ({size} bytes)</p>")
        elif "name" in part:
            field_name = part["name"]
            field_val = part["content"].decode("utf-8", errors="replace")
            summary.append(f"<p><b>{field_name}</b> = {field_val}</p>")
    return "".join(summary) or "<p>No form data received.</p>"
```

---

## Built-in & Pluggable Sessions

Every `OxiApp` ships with persistent server-side sessions backed by SQLite out of the box — no Redis or external middleware required. Following Oxi's *"Batteries Included, Zero Lock-In"* philosophy, you can keep the default SQLite WAL store or switch cleanly to in-memory sessions, HMAC-signed client-side cookies, Redis, stateless (`none`) mode, or your own custom backend.

### How Sessions Work

1. On every incoming request, `OxiApp` reads and validates the `session_id` cookie against the active session backend. For server-side stores (`sqlite`, `memory`, `redis`, custom), unknown, malformed, or expired client-supplied tokens are rejected and replaced with a fresh server-minted 64-character hex token (`secrets.token_hex(32)`, 256 bits) to prevent session fixation. The outgoing `session_id` cookie is sent with `Path=/`, `HttpOnly`, `SameSite=Lax`, `Max-Age=<app.session_ttl>` (default `3600` seconds), and `Secure` automatically when served over HTTPS (or behind an `X-Forwarded-Proto: https` reverse proxy).
2. By default (`session_backend="sqlite"`), session data is stored in `<session_directory>/sessions.sqlite` (defaults to `./sessions/sessions.sqlite`, configurable via `TinaHandler.config["sessions-dir"]` or `session_options={"sessions_dir": "..."}`) using SQLite WAL mode, atomic `INSERT ... ON CONFLICT(sid) DO UPDATE` upserts, and server-side `expires_at` TTL enforcement with automatic periodic cleanup.
3. New sessions are initialized automatically as a `SmartDict` containing:
   - `user`: `None`
   - `csrf_token`: Auto-generated CSRF token
4. Dirty-tracking ensures read-only requests skip redundant writes (preventing lost-update races between concurrent browser tabs), while unmatched/static requests never insert empty rows. Updates are committed before response or redirect headers are flushed, or immediately via `set_session_value()`, `del_session_value()`, or `save_session()`.

### Pluggable Session Backends (`OxiApp`)

Choose a backend per application via `OxiApp(..., session_backend=...)`, at runtime via `app.set_session_backend(...)`, via the `OXI_SESSION_BACKEND` environment variable, or via `"session_backend"` in `config.json`:

| Backend | Aliases | Storage | Best For |
| :--- | :--- | :--- | :--- |
| `"sqlite"` *(default)* | `"tina"`, `"oxi"` | Local SQLite WAL DB (`sessions.sqlite`) | Single-node production apps, zero external dependencies |
| `"memory"` | — | Thread-safe in-process dict (TTL + `max_sessions` cap) | Unit tests, ephemeral dev servers, stateless demos |
| `"cookie"` | — | HMAC-SHA256 signed client-side cookie (zero deps) | Multi-worker / containerized deployments without shared storage |
| `"redis"` | — | Distributed Redis (`redis.asyncio`, native `EX` TTL) | Multi-node production clusters (`pip install redis`) |
| `"none"` | `"null"` | Disabled (per-request dict only, no cookies / no DB) | Stateless JSON APIs & microservices |
| `"module:attr"` or instance | — | Any custom `SessionBackend` subclass / factory | PostgreSQL, Memcached, DynamoDB, encrypted cookies, etc. |

#### Configuration Examples

```python
from oxi.oxiapp import OxiApp

# 1. Default: TinA's hardened SQLite WAL store
app = OxiApp("My App")

# 2. In-memory store (great for testing or ephemeral demos)
app = OxiApp("Test App", session_backend="memory", session_ttl=1800, session_options={"max_sessions": 5000})

# 3. Signed client-side cookie store (stateless across workers)
app = OxiApp(
    "Cloud App",
    session_backend="cookie",
    session_secret="replace-with-a-long-random-secret",  # or set OXI_SESSION_SECRET
    session_ttl=7200,
)

# 4. Distributed Redis store (requires `pip install redis`)
app = OxiApp(
    "Cluster App",
    session_backend="redis",
    session_options={"url": "redis://localhost:6379/0", "prefix": "myapp:sess:"},
)

# 5. Disable sessions & cookies completely for a stateless API
api = OxiApp("Stateless API", session_backend="none")
```

#### Custom Session Backend

Implement the minimal 3-method `SessionBackend` interface (plus optional `cleanup()` / `close()`) and pass an instance or `"module:attr"` import path:

```python
from oxi.oxiapp import OxiApp
from oxi.session_backends import SessionBackend

class MyCustomStore(SessionBackend):
    name = "my_custom"

    async def load(self, session_id: str) -> tuple[dict | None, bool]:
        ...

    async def save(self, session_id: str, data: dict, ttl: int) -> None:
        ...

    async def delete(self, session_id: str) -> None:
        ...

app = OxiApp("Custom", session_backend=MyCustomStore())
# Or configure via import path / env var:
# OXI_SESSION_BACKEND=my_module:MyCustomStore oxiserver app:app
```

```{warning}
`CookieSessionBackend` signs cookies with HMAC-SHA256 to guarantee tamper resistance, but the payload is Base64-encoded JSON (not encrypted). Never store passwords, API keys, or confidential data inside `app.session` when using `session_backend="cookie"`, and always set a persistent `session_secret` (or `OXI_SESSION_SECRET`) in production.
```

### Session Lifecycle Helpers

- `await app.rotate_session() -> str` — Generates a fresh 256-bit `session_id`, deletes the previous SQLite row, persists the current session under the new ID, and updates the `session_id` cookie. Call this right after authenticating a user to prevent session fixation.
- `await app.delete_session()` — Destroys the current session row in SQLite, resets `app.session`, and expires the client's `session_id` cookie (`Max-Age=0`). Ideal for logout handlers.
- `await app.reload_session() -> SmartDict` — Reloads the current request's `app.session` snapshot from SQLite (useful inside long-lived WebSocket or SSE handlers).
- `await app.cleanup_expired_sessions() -> int` — Explicitly purges all expired rows from `sessions.sqlite` and returns the count removed.
- `app.session_ttl` — Session lifetime in seconds (default `3600`).

### Reading and Writing Session Values

`app.session` is a `SmartDict`, so you can read keys with either dictionary syntax (`app.session.get("theme")`) or attribute syntax (`app.session.user`):

```python
@app.get("/counter")
async def visit_counter():
    visits = app.session.get("visits", 0) + 1
    await app.set_session_value("visits", visits)
    return f"<p>You have visited this page {visits} time(s). (SID: {app.session_id})</p>"

@app.post("/reset-counter")
async def reset_counter():
    await app.del_session_value("visits")
    await app.redirect("/counter")
    return b""
```

```{important}
Session values are persisted as JSON in SQLite. Store JSON-serializable types (`str`, `int`, `float`, `bool`, `None`, `list`, `dict` / `SmartDict`).
```

---

## Cookies

Use the built-in cookie helpers to read, set, and delete cookies cleanly (keys and values are URL-encoded/decoded automatically):

- `app.get_cookie(key: str) -> str | None` — Returns a single cookie's decoded value or `None`.
- `app.get_cookies() -> list[tuple[bytes, bytes]]` — Returns all request cookies as `(name_bytes, value_bytes)` tuples.
- `app.set_cookie(key: str, value: str, max_age: int | None = None, *, path: str = "/", httponly: bool = False, secure: bool = False, samesite: str | None = "Lax")` — Queues a `Set-Cookie` header on the response (replacing any earlier queued header for the same `key`).
- `app.del_cookie(key: str, *, path: str = "/", httponly: bool = False, secure: bool = False, samesite: str | None = "Lax")` — Expires a cookie immediately (`Max-Age=0` and `Expires=Thu, 01 Jan 1970 00:00:00 GMT`).

```python
@app.get("/theme/<mode:str>")
async def set_theme(mode: str):
    app.set_cookie("theme", mode, max_age=86400 * 30)
    await app.redirect("/")
    return b""

@app.get("/current-theme", content_type="text/plain")
async def current_theme():
    return app.get_cookie("theme") or "light"
```

---

## Flash Messages

Flash messages let you queue one or more one-time notifications in the user's session (typically before a redirect or from an API call) and consume them on the next page render, HTMX poll, or SSE/WebSocket stream.

- **FIFO queue**: Calling `set_flash()` or `flash()` multiple times in one request queues every notification in order (bounded by `app.max_flashes`, default `20`, to prevent unbounded session/cookie growth).
- **Custom & standard levels**: Standard levels (`"info"`, `"success"`, `"warning"`, `"error"`, `"danger"`, `"debug"`) and any CSS-safe custom category matching `^[a-z][a-z0-9_-]{0,31}$` (such as `"audit"` or `"billing-alert"`) are accepted automatically; invalid/unsafe strings fall back safely to `"info"`. Set `app.flash_levels = {"info", "success", "warning", "error"}` if you want to enforce a strict allow-list.
- **Methods**:
  - `await app.set_flash(level="info", msg="", timeout=5, *, escape=False, extra=None) -> SmartDict` — Appends a notification to the session queue (set `escape=True` to HTML-escape `msg`, or pass `extra={"title": "..."}` for custom fields).
  - `await app.flash(msg, level="info", timeout=5, *, escape=False, extra=None) -> SmartDict` — Message-first shorthand for `set_flash()`.
  - `await app.get_flash(*, level=None, reload=None) -> SmartDict | None` — Pops and returns the **oldest** pending flash (or oldest matching `level`) as a `SmartDict` supporting both `flash.level` / `flash.msg` and `flash["level"]`.
  - `await app.get_flashes(*, level=None, reload=None) -> list[SmartDict]` — Pops and returns **all** pending flashes in FIFO order.
  - `await app.peek_flashes(*, level=None, reload=None) -> list[SmartDict]` — Inspects pending flashes without consuming them.
  - `await app.clear_flashes(*, level=None) -> int` — Clears pending flashes and returns the number removed.
  - `await app.wait_for_flash(timeout=None, *, level=None, poll_interval=1.0) -> SmartDict | None` — Zero-polling push wake-up for `@app.sse` / `@app.websocket` streams (wakes instantly when `set_flash()` / `flash()` runs in-process, with automatic fallback polling for multi-process backends like Redis).

### Classic Redirect-Then-Render Example

```python
@app.post("/save-profile")
async def save_profile():
    await app.flash("Profile saved successfully!", "success", timeout=4)
    await app.flash("You have 2 unread messages.", "info", timeout=6)
    await app.redirect("/profile")
    return b""

@app.get("/profile")
async def profile():
    flashes = await app.get_flashes()
    banners = "".join(
        f'<div class="flash {f.level}">{f.msg}</div>' for f in flashes
    )
    return f"{banners}<h1>Your Profile</h1>"
```

### Real-Time SSE Push Example (`wait_for_flash`)

```python
@app.sse("/flash/sse")
async def flash_stream():
    while True:
        item = await app.wait_for_flash(timeout=15)
        if item is None:
            yield ": keepalive\n\n"
            continue
        yield f"event: flash\ndata: <div class='flash {item.level}'>{item.msg}</div>\n\n"
```

---

## Authentication, Authorization, Passwords & CSRF

Following Oxi's *"Batteries Included, Zero Lock-In"* philosophy, `OxiApp` provides zero-dependency authentication, role-based access control, salted password hashing (`scrypt`/`pbkdf2_hmac`), HS256 JWT tokens, and CSRF protection out of the box — while letting you swap in any custom `AuthBackend` (OAuth2, OIDC, PyJWT, database tokens, etc.).

### Session Auth, Password Hashing & CSRF (Default)

```python
from oxi.oxiapp import OxiApp
from oxi.auth_backends import hash_password, verify_password

app = OxiApp("Auth Demo")
USERS = {"alice": {"username": "alice", "fullname": "Alice", "role": "admin", "pw": hash_password("secret")}}

@app.post("/login")
@app.csrf_protect(redirect_to="/login")
async def do_login():
    record = USERS.get(app.form.get("username", ""))
    if record and verify_password(app.form.get("password", ""), record["pw"]):
        # Rotates session ID (fixation defense) and stores session["user"]
        await app.login({"username": record["username"], "fullname": record["fullname"], "role": record["role"]})
        await app.flash("Welcome back!", "success")
        await app.redirect("/dashboard")
        return b""
    await app.flash("Invalid credentials.", "error")
    await app.redirect("/login")
    return b""

@app.get("/dashboard")
@app.login_required(redirect_to="/login", failure_msg="Please sign in first.", next_param="next")
async def dashboard():
    user = await app.current_user()
    return f"<h1>Dashboard</h1><p>Signed in as {user['fullname']}</p>"

@app.get("/admin")
@app.roles_required("admin", redirect_to="/dashboard", forbidden_msg="Admins only.")
async def admin_panel():
    return "<h1>Admin Panel</h1>"

@app.get("/logout")
async def logout():
    await app.logout()
    await app.redirect("/")
    return b""
```

`app.verify_csrf()` validates `app.form.get("csrf_token")` or the `X-CSRF-Token` / `X-CSRFToken` header against `app.session["csrf_token"]` using constant-time `hmac.compare_digest`.

### Pluggable Auth Backends

| Backend | Extra Deps | Behavior |
|---|---|---|
| `"session"` *(default)* | None | Stores user in `app.session["user"]`; auto-rotates on `login()`; redirects (`303` + flash) on unauthorized. |
| `"jwt"` / `"bearer"` | None (stdlib HS256) | Reads `Authorization: Bearer <token>` (or optional cookie); `app.create_token()` / `app.verify_token()`; returns `401`/`403` JSON. |
| `"basic"` | None | HTTP Basic Auth (`Authorization: Basic ...`) with `verify` callback or `users` map; returns `401` + `WWW-Authenticate`. |
| `"apikey"` | None | Reads `X-API-Key` header (or optional query param); returns `401` JSON. |
| `[backend1, backend2]` | None | `CompositeAuthBackend` — tries each backend in order (e.g., browser sessions + API Bearer JWT). |
| `"module:attr"` or instance | — | Any custom `AuthBackend` subclass, instance, or factory. |

Configure via `OxiApp(..., auth_backend="jwt", auth_secret="...")`, `app.set_auth_backend(...)`, `OXI_AUTH_BACKEND` / `OXI_AUTH_SECRET`, or `config.json` (`"auth_backend"`):

```python
api = OxiApp("JWT API", session_backend="none", auth_backend="jwt", auth_secret="change-me")

@api.post("/token", content_type="application/json")
async def issue_token():
    token = api.create_token({"sub": "alice", "roles": ["admin"]}, expires_in=3600)
    return f'{{"access_token": "{token}"}}'

@api.get("/api/me", content_type="application/json")
@api.roles_required("admin")
async def api_me():
    user = await api.current_user()
    return f'{{"sub": "{user["sub"]}"}}'
```

---

## Built-in & Pluggable Templating

Following Oxi's *"Batteries Included, Zero Lock-In"* philosophy, `OxiApp` ships with a zero-dependency Jinja-like engine (`TemplateLight` in `oxi.tina.template`) **and** supports swapping in **Jinja2**, **Mako**, or any custom `TemplateBackend` without changing your route handlers.

### Default Engine (`TemplateLight`)

Out of the box (`template_backend="tina"`), `OxiApp` uses `TinaTemplateBackend` backed by `TemplateLight`, featuring:

- Variable interpolation (`{{ var }}`) and dotted/index lookup (`{{ user.name }}`)
- Conditionals (`{% if %} ... {% elif %} ... {% else %} ... {% endif %}`) and loops (`{% for k, v in items %} ... {% endfor %}`)
- Traversal-safe, cycle-checked file includes (`{#include partial.html #}`), template inheritance (`{#extends "layout.html" #}`), named/nested blocks (`{#block contents #} ... {#endblock #}`), parent block composition (`{#super #}` / `{{ super() }}`), and comments (`{# ... #}`)
- Built-in pipe filters (`title`, `capitalize`, `upper`, `lower`, `toJson`, `escape`/`e`, `safe`, `trim`, `length`, `urlencode`) — with or without spaces around `|`
- Mtime-validated LRU compilation caching (auto-reloads when templates or included partials change on disk)
- Optional HTML auto-escaping (`template_options={"autoescape": True}`) with `|safe` / `Markup`

```python
from oxi.oxiapp import OxiApp

app = OxiApp("Templating Demo", template_dir="templates")
app.add_template_filter("shout", lambda s: f"{s.upper()}!")

@app.get("/welcome/<name:str>")
async def welcome(name: str):
    return await app.render("welcome.html", name=name, items=["asgi", "websockets", "sse"])

@app.get("/inline")
async def inline():
    return await app.render_string("<h1>Hello, {{ name | title }}!</h1>", name="ernesto")
```

Direct standalone helpers (`from oxi.tina.template import render_template, load_template_async, TemplateLight, swiss_army_knife`) and composable HTML layout helpers (`HTMLApp`, `Head`, `Body`, `NavBar`, `DropdownMenu`, `MenuItem`, `MenuSep`) remain fully supported.

### Pluggable Template Backends

| Backend | Extra Dependency | Features |
|---|---|---|
| `"tina"` / `"oxi"` / `"light"` *(default)* | None | Zero-dependency `TemplateLight`, mtime-cached compilation, safe `{#include #}`, `{#extends #}` / `{#block #}` inheritance + `{#super #}`, optional `autoescape=True`. |
| `"jinja2"` / `"jinja"` | `pip install jinja2` | Full Jinja2 (`{% extends %}`, macros, `select_autoescape`, optional `enable_async=True`). |
| `"mako"` | `pip install mako` | `mako.lookup.TemplateLookup` with Python blocks and template inheritance. |
| `"module:attr"` or instance | — | Any custom `TemplateBackend` subclass, instance, or factory. |

Configure via constructor, runtime setter, environment variable (`OXI_TEMPLATE_BACKEND`, `OXI_TEMPLATE_DIR`), or `config.json` (`"template_backend"`, `"template_dir"`):

```python
# Switch to Jinja2 with zero changes to route signatures:
app = OxiApp(
    "Jinja2 App",
    template_backend="jinja2",
    template_dir="templates",
    template_options={"enable_async": True},
)
```


---

## Internationalization (i18n)

Oxi ships a **zero-dependency, pluggable i18n layer** (`oxi.i18n`) that works out of the box with plain JSON catalogs (`locales/en.json`, `locales/es.json`, `locales/it.json`), in-memory dicts, or standard-library GNU `gettext` (`.mo`) files.

### Quick Setup

```python
from oxi import OxiApp

app = OxiApp(
    "My App",
    template_dir="templates",
    i18n="locales",        # directory containing en.json, es.json, it.json
    default_locale="en",
)

@app.get("/lang/<code:str>")
async def switch_lang(code: str):
    app.set_locale(code)   # persists in session + 'oxi_lang' cookie
    await app.redirect("/")

@app.get("/")
async def home():
    # Use in Python:
    title = app.t("hero.welcome", name="Oxi")
    items = app.tn("items", 3)   # plural lookup (zero / one / other)
    # Or in templates — t, _, tn, locale, locales are auto-injected:
    return await app.render("index.html", title=title, items=items)
```

### Locale Resolution Precedence

On every request, `app.locale` resolves automatically in order:

1. **Query parameter** (`?lang=es`, configurable via `query_param`, or `None` to disable)
2. **Session** (`app.session["lang"]`)
3. **Cookie** (`oxi_lang`)
4. **HTTP `Accept-Language` header** with `q`-weight sorting and region fallback (`es-AR` → `es` → `default_locale`)
5. **`default_locale`** (defaults to `"en"`)

### Using Translations in `TemplateLight` & Jinja2

`app.render(...)` and `app.render_string(...)` automatically inject `t`, `_`, `tn`, `locale`, and `locales`:

```html
<html lang="{{ locale }}">
  <h1>{{ t.hero.welcome }}</h1>          <!-- Dot notation (TemplateLight & Jinja2) -->
  <p>{{ "hero.subtitle"|t }}</p>         <!-- Pipe filter (TemplateLight & Jinja2) -->
</html>
```

In Python or Jinja2, `t` is also directly callable with `{placeholder}` formatting: `t("greet", name="Alice")`.

### Pluggable Backends

- **`JSONI18nBackend`** *(default for path strings)* — loads `<locale>.json` with automatic mtime reload.
- **`DictI18nBackend`** *(default for `dict` catalogs)* — zero-disk in-memory catalogs.
- **`GettextI18nBackend`** — loads standard GNU `gettext` `.mo` catalogs (`locales/<lang>/LC_MESSAGES/messages.mo`).
- **Custom** — implement the `I18nBackend` protocol (`available_locales`, `get_message`, `get_plural`, `reload`) and pass `i18n=MyBackend()`.

See the live **EN · ES · IT** switcher in the Demo App (`rundemo`) on `/` and `/about`.
