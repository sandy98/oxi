# -*- coding: utf-8 -*-
"""End-to-end tests for oxi.proxy (HTTP, SSE, WebSockets, load balancing, 502/504)."""

import asyncio
import base64
import json
import os
import struct
import unittest

from oxi.oxiapp import OxiApp
from oxi.proxy import ProxyRouter, ReverseProxyApp, mount_proxy
from oxi.server import create_standalone_server
from oxi.tina.websocket import WebSocket, WSDisconnection


def _ws_encode_client_text(text: str) -> bytes:
    payload = text.encode("utf-8")
    mask = b"\xaa\xbb\xcc\xdd"
    header = bytearray([0x81])
    n = len(payload)
    if n < 126:
        header.append(0x80 | n)
    else:
        header.append(0x80 | 126)
        header.extend(struct.pack("!H", n))
    header.extend(mask)
    return bytes(header) + bytes(b ^ mask[i & 3] for i, b in enumerate(payload))


async def _http_call(port: int, raw_req: bytes) -> tuple[int, str, bytes]:
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    writer.write(raw_req)
    await writer.drain()
    raw = await reader.read()
    writer.close()
    await writer.wait_closed()
    head, body = raw.split(b"\r\n\r\n", 1)
    head_str = head.decode("latin-1")
    status = int(head_str.splitlines()[0].split(" ")[1])
    return status, head_str, body


