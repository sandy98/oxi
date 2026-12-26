# -*- coding: utf-8 -*-
"""Oxi Tina core package (re-exports ``__version__`` from ``oxi._version``)."""

try:
    from .._version import __version__
except ImportError:
    from pathlib import Path as _Path

    _ver_file = _Path(__file__).resolve().parent.parent / "_version.py"
    __version__ = "0.9.53"
    if _ver_file.is_file():
        for _line in _ver_file.read_text(encoding="utf-8").splitlines():
            if _line.startswith("__version__"):
                __version__ = _line.split("=", 1)[1].strip().strip("\"'")
                break

# __all__ = ['websocket', 'tinaserver', 'tinapp', 'template', 'mp4parser']
