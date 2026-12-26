#!/usr/bin/env python3
#-*- coding: utf_8 -*-

## pyright: reportMissingImports=false
## pyright: reportGeneralTypeIssues=false
## pyright: reportAttributeAccessIssue=false
## pyright: reportFunctionMemberAccess=false
## pyright: reportReturnType=false
## pyright: reportArgumentType=false
## pyright: reportOptionalIterable=false
## pyright: reportOptionalMemberAccess=false
## pyright: reportPossiblyUnboundVariable=false
## pyright: reportAssignmentType=false


import sqlite3, asyncio, re, inspect, json, os, sys, time, random, contextlib, io, logging, html, hmac
import multiprocessing, threading
import argparse, secrets
from functools import reduce, wraps
from typing import Callable, Any
from http import HTTPStatus
from http.cookies import SimpleCookie
from uuid import uuid4
from urllib.parse import quote_plus, unquote_plus, urlencode

logger = logging.getLogger("oxi.app")
logger.addHandler(logging.NullHandler())

try:
    from . import __version__ as tina_version
    from .utils import SmartDict, FormElement
    from .tinaserver import static_app, demo_app, TinaHandler, run_dev_server, to_bytes, strftime_template, tina_port
    from .websocket import WebSocket, WSDisconnection, CONNECTING, CONNECTED, DISCONNECTED, RESPONSE
    from .context import current_session
except ImportError:
    try:
        from tina import __version__ as tina_version  # type: ignore[import-not-found]
        from tina.utils import SmartDict, FormElement  # type: ignore[import-not-found]
        from tina.tinaserver import static_app, demo_app, TinaHandler, run_dev_server, to_bytes, strftime_template, tina_port  # type: ignore[import-not-found]
        from tina.websocket import WebSocket, WSDisconnection, CONNECTING, CONNECTED, DISCONNECTED, RESPONSE  # type: ignore[import-not-found]
        from tina.context import current_session  # type: ignore[import-not-found]
    except Exception:
        try:
            from __init__ import __version__ as tina_version  # type: ignore[import-not-found]
            from utils import SmartDict, FormElement  # type: ignore[import-not-found]
            from tinaserver import static_app, demo_app, TinaHandler, run_dev_server, to_bytes, strftime_template, tina_port  # type: ignore[import-not-found]
            from websocket import WebSocket, WSDisconnection, CONNECTING, CONNECTED, DISCONNECTED, RESPONSE  # type: ignore[import-not-found]
            from context import current_session  # type: ignore[import-not-found]
        except Exception as exc:
            logger.warning("Error importing local tina modules: %s", exc)
            raise

######################################################################################

# Thread-safe lock for SQLite worker-thread operations (independent of asyncio event loops)
_session_db_lock = threading.Lock()
_SESSION_ID_RE = re.compile(r"^[A-Za-z0-9_-]{16,128}$")
_FLASH_LEVEL_RE = re.compile(r"^[a-z][a-z0-9_-]{0,31}$")
DEFAULT_FLASH_LEVELS = ("info", "success", "warning", "error", "danger", "debug")
_SESSION_CLEANUP_INTERVAL = 300.0  # Prune expired rows at most once every 5 minutes
_last_session_cleanup = 0.0

######################################################################################

_INT_STR_RE = re.compile(r"^[+-]?\d+$")
_FLOAT_STR_RE = re.compile(r"^[+-]?(?:\d+\.\d*|\.\d+|\d+)(?:[eE][+-]?\d+)?$")


def _coerce_numeric(value: str) -> Any:
    """Coerce a numeric-looking string to ``int`` or ``float``; otherwise return it unchanged.

    Only plain decimal literals are coerced (``"42"``, ``"-7"``, ``"007"``,
    ``"3.14"``, ``"1e3"``). Words that Python's ``float()`` would accept, such
    as ``"inf"``, ``"nan"`` or ``"1_000"``, are deliberately left as strings.
    """
    if _INT_STR_RE.match(value):
        return int(value)
    if _FLOAT_STR_RE.match(value):
        return float(value)
    return value


class Route:
    """Represents a registered route (HTTP, SSE or WebSocket) and its URL matching pattern.

    Each ``Route`` binds one or more HTTP methods and a URL path template
    (optionally containing typed path parameters such as ``<id:int>``) to a
    synchronous or asynchronous handler callable.

    Path parameter syntax is ``<name>``, ``<name:type>`` or
    ``<name:type=default>`` where ``type`` is one of:

    * ``str`` (default): any text, **including** ``/``. Numeric-looking
      values are coerced to ``int``/``float`` (``"007"`` -> ``7``) for
      backwards compatibility.
    * ``int`` / ``float``: signed decimal numbers only.
    * ``path``: any text including ``/``, passed verbatim (never coerced).
    * ``WebSocket``: legacy alias of ``str``.

    Matching is **stateless**: :meth:`resolve` returns the extracted arguments
    instead of storing them on the shared ``Route`` object, so concurrent
    requests hitting the same route can never see each other's parameters.

    Attributes:
        methods (list[str]): Allowed upper-case HTTP methods (e.g., ``["GET"]``).
        path (str): Route path template (trailing slash normalized away).
        func (Callable): View callable executed when the route matches.
        kind (str): ``"http"``, ``"sse"`` or ``"websocket"``.
        args (list): Legacy attribute updated only by :meth:`match`.
        kwargs (dict): Extra keyword arguments passed to ``func``.
        params_defaults (list): Default values parsed from parameter declarations.
        content_type (str): Default ``Content-Type`` header for the response.
        content_disposition (str): Default ``Content-Disposition`` header
            (e.g., ``"inline"`` or ``"attachment"``).
        pattern (re.Pattern): Compiled regular expression used to match paths.
        pattern_str (str): Raw regular expression string for the route.
        types (dict[str, type]): Mapping of parameter names to expected Python types.
    """

    _TYPE_REGEX = {
        'str': r'.+',
        'path': r'.+',
        'WebSocket': r'.+',
        'int': r'[+-]?\d+',
        'float': r'[+-]?(?:\d+\.\d*|\.\d+|\d+)(?:[eE][+-]?\d+)?',
    }
    _TYPE_MAP = {'str': str, 'path': str, 'WebSocket': str, 'int': int, 'float': float}

    def __init__(self, methods=None, path="/", func=lambda: b'',
                 content_type="text/html; charset=utf-8", content_disposition: str = 'inline',
                 kind: str = "http", infer_params: bool = True):
        """Initialize a ``Route`` instance and compile its URL pattern.

        Args:
            methods (list[str] | str | None): HTTP methods accepted by this
                route (case-insensitive). Defaults to ``["GET"]``.
            path (str): URL path or parameter template (e.g., ``"/users/<id:int>"``).
                Defaults to ``"/"``. A trailing slash is normalized away.
            func (Callable): Sync or async handler callable for the route.
            content_type (str): Response ``Content-Type`` header value.
                Defaults to ``"text/html; charset=utf-8"``.
            content_disposition (str): Response ``Content-Disposition`` header
                value. Defaults to ``"inline"``.
            kind (str): ``"http"`` (default), ``"sse"`` or ``"websocket"``.
            infer_params (bool): When ``True`` and ``path`` declares no
                placeholders, parameters are inferred from ``func``'s signature
                (legacy TinA behaviour). Defaults to ``True``.
        """
        if methods is None:
            methods = ["GET"]
        elif isinstance(methods, (str, bytes)):
            methods = [methods]
        normalized: list[str] = []
        for m in methods:
            name = (m.decode('latin-1') if isinstance(m, bytes) else str(m)).strip().upper()
            if name and name not in normalized:
                normalized.append(name)
        self.methods = normalized
        if isinstance(path, str) and len(path) > 1 and path.endswith('/'):
            path = path.rstrip('/') or '/'
        self.path = path
        self.func = func
        self.kind = kind
        self.infer_params = infer_params
        self.args = []
        self.kwargs = {}
        self.params_defaults = []
        self.content_type = content_type
        self.content_disposition = content_disposition
        self._converters: list[tuple[str, str]] = []
        try:
            self.func.route = self
        except (AttributeError, TypeError):
            pass
        self.pattern, self.types = self.build_pattern()

    def __repr__(self):
        return f"""< ROUTE / Kind: {self.kind} - Methods: {self.methods} - Path: {self.path} - Pattern: {self.pattern_str} - Function: {getattr(self.func, '__name__', self.func)} - Type: {self.content_type} >"""

    def resolve(self, path: str) -> list | None:
        """Match ``path`` and return the converted path arguments, without side effects.

        Args:
            path (str): Request URL path to test (e.g., ``"/users/42"``).

        Returns:
            list | None: Positional handler arguments when ``path`` matches
            (an empty list for exact matches of parameterless routes), or
            ``None`` when it does not match or a typed conversion fails.
        """
        m = self.pattern.match(path)
        if not m:
            return [] if path == self.path else None
        values = []
        for name, type_name in self._converters:
            raw = m.group(name)
            if type_name in ('int', 'float'):
                try:
                    values.append(self._TYPE_MAP[type_name](raw))
                except (ValueError, TypeError):
                    return None
            elif type_name == 'path':
                values.append(raw)
            else:
                values.append(_coerce_numeric(raw))
        return values

    def match(self, path):
        """Legacy boolean matcher kept for backwards compatibility.

        Prefer :meth:`resolve`, which is free of shared state. This method
        stores the extracted arguments in ``self.args``, which is **not** safe
        under concurrent requests and is no longer used by ``TinApp``'s
        dispatcher.

        Args:
            path (str): Request URL path to test.

        Returns:
            bool: ``True`` if ``path`` matches this route.
        """
        args = self.resolve(path)
        if args is None:
            return False
        self.args = args
        return True

    def build_pattern(self):
        """Compile the route path template into a regex and parameter type map.

        Placeholders use the syntax ``<name>``, ``<name:type>``, or
        ``<name:type=default>``. Literal path segments are regex-escaped, so
        characters such as ``.`` in ``"/sw.js"`` only match themselves. If
        ``self.path`` contains no placeholders and :attr:`infer_params` is
        ``True``, parameter declarations are inferred from ``self.func``'s
        signature and appended as ``/<param>`` segments.

        Returns:
            tuple[re.Pattern, dict[str, type]]: The compiled regular expression
            and a mapping of parameter names to Python types.

        Raises:
            ValueError: If a placeholder specifies an unsupported parameter type.
        """
        params: list[str] = []
        params_types: list[type] = []
        params_defaults: list[Any] = []
        converters: list[tuple[str, str]] = []
        working_path = self.path

        if self.infer_params and not re.search(self.param_regex, working_path):
            try:
                signature_params = inspect.signature(self.func).parameters.values()
            except (TypeError, ValueError):
                signature_params = []
            for param in signature_params:
                if param.kind in (inspect.Parameter.VAR_POSITIONAL, inspect.Parameter.VAR_KEYWORD):
                    continue
                ann = param.annotation
                type_suffix = ""
                if ann is not inspect.Parameter.empty:
                    ann_name = ann.__name__ if isinstance(ann, type) else str(ann)
                    if ann_name in self.accepted_param_types:
                        type_suffix = f":{ann_name}"
                working_path += f"/<{param.name}{type_suffix}>"

        parts: list[str] = []
        pos = 0
        for m in re.finditer(self.param_regex, working_path):
            parts.append(re.escape(working_path[pos:m.start()]))
            name = m.group('param_name')
            type_name = m.group('param_type') or 'str'
            if type_name not in self.accepted_param_types:
                raise ValueError(f"Unknown parameter type: {type_name}")
            params.append(name)
            params_types.append(self._TYPE_MAP[type_name])
            params_defaults.append(m.group('param_default'))
            converters.append((name, type_name))
            parts.append(f"(?P<{name}>{self._TYPE_REGEX[type_name]})")
            pos = m.end()
        parts.append(re.escape(working_path[pos:]))

        self.pattern_str = "^{}$".format("".join(parts))
        self.params_defaults = params_defaults
        self._converters = converters
        return re.compile(self.pattern_str), dict(zip(params, params_types))

    @property
    def accepted_param_types(self):
        """list[str]: Supported route parameter type names (``str``, ``int``, ``float``, ``path``, ``WebSocket``)."""
        return list(self._TYPE_MAP.keys())

    @property
    def param_regex(self):
        """str: Regular expression used to parse ``<name:type=default>`` placeholders."""
        return r"<\s*(?P<param_name>\w+)\s*(:\s*(?P<param_type>\w+)(\s*=\s*(?P<param_default>\w+)\s*)?)?\s*>"

    @property
    def replace_regex(self):
        """str: Legacy format string turning a parameter name into a ``str`` capture group."""
        return r'(?P<{}>.+)'

######################################################################################

class TinAException(Exception):
    """HTTP error exception recognized by ``TinApp`` and ``OxiApp`` handlers.

    Raising ``TinAException(status_code)`` inside any route handler aborts
    request processing and triggers ``app.error()`` with the corresponding HTTP
    status code and standard reason phrase.

    Attributes:
        status (HTTPStatus): Standard ``http.HTTPStatus`` enum member.
        value (int): Numeric HTTP status code (e.g., ``404``).
        phrase (str): Standard HTTP reason phrase (e.g., ``"Not Found"``).

    Example:
        .. code-block:: python

            from oxi.tina.tinapp import TinAException

            @app.get("/items/<item_id:int>")
            async def get_item(item_id: int):
                if item_id not in ITEMS:
                    raise TinAException(404)
                return ITEMS[item_id]
    """
    def __init__(self, status_code: int = 500):
        """Initialize the exception from a standard HTTP status code.

        Args:
            status_code (int): Valid HTTP status code. Defaults to ``500``.
        """
        self.status = HTTPStatus(status_code)
        self.value = self.status.value
        self.phrase = self.status.phrase

    def __repr__(self):
        return f"{self.value} {self.phrase}"

    def __str__(self):
        return self.phrase
    
