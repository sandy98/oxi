# -*- coding: utf-8 -*-
"""Test suite for VisualOxi (oxi.visualform) codegen, persistence, and demo routes."""

import asyncio
import json
import tempfile
from pathlib import Path

from oxi.model import OxiDB, OxiModel, Field
from oxi.visualform import (
    create_visualform_app,
    model_to_form_spec,
    generate_html,
    generate_oxi_model,
    generate_oxi_routes,
)


async def asgi_request(app, method: str, path: str, *, body: bytes = b"", headers=None):
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method.upper(),
        "path": path,
        "raw_path": path.encode("utf-8"),
        "query_string": b"",
        "headers": list(headers or []),
        "client": ("127.0.0.1", 55556),
        "server": ("127.0.0.1", 8090),
        "scheme": "http",
    }
    sent = False

    async def receive():
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": body, "more_body": False}
        return {"type": "http.disconnect"}

    status = 0
    chunks: list[bytes] = []

    async def send(event):
        nonlocal status
        if event["type"] == "http.response.start":
            status = event["status"]
        elif event["type"] == "http.response.body":
            chunks.append(event.get("body", b""))

    await app(scope, receive, send)
    return status, b"".join(chunks).decode("utf-8", errors="replace")


async def test_standalone_visualform_and_codegen():
    db = OxiDB(":memory:")

    class Customer(OxiModel):
        __db__ = db
        __table__ = "customers"
        id: int = Field(primary_key=True, auto_increment=True)
        full_name: str = Field(required=True, max_length=80, label="Full Name")
        email: str = Field(field_type="email", required=True)
        tier: str = Field(default="free", choices=["free", "pro", "enterprise"])
        active: bool = Field(default=True)
        age: int = Field(min_value=18, max_value=120)
        bio: str = Field(field_type="textarea")

    spec = model_to_form_spec(Customer)
    assert spec["name"] == "customers"
    assert any(c["name"] == "full_name" and c["required"] for c in spec["controls"])
    assert any(c["name"] == "tier" and c["options"] == ["free", "pro", "enterprise"] for c in spec["controls"])

    # Verify Python codegen functions produce valid syntax
    html_out = generate_html(spec)
    assert 'name="csrf_token"' in html_out
    assert 'name="full_name"' in html_out
    assert '<select id="f_tier"' in html_out

    model_py = generate_oxi_model(spec)
    compile(model_py, "<generated_model>", "exec")
    assert "class Customers(OxiModel):" in model_py
    assert "min_value=18" in model_py

    routes_py = generate_oxi_routes(spec)
    compile(routes_py, "<generated_routes>", "exec")
    assert "@app.csrf_protect" in routes_py

    with tempfile.TemporaryDirectory() as tmpdir:
        vf_app = create_visualform_app(forms_dir=tmpdir, models=[Customer], allow_save=True)

        # 1. GET studio HTML
        st, body = await asgi_request(vf_app, "GET", "/")
        assert st == 200
        assert "VisualOxi" in body and "Customer" in body

        # 2. Import model via API
        st, body = await asgi_request(vf_app, "GET", "/api/models/Customer")
        assert st == 200
        imp = json.loads(body)
        assert imp["title"] == "Customer Form"

        # 3. Generate code via API
        st, body = await asgi_request(
            vf_app,
            "POST",
            "/api/generate",
            body=json.dumps(imp).encode("utf-8"),
            headers=[(b"content-type", b"application/json")],
        )
        assert st == 200
        gen = json.loads(body)
        assert "<!DOCTYPE html>" in gen["html"]
        assert "class Customers(OxiModel):" in gen["model"]
        assert "@app.post(" in gen["routes"]

        # 4. Save & list & reload form on disk
        st, body = await asgi_request(
            vf_app,
            "POST",
            "/api/forms",
            body=json.dumps(imp).encode("utf-8"),
            headers=[(b"content-type", b"application/json")],
        )
        assert st == 200
        saved = json.loads(body)
        assert saved["saved"] is True
        assert (Path(tmpdir) / "customers.oxiform.json").is_file()

        st, body = await asgi_request(vf_app, "GET", "/api/forms")
        assert st == 200
        assert "customers" in json.loads(body)["forms"]

        st, body = await asgi_request(vf_app, "GET", "/api/forms/customers")
        assert st == 200
        assert json.loads(body)["title"] == "Customer Form"

        # 5. Path traversal attempt rejected
        st, _ = await asgi_request(vf_app, "GET", "/api/forms/..%2Fetc%2Fpasswd")
        assert st == 404

    await db.close()
    print("PASS: test_standalone_visualform_and_codegen")


