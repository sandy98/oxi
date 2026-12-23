import asyncio
import os
import sys
import tempfile
import threading

sys.path.insert(0, os.path.abspath("."))

from oxi.tina.tinapp import TinApp, Route, TinAException
from oxi.tina.tinaserver import TinaHandler
from oxi.oxiapp import OxiApp


async def call_http(app, method="GET", path="/", body=b"", headers=None, receive_delay=0.0):
    sent = []
    req_headers = headers or []
    scope = {
        "type": "http",
        "method": method,
        "path": path,
        "query_string": b"",
        "headers": req_headers,
        "scheme": "http",
        "client": ("127.0.0.1", 12345),
        "protocol": "HTTP/1.1",
    }
    delivered = False

    async def receive():
        nonlocal delivered
        if receive_delay:
            await asyncio.sleep(receive_delay)
        if not delivered:
            delivered = True
            return {"type": "http.request", "body": body, "more_body": False}
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(event):
        sent.append(event)

    await app(scope, receive, send)
    start = next((e for e in sent if e.get("type") == "http.response.start"), None)
    body_bytes = b"".join(e.get("body", b"") for e in sent if e.get("type") == "http.response.body")
    hdrs = {}
    if start:
        for k, v in start.get("headers", []):
            hdrs.setdefault(bytes(k).lower(), []).append(bytes(v))
    return (start["status"] if start else None), hdrs, body_bytes, sent


async def call_ws(app, path="/", messages=None):
    sent = []
    queue = list(messages or [{"type": "websocket.connect"}, {"type": "websocket.disconnect", "code": 1000}])
    scope = {
        "type": "websocket",
        "path": path,
        "query_string": b"",
        "headers": [],
        "scheme": "ws",
        "client": ("127.0.0.1", 12345),
    }

    async def receive():
        if queue:
            return queue.pop(0)
        return {"type": "websocket.disconnect", "code": 1000}

    async def send(event):
        sent.append(event)

    await app(scope, receive, send)
    return sent


