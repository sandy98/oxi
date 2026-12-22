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

from tina.websocket import WebSocket, CONNECTED
from utils import encode_image, to_bytes, bytes_to_human_readable
from oxiapp import OxiApp
try:
    from oxi.auth_backends import hash_password, verify_password, create_jwt, verify_jwt
except ImportError:
    from auth_backends import hash_password, verify_password, create_jwt, verify_jwt
from static import static_app # type: ignore
from server import run
from apps.simple_wsgi import application as wsgi_app
from apps.flask_app import app as flask_app
from apps.simple_asgi import app as simple_asgi_app
from apps.fast_app import app as fast_app

app = OxiApp("Oxi Demo App")
app.next = static_app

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
    formstr = "<p style='font-size: 1.2rem; color: #888;'>Form data received:<br>"
    for k in form.keys():
        formstr += f"<b>{k}</b>: {form[k]}<br>"
    formstr += "</p>"
    link2nada = """
    <p>&nbsp;</p>
    <p style='font-size: 1.2rem;'>
    <a href='/nada'>The meaning of <strong>Nothing...</strong></a>
    <span>&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;</span>
    <a href='/test_visitors'><strong>Stress Test</strong></a>
    <span>&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;</span>
    <a href='/auth'><strong>Auth, Roles, CSRF &amp; JWT Demo</strong></a>
    </p>
    <hr>
    <p style='font-size: 1.2rem;'>
    <a href='/echoroom.html'><strong>Echo Websocket App</strong></a>
    <span>&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;</span>
    <a href='/chatroom.html'><strong>Have some chat!</strong></a>
    <span>&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;</span>
    <a href='/showtime'><strong>Show Time (SSE)</strong></a>
    </p>
    <hr>
    <p style='font-size: 1.2rem;'>
    <a href='/img'><strong>Images</strong></a>
    <span>&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;</span>
    <a href='/videos'><strong>Videos</strong></a>
    <span>&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;</span>
    <a href='/muzik'><strong>Music</strong></a>
    <span>&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;</span>
    <a href='/docs'><strong>Documents</strong></a>
    </p>
    <hr>
    <p style='font-size: 1.2rem;'>
        <a href='/oxi_info.php'><strong>PHP Info</strong></a>
        <span>&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;</span>
        <a href='/login_test'><strong>Form Handling Test / CGI-PHP (POST)</strong></a>
    </p>
    """
    return f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="UTF-8">
        <title>Hello, World!</title>
        <style>
            body {{
                font-family: 'Arial', sans-serif;
                font-size: 1.1rem;
                background-color: #f0f0f0;
                margin: 0;
                padding: 1rem;
            }}
            a {{
                text-decoration: none; 
                font-weight: bold; 
                color: green;
            }}  
        </style>
    </head>
    <body>    
    <h1 style="text-align: center; margin-top: 1.5rem; color: steelblue; font-family: 'Arial', sans-serif;">
        Hello from {app.name} / v.{app.version}!
    </h1>
    <p style="font-size: 2rem; font-weight: bold; color: #333;">You're visitor # {visitors}!</p>
    {formstr}
    {link2nada}
    </body>
    </html>
    """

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
    frm_pre_template = """
    <style>
        body {
            background: #f0f0f0;
        }
        div, input, select, option, button {
            font-size: 1.5rem;
        }
    </style>
    <div>
    <form method="POST">
        <p>
            <label>Code &nbsp;</label>
            <select name="code">
"""
    frm_post_template = """
            </select>    
        </p>
        <p>
            <label>Message &nbsp; </label>
            <input type="text" name="err_msg" value="Something went veeery wrong!" style="width: 50rem;" />
        </p>
        <p>
            <input type="reset" value="Reset" />
            <input type="submit" value="Submit" />
        <p>
    </form>
    </div>
    <hr>
    <div style="text-align: center;">
        <button onclick="location.href='/';">Home</button>
    </div>
"""
    options = ""
    for entry in HTTPStatus:
        options += f'<option value="{entry.value}">{entry.value} {entry.phrase}</option>' if entry.value > 399 else ""

    return f"{frm_pre_template}{options}{frm_post_template}"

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
    <style>
        body {
            font-family: sans-serif;
            margin: 0;
            padding: 2rem 1rem;
            background: #f5f5f5;
        }
        .clock {
            padding: 1em 1.5em;
            border-radius: 8px;
            color: white;
            background: #6f6f6f;
            margin: 1.5rem;
            margin-bottom: 0.5rem;
            text-align: center;
            min-width: 33%;
        }
        .centered {
            display: flex;
            flex-direction: row;
            justify-content: center;
        }
        .home-wrap {
            text-align: center;
            margin-top: 2.5rem;
        }
        .home-wrap button {
            padding: 0.5rem 1.25rem;
            font-size: 1rem;
            cursor: pointer;
        }
    </style>
</head>
<body>
    <div class="centered">
        <h1 id="clock" class="clock">Server time: --:--:--</h1>
    </div>
    <div class="centered">
        <h1 id="lclock" class="clock">Browser time: --:--:--</h1>
    </div>
    <div class="home-wrap">
        <button onclick="location.href='/';">Home</button>
    </div>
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
    <style>
        body {{ font-family: system-ui, sans-serif; background: #f4f6f8; color: #222; margin: 0; padding: 2rem 1rem; }}
        .card {{ max-width: 640px; margin: 0 auto 1.25rem; background: #fff; padding: 1.6rem 2rem; border-radius: 10px; box-shadow: 0 2px 10px rgba(0,0,0,0.06); }}
        h1, h2 {{ margin-top: 0; color: #00695c; }}
        label {{ display: block; margin-top: 0.75rem; font-weight: 600; }}
        input[type=text], input[type=password] {{ width: 100%; box-sizing: border-box; padding: 0.55rem; margin-top: 0.25rem; border: 1px solid #ccc; border-radius: 5px; font-size: 1rem; }}
        button, .btn {{ display: inline-block; margin-top: 1rem; padding: 0.55rem 1.1rem; border: none; border-radius: 5px; background: teal; color: #fff; font-size: 0.95rem; text-decoration: none; cursor: pointer; }}
        .btn-alt {{ background: #546e7a; }}
        .btn-danger {{ background: #c62828; }}
        .nav {{ display: flex; flex-wrap: wrap; gap: 0.6rem; margin-top: 1rem; }}
        code {{ background: #eef2f5; padding: 0.15rem 0.4rem; border-radius: 4px; }}
        pre {{ background: #263238; color: #eceff1; padding: 0.9rem; border-radius: 6px; overflow-x: auto; font-size: 0.85rem; }}
    </style>
</head>
<body>
    {body_html}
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
            <label for="username">Username</label>
            <input id="username" name="username" type="text" value="alice" required>
            <label for="password">Password</label>
            <input id="password" name="password" type="password" value="secret" required>
            <button type="submit">Sign In (CSRF-Protected)</button>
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
    user = await app.current_user()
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
    user = await app.current_user()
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


app.mount(wsgi_app, mounted_path="/wsgi")
app.mount(flask_app, mounted_path="/flask")
# app.mount(flask_app, mounted_path="/flask_json", src_path="/flask_json")
app.mount(simple_asgi_app, mounted_path="/simple_asgi")
app.mount(fast_app, mounted_path="/fast_app")


def main():
    filedir = os.path.dirname(os.path.abspath(__file__))
    os.chdir(filedir)
    import subprocess
    subprocess.run('clear')
    run(app, host='0.0.0.0', port=8086)

if __name__ == "__main__":
    # asyncio.run(run_dev_server(app, host="0.0.0.0", port=8086))
    main()