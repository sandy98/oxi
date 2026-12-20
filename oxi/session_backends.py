# -*- coding: utf-8 -*-
"""Pluggable session storage backends for :class:`~oxi.oxiapp.OxiApp`.

Following Oxi's *"Batteries Included, Zero Lock-In"* philosophy, ``OxiApp``
ships with TinA's hardened SQLite WAL session store enabled by default
(``session_backend="sqlite"``), while allowing applications to switch session
storage via ``OxiApp(..., session_backend=...)``, ``OXI_SESSION_BACKEND``, or
``"session_backend"`` in ``config.json``:

- ``sqlite`` (aliases ``tina``, ``oxi``): Persistent SQLite WAL database
  (``sessions.sqlite``) with atomic upserts and server-side TTL expiry.
- ``memory``: Thread-safe in-process dictionary with TTL expiration and a
  bounded session cap (ideal for tests, ephemeral dev servers, or demos).
- ``cookie``: Zero-dependency HMAC-SHA256 signed client-side cookie store
  (stateless across workers; configure ``session_secret`` / ``OXI_SESSION_SECRET``).
- ``redis``: Distributed Redis store backed by ``redis.asyncio`` with native
  ``EX`` TTL expiration (optional dependency: ``pip install redis``).
- ``none`` (alias ``null``): Stateless mode — disables session persistence and
  outgoing session cookies while keeping an isolated per-request ``app.session``
  dictionary.
- ``module:attr`` or custom :class:`SessionBackend` instance: Plug in any
  user-supplied backend (PostgreSQL, Memcached, DynamoDB, encrypted cookies, etc.).
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import importlib
import inspect
import json
import logging
import os
import secrets
import sqlite3
import sys
import threading
import time
from typing import Any, Callable

logger = logging.getLogger("oxi.app")
logger.addHandler(logging.NullHandler())

BUILTIN_SESSION_BACKENDS = ("sqlite", "tina", "oxi", "memory", "cookie", "redis", "none", "null")

_SESSION_CLEANUP_INTERVAL = 300.0  # Lazy SQLite prune cadence (seconds)


class SessionBackend:
    """Abstract base interface for pluggable ``OxiApp`` session backends.

    Custom server-side backends only need to implement three coroutines:
    :meth:`load`, :meth:`save`, and :meth:`delete` (plus optional
    :meth:`cleanup` and :meth:`close`).

    Attributes:
        name (str): Canonical short identifier for this backend.
        client_side (bool): ``True`` when the session payload itself is stored
            inside the browser cookie (e.g., :class:`CookieSessionBackend`).
        enabled (bool): ``False`` for :class:`NullSessionBackend` (disables
            persistence and outgoing session cookies).
    """

    name: str = "custom"
    client_side: bool = False
    enabled: bool = True

    def initialize(self) -> None:
        """Optional synchronous initialization hook run during ``OxiApp.__init__``."""

    async def load(self, session_id: str) -> tuple[dict[str, Any] | None, bool]:
        """Load session data for ``session_id``.

        Args:
            session_id (str): Validated incoming session identifier.

        Returns:
            tuple[dict | None, bool]: ``(data, True)`` if an active
            (non-expired) session exists; ``(None, False)`` otherwise.
        """
        raise NotImplementedError

    async def save(self, session_id: str, data: dict[str, Any], ttl: int) -> None:
        """Persist ``data`` under ``session_id`` with a lifetime of ``ttl`` seconds.

        Args:
            session_id (str): Session identifier.
            data (dict): JSON-serializable session dictionary.
            ttl (int): Expiration lifetime in seconds (``<= 0`` disables expiry).
        """
        raise NotImplementedError

    async def delete(self, session_id: str) -> None:
        """Remove the session record identified by ``session_id`` if present."""
        raise NotImplementedError

    async def cleanup(self) -> int:
        """Purge expired session records and return the number removed.

        Backends with native TTL expiry (such as Redis or signed cookies) may
        leave this as a no-op returning ``0``.
        """
        return 0

    async def close(self) -> None:
        """Optional async teardown hook invoked during ``lifespan.shutdown``."""


class SQLiteSessionBackend(SessionBackend):
    """Persistent SQLite WAL session store (default backend).

    Uses ``PRAGMA journal_mode=WAL``, ``busy_timeout=5000``, atomic
    ``INSERT ... ON CONFLICT(sid) DO UPDATE`` upserts, an indexed
    ``expires_at`` column (auto-migrating legacy 2-column TinA databases),
    loop-independent thread synchronization, and lazy periodic expiry pruning.

    Args:
        sessions_dir (str | None): Explicit directory for ``sessions.sqlite``.
            When ``None``, resolves dynamically via ``dir_resolver`` (which
            defaults to ``TinaHandler.config["sessions-dir"]`` or ``./sessions``).
        dir_resolver (Callable[[], str | None] | None): Optional callable
            returning the sessions directory path.
        cleanup_interval (float): Minimum seconds between automatic lazy prunes.
            Defaults to ``300.0``.
    """

    name = "sqlite"

    def __init__(
        self,
        sessions_dir: str | None = None,
        *,
        dir_resolver: Callable[[], str | None] | None = None,
        cleanup_interval: float = _SESSION_CLEANUP_INTERVAL,
    ):
        self._sessions_dir = sessions_dir
        self._dir_resolver = dir_resolver
        self._cleanup_interval = float(cleanup_interval)
        self._lock = threading.Lock()
        self._last_cleanup = 0.0

    def _resolve_dir(self) -> str:
        if self._sessions_dir:
            directory = os.path.abspath(self._sessions_dir)
            os.makedirs(directory, exist_ok=True)
            return directory
        if self._dir_resolver is not None:
            resolved = self._dir_resolver()
            if resolved:
                return resolved
        directory = os.path.abspath("sessions")
        os.makedirs(directory, exist_ok=True)
        return directory

    def db_path(self) -> str:
        """Return the absolute path to the ``sessions.sqlite`` file."""
        return os.path.join(self._resolve_dir(), "sessions.sqlite")

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path(), timeout=5.0)
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA busy_timeout=5000;")
        return conn

    def initialize(self) -> None:
        """Create/migrate ``sessions.sqlite`` in WAL mode with TTL index."""
        conn = None
        try:
            with self._lock:
                conn = self._connect()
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
            logger.warning("Couldn't initialize session database '%s': %s", self.db_path(), exc)
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception as exc:
                    logger.debug("Couldn't close session connection: %s", exc)

    async def load(self, session_id: str) -> tuple[dict[str, Any] | None, bool]:
        def _query():
            conn = None
            try:
                with self._lock:
                    conn = self._connect()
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
                    return json.loads(raw_json), True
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

    async def save(self, session_id: str, data: dict[str, Any], ttl: int) -> None:
        dumped = json.dumps(data, sort_keys=True, ensure_ascii=False)
        expires_at = time.time() + ttl if ttl > 0 else 0.0

        def _upsert():
            conn = None
            try:
                with self._lock:
                    now = time.time()
                    conn = self._connect()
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
                    if now - self._last_cleanup >= self._cleanup_interval:
                        conn.execute(
                            "DELETE FROM sessions WHERE expires_at > 0 AND expires_at <= ?;",
                            (now,),
                        )
                        self._last_cleanup = now
                    conn.commit()
            except Exception as exc:
                logger.warning("%s: Couldn't save session: %s", exc.__class__.__name__, exc)
            finally:
                if conn is not None:
                    try:
                        conn.close()
                    except Exception as exc:
                        logger.debug("Couldn't close session connection: %s", exc)

        await asyncio.to_thread(_upsert)

    async def delete(self, session_id: str) -> None:
        def _delete():
            conn = None
            try:
                with self._lock:
                    conn = self._connect()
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

    async def cleanup(self) -> int:
        def _cleanup() -> int:
            conn = None
            try:
                with self._lock:
                    now = time.time()
                    conn = self._connect()
                    cur = conn.execute(
                        "DELETE FROM sessions WHERE expires_at > 0 AND expires_at <= ?;",
                        (now,),
                    )
                    conn.commit()
                    self._last_cleanup = now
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


class MemorySessionBackend(SessionBackend):
    """Thread-safe in-memory session store with TTL expiry and bounded capacity.

    Sessions are serialized as JSON internally to guarantee deep-copy isolation
    between concurrent requests and identical type constraints to persistent
    stores.

    Args:
        max_sessions (int): Maximum number of concurrent sessions retained in
            RAM before expired/oldest entries are evicted. Defaults to ``10000``.
    """

    name = "memory"

    def __init__(self, max_sessions: int = 10_000):
        self.max_sessions = max(1, int(max_sessions))
        self._lock = threading.Lock()
        self._store: dict[str, tuple[str, float]] = {}

    async def load(self, session_id: str) -> tuple[dict[str, Any] | None, bool]:
        with self._lock:
            entry = self._store.get(session_id)
            if entry is None:
                return None, False
            raw_json, expires_at = entry
            if expires_at > 0 and expires_at <= time.time():
                del self._store[session_id]
                return None, False
            return json.loads(raw_json), True

    async def save(self, session_id: str, data: dict[str, Any], ttl: int) -> None:
        raw_json = json.dumps(data, sort_keys=True, ensure_ascii=False)
        now = time.time()
        expires_at = now + ttl if ttl > 0 else 0.0
        with self._lock:
            if session_id not in self._store and len(self._store) >= self.max_sessions:
                expired_keys = [
                    sid for sid, (_, exp) in self._store.items() if exp > 0 and exp <= now
                ]
                for sid in expired_keys:
                    del self._store[sid]
                while len(self._store) >= self.max_sessions:
                    oldest = next(iter(self._store))
                    del self._store[oldest]
            # Re-insert to keep insertion order reflecting recency
            if session_id in self._store:
                del self._store[session_id]
            self._store[session_id] = (raw_json, expires_at)

    async def delete(self, session_id: str) -> None:
        with self._lock:
            self._store.pop(session_id, None)

    async def cleanup(self) -> int:
        now = time.time()
        with self._lock:
            expired = [sid for sid, (_, exp) in self._store.items() if exp > 0 and exp <= now]
            for sid in expired:
                del self._store[sid]
            return len(expired)


class CookieSessionBackend(SessionBackend):
    """Zero-dependency HMAC-SHA256 signed client-side cookie session store.

    Serializes the session payload directly inside the browser cookie as
    ``<base64url(json)>.<base64url(hmac_sha256)>``. Because no server-side
    storage is required, signed cookies scale effortlessly across multiple
    worker processes or stateless containers.

    Note:
        Signed cookies are **tamper-proof** (integrity-checked via HMAC-SHA256)
        but **not encrypted** — do not store sensitive secrets in ``app.session``
        when using this backend.

    Args:
        secret_key (str | bytes | None): HMAC signing secret. If omitted,
            checked against ``OXI_SESSION_SECRET``; if still unset, a random
            ephemeral 256-bit key is generated and a warning is logged.
        max_cookie_size (int): Maximum allowed encoded token byte length
            (browsers typically enforce ~4096 bytes). Defaults to ``4096``.
    """

    name = "cookie"
    client_side = True

    def __init__(
        self,
        secret_key: str | bytes | None = None,
        *,
        max_cookie_size: int = 4096,
    ):
        raw_secret = secret_key if secret_key is not None else os.environ.get("OXI_SESSION_SECRET")
        if not raw_secret:
            self._secret = secrets.token_bytes(32)
            self._ephemeral_secret = True
            logger.warning(
                "CookieSessionBackend initialized without a persistent secret_key; "
                "generated an ephemeral key (sessions will reset on restart). "
                "Set session_secret=... or OXI_SESSION_SECRET for persistence."
            )
        elif isinstance(raw_secret, bytes):
            self._secret = raw_secret
            self._ephemeral_secret = False
        else:
            self._secret = str(raw_secret).encode("utf-8")
            self._ephemeral_secret = False
        self.max_cookie_size = int(max_cookie_size)

    def _sign(self, payload_b64: bytes) -> bytes:
        digest = hmac.new(self._secret, payload_b64, hashlib.sha256).digest()
        return base64.urlsafe_b64encode(digest).rstrip(b"=")

    def encode_cookie(self, session_id: str, data: dict[str, Any], ttl: int) -> str:
        """Serialize and HMAC-SHA256 sign ``data`` into a cookie token string."""
        exp = int(time.time() + ttl) if ttl > 0 else 0
        envelope = {"sid": session_id, "exp": exp, "d": dict(data)}
        raw = json.dumps(envelope, separators=(",", ":"), sort_keys=True, ensure_ascii=False).encode("utf-8")
        payload_b64 = base64.urlsafe_b64encode(raw).rstrip(b"=")
        sig_b64 = self._sign(payload_b64)
        token = (payload_b64 + b"." + sig_b64).decode("ascii")
        if len(token) > self.max_cookie_size:
            raise ValueError(
                f"Signed session cookie size ({len(token)} bytes) exceeds "
                f"max_cookie_size ({self.max_cookie_size} bytes)."
            )
        return token

    def decode_cookie(self, token: str) -> tuple[str | None, dict[str, Any] | None, bool]:
        """Verify and decode a signed cookie token.

        Returns:
            tuple[str | None, dict | None, bool]: ``(sid, data, True)`` if the
            signature is valid and not expired; ``(None, None, False)`` otherwise.
        """
        if not token or "." not in token:
            return None, None, False
        try:
            payload_str, sig_str = token.rsplit(".", 1)
            payload_b64 = payload_str.encode("ascii")
            sig_b64 = sig_str.encode("ascii")
        except UnicodeEncodeError:
            return None, None, False

        expected_sig = self._sign(payload_b64)
        if not hmac.compare_digest(sig_b64, expected_sig):
            return None, None, False

        try:
            padded = payload_b64 + b"=" * (-len(payload_b64) % 4)
            envelope = json.loads(base64.urlsafe_b64decode(padded).decode("utf-8"))
        except Exception:
            return None, None, False

        if not isinstance(envelope, dict):
            return None, None, False
        exp = envelope.get("exp", 0)
        if exp and exp > 0 and exp <= time.time():
            return None, None, False
        sid = envelope.get("sid")
        data = envelope.get("d")
        if not isinstance(sid, str) or not sid or not isinstance(data, dict):
            return None, None, False
        return sid, data, True

    async def load(self, session_id: str) -> tuple[dict[str, Any] | None, bool]:
        _, data, ok = self.decode_cookie(session_id)
        return data, ok

    async def save(self, session_id: str, data: dict[str, Any], ttl: int) -> None:
        # Actual cookie emission is handled by OxiApp.save_session() before headers flush.
        return None

    async def delete(self, session_id: str) -> None:
        return None


class RedisSessionBackend(SessionBackend):
    """Distributed Redis session store backed by ``redis.asyncio``.

    Requires the optional ``redis`` package (``pip install redis``). Stores
    each session as UTF-8 JSON under ``<prefix><session_id>`` using Redis's
    native ``EX`` TTL expiration.

    Args:
        url (str): Redis connection URI. Defaults to
            ``OXI_REDIS_URL`` or ``"redis://localhost:6379/0"``.
        prefix (str): Key namespace prefix. Defaults to ``"oxi:session:"``.
        client (Any | None): Optional pre-configured async Redis client
            (for connection pool sharing or unit-test injection).
    """

    name = "redis"

    def __init__(
        self,
        url: str | None = None,
        *,
        prefix: str = "oxi:session:",
        client: Any | None = None,
    ):
        self.url = url or os.environ.get("OXI_REDIS_URL") or "redis://localhost:6379/0"
        self.prefix = prefix
        self._client = client
        self._owns_client = client is None
        if self._client is None:
            # Verify redis.asyncio is installed upfront (fail fast like ws_backends)
            try:
                import redis.asyncio  # noqa: F401
            except ImportError as exc:
                raise RuntimeError(
                    "Session backend 'redis' requires the 'redis' package (>= 4.2). "
                    "Install it with 'pip install redis' or use another session backend."
                ) from exc

    def _get_client(self):
        if self._client is None:
            import redis.asyncio as aioredis
            self._client = aioredis.from_url(self.url, decode_responses=True)
            self._owns_client = True
        return self._client

    def _key(self, session_id: str) -> str:
        return f"{self.prefix}{session_id}"

    async def load(self, session_id: str) -> tuple[dict[str, Any] | None, bool]:
        client = self._get_client()
        raw = await client.get(self._key(session_id))
        if raw is None:
            return None, False
        if isinstance(raw, (bytes, bytearray)):
            raw = raw.decode("utf-8")
        try:
            return json.loads(raw), True
        except Exception as exc:
            logger.warning("Corrupted Redis session %s: %s", session_id, exc)
            return None, False

    async def save(self, session_id: str, data: dict[str, Any], ttl: int) -> None:
        client = self._get_client()
        dumped = json.dumps(data, sort_keys=True, ensure_ascii=False)
        if ttl > 0:
            await client.set(self._key(session_id), dumped, ex=int(ttl))
        else:
            await client.set(self._key(session_id), dumped)

    async def delete(self, session_id: str) -> None:
        client = self._get_client()
        await client.delete(self._key(session_id))

    async def close(self) -> None:
        if self._client is not None and self._owns_client:
            close_fn = getattr(self._client, "aclose", None) or getattr(self._client, "close", None)
            if close_fn is not None:
                res = close_fn()
                if inspect.isawaitable(res):
                    await res
            self._client = None


class NullSessionBackend(SessionBackend):
    """Stateless no-op session backend (``session_backend="none"``).

    Disables session persistence, skips creating ``sessions/sessions.sqlite``,
    and omits outgoing ``session_id`` cookies while still providing a fresh
    per-request ``app.session`` dictionary for every request.
    """

    name = "none"
    enabled = False

    async def load(self, session_id: str) -> tuple[dict[str, Any] | None, bool]:
        return None, False

    async def save(self, session_id: str, data: dict[str, Any], ttl: int) -> None:
        return None

    async def delete(self, session_id: str) -> None:
        return None


def _validate_backend_instance(obj: Any, spec: Any) -> SessionBackend:
    for method_name in ("load", "save", "delete"):
        method = getattr(obj, method_name, None)
        if method is None or not callable(method):
            raise ValueError(
                f"Custom session backend '{spec}' must implement async methods "
                "'load(session_id)', 'save(session_id, data, ttl)', and 'delete(session_id)'."
            )
    if not hasattr(obj, "name"):
        obj.name = getattr(obj.__class__, "__name__", "custom")
    if not hasattr(obj, "client_side"):
        obj.client_side = False
    if not hasattr(obj, "enabled"):
        obj.enabled = True
    if not hasattr(obj, "initialize"):
        obj.initialize = lambda: None
    if not hasattr(obj, "cleanup"):
        async def _noop_cleanup() -> int:
            return 0
        obj.cleanup = _noop_cleanup
    if not hasattr(obj, "close"):
        async def _noop_close() -> None:
            return None
        obj.close = _noop_close
    return obj


def resolve_session_backend(
    spec: str | SessionBackend | None,
    *,
    dir_resolver: Callable[[], str | None] | None = None,
    secret_key: str | bytes | None = None,
    options: dict[str, Any] | None = None,
) -> SessionBackend:
    """Validate and instantiate an ``OxiApp`` session backend.

    Args:
        spec (str | SessionBackend | None): Backend name (``"sqlite"``,
            ``"tina"``, ``"oxi"``, ``"memory"``, ``"cookie"``, ``"redis"``,
            ``"none"``, ``"null"``), a custom ``"module:attr"`` import path,
            or an already-instantiated :class:`SessionBackend`. ``None`` or
            empty string resolves to ``"sqlite"``.
        dir_resolver (Callable | None): Directory resolver forwarded to
            :class:`SQLiteSessionBackend`.
        secret_key (str | bytes | None): Signing secret forwarded to
            :class:`CookieSessionBackend`.
        options (dict | None): Extra backend-specific keyword arguments
            (e.g., ``{"url": "redis://..."}``, ``{"max_sessions": 5000}``,
            ``{"sessions_dir": "/var/lib/app/sessions"}``).

    Returns:
        SessionBackend: Configured session backend instance.

    Raises:
        ValueError: If ``spec`` is unknown or does not conform to the backend interface.
        RuntimeError: If an optional third-party dependency (such as ``redis``) is missing.
    """
    opts = dict(options or {})

    if spec is not None and not isinstance(spec, str):
        return _validate_backend_instance(spec, spec)

    raw = (spec or "sqlite").strip()
    if not raw:
        raw = "sqlite"
    low = raw.lower()

    if low in ("sqlite", "tina", "oxi"):
        if "dir_resolver" not in opts and dir_resolver is not None:
            opts["dir_resolver"] = dir_resolver
        return SQLiteSessionBackend(**opts)

    if low == "memory":
        return MemorySessionBackend(**opts)

    if low == "cookie":
        if "secret_key" not in opts and secret_key is not None:
            opts["secret_key"] = secret_key
        return CookieSessionBackend(**opts)

    if low == "redis":
        return RedisSessionBackend(**opts)

    if low in ("none", "null"):
        return NullSessionBackend()

    if ":" in raw:
        mod_name, attr_name = raw.split(":", 1)
        mod_name = mod_name.strip()
        attr_name = attr_name.strip()
        if not mod_name or not attr_name:
            raise ValueError(
                f"Invalid custom session backend '{raw}'. Expected 'module:attr'."
            )
        cwd = os.getcwd()
        if cwd not in sys.path:
            sys.path.insert(0, cwd)
        try:
            mod = importlib.import_module(mod_name)
        except ImportError as exc:
            raise RuntimeError(
                f"Could not import custom session backend module '{mod_name}': {exc}"
            ) from exc
        target = getattr(mod, attr_name, None)
        if target is None:
            raise ValueError(
                f"Custom session backend '{raw}' not found in module '{mod_name}'."
            )
        instance = target(**opts) if callable(target) else target
        return _validate_backend_instance(instance, raw)

    raise ValueError(
        f"Unknown session backend '{raw}'. Valid options: "
        "sqlite (default), memory, cookie, redis, none, a SessionBackend instance, "
        "or 'module:attr'."
    )
