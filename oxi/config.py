# -*- coding: utf-8 -*-
"""Default runtime configuration and ``config.json`` loader for OxiServer and OxiApp."""

import json
import os
import sys

try:
    from ._version import __version__
except ImportError:
    from _version import __version__

DEFAULT_CONFIG: dict = {
    "allow_cgi": True,
    "allow_dirlisting": True,
    "auth_backend": "session",
    "cgi_dir": "cgi-bin",
    "chunk_size": 8192,
    "default_locale": "en",
    "index_files": ["index.html", "index.htm", "index.php"],
    "locales_dir": None,
    "log_dir": "logs",
    "static_dir": "static",
    "template_backend": "tina",
    "template_dir": "templates",
    "uploads_dir": "uploads",
    "max_body_size": 104857600,
    "proxy_routes": {},
    "session_backend": "sqlite",
    "session_ttl": 3600,
    "ssl_ca_certs": None,
    "ssl_certfile": None,
    "ssl_keyfile": None,
    "ssl_keyfile_password": None,
    "workers": 1,
    "ws_backend": "oxi",
}


def load_config(base_dir: str | None = None) -> dict:
    """Load OxiServer defaults merged with ``config.json`` from the working directory.

    Starts from a fresh copy of :data:`DEFAULT_CONFIG` (with ``"version"``
    populated from :mod:`oxi._version`) and, if ``<base_dir>/config.json``
    exists, merges its keys on top of the defaults so partial overrides work
    safely without dropping unspecified settings.

    Args:
        base_dir (str | None): Directory to search for ``config.json``.
            Defaults to ``os.getcwd()``.

    Returns:
        dict: Effective configuration dictionary.
    """
    cfg = DEFAULT_CONFIG.copy()
    cfg["version"] = __version__

    config_path = os.path.join(base_dir or os.getcwd(), "config.json")
    if os.path.isfile(config_path):
        try:
            with open(config_path, "r", encoding="utf-8") as fd:
                overrides = json.load(fd)
            if isinstance(overrides, dict):
                cfg.update(overrides)
                cfg["version"] = __version__
            else:
                print(
                    f"⚠️ Warning: '{config_path}' must contain a JSON object; using defaults.",
                    file=sys.stderr,
                    flush=True,
                )
        except Exception as exc:
            print(
                f"⚠️ Error reading '{config_path}', using defaults: {exc}",
                file=sys.stderr,
                flush=True,
            )

    return cfg


def reload_config(base_dir: str | None = None) -> dict:
    """Reload ``config.json`` and update :data:`__config__` / :data:`CONFIG` in place.

    Args:
        base_dir (str | None): Directory to search for ``config.json``.
            Defaults to ``os.getcwd()``.

    Returns:
        dict: The updated :data:`CONFIG` dictionary.
    """
    fresh = load_config(base_dir)
    __config__.clear()
    __config__.update(fresh)
    return __config__


def save_config(config: dict | None = None, base_dir: str | None = None) -> str:
    """Write a configuration dictionary to ``config.json`` in ``base_dir``.

    Args:
        config (dict | None): Configuration mapping to persist. Defaults to
            :data:`CONFIG`.
        base_dir (str | None): Target directory. Defaults to ``os.getcwd()``.

    Returns:
        str: Path to the written ``config.json`` file.
    """
    config_path = os.path.join(base_dir or os.getcwd(), "config.json")
    with open(config_path, "w", encoding="utf-8") as fd:
        json.dump(config if config is not None else __config__, fd, indent=4)
    return config_path


__config__: dict = load_config()
CONFIG: dict = __config__
