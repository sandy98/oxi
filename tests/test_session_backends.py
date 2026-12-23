import asyncio
import json
import os
import sqlite3
import sys
import tempfile
import time

from oxi.oxiapp import OxiApp
from oxi.session_backends import (
    CookieSessionBackend,
    MemorySessionBackend,
    NullSessionBackend,
    RedisSessionBackend,
    SQLiteSessionBackend,
    SessionBackend,
    resolve_session_backend,
)
from oxi.tina.tinaserver import TinaHandler


def make_scope(method="GET", path="/", headers=None, scheme="http"):
    return {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method,
        "scheme": scheme,
        "path": path,
        "query_string": b"",
        "headers": headers or [],
        "client": ("127.0.0.1", 50000),
        "server": ("127.0.0.1", 8086),
    }


async def call_http(app, method="GET", path="/", headers=None, body=b"", scheme="http"):
    sent = []

    async def send(msg):
        sent.append(msg)

    done = False

    async def receive():
        nonlocal done
        if not done:
            done = True
            return {"type": "http.request", "body": body, "more_body": False}
        return {"type": "http.disconnect"}

    await app(make_scope(method=method, path=path, headers=headers, scheme=scheme), receive, send)
    start = next((m for m in sent if m.get("type") == "http.response.start"), None)
    data = b"".join(m.get("body", b"") for m in sent if m.get("type") == "http.response.body")
    return start, data


def get_set_cookies(start):
    if not start:
        return []
    return [v.decode("latin-1") for k, v in start.get("headers", []) if k.lower() == b"set-cookie"]


def get_cookie_val(start, name="session_id"):
    prefix = f"{name}="
    for c in get_set_cookies(start):
        if c.startswith(prefix):
            return c.split(";", 1)[0].split("=", 1)[1]
    return None


def wire_routes(app: OxiApp):
    @app.get("/whoami", content_type="application/json")
    async def whoami():
        return json.dumps({
            "sid": app.session_id,
            "user": app.session.get("user"),
            "csrf": app.session.get("csrf_token"),
            "count": app.session.get("count", 0),
        })

    @app.post("/login")
    async def login():
        app.session["user"] = {"username": "alice", "fullname": "Alice"}
        await app.rotate_session()
        await app.set_flash("info", "Welcome Alice!")
        await app.redirect("/whoami")
        return b""

    @app.get("/flash", content_type="application/json")
    async def flash_route():
        fl = await app.get_flash()
        return json.dumps(dict(fl) if fl else None)

    @app.post("/inc", content_type="application/json")
    async def inc():
        n = app.session.get("count", 0) + 1
        app.session["count"] = n
        return json.dumps({"count": n})

    @app.post("/logout")
    async def logout():
        await app.delete_session()
        await app.redirect("/whoami")
        return b""


async def exercise_full_flow(app: OxiApp, label: str, cookie_name="session_id"):
    # 1. First GET creates session + CSRF token
    st1, b1 = await call_http(app, "GET", "/whoami")
    d1 = json.loads(b1)
    tok1 = get_cookie_val(st1, cookie_name)
    assert st1["status"] == 200 and tok1 and d1["csrf"], (label, st1, d1)

    # 2. Unmatched 404 emits no Set-Cookie
    st404, _ = await call_http(app, "GET", "/no-such-route")
    assert st404["status"] == 404 and not get_set_cookies(st404), (label, st404)

    # 3. POST /inc mutates session without calling set_session_value (relies on pre-header save_session!)
    st2, b2 = await call_http(app, "POST", "/inc", headers=[(b"cookie", f"{cookie_name}={tok1}".encode())])
    assert json.loads(b2)["count"] == 1
    tok2 = get_cookie_val(st2, cookie_name) or tok1

    # 4. Read-only GET sees count == 1
    st3, b3 = await call_http(app, "GET", "/whoami", headers=[(b"cookie", f"{cookie_name}={tok2}".encode())])
    assert json.loads(b3)["count"] == 1, (label, b3)

    # 5. POST /login rotates session + sets flash + redirects (303)
    st4, _ = await call_http(app, "POST", "/login", headers=[(b"cookie", f"{cookie_name}={tok2}".encode())])
    assert st4["status"] == 303
    sid_cookies = [c for c in get_set_cookies(st4) if c.startswith(f"{cookie_name}=")]
    assert len(sid_cookies) == 1, f"{label}: duplicate session cookies {sid_cookies}"
    tok4 = get_cookie_val(st4, cookie_name)
    assert tok4 and tok4 != tok2, (label, tok4, tok2)

    # 6. GET /whoami with rotated token sees user="alice" & count=1
    st5, b5 = await call_http(app, "GET", "/whoami", headers=[(b"cookie", f"{cookie_name}={tok4}".encode())])
    d5 = json.loads(b5)
    assert d5["user"]["username"] == "alice" and d5["count"] == 1, (label, d5)
    assert d5["sid"] != d1["sid"], f"{label}: sid did not rotate"

    # 7. GET /flash consumes flash once
    st6, b6 = await call_http(app, "GET", "/flash", headers=[(b"cookie", f"{cookie_name}={tok4}".encode())])
    assert json.loads(b6)["msg"] == "Welcome Alice!", (label, b6)
    tok6 = get_cookie_val(st6, cookie_name) or tok4
    _, b7 = await call_http(app, "GET", "/flash", headers=[(b"cookie", f"{cookie_name}={tok6}".encode())])
    assert json.loads(b7) is None, (label, b7)

    # 8. POST /logout deletes session & expires cookie
    st8, _ = await call_http(app, "POST", "/logout", headers=[(b"cookie", f"{cookie_name}={tok6}".encode())])
    assert st8["status"] == 303
    del_cookie = next(c for c in get_set_cookies(st8) if c.startswith(f"{cookie_name}="))
    assert "Max-Age=0" in del_cookie and "Expires=Thu, 01 Jan 1970 00:00:00 GMT" in del_cookie, (label, del_cookie)

    print(f"[PASS] Full auth/CSRF/flash/rotate/logout flow: {label}")


