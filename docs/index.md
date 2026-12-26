<p align="center">
  <img src="https://raw.githubusercontent.com/sandy98/oxi/main/oxi/apps/static/img/oxi_logo.png" alt="Oxi Logo" width="125px" />
</p>

# 🌍 Oxi: The Evolution of the Web

## 🚀 OxiServer: The Polyglot Python Web Engine

## 🚀 OxiApp: The Post-Modern ASGI Framework

> **Write Python once. Deploy it anywhere. At full speed.**

OxiServer is a high-performance, polyglot web ecosystem for serving Python applications. It allows you to ship the exact same `OxiApp` codebase to a **1.45 GB/sec C++ engine**, a **fast Julia engine**, or a **pure Python fallback** — with zero code changes.

It's not just another ASGI framework. It's a **unified server** and **batteries-included ASGI micro-framework** that serves static assets at wire speed, runs CGI and PHP natively, hosts ASGI/WSGI apps, speaks WebSockets and Server-Sent Events (SSE) out of the box, and handles forms, file uploads, and SQLite-backed sessions with zero external dependencies.

> 🌐 **Try Oxi Live:** Explore the running full-stack Demo App (Auth, Notes CRUD, Admin UI, VisualOxi Form Designer, WebSockets, SSE, and CGI/PHP) at **[https://oxidemo.servepics.com](https://oxidemo.servepics.com)**.

### 🧭 Philosophy: Batteries Included, Zero Lock-In

Oxi is designed to give you every building block expected of a modern web stack — routing, RFC 6455 WebSockets, SSE, form and upload parsing, sessions, flash messages, templates, static serving, and CGI/PHP — **ready to run out of the box**, without ever locking you into its defaults:

- **Any ASGI server can run `OxiApp`** (OxiServer, Uvicorn, Hypercorn, Daphne), and **`OxiServer` can run any ASGI or WSGI app** (OxiApp, FastAPI, Starlette, Flask, Django).
- **Any engine at deploy time**: ship the exact same Python code on the C++, Julia, or pure-Python engine.
- **Defaults, not walls**: sensible zero-dependency implementations work immediately, while standard ASGI/WSGI boundaries, `app.mount()`, `app.set_next()`, and pluggable backends keep your architecture open as your project grows.

---

```{toctree}
:maxdepth: 2
:caption: Getting Started

quickstart
architecture
```

```{toctree}
:maxdepth: 2
:caption: The Framework (OxiApp)

oxiapp
realtime
forms_sessions
studio
```

```{toctree}
:maxdepth: 2
:caption: API Reference

api
```

```{toctree}
:maxdepth: 2
:caption: Project History

credits
changelog
```
