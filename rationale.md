# Oxi — Architectural Rationale

Oxi (`OxiServer` & `OxiApp`) is designed around a simple premise: **a Python web developer shouldn't have to choose between zero-dependency productivity and long-term architectural freedom.**

---

## 1. What Makes Oxi Distinctive

### Batteries Included, Zero Lock-In
Most Python web ecosystems force a binary choice: either a bare-bones micro-framework where you assemble ten third-party libraries by hand, or a heavy monolith that resists swapping components out.

Oxi takes a middle path:
- **Zero external dependencies out of the box**: native RFC 6455 WebSockets, SQLite WAL sessions, FIFO flash queues, `TemplateLight`, salted `scrypt` & HS256 JWT auth, CSRF protection, `OxiModel` async SQLite ORM, `OxiAdmin`, `VisualOxi`, static serving, and CGI/PHP all work immediately after `pip install oxi`.
- **Pluggable at every layer**: sessions (`session_backends`), templates (`template_backends` — Tina, Jinja2, Mako), authentication (`auth_backends` — Session, JWT, Basic, API Key, Composite), WebSockets (`ws_backends`), and databases (`DatabaseBackend`) all sit behind clean interfaces, alongside standard ASGI/WSGI boundaries (`app.mount()`, `app.set_next()`).

### Polyglot Runtime Architecture
The exact same `OxiApp` (or any standard ASGI/WSGI app such as FastAPI, Starlette, Flask, or Django) can be deployed across three distinct server engines with zero application code changes:
- **C++ Engine** (`oxi/src/server.cpp`): `sendfile`, `posix_spawn()` CGI/PHP, HTTP Range video streaming, and raw socket FD handoff to embedded CPython.
- **Julia Engine** (`oxi/server.jl`): Unix-socket IPC runtime.
- **Pure-Python Engine** (`oxi/server.py`): portable zero-compile fallback.

Clean packaging separation (`oxibuild` + `oxi/server.stub`) keeps PyPI wheels lightweight and platform-independent (`py3-none-any`) while letting Linux/macOS deployments compile the native C++ binary on demand.

### Vertical Integration (`Oxi Studio`)
Every piece of **Oxi Studio** speaks one shared schema language (`OxiModel.schema()`):
- Declarative **`OxiModel` + `OxiDB`** definitions drive async SQLite WAL persistence, non-destructive column migrations, and form validation (`Model.from_form()`).
- **`OxiAdmin`** (`mount_admin`) introspects those models to generate a role-protected, mobile-first CRUD dashboard with search, sorting, pagination, foreign-key dropdowns, and CSV/JSON export.
- **`VisualOxi`** (`visualoxi` / `mount_visualform`) imports `OxiModel` schemas onto a browser-based drag-and-drop canvas and generates clean HTML5/TemplateLight, `OxiModel` Python classes, and `OxiApp` routes.
- **`oxi-studio`** unites `rundemo`, `scaffolding`, `visualoxi`, `oxiserver`, `oxibuild`, and `OxiModel` inspection under a single CLI.

### Production-Tested Heritage
Evolving from **Bicchiere → TinA → Oxi**, the framework's ergonomics (request-scoped `contextvars`, stateless route resolution, multipart uploads via `app.forms`/`app.files`, SSE streaming, flash queues, and error handling) are shaped by real production workloads rather than abstract theory.

---

## 2. Where Oxi Shines Today

- **Rapid delivery for web apps, internal tools, and self-hosted services**: Going from `oxi-studio scaffold myapp` to a mobile-first site with auth, models, Admin UI, WebSockets, SSE, and CGI/PHP takes minutes with a single `pip install oxi`.
- **Reliability & security defaults**:
  - Request-isolated state via `contextvars` and concurrency-safe `Route.resolve()`.
  - Session-ID rotation on login, constant-time CSRF verification, and salted `scrypt` password hashing.
  - SQLite WAL mode with `foreign_keys=ON`, `busy_timeout=5000`, and loop-independent locking.
  - Strict path-traversal protection across static files, template `{#include #}`, and VisualOxi form persistence.
