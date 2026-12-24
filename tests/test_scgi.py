# -*- coding: utf-8 -*-
"""End-to-end tests for oxi.scgi (SCGI 1.0 over TCP & Unix sockets, mount_scgi, 502/504)."""

import asyncio
import json
import os
import tempfile
import unittest

from oxi.oxiapp import OxiApp
from oxi.scgi import SCGIApp, build_scgi_headers, encode_netstring, mount_scgi, parse_cgi_response_head
from oxi.server import create_standalone_server


async def _read_scgi_request(reader: asyncio.StreamReader) -> tuple[list[tuple[str, str]], bytes]:
    """Read an SCGI 1.0 netstring header block + exact CONTENT_LENGTH body."""
    len_buf = bytearray()
    while True:
        ch = await reader.readexactly(1)
        if ch == b":":
            break
        len_buf.extend(ch)
    hdr_len = int(len_buf.decode("ascii"))
    raw_hdrs = await reader.readexactly(hdr_len)
    comma = await reader.readexactly(1)
    if comma != b",":
        raise ValueError(f"Expected netstring comma, got {comma!r}")

    parts = raw_hdrs.split(b"\x00")
    pairs: list[tuple[str, str]] = []
    for i in range(0, len(parts) - 1, 2):
        pairs.append((parts[i].decode("latin-1"), parts[i + 1].decode("latin-1")))
    env = dict(pairs)
    clen = int(env.get("CONTENT_LENGTH", "0"))
    body = await reader.readexactly(clen) if clen > 0 else b""
    return pairs, body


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


