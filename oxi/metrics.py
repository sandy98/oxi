# -*- coding: utf-8 -*-
"""Zero-dependency Prometheus metrics & ASGI observability middleware for Oxi.

Implements the **Prometheus Text Exposition Format 0.0.4** using only Python's
standard library (``time``, ``threading``, ``hmac``, ``resource``):

* :class:`Counter`, :class:`Gauge`, :class:`Histogram`, and
  :class:`MetricsRegistry` for custom application telemetry.
* :class:`MetricsMiddleware` — standard ASGI 3.0 wrapper that automatically
  records HTTP request counts, status codes, latency histograms, response
  bytes, active HTTP/WebSocket connections, process uptime, RSS memory, and
  Oxi build info, and serves ``GET /metrics``.
* :func:`mount_metrics` — one-line helper that attaches Prometheus
  instrumentation and ``/metrics`` directly onto any :class:`~oxi.oxiapp.OxiApp`.
"""

from __future__ import annotations

import hmac
import math
import os
import resource
import sys
import threading
import time
from typing import Any, Callable, Iterable, Sequence

try:
    from ._version import __version__ as OXI_VERSION
except ImportError:
    from _version import __version__ as OXI_VERSION

PROMETHEUS_CONTENT_TYPE = "text/plain; version=0.0.4; charset=utf-8"

DEFAULT_LATENCY_BUCKETS: tuple[float, ...] = (
    0.005,
    0.01,
    0.025,
    0.05,
    0.1,
    0.25,
    0.5,
    1.0,
    2.5,
    5.0,
    10.0,
)


def _escape_help(text: str) -> str:
    return text.replace("\\", "\\\\").replace("\n", "\\n")


def _escape_label_value(val: str) -> str:
    return val.replace("\\", "\\\\").replace("\n", "\\n").replace('"', '\\"')


def _format_labels(label_names: Sequence[str], label_values: Sequence[str], extra: tuple[str, str] | None = None) -> str:
    parts = [f'{k}="{_escape_label_value(str(v))}"' for k, v in zip(label_names, label_values)]
    if extra is not None:
        parts.append(f'{extra[0]}="{_escape_label_value(str(extra[1]))}"')
    if not parts:
        return ""
    return "{" + ",".join(parts) + "}"


def _format_float(val: float) -> str:
    if math.isnan(val):
        return "NaN"
    if math.isinf(val):
        return "+Inf" if val > 0 else "-Inf"
    if float(val).is_integer() and abs(val) < 1e15:
        return str(int(val))
    return f"{val:.6g}"


class _BaseMetric:
    metric_type: str = "untyped"

    def __init__(self, name: str, help_text: str = "", label_names: Sequence[str] = ()) -> None:
        self.name = name
        self.help_text = help_text
        self.label_names = tuple(label_names)
        self._lock = threading.Lock()

    def _key(self, labels: dict[str, Any]) -> tuple[str, ...]:
        if not self.label_names:
            return ()
        return tuple(str(labels.get(k, "")) for k in self.label_names)

    def render(self) -> list[str]:
        raise NotImplementedError


class Counter(_BaseMetric):
    """Monotonically increasing Prometheus counter metric."""

    metric_type = "counter"

    def __init__(self, name: str, help_text: str = "", label_names: Sequence[str] = ()) -> None:
        super().__init__(name, help_text, label_names)
        self._values: dict[tuple[str, ...], float] = {}
        if not self.label_names:
            self._values[()] = 0.0

    def inc(self, amount: float = 1.0, **labels: Any) -> None:
        if amount < 0:
            raise ValueError("Counter cannot be incremented by a negative amount")
        key = self._key(labels)
        with self._lock:
            self._values[key] = self._values.get(key, 0.0) + float(amount)

    def get(self, **labels: Any) -> float:
        key = self._key(labels)
        with self._lock:
            return self._values.get(key, 0.0)

    def render(self) -> list[str]:
        lines = [
            f"# HELP {self.name} {_escape_help(self.help_text)}",
            f"# TYPE {self.name} {self.metric_type}",
        ]
        with self._lock:
            items = sorted(self._values.items())
        for key, val in items:
            lbl = _format_labels(self.label_names, key)
            lines.append(f"{self.name}{lbl} {_format_float(val)}")
        return lines


