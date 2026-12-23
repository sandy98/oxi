import asyncio
import json
import os
import re
import sqlite3
import tempfile
import time

from oxi.tina.context import current_session
from oxi.tina.tinapp import TinApp
from oxi.tina.tinaserver import TinaHandler


def make_scope(method="GET", path="/", headers=None, scheme="http", req_type="http"):
    return {
        "type": req_type,
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method,
        "scheme": scheme,
        "path": path,
        "raw_path": path.encode("utf-8"),
        "query_string": b"",
        "headers": headers or [],
        "client": ("127.0.0.1", 50000),
        "server": ("127.0.0.1", 8086),
    }


async def call_http(app, method="GET", path="/", headers=None, body=b"", scheme="http"):
    sent = []

    async def send(msg):
        sent.append(msg)

    body_sent = False

    async def receive():
        nonlocal body_sent
        if not body_sent:
            body_sent = True
            return {"type": "http.request", "body": body, "more_body": False}
        return {"type": "http.disconnect"}

    scope = make_scope(method=method, path=path, headers=headers, scheme=scheme)
    await app(scope, receive, send)
    start = next((m for m in sent if m.get("type") == "http.response.start"), None)
    chunks = [m.get("body", b"") for m in sent if m.get("type") == "http.response.body"]
    return start, b"".join(chunks), sent


def extract_set_cookies(start):
    if not start:
        return []
    return [
        v.decode("latin-1")
        for k, v in start.get("headers", [])
        if k.lower() == b"set-cookie"
    ]


def extract_session_cookie_val(start):
    for c in extract_set_cookies(start):
        if c.startswith("session_id="):
            return c.split(";", 1)[0].split("=", 1)[1]
    return None


def db_rows(db_path):
    conn = sqlite3.connect(db_path)
    try:
        return conn.execute("SELECT sid, session, expires_at FROM sessions").fetchall()
    finally:
        conn.close()


