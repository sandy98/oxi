# -*- coding: utf-8 -*-
"""Test suite for oxi.scaffolding and bundled <oxi-password> Web Component."""

import asyncio
import importlib.util
import json
import re
import tempfile
import unittest
from pathlib import Path
from urllib.parse import urlencode

from oxi.scaffolding import scaffold_project
from oxi.visualform import create_visualform_app, generate_html, generate_oxi_model


class TestScaffoldingAndWebComponents(unittest.TestCase):
    def test_scaffold_plain_project(self):
        with tempfile.TemporaryDirectory() as td:
            proj = scaffold_project(Path(td) / "myapp")
            self.assertTrue((proj / "app.py").is_file())
            self.assertTrue((proj / "templates" / "layout.html").is_file())
            self.assertTrue((proj / "templates" / "index.html").is_file())
            self.assertTrue((proj / "templates" / "contents.html").is_file())
            self.assertTrue((proj / "templates" / "about.html").is_file())
            self.assertTrue((proj / "static" / "css" / "styles.css").is_file())
            self.assertTrue((proj / "static" / "js" / "index.js").is_file())
            pw_js = proj / "static" / "js" / "oxi-password.js"
            self.assertTrue(pw_js.is_file())
            self.assertIn('customElements.define("oxi-password"', pw_js.read_text(encoding="utf-8"))
            self.assertFalse((proj / "demo.py").exists())

            # Mobile-first sticky shell CSS & PWA installability plumbing
            css = (proj / "static" / "css" / "styles.css").read_text(encoding="utf-8")
            self.assertIn("@media (min-width: 640px)", css)
            self.assertIn("safe-area-inset-bottom", css)
            self.assertIn("main.oxi-main", css)
            self.assertIn("footer.oxi-footer", css)

            manifest = json.loads((proj / "static" / "manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["name"], "myapp")
            self.assertEqual(manifest["display"], "standalone")
            icon_srcs = {ic["src"] for ic in manifest["icons"]}
            self.assertIn("/img/app-icon-192.png", icon_srcs)
            self.assertIn("/img/app-icon-512.png", icon_srcs)
            self.assertIn("/img/app-icon.svg", icon_srcs)

            self.assertTrue((proj / "static" / "sw.js").is_file())
            self.assertIn("/offline.html", (proj / "static" / "sw.js").read_text(encoding="utf-8"))
            offline_html = (proj / "static" / "offline.html").read_text(encoding="utf-8")
            self.assertIn("Offline — myapp", offline_html)
            self.assertIn('window.addEventListener("online"', offline_html)
            self.assertTrue((proj / "static" / "img" / "app-icon.svg").is_file())
            self.assertTrue((proj / "static" / "img" / "app-icon-192.png").is_file())
            self.assertTrue((proj / "static" / "img" / "app-icon-512.png").is_file())
            self.assertTrue((proj / "static" / "favicon.ico").is_file())

            layout_html = (proj / "templates" / "layout.html").read_text(encoding="utf-8")
            self.assertIn('<link rel="manifest" href="/manifest.json">', layout_html)
            self.assertIn('href="/img/app-icon.svg"', layout_html)
            self.assertIn('<nav class="oxi-nav">', layout_html)
            self.assertIn('<main class="oxi-main">', layout_html)
            self.assertIn('<footer class="oxi-footer">', layout_html)
            self.assertNotIn("/lang/", layout_html)

            for child in ("index.html", "contents.html", "about.html", "users.html", "user_edit.html"):
                child_src = (proj / "templates" / child).read_text(encoding="utf-8")
                self.assertIn('{#extends "layout.html" #}', child_src)

            # Verify TemplateLight actually renders all scaffolded child templates
            from oxi.template_backends import TinaTemplateBackend
            tb = TinaTemplateBackend(template_dir=str(proj / "templates"))
            for child in ("index.html", "contents.html", "about.html"):
                rendered = tb.render(
                    child,
                    version="2.9.5",
                    current_user=None,
                    is_admin=False,
                    csrf_token="tok",
                    flashes_html="",
                )
                self.assertIn('<nav class="oxi-nav">', rendered)
                self.assertIn('<footer class="oxi-footer">', rendered)
                self.assertIn("2.9.5", rendered)

            idx_js = (proj / "static" / "js" / "index.js").read_text(encoding="utf-8")
            self.assertIn("serviceWorker.register('/sw.js')", idx_js)

    def test_scaffold_auth_users_and_conditional_menu(self):
        async def _req(asgi_app, method: str, path: str, *, cookie: str = "", form_data: dict | None = None):
            body_bytes = urlencode(form_data).encode("utf-8") if form_data is not None else b""
            headers = []
            if cookie:
                headers.append((b"cookie", cookie.encode("latin-1")))
            if form_data is not None:
                headers.append((b"content-type", b"application/x-www-form-urlencoded"))
                headers.append((b"content-length", str(len(body_bytes)).encode("latin-1")))
            scope = {
                "type": "http",
                "asgi": {"version": "3.0"},
                "http_version": "1.1",
                "method": method,
                "scheme": "http",
                "path": path,
                "raw_path": path.encode("ascii"),
                "query_string": b"",
                "headers": headers,
                "client": ("127.0.0.1", 12345),
                "server": ("127.0.0.1", 8086),
            }
            sent_body = False

            async def receive():
                nonlocal sent_body
                if not sent_body:
                    sent_body = True
                    return {"type": "http.request", "body": body_bytes, "more_body": False}
                return {"type": "http.request", "body": b"", "more_body": False}

            status = 500
            resp_headers: dict[str, list[str]] = {}
            chunks: list[bytes] = []

            async def send(ev):
                nonlocal status
                if ev["type"] == "http.response.start":
                    status = ev["status"]
                    for k, v in ev.get("headers", []):
                        resp_headers.setdefault(k.decode("latin-1").lower(), []).append(v.decode("latin-1"))
                elif ev["type"] == "http.response.body":
                    chunks.append(ev.get("body", b""))

            await asgi_app(scope, receive, send)
            new_cookie = cookie
            for sc in resp_headers.get("set-cookie", []):
                pair = sc.split(";", 1)[0]
                if pair.startswith("session_id="):
                    new_cookie = pair
            return status, resp_headers, b"".join(chunks).decode("utf-8", errors="replace"), new_cookie

        with tempfile.TemporaryDirectory() as td:
            proj = scaffold_project(Path(td) / "authapp")
            spec = importlib.util.spec_from_file_location("scaffolded_authapp", proj / "app.py")
            assert spec is not None and spec.loader is not None
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            app = mod.app
            app.set_session_backend("memory")

            async def _flow():
                # 1. Anonymous GET /: shows inline navbar login, hides Users menu-list
                st, _, body, ck = await _req(app, "GET", "/")
                self.assertEqual(st, 200)
                self.assertIn('action="/login"', body)
                self.assertNotIn('menu-title="Users"', body)
                m = re.search(r'name="csrf_token" value="([^"]+)"', body)
                assert m is not None
                csrf = m.group(1)

                # 2. Sign in as regular user ('user' / 'user')
                st, _, _, ck = await _req(
                    app, "POST", "/login", cookie=ck,
                    form_data={"csrf_token": csrf, "identifier": "user", "password": "user"},
                )
                self.assertIn(st, (302, 303))

                st, _, body, ck = await _req(app, "GET", "/", cookie=ck)
                self.assertEqual(st, 200)
                self.assertIn("Lonely User", body)
                self.assertIn('href="/logout"', body)
                self.assertIn('menu-title="Users"', body)
                self.assertIn(">View<", re.sub(r"\s+", "", body))
                self.assertNotIn("View/Edit", body)

                # Regular user can view /users (read-only)
                st, _, body, ck = await _req(app, "GET", "/users", cookie=ck)
                self.assertEqual(st, 200)
                self.assertIn("user@oximail.com", body)
                self.assertIn("admin@oximail.com", body)
                self.assertNotIn('action="/users/create"', body)

                # Logout
                st, _, _, ck = await _req(app, "GET", "/logout", cookie=ck)
                self.assertIn(st, (302, 303))

                # 3. Sign in as admin ('admin@oximail.com' / 'admin')
                st, _, body, ck = await _req(app, "GET", "/", cookie=ck)
                m = re.search(r'name="csrf_token" value="([^"]+)"', body)
                assert m is not None
                csrf = m.group(1)
                st, _, _, ck = await _req(
                    app, "POST", "/login", cookie=ck,
                    form_data={"csrf_token": csrf, "identifier": "admin@oximail.com", "password": "admin"},
                )
                self.assertIn(st, (302, 303))

                st, _, body, ck = await _req(app, "GET", "/", cookie=ck)
                self.assertEqual(st, 200)
                self.assertIn("Master Admin", body)
                self.assertIn('menu-title="Users"', body)
                self.assertIn("View/Edit", body)

                # Admin can view /users with create/edit controls and create a 3rd user
                st, _, body, ck = await _req(app, "GET", "/users", cookie=ck)
                self.assertEqual(st, 200)
                self.assertIn('action="/users/create"', body)
                m = re.search(r'name="csrf_token" value="([^"]+)"', body)
                assert m is not None
                csrf = m.group(1)
                st, _, _, ck = await _req(
                    app, "POST", "/users/create", cookie=ck,
                    form_data={
                        "csrf_token": csrf,
                        "fullname": "Ada Lovelace",
                        "nickname": "ada",
                        "email": "ada@oximail.com",
                        "role": "user",
                        "password": "secret",
                    },
                )
                self.assertIn(st, (302, 303))
                st, _, body, ck = await _req(app, "GET", "/users", cookie=ck)
                self.assertIn("Ada Lovelace", body)
                self.assertIn("ada@oximail.com", body)

            asyncio.run(_flow())

    def test_scaffold_with_demo(self):
        with tempfile.TemporaryDirectory() as td:
            proj = scaffold_project(Path(td) / "myapp_demo", include_demo=True)
            self.assertTrue((proj / "app.py").is_file())
            self.assertFalse((proj / "demo.py").exists())
            self.assertTrue((proj / "static" / "css" / "index.css").is_file())
            self.assertTrue((proj / "static" / "js" / "oxi-password.js").is_file())
            self.assertTrue((proj / "static" / "offline.html").is_file())
            self.assertIn("/offline.html", (proj / "static" / "sw.js").read_text(encoding="utf-8"))
            self.assertTrue((proj / "templates" / "layout.html").is_file())
            self.assertTrue((proj / "templates" / "iframe.html").is_file())
            self.assertTrue((proj / "templates" / "index.html").is_file())
            self.assertTrue((proj / "locales" / "en.json").is_file())
            self.assertTrue((proj / "locales" / "es.json").is_file())
            self.assertTrue((proj / "locales" / "it.json").is_file())
            app_src = (proj / "app.py").read_text(encoding="utf-8")
            self.assertIn("Oxi Demo App", app_src)

    def test_oxi_password_visualform_codegen_and_serving(self):
        spec = {
            "name": "signup",
            "title": "Sign Up",
            "action": "/signup",
            "method": "POST",
            "columns": 1,
            "csrf": True,
            "controls": [
                {
                    "id": "c1",
                    "type": "oxi-password",
                    "name": "user_pass",
                    "label": "Password",
                    "placeholder": "Secret",
                    "required": True,
                    "col_span": 1,
                },
            ],
        }
        html_out = generate_html(spec)
        self.assertIn('<script src="/js/oxi-password.js" defer></script>', html_out)
        self.assertIn(
            '<oxi-password id="f_user_pass" name="user_pass" placeholder="Secret" required></oxi-password>',
            html_out,
        )

        model_py = generate_oxi_model(spec)
        compile(model_py, "<generated_model>", "exec")
        self.assertIn('user_pass: str = Field(field_type="password"', model_py)

        async def _check_serving():
            vf = create_visualform_app()
            status = 0
            chunks: list[bytes] = []
            scope = {
                "type": "http",
                "asgi": {"version": "3.0"},
                "http_version": "1.1",
                "method": "GET",
                "path": "/js/oxi-password.js",
                "raw_path": b"/js/oxi-password.js",
                "query_string": b"",
                "headers": [],
                "client": ("127.0.0.1", 1),
                "server": ("127.0.0.1", 8090),
                "scheme": "http",
            }

            async def recv():
                return {"type": "http.request", "body": b"", "more_body": False}

            async def send(ev):
                nonlocal status
                if ev["type"] == "http.response.start":
                    status = ev["status"]
                elif ev["type"] == "http.response.body":
                    chunks.append(ev.get("body", b""))

            await vf(scope, recv, send)
            self.assertEqual(status, 200)
            self.assertIn(b'customElements.define("oxi-password"', b"".join(chunks))

        asyncio.run(_check_serving())


if __name__ == "__main__":
    unittest.main()
