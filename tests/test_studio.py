# -*- coding: utf-8 -*-
"""Test suite for oxi.studio (Oxi Studio unified CLI)."""

import io
import json
from contextlib import redirect_stdout

from oxi import studio


def test_discover_and_models_cli():
    models = studio.discover_models("oxi.apps.demo")
    names = {m.__name__ for m in models}
    assert "DemoNote" in names and "DemoContact" in names, names

    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = studio.cmd_models(["oxi.apps.demo", "--json"])
    assert rc == 0
    schemas = json.loads(buf.getvalue())
    assert {s["model"] for s in schemas} >= {"DemoNote", "DemoContact"}

    buf2 = io.StringIO()
    with redirect_stdout(buf2):
        rc2 = studio.cmd_models(["oxi.apps.demo"])
    assert rc2 == 0
    assert "DemoNote" in buf2.getvalue() and "DemoContact" in buf2.getvalue()
    print("PASS: test_discover_and_models_cli")


def test_help_version_and_menu():
    buf = io.StringIO()
    with redirect_stdout(buf):
        studio.main(["--help"])
    help_txt = buf.getvalue()
    assert "Oxi Studio" in help_txt and "visual" in help_txt and "new" in help_txt and "makeapp" in help_txt
    for alias in ("makeapp", "make-app", "make_app", "scaffold", "scaffolding"):
        assert studio.ALIASES.get(alias) == "new", alias

    buf2 = io.StringIO()
    with redirect_stdout(buf2):
        studio.main(["--version"])
    assert "Oxi Studio v." in buf2.getvalue()

    # Interactive menu exit cleanly on "0"
    buf3 = io.StringIO()
    with redirect_stdout(buf3):
        rc = studio.interactive_menu(input_fn=lambda _prompt: "0")
    assert rc == 0
    assert "New OxiApp Project" in buf3.getvalue()
    assert "VisualOxi Form Designer" in buf3.getvalue()

    # Interactive menu option 6 inspects oxi.apps.demo
    answers = iter(["6", "oxi.apps.demo"])
    buf4 = io.StringIO()
    with redirect_stdout(buf4):
        rc = studio.interactive_menu(input_fn=lambda _prompt: next(answers))
    assert rc == 0
    assert "DemoNote" in buf4.getvalue()
    print("PASS: test_help_version_and_menu")



import unittest as _unittest


class TestStudio(_unittest.TestCase):
    def test_discover_and_models_cli(self):
        test_discover_and_models_cli()

    def test_help_version_and_menu(self):
        test_help_version_and_menu()

if __name__ == "__main__":
    test_discover_and_models_cli()
    test_help_version_and_menu()
    print("ALL STUDIO TESTS PASSED!")