class Gauge(_BaseMetric):
    """Prometheus gauge metric whose value can go up and down."""

    metric_type = "gauge"

    def __init__(self, name: str, help_text: str = "", label_names: Sequence[str] = ()) -> None:
        super().__init__(name, help_text, label_names)
        self._values: dict[tuple[str, ...], float] = {}
        if not self.label_names:
            self._values[()] = 0.0

    def set(self, value: float, **labels: Any) -> None:
        key = self._key(labels)
        with self._lock:
            self._values[key] = float(value)

    def inc(self, amount: float = 1.0, **labels: Any) -> None:
        key = self._key(labels)
        with self._lock:
            self._values[key] = self._values.get(key, 0.0) + float(amount)

    def dec(self, amount: float = 1.0, **labels: Any) -> None:
        self.inc(-amount, **labels)

    def get(self, **labels: Any) -> float:
        key = self._key(labels)
        with self._lock:
            return self._values.get(key, 0.0)

    def render(self) -> list[str]:
        lines = [
            f"# HELP {self.name} {_escape_help(self.help_text)}",
            f"# TYPE {self.name} {self.metric_type}",
        ]
        with self._lock:
            items = sorted(self._values.items())
        for key, val in items:
            lbl = _format_labels(self.label_names, key)
            lines.append(f"{self.name}{lbl} {_format_float(val)}")
        return lines


class Histogram(_BaseMetric):
    """Prometheus cumulative histogram metric for latencies and sizes."""

    metric_type = "histogram"

    def __init__(
        self,
        name: str,
        help_text: str = "",
        buckets: Sequence[float] = DEFAULT_LATENCY_BUCKETS,
        label_names: Sequence[str] = (),
    ) -> None:
        super().__init__(name, help_text, label_names)
        self.buckets = tuple(sorted(float(b) for b in buckets))
        # key -> (bucket_counts_list, total_sum, total_count)
        self._series: dict[tuple[str, ...], list[Any]] = {}
        if not self.label_names:
            self._series[()] = [[0] * len(self.buckets), 0.0, 0]

    def observe(self, value: float, **labels: Any) -> None:
        val = float(value)
        key = self._key(labels)
        with self._lock:
            entry = self._series.get(key)
            if entry is None:
                entry = [[0] * len(self.buckets), 0.0, 0]
                self._series[key] = entry
            counts = entry[0]
            for idx, bound in enumerate(self.buckets):
                if val <= bound:
                    counts[idx] += 1
            entry[1] += val
            entry[2] += 1

    def render(self) -> list[str]:
        lines = [
            f"# HELP {self.name} {_escape_help(self.help_text)}",
            f"# TYPE {self.name} {self.metric_type}",
        ]
        with self._lock:
            snapshot = [
                (key, list(entry[0]), float(entry[1]), int(entry[2]))
                for key, entry in sorted(self._series.items())
            ]
        for key, counts, total_sum, total_count in snapshot:
            for bound, count in zip(self.buckets, counts):
                lbl = _format_labels(self.label_names, key, extra=("le", _format_float(bound)))
                lines.append(f"{self.name}_bucket{lbl} {count}")
            inf_lbl = _format_labels(self.label_names, key, extra=("le", "+Inf"))
            lines.append(f"{self.name}_bucket{inf_lbl} {total_count}")
            base_lbl = _format_labels(self.label_names, key)
            lines.append(f"{self.name}_sum{base_lbl} {_format_float(total_sum)}")
            lines.append(f"{self.name}_count{base_lbl} {total_count}")
        return lines