async def run_tests():
    with tempfile.TemporaryDirectory() as tmpdir:
        TinaHandler.config["sessions-dir"] = tmpdir
        app = TinApp()

        # 1. HEAD auto-fallback & explicit @app.head precedence & body suppression
        @app.get("/article")
        async def get_article():
            return "Hello World"

        @app.get("/custom")
        async def get_custom():
            return "GET body here"

        @app.head("/custom")
        async def head_custom():
            return "12345"

        status, hdrs, body, _ = await call_http(app, "HEAD", "/article")
        assert status == 200, f"Expected 200, got {status}"
        assert body == b"", f"HEAD must have empty body, got {body!r}"
        assert hdrs[b"content-length"] == [b"11"], hdrs
        assert hdrs[b"content-type"] == [b"text/html; charset=utf-8"], hdrs

        status, hdrs, body, _ = await call_http(app, "HEAD", "/custom")
        assert status == 200
        assert body == b""
        assert hdrs[b"content-length"] == [b"5"], f"Explicit @app.head should win, got {hdrs}"
        assert hdrs[b"content-type"] == [b"text/html; charset=utf-8"]

        # HEAD on error route still suppresses body
        @app.get("/boom")
        async def boom():
            raise TinAException(403)

        status, hdrs, body, _ = await call_http(app, "HEAD", "/boom")
        assert status == 403
        assert body == b"", f"HEAD error must suppress body, got {body!r}"

        # 2. Concurrency safety: staggered POST /users/<id:int>
        @app.post("/users/<uid:int>")
        async def update_user(uid):
            return f"uid={uid};body={app.form.get('name', '')}"

        t1 = asyncio.create_task(
            call_http(
                app,
                "POST",
                "/users/101",
                body=b"name=alice",
                headers=[(b"content-type", b"application/x-www-form-urlencoded")],
                receive_delay=0.05,
            )
        )
        t2 = asyncio.create_task(
            call_http(
                app,
                "POST",
                "/users/202",
                body=b"name=bob",
                headers=[(b"content-type", b"application/x-www-form-urlencoded")],
                receive_delay=0.01,
            )
        )
        (s1, _, b1, _), (s2, _, b2, _) = await asyncio.gather(t1, t2)
        assert s1 == 200 and b1 == b"uid=101;body=alice", f"Race! got {b1!r}"
        assert s2 == 200 and b2 == b"uid=202;body=bob", f"Race! got {b2!r}"

        # 3. SSE validation, exact matching, path params, HEAD, 405
        try:
            @app.sse("/bad-sse")
            async def not_a_gen():
                return "nope"
            raise AssertionError("Expected TypeError for non-asyncgen @app.sse")
        except TypeError:
            pass

        sse_started = []

        @app.sse("/time/sse")
        async def time_sse():
            sse_started.append("time")
            yield "data: one\n\n"
            yield ""

        @app.sse("/time/sse2")
        async def time_sse2():
            sse_started.append("time2")
            yield "data: two\n\n"
            yield ""

        @app.sse("/events/<channel:str>")
        async def channel_sse(channel):
            sse_started.append(f"chan:{channel}")
            yield f"data: {channel}\n\n"
            yield ""

        assert getattr(time_sse, "app", None) is app
        status, hdrs, body, _ = await call_http(app, "GET", "/time/sse")
        assert status == 200
        assert hdrs[b"content-type"] == [b"text/event-stream"]
        assert body == b"data: one\n\n"
        assert sse_started == ["time"], f"Leaked generator! {sse_started}"

        status, hdrs, body, _ = await call_http(app, "GET", "/events/news")
        assert status == 200 and body == b"data: news\n\n"

        # HEAD on SSE should NOT start generator
        before_len = len(sse_started)
        status, hdrs, body, _ = await call_http(app, "HEAD", "/events/news")
        assert status == 200
        assert hdrs[b"content-type"] == [b"text/event-stream"]
        assert body == b""
        assert len(sse_started) == before_len, "HEAD on SSE should not start generator!"

        # POST on SSE -> 405
        status, hdrs, body, _ = await call_http(app, "POST", "/events/news")
        assert status == 405
        assert b"GET" in hdrs[b"allow"][0] and b"HEAD" in hdrs[b"allow"][0]

        # 4. WebSocket Route + path params + unmatched close
        @app.websocket("/ws/room/<room:str>/<uid:int>")
        async def ws_room(ws, room, uid):
            await ws.accept()
            await ws.send_text(f"{room}:{uid}")
            await ws.close()

        assert getattr(ws_room, "app", None) is app
        assert isinstance(app.ws_routes[-1], Route)
        ws_events = await call_ws(app, "/ws/room/lobby/7")
        assert any(e.get("type") == "websocket.accept" for e in ws_events)
        assert any(e.get("text") == "lobby:7" for e in ws_events), ws_events

        ws_unmatched = await call_ws(app, "/ws/nope")
        assert ws_unmatched == [{"type": "websocket.close", "code": 1000}]

        # 5. 405 Method Not Allowed, auto OPTIONS, explicit @app.options
        status, hdrs, _, _ = await call_http(app, "POST", "/article")
        assert status == 405
        assert hdrs[b"allow"] == [b"GET, HEAD, OPTIONS"], hdrs

        status, hdrs, body, _ = await call_http(app, "OPTIONS", "/article")
        assert status == 204 and body == b""
        assert hdrs[b"allow"] == [b"GET, HEAD, OPTIONS"]
        assert app.allowed_methods("/article") == ["GET", "HEAD", "OPTIONS"]

        @app.options("/cors")
        async def cors_opt():
            return "custom-options"

        status, _, body, _ = await call_http(app, "OPTIONS", "/cors")
        assert status == 200 and body == b"custom-options"
        assert len(app.options_routes) == 1

        # 6. Empty return -> 204 (not 404 via next)
        @app.delete("/items/<item_id:int>")
        async def del_item(item_id):
            return None

        status, _, body, _ = await call_http(app, "DELETE", "/items/5")
        assert status == 204 and body == b""

        status, _, _, _ = await call_http(app, "GET", "/totally-missing")
        assert status == 404

        # 7. login_required with sync handler + kwargs + off-loop thread
        main_tid = threading.get_ident()
        seen_tids = []

        @app.get("/secret/<item:str>")
        @app.login_required(redirect_to="/login")
        def secret_sync(item):
            seen_tids.append(threading.get_ident())
            return f"secret:{item}"

        # Unauthenticated -> 303 redirect to /login
        status, hdrs, _, _ = await call_http(app, "GET", "/secret/box")
        assert status == 303 and hdrs[b"location"] == [b"/login"]

        # Authenticated session
        @app.post("/do-login")
        async def do_login():
            app.session["user"] = {"fullname": "Ernesto", "username": "ernesto"}
            return "ok"

        s_login, h_login, _, _ = await call_http(app, "POST", "/do-login")
        assert s_login == 200
        sid_cookie = h_login[b"set-cookie"][0].split(b";")[0]
        status, _, body, _ = await call_http(app, "GET", "/secret/box", headers=[(b"cookie", sid_cookie)])
        assert status == 200 and body == b"secret:box", f"Got {status} {body!r}"
        assert seen_tids and seen_tids[0] != main_tid, "Sync handler should run in worker thread!"

        # 8. Route edge cases: escaping, path type, str coercion, inferred params, no shared mutable default
        @app.get("/sw.js")
        async def sw_js():
            return "sw"

        status, _, _, _ = await call_http(app, "GET", "/swXjs")
        assert status == 404, "Literal dot in /sw.js must not match /swXjs"
        status, _, body, _ = await call_http(app, "GET", "/sw.js")
        assert status == 200 and body == b"sw"

        @app.get("/files/<filepath:path>")
        async def get_file(filepath):
            return f"{type(filepath).__name__}:{filepath}"

        status, _, body, _ = await call_http(app, "GET", "/files/007")
        assert status == 200 and body == b"str:007", f"path type must not coerce: {body!r}"
        status, _, body, _ = await call_http(app, "GET", "/files/a/b/c.txt")
        assert status == 200 and body == b"str:a/b/c.txt"

        @app.get("/coerce/<val:str>")
        async def coerce_val(val):
            return f"{type(val).__name__}:{val}"

        for raw, expected in [("42", b"int:42"), ("inf", b"str:inf"), ("nan", b"str:nan"), ("1_000", b"str:1_000")]:
            st, _, bd, _ = await call_http(app, "GET", f"/coerce/{raw}")
            assert st == 200 and bd == expected, f"For {raw}: expected {expected!r}, got {bd!r}"

        @app.get("/greet")
        async def greet(name: str = "world"):
            return f"hi {name}"

        st, _, bd, _ = await call_http(app, "GET", "/greet")
        assert st == 200 and bd == b"hi world", f"Default inferred param failed: {st} {bd!r}"
        st, _, bd, _ = await call_http(app, "GET", "/greet/Oxi")
        assert st == 200 and bd == b"hi Oxi", f"Inferred param failed: {st} {bd!r}"

        r_lower = Route(methods=["get"], path="/lower", func=lambda: "ok")
        assert r_lower.methods == ["GET"]

        # 9. OxiApp also inherits everything cleanly (including 405 via OxiApp.error)
        oxi_app = OxiApp(session_backend="memory")

        @oxi_app.get("/ping")
        async def ping():
            return "pong"

        st, hdrs, bd, _ = await call_http(oxi_app, "HEAD", "/ping")
        assert st == 200 and bd == b"" and hdrs[b"content-length"] == [b"4"]
        st, hdrs, bd, _ = await call_http(oxi_app, "POST", "/ping")
        assert st == 405 and b"GET" in hdrs[b"allow"][0]

        print("ALL ROUTING TESTS PASSED!")



import unittest as _unittest


class TestRouting(_unittest.TestCase):
    def test_routing_suite(self):
        asyncio.run(run_tests())

if __name__ == "__main__":
    asyncio.run(run_tests())
