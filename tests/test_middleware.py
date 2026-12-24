# -*- coding: utf-8 -*-
"""End-to-end tests for oxi.middleware (CORS, GZip, Security Headers, Rate Limiting)."""

import asyncio
import gzip
import unittest

from oxi.middleware import (
    enable_cors,
    enable_gzip,
    enable_rate_limit,
    enable_security_headers,
)
from oxi.oxiapp import OxiApp
from oxi.server import create_standalone_server


async def _http_call(port: int, raw_req: bytes) -> tuple[int, dict[str, str], bytes]:
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    writer.write(raw_req)
    await writer.drain()
    raw = await reader.read()
    writer.close()
    await writer.wait_closed()
    head, body = raw.split(b"\r\n\r\n", 1)
    lines = head.decode("latin-1").splitlines()
    status = int(lines[0].split(" ")[1])
    hdrs: dict[str, str] = {}
    for line in lines[1:]:
        if ":" in line:
            k, v = line.split(":", 1)
            hdrs[k.strip().lower()] = v.strip()
    return status, hdrs, body


class TestProductionMiddlewares(unittest.TestCase):
    def test_cors_gzip_security_and_rate_limit(self):
        async def _run():
            app = OxiApp("MWApp", session_backend="none")
            enable_cors(
                app,
                allow_origins=["https://app.example.com"],
                allow_credentials=True,
                expose_headers=["X-Custom"],
            )
            enable_gzip(app, minimum_size=100)
            enable_security_headers(
                app,
                content_security_policy="default-src 'self'",
            )
            enable_rate_limit(app, requests_per_window=3, window_seconds=0.35, exclude_paths=("/health",))

            @app.get("/big")
            async def big_payload():
                return "Oxi compression test payload! " * 30

            @app.get("/small")
            async def small_payload():
                return "tiny"

            @app.get("/health")
            async def health():
                return "ok"

            @app.sse("/events")
            async def events():
                yield "data: hello-sse\n\n"

            srv = await create_standalone_server("127.0.0.1", 0, app, reuse_port=False)
            port = srv.sockets[0].getsockname()[1]

            async with srv:
                # 1. CORS preflight allowed origin -> 204
                st, hdrs, _ = await _http_call(
                    port,
                    b"OPTIONS /big HTTP/1.1\r\nHost: api\r\nOrigin: https://app.example.com\r\n"
                    b"Access-Control-Request-Method: POST\r\nAccess-Control-Request-Headers: X-Token\r\n"
                    b"Connection: close\r\n\r\n",
                )
                self.assertEqual(st, 204)
                self.assertEqual(hdrs.get("access-control-allow-origin"), "https://app.example.com")
                self.assertEqual(hdrs.get("access-control-allow-credentials"), "true")
                self.assertEqual(hdrs.get("access-control-allow-headers"), "X-Token")

                # 2. CORS preflight disallowed origin -> 403
                st, _, _ = await _http_call(
                    port,
                    b"OPTIONS /big HTTP/1.1\r\nHost: api\r\nOrigin: https://evil.example\r\n"
                    b"Access-Control-Request-Method: GET\r\nConnection: close\r\n\r\n",
                )
                self.assertEqual(st, 403)

                # 3. GZip + CORS + Security headers (including HSTS via X-Forwarded-Proto: https)
                st, hdrs, body = await _http_call(
                    port,
                    b"GET /big HTTP/1.1\r\nHost: api\r\nOrigin: https://app.example.com\r\n"
                    b"Accept-Encoding: gzip\r\nX-Forwarded-Proto: https\r\nConnection: close\r\n\r\n",
                )
                self.assertEqual(st, 200)
                self.assertEqual(hdrs.get("content-encoding"), "gzip")
                self.assertEqual(gzip.decompress(body).decode("utf-8"), "Oxi compression test payload! " * 30)
                self.assertEqual(hdrs.get("access-control-allow-origin"), "https://app.example.com")
                self.assertEqual(hdrs.get("x-content-type-options"), "nosniff")
                self.assertEqual(hdrs.get("x-frame-options"), "SAMEORIGIN")
                self.assertEqual(hdrs.get("content-security-policy"), "default-src 'self'")
                self.assertIn("max-age=", hdrs.get("strict-transport-security", ""))
                self.assertEqual(hdrs.get("x-ratelimit-limit"), "3")
                self.assertEqual(hdrs.get("x-ratelimit-remaining"), "2")

                # Exhaust remaining 2 requests in window
                for expected_rem in ("1", "0"):
                    st_r, hdrs_r, _ = await _http_call(
                        port,
                        b"GET /small HTTP/1.1\r\nHost: api\r\nConnection: close\r\n\r\n",
                    )
                    self.assertEqual(st_r, 200)
                    self.assertEqual(hdrs_r.get("x-ratelimit-remaining"), expected_rem)

                # 4. 4th request within window -> 429 Too Many Requests + Retry-After
                st429, hdrs429, _ = await _http_call(
                    port,
                    b"GET /small HTTP/1.1\r\nHost: api\r\nConnection: close\r\n\r\n",
                )
                self.assertEqual(st429, 429)
                self.assertIn("retry-after", hdrs429)

                # 5. Excluded path (/health) bypasses rate limit
                st_h, _, body_h = await _http_call(
                    port,
                    b"GET /health HTTP/1.1\r\nHost: api\r\nConnection: close\r\n\r\n",
                )
                self.assertEqual((st_h, body_h), (200, b"ok"))

                # 6. Wait for window reset -> requests succeed again; small response NOT gzipped; SSE NOT gzipped
                await asyncio.sleep(0.4)
                st, hdrs, body = await _http_call(
                    port,
                    b"GET /small HTTP/1.1\r\nHost: api\r\nAccept-Encoding: gzip\r\nConnection: close\r\n\r\n",
                )
                self.assertEqual((st, body), (200, b"tiny"))
                self.assertNotIn("content-encoding", hdrs)
                self.assertNotIn("strict-transport-security", hdrs)  # plain HTTP -> no HSTS

                st, hdrs, body = await _http_call(
                    port,
                    b"GET /events HTTP/1.1\r\nHost: api\r\nAccept-Encoding: gzip\r\nConnection: close\r\n\r\n",
                )
                self.assertEqual(st, 200)
                self.assertNotIn("content-encoding", hdrs)
                self.assertIn(b"data: hello-sse", body)

        asyncio.run(_run())


if __name__ == "__main__":
    unittest.main()
