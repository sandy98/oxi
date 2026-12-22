# -*- coding: utf-8 -*-
"""Pluggable authentication backends, password hashing, and HS256 JWT helpers for Oxi.

Oxi follows a *"Batteries Included, Zero Lock-In"* philosophy for auth:

* **Zero-dependency password hashing**: :func:`hash_password`,
  :func:`verify_password`, and :func:`needs_rehash` powered by Python's stdlib
  ``hashlib.scrypt`` (with ``pbkdf2_hmac`` fallback), random 16-byte salts, and
  constant-time ``hmac.compare_digest``.
* **Zero-dependency HS256 JWT**: :func:`create_jwt` and :func:`verify_jwt`
  using stdlib ``hmac`` + ``hashlib.sha256``.
* **Pluggable backends**: :class:`SessionAuthBackend` (``"session"``, default),
  :class:`JWTAuthBackend` (``"jwt"`` / ``"bearer"``),
  :class:`BasicAuthBackend` (``"basic"``),
  :class:`APIKeyAuthBackend` (``"apikey"``),
  :class:`CompositeAuthBackend` (multi-scheme), or any custom
  :class:`AuthBackend` passed as an instance or ``"module:attr"`` path.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import importlib
import inspect
import json
import logging
import os
import secrets
import time
from typing import Any, Callable, Iterable, Sequence
from urllib.parse import quote, urlencode

logger = logging.getLogger("oxi.auth")
logger.addHandler(logging.NullHandler())

try:
    from .tina.utils import SmartDict
except ImportError:
    from tina.utils import SmartDict  # type: ignore


# ---------------------------------------------------------------------------
# Password hashing (zero-dependency stdlib scrypt / pbkdf2_hmac)
# ---------------------------------------------------------------------------

_SCRYPT_N = 16384
_SCRYPT_R = 8
_SCRYPT_P = 1
_SCRYPT_DKLEN = 32
_PBKDF2_ITERATIONS = 310_000
_PBKDF2_DKLEN = 32


def _b64u_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64u_decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + padding)


def hash_password(password: str, *, algorithm: str = "scrypt") -> str:
    """Hash ``password`` with a random 16-byte salt using stdlib cryptography.

    Produces a self-describing PHC-style string:

    * ``scrypt$<n>$<r>$<p>$<salt_b64>$<hash_b64>`` (default when ``hashlib.scrypt`` is available)
    * ``pbkdf2_sha256$<iterations>$<salt_b64>$<hash_b64>``

    Args:
        password (str): Plaintext password to hash.
        algorithm (str): ``"scrypt"`` (default) or ``"pbkdf2_sha256"``.

    Returns:
        str: Salted password hash string suitable for database storage.
    """
    if not isinstance(password, str):
        raise TypeError("password must be a str")
    algo = algorithm.strip().lower()
    salt = secrets.token_bytes(16)
    pw_bytes = password.encode("utf-8")

    if algo == "scrypt" and hasattr(hashlib, "scrypt"):
        dk = hashlib.scrypt(
            pw_bytes,
            salt=salt,
            n=_SCRYPT_N,
            r=_SCRYPT_R,
            p=_SCRYPT_P,
            maxmem=64 * 1024 * 1024,
            dklen=_SCRYPT_DKLEN,
        )
        return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${_b64u_encode(salt)}${_b64u_encode(dk)}"

    if algo in ("pbkdf2", "pbkdf2_sha256", "scrypt"):
        dk = hashlib.pbkdf2_hmac(
            "sha256", pw_bytes, salt, _PBKDF2_ITERATIONS, dklen=_PBKDF2_DKLEN
        )
        return f"pbkdf2_sha256${_PBKDF2_ITERATIONS}${_b64u_encode(salt)}${_b64u_encode(dk)}"

    raise ValueError(f"Unsupported password hashing algorithm: {algorithm!r}")


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify ``password`` against a ``stored_hash`` created by :func:`hash_password`.

    Uses constant-time ``hmac.compare_digest`` and returns ``False`` (never
    raising) on malformed or unrecognized hash strings.
    """
    if not isinstance(password, str) or not isinstance(stored_hash, str) or not stored_hash:
        return False
    parts = stored_hash.split("$")
    pw_bytes = password.encode("utf-8")
    try:
        if parts[0] == "scrypt" and len(parts) == 6 and hasattr(hashlib, "scrypt"):
            n, r, p = int(parts[1]), int(parts[2]), int(parts[3])
            salt = _b64u_decode(parts[4])
            expected = _b64u_decode(parts[5])
            dk = hashlib.scrypt(
                pw_bytes,
                salt=salt,
                n=n,
                r=r,
                p=p,
                maxmem=max(64 * 1024 * 1024, 256 * n * r),
                dklen=len(expected),
            )
            return hmac.compare_digest(dk, expected)

        if parts[0] == "pbkdf2_sha256" and len(parts) == 4:
            iterations = int(parts[1])
            salt = _b64u_decode(parts[2])
            expected = _b64u_decode(parts[3])
            dk = hashlib.pbkdf2_hmac(
                "sha256", pw_bytes, salt, iterations, dklen=len(expected)
            )
            return hmac.compare_digest(dk, expected)
    except Exception:
        return False
    return False