class TestReverseProxy(unittest.TestCase):
    def test_http_sse_websocket_and_headers(self):
        async def _run():
            # Upstream OxiApp
            upstream = OxiApp("Upstream", session_backend="memory")

            @upstream.get("/inspect", content_type="application/json")
            async def inspect_req():
                hdrs = {k.decode("latin-1"): v.decode("latin-1") for k, v in upstream.scope.get("headers", [])}
                return json.dumps({
                    "path": upstream.scope.get("path"),
                    "qs": upstream.scope.get("query_string", b"").decode("latin-1"),
                    "xff": hdrs.get("x-forwarded-for"),
                    "proto": hdrs.get("x-forwarded-proto"),
                    "fhost": hdrs.get("x-forwarded-host"),
                    "via": hdrs.get("via"),
                    "extra": hdrs.get("x-proxy-tag"),
                })

            @upstream.post("/echo", content_type="application/json")
            async def echo_post():
                return json.dumps({"echo": upstream.form.get("msg")})

            @upstream.sse("/stream")
            async def sse_stream():
                for i in range(2):
                    yield f"data: tick-{i}\n\n"

            @upstream.websocket("/ws")
            async def ws_echo(ws: WebSocket):
                await ws.accept()
                try:
                    msg = await ws.receive_text()
                    await ws.send_text(f"proxied:{msg}")
                except WSDisconnection:
                    pass

            up_srv = await create_standalone_server("127.0.0.1", 0, upstream, reuse_port=False)
            up_port = up_srv.sockets[0].getsockname()[1]

            proxy = ReverseProxyApp(
                f"http://127.0.0.1:{up_port}",
                strip_prefix="/api",
                extra_headers={"X-Proxy-Tag": "oxi-edge"},
            )
            px_srv = await create_standalone_server("127.0.0.1", 0, proxy, reuse_port=False)
            px_port = px_srv.sockets[0].getsockname()[1]

            async with up_srv, px_srv:
                # 1. GET with strip_prefix, query string & forwarded headers
                st, _, body = await _http_call(
                    px_port,
                    b"GET /api/inspect?foo=bar HTTP/1.1\r\nHost: edge.local\r\nConnection: close\r\n\r\n",
                )
                self.assertEqual(st, 200)
                info = json.loads(body.decode("utf-8"))
                self.assertEqual(info["path"], "/inspect")
                self.assertEqual(info["qs"], "foo=bar")
                self.assertEqual(info["proto"], "http")
                self.assertEqual(info["fhost"], "edge.local")
                self.assertIn("127.0.0.1", info["xff"])
                self.assertEqual(info["via"], "1.1 oxi")
                self.assertEqual(info["extra"], "oxi-edge")

                # 2. POST JSON body forwarding
                payload = json.dumps({"msg": "through-proxy"}).encode("utf-8")
                st, _, body = await _http_call(
                    px_port,
                    b"POST /api/echo HTTP/1.1\r\nHost: edge.local\r\nContent-Type: application/json\r\n"
                    + f"Content-Length: {len(payload)}\r\nConnection: close\r\n\r\n".encode()
                    + payload,
                )
                self.assertEqual(st, 200)
                self.assertEqual(json.loads(body.decode("utf-8")), {"echo": "through-proxy"})

                # 3. SSE streaming pass-through
                st, _, body = await _http_call(
                    px_port,
                    b"GET /api/stream HTTP/1.1\r\nHost: edge.local\r\nConnection: close\r\n\r\n",
                )
                self.assertEqual(st, 200)
                self.assertIn(b"data: tick-0", body)
                self.assertIn(b"data: tick-1", body)

                # 4. WebSocket tunneling through ReverseProxyApp
                reader, writer = await asyncio.open_connection("127.0.0.1", px_port)
                ws_key = base64.b64encode(os.urandom(16)).decode("ascii")
                writer.write(
                    b"GET /api/ws HTTP/1.1\r\nHost: edge.local\r\nUpgrade: websocket\r\n"
                    b"Connection: Upgrade\r\n"
                    + f"Sec-WebSocket-Key: {ws_key}\r\nSec-WebSocket-Version: 13\r\n\r\n".encode()
                )
                await writer.drain()
                resp_head = await reader.readuntil(b"\r\n\r\n")
                self.assertIn(b"101", resp_head.splitlines()[0])

                writer.write(_ws_encode_client_text("hello-ws"))
                await writer.drain()
                hdr = await reader.readexactly(2)
                plen = hdr[1] & 0x7F
                msg = await reader.readexactly(plen)
                self.assertEqual(msg.decode("utf-8"), "proxied:hello-ws")
                writer.close()
                await writer.wait_closed()

        asyncio.run(_run())

    def test_router_round_robin_and_502_504(self):
        async def _run():
            up1 = OxiApp("Up1", session_backend="memory")
            up2 = OxiApp("Up2", session_backend="memory")

            @up1.get("/who")
            async def who1():
                return "node-1"

            @up2.get("/who")
            async def who2():
                return "node-2"

            @up1.get("/slow")
            async def slow():
                await asyncio.sleep(1.0)
                return "too-late"

            s1 = await create_standalone_server("127.0.0.1", 0, up1, reuse_port=False)
            s2 = await create_standalone_server("127.0.0.1", 0, up2, reuse_port=False)
            p1 = s1.sockets[0].getsockname()[1]
            p2 = s2.sockets[0].getsockname()[1]

            router = ProxyRouter(
                {
                    "/pool": [f"http://127.0.0.1:{p1}", f"http://127.0.0.1:{p2}"],
                    "/slow-ep": ReverseProxyApp(f"http://127.0.0.1:{p1}", strip_prefix="/slow-ep", timeout=0.15),
                    "/dead": "http://127.0.0.1:1",
                },
                strip_prefix=True,
            )
            r_srv = await create_standalone_server("127.0.0.1", 0, router, reuse_port=False)
            r_port = r_srv.sockets[0].getsockname()[1]

            async with s1, s2, r_srv:
                # Round-robin alternates between node-1 and node-2
                _, _, b1 = await _http_call(r_port, b"GET /pool/who HTTP/1.1\r\nHost: gw\r\nConnection: close\r\n\r\n")
                _, _, b2 = await _http_call(r_port, b"GET /pool/who HTTP/1.1\r\nHost: gw\r\nConnection: close\r\n\r\n")
                self.assertEqual({b1.decode(), b2.decode()}, {"node-1", "node-2"})

                # Unmatched prefix -> 404
                st404, _, _ = await _http_call(r_port, b"GET /unknown HTTP/1.1\r\nHost: gw\r\nConnection: close\r\n\r\n")
                self.assertEqual(st404, 404)

                # Unreachable upstream -> 502 Bad Gateway
                st502, _, _ = await _http_call(r_port, b"GET /dead/x HTTP/1.1\r\nHost: gw\r\nConnection: close\r\n\r\n")
                self.assertEqual(st502, 502)

                # Slow upstream -> 504 Gateway Timeout
                st504, _, _ = await _http_call(r_port, b"GET /slow-ep/slow HTTP/1.1\r\nHost: gw\r\nConnection: close\r\n\r\n")
                self.assertEqual(st504, 504)

        asyncio.run(_run())

    def test_mount_proxy_on_oxiapp(self):
        async def _run():
            upstream = OxiApp("Backend", session_backend="memory")

            @upstream.get("/items/<item_id:int>")
            async def get_item(item_id: int):
                return f"item:{item_id}"

            gateway = OxiApp("Gateway", session_backend="memory")

            @gateway.get("/local")
            async def local_route():
                return "local-ok"

            up_srv = await create_standalone_server("127.0.0.1", 0, upstream, reuse_port=False)
            up_port = up_srv.sockets[0].getsockname()[1]

            mount_proxy(gateway, "/backend", f"http://127.0.0.1:{up_port}")

            gw_srv = await create_standalone_server("127.0.0.1", 0, gateway, reuse_port=False)
            gw_port = gw_srv.sockets[0].getsockname()[1]

            async with up_srv, gw_srv:
                st, _, body = await _http_call(gw_port, b"GET /local HTTP/1.1\r\nHost: gw\r\nConnection: close\r\n\r\n")
                self.assertEqual(st, 200)
                self.assertEqual(body, b"local-ok")

                st, _, body = await _http_call(gw_port, b"GET /backend/items/42 HTTP/1.1\r\nHost: gw\r\nConnection: close\r\n\r\n")
                self.assertEqual(st, 200)
                self.assertEqual(body, b"item:42")

        asyncio.run(_run())


if __name__ == "__main__":
    unittest.main()
