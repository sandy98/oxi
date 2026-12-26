# API Reference

This section contains the automatically generated API documentation for the Oxi framework and OxiServer runtime, built directly from the Python docstrings in the `oxi` package.

## OxiApp

`OxiApp` inherits from `TinApp`. All inherited routing decorators, form parsers, session helpers, cookie helpers, and real-time decorators are listed below alongside `OxiApp`'s own lifespan and composition extensions.

```{eval-rst}
.. autoclass:: oxi.oxiapp.OxiApp
   :members:
   :inherited-members:
   :show-inheritance:
```

## TinApp Core & Routing Primitives

```{eval-rst}
.. autoclass:: oxi.tina.tinapp.TinApp
   :members:
   :show-inheritance:

.. autoclass:: oxi.tina.tinapp.Route
   :members:
   :show-inheritance:

.. autoclass:: oxi.tina.tinapp.TinAException
   :members:
   :show-inheritance:
```

## Session Backends

```{eval-rst}
.. automodule:: oxi.session_backends
   :members: SessionBackend, SQLiteSessionBackend, MemorySessionBackend, CookieSessionBackend, RedisSessionBackend, NullSessionBackend, resolve_session_backend
   :show-inheritance:
```

## Template Backends

```{eval-rst}
.. automodule:: oxi.template_backends
   :members: TemplateBackend, TinaTemplateBackend, Jinja2TemplateBackend, MakoTemplateBackend, resolve_template_backend
   :show-inheritance:
```

## Authentication Backends & Security Helpers

```{eval-rst}
.. automodule:: oxi.auth_backends
   :members: AuthBackend, SessionAuthBackend, JWTAuthBackend, BasicAuthBackend, APIKeyAuthBackend, CompositeAuthBackend, resolve_auth_backend, hash_password, verify_password, needs_rehash, create_jwt, verify_jwt
   :show-inheritance:
```

## Internationalization (i18n)

```{eval-rst}
.. automodule:: oxi.i18n
   :members: I18n, I18nBackend, DictI18nBackend, JSONI18nBackend, GettextI18nBackend, TranslationAccessor, normalize_locale, parse_accept_language, negotiate_locale, resolve_i18n
   :show-inheritance:
```

## Data Models & Database Backends

```{eval-rst}
.. automodule:: oxi.model
   :members: OxiDB, OxiModel, Field, ValidationError, DatabaseBackend, SQLiteDatabaseBackend, resolve_database_backend
   :show-inheritance:
```

## Admin UI

```{eval-rst}
.. automodule:: oxi.admin
   :members: OxiAdmin, ModelAdminConfig, mount_admin
   :show-inheritance:
```

## VisualOxi Form Designer

```{eval-rst}
.. automodule:: oxi.visualform
   :members: mount_visualform, create_visualform_app, model_to_form_spec, generate_html, generate_oxi_model, generate_oxi_routes
```

## Oxi Studio CLI

```{eval-rst}
.. automodule:: oxi.studio
   :members: discover_models, cmd_models, interactive_menu, main
```

## WebSockets

```{eval-rst}
.. autoclass:: oxi.tina.websocket.WebSocket
   :members:
   :show-inheritance:

.. autoclass:: oxi.tina.websocket.WSDisconnection
   :members:
   :show-inheritance:
```

## Utilities

```{eval-rst}
.. autoclass:: oxi.tina.utils.SmartDict
   :members:
   :show-inheritance:
```

## OxiServer

```{eval-rst}
.. automodule:: oxi.server
   :members: run, run_lifespan, create_standalone_server, run_standalone_server, run_worker_server, run_from_socket, load_application_target, LifespanStartupError
   :undoc-members:
```

## Native TLS (HTTPS)

```{eval-rst}
.. automodule:: oxi.tls
   :members: build_ssl_context, resolve_tls_config, generate_self_signed_cert
```

## HTTP/2 & HPACK

```{eval-rst}
.. automodule:: oxi.http2
   :members: HTTP2Connection, HPACKDecoder, HPACKEncoder, huffman_decode, build_frame, handle_http2_connection
```

## Reverse Proxy

```{eval-rst}
.. automodule:: oxi.proxy
   :members: ReverseProxyApp, ProxyRouter, mount_proxy
```

## SCGI Gateway

```{eval-rst}
.. automodule:: oxi.scgi
   :members: SCGIApp, mount_scgi, encode_netstring, build_scgi_headers, parse_cgi_response_head
```

## FastCGI Client

```{eval-rst}
.. automodule:: oxi.fcgi
   :members: FastCGIApp, mount_fcgi, encode_record, encode_stream_records, encode_nv_pair, decode_nv_pairs, read_record, build_fcgi_params
```

## Prometheus Metrics

```{eval-rst}
.. automodule:: oxi.metrics
   :members: Counter, Gauge, Histogram, MetricsRegistry, MetricsMiddleware, mount_metrics
```

## Production Middlewares

```{eval-rst}
.. automodule:: oxi.middleware
   :members: CORSMiddleware, GZipMiddleware, SecurityHeadersMiddleware, RateLimitMiddleware, enable_cors, enable_gzip, enable_security_headers, enable_rate_limit
```

## Oxi Static

```{eval-rst}
.. automodule:: oxi.static
   :members: static_app, load_config, save_config, get_mime_type, handle_cgi, handle_php
   :undoc-members:
```