def needs_rehash(stored_hash: str, *, algorithm: str = "scrypt") -> bool:
    """Return ``True`` if ``stored_hash`` uses an older/legacy format or weaker parameters."""
    if not isinstance(stored_hash, str) or not stored_hash:
        return True
    parts = stored_hash.split("$")
    target = algorithm.strip().lower()
    if target == "scrypt" and hasattr(hashlib, "scrypt"):
        if parts[0] != "scrypt" or len(parts) != 6:
            return True
        try:
            return (int(parts[1]), int(parts[2]), int(parts[3])) != (
                _SCRYPT_N,
                _SCRYPT_R,
                _SCRYPT_P,
            )
        except ValueError:
            return True
    if parts[0] != "pbkdf2_sha256" or len(parts) != 4:
        return True
    try:
        return int(parts[1]) < _PBKDF2_ITERATIONS
    except ValueError:
        return True


# ---------------------------------------------------------------------------
# Zero-dependency HS256 JWT helpers
# ---------------------------------------------------------------------------


def _secret_bytes(secret: str | bytes) -> bytes:
    if isinstance(secret, bytes):
        return secret
    return str(secret).encode("utf-8")


def create_jwt(
    payload: dict[str, Any],
    secret: str | bytes,
    *,
    expires_in: int | None = 3600,
    extra_headers: dict[str, Any] | None = None,
) -> str:
    """Create a compact HS256 JSON Web Token (RFC 7519) with zero external dependencies.

    Args:
        payload (dict): Claims dictionary (e.g., ``{"sub": "42", "role": "admin"}``).
        secret (str | bytes): HMAC-SHA256 signing secret.
        expires_in (int | None): Optional lifetime in seconds; sets ``exp`` and
            ``iat`` when provided and not already present in ``payload``.
        extra_headers (dict | None): Optional additional JWT header fields.

    Returns:
        str: Compact ``header.payload.signature`` token string.
    """
    header = {"alg": "HS256", "typ": "JWT"}
    if extra_headers:
        header.update(extra_headers)
    claims = dict(payload)
    now = int(time.time())
    claims.setdefault("iat", now)
    if expires_in is not None and "exp" not in claims:
        claims["exp"] = now + int(expires_in)

    h_b64 = _b64u_encode(json.dumps(header, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    p_b64 = _b64u_encode(json.dumps(claims, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    signing_input = f"{h_b64}.{p_b64}".encode("ascii")
    sig = hmac.new(_secret_bytes(secret), signing_input, hashlib.sha256).digest()
    return f"{h_b64}.{p_b64}.{_b64u_encode(sig)}"


def verify_jwt(
    token: str,
    secret: str | bytes,
    *,
    leeway: int = 0,
) -> dict[str, Any] | None:
    """Verify an HS256 JWT signature and ``exp``/``nbf`` claims.

    Returns the decoded claims dictionary on success, or ``None`` if the token
    is malformed, uses an unexpected algorithm, has an invalid signature, or is
    expired.
    """
    if not isinstance(token, str) or token.count(".") != 2:
        return None
    try:
        h_b64, p_b64, s_b64 = token.split(".")
        header = json.loads(_b64u_decode(h_b64).decode("utf-8"))
        if not isinstance(header, dict) or header.get("alg") != "HS256":
            return None
        signing_input = f"{h_b64}.{p_b64}".encode("ascii")
        expected_sig = hmac.new(_secret_bytes(secret), signing_input, hashlib.sha256).digest()
        provided_sig = _b64u_decode(s_b64)
        if not hmac.compare_digest(expected_sig, provided_sig):
            return None
        claims = json.loads(_b64u_decode(p_b64).decode("utf-8"))
        if not isinstance(claims, dict):
            return None
        now = time.time()
        exp = claims.get("exp")
        if exp is not None and now > float(exp) + float(leeway):
            return None
        nbf = claims.get("nbf")
        if nbf is not None and now < float(nbf) - float(leeway):
            return None
        return claims
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Request helpers
# ---------------------------------------------------------------------------


def _get_header(app: Any, name: str) -> str | None:
    scope = getattr(app, "scope", None) or {}
    target = name.lower().encode("latin-1")
    for k, v in scope.get("headers", []) or []:
        if bytes(k).lower() == target:
            return bytes(v).decode("latin-1")
    return None


def _is_safe_redirect(target: str) -> bool:
    return bool(target) and target.startswith("/") and not target.startswith("//")


def _build_redirect_url(app: Any, redirect_to: str, next_param: str | None) -> str:
    if not next_param:
        return redirect_to
    scope = getattr(app, "scope", None) or {}
    req_path = scope.get("path") or "/"
    qs = scope.get("query_string") or b""
    if isinstance(qs, bytes):
        qs = qs.decode("latin-1")
    full_next = f"{req_path}?{qs}" if qs else req_path
    if not _is_safe_redirect(full_next):
        return redirect_to
    sep = "&" if "?" in redirect_to else "?"
    return f"{redirect_to}{sep}{urlencode({next_param: full_next})}"


def _extract_user_roles(user: Any) -> set[str]:
    roles: set[str] = set()
    if user is None:
        return roles
    if isinstance(user, dict):
        single = user.get("role") or user.get("rol")
        multi = user.get("roles")
    else:
        single = getattr(user, "role", None) or getattr(user, "rol", None)
        multi = getattr(user, "roles", None)

    if isinstance(single, str) and single.strip():
        roles.add(single.strip().lower())
    elif isinstance(single, (list, tuple, set)):
        for item in single:
            if item is not None and str(item).strip():
                roles.add(str(item).strip().lower())

    if isinstance(multi, str) and multi.strip():
        roles.add(multi.strip().lower())
    elif isinstance(multi, (list, tuple, set)):
        for item in multi:
            if item is not None and str(item).strip():
                roles.add(str(item).strip().lower())
    return roles


async def _send_api_error(
    app: Any,
    status: int,
    detail: str,
    *,
    www_authenticate: str | None = None,
) -> None:
    rsend = getattr(app, "send", None)
    if not rsend:
        return
    body = json.dumps({"error": detail, "status": status}, ensure_ascii=False).encode("utf-8")
    headers: list[tuple[bytes, bytes]] = [
        (b"content-type", b"application/json; charset=utf-8"),
        (b"content-length", str(len(body)).encode("utf-8")),
    ]
    if www_authenticate:
        headers.append((b"www-authenticate", www_authenticate.encode("latin-1")))
    await rsend({"type": "http.response.start", "status": status, "headers": headers})
    await rsend({"type": "http.response.body", "body": body, "more_body": False})


# ---------------------------------------------------------------------------
# Pluggable AuthBackend interface & built-in implementations
# ---------------------------------------------------------------------------


class AuthBackend:
    """Base interface for pluggable ``OxiApp`` authentication backends.

    Subclasses implement :meth:`authenticate` (and optionally :meth:`login`,
    :meth:`logout`, :meth:`on_unauthorized`, and :meth:`on_forbidden`).
    """

    name: str = "custom"
    interactive: bool = False
    www_authenticate: str | None = None

    async def authenticate(self, app: Any) -> Any | None:
        """Resolve and return the authenticated user for the current request, or ``None``."""
        raise NotImplementedError

    async def login(self, app: Any, user: Any, **options: Any) -> Any:
        """Establish an authenticated session or token for ``user``."""
        raise NotImplementedError(f"AuthBackend '{self.name}' does not support login().")

    async def logout(self, app: Any) -> None:
        """Invalidate the current authenticated session, if applicable."""

    def has_roles(
        self,
        user: Any,
        roles: Iterable[str],
        *,
        require_all: bool = False,
    ) -> bool:
        """Return ``True`` if ``user`` satisfies the required ``roles``."""
        wanted = {str(r).strip().lower() for r in roles if str(r).strip()}
        if not wanted:
            return True
        user_roles = _extract_user_roles(user)
        if require_all:
            return wanted.issubset(user_roles)
        return bool(wanted.intersection(user_roles))

    async def on_unauthorized(
        self,
        app: Any,
        *,
        redirect_to: str = "/",
        failure_msg: str = "Login required.",
        timeout: int = 3,
        api: bool | None = None,
        next_param: str | None = None,
    ) -> None:
        """Handle an unauthenticated request (``401`` JSON or ``303`` redirect + flash)."""
        use_api = (not self.interactive) if api is None else bool(api)
        if use_api:
            await _send_api_error(
                app,
                401,
                failure_msg or "Unauthorized",
                www_authenticate=self.www_authenticate,
            )
            return
        await app.set_flash(level="warning", msg=failure_msg, timeout=timeout)
        dest = _build_redirect_url(app, redirect_to, next_param)
        await app.redirect(dest)

    async def on_forbidden(
        self,
        app: Any,
        *,
        redirect_to: str = "/",
        failure_msg: str = "Forbidden.",
        timeout: int = 3,
        api: bool | None = None,
    ) -> None:
        """Handle an authenticated request lacking required permissions (``403`` or redirect)."""
        use_api = (not self.interactive) if api is None else bool(api)
        if use_api:
            await _send_api_error(app, 403, failure_msg or "Forbidden")
            return
        await app.set_flash(level="error", msg=failure_msg, timeout=timeout)
        await app.redirect(redirect_to)


class SessionAuthBackend(AuthBackend):
    """Default zero-dependency session-based authentication backend.

    Stores the authenticated user in ``app.session[session_key]`` (default
    ``"user"``), rotates the session ID on :meth:`login` to defend against
    session fixation, and deletes the session on :meth:`logout`. Works with all
    pluggable ``SessionBackend`` stores (``sqlite``, ``memory``, ``cookie``,
    ``redis``, or custom).
    """

    name: str = "session"
    interactive: bool = True

    def __init__(self, *, session_key: str = "user") -> None:
        self.session_key = session_key

    async def authenticate(self, app: Any) -> Any | None:
        session = getattr(app, "session", None)
        if not session:
            return None
        user = session.get(self.session_key)
        if not user:
            return None
        if isinstance(user, dict) and not isinstance(user, SmartDict):
            return SmartDict(user)  # type: ignore
        return user

    async def login(self, app: Any, user: Any, *, rotate: bool = True, **options: Any) -> Any:
        if rotate and hasattr(app, "rotate_session"):
            await app.rotate_session()
        await app.set_session_value(self.session_key, user)
        return user

    async def logout(self, app: Any) -> None:
        if hasattr(app, "delete_session"):
            await app.delete_session()
        elif hasattr(app, "del_session_value"):
            await app.del_session_value(self.session_key)


class JWTAuthBackend(AuthBackend):
    """Zero-dependency HS256 Bearer JWT authentication backend.

    Reads ``Authorization: Bearer <token>`` (and optionally a named cookie) and
    verifies the token via :func:`verify_jwt`. Returns ``401 Unauthorized``
    with ``WWW-Authenticate: Bearer`` on invalid or missing tokens.

    Args:
        secret_key (str | bytes | None): Signing secret. Falls back to
            ``OXI_AUTH_SECRET`` or an ephemeral random key (logged as warning).
        expires_in (int): Default token TTL in seconds for :meth:`create_token`
            / :meth:`login`. Defaults to ``3600``.
        leeway (int): Clock skew tolerance in seconds. Defaults to ``0``.
        cookie_name (str | None): Optional cookie fallback to also read tokens
            from (e.g., ``"access_token"``). Defaults to ``None``.
        user_loader (Callable | None): Optional sync or async callable
            ``(claims) -> user`` to map JWT claims to a richer user object.
    """

    name: str = "jwt"
    interactive: bool = False
    www_authenticate: str = 'Bearer realm="oxi"'

    def __init__(
        self,
        *,
        secret_key: str | bytes | None = None,
        expires_in: int = 3600,
        leeway: int = 0,
        cookie_name: str | None = None,
        user_loader: Callable[[dict[str, Any]], Any] | None = None,
    ) -> None:
        if secret_key is None:
            secret_key = os.environ.get("OXI_AUTH_SECRET")
        if not secret_key:
            logger.warning(
                "JWTAuthBackend initialized without an explicit secret_key; "
                "using an ephemeral random secret (tokens will invalidate on restart)."
            )
            secret_key = secrets.token_hex(32)
        self.secret_key: bytes = _secret_bytes(secret_key)
        self.expires_in = int(expires_in)
        self.leeway = int(leeway)
        self.cookie_name = cookie_name
        self.user_loader = user_loader

    def create_token(
        self,
        payload: dict[str, Any],
        *,
        expires_in: int | None = None,
    ) -> str:
        ttl = self.expires_in if expires_in is None else expires_in
        return create_jwt(payload, self.secret_key, expires_in=ttl)

    def verify_token(self, token: str) -> dict[str, Any] | None:
        return verify_jwt(token, self.secret_key, leeway=self.leeway)

    async def authenticate(self, app: Any) -> Any | None:
        token: str | None = None
        auth_hdr = _get_header(app, "authorization")
        if auth_hdr and auth_hdr.lower().startswith("bearer "):
            token = auth_hdr[7:].strip()
        elif self.cookie_name and hasattr(app, "get_cookie"):
            token = app.get_cookie(self.cookie_name)
        if not token:
            return None
        claims = self.verify_token(token)
        if claims is None:
            return None
        if self.user_loader is not None:
            res = self.user_loader(claims)
            if inspect.isawaitable(res):
                res = await res
            return res
        return SmartDict(claims)  # type: ignore

    async def login(self, app: Any, user: Any, *, expires_in: int | None = None, **options: Any) -> str:
        payload = dict(user) if isinstance(user, dict) else {"sub": str(user)}
        token = self.create_token(payload, expires_in=expires_in)
        if self.cookie_name and hasattr(app, "set_cookie"):
            ttl = self.expires_in if expires_in is None else expires_in
            app.set_cookie(
                self.cookie_name,
                token,
                max_age=ttl,
                path="/",
                httponly=True,
                secure=app._is_secure_request(app.scope or {}) if hasattr(app, "_is_secure_request") else False,
                samesite="Lax",
            )
        return token

    async def logout(self, app: Any) -> None:
        if self.cookie_name and hasattr(app, "del_cookie"):
            app.del_cookie(self.cookie_name, path="/", httponly=True)


class BasicAuthBackend(AuthBackend):
    """Zero-dependency HTTP Basic Authentication backend (RFC 7617).

    Args:
        verify (Callable | None): Sync or async callable ``(username, password) -> user | bool | None``.
        users (dict[str, str] | None): Simple mapping of ``{username: password_or_hash}``
            (automatically detects :func:`hash_password` hashes or compares plaintext
            via ``hmac.compare_digest``).
        realm (str): HTTP ``WWW-Authenticate`` realm name. Defaults to ``"Oxi"``.
    """

    name: str = "basic"
    interactive: bool = False

    def __init__(
        self,
        *,
        verify: Callable[[str, str], Any] | None = None,
        users: dict[str, str] | None = None,
        realm: str = "Oxi",
    ) -> None:
        self.verify = verify
        self.users = dict(users or {})
        self.realm = realm
        self.www_authenticate = f'Basic realm="{realm}"'

    async def authenticate(self, app: Any) -> Any | None:
        auth_hdr = _get_header(app, "authorization")
        if not auth_hdr or not auth_hdr.lower().startswith("basic "):
            return None
        try:
            decoded = base64.b64decode(auth_hdr[6:].strip()).decode("utf-8")
            username, password = decoded.split(":", 1)
        except Exception:
            return None

        if self.verify is not None:
            res = self.verify(username, password)
            if inspect.isawaitable(res):
                res = await res
            if not res:
                return None
            if res is True:
                return SmartDict(username=username)  # type: ignore
            return SmartDict(res) if isinstance(res, dict) and not isinstance(res, SmartDict) else res  # type: ignore

        stored = self.users.get(username)
        if stored is None:
            return None
        if stored.startswith(("scrypt$", "pbkdf2_sha256$")):
            ok = verify_password(password, stored)
        else:
            ok = hmac.compare_digest(password.encode("utf-8"), stored.encode("utf-8"))
        return SmartDict(username=username) if ok else None  # type: ignore


class APIKeyAuthBackend(AuthBackend):
    """Zero-dependency API Key authentication backend.

    Args:
        keys (dict[str, Any] | Sequence[str] | None): Valid API keys (either a
            mapping ``{api_key: user_dict}`` or a collection of key strings).
        verify (Callable | None): Optional sync or async callable
            ``(api_key) -> user | bool | None``.
        header_name (str): Request header carrying the key. Defaults to
            ``"X-API-Key"``.
        query_param (str | None): Optional query parameter fallback (e.g.,
            ``"api_key"``). Defaults to ``None``.
    """

    name: str = "apikey"
    interactive: bool = False

    def __init__(
        self,
        *,
        keys: dict[str, Any] | Sequence[str] | None = None,
        verify: Callable[[str], Any] | None = None,
        header_name: str = "X-API-Key",
        query_param: str | None = None,
    ) -> None:
        self.verify = verify
        self.header_name = header_name
        self.query_param = query_param
        if isinstance(keys, dict):
            self.keys: dict[str, Any] = dict(keys)
        elif keys is not None:
            self.keys = {str(k): SmartDict(api_key=str(k)) for k in keys}  # type: ignore
        else:
            self.keys = {}

    async def authenticate(self, app: Any) -> Any | None:
        key = _get_header(app, self.header_name)
        if not key and self.query_param:
            form = getattr(app, "form", None) or {}
            val = form.get(self.query_param)
            if isinstance(val, str) and val:
                key = val
        if not key:
            return None
        if self.verify is not None:
            res = self.verify(key)
            if inspect.isawaitable(res):
                res = await res
            if not res:
                return None
            if res is True:
                return SmartDict(api_key=key)  # type: ignore
            return SmartDict(res) if isinstance(res, dict) and not isinstance(res, SmartDict) else res  # type: ignore

        for valid_key, user in self.keys.items():
            if hmac.compare_digest(key.encode("utf-8"), valid_key.encode("utf-8")):
                return SmartDict(user) if isinstance(user, dict) and not isinstance(user, SmartDict) else user  # type: ignore
        return None


class CompositeAuthBackend(AuthBackend):
    """Chain multiple :class:`AuthBackend` instances, returning the first match.

    Useful for applications serving both browser pages (``SessionAuthBackend``)
    and API clients (``JWTAuthBackend`` or ``APIKeyAuthBackend``).
    """

    name: str = "composite"

    def __init__(self, backends: Sequence[AuthBackend]) -> None:
        self.backends: list[AuthBackend] = list(backends)
        self.interactive = any(b.interactive for b in self.backends)

    async def authenticate(self, app: Any) -> Any | None:
        for backend in self.backends:
            user = await backend.authenticate(app)
            if user is not None:
                return user
        return None

    async def login(self, app: Any, user: Any, **options: Any) -> Any:
        for backend in self.backends:
            try:
                return await backend.login(app, user, **options)
            except NotImplementedError:
                continue
        raise NotImplementedError("No backend in CompositeAuthBackend supports login().")

    async def logout(self, app: Any) -> None:
        for backend in self.backends:
            await backend.logout(app)


_BUILTIN_AUTH_BACKENDS = ("session", "tina", "oxi", "jwt", "bearer", "basic", "apikey")


def resolve_auth_backend(
    spec: str | AuthBackend | Sequence[str | AuthBackend] | None,
    *,
    secret_key: str | bytes | None = None,
    options: dict[str, Any] | None = None,
) -> AuthBackend:
    """Resolve an auth backend name, sequence, ``"module:attr"`` path, or instance.

    Supported values for ``spec``:

    * ``None`` / ``"session"`` / ``"tina"`` / ``"oxi"``: :class:`SessionAuthBackend`.
    * ``"jwt"`` / ``"bearer"``: :class:`JWTAuthBackend`.
    * ``"basic"``: :class:`BasicAuthBackend`.
    * ``"apikey"``: :class:`APIKeyAuthBackend`.
    * A list/tuple of backend specs: :class:`CompositeAuthBackend`.
    * ``"module.path:Attr"``: Custom :class:`AuthBackend` subclass, instance, or factory.
    * An existing :class:`AuthBackend` instance (returned as-is).
    """
    if isinstance(spec, AuthBackend):
        return spec

    opts = dict(options or {})
    if spec is None:
        return SessionAuthBackend(**opts)

    if isinstance(spec, (list, tuple)):
        resolved = [
            resolve_auth_backend(item, secret_key=secret_key)
            for item in spec
        ]
        return CompositeAuthBackend(resolved)

    if not isinstance(spec, str) or not spec.strip():
        raise ValueError(
            f"Invalid auth backend {spec!r}. Expected an AuthBackend instance, "
            f"one of {_BUILTIN_AUTH_BACKENDS}, a sequence, or 'module:attr'."
        )

    raw = spec.strip()
    key = raw.lower()

    if key in ("session", "tina", "oxi"):
        return SessionAuthBackend(**opts)
    if key in ("jwt", "bearer"):
        if secret_key is not None and "secret_key" not in opts:
            opts["secret_key"] = secret_key
        return JWTAuthBackend(**opts)
    if key == "basic":
        return BasicAuthBackend(**opts)
    if key == "apikey":
        return APIKeyAuthBackend(**opts)

    if ":" in raw:
        mod_name, attr_name = raw.split(":", 1)
        mod = importlib.import_module(mod_name.strip())
        target = getattr(mod, attr_name.strip())
        if isinstance(target, AuthBackend):
            return target
        if callable(target):
            instance = target(**opts)
            if not isinstance(instance, AuthBackend):
                raise ValueError(
                    f"Custom auth backend '{raw}' must return an AuthBackend instance."
                )
            return instance
        raise ValueError(
            f"Custom auth backend '{raw}' must be an AuthBackend instance or callable."
        )

    raise ValueError(
        f"Unknown auth backend {spec!r}. Valid built-ins: "
        f"{', '.join(_BUILTIN_AUTH_BACKENDS)} (or 'module:attr')."
    )
