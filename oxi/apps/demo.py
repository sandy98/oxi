#!/usr/bin/env python3
# -*- coding: utf-8 -*-

# pyright: reportMissingImports=false

import asyncio, html, json, sys, os, threading, multiprocessing, random, secrets
from datetime import datetime
from mimetypes import types_map
from pathlib import Path
from http import HTTPStatus

types_map[".md"] = "text/markdown"
sep = os.path.sep

filepath = Path(__file__)
# print(str(filepath))
parentpath = filepath.parent
# print(str(parentpath))
grandparentpath = parentpath.parent
# print(str(grandparentpath))
sys.path.insert(0, str(parentpath))
sys.path.insert(0, str(grandparentpath))

try:
    from oxi.tina.websocket import WebSocket, CONNECTED
    from oxi.utils import encode_image, to_bytes, bytes_to_human_readable
    from oxi.oxiapp import OxiApp
    from oxi.auth_backends import hash_password, verify_password, create_jwt, verify_jwt
    from oxi.model import OxiDB, OxiModel, Field, ValidationError
    from oxi.admin import mount_admin
    from oxi.visualform import mount_visualform
    from oxi.proxy import mount_proxy
    from oxi.metrics import mount_metrics
    from oxi.static import static_app  # type: ignore
    from oxi.server import run
    from oxi.apps.simple_wsgi import application as wsgi_app
    from oxi.apps.flask_app import app as flask_app
    from oxi.apps.simple_asgi import app as simple_asgi_app
    from oxi.apps.fast_app import app as fast_app
except ImportError:
    from tina.websocket import WebSocket, CONNECTED
    from utils import encode_image, to_bytes, bytes_to_human_readable
    from oxiapp import OxiApp
    from auth_backends import hash_password, verify_password, create_jwt, verify_jwt
    from model import OxiDB, OxiModel, Field, ValidationError
    from admin import mount_admin
    from visualform import mount_visualform
    from proxy import mount_proxy
    from metrics import mount_metrics
    from static import static_app  # type: ignore
    from server import run
    from apps.simple_wsgi import application as wsgi_app
    from apps.flask_app import app as flask_app
    from apps.simple_asgi import app as simple_asgi_app
    from apps.fast_app import app as fast_app

app = OxiApp(
    "Oxi Demo App",
    template_dir=str(parentpath / "templates"),
    i18n=str(parentpath / "locales"),
    default_locale="en",
)
app.next = static_app

@app.get("/lang/<code:str>")
async def switch_language(code: str):
    app.set_locale(code)
    next_url = str(app.form.get("next", "/") or "/")
    if not next_url.startswith("/") or next_url.startswith("//"):
        next_url = "/"
    await app.redirect(next_url)

@app.get("/")
async def demo_root():
    return await app.render("index.html", version=app.version)

# _DEMO_INDEX_HTML = parentpath / "static" / "index.html"

# @app.get("/")
# async def demo_root():
#     if _DEMO_INDEX_HTML.is_file():
#         content = _DEMO_INDEX_HTML.read_text(encoding="utf-8")
#         return content.replace(
#             '<h1 id="oxi-hero-title">Welcome to Oxi</h1>',
#             f'<h1 id="oxi-hero-title">Welcome to Oxi v.{html.escape(str(app.version))}</h1>',
#             1,
#         ) 
#     return f"<h1>Welcome to Oxi v.{html.escape(str(app.version))}</h1>"

# @app.get("/api/version", content_type="application/json")
# async def demo_version():
#     return json.dumps({"version": str(app.version)})

visitors = 0
@app.get("/raise")
@app.get("/raise/<code:int>")
async def raise_error(code=500):
    msg = app.form.get("err_msg", "Something horrible happened!")
    await app.error(code, msg)

@app.get("/home")
async def index():
    global visitors
    visitors += 1
    form = app.form
    formstr = ""
    if form:
        items = "".join(
            f"<li><code>{html.escape(str(k))}</code>: {html.escape(str(form[k]))}</li>"
            for k in form.keys()
        )
        formstr = f"<div class='oxi-card'><h3>Form Data Received</h3><ul>{items}</ul></div>"
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{html.escape(app.name)}</title>
    <link rel="stylesheet" href="/css/index.css">
</head>
<body>
    <main class="oxi-container">
        <div class="oxi-card" style="text-align: center;">
            <img src="/img/oxi_logo.png" alt="Oxi Logo" class="oxi-logo">
            <h1>Hello from {html.escape(app.name)} / v.{html.escape(str(app.version))}!</h1>
            <p style="font-size: 1.25rem; font-weight: 700; color: var(--oxi-text);">
                You're visitor # {visitors}!
            </p>
            <div class="oxi-actions" style="justify-content: center;">
                <a class="oxi-btn" href="/">Main Menu</a>
                <a class="oxi-btn oxi-btn-accent" href="/about">About Oxi</a>
            </div>
        </div>
        {formstr}
        <div class="oxi-grid">
            <div class="oxi-feature-card">
                <h3>Demo Goodies</h3>
                <div class="oxi-actions">
                    <a class="oxi-btn" href="/auth">Auth Test</a>
                    <a class="oxi-btn oxi-btn-accent" href="/notes">Model CRUD</a>
                    <a class="oxi-btn oxi-btn-accent" href="/test_visitors">Stress Test</a>
                    <a class="oxi-btn oxi-btn-alt" href="/nada">Nothing...</a>
                </div>
            </div>
            <div class="oxi-feature-card">
                <h3>Real-Time</h3>
                <div class="oxi-actions">
                    <a class="oxi-btn" href="/chatroom.html">Chat (WS)</a>
                    <a class="oxi-btn oxi-btn-accent" href="/echoroom.html">Echo (WS)</a>
                    <a class="oxi-btn oxi-btn-alt" href="/showtime">Clock (SSE)</a>
                </div>
            </div>
            <div class="oxi-feature-card">
                <h3>Static &amp; Media</h3>
                <div class="oxi-actions">
                    <a class="oxi-btn oxi-btn-alt" href="/img">Images</a>
                    <a class="oxi-btn oxi-btn-alt" href="/videos">Videos</a>
                    <a class="oxi-btn oxi-btn-alt" href="/muzik">Music</a>
                    <a class="oxi-btn oxi-btn-alt" href="/documents">Documents</a>
                </div>
            </div>
            <div class="oxi-feature-card">
                <h3>CGI, PHP &amp; Forms</h3>
                <div class="oxi-actions">
                    <a class="oxi-btn oxi-btn-accent" href="/oxi_info.php">PHP Info</a>
                    <a class="oxi-btn" href="/login_test">Form &amp; Upload Test</a>
                    <a class="oxi-btn oxi-btn-alt" href="/test_error">Error Test</a>
                </div>
            </div>
        </div>
    </main>
    <footer class="oxi-footer">&copy; 2026 Domingo E. Savoretti &mdash; Oxi v.{html.escape(str(app.version))}</footer>
