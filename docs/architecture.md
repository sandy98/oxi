
Architecture
============

OxiServer is not just a web server; it is a **polyglot web ecosystem**. To achieve performance that rivals Nginx while maintaining the flexibility of Python, OxiServer uses a unique three-tier architecture.

The Three Tiers
---------------

When a request arrives at the server, it flows through three distinct layers:

1. **The C++ Fast Path (Static & CGI)**
2. **The Python Offload (ASGI/WSGI)**
3. **The Zero-Copy Socket Handoff**

Here is how they work together.

### 1\. The C++ Fast Path

If a request is for a static file (like an image, CSS, or HTML file) or a CGI script (like PHP or a `.sh` file), the C++ engine handles it entirely on its own.

* **Static files** are served using the Linux `sendfile()` syscall. This is a **zero-copy** operation, meaning the file goes directly from the filesystem cache to the network socket, completely bypassing userspace memory. This is why OxiServer can achieve transfer speeds of **1.45 GB/sec**.
* **CGI scripts** are executed using `posix_spawn()`. The C++ engine pipes the request body directly to the script's stdin and streams the output back to the client, parsing HTTP headers and `Status:` codes on the fly.

### 2\. The Python Offload

If a request is _not_ a static file (for example, a dynamic API route like `/api/users`), the C++ engine stops and looks for a Python application.

Instead of proxying the request over HTTP to a separate Python process (which is what Nginx + Gunicorn does), OxiServer **embeds the CPython interpreter directly inside the C++ process**.

The C++ server hands the raw socket file descriptor to an `asyncio` event loop running on a dedicated background thread. From that moment on, Python owns the connection.

### 3\. The Zero-Copy Socket Handoff

This is the secret sauce. When C++ hands the file descriptor to Python, there is **no data copying** and **no network overhead**.

The Python application reads from and writes to the exact same socket that the C++ engine accepted. The Python `asyncio` loop processes the HTTP request, runs the ASGI application, and sends the response directly back to the client.

Once the response is complete, the socket is closed by Python, and the C++ server is notified (via an atomic counter) that the thread is free.

The Polyglot Engines
--------------------

What makes OxiServer unique is that you can swap out the execution engine at runtime without changing a single line of Python code.

### The C++ Engine (`server`)

The flagship engine (`oxi/src/server.cpp`). It uses embedded CPython for dynamic routes, zero-copy `sendfile()` for static assets, a bounded `OxiThreadPool` (`OXI_CPP_THREADS`) with `SO_REUSEPORT` multi-worker scaling (`-w` / `--workers`), and native OpenSSL TLS 1.2/1.3 + HTTP/2 (`h2` / `h2c`). It is designed for maximum production performance.

### The Julia Engine (`server.jl`)

A high-performance engine written in Julia (`oxi/server.jl`), launched via `oxi/run_julia.py` (`--julia` / `--jl`). Unlike the C++ engine (which embeds CPython), the Julia engine spawns a dedicated Python ASGI/WSGI worker (`oxi/server.py --worker --worker-sock <path>`) and hands live TCP client file descriptors across a per-PID **Unix domain socket** (`OXI_JULIA_SOCK`, `/tmp/oxi_julia_python_<pid>.sock`) using POSIX `SCM_RIGHTS` ancillary messages.

Key capabilities of the Julia engine:

* **Full Protocol Conformance**: Serves static files directly from Julia with RFC 7233 `Range` (`206 Partial Content`) and `HEAD` support, streams `.mp3`/`.mp4` media, executes native CGI and `php-cgi` scripts, and delegates dynamic HTTP, Server-Sent Events (SSE), and RFC 6455 WebSocket connections (respecting `--ws` / `OXI_WS_BACKEND`) to the Python worker with zero payload copying.
* **Graceful ASGI Lifespan & Signal Handling**: `run_julia.py` translates `SIGTERM` to `SIGINT`; `server.jl` sets `Base.exit_on_sigint(false)` so `run_server`'s `finally` block sends `SIGTERM` to the Python worker, waits for `lifespan.shutdown` to complete, and unlinks the Unix socket cleanly.
* **AOT Sysimage Compilation (`oxibuild --julia` / `--jl`)**: To eliminate Julia's ~6–10s cold-start JIT warmup, `oxibuild --julia` compiles a custom `PackageCompiler.jl` sysimage (with `-O1` for lower peak LLVM memory and a free-RAM pre-check) using `oxi/julia_precompile.jl` into a shared per-user cache (`~/.cache/oxi/julia/oxi_sysimage_jl<M.m>_py<M.m>.{so|dylib|dll}` + `.meta.json`, overridable via `OXI_JULIA_SYSIMAGE_DIR`). One build is automatically shared across all virtualenvs and survives `pip install --upgrade oxi`. `run_julia.py` auto-detects the sysimage for **< 1s startup** while keeping `server.jl` dynamically editable, and safely falls back to standard JIT if the active Julia or Python minor version changes (or when `OXI_JULIA_NO_SYSIMAGE=1`).
* **Multi-Worker Ready**: Binds with `reuseport=true` and works with `-w` / `--workers` and `rundemo --jl`.

