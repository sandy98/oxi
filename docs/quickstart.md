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
scaffolding my_app
cd my_app
```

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

## 4. Compile the C++ Engine (Optional)

OxiServer ships with a fully functional Python server out of the box. However, if you want maximum performance (up to 1.45 GB/sec for static files, and embedded Python for dynamic routes), you can compile the bundled C++ engine.
```bash
oxibuild
```

The `oxibuild` command will automatically detect your C++ compiler. If you have a C++23 compatible compiler (like GCC 14+ or Clang 16+), it will compile the server binary in seconds.

(Note: On Ubuntu 22.04, you may need to install GCC 14. The oxibuild script will provide exact instructions if your compiler is too old).

Once compiled, `oxiserver` will automatically detect and use the C++ engine:

```bash
oxiserver app:app
```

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

## 7. Next steps

*   Explore {doc}`Oxi Studio & Developer Toolbelt <studio>` (`oxi-studio`, `scaffolding`, `OxiModel`, `OxiAdmin`, and `VisualOxi`).

*   Read the {doc}`Architecture Guide <architecture>` to understand how the C++ and Python engines communicate.
    
*   Learn how to use the {doc}`OxiApp Framework <oxiapp>` for HTTP routing, path parameters, lifespan hooks, and mounting ASGI/WSGI apps.

*   Build interactive endpoints with {doc}`Real-Time: WebSockets & SSE <realtime>`.

*   Work with forms, file uploads, SQLite sessions, cookies, flash messages, and `@app.login_required` in {doc}`Forms, Sessions, Cookies & Auth <forms_sessions>`.