</body>
</html>"""

tlock = threading.Lock()
connections = []
messages = []
num_connected = multiprocessing.Value('i', 0)

@app.websocket('/chat')
async def do_some_chat(ws: WebSocket):  
    global num_connected 

    async def send_connected_list():
        userslist = list(filter(lambda name: name is not None, map(lambda conn: conn.username, connections)))
        await send2all({'type': 'users.list', 'list': userslist})

    async def send2all(msg):
        dirty_list: bool = False
        for conn in list(connections):
            try:
                if len(msg) and (conn.application_state == CONNECTED):
                    await conn.send_json(msg)
                else:
                    if conn in connections:
                        connections.remove(conn)
                    dirty_list = True
            except Exception:
                try:
                    await conn.close()
                except Exception:
                    pass
                if conn in connections:
                    connections.remove(conn)
                dirty_list = True
        
        if dirty_list:
            await send_connected_list()

    def random_color():
        return random.choice(['#008000', '#808000', '#0000FF', '#000080', '#FF00FF', '#A52A2A', '#FF8C00', '#808080'])

    try: 
        await ws.accept()
    except:
        return
    
    with num_connected.get_lock():
        num_connected.value += 1
        ws.name = f"Conn-{str(num_connected.value).zfill(5)}"
    with tlock:
        connections.append(ws)
        history = list(messages[-100:])
    for msg in history:
        try:
            await ws.send_json(msg)
        except:
            if ws in connections:
                connections.remove(ws)
            return await send_connected_list()
    while True:
        msg = None
        try:
            msg =await ws.receive_json()
        except:
            if ws in connections:
                connections.remove(ws)
            return await send_connected_list()

        if hasattr(msg, 'get'):
            msg_type = msg.get('type', None)
            if not msg_type:
                continue
        else:
            continue
        if msg_type == 'chat.msg':
            msg.update({'user_conn': ws.name, 'color': ws.color if hasattr(ws, 'color') else random_color()})
            with tlock:
                messages.append(msg)
                if len(messages) > 100:
                    del messages[:-100]
            await send2all(msg)
        elif msg_type == 'chat.file':
            data_url = msg.get('data', '')
            if isinstance(data_url, str) and data_url.startswith('data:') and len(data_url) <= 1_000_000:
                file_msg = {
                    'type': 'chat.file',
                    'user': msg.get('user') or ws.username or 'Anonymous',
                    'user_conn': ws.name,
                    'color': ws.color if hasattr(ws, 'color') else random_color(),
                    'filename': str(msg.get('filename') or 'attachment')[:255],
                    'mime': str(msg.get('mime') or 'application/octet-stream')[:128],
                    'size': int(msg.get('size', 0)) if isinstance(msg.get('size'), (int, float)) else 0,
                    'data': data_url,
                }
                with tlock:
                    messages.append(file_msg)
                    if len(messages) > 100:
                        del messages[:-100]
                await send2all(file_msg)
        elif msg_type == "register.user":
            ws.username = msg.get('user')
            ws.color = msg.get('color', random_color())
            msg.update({'color': ws.color})
            try:
                await ws.send_json(msg)
            except:
                if ws in connections:
                    connections.remove(ws)
                return await send_connected_list()
            await send2all({'type': 'chat.msg', 'user': 'Admin', 'color': 'blue', 'message': f'Say hi to {ws.username}'})
            await send_connected_list()
        elif msg_type == "register.color":
            ws.color = msg.get('color', random_color())
            try:
                await ws.send_json(msg)
            except:
                if ws in connections:
                    connections.remove(ws)
                return await send_connected_list()
        else:
            pass

@app.websocket("/echo")
async def echo(ws:WebSocket):
    await ws.accept()
    while True:
        data = await ws.receive_text()
        if len(data) == 0:
            continue
        # print(f"Eureka! Received: {data}")
        now = datetime.now()
        await ws.send_text(f"{data} - [Received: {now.strftime('%H:%M:%S')}]")
        await asyncio.sleep(0.01)


@app.get("/nada", content_type="text/html; charset=utf-8")
async def nada():
    return """<h1 style="text-align: center; font-family: Arial, sans-serif; color: steelblue;">Ex nihilo nihil fit.</h1>"""

@app.get("/visitors", content_type="text/plain")
async def get_visitors():
    global visitors
    await asyncio.sleep(0.1)  # Simulate some processing delay
    visitors += 1
    return f"{visitors}"

@app.get("/fvisitors", content_type="text/plain")
async def get_fvisitors():
    global visitors
    # await asyncio.sleep(0.1)  # Simulate some processing delay
    visitors += 1
    return f"{visitors}"

@app.get("/login_test")
async def login_test():
    return await app.redirect("/login.html")

@app.get("/test_visitors")
async def test_visitors():
    lines = ""
    path = f"{os.path.dirname(os.path.abspath(__file__))}{sep}static{sep}test_visitors.html"
    with open(path, "r", encoding="utf-8") as fp:
        lines = fp.read()
    return lines

@app.post("/handle_form")
async def handle_form():
    global visitors
    visitors += 1

    ret = """
    <style>
        body {
            font-family: Arial, Helvetica, sans-serif;
        }
    </style>