class TestSCGI(unittest.TestCase):
    def test_netstring_headers_and_cgi_parser(self):
        self.assertEqual(encode_netstring(b"hello"), b"5:hello,")
        scope = {
            "type": "http",
            "method": "POST",
            "path": "/scgi/items",
            "query_string": b"a=1",
            "http_version": "1.1",
            "scheme": "https",
            "client": ("10.0.0.5", 54321),
            "server": ("example.com", 443),
            "headers": [
                (b"content-type", b"application/json"),
                (b"x-custom", b"oxi"),
                (b"cookie", b"a=1"),
                (b"cookie", b"b=2"),
            ],
        }
        ns = build_scgi_headers(scope, 12, script_name="/scgi", path_info="/items", extra_params={"APP_ENV": "prod"})
        # First header must be CONTENT_LENGTH, second must be SCGI=1
        colon = ns.index(b":")
        payload = ns[colon + 1 : -1]
        tokens = payload.split(b"\x00")
        self.assertEqual(tokens[0], b"CONTENT_LENGTH")
        self.assertEqual(tokens[1], b"12")
        self.assertEqual(tokens[2], b"SCGI")
        self.assertEqual(tokens[3], b"1")
        self.assertIn(b"HTTPS\x00on\x00", payload)
        self.assertIn(b"HTTP_COOKIE\x00a=1; b=2\x00", payload)
        self.assertIn(b"APP_ENV\x00prod\x00", payload)

        status, hdrs = parse_cgi_response_head(
            b"Status: 201 Created\r\nContent-Type: application/json\r\nSet-Cookie: a=1\r\nSet-Cookie: b=2"
        )
        self.assertEqual(status, 201)
        self.assertEqual(hdrs.count((b"set-cookie", b"a=1")), 1)
        self.assertEqual(hdrs.count((b"set-cookie", b"b=2")), 1)

    def test_tcp_scgi_and_mount_and_errors(self):
        async def _run():
            async def scgi_backend(reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
                try:
                    pairs, body = await _read_scgi_request(reader)
                    env = dict(pairs)
                    if env.get("PATH_INFO") == "/slow":
                        await asyncio.sleep(1.0)
                    payload = json.dumps({
                        "first_key": pairs[0][0],
                        "scgi": env.get("SCGI"),
                        "method": env.get("REQUEST_METHOD"),
                        "script_name": env.get("SCRIPT_NAME"),
                        "path_info": env.get("PATH_INFO"),
                        "qs": env.get("QUERY_STRING"),
                        "x_tag": env.get("HTTP_X_TAG"),
                        "body": body.decode("utf-8"),
                    }).encode("utf-8")
                    writer.write(
                        b"Status: 201 Created\r\n"
                        b"Content-Type: application/json\r\n"
                        b"Set-Cookie: c1=v1\r\n"
                        b"Set-Cookie: c2=v2\r\n\r\n"
                        + payload
                    )
                    await writer.drain()
                finally:
                    writer.close()
                    await writer.wait_closed()

            backend_srv = await asyncio.start_server(scgi_backend, "127.0.0.1", 0)
            backend_port = backend_srv.sockets[0].getsockname()[1]

            gateway = OxiApp("SCGI Gateway", session_backend="memory")

            @gateway.get("/local")
            async def local_ok():
                return "local-ok"

            mount_scgi(gateway, "/scgi", f"127.0.0.1:{backend_port}")
            mount_scgi(gateway, "/slow-scgi", f"127.0.0.1:{backend_port}", timeout=0.15)
            mount_scgi(gateway, "/dead-scgi", "127.0.0.1:1")

            gw_srv = await create_standalone_server("127.0.0.1", 0, gateway, reuse_port=False)
            gw_port = gw_srv.sockets[0].getsockname()[1]

            async with backend_srv, gw_srv:
                # 1. Local route still works
                st, _, body = await _http_call(gw_port, b"GET /local HTTP/1.1\r\nHost: gw\r\nConnection: close\r\n\r\n")
                self.assertEqual(st, 200)
                self.assertEqual(body, b"local-ok")

                # 2. POST to mounted SCGI backend
                req_body = b'{"msg":"hello-scgi"}'
                st, head, body = await _http_call(
                    gw_port,
                    b"POST /scgi/echo?x=9 HTTP/1.1\r\nHost: gw\r\nX-Tag: edge\r\n"
                    b"Content-Type: application/json\r\n"
                    + f"Content-Length: {len(req_body)}\r\nConnection: close\r\n\r\n".encode()
                    + req_body,
                )
                self.assertEqual(st, 201)
                self.assertIn("c1=v1", head)
                self.assertIn("c2=v2", head)
                data = json.loads(body.decode("utf-8"))
                self.assertEqual(data["first_key"], "CONTENT_LENGTH")
                self.assertEqual(data["scgi"], "1")
                self.assertEqual(data["method"], "POST")
                self.assertEqual(data["script_name"], "/scgi")
                self.assertEqual(data["path_info"], "/echo")
                self.assertEqual(data["qs"], "x=9")
                self.assertEqual(data["x_tag"], "edge")
                self.assertEqual(data["body"], '{"msg":"hello-scgi"}')

                # 3. 502 Bad Gateway on dead backend
                st502, _, _ = await _http_call(gw_port, b"GET /dead-scgi/x HTTP/1.1\r\nHost: gw\r\nConnection: close\r\n\r\n")
                self.assertEqual(st502, 502)

                # 4. 504 Gateway Timeout on slow backend
                st504, _, _ = await _http_call(gw_port, b"GET /slow-scgi/slow HTTP/1.1\r\nHost: gw\r\nConnection: close\r\n\r\n")
                self.assertEqual(st504, 504)

        asyncio.run(_run())

    def test_unix_socket_scgi(self):
        async def _run():
            with tempfile.TemporaryDirectory() as tmpdir:
                sock_path = os.path.join(tmpdir, "test_scgi.sock")

                async def unix_backend(reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
                    try:
                        pairs, _ = await _read_scgi_request(reader)
                        env = dict(pairs)
                        writer.write(b"Content-Type: text/plain\n\nunix:" + env.get("PATH_INFO", "").encode())
                        await writer.drain()
                    finally:
                        writer.close()
                        await writer.wait_closed()

                u_srv = await asyncio.start_unix_server(unix_backend, path=sock_path)
                scgi_app = SCGIApp(f"unix://{sock_path}")
                http_srv = await create_standalone_server("127.0.0.1", 0, scgi_app, reuse_port=False)
                port = http_srv.sockets[0].getsockname()[1]

                async with u_srv, http_srv:
                    st, _, body = await _http_call(port, b"GET /hello/unix HTTP/1.1\r\nHost: gw\r\nConnection: close\r\n\r\n")
                    self.assertEqual(st, 200)
                    self.assertEqual(body, b"unix:/hello/unix")

        asyncio.run(_run())


if __name__ == "__main__":
    unittest.main()