### The Python Engine (`server.py`)

A pure Python `asyncio` server (`--python` / `--py`). It has zero external dependencies (other than the standard library), supports native TLS 1.2/1.3, HTTP/2 (`h2` / `h2c`), `SO_REUSEPORT` multi-worker scaling, and also serves as the `--worker` backend for the Julia engine. It is the fallback engine and the most portable option.

The ASGI Lifespan Protocol
--------------------------

OxiServer is fully compliant with the ASGI Lifespan protocol across **all three engines** (`--cpp`, `--julia`, and `--python`, verified by `tests/test_conformance.py`). When a Python application is loaded, OxiServer sends a `lifespan.startup` event and **blocks the socket from accepting traffic** until the application sends `lifespan.startup.complete`, and dispatches `lifespan.shutdown` on `SIGINT`/`SIGTERM`.

If the app fails to start (e.g., a database connection fails), the server exits cleanly with code `1`. This ensures that your server never accepts requests before it is fully ready.

Unified Access & Error Logging
------------------------------

All three engines (`--cpp`, `--julia`, and `--python`) follow the same logging contract:

* **Dual Output**: Requests and errors are printed to the terminal (`stdout` / `stderr`) with ANSI styling while simultaneously written (with ANSI escape sequences stripped) to `logs/access.log` and `logs/error.log` (the `logs/` directory is created automatically when the server starts serving, never for `-v` / `--help`).
* **Engine Coordination**: In hybrid modes (C++ embedded Python and Julia's Python `--worker`), Python appends dynamic ASGI access/error entries to the shared `logs/access.log` and `logs/error.log` while the primary server engine owns shutdown archiving.
* **Automatic Shutdown Archiving**: On graceful exit (`SIGINT` / `SIGTERM`), both log files are flushed, closed, and renamed to `logs/access.<YYYY-MM-DD_HH-MM-SS>.log` and `logs/error.<YYYY-MM-DD_HH-MM-SS>.log` (appending `_<pid>` if a same-second collision occurs).

Why this Architecture?
----------------------

Most Python web servers (like Uvicorn or Gunicorn) are single-language. They do everything in Python, which means they are bottlenecked by the GIL and Python's memory management.

OxiServer is different. It delegates the "heavy lifting" (networking, static file I/O, process spawning) to a compiled language, and only uses Python for what it is best at: writing your application logic.

Design Philosophy: Batteries Included, Zero Lock-In
---------------------------------------------------

Beneath the polyglot server tiers sits a guiding principle that shapes both **OxiServer** and **OxiApp**: *bundle everything needed to be productive immediately, without locking the user into default choices*.

1. **Zero-Dependency Defaults**: Out of the box, Oxi provides native RFC 6455 WebSockets across all three engines, Server-Sent Events (SSE), multipart/JSON/URL-encoded form parsing, file uploads, SQLite-backed sessions, flash messages, templates, static file serving, and CGI/PHP — no extra packages or brittle dependency matrices required just to get started.
2. **Standards at Every Boundary**: Because OxiServer and OxiApp communicate strictly through **ASGI 3.0** and **WSGI**, neither side holds the other hostage. You can deploy an `OxiApp` behind Uvicorn, Hypercorn, or Daphne, or deploy FastAPI, Starlette, Flask, or Django on top of `OxiServer`.
3. **Composable & Replaceable Internals**: Sensible defaults should accelerate development, not constrain it. Applications can compose external ASGI/WSGI sub-apps (`app.mount`), customize fallback handling (`app.set_next`), swap WebSocket protocol engines (`--ws oxi|wsproto|websockets|none|module:callable`), plug in alternative session stores (`session_backend="sqlite"|"memory"|"cookie"|"redis"|"none"|"module:attr"`), and bring third-party libraries for templating or persistence whenever specialized capabilities are needed.
