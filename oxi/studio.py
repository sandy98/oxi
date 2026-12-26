# -*- coding: utf-8 -*-
"""Oxi Studio — Unified CLI launcher for the Oxi developer toolbelt.

Run ``oxi-studio`` with no arguments for an interactive menu, or invoke any
subcommand directly:

* ``oxi-studio demo`` — Launch the Oxi Demo App (including Auth, Notes CRUD,
  Admin UI, VisualOxi, WebSockets, SSE, and CGI/PHP).
* ``oxi-studio new <project> [--demo]`` — Create a new mobile-first,
  installable PWA OxiApp project (aliases: ``makeapp``, ``scaffold``).
* ``oxi-studio visual [--port 8090]`` — Launch the VisualOxi drag-and-drop
  form designer in your browser.
* ``oxi-studio serve [args...]`` — Start ``OxiServer``.
* ``oxi-studio build [args...]`` — Build the native C++ OxiServer binary.
* ``oxi-studio models <module> [--json]`` — Inspect all :class:`~oxi.model.OxiModel`
  subclasses declared in a Python module.
"""

from __future__ import annotations

import importlib
import inspect
import json
import os
import sys
from typing import Callable, Sequence, Type

try:
    from ._version import __version__
    from .model import OxiModel
except ImportError:
    from _version import __version__  # type: ignore[no-redef]
    from model import OxiModel  # type: ignore[no-redef]


def discover_models(module_name: str) -> list[Type[OxiModel]]:
    """Import ``module_name`` and return all :class:`~oxi.model.OxiModel` subclasses defined in it."""
    if os.getcwd() not in sys.path:
        sys.path.insert(0, os.getcwd())
    mod = importlib.import_module(module_name)
    found: list[Type[OxiModel]] = []
    for _, obj in inspect.getmembers(mod, inspect.isclass):
        if issubclass(obj, OxiModel) and obj is not OxiModel and obj.__module__ == mod.__name__:
            found.append(obj)
    return found


def cmd_models(argv: Sequence[str]) -> int:
    """Inspect :class:`~oxi.model.OxiModel` subclasses in a module and print schemas."""
    as_json = "--json" in argv
    args = [a for a in argv if a != "--json"]
    if not args or args[0] in ("-h", "--help"):
        print("Usage: oxi-studio models <module_name> [--json]")
        print("Example: oxi-studio models oxi.apps.demo")
        return 0
    mod_name = args[0]
    try:
        models = discover_models(mod_name)
    except Exception as exc:
        print(f"Error importing {mod_name!r}: {exc}", file=sys.stderr)
        return 1

    if as_json:
        print(json.dumps([m.schema() for m in models], indent=2))
        return 0

    if not models:
        print(f"No OxiModel subclasses found in {mod_name!r}.")
        return 0

    print(f"Models in {mod_name} ({len(models)}):")
    for m in models:
        s = m.schema()
        print(f"\n  {s['model']}  (table: {s['table']}, pk: {s['primary_key']})")
        for f in s["fields"]:
            flags = []
            if f.get("primary_key"):
                flags.append("PK")
            if f.get("required"):
                flags.append("required")
            if f.get("unique"):
                flags.append("unique")
            if f.get("choices"):
                flags.append(f"choices={f['choices']}")
            if f.get("foreign_key"):
                flags.append(f"fk={f['foreign_key']}")
            flag_str = f"  [{', '.join(flags)}]" if flags else ""
            print(f"    - {f['name']}: {f['field_type']} ({f['sql_type']}){flag_str}")
    return 0


def _invoke_with_argv(entry: Callable[[], None], prog: str, argv: Sequence[str]) -> int:
    old_argv = sys.argv
    sys.argv = [prog, *argv]
    try:
        entry()
        return 0
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) else 0
    finally:
        sys.argv = old_argv


def cmd_demo(argv: Sequence[str]) -> int:
    from .rundemo import main as demo_main
    return _invoke_with_argv(demo_main, "rundemo", argv)


def cmd_new(argv: Sequence[str]) -> int:
    from .scaffolding import main as scaffold_main
    return _invoke_with_argv(scaffold_main, "makeapp", argv)


cmd_scaffold = cmd_new


def cmd_visual(argv: Sequence[str]) -> int:
    from .visualform import main as visual_main
    visual_main(list(argv))
    return 0


def cmd_serve(argv: Sequence[str]) -> int:
    from .__main__ import main as server_main
    return _invoke_with_argv(server_main, "oxiserver", argv)


