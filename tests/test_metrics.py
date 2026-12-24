# -*- coding: utf-8 -*-
"""Unit and end-to-end tests for oxi.metrics (Prometheus 0.0.4 exposition & ASGI middleware)."""

import asyncio
import unittest

from oxi.metrics import (
    PROMETHEUS_CONTENT_TYPE,
    MetricsMiddleware,
    MetricsRegistry,
    mount_metrics,
)
from oxi.oxiapp import OxiApp
from oxi.server import create_standalone_server


async def _http_call(port: int, raw_req: bytes) -> tuple[int, str, str]:
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    writer.write(raw_req)
    await writer.drain()
    raw = await reader.read()
    writer.close()
    await writer.wait_closed()
    head, body = raw.split(b"\r\n\r\n", 1)
    head_str = head.decode("latin-1")
    status = int(head_str.splitlines()[0].split(" ")[1])
    return status, head_str, body.decode("utf-8")


class TestPrometheusMetrics(unittest.TestCase):
    def test_primitives_and_label_escaping(self):
        reg = MetricsRegistry(include_process_metrics=False)
        c = reg.counter("demo_jobs_total", "Jobs processed\nline2", label_names=("queue",))
        c.inc(queue='main "1"')
        c.inc(2, queue='main "1"')
        with self.assertRaises(ValueError):
            c.inc(-1, queue="x")

        g = reg.gauge("demo_workers", "Active workers")
        g.set(5)
        g.dec(2)
        self.assertEqual(g.get(), 3.0)

        h = reg.histogram("demo_latency_seconds", "Latency", buckets=(0.05, 0.2))
        h.observe(0.02)
        h.observe(0.15)
        h.observe(0.5)

        out = reg.render_prometheus()
        self.assertIn("# HELP demo_jobs_total Jobs processed\\nline2", out)
        self.assertIn("# TYPE demo_jobs_total counter", out)
        self.assertIn('demo_jobs_total{queue="main \\"1\\""} 3', out)
        self.assertIn("demo_workers 3", out)
        self.assertIn('demo_latency_seconds_bucket{le="0.05"} 1', out)
        self.assertIn('demo_latency_seconds_bucket{le="0.2"} 2', out)
        self.assertIn('demo_latency_seconds_bucket{le="+Inf"} 3', out)
        self.assertIn("demo_latency_seconds_count 3", out)

    def test_mount_metrics_on_oxiapp_and_auth_token(self):
        async def _run():
            app = OxiApp("MetricsApp", session_backend="none")
            reg = mount_metrics(app, "/metrics", auth_token="scrape-secret")
            custom = reg.counter("custom_pings_total", "Custom pings")

            @app.get("/ping")
            async def ping():
                custom.inc()
                return "pong"

            srv = await create_standalone_server("127.0.0.1", 0, app, reuse_port=False)
            port = srv.sockets[0].getsockname()[1]

            async with srv:
                # 1. Generate normal traffic
                st, _, body = await _http_call(port, b"GET /ping HTTP/1.1\r\nHost: m\r\nConnection: close\r\n\r\n")
                self.assertEqual(st, 200)
                self.assertEqual(body, "pong")

                st404, _, _ = await _http_call(port, b"GET /missing HTTP/1.1\r\nHost: m\r\nConnection: close\r\n\r\n")
                self.assertEqual(st404, 404)

                # 2. Unauthenticated scrape rejected with 401
                st401, _, _ = await _http_call(port, b"GET /metrics HTTP/1.1\r\nHost: m\r\nConnection: close\r\n\r\n")
                self.assertEqual(st401, 401)

                # 3. Authenticated scrape returns valid Prometheus exposition
                st200, head, metrics_text = await _http_call(
                    port,
                    b"GET /metrics HTTP/1.1\r\nHost: m\r\nAuthorization: Bearer scrape-secret\r\nConnection: close\r\n\r\n",
                )
                self.assertEqual(st200, 200)
                self.assertIn(PROMETHEUS_CONTENT_TYPE, head)
                self.assertIn('oxi_http_requests_total{method="GET",status="200"} 1', metrics_text)
                self.assertIn('oxi_http_requests_total{method="GET",status="404"} 1', metrics_text)
                self.assertIn("oxi_http_request_duration_seconds_count 2", metrics_text)
                self.assertIn("custom_pings_total 1", metrics_text)
                self.assertIn("oxi_process_uptime_seconds", metrics_text)
                self.assertIn("oxi_build_info{version=", metrics_text)

        asyncio.run(_run())

    def test_standalone_metrics_middleware(self):
        async def _run():
            async def bare_asgi(scope, receive, send):
                await send({
                    "type": "http.response.start",
                    "status": 200,
                    "headers": [(b"content-type", b"text/plain"), (b"content-length", b"2")],
                })
                await send({"type": "http.response.body", "body": b"ok", "more_body": False})

            wrapped = MetricsMiddleware(bare_asgi, path="/prom")
            srv = await create_standalone_server("127.0.0.1", 0, wrapped, reuse_port=False)
            port = srv.sockets[0].getsockname()[1]

            async with srv:
                st, _, body = await _http_call(port, b"GET /hello HTTP/1.1\r\nHost: m\r\nConnection: close\r\n\r\n")
                self.assertEqual((st, body), (200, "ok"))

                st, _, mtext = await _http_call(port, b"GET /prom HTTP/1.1\r\nHost: m\r\nConnection: close\r\n\r\n")
                self.assertEqual(st, 200)
                self.assertIn('oxi_http_requests_total{method="GET",status="200"} 1', mtext)
                self.assertIn("oxi_http_response_bytes_total 2", mtext)

        asyncio.run(_run())


if __name__ == "__main__":
    unittest.main()
