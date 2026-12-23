# -*- coding: utf-8 -*-
"""Test suite for oxi.scaffolding and bundled <oxi-password> Web Component."""

import asyncio
import tempfile
import unittest
from pathlib import Path

from oxi.scaffolding import scaffold_project
from oxi.visualform import create_visualform_app, generate_html, generate_oxi_model


class TestScaffoldingAndWebComponents(unittest.TestCase):
    def test_scaffold_plain_project(self):
        with tempfile.TemporaryDirectory() as td:
            proj = scaffold_project(Path(td) / "myapp")
            self.assertTrue((proj / "app.py").is_file())
            self.assertTrue((proj / "templates" / "index.html").is_file())
            self.assertTrue((proj / "static" / "css" / "styles.css").is_file())
            self.assertTrue((proj / "static" / "js" / "index.js").is_file())
            pw_js = proj / "static" / "js" / "oxi-password.js"
            self.assertTrue(pw_js.is_file())
            self.assertIn('customElements.define("oxi-password"', pw_js.read_text(encoding="utf-8"))
            self.assertFalse((proj / "demo.py").exists())

    def test_scaffold_with_demo(self):
        with tempfile.TemporaryDirectory() as td:
            proj = scaffold_project(Path(td) / "myapp_demo", include_demo=True)
            self.assertTrue((proj / "demo.py").is_file())
            self.assertTrue((proj / "static" / "css" / "index.css").is_file())
            self.assertTrue((proj / "static" / "js" / "oxi-password.js").is_file())
            idx_html = (proj / "templates" / "index.html").read_text(encoding="utf-8")
            self.assertIn('href="/demo"', idx_html)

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