async def test_demo_visualform_mount():
    from oxi.apps import demo as demo_mod

    demo_app = demo_mod.app
    st, body = await asgi_request(demo_app, "GET", "/visualform")
    assert st == 200
    assert "VisualOxi" in body and "DemoNote" in body and "DemoContact" in body

    st, body = await asgi_request(demo_app, "GET", "/visualform/api/models/DemoNote")
    assert st == 200
    spec = json.loads(body)
    assert spec["title"] == "DemoNote Form"

    # Public demo disables server-side disk save
    st, _ = await asgi_request(
        demo_app,
        "POST",
        "/visualform/api/forms",
        body=json.dumps(spec).encode("utf-8"),
        headers=[(b"content-type", b"application/json")],
    )
    assert st == 403
    print("PASS: test_demo_visualform_mount")


def test_data_grid_display_and_editable_modes():
    spec = {
        "name": "order_sheet",
        "title": "Order Sheet",
        "action": "/order/submit",
        "method": "POST",
        "columns": 2,
        "csrf": True,
        "controls": [
            {
                "id": "img1",
                "type": "image",
                "name": "brand_logo",
                "label": "Oxi Logo",
                "src": "/img/oxi_logo.png",
                "alt": "Oxi",
                "width": "120px",
                "align": "center",
                "shape": "circle",
                "col_span": 2,
            },
            {
                "id": "g1",
                "type": "table",
                "name": "recent_orders",
                "label": "Recent Orders",
                "mode": "display",
                "columns": ["Order ID", "Customer", "Total"],
                "striped": True,
                "bordered": True,
                "show_actions": True,
                "col_span": 2,
            },
            {
                "id": "g2",
                "type": "table",
                "name": "line_items",
                "label": "Line Items",
                "mode": "editable",
                "columns": ["SKU", "Qty", "Price"],
                "striped": True,
                "bordered": True,
                "col_span": 2,
            },
        ],
    }
    html_out = generate_html(spec)
    # Image widget: <figure> + <img ...> + <figcaption>
    assert '<img src="/img/oxi_logo.png" alt="Oxi"' in html_out
    assert "border-radius:50%" in html_out
    assert "<figcaption" in html_out and "Oxi Logo" in html_out
    # Display mode: TemplateLight loop + Actions column
    assert "{% for row in recent_orders_rows %}" in html_out
    assert "{{ row['order_id'] }}" in html_out
    assert "<th>Actions</th>" in html_out
    # Editable mode: hidden JSON field + add/sync JS
    assert 'id="f_line_items_json"' in html_out
    assert "function vfGridAdd(name)" in html_out
    assert "vfGridSync" in html_out

    # OxiModel includes editable grid as textarea JSON field, omits display-only table
    model_py = generate_oxi_model(spec)
    compile(model_py, "<grid_model>", "exec")
    assert 'line_items: str = Field(field_type="textarea", default="[]"' in model_py
    assert "recent_orders:" not in model_py

    # OxiApp routes wire display table rows context
    routes_py = generate_oxi_routes(spec)
    compile(routes_py, "<grid_routes>", "exec")
    assert "recent_orders_rows=[]," in routes_py
    print("PASS: test_data_grid_display_and_editable_modes")


async def main():
    await test_standalone_visualform_and_codegen()
    await test_demo_visualform_mount()
    test_data_grid_display_and_editable_modes()
    print("ALL VISUALFORM TESTS PASSED!")



import unittest as _unittest


class TestVisualForm(_unittest.TestCase):
    def test_standalone_visualform_and_codegen(self):
        asyncio.run(test_standalone_visualform_and_codegen())

    def test_demo_visualform_mount(self):
        asyncio.run(test_demo_visualform_mount())

    def test_data_grid_display_and_editable_modes(self):
        test_data_grid_display_and_editable_modes()

if __name__ == "__main__":
    asyncio.run(main())
