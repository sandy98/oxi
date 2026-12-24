import json
import logging
import os
import secrets
import sys
from http import HTTPStatus
from typing import Callable, Any
from pathlib import Path
from inspect import iscoroutinefunction
from urllib.parse import unquote_plus

logger = logging.getLogger("oxi.app")
logger.addHandler(logging.NullHandler())

filepath = Path(__file__)
parentpath = filepath.parent
grandparentpath = parentpath.parent
for _p in (str(parentpath), str(grandparentpath)):
    if _p not in sys.path:
        sys.path.append(_p)

try:
    # When imported as a package (e.g., `import oxi.oxiapp`)
    from .config import __config__ as CONFIG
    from ._version import __version__
    from .auth_backends import AuthBackend, JWTAuthBackend, create_jwt, verify_jwt, resolve_auth_backend
    from .session_backends import SessionBackend, resolve_session_backend
    from .template_backends import TemplateBackend, resolve_template_backend
    from .tina.context import current_session
    from .tina.tinapp import TinApp
    from .tina.tinaserver import TinaHandler
    from .tina.utils import SmartDict
    from .utils import to_bytes
    from .server import get_styled_date
except ImportError:
    # When run as a script or dynamically loaded
    from config import __config__ as CONFIG
    from _version import __version__
    from auth_backends import AuthBackend, JWTAuthBackend, create_jwt, verify_jwt, resolve_auth_backend
    from session_backends import SessionBackend, resolve_session_backend
    from template_backends import TemplateBackend, resolve_template_backend
    from tina.context import current_session
    from tina.tinapp import TinApp
    from tina.tinaserver import TinaHandler
    from tina.utils import SmartDict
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
            ``oxi.config.__config__``.
        version (str): Oxi package version string.
        name (str): Human-readable application name.
        private_state (dict | None): Application-scoped state dictionary
            optionally shared with the ASGI lifespan ``state``.
        session_backend (SessionBackend): Active pluggable session store
            (defaults to :class:`~oxi.session_backends.SQLiteSessionBackend`).
        template_backend (TemplateBackend): Active pluggable template engine
            (defaults to :class:`~oxi.template_backends.TinaTemplateBackend`).
        auth_backend (AuthBackend): Active pluggable authentication backend
            (defaults to :class:`~oxi.auth_backends.SessionAuthBackend`).
    """
    def __init__(
        self,
        name: str | None = None,
        *args,
        session_backend: str | SessionBackend | None = None,
        session_ttl: int | None = None,
        session_secret: str | bytes | None = None,
        session_cookie_name: str = "session_id",
        session_options: dict[str, Any] | None = None,
        template_backend: str | TemplateBackend | None = None,
        template_dir: str | None = None,
        template_options: dict[str, Any] | None = None,
        auth_backend: str | AuthBackend | list | tuple | None = None,
        auth_secret: str | bytes | None = None,
        auth_options: dict[str, Any] | None = None,
        **kw,
    ):
        """Initialize an ``OxiApp`` instance.

        Args:
            name (str | None): Optional display name for the application.
                Defaults to the class name (``"OxiApp"``).
            *args: Positional arguments forwarded to :class:`~oxi.tina.tinapp.TinApp`.
            session_backend (str | SessionBackend | None): Session storage
                backend name (``"sqlite"``/``"tina"``, ``"memory"``,
                ``"cookie"``, ``"redis"``, ``"none"``, or ``"module:attr"``),
                a custom :class:`~oxi.session_backends.SessionBackend` instance,
                or ``None`` to resolve from ``OXI_SESSION_BACKEND`` /
                ``config.json`` (defaulting to ``"sqlite"``).
            session_ttl (int | None): Session expiration lifetime in seconds.
                Defaults to ``config["session_ttl"]`` (``3600``).
            session_secret (str | bytes | None): Signing secret for the
                ``"cookie"`` backend (falls back to ``OXI_SESSION_SECRET`` or
                ``config["session_secret"]``).
            session_cookie_name (str): Browser cookie name for sessions.
                Defaults to ``"session_id"``.
            session_options (dict | None): Extra keyword arguments forwarded
                to the resolved session backend constructor.
            template_backend (str | TemplateBackend | None): Template engine
                name (``"tina"``/``"oxi"``/``"light"``, ``"jinja2"``/``"jinja"``,
                ``"mako"``, or ``"module:attr"``), a custom
                :class:`~oxi.template_backends.TemplateBackend` instance, or
                ``None`` to resolve from ``OXI_TEMPLATE_BACKEND`` /
                ``config.json`` (defaulting to ``"tina"``).
            template_dir (str | None): Directory containing template files.
                Defaults to ``config["template_dir"]`` (``"templates"``).
            template_options (dict | None): Extra keyword arguments forwarded
                to the resolved template backend constructor.
            auth_backend (str | AuthBackend | Sequence | None): Authentication
                backend name (``"session"``, ``"jwt"``/``"bearer"``,
                ``"basic"``, ``"apikey"``, a sequence for
                :class:`~oxi.auth_backends.CompositeAuthBackend`, or
                ``"module:attr"``), a custom
                :class:`~oxi.auth_backends.AuthBackend` instance, or ``None``
                to resolve from ``OXI_AUTH_BACKEND`` / ``config.json``
                (defaulting to ``"session"``).
            auth_secret (str | bytes | None): Signing secret for ``"jwt"``
                (falls back to ``OXI_AUTH_SECRET`` or ``config["auth_secret"]``).
            auth_options (dict | None): Extra keyword arguments forwarded to
                the resolved auth backend constructor.
            **kw: Keyword arguments forwarded to :class:`~oxi.tina.tinapp.TinApp`.
                An optional ``state`` dictionary may also be passed to seed
                ``self.private_state``.
        """
        initial_state = kw.pop("state", {})
        self.config = CONFIG
        self.version = __version__
        self.name = name or self.__class__.__name__
        self._asgi_middlewares: list[Callable[..., Any]] = []
        self._asgi_chain: Callable[..., Any] | None = None
        self.session_backend: SessionBackend = self._build_session_backend(
            session_backend,
            session_secret=session_secret,
            session_options=session_options,
        )
        self.template_backend: TemplateBackend = self._build_template_backend(
            template_backend,
            template_dir=template_dir,
            template_options=template_options,
        )
        self.auth_backend: AuthBackend = self._build_auth_backend(
            auth_backend,
            auth_secret=auth_secret,
            auth_options=auth_options,
        )
        super(OxiApp, self).__init__(*args, **kw)
        self.session_ttl = int(
            session_ttl if session_ttl is not None else CONFIG.get("session_ttl", 3600)
        )
        self.session_cookie_name = session_cookie_name
        self.private_state: dict | None = initial_state
        self._startup_funcs = []
        self._shutdown_funcs = []

    def _build_session_backend(
        self,
        backend: str | SessionBackend | None,
        *,
        session_secret: str | bytes | None = None,
        session_options: dict[str, Any] | None = None,
    ) -> SessionBackend:
        spec = backend
        if spec is None:
            spec = os.environ.get("OXI_SESSION_BACKEND") or CONFIG.get("session_backend", "sqlite")
        secret = (
            session_secret
            if session_secret is not None
            else os.environ.get("OXI_SESSION_SECRET") or CONFIG.get("session_secret")
        )
        opts = dict(session_options or {})
        if isinstance(spec, str) and spec.strip().lower() == "redis":
            if "url" not in opts and CONFIG.get("session_redis_url"):
                opts["url"] = CONFIG["session_redis_url"]
        return resolve_session_backend(
            spec,
            dir_resolver=lambda: self.session_directory,
            secret_key=secret,
            options=opts,
        )

    def set_session_backend(
        self,
        backend: str | SessionBackend,
        *,
        session_ttl: int | None = None,
        session_secret: str | bytes | None = None,
        session_options: dict[str, Any] | None = None,
    ) -> SessionBackend:
        """Replace and initialize the active session storage backend at runtime.

        Args:
            backend (str | SessionBackend): Backend name, ``"module:attr"``
                path, or :class:`~oxi.session_backends.SessionBackend` instance.
            session_ttl (int | None): Optional new TTL in seconds.
            session_secret (str | bytes | None): Optional secret for ``"cookie"``.
            session_options (dict | None): Optional backend-specific arguments.

        Returns:
            SessionBackend: The newly activated session backend.
        """
        self.session_backend = self._build_session_backend(
            backend,
            session_secret=session_secret,
            session_options=session_options,
        )
        if session_ttl is not None:
            self.session_ttl = int(session_ttl)
        self.session_backend.initialize()
        return self.session_backend

    def _build_template_backend(
        self,
        backend: str | TemplateBackend | None,
        *,
        template_dir: str | None = None,
        template_options: dict[str, Any] | None = None,
    ) -> TemplateBackend:
        spec = backend
        if spec is None:
            spec = os.environ.get("OXI_TEMPLATE_BACKEND") or CONFIG.get("template_backend", "tina")
        tdir = (
            template_dir
            if template_dir is not None
            else os.environ.get("OXI_TEMPLATE_DIR") or CONFIG.get("template_dir", "templates")
        )
        return resolve_template_backend(
            spec,
            template_dir=tdir,
            options=dict(template_options or {}),
        )

    def set_template_backend(
        self,
        backend: str | TemplateBackend,
        *,
        template_dir: str | None = None,
        template_options: dict[str, Any] | None = None,
    ) -> TemplateBackend:
        """Replace the active template engine backend at runtime.

        Args:
            backend (str | TemplateBackend): Backend name (``"tina"``,
                ``"jinja2"``, ``"mako"``), ``"module:attr"`` path, or a
                :class:`~oxi.template_backends.TemplateBackend` instance.
            template_dir (str | None): Optional new template directory.
            template_options (dict | None): Optional backend-specific arguments.

        Returns:
            TemplateBackend: The newly activated template backend.
        """
        self.template_backend = self._build_template_backend(
            backend,
            template_dir=template_dir,
            template_options=template_options,
        )
        return self.template_backend

    def add_template_filter(self, name: str, func: Callable[..., Any]) -> None:
        """Register a filter callable on :attr:`template_backend`."""
        self.template_backend.add_filter(name, func)

    def add_template_global(self, name: str, value: Any) -> None:
        """Register a global variable or helper on :attr:`template_backend`."""
        self.template_backend.add_global(name, value)

    async def render(self, template_name: str, **context: Any) -> str:
        """Asynchronously render a template file via :attr:`template_backend`.

        Args:
            template_name (str): Template filename relative to ``template_dir``.
            **context: Variables passed into the template.

        Returns:
            str: Rendered output string.
        """
        return await self.template_backend.arender(template_name, **context)

    async def render_string(self, source: str, **context: Any) -> str:
        """Asynchronously render a template string via :attr:`template_backend`."""
        return await self.template_backend.arender_string(source, **context)

    def render_sync(self, template_name: str, **context: Any) -> str:
        """Synchronously render a template file via :attr:`template_backend`."""
        return self.template_backend.render(template_name, **context)

    def render_string_sync(self, source: str, **context: Any) -> str:
        """Synchronously render a template string via :attr:`template_backend`."""
        return self.template_backend.render_string(source, **context)

    def _build_auth_backend(
        self,
        backend: str | AuthBackend | list | tuple | None,
        *,
        auth_secret: str | bytes | None = None,
        auth_options: dict[str, Any] | None = None,
    ) -> AuthBackend:
        spec = backend
        if spec is None:
            spec = os.environ.get("OXI_AUTH_BACKEND") or CONFIG.get("auth_backend", "session")
        secret = (
            auth_secret
            if auth_secret is not None
            else os.environ.get("OXI_AUTH_SECRET") or CONFIG.get("auth_secret")
        )
        return resolve_auth_backend(
            spec,
            secret_key=secret,
            options=dict(auth_options or {}),
        )

    def set_auth_backend(
        self,
        backend: str | AuthBackend | list | tuple,
        *,
        auth_secret: str | bytes | None = None,
        auth_options: dict[str, Any] | None = None,
    ) -> AuthBackend:
        """Replace the active authentication backend at runtime.

        Args:
            backend (str | AuthBackend | Sequence): Backend name (``"session"``,
                ``"jwt"``, ``"basic"``, ``"apikey"``), sequence for
                :class:`~oxi.auth_backends.CompositeAuthBackend`,
                ``"module:attr"`` path, or an :class:`~oxi.auth_backends.AuthBackend`
                instance.
            auth_secret (str | bytes | None): Optional signing secret for ``"jwt"``.
            auth_options (dict | None): Optional backend-specific arguments.

        Returns:
            AuthBackend: The newly activated authentication backend.
        """
        self.auth_backend = self._build_auth_backend(
            backend,
            auth_secret=auth_secret,
            auth_options=auth_options,
        )
        return self.auth_backend

    async def _authenticate_request(self) -> Any | None:
        return await self.auth_backend.authenticate(self)

    async def login(self, user: Any, **options: Any) -> Any:
        """Authenticate ``user`` through :attr:`auth_backend`."""
        return await self.auth_backend.login(self, user, **options)

    async def logout(self) -> None:
        """Log out the current request through :attr:`auth_backend`."""
        await self.auth_backend.logout(self)

    def _user_has_roles(
        self,
        user: Any,
        roles: list[str] | tuple[str, ...] | set[str],
        *,
        require_all: bool = False,
    ) -> bool:
        return self.auth_backend.has_roles(user, roles, require_all=require_all)

    async def _on_unauthorized(
        self,
        *,
        redirect_to: str = "/",
        failure_msg: str = "Login required.",
        timeout: int = 3,
        api: bool | None = None,
        next_param: str | None = None,
    ) -> None:
        await self.auth_backend.on_unauthorized(
            self,
            redirect_to=redirect_to,
            failure_msg=failure_msg,
            timeout=timeout,
            api=api,
            next_param=next_param,
        )

    async def _on_forbidden(
        self,
        *,
        redirect_to: str = "/",
        failure_msg: str = "Forbidden.",
        timeout: int = 3,
        api: bool | None = None,
    ) -> None:
        await self.auth_backend.on_forbidden(
            self,
            redirect_to=redirect_to,
            failure_msg=failure_msg,
            timeout=timeout,
            api=api,
        )

    def create_token(
        self,
        payload: dict[str, Any],
        *,
        expires_in: int | None = None,
        secret: str | bytes | None = None,
    ) -> str:
        """Create an HS256 JWT using the active :class:`JWTAuthBackend` or an explicit secret."""
        if isinstance(self.auth_backend, JWTAuthBackend) and secret is None:
            return self.auth_backend.create_token(payload, expires_in=expires_in)
        resolved_secret = secret or os.environ.get("OXI_AUTH_SECRET") or CONFIG.get("auth_secret")
        if not resolved_secret:
            raise ValueError(
                "No JWT secret configured. Pass secret=..., set OXI_AUTH_SECRET, or use auth_backend='jwt'."
            )
        return create_jwt(payload, resolved_secret, expires_in=3600 if expires_in is None else expires_in)

    def verify_token(
        self,
        token: str,
        *,
        secret: str | bytes | None = None,
        leeway: int = 0,
    ) -> dict[str, Any] | None:
        """Verify an HS256 JWT using the active :class:`JWTAuthBackend` or an explicit secret."""
        if isinstance(self.auth_backend, JWTAuthBackend) and secret is None:
            return self.auth_backend.verify_token(token)
        resolved_secret = secret or os.environ.get("OXI_AUTH_SECRET") or CONFIG.get("auth_secret")
        if not resolved_secret:
            return None
        return verify_jwt(token, resolved_secret, leeway=leeway)

    def _init_session_store(self) -> None:
        self.session_backend.initialize()

    def create_session_db(self):
        """Initialize the configured session backend (SQLite DB or no-op)."""
        self.session_backend.initialize()

    async def _init_request_session(self, scope: dict) -> tuple[str, SmartDict, bool]: # type: ignore
        if not self.session_backend.enabled:
            return (
                "",
                SmartDict(user=None, csrf_token=TinaHandler.generate_csrf_token()), # type: ignore
                True,
            )
        if self.session_backend.client_side:
            cookies = self._parse_cookie_header(scope)
            raw_token = unquote_plus(cookies.get(self.session_cookie_name, ""))
            if raw_token:
                sid, data, ok = self.session_backend.decode_cookie(raw_token)  # type: ignore[attr-defined]
                if ok and sid and data is not None:
                    return sid, SmartDict(data), True # type: ignore
            return (
                secrets.token_hex(16),
                SmartDict(user=None, csrf_token=TinaHandler.generate_csrf_token()), # type: ignore
                False,
            )
        return await super()._init_request_session(scope)

    def _queue_initial_session_cookie(self, scope: dict, session_id: str) -> None:
        if not self.session_backend.enabled or self.session_backend.client_side:
            return
        super()._queue_initial_session_cookie(scope, session_id)

    async def _load_session_record(self, session_id: str) -> tuple[SmartDict | None, bool]: # type: ignore
        if not self.session_backend.enabled:
            return None, False
        data, found = await self.session_backend.load(session_id)
        if found and data is not None:
            return SmartDict(data), True # type: ignore
        return None, False

    async def _delete_session_record(self, session_id: str) -> None:
        if not self.session_backend.enabled:
            return
        await self.session_backend.delete(session_id)

    async def save_session(self, *, force: bool = False, only_if_dirty: bool = False) -> None:
        """Persist the active request's session through :attr:`session_backend`."""
        if not self.session_backend.enabled:
            return
        ctx = current_session.get()
        if ctx is None or ctx.get("session_deleted"):
            return
        sid = ctx.get("session_id")
        if not sid:
            return

        dumped_session = json.dumps(ctx["session_data"], sort_keys=True, ensure_ascii=False)
        is_dirty = dumped_session != ctx.get("initial_session_json")
        if not force:
            if only_if_dirty and not is_dirty:
                return
            if ctx.get("session_persisted") and not is_dirty:
                return

        if self.session_backend.client_side:
            token = self.session_backend.encode_cookie(sid, ctx["session_data"], self.session_ttl)  # type: ignore[attr-defined]
            scope = ctx.get("scope") or {}
            self.set_cookie(
                self.session_cookie_name,
                token,
                max_age=self.session_ttl,
                path="/",
                httponly=True,
                secure=self._is_secure_request(scope),
                samesite="Lax",
            )
        else:
            await self.session_backend.save(sid, dict(ctx["session_data"]), self.session_ttl)

        ctx["initial_session_json"] = dumped_session
        ctx["session_persisted"] = True

    async def store_session_data(self, session_id: str, session_data: SmartDict) -> None: # type: ignore
        """Explicitly persist ``session_data`` under ``session_id`` via :attr:`session_backend`."""
        if not self.session_backend.enabled:
            return
        await self.session_backend.save(session_id, dict(session_data), self.session_ttl)

    async def rotate_session(self) -> str:
        """Rotate the active session identifier through :attr:`session_backend`."""
        if not self.session_backend.enabled:
            return ""
        if self.session_backend.client_side:
            ctx = current_session.get()
            new_sid = secrets.token_hex(16)
            if ctx is not None:
                ctx["session_id"] = new_sid
                ctx["session_deleted"] = False
                ctx["session_persisted"] = False
            await self.save_session(force=True)
            return new_sid
        return await super().rotate_session()

    async def delete_session(self) -> None:
        """Destroy the active session through :attr:`session_backend`."""
        if not self.session_backend.enabled:
            ctx = current_session.get()
            if ctx is not None:
                ctx["session_data"] = SmartDict(user=None, csrf_token=TinaHandler.generate_csrf_token()) # type: ignore
                ctx["session_deleted"] = True
            return
        await super().delete_session()

    async def reload_session(self) -> SmartDict: # type: ignore
        """Reload the active session snapshot from :attr:`session_backend`."""
        if not self.session_backend.enabled or self.session_backend.client_side:
            return self.session
        return await super().reload_session()

    async def cleanup_expired_sessions(self) -> int:
        """Purge expired session records via :attr:`session_backend`."""
        return await self.session_backend.cleanup()

    def add_middleware(self, middleware_factory: Callable[..., Any]) -> None:
        """Register an ASGI 3.0 middleware factory wrapping HTTP/WebSocket calls on this app."""
        self._asgi_middlewares.append(middleware_factory)
        self._asgi_chain = None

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
                        logger.exception("Lifespan startup hook failed")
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
                        await self.session_backend.close()
                        await send({'type': 'lifespan.shutdown.complete'})
                        return
                    except Exception as exc:
                        # If shutdown fails, we MUST tell the server
                        logger.exception("Lifespan shutdown hook failed")
                        await send({
                            'type': 'lifespan.shutdown.failed',
                            'message': str(exc)
                        })
                        return # Exit the lifespan loop entirely                
        else:
            if self._asgi_middlewares:
                if self._asgi_chain is None:
                    chain = super(OxiApp, self).__call__
                    for mw_factory in reversed(self._asgi_middlewares):
                        chain = mw_factory(chain)
                    self._asgi_chain = chain
                await self._asgi_chain(scope, receive, send)
            else:
                await super(OxiApp, self).__call__(scope, receive, send)

    async def error(self, code: int = 404, msg: str = ""):
        """Send a styled HTML error page for an HTTP error status.

        Overrides :meth:`TinApp.error` to include client IP, HTTP method/path,
        server timestamp, and an optional detailed ``msg`` using the active
        request's :attr:`scope` and :attr:`send`. The HTTP reason phrase is
        derived automatically via :class:`http.HTTPStatus`; unknown or
        non-standard status codes fall back to ``400 Bad Request``.

        Args:
            code (int): HTTP status code (e.g., ``403``, ``404``, ``500``).
                Defaults to ``404``.
            msg (str): Optional human-readable error message displayed in the
                page body. Defaults to ``""``.
        """
        try:
            status = HTTPStatus(code)
            code = status.value
            phrase = status.phrase
        except (ValueError, TypeError):
            code = HTTPStatus.BAD_REQUEST.value
            phrase = HTTPStatus.BAD_REQUEST.phrase

        rscope = self.scope or {}
        rsend = self.send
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