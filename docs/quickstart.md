# Quickstart

## 1. Installation

OxiServer is distributed as a standard Python package. It is highly recommended to install it inside a virtual environment.

```bash
# Create and activate a virtual environment
python3 -m venv .venv
source .venv/bin/activate  # On Windows use: .venv\Scripts\activate

# Install OxiServer
pip install oxi
```

(Optional) For a performance boost on the pure Python engine, install uvloop:

```bash
pip install "oxi[uvloop]"
```

## 2. See it in action (The Demo)

The fastest way to see what OxiServer can do is to run the built-in demo. This command creates an isolated temporary workspace, launches a fully functional application (with ASGI routing, CGI, and static files), and cleans up after you stop it.

```bash
# Run on the default port (8086)
rundemo

# Or choose a custom port
rundemo -p 9000      # equivalent to: rundemo --port 9000  or  rundemo 9000
```

Open your browser and navigate to `http://localhost:8086` (or the custom port you specified). Press Ctrl+C in your terminal to stop the server.

## 3. Create your own project.

```bash
makeapp my_app          # alias: scaffolding my_app  (or: oxi-studio new my_app)
cd my_app
```

`makeapp` generates a ready-to-run, **mobile-first, installable PWA** `OxiApp` skeleton complete with `static/css/styles.css`, `static/manifest.json`, `static/sw.js`, stock SVG/PNG icons, and `<oxi-password>`.

The generated `app.py` is a standard ASGI application:

```python
from oxi.oxiapp import OxiApp

app = OxiApp("My Oxi App")

@app.get("/")
async def home():
    return "Hello World!"
```

Run your new project using Oxi server:

```bash
oxiserver app:app
```

## 4. Compile the C++ Engine & Julia AOT Sysimage (Optional)

OxiServer ships with a fully functional Python server out of the box. However, if you want maximum performance (up to 1.45 GB/sec for static files, and embedded Python for dynamic routes), you can compile the bundled C++23 engine:

```bash
oxibuild                # or: oxibuild --cpp
```

The `oxibuild` command automatically detects your C++ compiler (GCC 13+/14+ or Clang 16+) and compiles the native server binary in seconds. Once compiled, `oxiserver` automatically detects and uses the C++ engine:

```bash
oxiserver app:app
```

### Ahead-of-Time Julia Sysimage (`oxibuild --julia` / `--jl`)

When using the Julia engine (`--julia` / `--jl`), first-boot JIT compilation normally takes ~6–10 seconds. You can eliminate that warmup by building a custom Julia AOT sysimage (`oxi_sysimage.so` / `.dylib` / `.dll`) with `PackageCompiler.jl`:

```bash
# Build the Julia AOT sysimage (precompiles JSON, PythonCall, Sockets, HTTP hot paths)
oxibuild --julia        # or: oxibuild --jl

# Or build both C++ and Julia engines together
oxibuild --all

# Reclaim disk space anytime by removing the sysimage
oxibuild --julia clean  # or: oxibuild --jl --clean
```

Once built, the sysimage is stored in a **shared per-user cache** (`~/.cache/oxi/julia/oxi_sysimage_jl<M.m>_py<M.m>.so`, overridable via `OXI_JULIA_SYSIMAGE_DIR`), so **one build is automatically reused across all virtualenvs** on the machine and survives `pip install --upgrade oxi`. `oxiserver --julia` and `rundemo --julia` detect it automatically for **< 1 second startup** while keeping `oxi/server.jl` dynamically editable. A companion `.meta.json` sidecar records the Julia and Python versions used at build time; if either minor version changes later, Oxi safely falls back to standard JIT and prompts you to re-run `oxibuild --julia` (you can also set `OXI_JULIA_NO_SYSIMAGE=1` to bypass it manually).

## 5. Running the different server engines.

OxiServer is a polyglot engine. You can force the server to run on a specific engine using CLI flags:

```bash
# Run using the default engine (defaults to C++ engine if it is built, otherwise executes Python engine)
oxiserver app:app

# Run in development mode with live auto-reload on .py and config.json edits (alias: --reload)
oxiserver app:app --dev

# Choose a pluggable WebSocket protocol backend (default: oxi)
# Options: oxi, wsproto, websockets (>= 11.0), none, or module:callable
oxiserver app:app --ws wsproto

# Run using the C++ engine (requires `oxibuild` first)
oxiserver app:app --cpp

# Scale across multiple CPU cores with SO_REUSEPORT multi-worker mode (C++ or Python)
oxiserver app:app -w 4        # or --workers auto (also OXI_WORKERS / config.json "workers")

# Run using the pure Python engine (default fallback)
oxiserver app:app --python

# Run using the Julia engine (requires Julia to be installed)
oxiserver app:app --julia
```

## 6. Enabling Native TLS (HTTPS/WSS) & HTTP/2