######################################################################################

async def not_found_app(scope, receive, send):
    """Default fallback ASGI application that returns a ``404 Not Found`` HTML response.

    Args:
        scope (dict): ASGI connection scope dictionary.
        receive (Callable): ASGI receive coroutine.
        send (Callable): ASGI send coroutine.
    """
    # Send a 404 response
    await send({
        'type': 'http.response.start',
        'status': 404,
        'headers': [(b'content-type', b'text/html; charset=utf-8')],
    })
    await send({
        'type': 'http.response.body',
        'body': b'<html><head><title>Not Found</title></head><body><h1>Not Found</h1><p>The requested resource was not found.</p></body></html>',
        'more_body': False
    })

class TinApp():
    """Core ASGI micro-framework class providing routing, forms, sessions, cookies,
    WebSockets, Server-Sent Events (SSE), and sub-application composition.

    ``OxiApp`` inherits directly from ``TinApp``. Most developer-facing features
    — including HTTP route decorators (``@app.get``, ``@app.post``, ``@app.put``,
    ``@app.patch``, ``@app.delete``, ``@app.head``, ``@app.route``), real-time
    decorators (``@app.websocket``, ``@app.sse``), request-scoped ``form`` and
    ``forms`` parsing, SQLite-backed ``session`` storage, cookies, flash
    messages, ``@app.login_required``, and ASGI/WSGI chaining — are implemented
    here.

    Per-request state (such as ``app.session``, ``app.form``, ``app.forms``,
    ``app.scope``, ``app.method``, and ``app.path``) is stored in a
    ``contextvars.ContextVar`` so concurrent asynchronous requests remain
    isolated from one another.
    """
    
    def __init__(
            self, 
            routes: list | None = None, 
            ws_routes: list | None = None, 
            sse_routes: list | None = None, 
            nextcall: Callable = not_found_app
        ):
        """Initialize a ``TinApp`` instance and prepare its SQLite session store.

        Args:
            routes (list[Route] | None): Initial list of HTTP ``Route`` objects.
                Defaults to a new empty list.
            ws_routes (list | None): Initial list of WebSocket route definitions.
                Defaults to a new empty list.
            sse_routes (list | None): Initial list of Server-Sent Events route
                definitions. Defaults to a new empty list.
            nextcall (Callable): Fallback ASGI or WSGI application invoked when
                no local route matches the incoming request. WSGI callables are
                automatically adapted to ASGI. Defaults to :func:`not_found_app`.
        """
        self.routes = list(routes) if routes is not None else []
        self.ws_routes = [self._coerce_route(r, "websocket") for r in (ws_routes or [])]
        self.sse_routes = [self._coerce_route(r, "sse") for r in (sse_routes or [])]
        # Answer ``405 Method Not Allowed`` (with an ``Allow`` header) when the
        # path matches a route but not the request method. Set to ``False`` to
        # fall through to :meth:`next` instead (legacy behaviour).
        self.strict_methods: bool = True
        # Answer ``OPTIONS`` automatically (``204`` + ``Allow``) for matched
        # paths that have no explicit ``OPTIONS`` handler.
        self.auto_options: bool = True
        self.session_ttl: int = 3600
        self.session_cookie_name: str = "session_id"
        self.max_flashes: int = 20
        self.flash_levels: set[str] | tuple[str, ...] | list[str] | None = None
        self._flash_waiters_lock = threading.Lock()
        self._flash_waiters: dict[str, set[tuple[asyncio.AbstractEventLoop, asyncio.Event]]] = {}
        if not nextcall:
            self._next = self.not_found
        else: 
            if TinaHandler.is_wsgi(nextcall): # type: ignore
                self._next = TinaHandler.wsgi2asgi(nextcall) # type: ignore
            else:       
                self._next =  nextcall
        self._init_session_store()

    def _init_session_store(self) -> None:
        """Initialize the session persistence store (overridable by subclasses)."""
        self.create_session_db()

    def _ctx(self) -> SmartDict:
        """Return the active request ContextVar dict, or an isolated fallback."""
        ctx = current_session.get()
        if ctx is None:
            return SmartDict(session_id=None, session_data=SmartDict(user=None)) # type: ignore
        return ctx

    @property
    def session(self):
        """SmartDict: Request-scoped session dictionary persisted in SQLite.

        Supports both dictionary access (``app.session["user"]``) and attribute
        access (``app.session.user``). New sessions are automatically initialized
        with ``user=None`` and a generated ``csrf_token``. Changes are saved
        automatically when modified at the end of each request, or immediately
        via :meth:`set_session_value`, :meth:`del_session_value`, or
        :meth:`save_session`.
        """
        return self._ctx()['session_data'] # type: ignore
    
    @property
    def session_id(self):
        """str: Unique hexadecimal session identifier for the current request.

        Extracted from the incoming ``session_id`` cookie (if valid and active
        in the session store), or newly generated via ``secrets.token_hex(32)``.
        """
        return self._ctx()['session_id'] # type: ignore
    @session_id.setter
    def session_id(self, new_sid):
        ctx = current_session.get()
        if ctx is not None:
            ctx['session_id'] = new_sid # type: ignore

    @property
    def cookies_set(self):
        """list[tuple[bytes, bytes]]: Pending ``Set-Cookie`` response header tuples.

        Populated by :meth:`set_cookie` and :meth:`del_cookie`, then flushed
        onto the outgoing HTTP response headers.
        """
        return self._ctx().get('cookies_set', []) # type: ignore
    @cookies_set.setter
    def cookies_set(self, new_cookies):
        ctx = current_session.get()
        if ctx is not None:
            ctx['cookies_set'] = new_cookies # type: ignore

    @property
    def form(self):
        """dict: Parsed request parameters for the current request.

        Combines URL query string parameters with parsed body fields for
        ``POST``, ``PUT``, and ``PATCH`` requests supporting
        ``application/x-www-form-urlencoded`` and ``application/json``.
        For ``multipart/form-data`` requests, ``app.form`` holds the first
        uploaded file entry (a dict containing ``filename``, ``content``,
        ``content-length``, ``content-type``, and ``name``) or the first part
        if no file was uploaded. Use :attr:`forms` to iterate over all parts.
        """
        return self._ctx().get('form', {}) # type: ignore
    @form.setter
    def form(self, newform):
        ctx = current_session.get()
        if ctx is not None:
            ctx['form'] = newform # type: ignore

    @property
    def forms(self):
        """list[dict]: List of all parsed form parts for the current request.

        For ``multipart/form-data`` uploads, the first element is a dictionary
        of URL query string parameters and each subsequent element represents a
        multipart field or file upload with keys such as ``name``, ``content``
        (raw ``bytes``), ``content-length``, ``content-disposition``, and
        (for files) ``filename`` and ``content-type``. For non-multipart
        requests, this is a single-element list containing :attr:`form`.
        """
        return self._ctx().get('forms', []) # type: ignore
    @forms.setter
    def forms(self, newforms):
        ctx = current_session.get()
        if ctx is not None:
            ctx['forms'] = newforms # type: ignore

    @property
    def files(self):
        """list[dict]: Uploaded file parts from the current ``multipart/form-data`` request.

        Subset of :attr:`forms` containing every part with a non-empty
        ``"filename"`` key (excluding query-string dicts, plain text fields,
        and empty ``<input type="file">`` submissions). Defaults to an empty
        list on non-multipart requests.
        """
        return self._ctx().get('files', []) # type: ignore
    @files.setter
    def files(self, newfiles):
        ctx = current_session.get()
        if ctx is not None:
            ctx['files'] = newfiles # type: ignore

    @property
    def scope(self):
        """dict: Raw ASGI connection ``scope`` for the current request."""
        return self._ctx().get('scope') # type: ignore

    @property
    def receive(self):
        """Callable: ASGI ``receive`` coroutine for the current request."""
        return self._ctx().get('receive', None) # type: ignore

    @property
    def send(self):
        """Callable: ASGI ``send`` coroutine for the current request."""
        return self._ctx().get('send', None) # type: ignore

    @property
    def req_type(self):
        """str: ASGI scope type for the current connection (e.g., ``"http"`` or ``"websocket"``)."""
        return (self._ctx().get('scope') or {}).get('type', 'http') # type: ignore

    @property
    def method(self):
        """str: Lowercase HTTP request method for the current request (e.g., ``"get"``, ``"post"``)."""
        return (self._ctx().get('scope') or {}).get('method', 'GET').lower() # type: ignore

    @property
    def path(self):
        """str: Normalized URL path for the current request (trailing slashes stripped except ``"/"``)."""
        return (self._ctx().get('scope') or {}).get('path', '/') # type: ignore
    @path.setter
    def path(self, new_path):    
        ctx = current_session.get()
        if ctx is not None and ctx.get('scope') is not None:
            ctx['scope']['path'] = new_path # type: ignore

    @staticmethod
    def _is_secure_request(scope: dict) -> bool:
        """Return True if the request arrived over HTTPS (directly or via reverse proxy)."""
        if str(scope.get("scheme", "")).lower() in ("https", "wss"):
            return True
        for raw_k, raw_v in scope.get("headers", []):
            k = raw_k.decode("latin-1").lower() if isinstance(raw_k, (bytes, bytearray)) else str(raw_k).lower()
            if k == "x-forwarded-proto":
                v = raw_v.decode("latin-1").lower() if isinstance(raw_v, (bytes, bytearray)) else str(raw_v).lower()
                return v.split(",")[0].strip() in ("https", "wss")
        return False

    @staticmethod
    def _parse_cookie_header(scope: dict) -> dict[str, str]:
        """Safely parse all ``Cookie`` headers in an ASGI scope.

        Joins multiple ``cookie`` headers, decodes as ``latin-1``, and splits
        on the first ``=`` only so cookie values containing ``=`` (e.g., Base64
        or JWT tokens) never raise ``ValueError``.
        """
        cookie_parts: list[str] = []
        for raw_k, raw_v in scope.get("headers", []):
            k = raw_k.decode("latin-1").lower() if isinstance(raw_k, (bytes, bytearray)) else str(raw_k).lower()
            if k == "cookie":
                v = raw_v.decode("latin-1") if isinstance(raw_v, (bytes, bytearray)) else str(raw_v)
                if v:
                    cookie_parts.append(v)
        cookies: dict[str, str] = {}
        if not cookie_parts:
            return cookies
        for chunk in "; ".join(cookie_parts).split(";"):
            if "=" in chunk:
                name, val = chunk.split("=", 1)
                name = name.strip()
                if name:
                    cookies[name] = val.strip()
        return cookies

    def _extract_session_id(self, scope: dict) -> str | None:
        """Return a validated incoming session cookie value, or ``None``."""
        cookies = self._parse_cookie_header(scope)
        raw_sid = unquote_plus(cookies.get(self.session_cookie_name, ""))
        if raw_sid and _SESSION_ID_RE.match(raw_sid):
            return raw_sid
        return None

    async def _init_request_session(self, scope: dict) -> tuple[str, SmartDict, bool]: # type: ignore
        """Resolve or create ``(session_id, session_data, session_persisted)`` for a request."""
        incoming_sid = self._extract_session_id(scope)
        loaded_data = None
        found = False
        if incoming_sid is not None:
            loaded_data, found = await self._load_session_record(incoming_sid)

        if found and loaded_data is not None:
            return incoming_sid, loaded_data, True # type: ignore
        # Mint a fresh server-generated 256-bit ID (defends against session fixation)
        return (
            secrets.token_hex(32),
            SmartDict(user=None, csrf_token=TinaHandler.generate_csrf_token()), # type: ignore
            False,
        )

    def _queue_initial_session_cookie(self, scope: dict, session_id: str) -> None:
        """Queue the initial outgoing session cookie for the active request."""
        self.set_cookie(
            self.session_cookie_name,
            session_id,
            max_age=self.session_ttl,
            path='/',
            httponly=True,
            secure=self._is_secure_request(scope),
            samesite='Lax',
        )

    def get_session_id(self, scope):
        """Extract a valid ``session_id`` cookie from the ASGI scope, or generate a new one.

        Args:
            scope (dict): ASGI connection scope containing the ``headers`` list.

        Returns:
            str: Validated ``session_id`` cookie value, or a newly generated
            64-character hexadecimal token (256 bits) if absent or malformed.
        """
        return self._extract_session_id(scope) or secrets.token_hex(32)

    def _session_db_path(self) -> str:
        return f"{self.session_directory}{os.path.sep}sessions.sqlite"

    def _connect_session_db(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._session_db_path(), timeout=5.0)
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA busy_timeout=5000;")
        return conn

    def create_session_db(self):
        """Ensure the SQLite database file, ``sessions`` table, and TTL index exist.

        Creates ``<session_directory>/sessions.sqlite`` in WAL mode with a
        ``sessions(sid, session, expires_at)`` table. Automatically migrates
        legacy databases that lack the ``expires_at`` column.
        """
        conn = None
        try:
            with _session_db_lock:
                conn = self._connect_session_db()
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS sessions (
                        sid TEXT NOT NULL PRIMARY KEY,
                        session TEXT NOT NULL,
                        expires_at REAL NOT NULL DEFAULT 0
                    );
                    """
                )
                cols = {row[1] for row in conn.execute("PRAGMA table_info(sessions);").fetchall()}
                if "expires_at" not in cols:
                    conn.execute("ALTER TABLE sessions ADD COLUMN expires_at REAL NOT NULL DEFAULT 0;")
                conn.execute("CREATE INDEX IF NOT EXISTS idx_sessions_expires_at ON sessions(expires_at);")
                conn.commit()
        except Exception as exc:
            logger.warning("Couldn't initialize session database '%s': %s", self._session_db_path(), exc)
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception as exc:
                    logger.debug("Couldn't close session connection: %s", exc)

    async def _load_session_record(self, session_id: str) -> tuple[SmartDict | None, bool]:
        """Load an active (non-expired) session record from SQLite without mutating DB."""
        def _query():
            conn = None
            try:
                with _session_db_lock:
                    conn = self._connect_session_db()
                    row = conn.execute(
                        "SELECT session, expires_at FROM sessions WHERE sid = ?;",
                        (session_id,),
                    ).fetchone()
                    if row is None:
                        return None, False
                    raw_json, expires_at = row[0], row[1]
                    if expires_at and expires_at > 0 and expires_at <= time.time():
                        conn.execute("DELETE FROM sessions WHERE sid = ?;", (session_id,))
                        conn.commit()
                        return None, False
                    return SmartDict(json.loads(raw_json)), True # type: ignore
            except Exception as exc:
                logger.warning("Couldn't load session %s: %s", session_id, exc)
                return None, False
            finally:
                if conn is not None:
                    try:
                        conn.close()
                    except Exception as exc:
                        logger.debug("Couldn't close session connection: %s", exc)

        return await asyncio.to_thread(_query)

    async def _delete_session_record(self, session_id: str) -> None:
        """Delete a single session row from SQLite by ``session_id``."""
        def _delete():
            conn = None
            try:
                with _session_db_lock:
                    conn = self._connect_session_db()
                    conn.execute("DELETE FROM sessions WHERE sid = ?;", (session_id,))
                    conn.commit()
            except Exception as exc:
                logger.warning("Couldn't delete session %s: %s", session_id, exc)
            finally:
                if conn is not None:
                    try:
                        conn.close()
                    except Exception as exc:
                        logger.debug("Couldn't close session connection: %s", exc)

        await asyncio.to_thread(_delete)

    async def cleanup_expired_sessions(self) -> int:
        """Delete all expired rows from ``sessions.sqlite`` and return the number removed."""
        def _cleanup() -> int:
            global _last_session_cleanup
            conn = None
            try:
                with _session_db_lock:
                    now = time.time()
                    conn = self._connect_session_db()
                    cur = conn.execute(
                        "DELETE FROM sessions WHERE expires_at > 0 AND expires_at <= ?;",
                        (now,),
                    )
                    conn.commit()
                    _last_session_cleanup = now
                    return cur.rowcount if cur.rowcount is not None and cur.rowcount >= 0 else 0
            except Exception as exc:
                logger.warning("Couldn't prune expired sessions: %s", exc)
                return 0
            finally:
                if conn is not None:
                    try:
                        conn.close()
                    except Exception as exc:
                        logger.debug("Couldn't close session connection: %s", exc)

        return await asyncio.to_thread(_cleanup)

    async def save_session(self, *, force: bool = False, only_if_dirty: bool = False) -> None:
        """Persist the current request's :attr:`session` dictionary to SQLite.

        Uses dirty-tracking to skip redundant writes on read-only requests
        (preventing both wasted SQLite I/O and lost-update races between
        concurrent browser requests). Writes atomically via
        ``INSERT ... ON CONFLICT(sid) DO UPDATE`` in WAL mode with a sliding
        ``expires_at`` TTL.

        Args:
            force (bool): Write even if the session has not changed since load.
                Defaults to ``False``.
            only_if_dirty (bool): Skip writing brand-new unmodified sessions
                (used for WebSocket/SSE connections that never touch session
                state). Defaults to ``False``.
        """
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

        expires_at = time.time() + self.session_ttl if self.session_ttl > 0 else 0.0

        def _upsert():
            global _last_session_cleanup
            conn = None
            try:
                with _session_db_lock:
                    now = time.time()
                    conn = self._connect_session_db()
                    conn.execute(
                        """
                        INSERT INTO sessions (sid, session, expires_at)
                        VALUES (?, ?, ?)
                        ON CONFLICT(sid) DO UPDATE SET
                            session = excluded.session,
                            expires_at = excluded.expires_at;
                        """,
                        (sid, dumped_session, expires_at),
                    )
                    if now - _last_session_cleanup >= _SESSION_CLEANUP_INTERVAL:
                        conn.execute(
                            "DELETE FROM sessions WHERE expires_at > 0 AND expires_at <= ?;",
                            (now,),
                        )
                        _last_session_cleanup = now
                    conn.commit()
                    return True
            except Exception as exc:
                logger.warning("%s: Couldn't save session: %s", exc.__class__.__name__, exc)
                return False
            finally:
                if conn is not None:
                    try:
                        conn.close()
                    except Exception as exc:
                        logger.debug("Couldn't close session connection: %s", exc)

        ok = await asyncio.to_thread(_upsert)
        if ok:
            ctx["initial_session_json"] = dumped_session
            ctx["session_persisted"] = True

    async def get_session_data(self, session_id) -> SmartDict: # type: ignore
        """Load session data for ``session_id`` from SQLite, returning defaults if absent or expired.

        Does **not** write an empty row into SQLite on read; persistence is
        handled lazily by :meth:`save_session` or :meth:`store_session_data`.

        Args:
            session_id (str): Session identifier token.

        Returns:
            SmartDict: Loaded session dictionary, or a fresh ``SmartDict``
            initialized with ``user=None`` and a new ``csrf_token``.
        """
        data, found = await self._load_session_record(session_id)
        if found and data is not None:
            return data
        return SmartDict(user=None, csrf_token=TinaHandler.generate_csrf_token()) # type: ignore

    async def store_session_data(self, session_id: str, session_data: SmartDict) -> None: # type: ignore
        """Explicitly store a session dictionary for an arbitrary ``session_id``.

        Args:
            session_id (str): Session identifier to insert or update.
            session_data (SmartDict): JSON-serializable session mapping to persist.
        """
        dumped = json.dumps(session_data, sort_keys=True, ensure_ascii=False)
        expires_at = time.time() + self.session_ttl if self.session_ttl > 0 else 0.0

        def _store():
            conn = None
            try:
                with _session_db_lock:
                    conn = self._connect_session_db()
                    conn.execute(
                        """
                        INSERT INTO sessions (sid, session, expires_at)
                        VALUES (?, ?, ?)
                        ON CONFLICT(sid) DO UPDATE SET
                            session = excluded.session,
                            expires_at = excluded.expires_at;
                        """,
                        (session_id, dumped, expires_at),
                    )
                    conn.commit()
            except Exception as exc:
                logger.warning("Couldn't save session %s: %s", session_id, exc)
            finally:
                if conn is not None:
                    try:
                        conn.close()
                    except Exception as exc:
                        logger.debug("Couldn't close session connection: %s", exc)

        await asyncio.to_thread(_store)

    async def set_session_value(self, key: str, value: Any) -> None:
        """Set a key in the current request's session and persist immediately.

        Args:
            key (str): Session key name.
            value (Any): JSON-serializable value to store.
        """
        self.session[key] = value
        await self.save_session()

    async def rotate_session(self) -> str:
        """Rotate the current session ID to prevent session fixation (e.g., on login).

        Generates a fresh 256-bit token, deletes the old session record from
        SQLite, persists the current :attr:`session` under the new ID, and
        updates the outgoing ``session_id`` cookie.

        Returns:
            str: The newly minted session identifier.
        """
        ctx = current_session.get()
        old_sid = ctx.get("session_id") if ctx is not None else None
        new_sid = secrets.token_hex(32)
        if ctx is not None:
            ctx["session_id"] = new_sid
            ctx["session_deleted"] = False
            ctx["session_persisted"] = False
            scope = ctx.get("scope") or {}
            self.set_cookie(
                self.session_cookie_name,
                new_sid,
                max_age=self.session_ttl,
                path="/",
                httponly=True,
                secure=self._is_secure_request(scope),
                samesite="Lax",
            )
        if old_sid and old_sid != new_sid:
            await self._delete_session_record(old_sid)
        await self.save_session(force=True)
        return new_sid

    async def delete_session(self) -> None:
        """Destroy the current session in SQLite and expire the client's cookie."""
        ctx = current_session.get()
        if ctx is None:
            return
        old_sid = ctx.get("session_id")
        ctx["session_data"] = SmartDict(user=None, csrf_token=TinaHandler.generate_csrf_token()) # type: ignore
        ctx["session_deleted"] = True
        ctx["session_persisted"] = False
        scope = ctx.get("scope") or {}
        self.del_cookie(
            self.session_cookie_name,
            path="/",
            httponly=True,
            secure=self._is_secure_request(scope),
            samesite="Lax",
        )
        if old_sid:
            await self._delete_session_record(old_sid)

    async def reload_session(self) -> SmartDict: # type: ignore
        """Reload the current request's :attr:`session` snapshot from SQLite.

        Useful inside long-lived WebSocket or SSE handlers that need to pick up
        session mutations written by concurrent HTTP requests.

        Returns:
            SmartDict: Refreshed session dictionary.
        """
        ctx = current_session.get()
        if ctx is None or not ctx.get("session_id"):
            return self.session
        data, found = await self._load_session_record(ctx["session_id"])
        if found and data is not None:
            ctx["session_data"] = data
            ctx["initial_session_json"] = json.dumps(data, sort_keys=True, ensure_ascii=False)
            ctx["session_persisted"] = True
        return ctx["session_data"]

    async def __call__(self, scope: dict, receive: Callable, send: Callable)-> None:
        """ASGI 3.0 callable entry point handling lifespan, HTTP, WebSocket, and SSE traffic.

        For every incoming HTTP or WebSocket connection this method:

        1. Resolves or creates a ``session_id`` cookie and loads session data
           from SQLite into the request-scoped ``ContextVar``.
        2. Dispatches WebSocket scopes to matching ``@app.websocket`` routes.
        3. Dispatches SSE paths to matching ``@app.sse`` async-generator routes
           with ``Content-Type: text/event-stream``.
        4. Dispatches standard HTTP methods (``HEAD``, ``GET``, ``POST``,
           ``PUT``, ``PATCH``, ``DELETE``) to matching routes, populating
           :attr:`form` and :attr:`forms` before calling the handler (sync
           handlers run in a worker thread via ``asyncio.to_thread``).
        5. Streams async-generator return values as Server-Sent Events, sends
           buffered/chunked responses for non-empty payloads, or delegates
           unmatched requests to :meth:`next`.
        6. Saves session state and resets the ``ContextVar`` token.

        Args:
            scope (dict): ASGI connection scope dictionary.
            receive (Callable): ASGI receive coroutine.
            send (Callable): ASGI send coroutine.
        """

        if scope["type"].lower() == "lifespan":
            while True:
                message = await receive()
                if message["type"].lower() == "lifespan.startup":
                    logger.info("Starting up TinApp ASGI application...")
                    await send({"type": "lifespan.startup.complete"})
                elif message["type"].lower() == "lifespan.shutdown":
                    logger.info("Shutting down TinApp ASGI application...")
                    await send({"type": "lifespan.shutdown.complete"})
                    return
                else:
                    raise ValueError(f"Unexpected message: {message}")

        response_sent = False
        is_head_request = (
            scope.get("type") == "http"
            and str(scope.get("method", "GET")).upper() == "HEAD"
        )

        async def tracked_send(event: dict):
            nonlocal response_sent
            if isinstance(event, dict):
                event_type = event.get("type")
                if event_type == "http.response.start":
                    response_sent = True
                elif is_head_request and event_type == "http.response.body" and event.get("body"):
                    # RFC 9110 §9.3.2: a HEAD response never carries a body,
                    # whoever produced it (route handler, error page, static app...).
                    event = {**event, "body": b""}
            return await send(event)

        session_id, session_data, session_persisted = await self._init_request_session(scope)

        initial_session_json = json.dumps(session_data, sort_keys=True, ensure_ascii=False)
        session_token = current_session.set(SmartDict( # type: ignore
            session_id=session_id,
            session_data=session_data,
            initial_session_json=initial_session_json,
            session_persisted=session_persisted,
            session_deleted=False,
            is_streaming=False,
            receive=receive,
            send=tracked_send,
            scope=scope,
        ))
        self._queue_initial_session_cookie(scope, session_id)
 
        if self.scope.get("path").endswith("/") and len(self.scope.get("path")) > 1:  # type: ignore
            self.scope['path'] = self.scope.get('path')[:-1] # type: ignore

        if not self.session.get('csrf_token'):
            self.session['csrf_token'] = TinaHandler.generate_csrf_token()

        response_body = b''
        if self.req_type == 'websocket':
            ctx_ws = current_session.get()
            if ctx_ws is not None:
                ctx_ws["is_streaming"] = True
            req_ws_path = self.path.rstrip('/') or '/'
            for index, entry in enumerate(self.ws_routes):
                ws_route = entry if isinstance(entry, Route) else self._coerce_route(entry, "websocket")
                if ws_route is not entry:
                    self.ws_routes[index] = ws_route
                ws_args = ws_route.resolve(req_ws_path)
                if ws_args is None:
                    continue
                ws = WebSocket(scope, receive, send) # type: ignore
                try:
                    await ws_route.func(ws, *ws_args)
                except (WSDisconnection, BrokenPipeError, ConnectionResetError):
                    pass
                finally:
                    if hasattr(ws, "_cancel_heartbeat"):
                        ws._cancel_heartbeat()
                    await self.save_session(only_if_dirty=True)
                    current_session.reset(session_token) # type: ignore
                return
            # No matching WebSocket route: reject cleanly per ASGI WebSocket spec
            try:
                await send({"type": "websocket.close", "code": 1000})
            except OSError:
                pass
            finally:
                current_session.reset(session_token) # type: ignore
            return

        method = str(scope.get('method', 'GET')).upper()
        path = self.path

        if path == '/tinademo' and method in ('GET', 'HEAD'):
            await demo_app(self.scope, receive, tracked_send) # type: ignore
            await self.save_session()
            return current_session.reset(session_token) # type: ignore

        route, route_args, allowed = self._resolve_route(method, path)

        if route is None:
            if allowed and method == 'OPTIONS' and self.auto_options:
                await self._send_options(allowed)
                await self.save_session(only_if_dirty=True)
                return current_session.reset(session_token) # type: ignore
            if allowed and self.strict_methods:
                await self._send_method_not_allowed(allowed)
                await self.save_session(only_if_dirty=True)
                return current_session.reset(session_token) # type: ignore
            return await self._delegate_to_next(scope, receive, tracked_send, session_token)

        stream_headers = [
            (b'content-type', b'text/event-stream'),
            (b'cache-control', b'no-cache'),
            (b'x-accel-buffering', b'no'),
        ]

        if route.kind == 'sse' and is_head_request:
            # Advertise the stream without starting the generator.
            await tracked_send(SmartDict(type='http.response.start', status=200, headers=[*stream_headers, *self._stream_cookie_headers()])) # type: ignore
            await tracked_send(SmartDict(type='http.response.body', body=b'', more_body=False)) # type: ignore
            await self.save_session(only_if_dirty=True)
            return current_session.reset(session_token) # type: ignore

        if not getattr(route.func, "_is_mounted", False):
            await self._parse_request_body(scope, receive, method)

        try:
            response_body = await self._invoke_handler(route, route_args) # type: ignore
        except TinAException as exc:
            await self.error(exc.value)
            await self.save_session()
            return current_session.reset(session_token) # type: ignore
        except Exception as exc:
            logger.exception("Exception occurred while handling path %s", self.path)
            await self.error(500, str(exc))
            await self.save_session()
            return current_session.reset(session_token) # type: ignore

        if inspect.isasyncgen(response_body):
            ctx_sse = current_session.get()
            if ctx_sse is not None:
                ctx_sse["is_streaming"] = True
            try:
                response_headers = [*stream_headers, *self._stream_cookie_headers()]
                startdict = SmartDict(type='http.response.start', status=200, headers=response_headers) # type: ignore
                await tracked_send(startdict)
                if is_head_request:
                    await tracked_send(SmartDict(type='http.response.body', body=b'', more_body=False)) # type: ignore
                else:
                    stream_closed = False
                    async for item in response_body:
                        try:
                            if len(item) == 0: # type: ignore
                                bodydict = SmartDict(type='http.response.body', body=b'', more_body=False) # type: ignore
                                await tracked_send(bodydict)
                                stream_closed = True
                                break
                            bodydict = SmartDict(type='http.response.body', body=to_bytes(item), more_body=True) # type: ignore
                            await tracked_send(bodydict)
                        except (BrokenPipeError, ConnectionResetError, OSError):
                            stream_closed = True
                            with contextlib.suppress(StopAsyncIteration, GeneratorExit, Exception):
                                await response_body.asend("stop") # type: ignore
                            break
                        except asyncio.CancelledError:
                            stream_closed = True
                            raise
                        except Exception:
                            stream_closed = True
                            with contextlib.suppress(StopAsyncIteration, GeneratorExit, Exception):
                                await response_body.asend("stop") # type: ignore
                            break
                    if not stream_closed:
                        await tracked_send(SmartDict(type='http.response.body', body=b'', more_body=False)) # type: ignore
            except (BrokenPipeError, ConnectionResetError, OSError):
                pass
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning(
                    "Exception occurred while sending asyncgen content to client on route '%s': %s",
                    scope.get('path'),
                    exc,
                )
            finally:
                with contextlib.suppress(Exception, asyncio.CancelledError):
                    await response_body.aclose()
                await self.save_session(only_if_dirty=True)
                logger.debug("Async generator closed for path '%s'.", scope.get('path'))
                current_session.reset(session_token) # type: ignore

        elif response_sent:
            await self.save_session()
            current_session.reset(session_token) # type: ignore

        elif len(response_body):
            await self.save_session()
            if not isinstance(response_body, (tuple, list)):
                response_body = [response_body]
            total_len = sum(map(len, response_body))
            response_headers = [(b'content-type', to_bytes(route.content_type)), (b'content-length', str(total_len).encode('utf-8'))] # type: ignore
            if route.content_disposition:
                response_headers.append((b'content-disposition', to_bytes(route.content_disposition))) # type: ignore
            if len(self.cookies_set):
                response_headers += self.cookies_set
                self.cookies_set = []
            try:
                startdict = SmartDict(type='http.response.start', status=200, headers=response_headers) # type: ignore
                await tracked_send(startdict)
            except Exception:
                pass
            if not is_head_request:
                for item in iter(response_body):
                    try:
                        bodydict = SmartDict(type='http.response.body', body=item, more_body=True) # type: ignore
                        await tracked_send(bodydict)
                    except Exception:
                        break
            try:
                bodydict = SmartDict(type='http.response.body', body=b'', more_body=False) # type: ignore
                await tracked_send(bodydict)
            except Exception:
                pass
            current_session.reset(session_token) # type: ignore
        else:
            # The handler matched but produced no body and sent nothing itself:
            # answer ``204 No Content`` (flushing any queued cookies) instead of
            # silently falling through to the next app (which used to yield 404).
            try:
                await self.nocontent()
            except Exception as exc:
                logger.debug("Exception sending 204 No Content: %s", exc)
            finally:
                current_session.reset(session_token) # type: ignore

    # ------------------------------------------------------------------ routing helpers

    @staticmethod
    def _coerce_route(entry: Any, kind: str) -> "Route":
        """Return ``entry`` as a :class:`Route` of ``kind`` (upgrading legacy ``{path, func}`` dicts)."""
        if isinstance(entry, Route):
            if entry.kind == "http" and kind != "http":
                entry.kind = kind
                if entry.infer_params:
                    entry.infer_params = False
                    entry.pattern, entry.types = entry.build_pattern()
            return entry
        return Route(
            methods=["GET"],
            path=entry.get("path", "/"),
            func=entry.get("func"),
            content_type="text/event-stream" if kind == "sse" else "text/html; charset=utf-8",
            kind=kind,
            infer_params=False,
        )

    def _resolve_route(self, method: str, path: str) -> tuple["Route | None", list | None, list[str]]:
        """Find the route serving ``method`` + ``path``.

        Resolution rules:

        * Routes are tried in registration order (SSE routes first, as before).
        * An explicit route for ``method`` always wins.
        * ``HEAD`` falls back to the first matching ``GET`` route.
        * When nothing accepts ``method`` but the path matches other routes,
          the list of allowed methods is returned so the caller can answer
          ``405`` or an automatic ``OPTIONS``.

        Returns:
            tuple: ``(route, args, allowed_methods)``; ``route`` and ``args``
            are ``None`` when no route accepts ``method``.
        """
        allowed: list[str] = []
        head_fallback: tuple[Route, list] | None = None
        for routes_list, kind in ((self.sse_routes, "sse"), (self.routes, "http")):
            for index, entry in enumerate(routes_list):
                route = entry if isinstance(entry, Route) else self._coerce_route(entry, kind)
                if route is not entry:
                    routes_list[index] = route
                args = route.resolve(path)
                if args is None:
                    continue
                if method in route.methods:
                    return route, args, list(route.methods)
                if method == "HEAD" and head_fallback is None and "GET" in route.methods:
                    head_fallback = (route, args)
                for m in route.methods:
                    if m not in allowed:
                        allowed.append(m)
        if head_fallback is not None:
            return head_fallback[0], head_fallback[1], allowed
        if "GET" in allowed and "HEAD" not in allowed:
            allowed.append("HEAD")
        if allowed and self.auto_options and "OPTIONS" not in allowed:
            allowed.append("OPTIONS")
        return None, None, allowed

    def allowed_methods(self, path: str) -> list[str]:
        """Return the HTTP methods that registered HTTP/SSE routes accept for ``path``.

        Includes the implicit ``HEAD`` (for ``GET`` routes) and ``OPTIONS``
        (when :attr:`auto_options` is enabled).

        Args:
            path (str): URL path to inspect (e.g., ``"/users/7"``).

        Returns:
            list[str]: Upper-case method names, empty if no route matches.
        """
        if len(path) > 1:
            path = path.rstrip('/') or '/'
        _, _, allowed = self._resolve_route("\x00", path)
        return allowed

    async def _parse_request_body(self, scope: dict, receive: Callable, method: str) -> None:
        """Populate :attr:`form` / :attr:`forms` from the query string and request body."""
        headers = dict((bytes(k).lower(), bytes(v)) for k, v in scope.get('headers', []) or [])
        has_body = method in ('POST', 'PUT', 'PATCH') or (
            method == 'DELETE'
            and (headers.get(b'content-length', b'0').strip() not in (b'', b'0') or b'transfer-encoding' in headers)
        )
        if not has_body:
            self.form = await TinaHandler.form(scope, b'') # type: ignore
            self.forms = [self.form]
            self.files = []
            return
        chunks = []
        while True:
            msg = await receive()
            chunk = msg.get('body') or b''
            if chunk:
                chunks.append(chunk)
            if not msg.get('more_body', False):
                break
        body = b''.join(chunks)
        content_type = headers.get(b'content-type', b'')
        is_multipart = b'multipart/form-data' in content_type or (not content_type and b'form-data' in body)
        if is_multipart:
            self.forms = await TinaHandler.form_list(scope, body) # type: ignore
            self.files = [
                f for f in self.forms
                if isinstance(f, dict) and f.get('filename')
            ]
            self.form = None
            for f in self.forms:
                if isinstance(f, dict) and 'filename' in f:
                    self.form = f
                    break
            if not self.form and self.forms:
                self.form = self.forms[0]
        else:
            self.form = await TinaHandler.form(scope, body) # type: ignore
            self.forms = [self.form]
            self.files = []

    async def _invoke_handler(self, route: "Route", args: list) -> Any:
        """Call ``route.func`` (async, sync or async-generator) and normalize its result.

        Returns:
            bytes | list | AsyncGenerator: Response payload, or an async
            generator to be streamed as Server-Sent Events.
        """
        func = route.func
        kwargs = route.kwargs or {}
        if inspect.isasyncgenfunction(func):
            return func(*args, **kwargs)
        if inspect.iscoroutinefunction(func):
            result = await func(*args, **kwargs)
        else:
            result = await asyncio.to_thread(func, *args, **kwargs)
        if inspect.isawaitable(result):
            result = await result
        if result is None:
            return b""
        if inspect.isasyncgen(result):
            return result
        return to_bytes(result) # type: ignore

    def _stream_cookie_headers(self) -> list[tuple[bytes, bytes]]:
        """Flush queued ``Set-Cookie`` headers for a streaming (SSE) response.

        The session cookie of a brand-new, never-persisted session is dropped:
        streams don't persist empty sessions, so advertising that ID would just
        make the browser send back an unknown token on its next request.
        """
        cookies = list(self.cookies_set or [])
        self.cookies_set = []
        ctx = current_session.get()
        if ctx is not None and not ctx.get("session_persisted"):
            prefix = f"{self.session_cookie_name}=".encode("latin-1")
            cookies = [c for c in cookies if not bytes(c[1]).startswith(prefix)]
        return cookies

    async def _send_options(self, allowed: list[str]) -> None:
        """Send an automatic ``204 No Content`` answer to ``OPTIONS`` with an ``Allow`` header."""
        headers = [(b'allow', ", ".join(allowed).encode('latin-1')), (b'content-length', b'0')]
        await self.send(SmartDict(type='http.response.start', status=204, headers=headers)) # type: ignore
        await self.send(SmartDict(type='http.response.body', body=b'', more_body=False)) # type: ignore

    async def _send_method_not_allowed(self, allowed: list[str]) -> None:
        """Send ``405 Method Not Allowed`` (rendered by :meth:`error`) plus an ``Allow`` header."""
        ctx = current_session.get()
        allow_value = ", ".join(allowed).encode('latin-1')
        original_send = ctx.get("send") if ctx is not None else None
        if ctx is None or original_send is None:
            return

        async def send_with_allow(event: dict):
            if isinstance(event, dict) and event.get("type") == "http.response.start":
                event = {**event, "headers": [*(event.get("headers") or []), (b'allow', allow_value)]}
            return await original_send(event)

        ctx["send"] = send_with_allow
        try:
            await self.error(405, f"Method {self.method.upper()} is not allowed for {self.path}. Allowed: {', '.join(allowed)}.")
        finally:
            ctx["send"] = original_send

    async def _delegate_to_next(self, scope: dict, receive: Callable, send: Callable, session_token: Any) -> None:
        """Forward an unmatched request to the next app in the chain (static files, mounted apps...)."""
        try:
            if scope.get('protocol') is None:
                scope['protocol'] = 'HTTP/1.1'
            await asyncio.create_task(self.next(scope, receive, send))
            await asyncio.sleep(0.01)
            await self.save_session(only_if_dirty=True)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            excname = exc.__class__.__name__
            logger.exception(
                "%s: something went wrong while managing next handler of ASGI app: %s",
                excname,
                exc,
            )
            return await self.error(500, f"{excname}: {exc}")
        finally:
            try:
                current_session.reset(session_token) # type: ignore
            except Exception as exc:
                excname = exc.__class__.__name__
                logger.warning(
                    "%s: something went wrong while restoring current_session with token %s: %s",
                    excname,
                    session_token,
                    exc,
                )

    async def send_static(self):
        """Serve the current request as a static file using TinA's built-in static handler.

        Returns:
            Any: Result of awaiting TinA's ``static_app`` for the active request.
        """
        return await static_app(self.scope, self.receive, self.send, True) # type: ignore
    
    @classmethod
    def scaffold(cls, filename: str | None = None, menu_items: list[tuple[str, str]] | None = None):
        """Generate a starter TinApp Python source file with navigation and sample routes.

        Args:
            filename (str | None): Destination file path. If ``None``, writes
                to ``sys.stdout``. When a path is provided, the generated file
                is marked executable (``0o755``).
            menu_items (list[tuple[str, str]]): Optional ``(label, path)`` pairs
                to add to the generated navbar and route handlers.

        Returns:
            str: Generated Python source code.
        """
        h1style = "'text-align: center; margin-top: 0.5em;'"
        lines = [
            "#!/usr/bin/env python3",
            "#-*- coding: utf_8 -*-",
            "",
            "import asyncio",
            "from tinaserver import run_dev_server, static_app, tina_port",
            "from tinapp import TinApp",
            "from template import NavBar, MenuItem, Head, Body, HTMLApp, render_template, load_template",
            "",
            'itemHome = MenuItem("Home", "/")',
            'itemAbout = MenuItem("About", "/about")',
            'navBar = NavBar(head="Skeleton TinA App", items=[itemHome, itemAbout])',

        ]

        handlers_lines = []
        menu_items = list(menu_items) if menu_items else []
        if len(menu_items):
            menu_items.reverse()
            for index, menu_item in enumerate(menu_items):
                newitem = f'item{index}'
                newline = f'{newitem} = MenuItem("{menu_item[0].title()}", "{menu_item[1]}")'
                lines.append(newline)
                newline = f'navBar.items.insert(1, {newitem})'
                lines.append(newline)
                handlers_lines.append(f'@skel_app.get("{menu_item[1]}")')
                handlers_lines.append(f'def func_{newitem}():')
                handlers_lines.append(f'    info = "<h1 style={h1style}>{menu_item[0].title()} page</h1>"')
                handlers_lines.append('    return render_template(str(htmlApp), contents=info)')
                handlers_lines.append('')

        lines.append('htmlApp = HTMLApp(head=Head(title="Skeleton TinA App"), body=Body(navbar=navBar))')
        lines.append('')
        lines.append('skel_app = TinApp()')
        lines.append('skel_app.set_next(static_app)')
        lines.append('')

        lines.append('@skel_app.get("/")')
        lines.append('def home():')
        lines.append(f'    home_info = "<h1 style={h1style}>Home page</h1>"')
        lines.append('    return render_template(str(htmlApp), contents=home_info)')
        lines.append('')
        lines.append('@skel_app.get("/about")')
        lines.append('def about():')
        lines.append(f'    about_info = "<h1 style={h1style}>About page</h1>"')
        lines.append('    return render_template(str(htmlApp), contents=about_info)')
        lines.append('')

        for l in handlers_lines:
            lines.append(l)

        lines.append('def main():')
        lines.append('    try:')
        lines.append('        asyncio.run(run_dev_server(app=skel_app, host="0.0.0.0", port=tina_port))')
        lines.append('    except KeyboardInterrupt:')
        lines.append('        print()')
        lines.append('        print("Server closing. Bye for now...")')
        lines.append('')
        lines.append('if __name__ == "__main__":')
        lines.append('    main()')
        lines.append('')
        lines.append('#Skeleton App End')



        fp = open(filename, 'w') if filename else sys.stdout
        text = '\n'.join(lines)
        fp.write(text)
        if filename:
            fp.close()
            os.chmod(filename, 0o755)
        else:
            fp.flush()

        return text
    
