import sys
from typing import Callable, Any
from pathlib import Path
from inspect import iscoroutinefunction

filepath = Path(__file__)
# print(str(filepath))
parentpath = filepath.parent
# print(str(parentpath))
grandparentpath = parentpath.parent
# print(str(grandparentpath))
sys.path.insert(0, str(parentpath))
sys.path.insert(0, str(grandparentpath))

# from tina.tinapp import TinApp

try:
    # When imported as a package (e.g., `import oxi.app`)
    from .__about__ import __config__ as CONFIG
    from .__about__ import  __version__
    from .tina.tinapp import TinApp
    from .utils import to_bytes
    from .server import get_styled_date
except ImportError:
    # When run as a script or dynamically loaded
    from __about__ import __config__ as CONFIG
    from __about__ import  __version__
    from tina.tinapp import TinApp
    from utils import to_bytes
    from server import get_styled_date

class OxiApp(TinApp):
    """High-level ASGI web application class of the Oxi framework.

    ``OxiApp`` extends :class:`~oxi.tina.tinapp.TinApp` with full ASGI Lifespan
    hook management (:meth:`on_startup`, :meth:`on_shutdown`), styled HTML error
    responses (:meth:`error`), automatic sub-route discovery when mounting
    nested ``OxiApp`` or Flask applications (:meth:`mount`), and OxiServer
    configuration metadata.

    Because ``OxiApp`` inherits directly from ``TinApp``, all HTTP routing
    decorators (``@app.get``, ``@app.post``, ``@app.put``, ``@app.patch``,
    ``@app.delete``, ``@app.head``, ``@app.route``), real-time decorators
    (``@app.websocket``, ``@app.sse``), request-scoped ``form``/``forms``,
    SQLite-backed ``session`` storage, cookies, flash messages, and
    ``@app.login_required`` are available directly on every ``OxiApp`` instance.

    Attributes:
        config (dict): Server and application configuration loaded from
            ``oxi.__about__.__config__``.
        version (str): Oxi package version string.
        name (str): Human-readable application name.
        private_state (dict | None): Application-scoped state dictionary
            optionally shared with the ASGI lifespan ``state``.
    """
    def __init__(self, name:str|None=None,  *args , **kw):
        """Initialize an ``OxiApp`` instance.

        Args:
            name (str | None): Optional display name for the application.
                Defaults to the class name (``"OxiApp"``).
            *args: Positional arguments forwarded to :class:`~oxi.tina.tinapp.TinApp`.
            **kw: Keyword arguments forwarded to :class:`~oxi.tina.tinapp.TinApp`.
                An optional ``state`` dictionary may also be passed to seed
                ``self.private_state``.
        """
        super(OxiApp, self).__init__(*args, **kw)
        self.config = CONFIG
        self.version = __version__
        self.name = name or self.__class__.__name__
        self.private_state:dict | None = {}
        if 'state' in kw:
            self.private_state = kw['state']
        self._startup_funcs = []
        self._shutdown_funcs = []

    async def __call__(self, scope, receive, send):
        """ASGI 3.0 callable interface with full Lifespan protocol support.

        Handles ``lifespan.startup`` and ``lifespan.shutdown`` events by
        executing all hooks registered via :meth:`on_startup` and
        :meth:`on_shutdown` (supporting both synchronous and ``async`` hooks)
        and reporting completion or failure back to the server. All HTTP and
        WebSocket connections are delegated to :meth:`TinApp.__call__`.

        Args:
            scope (dict): ASGI connection scope dictionary.
            receive (Callable): ASGI receive coroutine.
            send (Callable): ASGI send coroutine.
        """
        if scope['type'] == 'lifespan':
            # print("Received 'lifespan' message")
            self.private_state = scope.get('state')
            while True:
                message = await receive()
                if message.get('type', '') == 'lifespan.startup':
                    try:
                        # 🚀 Run user-defined startup hooks
                        for func in self._startup_funcs:
                            if iscoroutinefunction(func):
                                await func()
                            else:
                                func()
                        await send({'type': 'lifespan.startup.complete'})
                    except Exception as exc:
                        # If startup fails, we MUST tell the server
                        import traceback
                        traceback.print_exc()
                        await send({
                            'type': 'lifespan.startup.failed',
                            'message': str(exc)
                        })
                        return # Exit the lifespan loop entirely                
                elif message.get('type', '') == 'lifespan.shutdown':
                    try:
                        for func in self._shutdown_funcs:
                            if iscoroutinefunction(func):
                                await func()
                            else:
                                func()
                        await send({'type': 'lifespan.shutdown.complete'})
                        return
                    except Exception as exc:
                        # If shutdown fails, we MUST tell the server
                        import traceback
                        traceback.print_exc()
                        await send({
                            'type': 'lifespan.shutdown.failed',
                            'message': str(exc)
                        })
                        return # Exit the lifespan loop entirely                
        else: 
            await super(OxiApp, self).__call__(scope, receive, send)

    async def error(self, code=404, phrase="Not Found", scope=None, _=None, send=None, msg: str = ""):
        """Send a styled HTML error page for an HTTP error status.

        Overrides :meth:`TinApp.error` to include client IP, HTTP method/path,
        server timestamp, and an optional detailed ``msg``. When ``scope`` or
        ``send`` are omitted inside a route handler, they fall back to the
        active request's :attr:`scope` and :attr:`send`.

        Args:
            code (int): HTTP status code (e.g., ``403``, ``404``, ``500``).
                Defaults to ``404``.
            phrase (str): Short HTTP status phrase (e.g., ``"Not Found"``).
                Defaults to ``"Not Found"``.
            scope (dict | None): ASGI connection scope dictionary. Defaults to
                the active request's :attr:`scope`.
            _ (Any): Unused ASGI ``receive`` placeholder for compatibility.
                Defaults to ``None``.
            send (Callable | None): ASGI ``send`` coroutine. Defaults to the
                active request's :attr:`send`.
            msg (str): Optional human-readable error message displayed in the
                page body. Defaults to ``""``.
        """
        rscope = scope or self.scope or {}
        rsend = send or self.send
        html_error_payload = f"""
            <!DOCTYPE html>
            <html>
            <head>
                <meta charset="UTF-8">
                <title>{code} {phrase}</title>
                <style>
                    body {{ font-family: 'monospace', sans-serif; margin: 3rem; background: #fafafa; color: #111; text-align: center; }}
                    .error-container {{ max-width: 600px; margin: 0 auto; background: white; padding: 2.5rem; border-radius: 6px; box-shadow: 0 2px 10px rgba(0,0,0,0.05); border: 1px solid #eaeaea; }}
                    h1 {{ font-size: 1.8rem; color: #cc3333; margin-top: 0; padding-bottom: 0.5rem; border-bottom: 1px solid #eaeaea; }}
                    p {{ font-size: 1.1rem; color: #333; line-height: 1.6; }}
                    .details {{ font-size: 0.9rem; color: #666; background: #f5f5f5; padding: 0.8rem; border-radius: 4px; text-align: left; word-break: break-all; margin-top: 1.5rem; }}
                    .footer {{ margin-top: 2.5rem; border-top: 1px solid #eaeaea; padding-top: 0.8rem; font-size: 0.85rem; color: #666; text-align: center; }}
                </style>
            </head>
            <body>
                <div class="error-container">
                    <h1>{code} {phrase}</h1>
                    <p>{msg}</p>
                    <div class="details">
                        <b>Client IP:</b> {to_bytes(rscope.get('client', ['localhost', 0])[0]).decode('latin-1')}<br>
                        <b>Request:</b> {rscope.get('method', 'GET')} {rscope.get('path', '/')} {rscope.get('protocol', 'HTTP/1.1')}<br>
                        <b>Server Timestamp:</b> {get_styled_date()}
                    </div>
                </div>
                <div class="footer">OxiServer/{CONFIG["version"]} (C++/Julia Powered ASGI Engine)</div>
            </body>
            </html>
            """
            
        html_bytes = to_bytes(html_error_payload)
        payload_length = len(html_bytes)

        if not rsend:
            return

        try:
            headers = [
                (b'content-type', b'text/html; charset=utf-8'),
                (b'content-length', to_bytes(payload_length))
                ]
            # 1. Send the ASGI response start event (Headers)
            await rsend({
                'type': 'http.response.start',
                'status': code,
                'headers': headers
            })
            
            # 2. Send the ASGI response body event
            await rsend({
                'type': 'http.response.body',
                'body': html_bytes,
                'more_body': False
            })
                
        except: 
            pass
                # Fail silently if the socket pipe was dropped by the client browser

    def on_startup(self, func):
        """Register a hook to run during the ASGI ``lifespan.startup`` phase.

        Accepts either an ``async def`` coroutine function or a regular
        synchronous function. Startup hooks run in registration order before
        OxiServer starts accepting network connections; if any hook raises an
        exception, OxiApp sends ``lifespan.startup.failed`` and the server
        aborts startup cleanly.

        Args:
            func (Callable): Zero-argument startup callable.

        Returns:
            Callable: The original ``func`` unchanged (decorator-friendly).
        """
        self._startup_funcs.append(func)
        return func

    def on_shutdown(self, func):
        """Register a hook to run during the ASGI ``lifespan.shutdown`` phase.

        Accepts either an ``async def`` coroutine function or a regular
        synchronous function. Shutdown hooks run in registration order when
        OxiServer shuts down (for example on ``Ctrl+C`` or ``SIGTERM``).

        Args:
            func (Callable): Zero-argument shutdown callable.

        Returns:
            Callable: The original ``func`` unchanged (decorator-friendly).
        """
        self._shutdown_funcs.append(func)
        return func

    def mount(self, app: Callable, mounted_path: str, src_path: str = "/") -> None:
        """Mount an external ASGI or WSGI application under ``mounted_path``.

        Extends :meth:`TinApp.mount`: in addition to mounting ``src_path`` at
        ``mounted_path``, when ``src_path == "/"`` it automatically inspects
        mounted ``OxiApp``/``TinApp`` instances (via ``app.routes``) and Flask
        applications (via ``app.url_map``) and registers their non-conflicting
        secondary routes as well.

        Args:
            app (Callable): External ASGI or WSGI application (such as another
                ``OxiApp``, FastAPI/Starlette, or Flask).
            mounted_path (str): Path on this app where ``app`` is exposed.
            src_path (str): Entry path inside ``app``. Defaults to ``"/"``.
        """
        super(OxiApp, self).mount(app, mounted_path, src_path)
        if src_path == "/":
            # local_paths = list(map(lambda r: r.path, self.routes))
            local_paths = [r.path for r in self.routes]
            foreign_paths = []
            if hasattr(app, "routes"):
                # Monta rutas secundarias para instancias de OxiApp
                foreign_routes = getattr(app, "routes", [])
                foreign_paths = list(filter(lambda r: r != src_path and r not in local_paths, map(lambda x: f'/{getattr(x, "path").lstrip("/")}', foreign_routes)))
            elif hasattr(app, "url_map"):
                # Monta rutas secundarias para instancias de Flask
                flask_app: Any = app
                try:
                    f_paths = [f'/{getattr(rule, "endpoint").lstrip("/")}' for rule in flask_app.url_map.iter_rules() if getattr(rule, "endpoint").lstrip("/") not in ["flask_root", "static"]]
                    foreign_paths = list(filter(lambda r: r != src_path and r not in local_paths, f_paths))
                except:
                    pass
            for path in foreign_paths:
                super(OxiApp, self).mount(app, mounted_path=path.replace('{','<').replace('}', '>'), src_path=path)

    def links_list(self):
        """Render an HTML snippet listing clickable links to all registered HTTP routes.

        Returns:
            str: Concatenated ``<p><a href="...">...</a></p>`` elements for
            every route in ``self.routes``.
        """
        return "".join([f'<p><a href="{link}">{link}</a></p>' for link in (r.path for r in self.routes)])
    

    
def run_demo():
    """
    Runs the demo application using the OxiApp framework.
    This function clears the terminal, starts the demo application, and handles keyboard interrupts gracefully."""
    import subprocess
    subprocess.run("clear")
    try:
        # run(minidemoapp, "0.0.0.0", 8086)
        subprocess.run(["python3", "server.py", "apps.demo:app"])
    except KeyboardInterrupt:
        print("\nDemo App quitting...")
        sys.exit(0)

if __name__ == '__main__':
    run_demo()