def cmd_build(argv: Sequence[str]) -> int:
    from .build_binary import main as build_main
    return _invoke_with_argv(build_main, "oxibuild", argv)


COMMANDS: dict[str, tuple[str, Callable[[Sequence[str]], int]]] = {
    "demo": ("Launch the Oxi Demo App (rundemo)", cmd_demo),
    "new": ("Create a new mobile-first PWA OxiApp project (makeapp)", cmd_new),
    "visual": ("Launch VisualOxi drag-and-drop form designer (visualoxi)", cmd_visual),
    "serve": ("Start OxiServer (oxiserver)", cmd_serve),
    "build": ("Build native C++ binary or Julia AOT sysimage (oxibuild)", cmd_build),
    "models": ("Inspect OxiModel schemas in a Python module", cmd_models),
}

ALIASES: dict[str, str] = {
    "rundemo": "demo",
    "makeapp": "new",
    "make-app": "new",
    "make_app": "new",
    "scaffold": "new",
    "scaffolding": "new",
    "visualform": "visual",
    "visualoxi": "visual",
    "form": "visual",
    "server": "serve",
    "oxiserver": "serve",
    "oxibuild": "build",
}


def print_help() -> None:
    print(f"Oxi Studio v.{__version__} — Unified Oxi Developer Toolbelt\n")
    print("Usage:")
    print("  oxi-studio                       Open interactive menu")
    print("  oxi-studio <command> [args...]   Run a tool directly\n")
    print("Commands:")
    for name, (desc, _) in COMMANDS.items():
        print(f"  {name:<12} {desc}")
    print("\nOptions:")
    print("  -h, --help   Show this help message")
    print("  -v, --version Show Oxi version")


def interactive_menu(input_fn: Callable[[str], str] = input) -> int:
    """Display an interactive numbered menu for launching Oxi Studio tools."""
    print("=" * 50)
    print(f"  Oxi Studio  (v.{__version__})")
    print("=" * 50)
    print("  1) Run Demo App              (rundemo)")
    print("  2) New OxiApp Project        (new / makeapp)")
    print("  3) VisualOxi Form Designer   (visualoxi)")
    print("  4) Start OxiServer           (oxiserver)")
    print("  5) Build Native Engines      (oxibuild)")
    print("  6) Inspect OxiModel Schemas  (models)")
    print("  0) Exit")
    print("=" * 50)

    try:
        choice = input_fn("Select an option [0-6]: ").strip()
    except (EOFError, KeyboardInterrupt):
        print()
        return 0

    if choice in ("0", "", "q", "quit", "exit"):
        return 0
    if choice == "1":
        return cmd_demo([])
    if choice == "2":
        proj = input_fn("Project directory name (e.g. myapp): ").strip()
        if not proj:
            print("Aborted: project name is required.")
            return 1
        with_demo = input_fn("Include mounted /demo app? [y/N]: ").strip().lower() in ("y", "yes")
        args = [proj, "--demo"] if with_demo else [proj]
        return cmd_scaffold(args)
    if choice == "3":
        port = input_fn("Port [8090]: ").strip() or "8090"
        return cmd_visual(["--port", port])
    if choice == "4":
        target = input_fn("App target (e.g. app:app, blank for default): ").strip()
        return cmd_serve([target] if target else [])
    if choice == "5":
        return cmd_build([])
    if choice == "6":
        mod = input_fn("Python module path (e.g. oxi.apps.demo): ").strip() or "oxi.apps.demo"
        return cmd_models([mod])

    print(f"Unknown option: {choice!r}")
    return 1


def main(argv: Sequence[str] | None = None) -> None:
    """Entry point for ``oxi-studio`` / ``oxistudio`` CLI."""
    args = list(sys.argv[1:] if argv is None else argv)
    if not args:
        rc = interactive_menu()
        if rc:
            sys.exit(rc)
        return

    first = args[0].strip().lower()
    if first in ("-h", "--help", "help"):
        print_help()
        return
    if first in ("-v", "--version", "version"):
        print(f"Oxi Studio v.{__version__}")
        return

    cmd_name = ALIASES.get(first, first)
    if cmd_name not in COMMANDS:
        print(f"Unknown command: {args[0]!r}\n", file=sys.stderr)
        print_help()
        sys.exit(2)

    _, handler = COMMANDS[cmd_name]
    rc = handler(args[1:])
    if rc:
        sys.exit(rc)


if __name__ == "__main__":
    main()
