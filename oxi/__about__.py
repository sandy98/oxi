# -*- coding: utf-8 -*-
"""Backwards-compatibility shim for legacy imports from ``oxi.__about__``.

New code should import ``__version__`` from :mod:`oxi._version` (or :mod:`oxi`)
and ``__config__`` from :mod:`oxi.config` (or :mod:`oxi`).
"""

try:
    from ._version import __version__
    from .config import __config__
except ImportError:
    from _version import __version__
    from config import __config__

__all__ = ["__version__", "__config__"]