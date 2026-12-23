# -*- coding: utf-8 -*-
"""Comprehensive test suite for oxi.admin (OxiAdmin & mount_admin) and demo integration."""

import asyncio
import json
import re
from urllib.parse import urlencode

from oxi.oxiapp import OxiApp
from oxi.model import OxiDB, OxiModel, Field
from oxi.admin import OxiAdmin, mount_admin


async def asgi_request(
    app,
    method: str,
    path: str,
    *,
    query: str = "",
    body: bytes = b"",
    headers: list[tuple[bytes, bytes]] | None = None,
    cookies: dict[str, str] | None = None,
):
    req_headers = list(headers or [])
    if cookies:
        cookie_str = "; ".join(f"{k}={v}" for k, v in cookies.items())
        req_headers.append((b"cookie", cookie_str.encode("latin-1")))
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method.upper(),
        "path": path,
        "raw_path": path.encode("utf-8"),
        "query_string": query.encode("utf-8"),
        "headers": req_headers,
        "client": ("127.0.0.1", 55555),
        "server": ("127.0.0.1", 8086),
        "scheme": "http",
    }
    sent_body = False

    async def receive():
        nonlocal sent_body
        if not sent_body:
            sent_body = True
            return {"type": "http.request", "body": body, "more_body": False}
        return {"type": "http.disconnect"}

    status = 0
    resp_headers: list[tuple[bytes, bytes]] = []
    chunks: list[bytes] = []

    async def send(event):
        nonlocal status, resp_headers
        if event["type"] == "http.response.start":
            status = event["status"]
            resp_headers = list(event.get("headers", []))
        elif event["type"] == "http.response.body":
            chunks.append(event.get("body", b""))

    await app(scope, receive, send)
    out_cookies = dict(cookies or {})
    hdr_dict: dict[str, str] = {}
    for k, v in resp_headers:
        ks = k.decode("latin-1").lower()
        vs = v.decode("latin-1")
        if ks == "set-cookie":
            pair = vs.split(";", 1)[0]
            if "=" in pair:
                ck, cv = pair.split("=", 1)
                out_cookies[ck.strip()] = cv.strip()
        else:
            hdr_dict[ks] = vs
    return status, hdr_dict, b"".join(chunks).decode("utf-8", errors="replace"), out_cookies


def extract_csrf(html_text: str) -> str:
    m = re.search(r'name="csrf_token"\s+value="([^"]+)"', html_text)
    return m.group(1) if m else ""