#################################################################################################################################
            
    def set_next(self, next_app):
        """Register the fallback ASGI or WSGI application in the request chain.

        When no route in this app matches an incoming request, execution is
        forwarded to ``next_app``. WSGI callables (such as Flask or Django
        applications) are automatically detected and wrapped with an ASGI
        adapter.

        Args:
            next_app (Callable): Downstream ASGI or WSGI callable (for example,
                ``oxi.static.static_app`` or another ``OxiApp``).
        """
        if TinaHandler.is_wsgi(next_app): # type: ignore
            self._next = TinaHandler.wsgi2asgi(next_app) # type: ignore
        else:
            self._next = next_app

    async def next(self, scope: dict, receive: Callable, send: Callable) -> None:
        """Delegate an unhandled ASGI request to the configured fallback app.

        Args:
            scope (dict): ASGI connection scope.
            receive (Callable): ASGI receive coroutine.
            send (Callable): ASGI send coroutine.
        """
        return await self._next(scope, receive, send)
    
    async def error(self, code: int = 404, msg: str = ""):
        """Send an HTML HTTP error response using the active request context.

        The HTTP reason phrase is derived automatically from ``code`` via
        :class:`http.HTTPStatus`. If ``code`` is not a valid standard HTTP
        status code, it is normalized to ``400 Bad Request``.

        Note:
            :class:`oxi.oxiapp.OxiApp` overrides this method to render a styled
            OxiServer error page with client IP, request info, server
            timestamp, and optional ``msg`` detail.

        Args:
            code (int): HTTP status code. Defaults to ``404``.
            msg (str): Optional human-readable error detail displayed in the
                response body. Defaults to ``""``.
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
        if not rsend:
            return

        detail = msg or phrase
        body = TinaHandler.get_error_template().format(code, code, rscope.get('path', '/'), detail, tina_version) # type: ignore
        body_bytes = body.encode('utf-8')
        headers = [(b'content-type', b'text/html; charset=utf-8'), (b'content-length', str(len(body_bytes)).encode('utf-8'))]
        startdict = {
            'type': 'http.response.start',
            'status': code,
            'headers': headers
        }
        bodydict = {
            'type': 'http.response.body',
            'body': body_bytes,
            'more_body': False
        }
        try:
            await rsend(startdict) # type: ignore
        except Exception as exc:
            logger.debug("Exception sending error-response headers: %s", exc)
        try:
            return await rsend(bodydict) # type: ignore
        except Exception as exc:
            logger.debug("Exception sending error-response body: %s", exc)

    async def not_found(self, scope: dict, _: Any = None, send: Callable | None = None):
        """Send a ``404 Not Found`` HTML error response for the requested path.

        Args:
            scope (dict): ASGI connection scope.
            _ (Any): Unused ASGI ``receive`` placeholder.
            send (Callable | None): Unused ASGI ``send`` placeholder (resolved from active request).
        """
        path = (self.scope or scope or {}).get("path", "/")
        return await self.error(404, f"{path} not found.")

    async def internal_error(self, scope: dict, _: Any = None, send: Callable | None = None):
        """Send a ``500 Internal Server Error`` HTML error response.

        Args:
            scope (dict): ASGI connection scope.
            _ (Any): Unused ASGI ``receive`` placeholder.
            send (Callable | None): Unused ASGI ``send`` placeholder (resolved from active request).
        """
        return await self.error(500, "Internal server error.")

    async def redirect(self, where):
        """Send an HTTP ``303 See Other`` redirect response to ``where``.

        Persists any pending session mutations and flushes queued cookies onto
        the redirect response headers before sending ``http.response.start``.
        Callers should typically return ``b""`` (or ``return await app.redirect(...)``)
        after invoking this method so no additional body is sent.

        Args:
            where (str | bytes): Target URL or relative path for the
                ``Location`` header (e.g., ``"/login"``).
        """
        await self.save_session()
        response_headers = [(b'location', to_bytes(where))] # type: ignore
        if len(self.cookies_set):
            response_headers += self.cookies_set
            self.cookies_set = []
        start_dict = SmartDict(type='http.response.start', status=303, headers=response_headers) # type: ignore
        body_dict = SmartDict(type='http.response.body', body=b'', more_body=False) # type: ignore
        await self.send(start_dict) # type: ignore
        await self.send(body_dict) # type: ignore

    async def nocontent(self):
        """Send an HTTP ``204 No Content`` response with any queued cookies.

        Persists any pending session mutations before flushing headers.
        Useful for ``DELETE``, ``PUT``, or background action endpoints that do
        not return a response body.
        """
        await self.save_session()
        response_headers = [(b'content-length', b'0')]
        if len(self.cookies_set):
            response_headers += self.cookies_set
            self.cookies_set = []
        start_dict = SmartDict(type='http.response.start', status=204, headers=response_headers) # type: ignore
        body_dict = SmartDict(type='http.response.body', body=b'', more_body=False) # type: ignore
        await self.send(start_dict) # type: ignore
        await self.send(body_dict) # type: ignore

    async def reload(self, what):
        """Redirect the client with ``303 See Other`` to reload a resource.

        Functionally equivalent to :meth:`redirect`, persisting session changes
        and flushing any pending ``Set-Cookie`` headers before sending the empty
        response body.

        Args:
            what (str | bytes): Target URL or path to reload.
        """
        await self.save_session()
        response_headers = [(b'location', to_bytes(what))] # type: ignore
        if len(self.cookies_set):
            response_headers += self.cookies_set
            self.cookies_set = []
        start_dict = SmartDict(type='http.response.start', status=303, headers=response_headers) # type: ignore
        body_dict = SmartDict(type='http.response.body', body=b'', more_body=False) # type: ignore
        await self.send(start_dict) # type: ignore
        await self.send(body_dict) # type: ignore

    def add_route(self, route: Route, is_ws: bool = False, is_sse: bool = False) -> Route:
        """Attach a :class:`Route` instance to the application's routing table.

        Binds ``route.app = self`` and ``route.func.app = self`` before
        appending the route to ``self.ws_routes``, ``self.sse_routes``, or
        ``self.routes``.

        Args:
            route (Route): Configured route object to register.
            is_ws (bool): When ``True`` (or ``route.kind == "websocket"``),
                appends to ``self.ws_routes``. Defaults to ``False``.
            is_sse (bool): When ``True`` (or ``route.kind == "sse"``),
                appends to ``self.sse_routes``. Defaults to ``False``.

        Returns:
            Route: The registered ``Route`` instance.
        """
        route.app = self # type: ignore[attr-defined]
        try:
            route.func.app = self # type: ignore[attr-defined]
        except (AttributeError, TypeError):
            pass
        if is_ws or route.kind == "websocket":
            route.kind = "websocket"
            self.ws_routes.append(route)
        elif is_sse or route.kind == "sse":
            route.kind = "sse"
            self.sse_routes.append(route)
        else:
            self.routes.append(route)
        return route

    def route(self, path, methods=None, content_type="text/html; charset=utf-8", content_disposition="inline"):
        """Register a handler function for one or more HTTP methods on ``path``.

        Can be stacked multiple times on the same function to bind aliases or
        optional path parameters. Both ``async def`` and regular ``def``
        functions are supported (synchronous handlers are executed via
        ``asyncio.to_thread``).

        Args:
            path (str): URL path or template with optional typed parameters
                such as ``"/users/<id:int>"`` or ``"/greet/<name:str>"``.
            methods (list[str] | None): Allowed HTTP methods (case-insensitive,
                e.g., ``["GET", "POST"]``). Defaults to ``["GET"]``.
            content_type (str): ``Content-Type`` header returned by this route.
                Defaults to ``"text/html; charset=utf-8"``.
            content_disposition (str): ``Content-Disposition`` header (e.g.,
                ``"inline"`` or ``'attachment; filename="report.pdf"'``).
                Defaults to ``"inline"``.

        Returns:
            Callable: Decorator that registers and returns the handler function.

        Example:
            .. code-block:: python

                @app.route("/contact", methods=["GET", "POST"])
                async def contact():
                    if app.method == "post":
                        return f"Thanks, {app.form.get('name', 'guest')}!"
                    return "<form method='POST'><input name='name'></form>"
        """
        route_methods = list(methods) if methods is not None else ['GET']
        def route_adder(func):
            self.add_route(Route(methods=route_methods, path=path, func=func,
                                 content_type=content_type, content_disposition=content_disposition))
            return func
        return route_adder

    def websocket(self, path):
        """Register a WebSocket endpoint at ``path``.

        Supports both exact paths (``"/echo"``) and typed path parameters
        (``"/ws/room/<room:str>"``). The decorated coroutine receives a
        :class:`~oxi.tina.websocket.WebSocket` instance as its first argument,
        followed by any extracted path parameters. Call ``await ws.accept()``
        to complete the handshake and start the automatic ping/pong heartbeat,
        then exchange text, binary, or JSON messages with ``receive_text()``,
        ``send_text()``, ``receive_bytes()``, ``send_bytes()``,
        ``receive_json()``, and ``send_json()``.

        Args:
            path (str): WebSocket URL path or template (e.g., ``"/ws/chat"``
                or ``"/ws/room/<room:str>"``).

        Returns:
            Callable: Decorator that registers and returns the WebSocket handler.

        Example:
            .. code-block:: python

                from oxi.tina.websocket import WebSocket

                @app.websocket("/echo")
                async def echo(ws: WebSocket):
                    await ws.accept()
                    while True:
                        msg = await ws.receive_text()
                        if msg:
                            await ws.send_text(f"Echo: {msg}")
        """
        def route_adder(func):
            self.add_route(
                Route(methods=["GET"], path=path, func=func, kind="websocket", infer_params=False),
                is_ws=True,
            )
            return func
        return route_adder

    def sse(self, path):
        """Register a Server-Sent Events (SSE) streaming endpoint at ``path``.

        The decorated function must be an asynchronous generator
        (``async def`` containing ``yield``); passing a non-async-generator
        callable raises :class:`TypeError` at registration time. Supports both
        exact paths and typed path parameters (e.g., ``"/events/<channel:str>"``).
        Only ``GET`` (and automatic ``HEAD``) requests are accepted; other
        methods receive ``405 Method Not Allowed``.

        Each yielded string or ``bytes`` chunk is streamed immediately to the
        client with headers ``Content-Type: text/event-stream``,
        ``Cache-Control: no-cache``, and ``X-Accel-Buffering: no``. Yielding an
        empty chunk closes the stream cleanly, and client disconnections
        trigger ``aclose()`` on the generator.

        Args:
            path (str): SSE endpoint URL path or template (e.g., ``"/events"``).

        Returns:
            Callable: Decorator that registers and returns the async generator.

        Raises:
            TypeError: If the decorated object is not an async generator function.

        Example:
            .. code-block:: python

                import asyncio, time

                @app.sse("/clock")
                async def clock_stream():
                    while True:
                        yield f"event: tick\\ndata: {time.strftime('%X')}\\n\\n"
                        await asyncio.sleep(1)
        """
        def route_adder(asyncgen_func):
            if not inspect.isasyncgenfunction(asyncgen_func):
                raise TypeError(
                    f"@app.sse('{path}') requires an async generator function "
                    f"('async def' with 'yield'), got {asyncgen_func!r}."
                )
            self.add_route(
                Route(
                    methods=["GET"],
                    path=path,
                    func=asyncgen_func,
                    content_type="text/event-stream",
                    kind="sse",
                    infer_params=False,
                ),
                is_sse=True,
            )
            return asyncgen_func
        return route_adder
         
    def head(self, path, methods=None, content_type="text/html; charset=utf-8", content_disposition="inline"):
        """Register an explicit handler for HTTP ``HEAD`` requests on ``path``.

        Every ``@app.get`` route automatically answers ``HEAD`` requests per
        RFC 9110 (headers only, empty body). Use ``@app.head`` when you want a
        dedicated, lightweight ``HEAD`` handler that takes priority over the
        automatic ``GET`` fallback. Any response body returned by the handler
        is used to compute ``Content-Length`` and then suppressed on the wire.

        Args:
            path (str): URL path or parameter template.
            methods (list[str] | None): HTTP methods list. Defaults to
                ``["HEAD"]``. Passing custom ``methods`` to a shorthand
                decorator is deprecated; use :meth:`route` instead.
            content_type (str): Response ``Content-Type`` header.
                Defaults to ``"text/html; charset=utf-8"``.
            content_disposition (str): Response ``Content-Disposition`` header.
                Defaults to ``"inline"``.

        Returns:
            Callable: Route registration decorator.
        """
        return self.route(
            path,
            methods=methods if methods is not None else ["HEAD"],
            content_type=content_type,
            content_disposition=content_disposition,
        )

    def get(self, path, methods=None, content_type="text/html; charset=utf-8", content_disposition="inline"):
        """Register a handler for HTTP ``GET`` requests on ``path``.

        Shorthand for :meth:`route` with ``methods=["GET"]``. Query string
        parameters are available inside the handler via :attr:`form`. ``HEAD``
        requests are automatically supported unless an explicit :meth:`head`
        route is registered for the same path.

        Args:
            path (str): URL path or parameter template (e.g., ``"/users/<id:int>"``).
            methods (list[str] | None): HTTP methods list. Defaults to
                ``["GET"]``. Passing custom ``methods`` to a shorthand
                decorator is deprecated; use :meth:`route` instead.
            content_type (str): Response ``Content-Type`` header.
                Defaults to ``"text/html; charset=utf-8"``.
            content_disposition (str): Response ``Content-Disposition`` header
                (e.g., ``"attachment"`` to trigger file download).
                Defaults to ``"inline"``.

        Returns:
            Callable: Route registration decorator.
        """
        return self.route(
            path,
            methods=methods if methods is not None else ["GET"],
            content_type=content_type,
            content_disposition=content_disposition,
        )

    def post(self, path, methods=None, content_type="text/html; charset=utf-8", content_disposition="inline"):
        """Register a handler for HTTP ``POST`` requests on ``path``.

        Shorthand for :meth:`route` with ``methods=["POST"]``. Request bodies
        encoded as ``application/x-www-form-urlencoded``, ``application/json``,
        or ``multipart/form-data`` are automatically parsed into :attr:`form`
        and :attr:`forms`.

        Args:
            path (str): URL path or parameter template.
            methods (list[str] | None): HTTP methods list. Defaults to
                ``["POST"]``. Passing custom ``methods`` to a shorthand
                decorator is deprecated; use :meth:`route` instead.
            content_type (str): Response ``Content-Type`` header.
                Defaults to ``"text/html; charset=utf-8"``.
            content_disposition (str): Response ``Content-Disposition`` header.
                Defaults to ``"inline"``.

        Returns:
            Callable: Route registration decorator.
        """
        return self.route(
            path,
            methods=methods if methods is not None else ["POST"],
            content_type=content_type,
            content_disposition=content_disposition,
        )

    def put(self, path, methods=None, content_type="text/html; charset=utf-8", content_disposition="inline"):
        """Register a handler for HTTP ``PUT`` requests on ``path``.

        Shorthand for :meth:`route` with ``methods=["PUT"]``. Request bodies
        are automatically parsed into :attr:`form` and :attr:`forms`.

        Args:
            path (str): URL path or parameter template.
            methods (list[str] | None): HTTP methods list. Defaults to
                ``["PUT"]``. Passing custom ``methods`` to a shorthand
                decorator is deprecated; use :meth:`route` instead.
            content_type (str): Response ``Content-Type`` header.
                Defaults to ``"text/html; charset=utf-8"``.
            content_disposition (str): Response ``Content-Disposition`` header.
                Defaults to ``"inline"``.

        Returns:
            Callable: Route registration decorator.
        """
        return self.route(
            path,
            methods=methods if methods is not None else ["PUT"],
            content_type=content_type,
            content_disposition=content_disposition,
        )

    def patch(self, path, methods=None, content_type="text/html; charset=utf-8", content_disposition="inline"):
        """Register a handler for HTTP ``PATCH`` requests on ``path``.

        Shorthand for :meth:`route` with ``methods=["PATCH"]``. Request bodies
        are automatically parsed into :attr:`form` and :attr:`forms`.

        Args:
            path (str): URL path or parameter template.
            methods (list[str] | None): HTTP methods list. Defaults to
                ``["PATCH"]``. Passing custom ``methods`` to a shorthand
                decorator is deprecated; use :meth:`route` instead.
            content_type (str): Response ``Content-Type`` header.
                Defaults to ``"text/html; charset=utf-8"``.
            content_disposition (str): Response ``Content-Disposition`` header.
                Defaults to ``"inline"``.

        Returns:
            Callable: Route registration decorator.
        """
        return self.route(
            path,
            methods=methods if methods is not None else ["PATCH"],
            content_type=content_type,
            content_disposition=content_disposition,
        )

    def delete(self, path, methods=None, content_type="text/html; charset=utf-8", content_disposition="inline"):
        """Register a handler for HTTP ``DELETE`` requests on ``path``.

        Shorthand for :meth:`route` with ``methods=["DELETE"]``.

        Args:
            path (str): URL path or parameter template.
            methods (list[str] | None): HTTP methods list. Defaults to
                ``["DELETE"]``. Passing custom ``methods`` to a shorthand
                decorator is deprecated; use :meth:`route` instead.
            content_type (str): Response ``Content-Type`` header.
                Defaults to ``"text/html; charset=utf-8"``.
            content_disposition (str): Response ``Content-Disposition`` header.
                Defaults to ``"inline"``.

        Returns:
            Callable: Route registration decorator.
        """
        return self.route(
            path,
            methods=methods if methods is not None else ["DELETE"],
            content_type=content_type,
            content_disposition=content_disposition,
        )

    def options(self, path, methods=None, content_type="text/html; charset=utf-8", content_disposition="inline"):
        """Register an explicit handler for HTTP ``OPTIONS`` requests on ``path``.

        Overrides the automatic ``204 No Content`` + ``Allow`` response
        provided when :attr:`auto_options` is ``True`` (useful for custom CORS
        preflight handling).

        Args:
            path (str): URL path or parameter template.
            methods (list[str] | None): HTTP methods list. Defaults to
                ``["OPTIONS"]``.
            content_type (str): Response ``Content-Type`` header.
                Defaults to ``"text/html; charset=utf-8"``.
            content_disposition (str): Response ``Content-Disposition`` header.
                Defaults to ``"inline"``.

        Returns:
            Callable: Route registration decorator.
        """
        return self.route(
            path,
            methods=methods if methods is not None else ["OPTIONS"],
            content_type=content_type,
            content_disposition=content_disposition,
        )
        
    def method_routes(self, method):
        """Return all registered HTTP routes matching ``method``.

        Args:
            method (str): HTTP method name (case-insensitive, e.g., ``"get"``).

        Returns:
            list[Route]: Subset of ``self.routes`` accepting ``method``.
        """
        return [r for r in self.routes if method.upper() in r.methods]

    def verify_csrf(self, token: str | None = None) -> bool:
        """Verify the CSRF token for the current request using constant-time comparison.

        Checks ``token`` (if explicitly provided), then ``app.form.get("csrf_token")``,
        then the ``X-CSRF-Token`` / ``X-CSRFToken`` request header against
        ``app.session.get("csrf_token")``.

        Args:
            token (str | None): Optional explicit token to validate.

        Returns:
            bool: ``True`` if the token matches the active session's CSRF token.
        """
        expected = self.session.get("csrf_token")
        if not expected or not isinstance(expected, str):
            return False
        provided = token
        if provided is None and isinstance(self.form, dict):
            val = self.form.get("csrf_token")
            if isinstance(val, str):
                provided = val
        if not provided and self.scope:
            for k, v in self.scope.get("headers", []) or []:
                lk = bytes(k).lower()
                if lk in (b"x-csrf-token", b"x-csrftoken"):
                    provided = bytes(v).decode("latin-1").strip()
                    break
        if not provided or not isinstance(provided, str):
            return False
        return hmac.compare_digest(provided.encode("utf-8"), expected.encode("utf-8"))

    def csrf_protect(
        self,
        *,
        failure_msg: str = "Invalid or missing CSRF token.",
        redirect_to: str | None = None,
        status_code: int = 403,
        timeout: int = 5,
    ):
        """Decorator enforcing CSRF token verification on state-changing HTTP methods.

        Safe methods (``GET``, ``HEAD``, ``OPTIONS``) pass through automatically.
        For ``POST``, ``PUT``, ``PATCH``, and ``DELETE``, validates via
        :meth:`verify_csrf` and either responds with ``status_code`` (default
        ``403 Forbidden``) or flashes an error and redirects to ``redirect_to``.
        """
        def decorator(func):
            @wraps(func)
            async def csrf_wrapper(*args, **kw):
                if self.method not in ("get", "head", "options") and not self.verify_csrf():
                    if redirect_to:
                        await self.set_flash(level="error", msg=failure_msg, timeout=timeout)
                        await self.redirect(redirect_to)
                        return b""
                    await self.error(status_code, failure_msg)
                    return b""
                if inspect.iscoroutinefunction(func):
                    return await func(*args, **kw)
                return await asyncio.to_thread(func, *args, **kw)
            return csrf_wrapper
        return decorator

    async def _authenticate_request(self) -> Any | None:
        """Resolve the authenticated user for the current request (overridable)."""
        user = self.session.get("user")
        if not user:
            return None
        if isinstance(user, dict) and not isinstance(user, SmartDict):
            return SmartDict(user)  # type: ignore
        return user

    async def current_user(self) -> Any | None:
        """Return the authenticated user for the current request, or ``None``."""
        return await self._authenticate_request()

    async def login(self, user: Any, *, rotate: bool = True, **options: Any) -> Any:
        """Log in ``user`` by rotating the session ID and persisting ``session["user"]``.

        Rotating the session ID defends against session-fixation attacks.
        """
        _ = options
        if rotate:
            await self.rotate_session()
        await self.set_session_value("user", user)
        return user

    async def logout(self) -> None:
        """Log out the current user by deleting and expiring the active session."""
        await self.delete_session()

    def _user_has_roles(
        self,
        user: Any,
        roles: list[str] | tuple[str, ...] | set[str],
        *,
        require_all: bool = False,
    ) -> bool:
        wanted = {str(r).strip().lower() for r in roles if str(r).strip()}
        if not wanted:
            return True
        found: set[str] = set()
        if isinstance(user, dict):
            single = user.get("role") or user.get("rol")
            multi = user.get("roles")
        else:
            single = getattr(user, "role", None) or getattr(user, "rol", None)
            multi = getattr(user, "roles", None)
        for source in (single, multi):
            if isinstance(source, str) and source.strip():
                found.add(source.strip().lower())
            elif isinstance(source, (list, tuple, set)):
                for item in source:
                    if item is not None and str(item).strip():
                        found.add(str(item).strip().lower())
        return wanted.issubset(found) if require_all else bool(wanted.intersection(found))

    async def _on_unauthorized(
        self,
        *,
        redirect_to: str = "/",
        failure_msg: str = "Login required.",
        timeout: int = 3,
        api: bool | None = None,
        next_param: str | None = None,
    ) -> None:
        if api:
            body = json.dumps({"error": failure_msg or "Unauthorized", "status": 401}, ensure_ascii=False).encode("utf-8")
            await self.send({  # type: ignore
                "type": "http.response.start",
                "status": 401,
                "headers": [
                    (b"content-type", b"application/json; charset=utf-8"),
                    (b"content-length", str(len(body)).encode("utf-8")),
                ],
            })
            await self.send({"type": "http.response.body", "body": body, "more_body": False})  # type: ignore
            return
        await self.set_flash(level="warning", msg=failure_msg, timeout=timeout)
        dest = str(redirect_to)
        if next_param:
            req_path = self.path or "/"
            qs = (self.scope or {}).get("query_string") or b""
            if isinstance(qs, bytes):
                qs = qs.decode("latin-1")
            full_next = f"{req_path}?{qs}" if qs else req_path
            if full_next.startswith("/") and not full_next.startswith("//"):
                sep = "&" if "?" in dest else "?"
                dest = f"{dest}{sep}{urlencode({next_param: full_next})}"
        await self.redirect(dest)

    async def _on_forbidden(
        self,
        *,
        redirect_to: str = "/",
        failure_msg: str = "Forbidden.",
        timeout: int = 3,
        api: bool | None = None,
    ) -> None:
        if api:
            body = json.dumps({"error": failure_msg or "Forbidden", "status": 403}, ensure_ascii=False).encode("utf-8")
            await self.send({  # type: ignore
                "type": "http.response.start",
                "status": 403,
                "headers": [
                    (b"content-type", b"application/json; charset=utf-8"),
                    (b"content-length", str(len(body)).encode("utf-8")),
                ],
            })
            await self.send({"type": "http.response.body", "body": body, "more_body": False})  # type: ignore
            return
        await self.set_flash(level="error", msg=failure_msg, timeout=timeout)
        await self.redirect(str(redirect_to))

    def login_required(
        self,
        redirect_to: str = '/',
        failure_msg: str = 'Login required.',
        timeout: int = 3,
        *,
        roles: str | list[str] | tuple[str, ...] | set[str] | None = None,
        require_all: bool = False,
        check: Callable[[Any], Any] | None = None,
        forbidden_msg: str = 'Forbidden.',
        api: bool | None = None,
        next_param: str | None = None,
    ):
        """Decorator protecting a route so only authenticated (and optionally authorized) users can access it.

        Resolves the current user via :meth:`current_user` (which delegates to
        ``OxiApp.auth_backend`` when using :class:`~oxi.oxiapp.OxiApp`, or
        checks ``app.session.user`` in standalone ``TinApp``). Unauthenticated
        requests either redirect with a warning flash (interactive/session
        backends) or return ``401 Unauthorized`` JSON (API/token backends or
        ``api=True``).

        Args:
            redirect_to (str): Destination URL for unauthenticated browser
                requests. Defaults to ``"/"``.
            failure_msg (str): Warning flash message (or JSON error detail) for
                unauthenticated requests. Defaults to ``"Login required."``.
            timeout (int): Display timeout in seconds stored in the flash
                payload. Defaults to ``3``.
            roles (str | Sequence[str] | None): Optional role name or collection
                of allowed roles (checked against ``user["role"]``,
                ``user["rol"]``, or ``user["roles"]``).
            require_all (bool): When ``True``, the user must possess *all*
                specified ``roles`` instead of any single one. Defaults to ``False``.
            check (Callable | None): Optional sync or async predicate
                ``(user) -> bool`` for custom authorization rules.
            forbidden_msg (str): Message used when authenticated but failing
                ``roles`` or ``check``. Defaults to ``"Forbidden."``.
            api (bool | None): Force ``401``/``403`` JSON responses (``True``)
                or redirect+flash (``False``). ``None`` chooses automatically
                based on the active auth backend.
            next_param (str | None): Optional query parameter name (e.g.,
                ``"next"``) appended to ``redirect_to`` with the requested URL.

        Returns:
            Callable: Decorator wrapping the protected handler.
        """
        role_list = [roles] if isinstance(roles, str) else list(roles) if roles else []

        def handle_login(func):
            @wraps(func)
            async def login_wrapper(*args, **kw):
                user = await self._authenticate_request()
                if not user:
                    await self._on_unauthorized(
                        redirect_to=redirect_to,
                        failure_msg=failure_msg,
                        timeout=timeout,
                        api=api,
                        next_param=next_param,
                    )
                    return b''

                authorized = True
                if role_list and not self._user_has_roles(user, role_list, require_all=require_all):
                    authorized = False
                if authorized and check is not None:
                    res = check(user)
                    if inspect.isawaitable(res):
                        res = await res
                    authorized = bool(res)

                if not authorized:
                    await self._on_forbidden(
                        redirect_to=redirect_to,
                        failure_msg=forbidden_msg,
                        timeout=timeout,
                        api=api,
                    )
                    return b''

                if inspect.iscoroutinefunction(func):
                    return await func(*args, **kw)
                return await asyncio.to_thread(func, *args, **kw)
            return login_wrapper
        return handle_login

    def roles_required(
        self,
        *roles: str,
        redirect_to: str = '/',
        failure_msg: str = 'Login required.',
        forbidden_msg: str = 'Forbidden.',
        timeout: int = 3,
        require_all: bool = False,
        api: bool | None = None,
        next_param: str | None = None,
    ):
        """Shorthand for :meth:`login_required` requiring one or more user roles."""
        return self.login_required(
            redirect_to=redirect_to,
            failure_msg=failure_msg,
            timeout=timeout,
            roles=list(roles),
            require_all=require_all,
            forbidden_msg=forbidden_msg,
            api=api,
            next_param=next_param,
        )
    
    def get_cookies(self) -> list[tuple[bytes, bytes]]:
        """Parse and URL-decode all cookies sent in the current request.

        Returns:
            list[tuple[bytes, bytes]]: List of ``(name, value)`` byte tuples,
            or an empty list if no ``Cookie`` header is present.
        """
        if not self.scope:
            return []
        parsed = self._parse_cookie_header(self.scope)
        return [
            (to_bytes(unquote_plus(k)), to_bytes(unquote_plus(v))) # type: ignore
            for k, v in parsed.items()
        ]
    
    def get_cookie(self, key: str):
        """Retrieve a single request cookie value by name.

        Args:
            key (str): Cookie name to look up.

        Returns:
            str | None: Decoded cookie value if present, otherwise ``None``.
        """
        cookies = self.get_cookies()
        key_b = key.encode('utf-8')
        for k, v in cookies:
            if k == key_b:
                return v.decode('utf-8', errors='replace')
        return None
    
    def set_cookie(
        self,
        key: str,
        value: str,
        max_age: int | None = None,
        *,
        path: str = "/",
        httponly: bool = False,
        secure: bool = False,
        samesite: str | None = "Lax",
    ):
        """Queue a ``Set-Cookie`` header to be sent with the current response.

        Keys and values are URL-encoded using ``quote_plus``. If a cookie with
        the same ``key`` was already queued for this response, the previous
        entry is replaced so duplicate ``Set-Cookie`` headers are avoided.

        Args:
            key (str): Cookie name.
            value (str): Cookie value.
            max_age (int | None): Lifetime in seconds (``Max-Age`` attribute).
                Pass ``0`` to expire immediately; pass ``None`` for a
                browser-session cookie.
            path (str): Cookie ``Path`` scope. Defaults to ``"/"``.
            httponly (bool): Include the ``HttpOnly`` flag. Defaults to ``False``.
            secure (bool): Include the ``Secure`` flag. Defaults to ``False``.
            samesite (str | None): ``SameSite`` policy (``"Lax"``, ``"Strict"``,
                ``"None"``, or ``None`` to omit). Defaults to ``"Lax"``.
        """
        encoded_key = quote_plus(key)
        parts = [f"{encoded_key}={quote_plus(value)}"]
        if path:
            parts.append(f"Path={path}")
        if max_age is not None:
            parts.append(f"Max-Age={int(max_age)}")
            if int(max_age) <= 0:
                parts.append("Expires=Thu, 01 Jan 1970 00:00:00 GMT")
        if httponly:
            parts.append("HttpOnly")
        if secure:
            parts.append("Secure")
        if samesite:
            parts.append(f"SameSite={samesite}")

        header_key = b"set-cookie"
        header_val = "; ".join(parts).encode("utf-8")
        prefix = f"{encoded_key}=".encode("utf-8")

        ctx = current_session.get()
        if ctx is None:
            return
        cookies_set = [
            (hk, hv)
            for hk, hv in ctx.get("cookies_set", [])
            if not (hk == header_key and hv.startswith(prefix))
        ]
        cookies_set.append((header_key, header_val))
        ctx["cookies_set"] = cookies_set # type: ignore

    def del_cookie(
        self,
        key: str,
        *,
        path: str = "/",
        httponly: bool = False,
        secure: bool = False,
        samesite: str | None = "Lax",
    ):
        """Expire a cookie on the client by setting its value to empty with ``Max-Age=0``.

        Args:
            key (str): Name of the cookie to delete.
            path (str): Cookie ``Path`` matching the original cookie. Defaults to ``"/"``.
            httponly (bool): Include ``HttpOnly`` flag. Defaults to ``False``.
            secure (bool): Include ``Secure`` flag. Defaults to ``False``.
            samesite (str | None): ``SameSite`` attribute. Defaults to ``"Lax"``.
        """
        self.set_cookie(key, "", 0, path=path, httponly=httponly, secure=secure, samesite=samesite)

    def _normalize_flash_level(self, level: Any) -> str:
        """Normalize and validate a flash severity/category name.

        Accepts any CSS-safe identifier (``^[a-z][a-z0-9_-]{0,31}$``) including
        standard levels (``info``, ``success``, ``warning``, ``error``,
        ``danger``, ``debug``) and custom categories (e.g., ``audit``,
        ``billing-alert``). When :attr:`flash_levels` is set to an explicit
        allow-list, levels outside that set fall back to ``"info"``.
        """
        if not isinstance(level, str):
            return "info"
        norm = level.strip().lower()
        if not norm or not _FLASH_LEVEL_RE.match(norm):
            return "info"
        if self.flash_levels is not None:
            allowed = {str(x).strip().lower() for x in self.flash_levels}
            if norm not in allowed:
                return "info"
        return norm

    @staticmethod
    def _extract_flash_queue(session_data: dict[str, Any]) -> list[dict[str, Any]]:
        """Read queued flash items from session data, migrating any legacy single ``'flash'`` slot."""
        queue: list[dict[str, Any]] = []
        legacy = session_data.get("flash")
        if isinstance(legacy, dict) and legacy:
            queue.append(dict(legacy))
        raw_list = session_data.get("flashes")
        if isinstance(raw_list, list):
            for item in raw_list:
                if isinstance(item, dict):
                    queue.append(dict(item))
        return queue

    def _write_flash_queue(self, queue: list[dict[str, Any]]) -> None:
        """Update the in-memory session dict with ``queue`` (removing legacy ``'flash'``)."""
        if "flash" in self.session:
            del self.session["flash"]
        if queue:
            cap = max(1, int(self.max_flashes))
            self.session["flashes"] = queue[-cap:]
        elif "flashes" in self.session:
            del self.session["flashes"]

    def _notify_flash_waiters(self, session_id: str | None) -> None:
        """Wake any in-process :meth:`wait_for_flash` coroutines waiting on ``session_id``."""
        if not session_id:
            return
        with self._flash_waiters_lock:
            waiters = list(self._flash_waiters.get(session_id, ()))
        for waiter_loop, waiter_event in waiters:
            if not waiter_loop.is_closed():
                with contextlib.suppress(RuntimeError):
                    waiter_loop.call_soon_threadsafe(waiter_event.set)

    def _should_reload_flashes(self, reload: bool | None) -> bool:
        if reload is not None:
            return bool(reload)
        return bool(self._ctx().get("is_streaming", False))

    async def set_flash(
        self,
        level: str = "info",
        msg: Any = "",
        timeout: int = 5,
        time2sleep: int = 1,
        *,
        escape: bool = False,
        extra: dict[str, Any] | None = None,
    ) -> SmartDict: # type: ignore
        """Append a one-time flash notification to the current session's FIFO queue.

        Multiple calls in a single request queue messages in order (bounded by
        :attr:`max_flashes`, default ``20``) instead of overwriting earlier
        notifications. Persists immediately and wakes any active
        :meth:`wait_for_flash` SSE/WebSocket listeners for the same session.

        Args:
            level (str): Severity or custom category name (e.g., ``"info"``,
                ``"success"``, ``"warning"``, ``"error"``, ``"danger"``,
                ``"debug"``, or any CSS-safe custom identifier such as
                ``"audit"`` or ``"billing-alert"``). Invalid or disallowed
                values fall back to ``"info"``. Defaults to ``"info"``.
            msg (Any): Notification text (coerced to ``str``).
            timeout (int): Suggested client-side display duration in seconds.
                Defaults to ``5``.
            time2sleep (int): Deprecated legacy parameter (ignored; kept for
                backwards compatibility). Defaults to ``1``.
            escape (bool): When ``True``, HTML-escapes ``msg`` via
                ``html.escape(msg, quote=True)`` before storing. Defaults to
                ``False``.
            extra (dict | None): Optional extra JSON-serializable metadata keys
                merged onto the flash item (for example ``{"title": "Saved"}``).

        Returns:
            SmartDict: The queued flash entry (with ``level``, ``msg``,
            ``timeout``, and any ``extra`` keys).
        """
        _ = time2sleep  # Retained for backwards compatibility with legacy callers
        norm_level = self._normalize_flash_level(level)
        msg_text = "" if msg is None else str(msg)
        if escape:
            msg_text = html.escape(msg_text, quote=True)

        entry: dict[str, Any] = {}
        if extra:
            entry.update(extra)
        entry["level"] = norm_level
        entry["msg"] = msg_text
        entry["timeout"] = int(timeout)

        queue = self._extract_flash_queue(self.session)
        queue.append(entry)
        self._write_flash_queue(queue)
        await self.save_session()
        self._notify_flash_waiters(self.session_id)
        return SmartDict(entry) # type: ignore

    async def flash(
        self,
        msg: Any,
        level: str = "info",
        timeout: int = 5,
        *,
        escape: bool = False,
        extra: dict[str, Any] | None = None,
    ) -> SmartDict: # type: ignore
        """Message-first shorthand for :meth:`set_flash`.

        Example:
            .. code-block:: python

                await app.flash("Profile saved!", "success")
                await app.flash("Disk almost full", "warning", timeout=10)

        Args:
            msg (Any): Notification message text.
            level (str): Severity or custom category name. Defaults to ``"info"``.
            timeout (int): Suggested client-side display duration in seconds.
                Defaults to ``5``.
            escape (bool): HTML-escape ``msg`` before storing. Defaults to ``False``.
            extra (dict | None): Optional extra JSON-serializable metadata keys.

        Returns:
            SmartDict: The queued flash entry.
        """
        return await self.set_flash(
            level=level,
            msg=msg,
            timeout=timeout,
            escape=escape,
            extra=extra,
        )

    async def get_flash(
        self,
        *,
        level: str | None = None,
        reload: bool | None = None,
    ) -> SmartDict | None: # type: ignore
        """Pop and return the oldest pending flash message from the session queue.

        Returns a :class:`~oxi.tina.utils.SmartDict` (supporting both
        ``flash.level`` / ``flash.msg`` and ``flash["level"]`` access) and
        persists the updated queue once so each message is shown a single time.

        On ordinary HTTP requests, uses the session already loaded for the
        request (avoiding a redundant second store read). Inside long-lived
        SSE/WebSocket handlers (or whenever ``reload=True``), reloads from the
        session backend before popping so newer flashes written by concurrent
        requests are never overwritten.

        Args:
            level (str | None): Optional category filter; when set, pops only
                the oldest flash matching ``level`` and leaves other categories
                queued.
            reload (bool | None): Override backend reload behavior. ``None``
                (default) reloads automatically only for streaming SSE/WebSocket
                handlers.

        Returns:
            SmartDict | None: Oldest matching flash notification, or ``None`` if
            none are pending.
        """
        want_level = level.strip().lower() if isinstance(level, str) and level.strip() else None

        def _pop_from(session_data: dict[str, Any]) -> SmartDict | None: # type: ignore
            queue = self._extract_flash_queue(session_data)
            if not queue:
                return None
            for idx, item in enumerate(queue):
                if want_level is None or str(item.get("level", "")).lower() == want_level:
                    popped = queue.pop(idx)
                    self._write_flash_queue(queue)
                    return SmartDict(popped) # type: ignore
            return None

        if self.session_id and self._should_reload_flashes(reload):
            await self.reload_session()

        found = _pop_from(self.session)
        if found is not None:
            await self.save_session()
            return found

        return None

    async def get_flashes(
        self,
        *,
        level: str | None = None,
        reload: bool | None = None,
    ) -> list[SmartDict]: # type: ignore
        """Pop and return all pending flash messages in FIFO order.

        Args:
            level (str | None): Optional category filter; when provided, pops
                only flashes matching ``level`` and keeps remaining flashes in
                the queue.
            reload (bool | None): Override backend reload behavior (``None``
                auto-reloads only inside SSE/WebSocket handlers).

        Returns:
            list[SmartDict]: List of consumed flash notifications (empty list if
            none are pending).
        """
        want_level = level.strip().lower() if isinstance(level, str) and level.strip() else None

        def _pop_all(session_data: dict[str, Any]) -> list[SmartDict]: # type: ignore
            queue = self._extract_flash_queue(session_data)
            if not queue:
                return []
            if want_level is None:
                self._write_flash_queue([])
                return [SmartDict(item) for item in queue] # type: ignore
            matched: list[SmartDict] = [] # type: ignore
            remaining: list[dict[str, Any]] = []
            for item in queue:
                if str(item.get("level", "")).lower() == want_level:
                    matched.append(SmartDict(item)) # type: ignore
                else:
                    remaining.append(item)
            if matched:
                self._write_flash_queue(remaining)
            return matched

        if self.session_id and self._should_reload_flashes(reload):
            await self.reload_session()

        items = _pop_all(self.session)
        if items:
            await self.save_session()
            return items

        return []

    async def peek_flashes(
        self,
        *,
        level: str | None = None,
        reload: bool | None = None,
    ) -> list[SmartDict]: # type: ignore
        """Inspect pending flash messages without consuming them.

        Args:
            level (str | None): Optional category filter.
            reload (bool | None): Override backend reload behavior.

        Returns:
            list[SmartDict]: Pending flash notifications in FIFO order.
        """
        want_level = level.strip().lower() if isinstance(level, str) and level.strip() else None
        if self.session_id and self._should_reload_flashes(reload):
            await self.reload_session()
        queue = self._extract_flash_queue(self.session)
        if want_level is None:
            return [SmartDict(item) for item in queue] # type: ignore
        return [
            SmartDict(item) # type: ignore
            for item in queue
            if str(item.get("level", "")).lower() == want_level
        ]

    async def clear_flashes(self, *, level: str | None = None) -> int:
        """Remove pending flash messages from the session queue and persist.

        Args:
            level (str | None): Optional category filter; if ``None``, clears
                the entire queue.

        Returns:
            int: Number of flash messages removed.
        """
        removed = await self.get_flashes(level=level, reload=False)
        return len(removed)

    async def wait_for_flash(
        self,
        timeout: float | None = None,
        *,
        level: str | None = None,
        poll_interval: float = 1.0,
    ) -> SmartDict | None: # type: ignore
        """Wait for the next flash notification on the active session.

        Designed for ``@app.sse`` and ``@app.websocket`` streams. Wakes up
        immediately (0 ms latency, zero polling) when :meth:`set_flash` or
        :meth:`flash` is called in the same process, while also falling back to
        periodic :meth:`reload_session` checks every ``poll_interval`` seconds
        for multi-process stores such as Redis.

        Args:
            timeout (float | None): Maximum seconds to wait before returning
                ``None`` (``None`` waits indefinitely until a flash arrives or
                the coroutine is cancelled).
            level (str | None): Optional category filter.
            poll_interval (float): Fallback backend check interval in seconds.
                Defaults to ``1.0``.

        Returns:
            SmartDict | None: Consumed flash notification, or ``None`` if
            ``timeout`` elapsed without a matching flash.
        """
        sid = self.session_id
        if not sid:
            return await self.get_flash(level=level, reload=False)

        loop = asyncio.get_running_loop()
        event = asyncio.Event()
        waiter = (loop, event)
        with self._flash_waiters_lock:
            self._flash_waiters.setdefault(sid, set()).add(waiter)

        deadline = (time.monotonic() + timeout) if timeout is not None else None
        poll_step = max(0.05, float(poll_interval))

        try:
            while True:
                event.clear()
                item = await self.get_flash(level=level, reload=True)
                if item is not None:
                    return item

                if deadline is not None:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        return None
                    wait_sec = min(remaining, poll_step)
                else:
                    wait_sec = poll_step

                try:
                    await asyncio.wait_for(event.wait(), timeout=wait_sec)
                except asyncio.TimeoutError:
                    pass
        finally:
            with self._flash_waiters_lock:
                bucket = self._flash_waiters.get(sid)
                if bucket is not None:
                    bucket.discard(waiter)
                    if not bucket:
                        del self._flash_waiters[sid]

    async def del_session_value(self, key: str) -> None:
        """Delete ``key`` from the current session (if present) and persist immediately.

        Args:
            key (str): Session key to remove.
        """
        if key in self.session:
            del self.session[key]
            await self.save_session()

    def mount(self, app: Callable, mounted_path: str, src_path: str = "/") -> None:
        """Mount an external ASGI or WSGI application at ``mounted_path``.

        Registers a route at ``mounted_path`` that rewrites the request path to
        ``src_path`` and forwards the request to ``app``. WSGI applications
        (such as Flask or Bottle) are automatically wrapped with an ASGI
        adapter.

        Note:
            :meth:`oxi.oxiapp.OxiApp.mount` extends this method to also
            automatically mount secondary routes discovered on mounted
            ``OxiApp`` or Flask applications when ``src_path == "/"``.

        Args:
            app (Callable): Target ASGI or WSGI application callable.
            mounted_path (str): Path on this application where ``app`` will be
                exposed (e.g., ``"/admin"``).
            src_path (str): Internal path passed to ``app``. Defaults to ``"/"``.
        """
        async def mounted_func(*args):
            new_scope = self.scope.copy() # type: ignore
            new_scope['path'] = src_path
            if not '_wsgi_environ' in new_scope:
                new_scope['_wsgi_environ'] = TinaHandler.environ_from_scope(new_scope) # type: ignore
            new_scope['_wsgi_environ']['PATH_INFO'] = src_path
            new_app = app
            if TinaHandler.is_wsgi(app): # type: ignore
                new_app = await TinaHandler.wsgi2asgi(new_scope, self.receive, self.send, app) # type: ignore
            await new_app(new_scope, self.receive, self.send) # type: ignore
            return b''
        mounted_func._is_mounted = True  # type: ignore[attr-defined]
        self.route(
            mounted_path,
            methods=['GET', 'POST', 'PUT', 'PATCH', 'DELETE', 'HEAD', 'OPTIONS'],
        )(mounted_func)
    
    @property
    def session_directory(self):
        """str | None: Absolute filesystem path where ``sessions.sqlite`` is stored.

        Defaults to ``./sessions`` (or ``TinaHandler.config["sessions-dir"]``)
        and creates the directory automatically if it does not yet exist.
        """
        directory = os.path.abspath(TinaHandler.config.get('sessions-dir', 'sessions')) # type: ignore
        if not directory:
            return None
        os.makedirs(directory, exist_ok=True)
        return directory
    
    @property
    def head_routes(self):
        """list[Route]: Registered routes accepting ``HEAD`` requests."""
        return self.method_routes('head')

    @property
    def get_routes(self):
        """list[Route]: Registered routes accepting ``GET`` requests."""
        return self.method_routes('get')

    @property
    def post_routes(self):
        """list[Route]: Registered routes accepting ``POST`` requests."""
        return self.method_routes('post')

    @property
    def put_routes(self):
        """list[Route]: Registered routes accepting ``PUT`` requests."""
        return self.method_routes('put')

    @property
    def delete_routes(self):
        """list[Route]: Registered routes accepting ``DELETE`` requests."""
        return self.method_routes('delete')

    @property
    def patch_routes(self):
        """list[Route]: Registered routes accepting ``PATCH`` requests."""
        return self.method_routes('patch')

    @property
    def options_routes(self):
        """list[Route]: Registered routes accepting ``OPTIONS`` requests."""
        return self.method_routes('options')

    @property
    def functions(self):
        """list[str]: Names of all registered HTTP route handler functions."""
        return list(map(lambda r: r.func.__name__, self.routes))

    @property
    def patterns(self):
        """list[str]: Compiled regex pattern strings for all registered HTTP routes."""
        return list(map(lambda r: r.pattern_str, self.routes))

    @property
    def paths(self):
        """list[str]: Registered URL path templates for all HTTP routes."""
        return list(map(lambda r: r.path, self.routes))

    @property
    def routes_info(self):
        """list[tuple[str, str, str]]: Tuples of ``(func_name, path, pattern_str)`` for all HTTP routes."""
        return list(zip(self.functions, self.paths, self.patterns))

######################################################################################

def main():
    parser = argparse.ArgumentParser(description='Command line arguments for TinApp', prog='tinapp')
    parser.add_argument('-b', '--build_app', action="store_true", help="Creates a new skeleton app and saves it to --outputfile (defaults to 'app.py')")
    parser.add_argument('-o', '--outputfile', type=str, default='app.py', help="Name of the python file for the new scaffold app. Defaults to 'app.py'")
    parser.add_argument('-p', '--port', type=int, default=tina_port) # type: ignore
    parser.add_argument('-a', '--host', type=str, default='0.0.0.0')
    parser.add_argument('-V', '--version', action='version', version=f"{parser.prog} v {tina_version}", help=f"Shows {parser.prog} version and exits.")
    
    args = parser.parse_args()
    
    if args.build_app:
        TinApp.scaffold(args.outputfile)
        print(f"\nSkeleton app successfully built and saved to: '{args.outputfile}'")
        return
    
    try:
        import uvloop  # type: ignore[import-not-found]
        print(f"UVloop imported successfully.")
        # asyncio.set_event_loop_policy(uvloop.EventLoopPolicy())
        uvloop.install()
        print(f"Event loop policy successfully set to UVloop.\n")
    except:
        print("UVloop not found\n")



    # os.chdir(os.path.split(os.path.abspath(__file__))[0])
    os.system("clear")
    App = example_app
    try:
        # asyncio.run(run_server(App, multithread=True, num_threads=4))
        asyncio.run(run_dev_server(App, host=args.host, port=args.port)) # type: ignore
    except KeyboardInterrupt:
        print()
        print("Tina server shutting down.\nBye for now...")
        os.sys.exit(0) # type: ignore
    except Exception as exc:
        print(f"ERROR: {exc} Exiting...")
        os.sys.exit(-1) # type: ignore

######################################################################################

example_app = None

if __name__ == '__main__':
    from test_app import test_app
    example_app = test_app()
    main()

######################################################################################

