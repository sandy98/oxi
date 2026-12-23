import asyncio
import json
import os
import sqlite3
import tempfile
import time

from oxi.oxiapp import OxiApp
from oxi.session_backends import MemorySessionBackend
from oxi.tina.utils import SmartDict


def make_scope(method="GET", path="/", headers=None):
    return {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "query_string": b"",
        "headers": headers or [],
        "client": ("127.0.0.1", 50000),
        "server": ("127.0.0.1", 8086),
    }


async def call_http(app, method="GET", path="/", headers=None, body=b""):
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

    await app(make_scope(method=method, path=path, headers=headers), receive, send)
    start = next((m for m in sent if m.get("type") == "http.response.start"), None)
    data = b"".join(m.get("body", b"") for m in sent if m.get("type") == "http.response.body")
    return start, data


def get_cookie_val(start, name="session_id"):
    prefix = f"{name}="
    for k, v in (start or {}).get("headers", []):
        if k.lower() == b"set-cookie":
            s = v.decode("latin-1")
            if s.startswith(prefix):
                return s.split(";", 1)[0].split("=", 1)[1]
    return None


class CountingMemoryBackend(MemorySessionBackend):
    def __init__(self):
        super().__init__()
        self.load_calls = 0

    async def load(self, session_id: str):
        self.load_calls += 1
        return await super().load(session_id)


