import asyncio
import base64
import json
import os
import sys
import time
import types

sys.path.insert(0, os.path.abspath("."))

from oxi.auth_backends import (
    APIKeyAuthBackend,
    AuthBackend,
    BasicAuthBackend,
    CompositeAuthBackend,
    JWTAuthBackend,
    SessionAuthBackend,
    create_jwt,
    hash_password,
    needs_rehash,
    resolve_auth_backend,
    verify_jwt,
    verify_password,
)
from oxi.oxiapp import OxiApp


async def call_http(app, method="GET", path="/", body=b"", headers=None, query_string=b""):
    sent = []
    scope = {
        "type": "http",
        "method": method,
        "path": path,
        "query_string": query_string,
        "headers": headers or [],
        "scheme": "http",
        "client": ("127.0.0.1", 12345),
        "protocol": "HTTP/1.1",
    }

    async def recv():
        return {"type": "http.request", "body": body, "more_body": False}

    async def send(ev):
        sent.append(ev)

    await app(scope, recv, send)
    start = next((e for e in sent if e.get("type") == "http.response.start"), None)
    body_bytes = b"".join(e.get("body", b"") for e in sent if e.get("type") == "http.response.body")
    hdrs = {}
    if start:
        for k, v in start.get("headers", []):
            hdrs.setdefault(bytes(k).lower(), []).append(bytes(v))
    return (start["status"] if start else None), hdrs, body_bytes


def extract_cookie(hdrs, name="session_id"):
    prefix = f"{name}=".encode()
    for val in hdrs.get(b"set-cookie", []):
        if val.startswith(prefix):
            return val.split(b";", 1)[0]
    return None


class HeaderCustomAuth(AuthBackend):
    name = "header-custom"
    interactive = False

    async def authenticate(self, app):
        for k, v in (app.scope or {}).get("headers", []):
            if bytes(k).lower() == b"x-custom-user":
                return {"username": bytes(v).decode("latin-1"), "role": "editor"}
        return None


