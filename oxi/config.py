# -*- coding: utf-8 -*-
"""Default runtime configuration for OxiServer and OxiApp."""

__config__ = {
    "allow_cgi": True,
    "allow_dirlisting": True,
    "cgi_dir": "cgi-bin",
    "chunk_size": 8192,
    "index_files": ["index.html", "index.htm", "index.php"],
    "log_dir": "logs",
    "static_dir": "static",
    "template_dir": "templates",
    "uploads_dir": "uploads",
    "max_body_size": 104857600,
}

CONFIG = __config__