class MetricsRegistry:
    """Thread-safe container of Prometheus metrics that renders exposition text."""

    def __init__(self, *, include_process_metrics: bool = True) -> None:
        self._lock = threading.Lock()
        self._metrics: dict[str, _BaseMetric] = {}
        self._collectors: list[Callable[[], None]] = []
        self._start_time = time.monotonic()
        self.include_process_metrics = bool(include_process_metrics)

        if self.include_process_metrics:
            self._uptime = self.gauge("oxi_process_uptime_seconds", "Process uptime in seconds")
            self._rss = self.gauge("oxi_process_resident_memory_bytes", "Resident set size (RSS) in bytes")
            self._build = self.gauge("oxi_build_info", "OxiServer build metadata", label_names=("version",))
            self._build.set(1.0, version=OXI_VERSION)

    def register(self, metric: _BaseMetric) -> _BaseMetric:
        with self._lock:
            self._metrics[metric.name] = metric
        return metric

    def counter(self, name: str, help_text: str = "", label_names: Sequence[str] = ()) -> Counter:
        with self._lock:
            existing = self._metrics.get(name)
            if isinstance(existing, Counter):
                return existing
            m = Counter(name, help_text, label_names)
            self._metrics[name] = m
            return m

    def gauge(self, name: str, help_text: str = "", label_names: Sequence[str] = ()) -> Gauge:
        with self._lock:
            existing = self._metrics.get(name)
            if isinstance(existing, Gauge):
                return existing
            m = Gauge(name, help_text, label_names)
            self._metrics[name] = m
            return m

    def histogram(
        self,
        name: str,
        help_text: str = "",
        buckets: Sequence[float] = DEFAULT_LATENCY_BUCKETS,
        label_names: Sequence[str] = (),
    ) -> Histogram:
        with self._lock:
            existing = self._metrics.get(name)
            if isinstance(existing, Histogram):
                return existing
            m = Histogram(name, help_text, buckets=buckets, label_names=label_names)
            self._metrics[name] = m
            return m

    def add_collector(self, callback: Callable[[], None]) -> None:
        """Register a zero-argument hook invoked right before rendering ``/metrics``."""
        self._collectors.append(callback)

    def _refresh_process_metrics(self) -> None:
        if not self.include_process_metrics:
            return
        self._uptime.set(max(0.0, time.monotonic() - self._start_time))
        try:
            ru = resource.getrusage(resource.RUSAGE_SELF)
            # Linux reports ru_maxrss in KiB; macOS reports bytes
            rss_bytes = float(ru.ru_maxrss) if sys.platform == "darwin" else float(ru.ru_maxrss) * 1024.0
            self._rss.set(rss_bytes)
        except Exception:
            pass

    def render_prometheus(self) -> str:
        """Render all registered metrics in Prometheus Text Exposition Format 0.0.4."""
        self._refresh_process_metrics()
        for cb in list(self._collectors):
            try:
                cb()
            except Exception:
                pass
        with self._lock:
            metrics = list(self._metrics.values())
        blocks: list[str] = []
        for m in metrics:
            blocks.append("\n".join(m.render()))
        return "\n\n".join(blocks) + "\n"


def _check_bearer_token(scope: dict[str, Any], expected_token: str) -> bool:
    for rk, rv in scope.get("headers", []):
        k = (rk.decode("latin-1") if isinstance(rk, (bytes, bytearray)) else str(rk)).lower()
        if k == "authorization":
            v = rv.decode("latin-1") if isinstance(rv, (bytes, bytearray)) else str(rv)
            if v.lower().startswith("bearer "):
                token = v[7:].strip()
                return hmac.compare_digest(token, expected_token)
    return False


