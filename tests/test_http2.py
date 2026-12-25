# -*- coding: utf-8 -*-
"""End-to-end tests for zero-dependency RFC 9113 HTTP/2 (h2 & h2c) and RFC 7541 HPACK."""

import asyncio
import json
import os
import shutil
import socket
import ssl
import struct
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from oxi.http2 import (
    FLAG_ACK,
    FLAG_END_HEADERS,
    FLAG_END_STREAM,
    FRAME_DATA,
    FRAME_HEADERS,
    FRAME_PING,
    FRAME_SETTINGS,
    HPACKDecoder,
    HPACKEncoder,
    HTTP2_PREFACE,
    build_frame,
    build_settings_frame,
    huffman_decode,
)
from oxi.oxiapp import OxiApp
from oxi.server import create_standalone_server
from oxi.tls import build_ssl_context, generate_self_signed_cert


async def _read_h2_frame(reader: asyncio.StreamReader) -> tuple[int, int, int, bytes]:
    hdr = await reader.readexactly(9)
    length = (hdr[0] << 16) | (hdr[1] << 8) | hdr[2]
    ftype = hdr[3]
    flags = hdr[4]
    sid = struct.unpack("!I", hdr[5:9])[0] & 0x7FFFFFFF
    payload = await reader.readexactly(length) if length else b""
    return ftype, flags, sid, payload