async def run_tests():
    # 1. Password hashing (scrypt & pbkdf2_sha256) + needs_rehash
    h_scrypt = hash_password("s3cr3t!")
    assert h_scrypt.startswith("scrypt$"), h_scrypt
    assert verify_password("s3cr3t!", h_scrypt) is True
    assert verify_password("wrong", h_scrypt) is False
    assert needs_rehash(h_scrypt) is False

    h_pbkdf2 = hash_password("s3cr3t!", algorithm="pbkdf2_sha256")
    assert h_pbkdf2.startswith("pbkdf2_sha256$")
    assert verify_password("s3cr3t!", h_pbkdf2) is True
    assert verify_password("nope", h_pbkdf2) is False
    assert needs_rehash(h_pbkdf2, algorithm="scrypt") is True
    assert needs_rehash("legacy_sha1_hash") is True
    assert verify_password("anything", "not-a-valid-hash") is False
    print("[PASS] 1. Password hashing (scrypt/pbkdf2_sha256), verify_password & needs_rehash")

    # 2. Zero-dep HS256 JWT helpers
    tok = create_jwt({"sub": "42", "role": "admin"}, "my-secret", expires_in=60)
    claims = verify_jwt(tok, "my-secret")
    assert claims is not None and claims["sub"] == "42" and claims["role"] == "admin"
    assert verify_jwt(tok, "wrong-secret") is None
    # Tampered payload rejected
    p0, p1, p2 = tok.split(".")
    assert verify_jwt(f"{p0}.{p1}x.{p2}", "my-secret") is None
    # Expired token rejected
    exp_tok = create_jwt({"sub": "42"}, "my-secret", expires_in=-5)
    assert verify_jwt(exp_tok, "my-secret") is None
    assert verify_jwt(exp_tok, "my-secret", leeway=10) is not None
    print("[PASS] 2. HS256 JWT create/verify/tamper/expiry/leeway")

    # 3. SessionAuthBackend: login() rotates SID, current_user(), roles_required (incl. 'rol'), next_param, logout(), CSRF
    app = OxiApp("SessionAuthTest", session_backend="memory")

    @app.get("/csrf-token")
    async def get_csrf():
        return app.session["csrf_token"]

    @app.post("/login")
    @app.csrf_protect()
    async def do_login():
        role = app.form.get("role", "viewer")
        await app.login({"username": "alice", "rol": role})
        return "logged-in"

    @app.get("/dashboard")
    @app.login_required(redirect_to="/login", failure_msg="Sign in", next_param="next")
    async def dashboard():
        u = await app.current_user()
        return f"hi:{u.username}"

    @app.get("/admin")
    @app.roles_required("admin", redirect_to="/dashboard", forbidden_msg="Admins only")
    async def admin_only():
        return "secret-admin"

    @app.get("/logout")
    async def do_logout():
        await app.logout()
        return "bye"

    # Unauthenticated redirect with next_param
    st, hdrs, _ = await call_http(app, "GET", "/dashboard", query_string=b"tab=2")
    assert st == 303
    assert hdrs[b"location"] == [b"/login?next=%2Fdashboard%3Ftab%3D2"], hdrs[b"location"]

    # Get session + CSRF token
    st, hdrs, csrf_bytes = await call_http(app, "GET", "/csrf-token")
    assert st == 200
    cookie1 = extract_cookie(hdrs)
    assert cookie1 is not None

    # POST /login without CSRF -> 403
    st, _, _ = await call_http(app, "POST", "/login", headers=[(b"cookie", cookie1)])
    assert st == 403, f"Expected 403 without CSRF, got {st}"

    # POST /login with X-CSRF-Token header -> 200 and rotated session_id!
    st, hdrs, body = await call_http(
        app,
        "POST",
        "/login",
        body=b"role=viewer",
        headers=[
            (b"cookie", cookie1),
            (b"content-type", b"application/x-www-form-urlencoded"),
            (b"x-csrf-token", csrf_bytes),
        ],
    )
    assert st == 200 and body == b"logged-in"
    cookie2 = extract_cookie(hdrs)
    assert cookie2 is not None and cookie2 != cookie1, "login() must rotate session_id!"

    # Authenticated dashboard access
    st, _, body = await call_http(app, "GET", "/dashboard", headers=[(b"cookie", cookie2)])
    assert st == 200 and body == b"hi:alice", (st, body)

    # Viewer lacks 'admin' role -> redirected to /dashboard
    st, hdrs, _ = await call_http(app, "GET", "/admin", headers=[(b"cookie", cookie2)])
    assert st == 303 and hdrs[b"location"] == [b"/dashboard"]

    # Login as admin -> /admin allowed (verifies 'rol' key support too!)
    st, hdrs, csrf2 = await call_http(app, "GET", "/csrf-token", headers=[(b"cookie", cookie2)])
    st, hdrs, _ = await call_http(
        app,
        "POST",
        "/login",
        body=b"role=admin",
        headers=[
            (b"cookie", cookie2),
            (b"content-type", b"application/x-www-form-urlencoded"),
            (b"x-csrf-token", csrf2),
        ],
    )
    cookie3 = extract_cookie(hdrs)
    st, _, body = await call_http(app, "GET", "/admin", headers=[(b"cookie", cookie3)])
    assert st == 200 and body == b"secret-admin"

    # Logout invalidates session
    st, _, _ = await call_http(app, "GET", "/logout", headers=[(b"cookie", cookie3)])
    assert st == 200
    st, _, _ = await call_http(app, "GET", "/dashboard", headers=[(b"cookie", cookie3)])
    assert st == 303
    print("[PASS] 3. SessionAuthBackend (login rotation, CSRF, next_param, roles/rol, logout)")

    # 4. JWTAuthBackend -> 401/200/403 JSON
    jwt_app = OxiApp("JWTTest", session_backend="none", auth_backend="jwt", auth_secret="jwt-secret-key")

    @jwt_app.get("/api/me")
    @jwt_app.login_required()
    async def api_me():
        u = await jwt_app.current_user()
        return json.dumps({"sub": u.sub})

    @jwt_app.get("/api/admin")
    @jwt_app.roles_required("admin")
    async def api_admin():
        return "ok"

    st, hdrs, _ = await call_http(jwt_app, "GET", "/api/me")
    assert st == 401 and b"Bearer" in hdrs[b"www-authenticate"][0]

    user_tok = jwt_app.create_token({"sub": "bob", "roles": ["user"]})
    st, _, body = await call_http(jwt_app, "GET", "/api/me", headers=[(b"authorization", f"Bearer {user_tok}".encode())])
    assert st == 200 and json.loads(body)["sub"] == "bob"

    st, _, _ = await call_http(jwt_app, "GET", "/api/admin", headers=[(b"authorization", f"Bearer {user_tok}".encode())])
    assert st == 403

    admin_tok = jwt_app.create_token({"sub": "root", "roles": ["admin"]})
    st, _, body = await call_http(jwt_app, "GET", "/api/admin", headers=[(b"authorization", f"Bearer {admin_tok}".encode())])
    assert st == 200 and body == b"ok"
    print("[PASS] 4. JWTAuthBackend (401 Bearer, 200, 403 roles)")

    # 5. BasicAuthBackend & APIKeyAuthBackend & CompositeAuthBackend & OXI_AUTH_BACKEND
    basic_app = OxiApp(
        "BasicTest",
        session_backend="none",
        auth_backend="basic",
        auth_options={"users": {"admin": hash_password("pw123")}},
    )

    @basic_app.get("/b")
    @basic_app.login_required()
    async def b_route():
        return (await basic_app.current_user()).username

    st, hdrs, _ = await call_http(basic_app, "GET", "/b")
    assert st == 401 and b"Basic" in hdrs[b"www-authenticate"][0]
    creds = base64.b64encode(b"admin:pw123").decode()
    st, _, body = await call_http(basic_app, "GET", "/b", headers=[(b"authorization", f"Basic {creds}".encode())])
    assert st == 200 and body == b"admin"

    apikey_app = OxiApp(
        "APIKeyTest",
        session_backend="none",
        auth_backend="apikey",
        auth_options={"keys": {"k-secret-999": {"username": "bot", "role": "service"}}},
    )

    @apikey_app.get("/k")
    @apikey_app.roles_required("service")
    async def k_route():
        return (await apikey_app.current_user()).username

    st, _, _ = await call_http(apikey_app, "GET", "/k")
    assert st == 401
    st, _, body = await call_http(apikey_app, "GET", "/k", headers=[(b"x-api-key", b"k-secret-999")])
    assert st == 200 and body == b"bot"

    comp_app = OxiApp(
        "CompositeTest",
        session_backend="memory",
        auth_backend=[SessionAuthBackend(), JWTAuthBackend(secret_key="comp-sec")],
    )

    @comp_app.get("/both")
    @comp_app.login_required(api=True)
    async def both_route():
        return (await comp_app.current_user())["sub"]

    ctok = create_jwt({"sub": "from-jwt"}, "comp-sec")
    st, _, body = await call_http(comp_app, "GET", "/both", headers=[(b"authorization", f"Bearer {ctok}".encode())])
    assert st == 200 and body == b"from-jwt"

    mod = types.ModuleType("_oxi_test_auth_mod")
    mod.CustomAuth = HeaderCustomAuth
    sys.modules["_oxi_test_auth_mod"] = mod
    try:
        os.environ["OXI_AUTH_BACKEND"] = "_oxi_test_auth_mod:CustomAuth"
        env_app = OxiApp("EnvAuth", session_backend="none")
        assert env_app.auth_backend.name == "header-custom"

        @env_app.get("/c")
        @env_app.roles_required("editor")
        async def c_route():
            return (await env_app.current_user())["username"]

        st, _, body = await call_http(env_app, "GET", "/c", headers=[(b"x-custom-user", b"ernesto")])
        assert st == 200 and body == b"ernesto"
    finally:
        os.environ.pop("OXI_AUTH_BACKEND", None)
        sys.modules.pop("_oxi_test_auth_mod", None)
    print("[PASS] 5. Basic, APIKey, Composite & custom OXI_AUTH_BACKEND")

    print("\nALL AUTH & SECURITY TESTS PASSED!")



import unittest as _unittest


class TestAuth(_unittest.TestCase):
    def test_auth_suite(self):
        asyncio.run(run_tests())

if __name__ == "__main__":
    asyncio.run(run_tests())
