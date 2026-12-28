<p align="center">
  <img src="https://raw.githubusercontent.com/sandy98/oxi/main/oxi/apps/static/img/oxi_logo.png" alt="Oxi Logo" width="125px" />
</p>

<p align="center">
  Current version: <strong>2.9.7</strong>
</p>

<p align="center">
  <a href="https://pypi.org/project/oxi/" target="_blank" rel="nofollow">
    <img alt="PyPI - Version" src="https://img.shields.io/pypi/v/oxi?color=%230cc000&label=oxi" />
  </a>
  &nbsp;&nbsp;
  <a href="https://pepy.tech/projects/oxi" target="_blank" rel="nofollow">
    <img alt="PyPI Downloads" src="https://static.pepy.tech/personalized-badge/oxi?period=total&units=international_system&left_color=black&right_color=blue&left_text=Downloads" />
  </a>
  &nbsp;&nbsp;
  <a href="https://oxi.readthedocs.io/en/latest/?badge=latest" target="_blank" rel="nofollow">
    <img alt="Documentation Status" src="https://readthedocs.org/projects/oxi/badge/?version=latest" />
  </a>
</p>

<p align="center">
  🌐 Docs: <a href="https://oxi.readthedocs.io/en/latest/">English</a> &middot; <a href="https://oxi.readthedocs.io/es/latest/">Español</a> &middot; <a href="https://oxi.readthedocs.io/it/latest/">Italiano</a>
</p>

## 🌍 Oxi: The evolution of the web

### 🚀 OxiServer: The Polyglot Python Web Engine
### 🚀 OxiApp: The post-modern ASGI framework

> **Write Python once. Deploy it anywhere. At full speed.**

OxiServer is a high-performance, polyglot web ecosystem for serving Python applications. It allows you to ship the exact same `OxiApp` codebase to a **1.45 GB/sec C++ engine**, a **fast Julia engine**, or a **pure Python fallback** — with zero code changes.

It's not just another ASGI framework. It's a **unified server** that serves static assets at wire speed, runs CGI and PHP natively, hosts ASGI/WSGI apps, and speaks the ASGI Lifespan protocol flawlessly across three different runtimes.

---