async def test_default_protection_and_crud():
    app = OxiApp("AdminTest", session_backend="memory")
    db = OxiDB(":memory:")

    class Category(OxiModel):
        __db__ = db
        __table__ = "categories"
        id: int = Field(primary_key=True, auto_increment=True)
        name: str = Field(required=True, unique=True, max_length=60)

    class Item(OxiModel):
        __db__ = db
        __table__ = "items"
        id: int = Field(primary_key=True, auto_increment=True)
        title: str = Field(required=True, max_length=100)
        category_id: int = Field(foreign_key=Category, label="Category")
        priority: str = Field(default="normal", choices=["low", "normal", "high"])
        secret: str = Field(field_type="password", default="topsecret")
        active: bool = Field(default=True)
        score: int = Field(default=10, min_value=0, max_value=100)

    await db.create_tables()
    cat1 = await Category.create(name="Hardware")
    cat2 = await Category.create(name="Software")

    @app.get("/test-login-user")
    async def login_user():
        await app.login({"username": "bob", "role": "user"})
        return "ok"

    @app.get("/test-login-admin")
    async def login_admin():
        await app.login({"username": "alice", "role": "admin"})
        return "ok"

    mount_admin(app, db=db, prefix="/admin", login_url="/custom-login", per_page=1)

    # 1. Default protection: unauthenticated -> redirect to login_url
    st, hdrs, _, cookies = await asgi_request(app, "GET", "/admin")
    assert st in (302, 303), f"Expected 302 for anon, got {st}"
    assert hdrs.get("location", "").startswith("/custom-login"), hdrs

    # 2. Non-admin user -> forbidden redirect
    st, _, _, cookies = await asgi_request(app, "GET", "/test-login-user", cookies=cookies)
    assert st == 200
    st, hdrs, _, cookies = await asgi_request(app, "GET", "/admin", cookies=cookies)
    assert st in (302, 303), f"Expected 302 for non-admin, got {st}"
    assert hdrs.get("location") == "/", hdrs

    # 3. Admin user -> 200 on dashboard
    st, _, _, cookies = await asgi_request(app, "GET", "/test-login-admin", cookies=cookies)
    assert st == 200
    st, _, body, cookies = await asgi_request(app, "GET", "/admin", cookies=cookies)
    assert st == 200
    assert "Category" in body and "Item" in body
    assert "2 rows" in body

    # 4. Schema JSON
    st, hdrs, body, cookies = await asgi_request(app, "GET", "/admin/schema.json", cookies=cookies)
    assert st == 200
    schema = json.loads(body)
    assert "categories" in schema["models"] and "items" in schema["models"]

    # 5. GET new form renders FK dropdown options
    st, _, body, cookies = await asgi_request(app, "GET", "/admin/items/new", cookies=cookies)
    assert st == 200
    assert "Hardware" in body and "Software" in body
    csrf = extract_csrf(body)
    assert csrf

    # 6. POST new without CSRF -> rejected
    form_body = urlencode({"title": "Widget", "category_id": str(cat1.id)}).encode()
    st, hdrs, _, cookies = await asgi_request(
        app,
        "POST",
        "/admin/items/new",
        body=form_body,
        headers=[(b"content-type", b"application/x-www-form-urlencoded")],
        cookies=cookies,
    )
    assert st in (302, 303) and hdrs.get("location") == "/admin/items/new"
    assert await Item.count() == 0

    # 7. POST new with validation error -> re-renders form with error
    bad_body = urlencode({
        "csrf_token": csrf,
        "title": "Bad Score",
        "category_id": str(cat1.id),
        "score": "999",
    }).encode()
    st, _, body, cookies = await asgi_request(
        app,
        "POST",
        "/admin/items/new",
        body=bad_body,
        headers=[(b"content-type", b"application/x-www-form-urlencoded")],
        cookies=cookies,
    )
    assert st == 200
    assert "Bad Score" in body
    assert "100" in body
    assert await Item.count() == 0

    # 8. POST new valid -> creates record
    ok_body = urlencode({
        "csrf_token": csrf,
        "title": "Router X1",
        "category_id": str(cat1.id),
        "priority": "high",
        "secret": "my-pass-123",
        "active": "1",
        "score": "85",
    }).encode()
    st, hdrs, _, cookies = await asgi_request(
        app,
        "POST",
        "/admin/items/new",
        body=ok_body,
        headers=[(b"content-type", b"application/x-www-form-urlencoded")],
        cookies=cookies,
    )
    assert st in (302, 303) and hdrs.get("location") == "/admin/items"
    assert await Item.count() == 1
    item = (await Item.all())[0]
    assert item.title == "Router X1" and item.category_id == cat1.id and item.active is True

    # Add a second item to test pagination & search
    await Item.create(title="Oxi Server", category_id=cat2.id, priority="normal", secret="s2", active=False, score=50)

    # 9. List view: masks password, resolves FK label, paginates (per_page=1)
    st, _, body, cookies = await asgi_request(app, "GET", "/admin/items", cookies=cookies)
    assert st == 200
    assert "my-pass-123" not in body and "s2" not in body
    assert "••••••••" in body
    assert "page 1 of 2" in body
    assert "Software" in body

    # Search filter
    st, _, body, cookies = await asgi_request(app, "GET", "/admin/items", query="q=Router", cookies=cookies)
    assert st == 200
    assert "Router X1" in body and "Oxi Server" not in body
    assert "Hardware" in body

    # 10. Edit: blank password preserves old secret; unchecked bool sets False
    st, _, body, cookies = await asgi_request(app, "GET", f"/admin/items/{item.id}/edit", cookies=cookies)
    assert st == 200
    csrf = extract_csrf(body)
    edit_body = urlencode({
        "csrf_token": csrf,
        "title": "Router X2",
        "category_id": str(cat2.id),
        "priority": "low",
        "secret": "",
        "score": "90",
        # 'active' omitted -> unchecked -> False
    }).encode()
    st, hdrs, _, cookies = await asgi_request(
        app,
        "POST",
        f"/admin/items/{item.id}/edit",
        body=edit_body,
        headers=[(b"content-type", b"application/x-www-form-urlencoded")],
        cookies=cookies,
    )
    assert st in (302, 303) and hdrs.get("location") == "/admin/items"
    refreshed = await Item.get(item.id)
    assert refreshed is not None
    assert refreshed.title == "Router X2"
    assert refreshed.category_id == cat2.id
    assert refreshed.secret == "my-pass-123"
    assert refreshed.active is False

    # 11. Export JSON & CSV mask passwords
    st, _, body, cookies = await asgi_request(app, "GET", "/admin/items/export.json", cookies=cookies)
    assert st == 200
    exported = json.loads(body)
    assert len(exported) == 2
    assert all(r["secret"] == "••••••••" for r in exported)

    st, _, body, cookies = await asgi_request(app, "GET", "/admin/items/export.csv", cookies=cookies)
    assert st == 200
    assert "my-pass-123" not in body and "Router X2" in body

    # 12. Delete
    del_body = urlencode({"csrf_token": csrf}).encode()
    st, hdrs, _, cookies = await asgi_request(
        app,
        "POST",
        f"/admin/items/{item.id}/delete",
        body=del_body,
        headers=[(b"content-type", b"application/x-www-form-urlencoded")],
        cookies=cookies,
    )
    assert st in (302, 303) and hdrs.get("location") == "/admin/items"
    assert await Item.count() == 1

    await db.close()
    print("PASS: test_default_protection_and_crud")