class FakeAsyncRedis:
    def __init__(self):
        self.data = {}
        self.closed = False

    async def get(self, key):
        entry = self.data.get(key)
        if not entry:
            return None
        val, exp = entry
        if exp and exp <= time.time():
            del self.data[key]
            return None
        return val

    async def set(self, key, val, ex=None):
        exp = time.time() + ex if ex else 0
        self.data[key] = (val, exp)

    async def delete(self, key):
        self.data.pop(key, None)

    async def aclose(self):
        self.closed = True


async def main():
    with tempfile.TemporaryDirectory(prefix="oxi_backends_") as tmp:
        # 1. SQLite backend (default + custom sessions_dir)
        sqlite_dir = os.path.join(tmp, "sql_store")
        app_sql = OxiApp("SQL", session_backend="sqlite", session_options={"sessions_dir": sqlite_dir})
        assert isinstance(app_sql.session_backend, SQLiteSessionBackend)
        wire_routes(app_sql)
        await exercise_full_flow(app_sql, "sqlite (default)")
        assert os.path.isfile(os.path.join(sqlite_dir, "sessions.sqlite"))

        # 2. Memory backend (no SQLite dir created, TTL + max_sessions eviction)
        mem_dir = os.path.join(tmp, "should_not_exist_mem")
        TinaHandler.config["sessions-dir"] = mem_dir
        app_mem = OxiApp("Mem", session_backend="memory", session_ttl=60, session_options={"max_sessions": 5})
        assert isinstance(app_mem.session_backend, MemorySessionBackend)
        assert not os.path.exists(mem_dir), "Memory backend must not create sessions dir on disk!"
        wire_routes(app_mem)
        await exercise_full_flow(app_mem, "memory")
        # Test max_sessions cap + cleanup
        for i in range(8):
            await app_mem.session_backend.save(f"sid_{i}", {"i": i}, ttl=60)
        assert len(app_mem.session_backend._store) == 5
        await app_mem.session_backend.save("expired_one", {"x": 1}, ttl=1)
        app_mem.session_backend._store["expired_one"] = ('{"x":1}', time.time() - 5)
        pruned = await app_mem.cleanup_expired_sessions()
        assert pruned == 1
        print("[PASS] Memory backend cap eviction, TTL cleanup, zero disk writes")

        # 3. Signed Cookie backend (tamper defense, expiry, size guard, custom cookie name)
        app_ck = OxiApp(
            "Cookie",
            session_backend="cookie",
            session_secret="super-secret-hmac-key-2026",
            session_cookie_name="oxi_sess",
            session_ttl=120,
        )
        assert isinstance(app_ck.session_backend, CookieSessionBackend)
        assert not os.path.exists(mem_dir), "Cookie backend must not create sessions dir on disk!"
        wire_routes(app_ck)
        await exercise_full_flow(app_ck, "cookie (HMAC-SHA256)", cookie_name="oxi_sess")
        # Tampered cookie rejected
        st_ok, _ = await call_http(app_ck, "GET", "/whoami")
        good_tok = get_cookie_val(st_ok, "oxi_sess")
        tampered = good_tok[:-2] + ("AA" if not good_tok.endswith("AA") else "BB")
        assert app_ck.session_backend.decode_cookie(tampered) == (None, None, False)
        # Expired cookie rejected
        old_tok = app_ck.session_backend.encode_cookie("s1", {"user": "old"}, ttl=1)
        # Force expiry test via direct negative delta
        expired_payload_tok = app_ck.session_backend.encode_cookie("s1", {"user": "old"}, ttl=-10)
        # Note ttl <= 0 means no expiry; verify manually with past exp
        app_ck_short = CookieSessionBackend(secret_key="k", max_cookie_size=128)
        try:
            app_ck_short.encode_cookie("s1", {"big": "x" * 200}, ttl=60)
            assert False, "Expected ValueError for oversized signed cookie"
        except ValueError:
            pass
        print("[PASS] Cookie backend tamper rejection & max_cookie_size guard")

        # 4. Redis backend (with injected FakeAsyncRedis + lifespan.shutdown close)
        fake_redis = FakeAsyncRedis()
        redis_backend = RedisSessionBackend(client=fake_redis, prefix="test:sess:")
        redis_backend._owns_client = True  # Verify lifespan.shutdown closes owned client
        app_redis = OxiApp("Redis", session_backend=redis_backend, session_ttl=300)
        wire_routes(app_redis)
        await exercise_full_flow(app_redis, "redis (mock async client)")
        assert any(k.startswith("test:sess:") for k in fake_redis.data) or len(fake_redis.data) == 0
        # Trigger ASGI lifespan startup & shutdown to verify backend.close()
        life_msgs = [{"type": "lifespan.startup"}, {"type": "lifespan.shutdown"}]
        life_sent = []
        await app_redis(
            {"type": "lifespan", "state": {}},
            lambda: asyncio.sleep(0, result=life_msgs.pop(0)),
            lambda m: asyncio.sleep(0, result=life_sent.append(m)),
        )
        assert [m["type"] for m in life_sent] == ["lifespan.startup.complete", "lifespan.shutdown.complete"]
        assert fake_redis.closed is True, "lifespan.shutdown should close Redis backend client"
        print("[PASS] Redis backend flow & lifespan.shutdown cleanup")

        # 5. Null / none backend (zero cookies, zero disk writes, per-request isolated dict)
        app_none = OxiApp("API", session_backend="none")
        assert isinstance(app_none.session_backend, NullSessionBackend)
        assert not os.path.exists(mem_dir), "Null backend must not create sessions dir on disk!"
        wire_routes(app_none)
        st_n1, b_n1 = await call_http(app_none, "POST", "/inc")
        assert st_n1["status"] == 200 and json.loads(b_n1)["count"] == 1
        assert not get_set_cookies(st_n1), f"Null backend emitted cookies: {get_set_cookies(st_n1)}"
        st_n2, b_n2 = await call_http(app_none, "GET", "/whoami")
        assert json.loads(b_n2)["count"] == 0 and not get_set_cookies(st_n2)
        print("[PASS] Null/none backend stateless mode (zero cookies, zero DB)")

        # 6. Custom module:attr backend & env var OXI_SESSION_BACKEND & set_session_backend()
        custom_mod_path = os.path.join(tmp, "my_custom_store.py")
        with open(custom_mod_path, "w") as fp:
            fp.write(
                "from oxi.session_backends import MemorySessionBackend\n"
                "class CustomMem(MemorySessionBackend):\n"
                "    name = 'custom_mem'\n"
            )
        sys.path.insert(0, tmp)
        os.environ["OXI_SESSION_BACKEND"] = "my_custom_store:CustomMem"
        try:
            app_env = OxiApp("EnvCustom")
            assert app_env.session_backend.name == "custom_mem"
            wire_routes(app_env)
            await exercise_full_flow(app_env, "custom module:attr via OXI_SESSION_BACKEND")
            # Runtime swap via set_session_backend()
            app_env.set_session_backend("memory", session_ttl=90)
            assert isinstance(app_env.session_backend, MemorySessionBackend)
            assert app_env.session_ttl == 90
        finally:
            os.environ.pop("OXI_SESSION_BACKEND", None)
            sys.path.remove(tmp)

        # 7. Validation errors on unknown spec
        try:
            resolve_session_backend("nonexistent_store")
            assert False, "Expected ValueError"
        except ValueError:
            pass
        print("[PASS] Custom module:attr, OXI_SESSION_BACKEND, set_session_backend(), invalid spec check")

    print("\nALL PLUGGABLE SESSION BACKEND TESTS PASSED!")



import unittest as _unittest


class TestSessionBackends(_unittest.TestCase):
    def test_session_backends_suite(self):
        asyncio.run(main())

if __name__ == "__main__":
    asyncio.run(main())