OxiServer supports native TLS 1.2/1.3 with **ALPN `h2` / `http/1.1`** negotiation and a zero-dependency **RFC 9113 HTTP/2 + RFC 7541 HPACK** engine (supporting both `h2` over TLS and `h2c` cleartext prior knowledge) in both the **pure-Python engine** and the **C++ OpenSSL engine**.

```bash
# Generate a local self-signed dev certificate with oxi.tls
python3 -c 'from oxi.tls import generate_self_signed_cert; generate_self_signed_cert("cert.pem", "key.pem")'

# Launch OxiServer over HTTPS + HTTP/2 (ALPN h2) & WSS
oxiserver app:app -p 8443 --ssl-certfile cert.pem --ssl-keyfile key.pem
# Short aliases: --cert and --key (optional --ssl-ca-certs for mTLS)

# Verify HTTP/2 with curl
curl --http2 -k https://localhost:8443/
# Or cleartext HTTP/2 (h2c prior knowledge) on an HTTP port:
curl --http2-prior-knowledge http://localhost:8086/
```

TLS paths can also be supplied via `OXI_SSL_CERTFILE` / `OXI_SSL_KEYFILE` / `OXI_SSL_CA_CERTS` environment variables, `config.json` (`"ssl_certfile"`, `"ssl_keyfile"`, `"ssl_ca_certs"`), or programmatically:

```python
from oxi.server import run

run(app, host="0.0.0.0", port=8443, ssl_certfile="cert.pem", ssl_keyfile="key.pem")
```

When TLS is active, OxiServer automatically sets `scope["scheme"] = "https"` (`"wss"` for WebSockets) and `wsgi.url_scheme = "https"`, so `OxiApp` automatically marks session cookies `Secure`.

## 7. Zero-Dependency Reverse Proxy (HTTP, SSE & WebSockets)

Oxi ships with a zero-dependency ASGI 3.0 reverse proxy in `oxi.proxy` (`ReverseProxyApp`, `ProxyRouter`, and `mount_proxy`) that forwards HTTP/HTTPS requests, chunked/SSE streams, and bidirectional WebSockets.

### Mounting an Upstream onto an `OxiApp`

```python
from oxi import OxiApp, mount_proxy

app = OxiApp("My Gateway")

@app.get("/home")
async def home():
    return "Hello, World!"

# Proxies /tina and /tina/* -> https://tina.servepics.com/*
mount_proxy(app, "/tina", "https://tina.servepics.com")
```

Run it with `oxiserver app:app --port 8000`:

* `GET /home` is handled locally by `OxiApp` and returns `"Hello, World!"`.
* `GET /tina` strips `/tina` (`strip_prefix=True` by default) and forwards `GET /` over HTTPS (with SNI and `Host: tina.servepics.com`) to `https://tina.servepics.com/`.
* `GET /tina/foo/bar?x=1` (as well as `POST`, `PUT`, `PATCH`, `DELETE`, SSE, and WebSockets) forwards `/foo/bar?x=1` with headers, body, and streaming intact, while stripping RFC 9110 hop-by-hop headers and injecting `X-Forwarded-For`, `X-Forwarded-Proto`, `X-Forwarded-Host`, `X-Real-IP`, and `Via: 1.1 oxi`.

### Standalone Multi-Upstream Router & Round-Robin Load Balancing

```python
from oxi import ProxyRouter

gateway = ProxyRouter(
    {
        "/api": ["http://127.0.0.1:3001", "http://127.0.0.1:3002"],
        "/ws": "http://127.0.0.1:4000",
    },
    strip_prefix=True,
)
```

### Practical Notes for Proxying External Websites

1. **Root-relative assets & redirects**: Just like Nginx's `proxy_pass`, if an upstream website returns HTML with root-relative links (e.g. `<link href="/static/app.css">` or `Location: /login`), the browser will request `/static/app.css` from your server's root rather than `/tina/static/app.css`. APIs and subpath-aware apps work directly under any prefix; to proxy an entire external site seamlessly with its root assets, either route `/` in `ProxyRouter` or set `app.next = ReverseProxyApp("https://tina.servepics.com")` so local routes like `/home` are handled by `OxiApp` and everything else falls through to the upstream.
2. **Self-signed certificates & timeouts**: TLS certificate verification is enabled by default (`ssl_verify=True`). When proxying to an internal HTTPS upstream with a self-signed certificate, pass `ssl_verify=False` (and optionally adjust `timeout=15.0`).

## 8. Native SCGI Gateway (TCP & Unix Sockets)

Alongside out-of-the-box CGI/PHP support, Oxi provides a zero-dependency async SCGI 1.0 gateway in `oxi.scgi` (`SCGIApp` and `mount_scgi`) supporting both **TCP** (`"127.0.0.1:4000"`, `"scgi://127.0.0.1:4000"`) and **Unix domain sockets** (`"unix:///run/app.sock"` or `"/run/app.sock"`), plus round-robin worker pools:

