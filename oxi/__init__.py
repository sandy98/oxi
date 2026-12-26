# -*- coding: utf-8 -*-

import sys as _sys

if __name__ == "__main__" and not __package__:
    __package__ = "oxi"

from ._version import __version__
from .config import __config__
from . import config, server, static, oxiapp, utils, tina, apps, session_backends, template_backends, auth_backends, i18n, model, admin, visualform, studio, tls, http2, proxy, scgi, fcgi, metrics, middleware
from .oxiapp import OxiApp
from .i18n import (
    I18n,
    I18nBackend,
    DictI18nBackend,
    JSONI18nBackend,
    GettextI18nBackend,
    TranslationAccessor,
    normalize_locale,
    parse_accept_language,
    negotiate_locale,
)
from .model import OxiDB, OxiModel, Field, ValidationError
from .admin import OxiAdmin, ModelAdminConfig, mount_admin
from .visualform import mount_visualform, create_visualform_app
from .proxy import ReverseProxyApp, ProxyRouter, mount_proxy
from .scgi import SCGIApp, mount_scgi
from .fcgi import FastCGIApp, mount_fcgi
from .metrics import Counter, Gauge, Histogram, MetricsRegistry, MetricsMiddleware, mount_metrics
from .middleware import (
    CORSMiddleware,
    GZipMiddleware,
    SecurityHeadersMiddleware,
    RateLimitMiddleware,
    enable_cors,
    enable_gzip,
    enable_security_headers,
    enable_rate_limit,
)

# Backwards-compatible namespace alias for `from oxi.app import OxiApp`
# without keeping an `oxi/app.py` file on disk that could collide with user `app.py`.
app = oxiapp
_sys.modules.setdefault("oxi.app", oxiapp)

__author__ = "Domingo E. Savoretti"
__email__ = "esavoretti@gmail.com"
__license__ = "MIT"
__url__ = "https://github.com/sandy98/oxi"
__description__ = "ASGI full stack: Web Server, Web App and a ton of goodies."
__copyright__ = "Copyright (c) 2025 Domingo E. Savoretti"
__oxi_port__ = 8086
__oxi_host__ = "0.0.0.0"

__all__ = [
    "__version__",
    "__config__",
    "OxiApp",
    "i18n",
    "I18n",
    "I18nBackend",
    "DictI18nBackend",
    "JSONI18nBackend",
    "GettextI18nBackend",
    "TranslationAccessor",
    "normalize_locale",
    "parse_accept_language",
    "negotiate_locale",
    "OxiDB",
    "OxiModel",
    "Field",
    "ValidationError",
    "OxiAdmin",
    "ModelAdminConfig",
    "mount_admin",
    "mount_visualform",
    "create_visualform_app",
    "ReverseProxyApp",
    "ProxyRouter",
    "mount_proxy",
    "SCGIApp",
    "mount_scgi",
    "FastCGIApp",
    "mount_fcgi",
    "Counter",
    "Gauge",
    "Histogram",
    "MetricsRegistry",
    "MetricsMiddleware",
    "mount_metrics",
    "CORSMiddleware",
    "GZipMiddleware",
    "SecurityHeadersMiddleware",
    "RateLimitMiddleware",
    "enable_cors",
    "enable_gzip",
    "enable_security_headers",
    "enable_rate_limit",
    "config",
    "tina",
    "server",
    "static",
    "oxiapp",
    "app",
    "session_backends",
    "template_backends",
    "auth_backends",
    "model",
    "admin",
    "visualform",
    "studio",
    "tls",
    "http2",
    "proxy",
    "scgi",
    "fcgi",
    "metrics",
    "middleware",
    "utils",
    "apps",
]