class MetricsMiddleware:
    """ASGI 3.0 middleware that records Prometheus HTTP/WS metrics and serves ``/metrics``.

    Args:
        app (Callable): Downstream ASGI 3.0 application.
        registry (MetricsRegistry | None): Optional shared registry (creates a
            new :class:`MetricsRegistry` if omitted).
        path (str): URL path exposing Prometheus metrics (default ``"/metrics"``).
        auth_token (str | None): Optional bearer token required to scrape
            ``path`` (returns ``401 Unauthorized`` when missing or invalid).
        include_process_metrics (bool): Emit uptime, RSS memory, and build info
            gauges (default ``True``).
        exclude_paths (Iterable[str]): Paths excluded from request counters
            (defaults to ``(path,)``).
    """

    def __init__(
        self,
        app: Callable[..., Any],
        *,
        registry: MetricsRegistry | None = None,
        path: str = "/metrics",
        auth_token: str | None = None,
        include_process_metrics: bool = True,
        exclude_paths: Iterable[str] | None = None,
    ) -> None:
        self.app = app
        self.path = "/" + path.strip("/")
        self.auth_token = auth_token
        self.exclude_paths = set(exclude_paths) if exclude_paths is not None else {self.path}
        self.registry = registry or MetricsRegistry(include_process_metrics=include_process_metrics)

        self.http_requests = self.registry.counter(
            "oxi_http_requests_total",
            "Total HTTP requests handled by Oxi",
            label_names=("method", "status"),
        )
        self.http_duration = self.registry.histogram(
            "oxi_http_request_duration_seconds",
            "HTTP request latency in seconds",
            buckets=DEFAULT_LATENCY_BUCKETS,
        )
        self.http_response_bytes = self.registry.counter(
            "oxi_http_response_bytes_total",
            "Total HTTP response body bytes sent",
        )
        self.active_connections = self.registry.gauge(
            "oxi_active_connections",
            "Currently active HTTP and WebSocket connections",
            label_names=("type",),
        )
        self.ws_connections = self.registry.counter(
            "oxi_websocket_connections_total",
            "Total WebSocket connections handled",
        )
        self.active_connections.set(0.0, type="http")
        self.active_connections.set(0.0, type="websocket")

    async def _serve_metrics(self, scope: dict[str, Any], send: Callable[..., Any]) -> None:
        if self.auth_token and not _check_bearer_token(scope, self.auth_token):
            body = b"Unauthorized\n"
            await send({
                "type": "http.response.start",
                "status": 401,
                "headers": [
                    (b"content-type", b"text/plain; charset=utf-8"),
                    (b"www-authenticate", b'Bearer realm="Oxi Metrics"'),
                    (b"content-length", str(len(body)).encode("ascii")),
                ],
            })
            await send({"type": "http.response.body", "body": body, "more_body": False})
            return

        payload = self.registry.render_prometheus().encode("utf-8")
        await send({
            "type": "http.response.start",
            "status": 200,
            "headers": [
                (b"content-type", PROMETHEUS_CONTENT_TYPE.encode("latin-1")),
                (b"cache-control", b"no-store"),
                (b"content-length", str(len(payload)).encode("ascii")),
            ],
        })
        method = str(scope.get("method", "GET")).upper()
        await send({
            "type": "http.response.body",
            "body": b"" if method == "HEAD" else payload,
            "more_body": False,
        })

    async def __call__(self, scope: dict[str, Any], receive: Callable[..., Any], send: Callable[..., Any]) -> None:
        stype = scope.get("type")
        if stype == "lifespan":
            await self.app(scope, receive, send)
            return

        if stype == "websocket":
            self.ws_connections.inc()
            self.active_connections.inc(type="websocket")
            try:
                await self.app(scope, receive, send)
            finally:
                self.active_connections.dec(type="websocket")
            return

        if stype != "http":
            await self.app(scope, receive, send)
            return

        req_path = str(scope.get("path", "/"))
        method = str(scope.get("method", "GET")).upper()
        if req_path == self.path and method in ("GET", "HEAD"):
            await self._serve_metrics(scope, send)
            return

        if req_path in self.exclude_paths:
            await self.app(scope, receive, send)
            return

        start = time.perf_counter()
        status_code = 500
        bytes_sent = 0
        recorded = False
        self.active_connections.inc(type="http")

        def _finalize() -> None:
            nonlocal recorded
            if recorded:
                return
            recorded = True
            elapsed = max(0.0, time.perf_counter() - start)
            self.active_connections.dec(type="http")
            self.http_requests.inc(method=method, status=str(status_code))
            self.http_duration.observe(elapsed)
            if bytes_sent:
                self.http_response_bytes.inc(bytes_sent)

        async def tracked_send(event: dict[str, Any]) -> None:
            nonlocal status_code, bytes_sent
            ev_type = event.get("type")
            if ev_type == "http.response.start":
                status_code = int(event.get("status", 200))
            elif ev_type == "http.response.body":
                body = event.get("body", b"") or b""
                bytes_sent += len(body)
                if not event.get("more_body", False):
                    _finalize()
            await send(event)

        try:
            await self.app(scope, receive, tracked_send)
        finally:
            _finalize()


def mount_metrics(
    app: Any,
    path: str = "/metrics",
    *,
    registry: MetricsRegistry | None = None,
    auth_token: str | None = None,
    include_process_metrics: bool = True,
    exclude_paths: Iterable[str] | None = None,
) -> MetricsRegistry:
    """Attach Prometheus HTTP/WS instrumentation and a ``/metrics`` endpoint to an :class:`~oxi.oxiapp.OxiApp`.

    Uses :meth:`OxiApp.add_middleware` so the existing ``app`` instance can
    still be passed directly to ``oxiserver app:app`` without wrapping it in a
    separate variable.

    Returns:
        MetricsRegistry: The active registry (so callers can register custom
        counters, gauges, or histograms).
    """
    reg = registry or MetricsRegistry(include_process_metrics=include_process_metrics)

    def _factory(next_app: Callable[..., Any]) -> MetricsMiddleware:
        return MetricsMiddleware(
            next_app,
            registry=reg,
            path=path,
            auth_token=auth_token,
            include_process_metrics=include_process_metrics,
            exclude_paths=exclude_paths,
        )

    app.add_middleware(_factory)
    return reg