📚 **[Read the Full Documentation on Read the Docs](https://oxi.readthedocs.io/)**
&nbsp;&middot;&nbsp;
🌐 **[Try the Live Demo App](https://oxidemo.servepics.com)**

## 🌍 The Oxi Ecosystem

Most frameworks lock you into a single runtime. Oxi doesn't. You write your app using standard ASGI/WSGI, and choose your engine at deploy time:

| Engine                  | Language | Python Mode                  | Static Speed                         | Best For                         |
| :---------------------- | :------- | :--------------------------- | :----------------------------------- | :------------------------------- |
| **`server`**    | C++      | Embedded (in-process)        | **1.45 GB/sec** (`sendfile`) | Production, maximum performance  |
| **`server.jl`** | Julia    | Subprocess (Unix socket IPC) | Near-C speed                         | REPL-driven dev, scientific apps |
| **`server.py`** | Python   | Standalone                   | Pure Python                          | Portability, zero dependencies   |

All three engines:

- ✅ Speak **ASGI 3.0** and **WSGI**.
- ✅ Include native **RFC 6455 WebSocket** support (fragmentation, large payloads, ping/pong, close codes) with zero external dependencies.
- ✅ Serve static assets and directory listings.
- ✅ Execute **CGI and PHP** out of the box.
- ✅ Support the **ASGI Lifespan** protocol.
- ✅ Run `OxiApp`, Starlette, FastAPI, Flask, or Django.

---

## 🧭 Philosophy: Batteries Included, Zero Lock-In

Most web ecosystems force a trade-off between **all-in-one monoliths** (productive on day one, rigid on day one hundred) and **bare-bones toolkits** (flexible, but requiring you to wire together and maintain half a dozen third-party libraries just to serve WebSockets, forms, or sessions).

Oxi is built around a third path: **everything you expect from a modern web framework ships ready to use out of the box, while keeping every layer open and replaceable.**

- **Batteries included by default**: Routing, WebSockets, Server-Sent Events (SSE), multipart/JSON/URL-encoded form parsing, file uploads, SQLite-backed sessions, cookies, flash messages, templates, static files, and CGI/PHP all work immediately with **zero external dependencies**.
- **Any server → `OxiApp` / `OxiServer` → any ASGI or WSGI app**: `OxiApp` is a standards-compliant ASGI 3.0 application that runs equally well on `OxiServer`, Uvicorn, Hypercorn, or Daphne — and `OxiServer` runs FastAPI, Starlette, Litestar, Flask, or Django without modification.
- **No runtime lock-in**: Switch between the C++, Julia, and Python engines at deploy time with a single CLI flag and zero application changes.
- **Keep your options open**: Built-in defaults never trap you. Mount external ASGI/WSGI apps alongside your routes (`app.mount`), chain custom fallback handlers (`app.set_next`), pair `OxiApp` with your preferred ORM, template engine, or auth library, and swap server/framework components as your needs evolve.

---

## ⚡ Quickstart

### 1. Installation

The standard installation gives you the complete OxiServer Python suite:

- The **OxiApp** framework (`oxiapp.py`).
- The **Python** ASGI/WSGI server (`server.py`).
- The **Julia** ASGI/WSGI server (`server.jl`).
- The **C++ source code** (`src/`, `Makefile`), ready to be compiled for maximum performance.

```bash
# Standard install (pure Python asyncio)
pip install oxi

# High-performance install (adds uvloop for faster asyncio)
pip install "oxi[uvloop]"
```

🚀 Enabling the C++ Engine & Julia AOT Sysimage (Optional)
To achieve maximum throughput (over 1.4 GB/sec for static assets), you can compile the bundled C++23 engine in seconds — and if you use the Julia engine, you can precompile an AOT Julia sysimage (`oxi_sysimage.so`) via `PackageCompiler.jl` to cut Julia startup from ~6–10s down to **< 1 second**:
```bash
# Compile the C++23/OpenSSL binary (default)
oxibuild                # or: oxibuild --cpp

# Compile the Julia AOT sysimage (auto-detected by oxiserver --julia / rundemo --julia)
oxibuild --julia        # or: oxibuild --jl

# Build both native engines at once
oxibuild --all

# Clean compiled artifacts (restores C++ stub / removes Julia sysimage)
oxibuild clean
oxibuild --julia clean  # or: oxibuild --jl --clean
```
> **Shared cache & safety**: `oxibuild --julia` stores the compiled sysimage in `~/.cache/oxi/julia/oxi_sysimage_jl<M.m>_py<M.m>.so` (override with `OXI_JULIA_SYSIMAGE_DIR`) alongside a `.meta.json` sidecar — so **one build is shared across all virtualenvs** and survives `pip install --upgrade oxi`. If you upgrade Julia or switch Python minor versions, `oxiserver --julia` automatically falls back to standard JIT with a rebuild prompt (set `OXI_JULIA_NO_SYSIMAGE=1` to bypass manually).
🚀 Upon install, you can get an immediate feel of what Oxi can do, both the server and the app part, by running:
```bash
# Default port (8086)
rundemo

# Or specify a custom port
rundemo -p 9000      # or: rundemo --port 9000  /  rundemo 9000
```

🚀 Or, you can scaffold a new mobile-first, installable PWA `OxiApp` by running:
```bash
makeapp my_blog [--with-demo]    # alias: scaffolding my_blog [--demo]
cd my_blog 
```

**Eventually, cloning the repo is another option.**
```bash
git clone https://github.com/sandy98/oxi.git
cd oxi
make
```

## 🌍 Run the same app on any engine


| Command                              | Result                                                  |
| ------------------------------------ | ------------------------------------------------------- |
| `oxiserver apps.demo:app`          | Runs C++ (if compiled), else Python                     |
| `oxiserver apps.demo:app --dev`    | Runs with live auto-reload on `.py` / `config.json` edits |
| `oxiserver apps.demo:app --ws wsproto` | Swaps WebSocket backend (`oxi`, `wsproto`, `websockets`, `none`, or `mod:fn`) |
| `oxiserver apps.demo:app --julia`  | Runs Julia engine                                       |
| `oxiserver apps.demo:app --python` | Runs Python engine (even if C++ exists)                 |
| `oxiserver --help`                 | Shows C++ or Python help (depending on which is active) |

### ⚙️ Features

> **The C++ Engine (`server`)**
>
> * **Zero-copy static serving** via `sendfile()`.
> * **Embedded CPython 3.10** +: C++ handles the sockets and HTTP parsing, while Python handles the ASGI/WSGI logic.
> * **True Lifespan** : App `on_startup` hooks block C++ socket binding until they complete. App `on_shutdown` hooks are guaranteed to fire on `Ctrl+C`.
> * **Process Isolation** : CGI scripts spawn in their own process groups with strict timeout and memory boundaries.

> **The Framework (`OxiApp`)**
>
> Built on top of the battle-tested **TinA** (`TinApp` — *Tiny Asynchronous*) framework, `OxiApp` gives you Flask/Bottle ergonomics with full ASGI 3.0 `async`/`await` power and zero external dependencies:
>
> * **Full HTTP Routing**: `@app.get`, `@app.post`, `@app.put`, `@app.patch`, `@app.delete`, `@app.head`, and multi-method `@app.route` with typed path parameters (`<id:int>`, `<price:float>`, `<name:str>`), automatic signature inference, and both `async def` and sync `def` handlers.
> * **Real-Time Out of the Box**: Native **WebSockets** (`@app.websocket`) with automatic ping/pong heartbeats and **Server-Sent Events** (`@app.sse`) powered by Python async generators.
> * **Unified Form & File Upload Parsing**: `app.form` and `app.forms` automatically parse query strings, `application/x-www-form-urlencoded`, `application/json`, and `multipart/form-data` binary uploads.
> * **Built-in SQLite Sessions, Cookies, Flash & Auth**: Context-isolated `app.session` (`SmartDict`) persisted to SQLite, cookie helpers (`get_cookie`/`set_cookie`/`del_cookie`), one-time flash notifications (`set_flash`/`get_flash`), and `@app.login_required`.
> * **Lifespan & App Composition**: `@app.on_startup` / `@app.on_shutdown` hooks, `app.mount()` for embedding ASGI/WSGI/Flask/FastAPI apps, and `app.set_next()` fallback chaining.

---

## ⚡ OxiApp at a Glance

### 1. HTTP Routing, Path Parameters & Lifespan

```python
import json
from oxi.oxiapp import OxiApp  # or: from oxi import OxiApp
from oxi.tina.tinapp import TinAException

app = OxiApp("My API")

@app.on_startup
async def connect_db():
    print("🚀 Connecting to database...")

@app.on_shutdown
async def disconnect_db():
    print("🔌 Closing database connection...")

@app.get("/")
async def index():
    return "Hello from OxiApp!"

# Stack decorators & typed path parameters (<int>, <float>, <str>)
@app.get("/hello")
@app.get("/hello/<name:str>")
async def hello(name: str = "World"):
    return f"<h1>Hello, {name}!</h1>"

# Full REST verbs with custom Content-Type & TinAException status errors
@app.get("/items/<item_id:int>", content_type="application/json")
async def get_item(item_id: int):
    if item_id <= 0:
        raise TinAException(404)
    return json.dumps({"id": item_id, "status": "ok"})

@app.delete("/items/<item_id:int>")
async def delete_item(item_id: int):
    await app.nocontent()  # HTTP 204 No Content
    return b""
```

### 2. Real-Time: WebSockets (`@app.websocket`) & Server-Sent Events (`@app.sse`)

```python
import asyncio, time
from oxi.tina.websocket import WebSocket, WSDisconnection

# Bidirectional WebSocket endpoint (automatic ping/pong heartbeat on accept)
@app.websocket("/echo")
async def echo(ws: WebSocket):
    await ws.accept()
    try:
        while True:
            msg = await ws.receive_text()
            if msg:
                await ws.send_text(f"Echo: {msg}")
    except WSDisconnection:
        pass

# Server-Sent Events (SSE) using a standard async generator
@app.sse("/events/clock")
async def clock_stream():
    while True:
        yield f"event: tick\ndata: {time.strftime('%X')}\n\n"
        await asyncio.sleep(1)
```

### 3. Forms & Multipart File Uploads (`app.form` & `app.forms`)

`app.form` automatically merges query string parameters with URL-encoded or JSON bodies, while `app.forms` gives structured access to every part of a `multipart/form-data` upload:

```python
@app.post("/login")
async def login():
    user = app.form.get("user", "")
    pwd = app.form.get("pwd", "")
    if user == "admin" and pwd == "secret":
        await app.set_session_value("user", {"username": user, "fullname": "Admin"})
        await app.set_flash("info", "Signed in!")
        await app.redirect("/dashboard")
        return b""
    await app.redirect("/login")
    return b""

@app.post("/upload")
async def upload():
    files = [p["filename"] for p in app.forms if "filename" in p]
    return f"Received {len(files)} file(s): {', '.join(files)}"
```

### 4. Built-in SQLite Sessions, Cookies & `@app.login_required`

Every client automatically receives a `session_id` cookie backed by `./sessions/sessions.sqlite`, isolated per request via `contextvars`:

```python
@app.get("/dashboard")
@app.login_required(redirect_to="/login", failure_msg="Please sign in.")
async def dashboard():
    flash = await app.get_flash()
    banner = f"<p>{flash.msg}</p>" if flash else ""
    app.set_cookie("last_seen", "dashboard", max_age=3600)
    return f"{banner}<h1>Welcome, {app.session.user['fullname']}!</h1>"
```

### 5. Mounting ASGI/WSGI Apps & Fallback Chaining

```python
from flask import Flask
from oxi.static import static_app

flask_app = Flask(__name__)

@flask_app.route("/")
def flask_home():
    return "Hello from mounted Flask!"

app.mount(flask_app, "/flask")  # Mounts WSGI or ASGI apps seamlessly
app.set_next(static_app)        # Fallback to static/CGI serving in pure-Python mode
```

📖 Dive deeper in the docs:
[OxiApp Guide](https://oxi.readthedocs.io/en/latest/oxiapp.html) ·
[Oxi Studio & Toolbelt](https://oxi.readthedocs.io/en/latest/studio.html) ·
[WebSockets & SSE](https://oxi.readthedocs.io/en/latest/realtime.html) ·
[Forms, Sessions & Auth](https://oxi.readthedocs.io/en/latest/forms_sessions.html) ·
[API Reference](https://oxi.readthedocs.io/en/latest/api.html)

---

## 🧰 Oxi Studio & Developer Toolbelt

Oxi ships with **Oxi Studio**, a complete zero-dependency suite of CLI and web tools installed automatically with `pip install oxi`:

```bash
oxi-studio                       # Interactive numbered launcher menu
oxi-studio demo                  # Run the full-stack Demo App (rundemo)
oxi-studio new myapp --demo      # Create a mobile-first PWA OxiApp project (makeapp / scaffolding)
oxi-studio visual --port 8090    # Launch VisualOxi drag-and-drop form designer (visualoxi)
oxi-studio models oxi.apps.demo  # Inspect OxiModel schemas in any Python module
oxi-studio serve app:app         # Start OxiServer (oxiserver)
oxi-studio build                 # Compile C++ binary or Julia AOT sysimage (oxibuild)
```

| Tool / Module | CLI Command | What It Does |
| :--- | :--- | :--- |
| **Unified Launcher** (`oxi.studio`) | `oxi-studio` / `oxistudio` | Interactive menu & direct subcommands for all Oxi tools |
| **Demo App** (`oxi.rundemo`) | `rundemo` | Launches the live showcase (Auth, Notes CRUD, Admin UI, VisualOxi, WS, SSE, CGI/PHP) |
| **New App Generator** (`oxi.scaffolding`) | `makeapp <name> [--demo]` *(alias: `scaffolding`)* | Generates a mobile-first, installable PWA `OxiApp` skeleton (`styles.css`, `manifest.json`, `sw.js`, stock icons, `<flex-menu>`) |
| **Async Data Models** (`oxi.model`) | `oxi-studio models <mod>` | Declarative `OxiModel` + `OxiDB` (zero-dependency SQLite WAL, auto-migrations, `schema()`, `from_form()`) |
| **Auto Admin UI** (`oxi.admin`) | *(mounted via `mount_admin`)* | Auto-generated, admin-role-protected CRUD dashboard, search, sort, pagination, FK dropdowns, CSV/JSON export |
| **VisualOxi Designer** (`oxi.visualform`) | `visualoxi` | Visual Basic-style browser drag-and-drop form designer with `OxiModel` import & HTML/Python/Route codegen |

```python
from oxi import OxiApp, OxiDB, OxiModel, Field, mount_admin, mount_visualform

app = OxiApp("My App")
db = OxiDB("data/app.sqlite").bind(app)

class Note(OxiModel):
    __db__ = db
    id: int = Field(primary_key=True, auto_increment=True)
    title: str = Field(required=True, max_length=120)
    done: bool = Field(default=False)

mount_admin(app, models=[Note], prefix="/admin", login_url="/auth")
mount_visualform(app, prefix="/visualform", models=[Note])
```

📖 Full guide: [Oxi Studio & Developer Toolbelt](https://oxi.readthedocs.io/en/latest/studio.html)

---

> **CGI & PHP (Out of the box)**
>
> Drop a `.py`, `.sh`, `.pl`, `.rb`, `.java`, or `.php` file into `static/cgi-bin/`. OxiServer detects it, spawns the interpreter safely, and parses the CGI `Status:` headers natively.
>
> * No `mod_cgi` configuration.
> * No `php-fpm` setup.

> **📺 Native Video Streaming**
>
> OxiServer is fully RFC 7233 compliant. It supports HTTP Range requests natively in C++, enabling seamless video seeking and streaming in browsers, VLC, and native media players without dropping connections or exhausting memory.

---

## 📊 Benchmarks

Tested on Linux x86_64, serving a 676 KB JPEG file with `wrk -t4 -c100 -d30s`:

| Engine                    | Requests/sec          | Transfer/sec          | Notes                               |
| ------------------------- | --------------------- | --------------------- | ----------------------------------- |
| **OxiServer (C++)** | **2,298 req/s** | **1.45 GB/sec** | Thread-per-connection +`sendfile` |
| Nginx (Reference)         | ~2,400 req/s          | ~1.55 GB/sec          | Epoll event loop                    |
| Apache (mod_php)          | ~800 req/s            | ~500 MB/sec           | Process-per-request                 |

*Note: The C++ engine remains fully responsive to new connections even while under 100% load, and shuts down cleanly in `< 50ms` without dropping active requests.*

## 🏗️ Architecture (Under the Hood)

OxiServer is a **three-tier** system. When a request arrives:

1. **C++ Fast Path** : Checks if the request is a static file or a CGI script. If so, it handles it entirely in C++ using `sendfile` or `posix_spawn()`.
2. **Python Offload** : If the request is dynamic (an ASGI/WSGI route), C++ hands the raw socket file descriptor to the embedded CPython event loop via `asyncio`.
3. **Zero-Copy Bridge** : The Python app reads/writes directly to the socket, completely bypassing the C++ HTTP layer once the handoff is complete.

This hybrid approach means you get the raw network speed of C++ for static files, and the ecosystem of Python for dynamic logic.

## 🔒 Native TLS (HTTPS/WSS) & HTTP/2 (h2 / h2c)

Both the **C++23 OpenSSL engine** (auto-enabled by `oxibuild` when `libssl-dev` is present) and the **pure-Python asyncio engine** terminate TLS 1.2/1.3 natively with **ALPN `h2` + `http/1.1` negotiation**, plus **zero-dependency RFC 9113 HTTP/2 & RFC 7541 HPACK** (with Appendix B Huffman decoding, multiplexed streams, and `h2c` cleartext prior knowledge):

```bash
# Start OxiServer over HTTPS + HTTP/2 (ALPN h2) & WSS
oxiserver app:app -p 8443 --ssl-certfile cert.pem --ssl-keyfile key.pem
# Short aliases: --cert and --key (plus optional --ssl-ca-certs for mTLS)
oxiserver app:app -p 8443 --cert fullchain.pem --key privkey.pem

# Test with curl over HTTP/2 (h2 over TLS or h2c cleartext prior knowledge)
curl --http2 -k https://localhost:8443/
curl --http2-prior-knowledge http://localhost:8086/
```

Or configure TLS via environment variables (`OXI_SSL_CERTFILE`, `OXI_SSL_KEYFILE`, `OXI_SSL_CA_CERTS`), `config.json`, or Python:

```python
from oxi.server import run
from oxi.tls import generate_self_signed_cert  # handy for local dev

generate_self_signed_cert("cert.pem", "key.pem")
run(app, host="0.0.0.0", port=8443, ssl_certfile="cert.pem", ssl_keyfile="key.pem")
```

## 🔀 Zero-Dependency Reverse Proxy (HTTP, SSE & WebSockets)

Forward prefixes or host traffic to upstream HTTP/HTTPS/WebSocket services (with `X-Forwarded-*` headers, chunked/SSE streaming, and round-robin load balancing) — or combine with Oxi's native TLS & HTTP/2 as an edge proxy:

```python
from oxi import OxiApp, ProxyRouter, mount_proxy

app = OxiApp("Edge Gateway")

@app.get("/home")
async def home():
    return "Hello, World!"

# Proxies /tina and /tina/* -> https://tina.servepics.com/*
mount_proxy(app, "/tina", "https://tina.servepics.com")

# Or run a standalone multi-upstream round-robin router:
gateway = ProxyRouter({
    "/api": ["http://127.0.0.1:3001", "http://127.0.0.1:3002"],
    "/ws": "http://127.0.0.1:4000",
}, strip_prefix=True)
```

> **Tip:** When proxying a full external website whose HTML uses root-relative links (`/css/...`), either mount at `/` via `ProxyRouter` or set `app.next = ReverseProxyApp("https://...")` so local routes take precedence and unmatched paths fall through. Pass `ssl_verify=False` for self-signed internal upstreams. See the [Quickstart Reverse Proxy Guide](https://oxi.readthedocs.io/en/latest/quickstart.html#zero-dependency-reverse-proxy-http-sse-websockets) for details.

## 🔌 Native SCGI & FastCGI (PHP-FPM) Gateways

Forward routes or whole apps to SCGI 1.0 or FastCGI 1.0 backends (including persistent **PHP-FPM** pools) over TCP or Unix domain sockets — zero external dependencies, round-robin pools, and streaming responses:

```python
from oxi import OxiApp, mount_scgi, mount_fcgi

app = OxiApp("Gateway")
mount_scgi(app, "/scgi", "127.0.0.1:4000")
mount_fcgi(app, "/php", "127.0.0.1:9000", document_root="/var/www/html")
mount_fcgi(app, "/blog", "unix:///run/php/php-fpm.sock", script_filename="/var/www/blog/index.php")
```

## 🛠️ Configuration

Customize OxiServer defaults in `oxi/config.py` (or override per-project with a `config.json` in your working directory):

```python
__config__ = {
    "static_dir": "static",
    "cgi_dir": "cgi-bin",
    "index_files": ["index.html", "index.htm", "index.php"],
    "allow_dirlisting": True,
    "allow_cgi": True,
    "max_body_size": 10 * 1024 * 1024,  # 10 MB limit for CGI requests
    "ssl_certfile": None,               # Optional PEM cert path for HTTPS
    "ssl_keyfile": None,                # Optional PEM private key path
    "ssl_ca_certs": None,               # Optional CA bundle for client verification
}
```
---

## 🗺️ Roadmap

* **☑** C++ Engine with Lifespan & CGI/PHP
* **☑** Julia Engine with Unix Socket IPC
* **☑** Python Standalone Engine
* **☑** ASGI 3.0, WebSockets & Server-Sent Events (SSE)
* **☑** WSGI Adapter (Flask/Django support)
* **☑** Pluggable Sessions, Templates, Auth (`scrypt`/JWT/CSRF/Roles) & FIFO Flash Queue
* **☑** **Oxi Studio**: `scaffolding`, `OxiModel`, `OxiAdmin`, `VisualOxi` Form Designer & `oxi-studio` CLI
* **☑** **Native TLS (HTTPS & WSS)** in both C++/OpenSSL and pure-Python engines
* **☑** **Native HTTP/2 (`h2` ALPN & `h2c`)** zero-dependency RFC 9113 + RFC 7541 HPACK engine
* **☑** **Reverse Proxy** (`oxi.proxy`: HTTP/HTTPS, SSE streaming, WebSocket tunneling & round-robin load balancing)
* **☑** **SCGI Gateway** (`oxi.scgi`: zero-dependency async SCGI 1.0 over TCP & Unix sockets + `mount_scgi`)
* **☑** **FastCGI (FCGI) Client** (`oxi.fcgi`: zero-dependency async FastCGI 1.0 for PHP-FPM & FCGI pools over TCP & Unix sockets + `mount_fcgi`)
* **☑** **Multi-Worker Mode (`-w` / `--workers N`, `SO_REUSEPORT`) & Bounded C++ Thread Pool** (`OXI_CPP_THREADS`)
* **☑** **Prometheus Metrics Endpoint** (`oxi.metrics`: zero-dependency `Counter`, `Gauge`, `Histogram`, `MetricsMiddleware` & `mount_metrics`)
* **☑** **Unified Access & Error Logging** (`logs/access.log` & `logs/error.log` across C++, Julia, and Python engines, auto-archived on exit as `access.<YYYY-MM-DD_HH-MM-SS>.log` & `error.<YYYY-MM-DD_HH-MM-SS>.log`)
* **☑** **Zero-Dependency i18n** (`oxi.i18n`: JSON, dict & GNU `gettext` backends, RFC 9110 `Accept-Language` negotiation, `app.t()` / `app.tn()` / `app.set_locale()`, auto-injected into `TemplateLight` & Jinja2)
* **☑** **Production Middlewares** (`oxi.middleware`: zero-dependency `CORSMiddleware`, `GZipMiddleware`, `SecurityHeadersMiddleware`, `RateLimitMiddleware`)

## 🙏 Credits & Acknowledgements

- **[Eduardo Vieyra](https://github.com/eduardovra)** — TinA (Oxi's predecessor) was born out of the idea of creating a pure-Python, standard-library-only ASGI server, heavily influenced by his remarkable two-part series:
  - [Writing a Python Web Server From Scratch — Part 1: HTTP](https://eduardovra.github.io/writing-a-python-web-server-from-scratch-part-1-http/)
  - [Writing a Python Web Server From Scratch — Part 2: WebSocket](https://eduardovra.github.io/writing-a-python-web-server-from-scratch-part-2-websocket/)
- **[Ned Batchelder](https://nedbatchelder.com/)** — Oxi's built-in, zero-dependency `TemplateLight` engine was inspired by his classic *Templite* architecture in [A Template Engine (*500 Lines or Less*)](https://aosabook.org/en/500L/a-template-engine.html).

## License

MIT License. See `LICENSE` for details.

*OxiServer is the evolution of the **TinA** framework. To the original TinA users: thank you for the years of production reliability. Welcome to Oxi.*

