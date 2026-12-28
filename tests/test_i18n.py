# -*- coding: utf-8 -*-
"""Unit and ASGI integration tests for ``oxi.i18n``."""

import asyncio
import json
import os
import tempfile
import time
import unittest
from pathlib import Path

from oxi import (
    DictI18nBackend,
    I18n,
    JSONI18nBackend,
    OxiApp,
    negotiate_locale,
    normalize_locale,
    parse_accept_language,
)


async def _asgi_get(
    app,
    path: str,
    *,
    query_string: bytes = b"",
    headers: list[tuple[bytes, bytes]] | None = None,
) -> tuple[int, dict[str, list[str]], str]:
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": path,
        "raw_path": path.encode("ascii"),
        "query_string": query_string,
        "headers": headers or [],
        "client": ("127.0.0.1", 55555),
        "server": ("127.0.0.1", 8086),
    }

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    status = 500
    resp_headers: dict[str, list[str]] = {}
    body_chunks: list[bytes] = []

    async def send(message):
        nonlocal status
        if message["type"] == "http.response.start":
            status = message["status"]
            for k, v in message.get("headers", []):
                key = k.decode("latin-1").lower()
                resp_headers.setdefault(key, []).append(v.decode("latin-1"))
        elif message["type"] == "http.response.body":
            body_chunks.append(message.get("body", b""))

    await app(scope, receive, send)
    return status, resp_headers, b"".join(body_chunks).decode("utf-8", errors="replace")


class TestLocaleNegotiation(unittest.TestCase):
    def test_normalize_locale(self):
        self.assertEqual(normalize_locale("EN"), "en")
        self.assertEqual(normalize_locale("es_ar"), "es-AR")
        self.assertEqual(normalize_locale("zh-hans-cn"), "zh-Hans-CN")
        self.assertEqual(normalize_locale("  it-IT  "), "it-IT")
        self.assertEqual(normalize_locale("bad/locale"), "")
        self.assertEqual(normalize_locale(None), "")

    def test_parse_accept_language(self):
        parsed = parse_accept_language("en;q=0.7, es-AR, es;q=0.9, it;q=0.8, *;q=0.1")
        self.assertEqual(
            parsed,
            [("es-AR", 1.0), ("es", 0.9), ("it", 0.8), ("en", 0.7)],
        )

    def test_negotiate_locale_with_region_fallback(self):
        avail = ["en", "es", "it"]
        self.assertEqual(negotiate_locale("es-AR,en;q=0.8", avail, default="en"), "es")
        self.assertEqual(negotiate_locale("it-CH;q=0.9,fr;q=0.5", avail, default="en"), "it")
        self.assertEqual(negotiate_locale("fr-FR,de;q=0.8", avail, default="en"), "en")
        self.assertEqual(negotiate_locale(None, avail, default="en"), "en")