class TestHTTP2AndHPACK(unittest.TestCase):
    def test_hpack_huffman_and_dynamic_table(self):
        # RFC 7541 C.4.1 vector: "www.example.com" Huffman encoded
        huff_example = bytes.fromhex("f1e3c2e5f23a6ba0ab90f4ff")
        self.assertEqual(huffman_decode(huff_example), b"www.example.com")

        # Round-trip encoder -> decoder
        enc = HPACKEncoder()
        dec = HPACKDecoder()
        raw = [
            (b":status", b"200"),
            (b"content-type", b"application/json"),
            (b"x-oxi-engine", b"http2"),
        ]
        self.assertEqual(dec.decode(enc.encode(raw)), raw)

        # Dynamic table incremental indexing (0x40 = literal with incremental indexing, new name)
        # Name "x-custom" (len 8), value "val1" (len 4), followed by indexed lookup 62 (0x80 | 62 = 0xbe)
        block = b"\x40\x08x-custom\x04val1\xbe"
        decoded = dec.decode(block)
        self.assertEqual(decoded, [(b"x-custom", b"val1"), (b"x-custom", b"val1")])

    def test_h2c_multiplexed_streams_and_ping(self):
        async def _run():
            app = OxiApp("H2CTest", session_backend="memory")

            @app.get("/hello", content_type="application/json")
            async def hello():
                return json.dumps({
                    "http_version": app.scope.get("http_version"),
                    "scheme": app.scope.get("scheme"),
                    "msg": "hi-h2c",
                })

            @app.post("/echo", content_type="application/json")
            async def echo():
                return json.dumps({
                    "http_version": app.scope.get("http_version"),
                    "got": app.form.get("text"),
                })

            server = await create_standalone_server("127.0.0.1", 0, app, reuse_port=False)
            port = server.sockets[0].getsockname()[1]

            async with server:
                reader, writer = await asyncio.open_connection("127.0.0.1", port)
                enc = HPACKEncoder()
                dec = HPACKDecoder()

                # Send preface + client SETTINGS + PING + two multiplexed requests (stream 1 & stream 3)
                writer.write(HTTP2_PREFACE)
                writer.write(build_settings_frame({}))
                writer.write(build_frame(FRAME_PING, 0, 0, b"12345678"))

                h1 = enc.encode([
                    (b":method", b"GET"),
                    (b":path", b"/hello"),
                    (b":scheme", b"http"),
                    (b":authority", f"127.0.0.1:{port}".encode()),
                ])
                writer.write(build_frame(FRAME_HEADERS, FLAG_END_HEADERS | FLAG_END_STREAM, 1, h1))

                body3 = json.dumps({"text": "multiplexed!"}).encode("utf-8")
                h3 = enc.encode([
                    (b":method", b"POST"),
                    (b":path", b"/echo"),
                    (b":scheme", b"http"),
                    (b":authority", f"127.0.0.1:{port}".encode()),
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body3)).encode()),
                ])
                writer.write(build_frame(FRAME_HEADERS, FLAG_END_HEADERS, 3, h3))
                writer.write(build_frame(FRAME_DATA, FLAG_END_STREAM, 3, body3))
                await writer.drain()

                got_ping_ack = False
                stream_headers: dict[int, list[tuple[bytes, bytes]]] = {}
                stream_bodies: dict[int, bytearray] = {1: bytearray(), 3: bytearray()}
                done_streams: set[int] = set()

                while not (got_ping_ack and done_streams == {1, 3}):
                    ftype, flags, sid, payload = await asyncio.wait_for(_read_h2_frame(reader), timeout=3.0)
                    if ftype == FRAME_PING and (flags & FLAG_ACK):
                        self.assertEqual(payload, b"12345678")
                        got_ping_ack = True
                    elif ftype == FRAME_HEADERS:
                        stream_headers[sid] = dec.decode(payload)
                        if flags & FLAG_END_STREAM:
                            done_streams.add(sid)
                    elif ftype == FRAME_DATA:
                        stream_bodies[sid].extend(payload)
                        if flags & FLAG_END_STREAM:
                            done_streams.add(sid)

                writer.close()
                await writer.wait_closed()

                self.assertIn((b":status", b"200"), stream_headers[1])
                self.assertIn((b":status", b"200"), stream_headers[3])
                d1 = json.loads(stream_bodies[1].decode("utf-8"))
                d3 = json.loads(stream_bodies[3].decode("utf-8"))
                self.assertEqual(d1["http_version"], "2")
                self.assertEqual(d1["msg"], "hi-h2c")
                self.assertEqual(d3["http_version"], "2")
                self.assertEqual(d3["got"], "multiplexed!")

        asyncio.run(_run())

    def test_h2_over_tls_alpn_and_curl(self):
        async def _run():
            with tempfile.TemporaryDirectory() as td:
                cert_path, key_path = generate_self_signed_cert(
                    Path(td) / "cert.pem", Path(td) / "key.pem", common_name="localhost"
                )
                server_ctx = build_ssl_context(cert_path, key_path)  # defaults to ALPN ("h2", "http/1.1")

                app = OxiApp("H2TLSTest", session_backend="memory")

                @app.get("/h2", content_type="application/json")
                async def h2_info():
                    return json.dumps({
                        "http_version": app.scope.get("http_version"),
                        "scheme": app.scope.get("scheme"),
                    })

                server = await create_standalone_server(
                    "127.0.0.1", 0, app, ssl_context=server_ctx, reuse_port=False
                )
                port = server.sockets[0].getsockname()[1]

                async with server:
                    # 1. Verify ALPN negotiates "h2" with Python ssl client
                    client_ctx = ssl.create_default_context(cafile=str(cert_path))
                    client_ctx.set_alpn_protocols(["h2", "http/1.1"])
                    reader, writer = await asyncio.open_connection(
                        "127.0.0.1", port, ssl=client_ctx, server_hostname="localhost"
                    )
                    ssl_obj = writer.get_extra_info("ssl_object")
                    self.assertEqual(ssl_obj.selected_alpn_protocol(), "h2")

                    enc = HPACKEncoder()
                    dec = HPACKDecoder()
                    writer.write(HTTP2_PREFACE + build_settings_frame({}))
                    hdr_blk = enc.encode([
                        (b":method", b"GET"),
                        (b":path", b"/h2"),
                        (b":scheme", b"https"),
                        (b":authority", f"localhost:{port}".encode()),
                    ])
                    writer.write(build_frame(FRAME_HEADERS, FLAG_END_HEADERS | FLAG_END_STREAM, 1, hdr_blk))
                    await writer.drain()

                    body = bytearray()
                    while True:
                        ftype, flags, sid, payload = await asyncio.wait_for(_read_h2_frame(reader), timeout=3.0)
                        if ftype == FRAME_HEADERS and sid == 1:
                            hdrs = dec.decode(payload)
                            self.assertIn((b":status", b"200"), hdrs)
                        elif ftype == FRAME_DATA and sid == 1:
                            body.extend(payload)
                            if flags & FLAG_END_STREAM:
                                break
                    writer.close()
                    await writer.wait_closed()
                    data = json.loads(body.decode("utf-8"))
                    self.assertEqual(data, {"http_version": "2", "scheme": "https"})

                    # 2. If curl supports nghttp2, verify real curl --http2 against OxiServer
                    if shutil.which("curl"):
                        ver = subprocess.run(["curl", "--version"], capture_output=True, text=True)
                        if "HTTP2" in ver.stdout or "nghttp2" in ver.stdout:
                            proc = await asyncio.create_subprocess_exec(
                                "curl", "-sS", "--noproxy", "*", "--http2", "--cacert", str(cert_path),
                                "--resolve", f"localhost:{port}:127.0.0.1",
                                f"https://localhost:{port}/h2",
                                stdout=asyncio.subprocess.PIPE,
                                stderr=asyncio.subprocess.PIPE,
                            )
                            out, err = await asyncio.wait_for(proc.communicate(), timeout=5.0)
                            self.assertEqual(proc.returncode, 0, err.decode())
                            self.assertEqual(json.loads(out.decode()), {"http_version": "2", "scheme": "https"})

        asyncio.run(_run())


if __name__ == "__main__":
    unittest.main()