async def test_demo_admin_flash_behavior():
    from oxi.apps import demo as demo_mod

    demo_app = demo_mod.app

    # 1. Guest visits /admin -> allowed + warning flash
    st, _, body, cookies = await asgi_request(demo_app, "GET", "/admin")
    assert st == 200, f"Expected 200 for demo guest, got {st}"
    assert "adm-flash-warning" in body
    assert "without admin privileges" in body
    assert "DemoNote" in body and "DemoContact" in body

    # 2. Sign in as 'bob' (user role) via /auth/login -> warning flash on /admin
    st, _, auth_body, cookies = await asgi_request(demo_app, "GET", "/auth", cookies=cookies)
    csrf = extract_csrf(auth_body)
    login_bob = urlencode({"csrf_token": csrf, "username": "bob", "password": "secret"}).encode()
    st, _, _, cookies = await asgi_request(
        demo_app,
        "POST",
        "/auth/login",
        body=login_bob,
        headers=[(b"content-type", b"application/x-www-form-urlencoded")],
        cookies=cookies,
    )
    assert st in (302, 303)
    st, _, body, cookies = await asgi_request(demo_app, "GET", "/admin", cookies=cookies)
    assert st == 200
    assert "adm-flash-warning" in body
    assert "&#x27;bob&#x27; is not an admin" in body or "'bob' is not an admin" in body

    # 3. Sign in as 'alice' (admin role) -> info flash "Admin user connected (alice)."
    st, _, auth_body, cookies = await asgi_request(demo_app, "GET", "/auth", cookies=cookies)
    csrf = extract_csrf(auth_body)
    login_alice = urlencode({"csrf_token": csrf, "username": "alice", "password": "secret"}).encode()
    st, _, _, cookies = await asgi_request(
        demo_app,
        "POST",
        "/auth/login",
        body=login_alice,
        headers=[(b"content-type", b"application/x-www-form-urlencoded")],
        cookies=cookies,
    )
    assert st in (302, 303)
    st, _, body, cookies = await asgi_request(demo_app, "GET", "/admin", cookies=cookies)
    assert st == 200
    assert "adm-flash-info" in body
    assert "Admin user connected (alice)." in body

    print("PASS: test_demo_admin_flash_behavior")


async def main():
    await test_default_protection_and_crud()
    await test_demo_admin_flash_behavior()
    print("ALL ADMIN TESTS PASSED!")



import shutil as _shutil
import unittest as _unittest


class TestAdmin(_unittest.TestCase):
    @classmethod
    def tearDownClass(cls):
        _shutil.rmtree("data", ignore_errors=True)
        try:
            from oxi.apps import demo as _demo_mod
            _demo_mod._demo_notes_ready = False
        except Exception:
            pass

    def test_default_protection_and_crud(self):
        asyncio.run(test_default_protection_and_crud())

    def test_demo_admin_flash_behavior(self):
        asyncio.run(test_demo_admin_flash_behavior())

if __name__ == "__main__":
    asyncio.run(main())