class TestI18nCatalogs(unittest.TestCase):
    def test_dict_backend_nested_interpolation_and_plurals(self):
        mgr = I18n(
            catalogs={
                "en": {
                    "greet": "Hello, {name}!",
                    "nested": {"title": "Welcome"},
                    "items": {"zero": "No items", "one": "1 item", "other": "{count} items"},
                },
                "es": {
                    "greet": "¡Hola, {name}!",
                    "items": {"zero": "Sin elementos", "one": "1 elemento", "other": "{count} elementos"},
                },
            },
            default_locale="en",
        )
        self.assertEqual(mgr.t("greet", locale="es", name="Oxi"), "¡Hola, Oxi!")
        # Fallback to default locale for missing key in 'es'
        self.assertEqual(mgr.t("nested.title", locale="es"), "Welcome")
        # Unknown placeholder stays intact instead of raising KeyError
        self.assertEqual(mgr.t("greet", locale="en"), "Hello, {name}!")
        # Plurals
        self.assertEqual(mgr.tn("items", 0, locale="es"), "Sin elementos")
        self.assertEqual(mgr.tn("items", 1, locale="es"), "1 elemento")
        self.assertEqual(mgr.tn("items", 5, locale="es"), "5 elementos")
        # Accessor supports callable and dot notation
        acc = mgr.accessor("en")
        self.assertEqual(acc("greet", name="Ada"), "Hello, Ada!")
        self.assertEqual(acc.nested.title, "Welcome")

    def test_json_backend_and_auto_reload(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            (p / "en.json").write_text(json.dumps({"hello": "Hello"}), encoding="utf-8")
            (p / "it.json").write_text(json.dumps({"hello": "Ciao"}), encoding="utf-8")
            backend = JSONI18nBackend(p, auto_reload=True)
            mgr = I18n(backend=backend, default_locale="en")
            self.assertEqual(mgr.available_locales, ["en", "it"])
            self.assertEqual(mgr.t("hello", locale="it"), "Ciao")

            # Update file with bumped mtime and confirm auto-reload
            new_time = time.time() + 5
            (p / "it.json").write_text(json.dumps({"hello": "Buongiorno"}), encoding="utf-8")
            os.utime(p / "it.json", (new_time, new_time))
            self.assertEqual(mgr.t("hello", locale="it"), "Buongiorno")


class TestOxiAppI18nIntegration(unittest.TestCase):
    def test_app_locale_precedence_and_templatelight(self):
        app = OxiApp(
            "I18n Test",
            session_backend="none",
            i18n={
                "en": {"hero": {"title": "Welcome"}, "hello": "Hello"},
                "es": {"hero": {"title": "Bienvenido"}, "hello": "Hola"},
                "it": {"hero": {"title": "Benvenuto"}, "hello": "Ciao"},
            },
            default_locale="en",
        )

        @app.get("/")
        async def home():
            return await app.render_string(
                "{{ locale }}|{{ t.hero.title }}|{{ 'hello'|t }}"
            )

        @app.get("/set/<code:str>")
        async def set_lang(code: str):
            chosen = app.set_locale(code)
            return f"set:{chosen}"

        async def run_checks():
            # 1. Accept-Language negotiation
            status, _, body = await _asgi_get(
                app, "/", headers=[(b"accept-language", b"it-IT,it;q=0.9,en;q=0.8")]
            )
            self.assertEqual(status, 200)
            self.assertEqual(body, "it|Benvenuto|Ciao")

            # 2. Query param overrides Accept-Language
            status, _, body = await _asgi_get(
                app,
                "/",
                query_string=b"lang=es",
                headers=[(b"accept-language", b"it-IT")],
            )
            self.assertEqual(status, 200)
            self.assertEqual(body, "es|Bienvenido|Hola")

            # 3. set_locale emits oxi_lang cookie
            status, hdrs, body = await _asgi_get(app, "/set/es")
            self.assertEqual(status, 200)
            self.assertEqual(body, "set:es")
            set_cookies = hdrs.get("set-cookie", [])
            self.assertTrue(any("oxi_lang=es" in c for c in set_cookies), set_cookies)

            # 4. Cookie overrides Accept-Language on subsequent request
            status, _, body = await _asgi_get(
                app,
                "/",
                headers=[
                    (b"cookie", b"oxi_lang=es"),
                    (b"accept-language", b"it-IT"),
                ],
            )
            self.assertEqual(status, 200)
            self.assertEqual(body, "es|Bienvenido|Hola")

        asyncio.run(run_checks())

    def test_app_without_i18n_is_backwards_compatible(self):
        app = OxiApp("Plain App", session_backend="none")
        self.assertIsNone(app.i18n)
        self.assertEqual(app.locale, "en")
        self.assertEqual(app.t("plain.key"), "plain.key")
        self.assertEqual(app.t("hi", default="Hi {name}", name="Oxi"), "Hi Oxi")

    def test_demo_app_en_es_it_switcher(self):
        from oxi.apps.demo import app as demo_app

        async def run_checks():
            # Default / Accept-Language: es-AR
            status, _, body = await _asgi_get(
                demo_app, "/", headers=[(b"accept-language", b"es-AR,es;q=0.9")]
            )
            self.assertEqual(status, 200)
            self.assertIn("Bienvenido a Oxi", body)

            # Query override ?lang=it
            status, _, body = await _asgi_get(demo_app, "/", query_string=b"lang=it")
            self.assertEqual(status, 200)
            self.assertIn("Benvenuto in Oxi", body)

            # Switcher route sets cookie and redirects
            status, hdrs, _ = await _asgi_get(
                demo_app, "/lang/it", query_string=b"next=/about"
            )
            self.assertIn(status, (302, 303))
            self.assertIn("/about", hdrs.get("location", [""])[0])
            self.assertTrue(
                any("oxi_lang=it" in c for c in hdrs.get("set-cookie", [])),
                hdrs,
            )

            # /about respects oxi_lang=it cookie
            status, _, body = await _asgi_get(
                demo_app, "/about", headers=[(b"cookie", b"oxi_lang=it")]
            )
            self.assertEqual(status, 200)
            self.assertIn("Informazioni su Oxi", body)
            self.assertIn("it (Italiano)", body)
            self.assertIn('<nav class="oxi-nav">', body)
            self.assertIn('menu-title="🌐 IT"', body)
            self.assertIn('/lang/es?next=/about', body)

        asyncio.run(run_checks())

    def test_demo_app_layout_inheritance_and_iframes(self):
        import oxi.apps.demo as demo_mod
        from oxi import OxiDB

        demo_app = demo_mod.app
        old_db = demo_mod.demo_notes_db
        old_ready = demo_mod._demo_notes_ready

        pages = [
            "/",
            "/home",
            "/about",
            "/nada",
            "/test_visitors",
            "/test_error",
            "/showtime",
            "/auth",
            "/notes",
            "/login_test",
            "/chatroom",
            "/echoroom",
            "/links_list",
        ]
        ext_routes = {
            "/ext/admin": "/admin",
            "/ext/visualform": "/visualform",
            "/ext/metrics": "/metrics",
            "/ext/wsgi": "/wsgi",
            "/ext/flask": "/flask",
            "/ext/simple_asgi": "/simple_asgi",
            "/ext/fast_app": "/fast_app",
            "/ext/tina": "/tina",
            "/ext/php_info": "/oxi_info.php",
            "/ext/cgi_hello_c": "/cgi-bin/hello",
            "/ext/cgi_hello_py": "/cgi-bin/hello.py",
            "/ext/cgi_hello_rb": "/cgi-bin/hello.rb",
            "/ext/cgi_hello_sh": "/cgi-bin/hello.sh",
            "/ext/cgi_hello_java": "/cgi-bin/hello.java",
            "/ext/cgi_printenv_pl": "/cgi-bin/printenv.pl",
            "/ext/cgi_printenv_py": "/cgi-bin/printenv.py",
        }

        async def run_checks():
            for path in pages:
                status, _, body = await _asgi_get(demo_app, path)
                self.assertEqual(status, 200, f"Route {path} returned {status}")
                self.assertIn('<nav class="oxi-nav">', body, path)
                self.assertIn('<main class="oxi-main">', body, path)
                self.assertIn('<footer class="oxi-footer">', body, path)
                self.assertIn(f'/lang/en?next={path}', body, path)
                self.assertIn(f'/lang/es?next={path}', body, path)
                self.assertIn(f'/lang/it?next={path}', body, path)

            for path, expected_src in ext_routes.items():
                status, _, body = await _asgi_get(demo_app, path)
                self.assertEqual(status, 200, f"External route {path} returned {status}")
                self.assertIn('<nav class="oxi-nav">', body, path)
                self.assertIn(f'<iframe class="oxi-iframe-frame" src="{expected_src}"', body, path)
                self.assertIn(f'/lang/es?next={path}', body, path)

            status, _, _ = await _asgi_get(demo_app, "/ext/does_not_exist")
            self.assertEqual(status, 404)

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_db = OxiDB(os.path.join(tmpdir, "notes.sqlite"))
            demo_mod.demo_notes_db = tmp_db
            demo_mod.DemoNote.__db__ = tmp_db
            demo_mod.DemoContact.__db__ = tmp_db
            demo_mod._demo_notes_ready = False
            try:
                asyncio.run(run_checks())
            finally:
                demo_mod.demo_notes_db = old_db
                demo_mod.DemoNote.__db__ = old_db
                demo_mod.DemoContact.__db__ = old_db
                demo_mod._demo_notes_ready = old_ready


if __name__ == "__main__":
    unittest.main()