""" 
    content_type = to_bytes(app.scope and app.scope.get("_dict_headers", {}).get(b'content-type', 'Unknown')).decode('latin-1')
    ret += f"<h2><strong style='color: steelblue;'>Content-Type:&nbsp;</strong>{content_type}</h2><hr>"
    for form in app.forms:
        if "filename" in form:
            ret += f"<h3><strong style='color: steelblue;'>File:&nbsp;</strong>{form.get('filename', 'NN')}</h3>"
            ret += f"<h3><strong style='color: steelblue;'>Length:&nbsp;</strong>{bytes_to_human_readable(form.get('content-length', 0))}</h3>"
            mimetype = types_map.get(os.path.splitext(form.get('filename'))[1])
            if mimetype and mimetype.startswith("image"):
                encoded_img = encode_image(form.get('content'), mimetype)
                ret += f'<p><img src="{encoded_img}" style="max-width: 640px;" /></p>'
            elif mimetype and mimetype.startswith("text"):
                ret += f"<p><textarea readonly style='width: 90%; height: 15rem; font-size: 1.4rem;'>{form.get('content').decode('latin-1')}</textarea></p>"
            else:
                ret += f"<h3><strong style='color: steelblue;'>{form.get('name', 'NN')}</strong> = {form.get('content', b'Niente').decode('latin-1')}</h3>"
        else:
            for k, v in form.items():
                ret += f"<h3><strong style='color: steelblue;'>{k}</strong> = {v.decode('latin-1') if k == 'content' else v}</h3>"
        ret +="<hr>"
    ret += "<br><p style='text-align: center;'><button style='font-size: 1.5rem;' onclick='history.back();'>Back</button></p>"
    return ret


test_visitors.__doc__ = """
<!DOCTYPE html>
<html lang="es">
<head>
    <meta charset="UTF-8">
    <title>OxiServer Concurrency Test</title>
    <style>
        body { font-family: 'Arial', sans-serif; text-align: center; margin-top: 3rem; background: #f4f7f6; }
        .card { background: white; padding: 2rem; border-radius: 10px; display: inline-block; box-shadow: 0 4px 15px rgba(0,0,0,0.1); }
        input, button { font-size: 1.2rem; padding: 0.5rem; margin: 0.5rem; border-radius: 5px; border: 1px solid #ccc; }
        button { background: steelblue; color: white; cursor: pointer; border: none; font-weight: bold; }
        button:hover { background: #3a6073; }
        #resultado { font-size: 1.5rem; font-weight: bold; color: #333; margin-top: 1.5rem; display: block; }
    </style>
</head>
<body>
    <div class="card">
        <h2 style="color: steelblue;">Julia-OxiServer Stress Test</h2>
        <p>Define la cantidad de peticiones concurrentes a disparar:</p>
        <input type="number" id="nreqs" value="50" min="1" max="1000">
        <button onclick="sendRequests()">Disparar Fetch</button>
        <span id="resultado">Esperando acción...</span>
        <br>
        <label for="current" style="font-size: 1.2rem; color: #555;">Visitantes:</label>
        <span 
            style="padding: 10px; border: 1px solid; border-radius: 5px; border-color: steelblue; font-weight: bold; margin-top: 1.5rem; display: inline-block;" 
            id="current"
        >
            0
        </span>
    </div>

    <script>
        async function sendRequests() {
            const nreqs = parseInt(document.getElementById('nreqs').value);
            const resultadoSpan = document.getElementById('resultado');
            const currentSpan = document.getElementById('current');
            resultadoSpan.innerHTML = "🌀 Procesando ráfaga...";
            
            const start = performance.now();
            
            // Creamos un array de promesas fetch de ejecución inmediata
            const promesas = [];
            for (let i = 0; i < nreqs; i++) {
                promesas.push(
                    fetch('/fvisitors')
                        .then(res => res.text())
                        .catch(err => "Error")
                );
            }
            
            // Esperamos cooperativamente a que todas impacten y regresen
            const respuestas = await Promise.all(promesas);
            const end = performance.now();
            
            // Filtramos las exitosas para ver si hubo pérdidas (respuestas vacías)
            const exitosas = respuestas.filter(t => t !== "Error" && t.trim() !== "").length;
            const tiempoTotal = ((end - start) / 1000).toFixed(3);
            
            resultadoSpan.innerHTML = `✅ ¡Ráfaga Completada!<br>
                Recibidas: <span style="color: green;">${exitosas}/${nreqs}</span><br>
                Tiempo: <span style="color: steelblue;">${tiempoTotal}s</span>`;
            currentSpan.innerHTML = respuestas[respuestas.length - 1] || "0";
        }
    </script>
</body>
</html>
"""    

@app.get('/links_list')
async def ll():
    return app.links_list()

@app.get('/test_error')
async def get_test_error():
    options = "".join(
        f'<option value="{entry.value}">{entry.value} {entry.phrase}</option>'
        for entry in HTTPStatus
        if entry.value > 399
    )
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Error Test — Oxi Demo</title>
    <link rel="stylesheet" href="/css/index.css">
</head>
<body>
    <main class="oxi-container oxi-container-narrow">
        <div class="oxi-card">
            <h1 style="text-align: center;">HTTP Error Test</h1>
            <p style="color: var(--oxi-muted); text-align: center;">
                Pick any HTTP 4xx/5xx status code and custom message to preview Oxi's unified error page.
            </p>
            <form method="POST">
                <div class="oxi-field">
                    <label for="err-code">Status Code</label>
                    <select id="err-code" name="code">{options}</select>
                </div>
                <div class="oxi-field">
                    <label for="err-msg">Message</label>
                    <input id="err-msg" type="text" name="err_msg" value="Something went veeery wrong!">
                </div>
                <div class="oxi-actions">
                    <input type="submit" value="Trigger Error">
                    <input type="reset" value="Reset">
                    <a class="oxi-btn oxi-btn-alt" href="/">Home</a>
                </div>
            </form>
        </div>
    </main>
</body>
</html>"""

@app.post('/test_error')
async def post_test_error():
    code = app.form.get('code', 404)
    err_msg = app.form.get('err_msg', 'Unknown error.')
    await app.redirect(f"/raise/{code}?err_msg={err_msg}")

@app.sse('/ssetime')
async def sse_time():
    while True:
        signal = yield f"event: timeinfo\ndata: {datetime.now().strftime('%H:%M:%S')}\n\n"
        if signal == "stop":
            break
        await asyncio.sleep(1)

@app.get('/showtime')
async def show_time():
    return """<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Oxi SSE Time Example</title>
    <link rel="stylesheet" href="/css/index.css">
    <style>
        .clock {
            padding: 1.15rem 1.25rem;
            border-radius: 10px;
            color: #fff;
            background: #546e7a;
            margin: 0 0 1rem;
            text-align: center;
            font-variant-numeric: tabular-nums;
            font-size: clamp(1.3rem, 5vw, 1.9rem);
        }
        .clock-server {
            background: var(--oxi-primary);
        }
    </style>
</head>
<body>
    <main class="oxi-container oxi-container-narrow">
        <div class="oxi-card">
            <h1 style="text-align: center;">Server-Sent Events Clock</h1>
            <p style="color: var(--oxi-muted); text-align: center;">
                Live 1-second ticks pushed over <code>GET /ssetime</code> via <code>EventSource</code>.
            </p>
            <div id="clock" class="clock clock-server">Server time: --:--:--</div>
            <div id="lclock" class="clock">Browser time: --:--:--</div>
            <div class="oxi-actions" style="justify-content: center;">
                <a class="oxi-btn oxi-btn-alt" href="/">Home</a>
            </div>
        </div>
    </main>
    <script>
        const pad = (str, len) => {
            str = str.toString();
            const dif = len - str.length;
            if (dif <= 0) return str;
            return "0".repeat(dif) + str;
        };
        const getltime = () => {
            const d = new Date();
            return `${pad(d.getHours(), 2)}:${pad(d.getMinutes(), 2)}:${pad(d.getSeconds(), 2)}`;
        };
        const serverclock = document.getElementById('clock');
        const localclock = document.getElementById('lclock');
        let eSrc;
        const start_sse = () => {
            eSrc = new EventSource("/ssetime");
            eSrc.addEventListener('timeinfo', e => {
                serverclock.textContent = 'Server time: ' + e.data;
                localclock.textContent = 'Browser time: ' + getltime();
            });
        };
        start_sse();
        window.onbeforeunload = () => { if (eSrc) eSrc.close(); };
    </script>
</body>
</html>
"""


@app.get("/about")
async def about_oxi():
    py_ver = sys.version.split()[0]
    http_count = len(app.routes)
    ws_count = len(app.ws_routes)
    sse_count = len(app.sse_routes)
    sess_name = getattr(app.session_backend, "name", "sqlite")
    tpl_name = getattr(app.template_backend, "name", "tina")
    auth_name = getattr(app.auth_backend, "name", "session")
    i18n_name = getattr(app.i18n, "name", "none") if app.i18n else "none"
    cur_loc = app.locale
    lang_links = []
    for code, label in (("en", "EN"), ("es", "ES"), ("it", "IT")):
        active_cls = "oxi-btn" if cur_loc == code else "oxi-btn oxi-btn-alt"
        lang_links.append(
            f'<a class="{active_cls}" style="padding:0.25rem 0.65rem;font-size:0.82rem;" '
            f'href="/lang/{code}?next=/about">{label}</a>'
        )
    lang_bar = " ".join(lang_links)
    return f"""<!DOCTYPE html>
<html lang="{html.escape(cur_loc)}">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{html.escape(app.t("about.title"))} v.{html.escape(str(app.version))}</title>
    <link rel="stylesheet" href="/css/index.css">
</head>
<body>
    <main class="oxi-container">
        <section class="oxi-hero">
            <img src="/img/oxi_logo.png" alt="Oxi Logo" class="oxi-logo">
            <h1>{html.escape(app.t("about.title"))}</h1>
            <span class="oxi-badge">Version {html.escape(str(app.version))} &bull; Python {html.escape(py_ver)}</span>
            <div class="oxi-actions" style="justify-content:center;margin-top:0.75rem;">
                {lang_bar}
            </div>
        </section>

        <div class="oxi-card">
            <h2>{html.escape(app.t("about.philosophy_title"))}</h2>
            <p>
                <strong>Oxi</strong> combines a polyglot ASGI/WSGI server (<code>OxiServer</code> — available as a
                high-throughput <strong>C++</strong> engine, a <strong>Julia</strong> engine, and a pure
                <strong>Python</strong> engine) with a modern, lightweight ASGI framework (<code>OxiApp</code>).
            </p>
            <p>
                Every core capability ships ready to use with zero external dependencies — native RFC 6455 WebSockets,
                Server-Sent Events, SQLite WAL sessions, FIFO flash queues, multipart/JSON form &amp; file uploads,
                <code>TemplateLight</code> templating, built-in <code>i18n</code>, salted <code>scrypt</code> auth &amp; HS256 JWT, static serving,
                and CGI/PHP — while remaining completely pluggable (<code>jinja2</code>, <code>mako</code>,
                <code>redis</code>, <code>wsproto</code>, <code>websockets</code>, or your own custom backends) and
                interoperable with any ASGI or WSGI app.
            </p>
        </div>

        <div class="oxi-card">
            <h2>{html.escape(app.t("about.snapshot_title"))}</h2>
            <div class="oxi-specs">
                <div class="oxi-spec-item">
                    <span class="oxi-spec-label">{html.escape(app.t("about.oxi_version"))}</span>
                    <span class="oxi-spec-value">{html.escape(str(app.version))}</span>
                </div>
                <div class="oxi-spec-item">
                    <span class="oxi-spec-label">{html.escape(app.t("about.python_runtime"))}</span>
                    <span class="oxi-spec-value">{html.escape(py_ver)}</span>
                </div>
                <div class="oxi-spec-item">
                    <span class="oxi-spec-label">{html.escape(app.t("about.active_backends"))}</span>
                    <span class="oxi-spec-value">session={html.escape(sess_name)}, template={html.escape(tpl_name)}, auth={html.escape(auth_name)}, i18n={html.escape(i18n_name)}</span>
                </div>
                <div class="oxi-spec-item">
                    <span class="oxi-spec-label">{html.escape(app.t("about.registered_routes"))}</span>
                    <span class="oxi-spec-value">{http_count} HTTP &bull; {ws_count} WebSocket &bull; {sse_count} SSE</span>
                </div>
                <div class="oxi-spec-item">
                    <span class="oxi-spec-label">{html.escape(app.t("about.active_locale"))}</span>
                    <span class="oxi-spec-value">{html.escape(cur_loc)} ({html.escape(app.t("lang_name"))})</span>
                </div>
            </div>
        </div>

        <div class="oxi-card">
            <h2>{html.escape(app.t("about.credits_title"))}</h2>
            <p>
                <strong>TinA</strong> (Oxi's predecessor) was born out of the idea of creating a pure-Python,
                standard-library-only ASGI server. In turn, this idea was heavily influenced by the wonderful concepts
                and remarkable implementation exposed by
                <a href="https://github.com/eduardovra" target="_blank" rel="noopener">Eduardo Vieyra</a> in this series:
            </p>
            <ul>
                <li>
                    <a href="https://eduardovra.github.io/writing-a-python-web-server-from-scratch-part-1-http/" target="_blank" rel="noopener">Writing a Python Web Server From Scratch &mdash; Part 1: HTTP</a>
                </li>
                <li>
                    <a href="https://eduardovra.github.io/writing-a-python-web-server-from-scratch-part-2-websocket/" target="_blank" rel="noopener">Writing a Python Web Server From Scratch &mdash; Part 2: WebSocket</a>
                </li>
            </ul>
            <p>
                Oxi's zero-dependency <code>TemplateLight</code> engine was also inspired by
                <a href="https://nedbatchelder.com/" target="_blank" rel="noopener">Ned Batchelder</a>'s
                <em>Templite</em> design in
                <a href="https://aosabook.org/en/500L/a-template-engine.html" target="_blank" rel="noopener">A Template Engine (<em>500 Lines or Less</em>)</a>.
            </p>
        </div>

        <div class="oxi-card">
            <h2>{html.escape(app.t("about.lineage_title"))}</h2>
            <p>
                Oxi builds on the lessons of its predecessors — <strong>Bicchiere</strong> (2022, single-file WSGI +
                WebSockets) and <strong>TinA</strong> (ASGI + SSE + TemplateLight) — distilled into a fast,
                standards-compliant stack. It is dedicated in loving memory to <strong>Oxi</strong>, a faithful
                companion whose name lives on in every request this server handles.
            </p>
            <div class="oxi-actions">
                <a class="oxi-btn" href="https://oxi.readthedocs.io/{html.escape(cur_loc)}/latest/" target="_blank" rel="noopener">{html.escape(app.t("about.read_docs"))}</a>
                <a class="oxi-btn oxi-btn-accent" href="https://github.com/sandy98/oxi" target="_blank" rel="noopener">{html.escape(app.t("about.github_repo"))}</a>
                <a class="oxi-btn oxi-btn-accent" href="https://pypi.org/project/oxi/" target="_blank" rel="noopener">{html.escape(app.t("about.pypi_pkg"))}</a>
                <a class="oxi-btn oxi-btn-alt" href="/">{html.escape(app.t("about.home"))}</a>
            </div>
        </div>
    </main>
    <footer class="oxi-footer">
        &copy; 2026 Domingo E. Savoretti &mdash; Oxi v.{html.escape(str(app.version))}
    </footer>
</body>
</html>"""

# ---------------------------------------------------------------------------
# Auth Demo: Session Auth + scrypt passwords + CSRF + Roles + HS256 Bearer JWT
# ---------------------------------------------------------------------------

DEMO_AUTH_USERS = {
    "alice": {
        "username": "alice",
        "fullname": "Alice Admin",
        "email": "alice@oxi.local",
        "role": "admin",
        "password_hash": hash_password("secret"),
    },
    "bob": {
        "username": "bob",
        "fullname": "Bob Viewer",
        "email": "bob@oxi.local",
        "role": "viewer",
        "password_hash": hash_password("secret"),
    },
}
DEMO_JWT_SECRET = os.environ.get("OXI_AUTH_SECRET") or secrets.token_hex(32)


async def _render_auth_flashes() -> str:
    flashes = await app.get_flashes()
    if not flashes:
        return ""
    palette = {
        "success": ("#e8f5e9", "#2e7d32"),
        "info": ("#e3f2fd", "#1565c0"),
        "warning": ("#fff8e1", "#e65100"),
        "error": ("#ffebee", "#c62828"),
    }
    parts = []
    for f in flashes:
        bg, fg = palette.get(str(f.level), ("#eeeeee", "#333333"))
        parts.append(
            f'<div style="padding:0.7rem 1rem;margin-bottom:0.8rem;border-radius:6px;'
            f'background:{bg};color:{fg};border-left:4px solid {fg};font-weight:bold;">'
            f'[{html.escape(str(f.level).upper())}] {html.escape(str(f.msg))}</div>'
        )
    return "".join(parts)


def _auth_page(title: str, body_html: str) -> str:
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{html.escape(title)} — Oxi Auth Demo</title>
    <link rel="stylesheet" href="/css/index.css">
    <style>
        .card {{ background: var(--oxi-card); border: 1px solid var(--oxi-border); border-radius: var(--oxi-radius); box-shadow: var(--oxi-shadow); padding: 1.25rem; margin-bottom: 1rem; }}
        .nav {{ display: flex; flex-direction: column; gap: 0.6rem; margin-top: 1rem; }}
        .nav > * {{ width: 100%; }}
        .btn {{ display: inline-flex; align-items: center; justify-content: center; min-height: 44px; padding: 0.55rem 1.05rem; border-radius: 6px; background: var(--oxi-primary); color: #fff; font-weight: 600; text-decoration: none; }}
        .btn:hover {{ background: var(--oxi-primary-dark); text-decoration: none; }}
        .btn-alt {{ background: #546e7a; }}
        .btn-alt:hover {{ background: #3e525c; }}
        .btn-danger {{ background: var(--oxi-danger); }}
        .btn-danger:hover {{ background: #a31f1f; }}
        label {{ display: block; margin-top: 0.75rem; font-weight: 600; }}
        @media (min-width: 640px) {{
            .card {{ padding: 1.6rem 2rem; }}
            .nav {{ flex-direction: row; flex-wrap: wrap; }}
            .nav > * {{ width: auto; }}
        }}
    </style>
</head>
<body>
    <main class="oxi-container oxi-container-narrow">
        {body_html}
    </main>
</body>
</html>"""


@app.get("/auth")
async def auth_home():
    user = await app.current_user()
    flashes_html = await _render_auth_flashes()
    next_url = str(app.form.get("next", "") or "")
    if not (next_url.startswith("/") and not next_url.startswith("//")):
        next_url = ""
    csrf = app.session.get("csrf_token", "")
    status_html = (
        f"<p>Signed in as <strong>{html.escape(user['fullname'])}</strong> "
        f"(<code>{html.escape(user['username'])}</code>, role: <code>{html.escape(user['role'])}</code>)</p>"
        if user
        else "<p>Not signed in yet.</p>"
    )
    body = f"""
    <div class="card">
        <h1>Oxi Auth Demo</h1>
        {flashes_html}
        {status_html}
        <p style="font-size:0.92rem;color:#555;">
            Demo accounts (salted <code>scrypt</code> hashes):<br>
            &bull; <code>alice</code> / <code>secret</code> (role: <code>admin</code>)<br>
            &bull; <code>bob</code> / <code>secret</code> (role: <code>viewer</code>)
        </p>
        <form method="POST" action="/auth/login">
            <input type="hidden" name="csrf_token" value="{html.escape(csrf)}">
            <input type="hidden" name="next" value="{html.escape(next_url)}">
            <div class="oxi-field">
                <label for="username">Username</label>
                <input id="username" name="username" type="text" value="alice" required>
            </div>
            <div class="oxi-field">
                <label for="password">Password</label>
                <div class="oxi-pw-wrap">
                    <input id="password" name="password" type="password" value="secret" required>
                    <button type="button" class="oxi-pw-toggle" aria-label="Show password" title="Show/hide password" onclick="togglePassword('password', this)">
                        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"/><circle cx="12" cy="12" r="3"/></svg>
                    </button>
                </div>
            </div>
            <div class="oxi-actions" style="margin-top: 0.75rem;">
                <button type="submit">Sign In (CSRF-Protected)</button>
            </div>
        </form>
        <div class="nav">
            <a class="btn" href="/auth/dashboard">Dashboard (@login_required)</a>
            <a class="btn btn-alt" href="/auth/admin">Admin (@roles_required)</a>
            <a class="btn btn-danger" href="/auth/logout">Logout</a>
            <a class="btn btn-alt" href="/">Home</a>
        </div>
    </div>
    <div class="card">
        <h2>Bearer JWT API Test (HS256)</h2>
        <p style="font-size:0.92rem;color:#555;">
            Sign in above, then mint an HS256 token via <code>POST /auth/token</code> and call <code>GET /auth/api/me</code>.
        </p>
        <button type="button" onclick="mintAndCall()">Mint JWT &amp; Call /auth/api/me</button>
        <button type="button" class="btn-alt" onclick="callWithoutToken()">Call /auth/api/me (No Token → 401)</button>
        <pre id="jwt-out">Click a button to test Bearer JWT...</pre>
    </div>
    <script>
        const EYE_OPEN = '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"/><circle cx="12" cy="12" r="3"/></svg>';
        const EYE_OFF = '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M17.94 17.94A10.07 10.07 0 0 1 12 20c-7 0-11-8-11-8a18.45 18.45 0 0 1 5.06-5.94"/><path d="M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 11 8 11 8a18.5 18.5 0 0 1-2.16 3.19"/><line x1="1" y1="1" x2="23" y2="23"/></svg>';
        function togglePassword(inputId, btn) {{
            const inp = document.getElementById(inputId);
            const show = inp.type === 'password';
            inp.type = show ? 'text' : 'password';
            btn.innerHTML = show ? EYE_OFF : EYE_OPEN;
            btn.setAttribute('aria-label', show ? 'Hide password' : 'Show password');
        }}
        async function mintAndCall() {{
            const out = document.getElementById('jwt-out');
            const tokRes = await fetch('/auth/token', {{ method: 'POST' }});
            const tokData = await tokRes.json();
            if (!tokRes.ok) {{
                out.textContent = 'POST /auth/token -> ' + tokRes.status + '\\n' + JSON.stringify(tokData, null, 2);
                return;
            }}
            const meRes = await fetch('/auth/api/me', {{
                headers: {{ 'Authorization': 'Bearer ' + tokData.access_token }}
            }});
            const meData = await meRes.json();
            out.textContent = 'Token: ' + tokData.access_token.slice(0, 48) + '...\\n\\n'
                + 'GET /auth/api/me -> ' + meRes.status + '\\n'
                + JSON.stringify(meData, null, 2);
        }}
        async function callWithoutToken() {{
            const out = document.getElementById('jwt-out');
            const res = await fetch('/auth/api/me');
            out.textContent = 'GET /auth/api/me (no token) -> ' + res.status + '\\n'
                + JSON.stringify(await res.json(), null, 2);
        }}
    </script>
    """
    return _auth_page("Sign In", body)


@app.post("/auth/login")
@app.csrf_protect(redirect_to="/auth", failure_msg="Invalid or missing CSRF token.")
async def auth_login():
    username = str(app.form.get("username", "")).strip()
    password = str(app.form.get("password", ""))
    next_url = str(app.form.get("next", "") or "")
    if not (next_url.startswith("/") and not next_url.startswith("//")):
        next_url = "/auth/dashboard"

    record = DEMO_AUTH_USERS.get(username)
    if record and verify_password(password, record["password_hash"]):
        await app.login({
            "username": record["username"],
            "fullname": record["fullname"],
            "email": record["email"],
            "role": record["role"],
        })
        await app.flash(f"Welcome back, {record['fullname']}! Session ID rotated.", "success")
        await app.redirect(next_url)
        return b""

    await app.flash("Invalid username or password.", "error")
    await app.redirect("/auth")
    return b""


@app.get("/auth/dashboard")
@app.login_required(redirect_to="/auth", failure_msg="Please sign in to view the dashboard.", next_param="next")
async def auth_dashboard():
    user = (await app.current_user()) or {}
    flashes_html = await _render_auth_flashes()
    body = f"""
    <div class="card">
        <h1>Dashboard</h1>
        {flashes_html}
        <p><strong>User:</strong> {html.escape(user['fullname'])} (<code>{html.escape(user['username'])}</code>)</p>
        <p><strong>Email:</strong> {html.escape(user['email'])}</p>
        <p><strong>Role:</strong> <code>{html.escape(user['role'])}</code></p>
        <p><strong>Active Session ID:</strong> <code>{html.escape(str(app.session_id)[:20])}...</code></p>
        <div class="nav">
            <a class="btn" href="/auth/admin">Admin Panel (@roles_required)</a>
            <a class="btn btn-alt" href="/auth">Back to Auth Demo</a>
            <a class="btn btn-danger" href="/auth/logout">Logout</a>
            <a class="btn btn-alt" href="/">Home</a>
        </div>
    </div>
    """
    return _auth_page("Dashboard", body)


@app.get("/auth/admin")
@app.roles_required(
    "admin",
    redirect_to="/auth/dashboard",
    failure_msg="Please sign in first.",
    forbidden_msg="Admins only! Try signing in as 'alice' (role: admin).",
)
async def auth_admin():
    user = (await app.current_user()) or {}
    flashes_html = await _render_auth_flashes()
    body = f"""
    <div class="card">
        <h1>Admin Panel</h1>
        {flashes_html}
        <p>Access granted to <strong>{html.escape(user['fullname'])}</strong> (role: <code>{html.escape(user['role'])}</code>).</p>
        <div class="nav">
            <a class="btn" href="/auth/dashboard">Dashboard</a>
            <a class="btn btn-alt" href="/auth">Auth Demo</a>
            <a class="btn btn-danger" href="/auth/logout">Logout</a>
        </div>
    </div>
    """
    return _auth_page("Admin Panel", body)


@app.get("/auth/logout")
async def auth_logout():
    await app.logout()
    await app.flash("You have been signed out.", "info")
    await app.redirect("/auth")
    return b""


@app.post("/auth/token", content_type="application/json")
async def auth_issue_token():
    user = await app.current_user()
    if not user:
        await app._on_unauthorized(api=True, failure_msg="Sign in at /auth first to mint a demo JWT.")
        return b""
    token = create_jwt(
        {"sub": user["username"], "fullname": user["fullname"], "role": user["role"]},
        DEMO_JWT_SECRET,
        expires_in=300,
    )
    return json.dumps({"access_token": token, "token_type": "Bearer", "expires_in": 300})


@app.get("/auth/api/me", content_type="application/json")
async def auth_api_me():
    auth_hdr = ""
    for k, v in (app.scope or {}).get("headers", []):
        if bytes(k).lower() == b"authorization":
            auth_hdr = bytes(v).decode("latin-1")
            break
    token = auth_hdr[7:].strip() if auth_hdr.lower().startswith("bearer ") else ""
    claims = verify_jwt(token, DEMO_JWT_SECRET) if token else None
    if not claims:
        await app._on_unauthorized(api=True, failure_msg="Missing or invalid Bearer JWT.")
        return b""
    return json.dumps({"authenticated": True, "claims": claims})


# ---------------------------------------------------------------------------
# OxiModel CRUD Demo: Zero-dependency async SQLite Notes Manager (/notes)
# ---------------------------------------------------------------------------

demo_notes_db = OxiDB(os.path.join(os.getcwd(), "data", "demo_notes.sqlite"))


class DemoNote(OxiModel):
    __db__ = demo_notes_db
    __table__ = "demo_notes"

    id: int = Field(primary_key=True, auto_increment=True)
    title: str = Field(required=True, max_length=120, label="Title", placeholder="e.g. Try Oxi Studio")
    category: str = Field(default="general", choices=["general", "work", "idea"], label="Category")
    done: bool = Field(default=False, label="Done")
    created_at: str = Field(field_type="datetime", auto_now_add=True, editable=False)


class DemoContact(OxiModel):
    __db__ = demo_notes_db
    __table__ = "demo_contacts"

    id: int = Field(primary_key=True, auto_increment=True)
    name: str = Field(required=True, max_length=80, label="Full Name", placeholder="e.g. Ada Lovelace")
    email: str = Field(field_type="email", required=True, label="Email", placeholder="ada@example.com")
    team: str = Field(default="engineering", choices=["engineering", "design", "ops", "community"], label="Team")
    active: bool = Field(default=True, label="Active")
    notes: str = Field(field_type="textarea", default="", label="Notes", show_in_list=False)
    created_at: str = Field(field_type="datetime", auto_now_add=True, editable=False)


demo_notes_db.bind(app)
_demo_notes_ready = False


async def _ensure_demo_notes() -> None:
    global _demo_notes_ready
    if _demo_notes_ready:
        return
    await DemoNote.create_table()
    await DemoContact.create_table()
    if await DemoNote.count() == 0:
        await DemoNote.create(title="Explore OxiModel async SQLite CRUD", category="work", done=False)
        await DemoNote.create(title="Try Oxi Studio scaffolding --demo", category="idea", done=True)
    if await DemoContact.count() == 0:
        await DemoContact.create(name="Alice Admin", email="alice@example.com", team="engineering", active=True, notes="Lead maintainer")
        await DemoContact.create(name="Bob Builder", email="bob@example.com", team="ops", active=True, notes="Deployment & testing")
    _demo_notes_ready = True


@app.get("/notes")
async def notes_list():
    await _ensure_demo_notes()
    q = str(app.form.get("q", "") or "").strip()
    status_filter = str(app.form.get("status", "all") or "all").strip().lower()
    where = {}
    if status_filter == "open":
        where["done"] = False
    elif status_filter == "done":
        where["done"] = True
    notes = await DemoNote.filter(search=q or None, order_by="-id", **where)
    total = await DemoNote.count()
    flashes_html = await _render_auth_flashes()
    csrf = app.session.get("csrf_token", "")

    rows_html = []
    for n in notes:
        badge_bg = "#e8f5e9" if n.done else "#fff8e1"
        badge_fg = "#2e7d32" if n.done else "#e65100"
        state_lbl = "Done" if n.done else "Open"
        title_style = "text-decoration:line-through;color:var(--oxi-muted);" if n.done else "font-weight:700;"
        rows_html.append(
            f'<div class="oxi-spec-item" style="display:flex;flex-direction:column;gap:0.5rem;">'
            f'  <div style="display:flex;justify-content:space-between;align-items:center;gap:0.5rem;flex-wrap:wrap;">'
            f'    <span style="{title_style}">{html.escape(n.title)}</span>'
            f'    <span class="oxi-badge" style="background:{badge_bg};color:{badge_fg};">{state_lbl} &bull; {html.escape(n.category)}</span>'
            f'  </div>'
            f'  <div class="oxi-actions" style="margin-top:0.25rem;">'
            f'    <form method="POST" action="/notes/{n.id}/toggle" style="margin:0;">'
            f'      <input type="hidden" name="csrf_token" value="{html.escape(csrf)}">'
            f'      <button type="submit" class="oxi-btn oxi-btn-accent" style="min-height:36px;padding:0.35rem 0.75rem;font-size:0.88rem;">'
            f'        {"Reopen" if n.done else "Mark Done"}'
            f'      </button>'
            f'    </form>'
            f'    <form method="POST" action="/notes/{n.id}/delete" style="margin:0;">'
            f'      <input type="hidden" name="csrf_token" value="{html.escape(csrf)}">'
            f'      <button type="submit" class="oxi-btn oxi-btn-danger" style="min-height:36px;padding:0.35rem 0.75rem;font-size:0.88rem;">Delete</button>'
            f'    </form>'
            f'  </div>'
            f'</div>'
        )
    list_block = (
        "".join(rows_html)
        if rows_html
        else '<p style="color:var(--oxi-muted);text-align:center;">No notes match your filter.</p>'
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>OxiModel Notes CRUD — Oxi Demo</title>
    <link rel="stylesheet" href="/css/index.css">
</head>
<body>
    <main class="oxi-container oxi-container-narrow">
        <div class="oxi-card">
            <h1 style="text-align:center;">OxiModel CRUD Demo</h1>
            <p style="color:var(--oxi-muted);text-align:center;">
                Zero-dependency async SQLite WAL via <code>DemoNote(OxiModel)</code> &bull; Total notes: <strong>{total}</strong>
            </p>
            {flashes_html}
            <form method="POST" action="/notes/create">
                <input type="hidden" name="csrf_token" value="{html.escape(csrf)}">
                <div class="oxi-field">
                    <label for="note-title">New Note</label>
                    <input id="note-title" name="title" type="text" placeholder="e.g. Build Oxi Admin UI" required maxlength="120">
                </div>
                <div class="oxi-field">
                    <label for="note-cat">Category</label>
                    <select id="note-cat" name="category">
                        <option value="general">General</option>
                        <option value="work">Work</option>
                        <option value="idea">Idea</option>
                    </select>
                </div>
                <div class="oxi-actions">
                    <button type="submit">Add Note</button>
                    <a class="oxi-btn oxi-btn-accent" href="/admin">Admin UI</a>
                    <a class="oxi-btn oxi-btn-accent" href="/notes/json">JSON API</a>
                    <a class="oxi-btn oxi-btn-alt" href="/">Home</a>
                </div>
            </form>
        </div>

        <div class="oxi-card">
            <form method="GET" action="/notes" style="margin-bottom:1rem;">
                <div class="oxi-grid">
                    <div class="oxi-field" style="margin:0;">
                        <label for="note-q">Search</label>
                        <input id="note-q" name="q" type="text" value="{html.escape(q)}" placeholder="Filter by title or category...">
                    </div>
                    <div class="oxi-field" style="margin:0;">
                        <label for="note-status">Status</label>
                        <select id="note-status" name="status">
                            <option value="all" {"selected" if status_filter == "all" else ""}>All</option>
                            <option value="open" {"selected" if status_filter == "open" else ""}>Open</option>
                            <option value="done" {"selected" if status_filter == "done" else ""}>Done</option>
                        </select>
                    </div>
                </div>
                <div class="oxi-actions">
                    <button type="submit" class="oxi-btn oxi-btn-accent">Filter</button>
                    <a class="oxi-btn oxi-btn-alt" href="/notes">Reset</a>
                </div>
            </form>
            <div style="display:flex;flex-direction:column;gap:0.65rem;">
                {list_block}
            </div>
        </div>
    </main>
</body>
</html>"""


@app.post("/notes/create")
@app.csrf_protect(redirect_to="/notes", failure_msg="Invalid or missing CSRF token.")
async def notes_create():
    await _ensure_demo_notes()
    try:
        cleaned = DemoNote.from_form(app.form)
        await DemoNote.create(**cleaned)
        await app.flash("Note created!", "success")
    except ValidationError as exc:
        await app.flash("; ".join(exc.errors.values()), "error")
    await app.redirect("/notes")
    return b""


@app.post("/notes/<note_id:int>/toggle")
@app.csrf_protect(redirect_to="/notes", failure_msg="Invalid or missing CSRF token.")
async def notes_toggle(note_id: int):
    await _ensure_demo_notes()
    note = await DemoNote.get(note_id)
    if note is not None:
        await note.update(done=not note.done)
        await app.flash(f"Updated '{note.title}'.", "info")
    await app.redirect("/notes")
    return b""


@app.post("/notes/<note_id:int>/delete")
@app.csrf_protect(redirect_to="/notes", failure_msg="Invalid or missing CSRF token.")
async def notes_delete(note_id: int):
    await _ensure_demo_notes()
    note = await DemoNote.get(note_id)
    if note is not None:
        await note.delete()
        await app.flash(f"Deleted '{note.title}'.", "warning")
    await app.redirect("/notes")
    return b""


@app.get("/notes/json", content_type="application/json")
async def notes_json():
    await _ensure_demo_notes()
    notes = await DemoNote.all(order_by="-id")
    return json.dumps({
        "schema": DemoNote.schema(),
        "items": [n.to_dict() for n in notes],
    }, ensure_ascii=False, indent=2)


# ---------------------------------------------------------------------------
# Oxi Admin UI Demo (/admin) — permissive in demo, admin-protected by default
# ---------------------------------------------------------------------------

async def _demo_admin_on_access(app_inst: OxiApp, user) -> None:
    await _ensure_demo_notes()
    is_admin = bool(user and app_inst._user_has_roles(user, ["admin"]))
    uname = (user.get("username") if isinstance(user, dict) else getattr(user, "username", "")) if user else ""
    notice_key = f"admin:{uname}" if is_admin else f"nonadmin:{uname or 'guest'}"
    if app_inst.session.get("_demo_admin_notice") != notice_key:
        app_inst.session["_demo_admin_notice"] = notice_key
        if is_admin:
            await app_inst.flash(f"Admin user connected ({uname}).", "info")
        elif uname:
            await app_inst.flash(
                f"Demo mode: '{uname}' is not an admin. Access is allowed here for demo purposes "
                f"(by default /admin requires the 'admin' role — sign in as 'alice' at /auth).",
                "warning",
            )
        else:
            await app_inst.flash(
                "Demo mode: browsing Admin UI without admin privileges. "
                "By default /admin requires the 'admin' role (sign in as 'alice' at /auth).",
                "warning",
            )


mount_admin(
    app,
    models=[DemoNote, DemoContact],
    prefix="/admin",
    title="Oxi Demo Admin",
    roles=None,
    require_login=False,
    login_url="/auth",
    home_url="/",
    on_access=_demo_admin_on_access,
)

mount_visualform(
    app,
    prefix="/visualform",
    title="VisualOxi — Demo Form Designer",
    models=[DemoNote, DemoContact],
    allow_save=False,
    home_url="/",
)


app.mount(wsgi_app, mounted_path="/wsgi")
app.mount(flask_app, mounted_path="/flask")
# app.mount(flask_app, mounted_path="/flask_json", src_path="/flask_json")
app.mount(simple_asgi_app, mounted_path="/simple_asgi")
app.mount(fast_app, mounted_path="/fast_app")
mount_proxy(app, "/tina", "https://tina.servepics.com")
mount_metrics(app, "/metrics")


def main():
    filedir = os.path.dirname(os.path.abspath(__file__))
    os.chdir(filedir)
    import subprocess
    subprocess.run('clear')
    run(app, host='0.0.0.0', port=8086)

if __name__ == "__main__":
    # asyncio.run(run_dev_server(app, host="0.0.0.0", port=8086))
    main()