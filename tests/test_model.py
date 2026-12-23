import asyncio
import json
import os
import re
import sys
import tempfile

sys.path.insert(0, os.path.abspath("."))

from oxi.model import (
    DatabaseBackend,
    Field,
    OxiDB,
    OxiModel,
    SQLiteDatabaseBackend,
    ValidationError,
    resolve_database_backend,
)
from oxi.tina.tinaserver import TinaHandler


async def run_tests():
    # 1. In-memory SQLite CRUD, validation, search, filter, order_by, pagination, schema()
    db = OxiDB(":memory:")

    class Author(OxiModel):
        __db__ = db
        __table__ = "authors"
        name: str = Field(required=True, max_length=50)
        email: str = Field(field_type="email", unique=True, required=True)
        active: bool = True

    class Book(OxiModel):
        __db__ = db
        title: str = Field(required=True, max_length=100)
        pages: int = Field(default=100, min_value=1, max_value=5000)
        price: float = Field(default=9.99, min_value=0.0)
        genre: str = Field(default="tech", choices=["tech", "fiction", "history"])
        author_id: int = Field(foreign_key=Author, required=True)
        created_at: str = Field(field_type="datetime", auto_now_add=True, editable=False)

    await db.create_tables()

    # Schema introspection
    sch = Book.schema()
    assert sch["table"] == "books" and sch["primary_key"] == "id"
    fk_field = next(f for f in sch["fields"] if f["name"] == "author_id")
    assert fk_field["foreign_key"] == "authors.id", fk_field

    # Validation errors
    try:
        await Author.create(name="", email="not-an-email")
        raise AssertionError("Expected ValidationError")
    except ValidationError as exc:
        assert "name" in exc.errors and "email" in exc.errors, exc.errors

    a1 = await Author.create(name="Ernesto", email="ernesto@oxi.dev")
    assert a1.id == 1 and a1.active is True

    # Unique constraint surfaces as ValidationError
    try:
        await Author.create(name="Clone", email="ernesto@oxi.dev")
        raise AssertionError("Expected unique ValidationError")
    except ValidationError:
        pass

    b1 = await Book.create(title="Oxi in Action", pages=320, price=29.5, genre="tech", author_id=a1.id)
    b2 = await Book.create(title="History of ASGI", pages=210, price=19.0, genre="history", author_id=a1.id)
    b3 = await Book.create(title="Oxi Studio Guide", pages=180, price=24.0, genre="tech", author_id=a1.id)

    assert await Book.count() == 3
    assert await Book.count(genre="tech") == 2
    tech_books = await Book.filter(genre="tech", search="Studio", order_by="-pages")
    assert len(tech_books) == 1 and tech_books[0].title == "Oxi Studio Guide"

    paged = await Book.all(order_by="id", limit=2, offset=1)
    assert [b.id for b in paged] == [b2.id, b3.id]

    await b1.update(pages=350)
    reloaded = await Book.get(b1.id)
    assert reloaded is not None and reloaded.pages == 350

    # from_form coercion
    cleaned = Book.from_form({"title": "Form Book", "pages": "150", "price": "12.5", "genre": "fiction", "author_id": str(a1.id)})
    assert cleaned["pages"] == 150 and cleaned["price"] == 12.5 and cleaned["author_id"] == a1.id
    b4 = await Book.create(**cleaned)
    assert b4.id == 4

    await b4.delete()
    assert await Book.get(b4.id) is None
    await db.close()
    print("[PASS] 1. OxiModel CRUD, FK, unique, validation, search, pagination, from_form, schema()")

    # 2. Non-destructive schema migration (ALTER TABLE ADD COLUMN) on file SQLite DB
    with tempfile.TemporaryDirectory() as tmpdir:
        db_file = os.path.join(tmpdir, "mig.sqlite")
        db1 = OxiDB(db_file)

        class ItemV1(OxiModel):
            __db__ = db1
            __table__ = "items"
            name: str = Field(required=True)

        await db1.create_tables()
        await ItemV1.create(name="Widget")

        class ItemV2(OxiModel):
            __db__ = db1
            __table__ = "items"
            name: str = Field(required=True)
            stock: int = 10

        await db1.create_tables([ItemV2])
        rows = await ItemV2.all()
        assert len(rows) == 1 and rows[0].name == "Widget"
        await ItemV2.create(name="Gadget", stock=42)
        assert (await ItemV2.get_by(name="Gadget")).stock == 42
        print("[PASS] 2. SQLite WAL file persistence & non-destructive ALTER TABLE migration")

    # 3. Demo /notes CRUD integration test
    with tempfile.TemporaryDirectory() as tmpdir:
        TinaHandler.config["sessions-dir"] = tmpdir
        import oxi.apps.demo as demo_mod
        old_sb = demo_mod.app.session_backend
        demo_mod.app.set_session_backend("memory")
        demo_mod.demo_notes_db = OxiDB(os.path.join(tmpdir, "notes.sqlite"))
        demo_mod.DemoNote.__db__ = demo_mod.demo_notes_db
        demo_mod.DemoContact.__db__ = demo_mod.demo_notes_db
        demo_mod._demo_notes_ready = False
        app = demo_mod.app

        async def call(method, path, body=b"", headers=None, qs=b""):
            sent = []
            scope = {
                "type": "http", "method": method, "path": path,
                "http_version": "1.1", "query_string": qs, "headers": headers or [],
                "scheme": "http", "client": ("127.0.0.1", 1), "server": ("127.0.0.1", 8086),
            }
            async def recv(): return {"type": "http.request", "body": body, "more_body": False}
            async def send(ev): sent.append(ev)
            await app(scope, recv, send)
            start = next(e for e in sent if e["type"] == "http.response.start")
            hdrs = {}
            for k, v in start["headers"]:
                hdrs.setdefault(bytes(k).lower(), []).append(bytes(v))
            data = b"".join(e.get("body", b"") for e in sent if e["type"] == "http.response.body")
            return start["status"], hdrs, data

        st, hdrs, body = await call("GET", "/notes")
        assert st == 200 and b"OxiModel CRUD Demo" in body and b"Explore OxiModel" in body
        cookie = next(v.split(b";", 1)[0] for v in hdrs[b"set-cookie"] if v.startswith(b"session_id="))
        csrf = re.search(rb'name="csrf_token" value="([^"]+)"', body).group(1)

        # Create a note
        st, hdrs, _ = await call(
            "POST", "/notes/create",
            body=b"title=Ship+Oxi+Model&category=work&csrf_token=" + csrf,
            headers=[(b"cookie", cookie), (b"content-type", b"application/x-www-form-urlencoded")],
        )
        assert st == 303 and hdrs[b"location"] == [b"/notes"]

        # Verify via /notes/json
        st, _, jbody = await call("GET", "/notes/json", headers=[(b"cookie", cookie)])
        assert st == 200
        payload = json.loads(jbody)
        assert payload["schema"]["table"] == "demo_notes"
        created = next(i for i in payload["items"] if i["title"] == "Ship Oxi Model")
        assert created["done"] is False

        # Toggle & delete
        st, _, _ = await call(
            "POST", f"/notes/{created['id']}/toggle",
            body=b"csrf_token=" + csrf,
            headers=[(b"cookie", cookie), (b"content-type", b"application/x-www-form-urlencoded")],
        )
        assert st == 303
        st, _, jbody2 = await call("GET", "/notes/json", headers=[(b"cookie", cookie)])
        toggled = next(i for i in json.loads(jbody2)["items"] if i["id"] == created["id"])
        assert toggled["done"] is True

        st, _, _ = await call(
            "POST", f"/notes/{created['id']}/delete",
            body=b"csrf_token=" + csrf,
            headers=[(b"cookie", cookie), (b"content-type", b"application/x-www-form-urlencoded")],
        )
        assert st == 303
        st, _, jbody3 = await call("GET", "/notes/json", headers=[(b"cookie", cookie)])
        assert all(i["id"] != created["id"] for i in json.loads(jbody3)["items"])
        print("[PASS] 3. Demo /notes CRUD + CSRF + /notes/json end-to-end")

    print("\nALL MODEL & DEMO CRUD TESTS PASSED!")



import shutil as _shutil
import unittest as _unittest


class TestModel(_unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from oxi.apps import demo as _demo_mod
            _demo_mod._demo_notes_ready = False
        except Exception:
            pass

    @classmethod
    def tearDownClass(cls):
        _shutil.rmtree("data", ignore_errors=True)
        try:
            from oxi.apps import demo as _demo_mod
            _demo_mod._demo_notes_ready = False
        except Exception:
            pass

    def test_model_suite(self):
        asyncio.run(run_tests())

if __name__ == "__main__":
    asyncio.run(run_tests())