async def test_flashes():
    with tempfile.TemporaryDirectory(prefix="oxi_flash_test_") as tmp:
        # 1. Custom & standard levels, XSS rejection, strict allow-list
        app = OxiApp("FlashTest", session_backend="sqlite", session_options={"sessions_dir": tmp})

        @app.get("/init", content_type="application/json")
        async def init():
            return json.dumps({"sid": app.session_id})

        @app.post("/queue-many")
        async def queue_many():
            await app.set_flash("success", "Saved!", 4)
            await app.flash("Audit entry", "audit-log", timeout=7, extra={"code": 201})
            await app.set_flash('info" onclick="alert(1)', "<script>x</script>", 3, escape=True)
            await app.set_flash("WARNING", "Careful!", 5)
            await app.redirect("/done")
            return b""

        @app.get("/pop-one", content_type="application/json")
        async def pop_one():
            fl = await app.get_flash()
            if fl is None:
                return json.dumps(None)
            # Explicitly verify SmartDict attribute access after SQLite JSON reload!
            assert isinstance(fl, SmartDict), f"Expected SmartDict, got {type(fl)}"
            return json.dumps({"level": fl.level, "msg": fl.msg, "timeout": fl.timeout, "code": fl.get("code")})

        @app.get("/pop-level/<lvl:str>", content_type="application/json")
        async def pop_level(lvl: str):
            items = await app.get_flashes(level=lvl)
            assert all(isinstance(i, SmartDict) for i in items)
            return json.dumps([dict(i) for i in items])

        @app.get("/peek", content_type="application/json")
        async def peek():
            items = await app.peek_flashes()
            return json.dumps([dict(i) for i in items])

        @app.post("/clear", content_type="application/json")
        async def clear():
            n = await app.clear_flashes()
            return json.dumps({"cleared": n})

        st0, b0 = await call_http(app, "GET", "/init")
        sid = json.loads(b0)["sid"]
        hdr = [(b"cookie", f"session_id={sid}".encode())]

        st_q, _ = await call_http(app, "POST", "/queue-many", headers=hdr)
        assert st_q["status"] == 303

        # Peek non-destructively sees all 4 in FIFO order
        _, b_peek = await call_http(app, "GET", "/peek", headers=hdr)
        peeked = json.loads(b_peek)
        assert [p["level"] for p in peeked] == ["success", "audit-log", "info", "warning"], peeked
        assert peeked[1]["code"] == 201
        assert peeked[2]["msg"] == "&lt;script&gt;x&lt;/script&gt;"

        # Filtered get_flashes(level="audit-log") pops only audit-log, leaving 3
        _, b_aud = await call_http(app, "GET", "/pop-level/audit-log", headers=hdr)
        aud = json.loads(b_aud)
        assert len(aud) == 1 and aud[0]["msg"] == "Audit entry"

        # Pop sequentially with get_flash() -> SmartDict attribute access works!
        got = []
        for _ in range(4):
            _, bp = await call_http(app, "GET", "/pop-one", headers=hdr)
            got.append(json.loads(bp))
        assert [g["level"] for g in got[:3]] == ["success", "info", "warning"], got
        assert got[3] is None
        print("[PASS] 1. FIFO queue, custom CSS-safe levels, XSS fallback, escape, extra, SmartDict, level filtering")

        # 2. Strict flash_levels allow-list & max_flashes cap
        app.flash_levels = {"info", "error"}
        app.max_flashes = 3

        @app.post("/strict-cap")
        async def strict_cap():
            for i in range(5):
                lvl = "custom_blocked" if i % 2 == 0 else "error"
                await app.flash(f"m{i}", lvl)
            return "ok"

        await call_http(app, "POST", "/strict-cap", headers=hdr)
        _, b_p2 = await call_http(app, "GET", "/peek", headers=hdr)
        p2 = json.loads(b_p2)
        assert len(p2) == 3 and [x["msg"] for x in p2] == ["m2", "m3", "m4"], p2
        assert [x["level"] for x in p2] == ["info", "error", "info"], p2
        _, b_cl = await call_http(app, "POST", "/clear", headers=hdr)
        assert json.loads(b_cl)["cleared"] == 3
        app.flash_levels = None
        app.max_flashes = 20
        print("[PASS] 2. Strict flash_levels allow-list, max_flashes cap, clear_flashes()")

        # 3. Legacy single-dict 'flash' migration from existing SQLite DB row
        legacy_sid = "e" * 64
        db_path = os.path.join(tmp, "sessions.sqlite")
        conn = sqlite3.connect(db_path)
        conn.execute(
            "INSERT INTO sessions (sid, session, expires_at) VALUES (?, ?, ?);",
            (
                legacy_sid,
                json.dumps({"user": None, "csrf_token": "tok", "flash": {"level": "warning", "msg": "Old slot", "timeout": 9}}),
                time.time() + 3600,
            ),
        )
        conn.commit()
        conn.close()
        _, b_leg = await call_http(app, "GET", "/pop-one", headers=[(b"cookie", f"session_id={legacy_sid}".encode())])
        leg = json.loads(b_leg)
        assert leg["level"] == "warning" and leg["msg"] == "Old slot" and leg["timeout"] == 9, leg
        # Verify legacy 'flash' key was removed from SQLite
        conn = sqlite3.connect(db_path)
        raw_after = conn.execute("SELECT session FROM sessions WHERE sid = ?;", (legacy_sid,)).fetchone()[0]
        conn.close()
        assert "flash" not in json.loads(raw_after) and "flashes" not in json.loads(raw_after)
        print("[PASS] 3. Legacy single-slot 'flash' auto-migration & cleanup")

        # 4. Smart reload optimization: ordinary HTTP poll does NOT hit backend twice
        counting = CountingMemoryBackend()
        app_cnt = OxiApp("Count", session_backend=counting)

        @app.get("/noop")
        async def noop():
            return "ok"

        @app_cnt.get("/poll", content_type="application/json")
        async def poll():
            fl = await app_cnt.get_flash()
            return json.dumps(dict(fl) if fl else None)

        st_c0, _ = await call_http(app_cnt, "GET", "/poll")
        sid_c = get_cookie_val(st_c0)
        counting.load_calls = 0
        await call_http(app_cnt, "GET", "/poll", headers=[(b"cookie", f"session_id={sid_c}".encode())])
        assert counting.load_calls == 1, f"Expected 1 backend load on HTTP poll, got {counting.load_calls}"
        print("[PASS] 4. HTTP get_flash() skips redundant second backend load (1 load instead of 2)")

        # 5. Zero-polling SSE push via wait_for_flash()
        @app_cnt.post("/push")
        async def push():
            await app_cnt.flash("Instant SSE!", "success", timeout=4)
            return "pushed"

        sse_ready = asyncio.Event()
        received_events = []

        @app_cnt.sse("/flash/sse")
        async def flash_sse():
            sse_ready.set()
            item = await app_cnt.wait_for_flash(timeout=5.0, poll_interval=5.0)
            if item is not None:
                yield f"event: flash\ndata: {item.level}:{item.msg}\n\n"
            yield ""

        async def run_sse():
            st_s, body_s = await call_http(
                app_cnt, "GET", "/flash/sse", headers=[(b"cookie", f"session_id={sid_c}".encode())]
            )
            received_events.append(body_s.decode("utf-8"))

        async def trigger_push():
            await sse_ready.wait()
            await asyncio.sleep(0.05)
            t0 = time.perf_counter()
            await call_http(app_cnt, "POST", "/push", headers=[(b"cookie", f"session_id={sid_c}".encode())])
            return t0

        sse_task = asyncio.create_task(run_sse())
        t_push = await trigger_push()
        await sse_task
        latency = time.perf_counter() - t_push
        assert "data: success:Instant SSE!" in received_events[0], received_events
        assert latency < 0.5, f"wait_for_flash() should wake instantly (<0.5s), took {latency:.3f}s"
        assert len(app_cnt._flash_waiters) == 0, f"Waiter leaked: {app_cnt._flash_waiters}"
        print(f"[PASS] 5. SSE wait_for_flash() instant push wake-up in {latency*1000:.1f}ms (0 leaked waiters)")

        # 5b. Classic @app.sse polling with get_flash() (reload=None auto-reloads when streaming!)
        sse2_ready = asyncio.Event()
        sse2_out = []

        @app_cnt.sse("/flash/classic-sse")
        async def classic_sse():
            sse2_ready.set()
            for _ in range(30):
                fl = await app_cnt.get_flash()
                if fl is not None:
                    yield f"data: {fl.level}:{fl.msg}\n\n"
                    break
                await asyncio.sleep(0.02)
            yield ""

        async def run_sse2():
            _, body_s2 = await call_http(
                app_cnt, "GET", "/flash/classic-sse", headers=[(b"cookie", f"session_id={sid_c}".encode())]
            )
            sse2_out.append(body_s2.decode("utf-8"))

        sse2_task = asyncio.create_task(run_sse2())
        await sse2_ready.wait()
        await asyncio.sleep(0.03)
        await call_http(app_cnt, "POST", "/push", headers=[(b"cookie", f"session_id={sid_c}".encode())])
        await sse2_task
        assert "data: success:Instant SSE!" in sse2_out[0], sse2_out
        print("[PASS] 5b. Classic @app.sse get_flash() auto-reloads when streaming (cadrapp SSE compat)")

        # 6. Multi-flash across redirect under CookieSessionBackend (signed cookies)
        app_ck = OxiApp("CookieFlash", session_backend="cookie", session_secret="flash-cookie-secret")

        @app_ck.post("/multi")
        async def ck_multi():
            await app_ck.flash("First", "info")
            await app_ck.flash("Second", "success")
            await app_ck.redirect("/read")
            return b""

        @app_ck.get("/read", content_type="application/json")
        async def ck_read():
            fl = await app_ck.get_flash()
            return json.dumps(dict(fl) if fl else None)

        st_m, _ = await call_http(app_ck, "POST", "/multi")
        tok_m = get_cookie_val(st_m)
        assert st_m["status"] == 303 and tok_m
        st_r1, b_r1 = await call_http(app_ck, "GET", "/read", headers=[(b"cookie", f"session_id={tok_m}".encode())])
        assert json.loads(b_r1)["msg"] == "First"
        tok_r1 = get_cookie_val(st_r1)
        st_r2, b_r2 = await call_http(app_ck, "GET", "/read", headers=[(b"cookie", f"session_id={tok_r1}".encode())])
        assert json.loads(b_r2)["msg"] == "Second"
        tok_r2 = get_cookie_val(st_r2)
        _, b_r3 = await call_http(app_ck, "GET", "/read", headers=[(b"cookie", f"session_id={tok_r2}".encode())])
        assert json.loads(b_r3) is None
        print("[PASS] 6. Multi-flash FIFO queue across redirect under CookieSessionBackend")

    print("\nALL FLASH QUEUE & SSE PUSH TESTS PASSED!")



import unittest as _unittest


class TestFlashes(_unittest.TestCase):
    def test_flashes_suite(self):
        asyncio.run(test_flashes())

if __name__ == "__main__":
    asyncio.run(test_flashes())