async def test_suite_1(tmp_dir):
    TinaHandler.config["sessions-dir"] = tmp_dir
    db_path = os.path.join(tmp_dir, "sessions.sqlite")

    # 1. Legacy 2-column DB auto-migration test
    conn = sqlite3.connect(db_path)
    conn.execute("CREATE TABLE sessions (sid TEXT NOT NULL PRIMARY KEY, session TEXT NOT NULL);")
    legacy_sid = "a" * 32
    conn.execute(
        "INSERT INTO sessions (sid, session) VALUES (?, ?);",
        (legacy_sid, json.dumps({"user": {"username": "legacy"}, "note": "migrated"})),
    )
    # Row with missing csrf_token to verify no TypeError on regeneration
    no_csrf_sid = "b" * 32
    conn.execute(
        "INSERT INTO sessions (sid, session) VALUES (?, ?);",
        (no_csrf_sid, json.dumps({"user": None})),
    )
    conn.commit()
    conn.close()

    app = TinApp()

    # Check WAL mode & schema migration
    conn = sqlite3.connect(db_path)
    mode = conn.execute("PRAGMA journal_mode;").fetchone()[0].lower()
    cols = {r[1] for r in conn.execute("PRAGMA table_info(sessions);").fetchall()}
    conn.close()
    assert mode == "wal", f"Expected WAL mode, got {mode}"
    assert {"sid", "session", "expires_at"}.issubset(cols), f"Missing migrated columns: {cols}"
    print("[PASS] 1. Legacy DB migration & WAL mode")

    @app.get("/inspect", content_type="application/json")
    async def inspect_route():
        return json.dumps({
            "sid": app.session_id,
            "user": app.session.get("user"),
            "csrf": app.session.get("csrf_token"),
            "jwt": app.get_cookie("jwt"),
            "note": app.session.get("note"),
        })

    @app.post("/verify-csrf", content_type="application/json")
    async def verify_csrf():
        return json.dumps({
            "ok": app.form.get("csrf_token") == app.session.get("csrf_token"),
            "sid": app.session_id,
        })

    @app.get("/cookies-test")
    async def cookies_test():
        app.set_cookie("pref", "first", max_age=60)
        app.set_cookie("pref", "second", max_age=120, httponly=True, samesite="Strict")
        app.del_cookie("old_cookie")
        return "ok"

    @app.post("/login")
    async def login():
        app.session["user"] = {"username": "alice", "fullname": "Alice"}
        new_sid = await app.rotate_session()
        await app.redirect("/inspect")
        return b""

    @app.post("/logout")
    async def logout():
        await app.delete_session()
        await app.redirect("/inspect")
        return b""

    @app.post("/set-flash")
    async def set_flash_route():
        await app.set_flash("warning", "Watch out!", timeout=3)
        return "flashed"

    @app.get("/get-flash", content_type="application/json")
    async def get_flash_route():
        fl = await app.get_flash()
        return json.dumps(dict(fl) if fl else None)

    @app.get("/sse-flash-consumer", content_type="application/json")
    async def sse_flash_consumer():
        # Simulate a long-lived handler: snapshot loaded BEFORE flash was written
        sid = app.session_id
        # External request writes flash directly into SQLite while this request is open
        other_data = await app.get_session_data(sid)
        other_data["flash"] = {"level": "info", "msg": "From HTTP", "timeout": 5}
        await app.store_session_data(sid, other_data)
        first = await app.get_flash(reload=True)
        second = await app.get_flash(reload=True)
        # Verify SQLite no longer has 'flash'
        reloaded = await app.get_session_data(sid)
        return json.dumps({
            "first": dict(first) if first else None,
            "second": dict(second) if second else None,
            "db_has_flash": "flash" in reloaded,
        })

    # 2. Legacy 32-hex session loads cleanly + cookies with '=' and multiple Cookie headers
    start, body, _ = await call_http(
        app,
        "GET",
        "/inspect",
        headers=[
            (b"cookie", f"jwt=eyJ==abc=def; session_id={legacy_sid}".encode()),
            (b"cookie", b"extra=1=2=3"),
        ],
    )
    data = json.loads(body)
    assert data["sid"] == legacy_sid, data
    assert data["user"] == {"username": "legacy"}, data
    assert data["jwt"] == "eyJ==abc=def", data
    assert data["note"] == "migrated", data
    assert data["csrf"], "Legacy row missing csrf_token should have regenerated csrf_token"
    print("[PASS] 2. Legacy 32-hex load, '=' in cookies, multiple Cookie headers, missing csrf_token fix")

    # 3. Missing csrf_token in DB row does not raise TypeError
    start, body, _ = await call_http(
        app,
        "GET",
        "/inspect",
        headers=[(b"cookie", f"session_id={no_csrf_sid}".encode())],
    )
    data = json.loads(body)
    assert data["sid"] == no_csrf_sid and len(data["csrf"]) >= 16, data
    print("[PASS] 3. Missing csrf_token regenerated without 3-arg set_session_value bug")

    # 4. Session fixation defense (unknown client-supplied session_id is rejected)
    attacker_sid = "deadbeef" * 8
    start, body, _ = await call_http(
        app,
        "GET",
        "/inspect",
        headers=[(b"cookie", f"session_id={attacker_sid}".encode())],
    )
    data = json.loads(body)
    assert data["sid"] != attacker_sid, "Attacker session_id must NOT be adopted!"
    assert re.fullmatch(r"[0-9a-f]{64}", data["sid"]), f"Expected 64-hex token, got {data['sid']}"
    set_cookies = extract_set_cookies(start)
    sid_cookie = next(c for c in set_cookies if c.startswith("session_id="))
    assert "Path=/" in sid_cookie
    assert "HttpOnly" in sid_cookie
    assert "SameSite=Lax" in sid_cookie
    assert "Max-Age=3600" in sid_cookie
    assert "Secure" not in sid_cookie
    print("[PASS] 4. Session fixation defense & cookie security flags (HTTP)")

    # 5. HTTPS / X-Forwarded-Proto sets Secure flag
    start_https, _, _ = await call_http(app, "GET", "/inspect", scheme="https")
    sid_https = next(c for c in extract_set_cookies(start_https) if c.startswith("session_id="))
    assert "Secure" in sid_https, sid_https
    start_xfp, _, _ = await call_http(
        app, "GET", "/inspect", headers=[(b"x-forwarded-proto", b"https, http")]
    )
    sid_xfp = next(c for c in extract_set_cookies(start_xfp) if c.startswith("session_id="))
    assert "Secure" in sid_xfp, sid_xfp
    print("[PASS] 5. Secure cookie flag on HTTPS and X-Forwarded-Proto")

    # 6. First-GET CSRF flow works end-to-end
    start_g, body_g, _ = await call_http(app, "GET", "/inspect")
    g_data = json.loads(body_g)
    fresh_sid = g_data["sid"]
    csrf_tok = g_data["csrf"]
    assert extract_session_cookie_val(start_g) == fresh_sid
    start_p, body_p, _ = await call_http(
        app,
        "POST",
        "/verify-csrf",
        headers=[
            (b"cookie", f"session_id={fresh_sid}".encode()),
            (b"content-type", b"application/x-www-form-urlencoded"),
        ],
        body=f"csrf_token={csrf_tok}".encode(),
    )
    p_data = json.loads(body_p)
    assert p_data["ok"] is True and p_data["sid"] == fresh_sid, p_data
    print("[PASS] 6. First-GET -> POST CSRF token persistence flow")

    # 7. Unmatched 404 & OPTIONS do NOT insert empty rows into SQLite
    rows_before = len(db_rows(db_path))
    start_404, _, _ = await call_http(app, "GET", "/does-not-exist-anywhere")
    assert start_404["status"] == 404
    start_opt, _, _ = await call_http(app, "OPTIONS", "/inspect")
    assert start_opt["status"] == 204
    rows_after = len(db_rows(db_path))
    assert rows_after == rows_before, f"Unmatched requests wrote rows: {rows_before} -> {rows_after}"
    print("[PASS] 7. Unmatched 404 & OPTIONS skip SQLite writes")

    # 8. Cookie deduplication & del_cookie Max-Age=0 + Expires
    start_c, _, _ = await call_http(app, "GET", "/cookies-test")
    cookies_c = extract_set_cookies(start_c)
    pref_cookies = [c for c in cookies_c if c.startswith("pref=")]
    assert len(pref_cookies) == 1, f"Duplicate pref cookies: {pref_cookies}"
    assert "pref=second" in pref_cookies[0] and "HttpOnly" in pref_cookies[0] and "SameSite=Strict" in pref_cookies[0]
    old_c = next(c for c in cookies_c if c.startswith("old_cookie="))
    assert "Max-Age=0" in old_c and "Expires=Thu, 01 Jan 1970 00:00:00 GMT" in old_c, old_c
    print("[PASS] 8. Cookie deduplication & del_cookie expiration headers")

    # 9. rotate_session() deletes old row, keeps data under new ID, single Set-Cookie
    start_rot, _, _ = await call_http(
        app,
        "POST",
        "/login",
        headers=[(b"cookie", f"session_id={fresh_sid}".encode())],
    )
    assert start_rot["status"] == 303
    sid_headers = [c for c in extract_set_cookies(start_rot) if c.startswith("session_id=")]
    assert len(sid_headers) == 1, f"Expected single session_id cookie after rotate: {sid_headers}"
    rotated_sid = extract_session_cookie_val(start_rot)
    assert rotated_sid and rotated_sid != fresh_sid and len(rotated_sid) == 64
    all_sids = {r[0] for r in db_rows(db_path)}
    assert fresh_sid not in all_sids, "Old session row should be deleted on rotate"
    assert rotated_sid in all_sids, "New session row should exist after rotate"
    _, body_after_rot, _ = await call_http(
        app, "GET", "/inspect", headers=[(b"cookie", f"session_id={rotated_sid}".encode())]
    )
    assert json.loads(body_after_rot)["user"]["username"] == "alice"
    print("[PASS] 9. rotate_session() atomicity & single Set-Cookie")

    # 10. delete_session() removes DB row, expires cookie, doesn't re-insert
    start_del, _, _ = await call_http(
        app,
        "POST",
        "/logout",
        headers=[(b"cookie", f"session_id={rotated_sid}".encode())],
    )
    assert start_del["status"] == 303
    del_sid_cookie = next(c for c in extract_set_cookies(start_del) if c.startswith("session_id="))
    assert "Max-Age=0" in del_sid_cookie, del_sid_cookie
    all_sids = {r[0] for r in db_rows(db_path)}
    assert rotated_sid not in all_sids, "Deleted session must not be re-inserted on request exit"
    print("[PASS] 10. delete_session() cleanup & cookie expiry")

    # 11. Flash lifecycle + SSE/WS reload & clean SQLite deletion
    _, b_f0, _ = await call_http(app, "GET", "/inspect")
    flash_sid = json.loads(b_f0)["sid"]
    await call_http(app, "POST", "/set-flash", headers=[(b"cookie", f"session_id={flash_sid}".encode())])
    _, b_f1, _ = await call_http(app, "GET", "/get-flash", headers=[(b"cookie", f"session_id={flash_sid}".encode())])
    _, b_f2, _ = await call_http(app, "GET", "/get-flash", headers=[(b"cookie", f"session_id={flash_sid}".encode())])
    assert json.loads(b_f1) == {"level": "warning", "msg": "Watch out!", "timeout": 3}
    assert json.loads(b_f2) is None
    _, b_sse, _ = await call_http(
        app, "GET", "/sse-flash-consumer", headers=[(b"cookie", f"session_id={flash_sid}".encode())]
    )
    sse_res = json.loads(b_sse)
    assert sse_res["first"] == {"level": "info", "msg": "From HTTP", "timeout": 5}, sse_res
    assert sse_res["second"] is None, sse_res
    assert sse_res["db_has_flash"] is False, sse_res
    print("[PASS] 11. Flash single-consumption & long-lived reload_session deletion")

    # 12. TTL expiration & cleanup_expired_sessions()
    expired_sid = "c" * 64
    live_sid = "d" * 64
    conn = sqlite3.connect(db_path)
    conn.execute(
        "INSERT INTO sessions (sid, session, expires_at) VALUES (?, ?, ?);",
        (expired_sid, json.dumps({"user": "ghost", "csrf_token": "x"}), time.time() - 10),
    )
    conn.execute(
        "INSERT INTO sessions (sid, session, expires_at) VALUES (?, ?, ?);",
        (live_sid, json.dumps({"user": "alive", "csrf_token": "y"}), time.time() + 3600),
    )
    conn.commit()
    conn.close()
    # Accessing expired_sid rejects it & deletes the row
    _, b_exp, _ = await call_http(
        app, "GET", "/inspect", headers=[(b"cookie", f"session_id={expired_sid}".encode())]
    )
    assert json.loads(b_exp)["sid"] != expired_sid
    assert expired_sid not in {r[0] for r in db_rows(db_path)}
    # Insert 3 more expired rows and prune explicitly
    conn = sqlite3.connect(db_path)
    for i in range(3):
        conn.execute(
            "INSERT INTO sessions (sid, session, expires_at) VALUES (?, ?, ?);",
            (f"{i}" * 64, json.dumps({"csrf_token": "z"}), time.time() - 5),
        )
    conn.commit()
    conn.close()
    removed = await app.cleanup_expired_sessions()
    assert removed == 3, f"Expected 3 expired rows pruned, got {removed}"
    assert live_sid in {r[0] for r in db_rows(db_path)}
    print("[PASS] 12. TTL expiration on load & cleanup_expired_sessions()")

    # 13. Lost-update prevention: concurrent writer vs overlapping read-only GET
    _, b_lu, _ = await call_http(app, "GET", "/inspect")
    lu_sid = json.loads(b_lu)["sid"]
    writer_saved = asyncio.Event()
    reader_started = asyncio.Event()

    @app.post("/slow-write")
    async def slow_write():
        await reader_started.wait()
        await app.set_session_value("user", {"username": "winner"})
        writer_saved.set()
        return "wrote"

    @app.get("/overlapping-read")
    async def overlapping_read():
        # Loaded stale snapshot before slow_write mutated SQLite
        reader_started.set()
        await writer_saved.wait()
        # Finishes AFTER writer, without mutating session -> MUST NOT overwrite!
        return "read"

    await asyncio.gather(
        call_http(app, "POST", "/slow-write", headers=[(b"cookie", f"session_id={lu_sid}".encode())]),
        call_http(app, "GET", "/overlapping-read", headers=[(b"cookie", f"session_id={lu_sid}".encode())]),
    )
    _, b_lu_check, _ = await call_http(
        app, "GET", "/inspect", headers=[(b"cookie", f"session_id={lu_sid}".encode())]
    )
    assert json.loads(b_lu_check)["user"] == {"username": "winner"}, "Read-only request overwrote writer!"
    print("[PASS] 13. Dirty-tracking prevents read-only lost-update race")

    # 14. High-concurrency stress test: 80 concurrent mixed ops across 10 sessions
    @app.post("/bump/<tag:str>", content_type="application/json")
    async def bump(tag: str):
        await app.set_session_value(f"k_{tag}", True)
        return json.dumps({"ok": True})

    session_ids = []
    for _ in range(10):
        _, b_s, _ = await call_http(app, "GET", "/inspect")
        session_ids.append(json.loads(b_s)["sid"])

    tasks = []
    for i in range(80):
        sid = session_ids[i % 10]
        hdr = [(b"cookie", f"session_id={sid}".encode())]
        if i % 4 == 0:
            tasks.append(call_http(app, "POST", f"/bump/t{i}", headers=hdr))
        elif i % 4 == 1:
            tasks.append(call_http(app, "GET", "/inspect", headers=hdr))
        elif i % 4 == 2:
            tasks.append(call_http(app, "POST", "/set-flash", headers=hdr))
        else:
            tasks.append(call_http(app, "GET", "/get-flash", headers=hdr))

    t0 = time.perf_counter()
    results = await asyncio.gather(*tasks)
    elapsed = time.perf_counter() - t0
    statuses = [r[0]["status"] for r in results]
    assert all(s == 200 for s in statuses), f"Unexpected status codes: {set(statuses)}"
    print(f"[PASS] 14. High-concurrency stress test (80 mixed ops across 10 sessions in {elapsed:.3f}s)")

    # 15. ContextVar isolation outside request
    assert current_session.get() is None
    s1 = app.session
    s1["leaked"] = "nope"
    s2 = app.session
    assert "leaked" not in s2, "Out-of-request app.session leaked into shared default!"
    print("[PASS] 15. ContextVar out-of-request isolation")


async def test_second_event_loop(tmp_dir):
    TinaHandler.config["sessions-dir"] = tmp_dir
    app = TinApp()

    @app.get("/ping")
    async def ping():
        await app.set_session_value("loop2", True)
        return "pong"

    start, body, _ = await call_http(app, "GET", "/ping")
    assert start["status"] == 200 and body == b"pong"
    print("[PASS] 16. Second independent asyncio.run() event loop (no cross-loop Lock error)")


def main():
    with tempfile.TemporaryDirectory(prefix="oxi_sess_test_") as tmp_dir:
        asyncio.run(test_suite_1(tmp_dir))
        asyncio.run(test_second_event_loop(tmp_dir))
    print("\nALL 16 SESSION & CONCURRENCY TESTS PASSED!")



import unittest as _unittest


class TestTinAppSessions(_unittest.TestCase):
    def test_tinapp_sessions_suite(self):
        main()

if __name__ == "__main__":
    main()
