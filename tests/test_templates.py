import asyncio
import os
import sys
import tempfile
import time
import types

sys.path.insert(0, os.path.abspath("."))

from oxi.tina.template import (
    Markup,
    TemplateLight,
    TemplateSyntaxError,
    clear_template_cache,
    compile_template,
    escape_html,
    render_template,
    safe,
    swiss_army_knife,
)
from oxi.template_backends import (
    Jinja2TemplateBackend,
    MakoTemplateBackend,
    TemplateBackend,
    TinaTemplateBackend,
    resolve_template_backend,
)
from oxi.oxiapp import OxiApp


class UpperCustomBackend(TemplateBackend):
    name = "upper-custom"

    def render(self, template_name: str, **context) -> str:
        path = os.path.join(self.template_dir, template_name)
        with open(path, "r", encoding="utf-8") as fp:
            return fp.read().format(**context).upper()

    def render_string(self, source: str, **context) -> str:
        return source.format(**context).upper()


async def run_tests():
    # 1. TemplateSyntaxError inherits from Exception (not BaseException)
    assert issubclass(TemplateSyntaxError, Exception)
    for bad in ("{% %}", "{{ }}", "{% if %}", "{% endif %}", "{% for x %}{% endfor %}"):
        try:
            TemplateLight(bad)
            raise AssertionError(f"Expected TemplateSyntaxError for {bad!r}")
        except TemplateSyntaxError:
            pass
    print("[PASS] 1. TemplateSyntaxError hierarchy & empty/invalid tag checks")

    # 2. Comma preservation in literal HTML/CSS/JS + multi-target for loop
    tpl_commas = """<style>body { color: rgba(0,0,0,0.2); }</style>
<p>Hello, world!</p>
{% for k, v in pairs %}[{{ k }}={{ v }}]{% endfor %}"""
    out = render_template(tpl_commas, pairs=[("a", 1), ("b", 2)])
    assert "rgba(0,0,0,0.2)" in out, f"CSS commas corrupted: {out!r}"
    assert "Hello, world!" in out, f"HTML commas corrupted: {out!r}"
    assert "[a=1][b=2]" in out, f"Tuple loop failed: {out!r}"
    print("[PASS] 2. Literal commas preserved & multi-target for loop works")

    # 3. Spaced & unspaced pipe filters + built-in filters + autoescape/Markup
    out_pipes = render_template(
        "{{ name | trim | upper }}|{{ name|trim|lower }}|{{ items | length }}|{{ q | urlencode }}",
        name="  Oxi  ",
        items=[1, 2, 3],
        q="a b/c",
    )
    assert out_pipes == "OXI|oxi|3|a%20b%2Fc", f"Pipe filters failed: {out_pipes!r}"

    t_auto = TemplateLight("{{ raw }}|{{ raw | safe }}|{{ marked }}", autoescape=True)
    rendered_auto = t_auto.render(raw="<b>hi</b>", marked=Markup("<i>ok</i>"))
    assert rendered_auto == "&lt;b&gt;hi&lt;/b&gt;|<b>hi</b>|<i>ok</i>", rendered_auto

    t_raw = TemplateLight("{{ raw }}|{{ raw|e }}", autoescape=False)
    assert t_raw.render(raw="<b>hi</b>") == "<b>hi</b>|&lt;b&gt;hi&lt;/b&gt;"
    print("[PASS] 3. Spaced pipes, built-in filters, autoescape & Markup/safe")

    # 4. Include traversal guard, cycle guard & mtime-aware caching
    with tempfile.TemporaryDirectory() as tdir:
        clear_template_cache()
        with open(os.path.join(tdir, "part.html"), "w", encoding="utf-8") as fp:
            fp.write("<span>v1:{{ user }}</span>")
        with open(os.path.join(tdir, "page.html"), "w", encoding="utf-8") as fp:
            fp.write("<div>\n{#include part.html #}\n</div>")

        c1 = compile_template("page.html", template_dir=tdir)
        c2 = compile_template("page.html", template_dir=tdir)
        assert c1 is c2, "Expected cache hit for unchanged template"
        assert "<span>v1:Ernesto</span>" in c1.render(user="Ernesto")

        # Update included partial -> must invalidate cache!
        time.sleep(0.02)
        with open(os.path.join(tdir, "part.html"), "w", encoding="utf-8") as fp:
            fp.write("<span>v2:{{ user }}</span>")
        os.utime(os.path.join(tdir, "part.html"), (time.time() + 1, time.time() + 1))

        c3 = compile_template("page.html", template_dir=tdir)
        assert c3 is not c1, "Expected cache invalidation after included partial changed"
        assert "<span>v2:Ernesto</span>" in c3.render(user="Ernesto")

        # Path traversal blocked
        try:
            compile_template("{#include ../../etc/passwd #}", template_dir=tdir)
            raise AssertionError("Path traversal should raise TemplateSyntaxError")
        except TemplateSyntaxError:
            pass

        # Circular include blocked
        with open(os.path.join(tdir, "a.html"), "w", encoding="utf-8") as fp:
            fp.write("{#include b.html #}")
        with open(os.path.join(tdir, "b.html"), "w", encoding="utf-8") as fp:
            fp.write("{#include a.html #}")
        try:
            compile_template("a.html", template_dir=tdir)
            raise AssertionError("Circular include should raise TemplateSyntaxError")
        except TemplateSyntaxError:
            pass
        print("[PASS] 4. Mtime cache (including partials), traversal & cycle guards")

        # 5. OxiApp pluggable template backends: tina (default), autoescape, custom, module:attr
        app = OxiApp(
            "TplTest",
            session_backend="memory",
            template_backend="tina",
            template_dir=tdir,
            template_options={"autoescape": True},
        )
        app.add_template_filter("shout", lambda s: f"{s.upper()}!")
        app.add_template_global("site", "OxiSite")

        res_file = await app.render("page.html", user="<Admin>")
        assert "<span>v2:&lt;Admin&gt;</span>" in res_file, res_file
        res_str = await app.render_string("{{ site }}: {{ who | shout }}", who="roger")
        assert res_str == "OxiSite: ROGER!", res_str

        # Custom instance via set_template_backend
        with open(os.path.join(tdir, "fmt.txt"), "w", encoding="utf-8") as fp:
            fp.write("hello {who}")
        app.set_template_backend(UpperCustomBackend(template_dir=tdir))
        assert await app.render("fmt.txt", who="oxi") == "HELLO OXI"
        assert await app.render_string("hi {x}", x="there") == "HI THERE"

        # Dynamic module:attr via OXI_TEMPLATE_BACKEND
        mod = types.ModuleType("_oxi_test_tpl_mod")
        mod.Custom = UpperCustomBackend
        sys.modules["_oxi_test_tpl_mod"] = mod
        try:
            os.environ["OXI_TEMPLATE_BACKEND"] = "_oxi_test_tpl_mod:Custom"
            app2 = OxiApp("EnvTpl", session_backend="memory", template_dir=tdir)
            assert app2.template_backend.name == "upper-custom"
            assert await app2.render("fmt.txt", who="env") == "HELLO ENV"
        finally:
            os.environ.pop("OXI_TEMPLATE_BACKEND", None)
            sys.modules.pop("_oxi_test_tpl_mod", None)
        print("[PASS] 5. OxiApp TinaTemplateBackend, filters/globals, custom & OXI_TEMPLATE_BACKEND")

        # 6. Jinja2 backend (real test if installed, clean ImportError otherwise)
        try:
            import jinja2  # noqa: F401
            has_jinja = True
        except ImportError:
            has_jinja = False

        if has_jinja:
            with open(os.path.join(tdir, "base.html"), "w", encoding="utf-8") as fp:
                fp.write("BASE:{% block body %}{% endblock %}")
            with open(os.path.join(tdir, "child.html"), "w", encoding="utf-8") as fp:
                fp.write("{% extends 'base.html' %}{% block body %}{{ msg }}{% endblock %}")
            j_app = OxiApp(
                "JinjaApp",
                session_backend="memory",
                template_backend="jinja2",
                template_dir=tdir,
                template_options={"enable_async": True},
            )
            j_app.add_template_filter("rev", lambda s: s[::-1])
            assert await j_app.render("child.html", msg="<b>x</b>") == "BASE:&lt;b&gt;x&lt;/b&gt;"
            assert await j_app.render_string("{{ 'oxi' | rev }}") == "ixo"
            print("[PASS] 6. Jinja2TemplateBackend (inheritance, autoescape, enable_async)")
        else:
            try:
                resolve_template_backend("jinja2", template_dir=tdir)
                raise AssertionError("Expected ImportError when jinja2 not installed")
            except ImportError as exc:
                assert "pip install jinja2" in str(exc)
            print("[PASS] 6. Jinja2TemplateBackend clean ImportError (jinja2 not installed)")

    # 7. swiss_army_knife backwards compatibility
    sak = swiss_army_knife([{"id": 1, "name": "Alpha"}, {"id": 2, "name": "Beta"}], selected=2)
    assert "Alpha" in sak and "Beta" in sak and "selected" in sak
    print("[PASS] 7. swiss_army_knife() backwards compatibility")

    # 8. TemplateLight inheritance: {#extends #}, {#block #}/{#endblock #}, {#super #}, multi-level & cache
    with tempfile.TemporaryDirectory() as idir:
        with open(os.path.join(idir, "prefix_layout.html"), "w", encoding="utf-8") as fp:
            fp.write("<header>{{ app_name }}</header>")
        with open(os.path.join(idir, "postfix_layout.html"), "w", encoding="utf-8") as fp:
            fp.write("<footer>v1</footer>")
        with open(os.path.join(idir, "layout.html"), "w", encoding="utf-8") as fp:
            fp.write(
                "<title>{#block title #}Default Title{#endblock #}</title>"
                "{#include prefix_layout.html #}"
                "<main>{#block contents #}Empty{#endblock contents #}</main>"
                "{#include postfix_layout.html #}"
            )
        with open(os.path.join(idir, "page.html"), "w", encoding="utf-8") as fp:
            fp.write(
                '{#extends "layout.html" #}\n'
                "{#block contents #}<h1>Hello {{ user }}</h1>{#endblock #}"
            )
        # Shorthand closing delimiter without trailing # also works
        with open(os.path.join(idir, "shorthand.html"), "w", encoding="utf-8") as fp:
            fp.write(
                '{#extends "layout.html"}\n'
                "{#block title}Short Title{#endblock}\n"
                "{#block contents}<p>{{ user }}</p>{#endblock}"
            )
        # 3-level inheritance with {#super #} and {{ super() }}
        with open(os.path.join(idir, "mid.html"), "w", encoding="utf-8") as fp:
            fp.write(
                '{#extends "layout.html" #}\n'
                "{#block title #}{#super #} | Mid{#endblock #}\n"
                "{#block contents #}MID({#super #}){#endblock #}"
            )
        with open(os.path.join(idir, "leaf.html"), "w", encoding="utf-8") as fp:
            fp.write(
                '{#extends "mid.html" #}\n'
                "{#block title #}{{ super() }} | Leaf{#endblock #}\n"
                "{#block contents #}LEAF({{ super() }}){#endblock #}"
            )

        t_app = OxiApp("InheritApp", session_backend="memory", template_dir=idir)
        out = await t_app.render("page.html", app_name="Cadrapp", user="Ernesto")
        assert out == "<title>Default Title</title><header>Cadrapp</header><main><h1>Hello Ernesto</h1></main><footer>v1</footer>", out

        out_short = await t_app.render("shorthand.html", app_name="Cadrapp", user="Ada")
        assert out_short == "<title>Short Title</title><header>Cadrapp</header><main><p>Ada</p></main><footer>v1</footer>", out_short

        out_leaf = await t_app.render("leaf.html", app_name="Cadrapp")
        assert "<title>Default Title | Mid | Leaf</title>" in out_leaf, out_leaf
        assert "<main>LEAF(MID(Empty))</main>" in out_leaf, out_leaf

        # Mtime cache invalidation when an included partial inside layout.html changes
        post_path = os.path.join(idir, "postfix_layout.html")
        with open(post_path, "w", encoding="utf-8") as fp:
            fp.write("<footer>v2</footer>")
        st = os.stat(post_path)
        os.utime(post_path, (st.st_atime + 2, st.st_mtime + 2))
        out_reloaded = await t_app.render("page.html", app_name="Cadrapp", user="Ernesto")
        assert "<footer>v2</footer>" in out_reloaded, out_reloaded

        # Traversal, cycle & syntax error guards
        for bad_name, bad_src in [
            ("escape.html", '{#extends "../secret.html" #}'),
            ("missing.html", '{#extends "nope.html" #}'),
            ("unclosed.html", "{#block body #}hi"),
            ("extra_end.html", "hi{#endblock #}"),
            ("mismatch.html", "{#block a #}x{#endblock b #}"),
            ("double_ext.html", '{#extends "layout.html" #}{#extends "layout.html" #}'),
        ]:
            with open(os.path.join(idir, bad_name), "w", encoding="utf-8") as fp:
                fp.write(bad_src)
            try:
                compile_template(bad_name, template_dir=idir, use_cache=False)
                raise AssertionError(f"Expected TemplateSyntaxError for {bad_name}")
            except TemplateSyntaxError:
                pass

        with open(os.path.join(idir, "cyc_a.html"), "w", encoding="utf-8") as fp:
            fp.write('{#extends "cyc_b.html" #}')
        with open(os.path.join(idir, "cyc_b.html"), "w", encoding="utf-8") as fp:
            fp.write('{#extends "cyc_a.html" #}')
        try:
            compile_template("cyc_a.html", template_dir=idir, use_cache=False)
            raise AssertionError("Expected circular inheritance TemplateSyntaxError")
        except TemplateSyntaxError as exc:
            assert "Circular" in str(exc)

    print("[PASS] 8. TemplateLight {#extends}/{#block}/{#endblock}/{#super} inheritance, mtime cache & guards")

    print("\nALL TEMPLATE & BACKEND TESTS PASSED!")



import unittest as _unittest


class TestTemplates(_unittest.TestCase):
    def test_templates_suite(self):
        asyncio.run(run_tests())

if __name__ == "__main__":
    asyncio.run(run_tests())
