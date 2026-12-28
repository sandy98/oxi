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

EXTERNAL_APPS: dict[str, tuple[str, str]] = {
    "admin": ("Oxi Demo Admin UI", "/admin"),
    "visualform": ("VisualOxi Form Designer", "/visualform"),
    "metrics": ("Prometheus Metrics", "/metrics"),
    "wsgi": ("Simple WSGI App", "/wsgi"),
    "flask": ("Flask WSGI App", "/flask"),
    "simple_asgi": ("Simple ASGI App", "/simple_asgi"),
    "fast_app": ("FastAPI ASGI App", "/fast_app"),
    "tina": ("Tina Demo Site (Proxy)", "/tina"),
    "php_info": ("PHP Info", "/oxi_info.php"),
    "cgi_hello_c": ("CGI: Hello C", "/cgi-bin/hello"),
    "cgi_hello_py": ("CGI: Hello Python", "/cgi-bin/hello.py"),
    "cgi_hello_rb": ("CGI: Hello Ruby", "/cgi-bin/hello.rb"),
    "cgi_hello_sh": ("CGI: Hello Bash", "/cgi-bin/hello.sh"),
    "cgi_hello_java": ("CGI: Hello Java", "/cgi-bin/hello.java"),
    "cgi_printenv_pl": ("CGI: Print Env (Perl)", "/cgi-bin/printenv.pl"),
    "cgi_printenv_py": ("CGI: Print Env (Python)", "/cgi-bin/printenv.py"),
}


async def _render_page(template_name: str, **context):
    cur_path = str((app.scope or {}).get("path", "/") or "/")
    context.setdefault("version", app.version)
    context.setdefault("current_path", cur_path)
    context.setdefault("locale_upper", app.locale.upper())
    return await app.render(template_name, **context)


@app.get("/lang/<code:str>")
async def switch_language(code: str):
    app.set_locale(code)
    next_url = str(app.form.get("next", "/") or "/")
    if not next_url.startswith("/") or next_url.startswith("//"):
        next_url = "/"
    await app.redirect(next_url)

@app.get("/")
async def demo_root():
    return await _render_page("index.html")

@app.get("/ext/<app_key:str>")
async def external_app_frame(app_key: str):
    entry = EXTERNAL_APPS.get(app_key)
    if entry is None:
        await app.error(404, f"Unknown external app: {html.escape(app_key)}")
        return b""
    ext_title, iframe_src = entry
    return await _render_page("iframe.html", ext_title=ext_title, iframe_src=iframe_src)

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
    return await _render_page(
        "home.html",
        app_name=html.escape(app.name),
        visitors=visitors,
        formstr=formstr,
    )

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
    return await _render_page("nada.html")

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
    return await _render_page("login.html")

@app.get("/chatroom")
async def chatroom_page():
    return await _render_page("chatroom.html")

@app.get("/echoroom")
async def echoroom_page():
    return await _render_page("echoroom.html")

@app.get("/test_visitors")
async def test_visitors():
    return await _render_page("test_visitors.html")

@app.post("/handle_form")
async def handle_form():
    global visitors
    visitors += 1

    content_type = to_bytes(app.scope and app.scope.get("_dict_headers", {}).get(b'content-type', 'Unknown')).decode('latin-1')
    parts = []
    for form in app.forms:
        if "filename" in form:
            fname = html.escape(str(form.get('filename', 'NN')))
            parts.append(f"<h3><strong style='color: steelblue;'>File:&nbsp;</strong>{fname}</h3>")
            parts.append(f"<h3><strong style='color: steelblue;'>Length:&nbsp;</strong>{bytes_to_human_readable(form.get('content-length', 0))}</h3>")
            mimetype = types_map.get(os.path.splitext(form.get('filename'))[1])
            if mimetype and mimetype.startswith("image"):
                encoded_img = encode_image(form.get('content'), mimetype)
                parts.append(f'<p><img src="{encoded_img}" style="max-width: 100%; height: auto;" /></p>')
            elif mimetype and mimetype.startswith("text"):
                txt = html.escape(form.get('content').decode('latin-1'))
                parts.append(f"<p><textarea readonly style='width: 100%; height: 15rem;'>{txt}</textarea></p>")
            else:
                val = html.escape(form.get('content', b'Niente').decode('latin-1'))
                parts.append(f"<h3><strong style='color: steelblue;'>{html.escape(str(form.get('name', 'NN')))}</strong> = {val}</h3>")
        else:
            for k, v in form.items():
                val = v.decode('latin-1') if k == 'content' and isinstance(v, (bytes, bytearray)) else str(v)
                parts.append(f"<h3><strong style='color: steelblue;'>{html.escape(str(k))}</strong> = {html.escape(val)}</h3>")
        parts.append("<hr style='border:none;border-top:1px solid var(--oxi-border);margin:0.85rem 0;'>")
    return await _render_page(
        "handle_form.html",
        content_type=html.escape(content_type),
        items_html="".join(parts),
    )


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
    return await _render_page("links_list.html", links_html=app.links_list())

@app.get('/test_error')
async def get_test_error():
    options = "".join(
        f'<option value="{entry.value}">{entry.value} {entry.phrase}</option>'
        for entry in HTTPStatus
        if entry.value > 399
    )
    return await _render_page("test_error.html", options_html=options)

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
    return await _render_page("showtime.html")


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
    return await _render_page(
        "about.html",
        py_ver=py_ver,
        http_count=http_count,
        ws_count=ws_count,
        sse_count=sse_count,
        sess_name=sess_name,
        tpl_name=tpl_name,
        auth_name=auth_name,
        i18n_name=i18n_name,
    )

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
    return await _render_page(
        "auth.html",
        flashes_html=flashes_html,
        status_html=status_html,
        csrf=html.escape(str(csrf)),
        next_url=html.escape(next_url),
    )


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
    return await _render_page(
        "auth_dashboard.html",
        flashes_html=flashes_html,
        fullname=html.escape(user['fullname']),
        username=html.escape(user['username']),
        email=html.escape(user['email']),
        role=html.escape(user['role']),
        session_preview=html.escape(str(app.session_id)[:20]),
    )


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
    return await _render_page(
        "auth_admin.html",
        flashes_html=flashes_html,
        fullname=html.escape(user['fullname']),
        role=html.escape(user['role']),
    )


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

    return await _render_page(
        "notes.html",
        total=total,
        flashes_html=flashes_html,
        csrf=html.escape(str(csrf)),
        q=html.escape(q),
        sel_all="selected" if status_filter == "all" else "",
        sel_open="selected" if status_filter == "open" else "",
        sel_done="selected" if status_filter == "done" else "",
        list_block=list_block,
    )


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