```python
from oxi import OxiApp, SCGIApp, mount_scgi

app = OxiApp("SCGI Gateway")

# Mount an SCGI backend (TCP or Unix socket) under /scgi
mount_scgi(app, "/scgi", "127.0.0.1:4000")
mount_scgi(app, "/legacy", "unix:///run/legacy_scgi.sock")

# Or serve an SCGI worker pool directly with oxiserver:
scgi_pool = SCGIApp(["127.0.0.1:4001", "127.0.0.1:4002"], timeout=15.0)
```

`SCGIApp` encodes the request headers as a DJB netstring with `CONTENT_LENGTH` first and `SCGI=1` per the SCGI 1.0 specification, streams the response body over ASGI 3.0, and returns clean `502 Bad Gateway` / `504 Gateway Timeout` responses on backend errors.

## 9. Native FastCGI (FCGI 1.0) Client for PHP-FPM & FCGI Pools

Oxi also includes a zero-dependency async **FastCGI 1.0** client in `oxi.fcgi` (`FastCGIApp` and `mount_fcgi`) for persistent **PHP-FPM** daemons and external FastCGI application pools over **TCP** (`"127.0.0.1:9000"`, `"fcgi://127.0.0.1:9000"`) or **Unix domain sockets** (`"unix:///run/php/php-fpm.sock"`):

```python
from oxi import OxiApp, FastCGIApp, mount_fcgi

app = OxiApp("PHP-FPM Gateway")

# Mount a PHP-FPM directory under /php (auto-resolves SCRIPT_FILENAME + REDIRECT_STATUS=200)
mount_fcgi(app, "/php", "127.0.0.1:9000", document_root="/var/www/html")

# Or mount a front-controller PHP app (Laravel, Symfony, WordPress) over a Unix socket:
mount_fcgi(
    app,
    "/blog",
    "unix:///run/php/php8.3-fpm.sock",
    document_root="/var/www/blog/public",
    script_filename="/var/www/blog/public/index.php",
)

# Or run a standalone round-robin FastCGI pool directly under oxiserver:
php_pool = FastCGIApp(["127.0.0.1:9001", "127.0.0.1:9002"], document_root="/var/www/html")
```

`FastCGIApp` implements the binary FastCGI 1.0 record layer (`FCGI_BEGIN_REQUEST`, `FCGI_PARAMS` with 1/4-byte length encoding, `FCGI_STDIN`, streaming `FCGI_STDOUT`, `FCGI_STDERR` logging, and `FCGI_END_REQUEST`) with automatic 64 KiB record chunking and clean `502` / `504` handling.

## 10. Zero-Dependency Prometheus Metrics (`/metrics`)

Expose a Prometheus Text Exposition Format 0.0.4 `/metrics` endpoint (with request counts, status codes, latency histograms, response bytes, active HTTP/WebSocket connections, uptime, RSS memory, and custom counters/gauges/histograms) using `oxi.metrics`:

```python
from oxi import OxiApp, mount_metrics

app = OxiApp("My App")
registry = mount_metrics(app, "/metrics")  # pass auth_token="secret" to protect in production

orders = registry.counter("app_orders_total", "Completed orders", label_names=("plan",))

@app.post("/order")
async def create_order():
    orders.inc(plan="pro")
    return "ok"
```

You can also wrap any standard ASGI 3.0 application directly with `MetricsMiddleware(asgi_app, path="/metrics", auth_token=...)`.

## 11. Built-in Production Middlewares (CORS, GZip, Security Headers & Rate Limiting)

Attach zero-dependency production middlewares directly onto any `OxiApp` (or wrap any ASGI 3.0 app):

```python
from oxi import (
    OxiApp,
    enable_cors,
    enable_gzip,
    enable_security_headers,
    enable_rate_limit,
)

app = OxiApp("API")
enable_cors(app, allow_origins=["https://example.com"], allow_credentials=True)
enable_gzip(app, minimum_size=500)
enable_security_headers(app, content_security_policy="default-src 'self'")
enable_rate_limit(app, requests_per_window=100, window_seconds=60)
```

## 12. Next steps

*   Explore {doc}`Oxi Studio & Developer Toolbelt <studio>` (`oxi-studio`, `scaffolding`, `OxiModel`, `OxiAdmin`, and `VisualOxi`).

*   Read the {doc}`Architecture Guide <architecture>` to understand how the C++ and Python engines communicate.
    
*   Learn how to use the {doc}`OxiApp Framework <oxiapp>` for HTTP routing, path parameters, lifespan hooks, and mounting ASGI/WSGI apps.

*   Build interactive endpoints with {doc}`Real-Time: WebSockets & SSE <realtime>`.

*   Work with forms, file uploads, SQLite sessions, cookies, flash messages, and `@app.login_required` in {doc}`Forms, Sessions, Cookies & Auth <forms_sessions>`.

