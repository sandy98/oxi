# -*- coding: utf-8 -*-
"""End-to-end tests for oxi.fcgi (FastCGI 1.0 over TCP & Unix sockets, PHP-FPM params, 502/504)."""

import asyncio
import json
import os
import struct
import tempfile
import unittest

from oxi.fcgi import (
    FCGI_BEGIN_REQUEST,
    FCGI_END_REQUEST,
    FCGI_PARAMS,
    FCGI_STDERR,
    FCGI_STDIN,
    FCGI_STDOUT,
    FastCGIApp,
    decode_nv_pairs,
    encode_nv_pair,
    encode_record,
    encode_stream_records,
    mount_fcgi,
    read_record,
)
from oxi.oxiapp import OxiApp
from oxi.server import create_standalone_server


async def _read_fcgi_request(reader: asyncio.StreamReader) -> tuple[int, dict[str, str], bytes]:
    req_id = 0
    params_buf = bytearray()
    stdin_buf = bytearray()
    while True:
        rec = await read_record(reader)
        if rec is None:
            break
        rtype, rid, content = rec
        if rtype == FCGI_BEGIN_REQUEST:
            req_id = rid
        elif rtype == FCGI_PARAMS:
            params_buf.extend(content)
        elif rtype == FCGI_STDIN:
            if not content:
                break
            stdin_buf.extend(content)
    pairs = decode_nv_pairs(bytes(params_buf))
    env = {k.decode("latin-1"): v.decode("latin-1") for k, v in pairs}
    return req_id, env, bytes(stdin_buf)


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


class TestFastCGI(unittest.TestCase):
    def test_nv_pair_1byte_and_4byte_codec(self):
        short_val = b"hello"
        long_val = b"x" * 200  # > 127 bytes -> 4-byte length prefix
        encoded = encode_nv_pair(b"SHORT", short_val) + encode_nv_pair(b"LONG_KEY", long_val)
        decoded = decode_nv_pairs(encoded)
        self.assertEqual(decoded, [(b"SHORT", short_val), (b"LONG_KEY", long_val)])

    def test_tcp_fcgi_mount_large_body_stderr_and_errors(self):
        async def _run():
            async def fcgi_backend(reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
                try:
                    req_id, env, stdin_data = await _read_fcgi_request(reader)
                    if env.get("PATH_INFO") == "/slow":
                        await asyncio.sleep(1.0)
                    payload = json.dumps({
                        "method": env.get("REQUEST_METHOD"),
                        "script_name": env.get("SCRIPT_NAME"),
                        "path_info": env.get("PATH_INFO"),
                        "script_filename": env.get("SCRIPT_FILENAME"),
                        "redirect_status": env.get("REDIRECT_STATUS"),
                        "qs": env.get("QUERY_STRING"),
                        "x_hdr": env.get("HTTP_X_DEMO"),
                        "body_len": len(stdin_data),
                        "body_prefix": stdin_data[:12].decode("utf-8", errors="replace"),
                    }).encode("utf-8")
                    raw_stdout = (
                        b"Status: 201 Created\r\n"
                        b"Content-Type: application/json\r\n"
                        b"Set-Cookie: f1=a\r\n"
                        b"Set-Cookie: f2=b\r\n\r\n"
                        + payload
                    )
                    # Emit STDERR alongside chunked STDOUT + END_REQUEST
                    writer.write(
                        encode_stream_records(FCGI_STDERR, req_id, b"php-fpm notice: ok\n")
                        + encode_stream_records(FCGI_STDOUT, req_id, raw_stdout)
                        + encode_record(FCGI_END_REQUEST, req_id, struct.pack("!IB3x", 0, 0))
                    )
                    await writer.drain()
                finally:
                    writer.close()
                    await writer.wait_closed()

            backend_srv = await asyncio.start_server(fcgi_backend, "127.0.0.1", 0)
            backend_port = backend_srv.sockets[0].getsockname()[1]

            with tempfile.TemporaryDirectory() as docroot:
                gateway = OxiApp("FCGI Gateway", session_backend="memory")

                @gateway.get("/local")
                async def local_ok():
                    return "local-ok"

                mount_fcgi(gateway, "/php", f"127.0.0.1:{backend_port}", document_root=docroot)
                mount_fcgi(gateway, "/slow-fcgi", f"127.0.0.1:{backend_port}", timeout=0.15)
                mount_fcgi(gateway, "/dead-fcgi", "127.0.0.1:1")

                gw_srv = await create_standalone_server("127.0.0.1", 0, gateway, reuse_port=False)
                gw_port = gw_srv.sockets[0].getsockname()[1]

                async with backend_srv, gw_srv:
                    # 1. Local route unaffected
                    st, _, body = await _http_call(gw_port, b"GET /local HTTP/1.1\r\nHost: gw\r\nConnection: close\r\n\r\n")
                    self.assertEqual(st, 200)
                    self.assertEqual(body, b"local-ok")

                    # 2. Large (> 64 KiB) POST body forces multi-record FCGI_STDIN chunking
                    big_body = b"OXI-FCGI-OK!" + (b"Z" * 70000)
                    st, head, body = await _http_call(
                        gw_port,
                        b"POST /php/info.php?k=v HTTP/1.1\r\nHost: gw\r\nX-Demo: yes\r\n"
                        b"Content-Type: application/octet-stream\r\n"
                        + f"Content-Length: {len(big_body)}\r\nConnection: close\r\n\r\n".encode()
                        + big_body,
                    )
                    self.assertEqual(st, 201)
                    self.assertIn("f1=a", head)
                    self.assertIn("f2=b", head)
                    data = json.loads(body.decode("utf-8"))
                    self.assertEqual(data["method"], "POST")
                    self.assertEqual(data["script_name"], "/php")
                    self.assertEqual(data["path_info"], "/info.php")
                    self.assertEqual(data["script_filename"], os.path.join(os.path.abspath(docroot), "info.php"))
                    self.assertEqual(data["redirect_status"], "200")
                    self.assertEqual(data["qs"], "k=v")
                    self.assertEqual(data["x_hdr"], "yes")
                    self.assertEqual(data["body_len"], len(big_body))
                    self.assertEqual(data["body_prefix"], "OXI-FCGI-OK!")

                    # 3. 502 Bad Gateway on dead backend
                    st502, _, _ = await _http_call(gw_port, b"GET /dead-fcgi/x HTTP/1.1\r\nHost: gw\r\nConnection: close\r\n\r\n")
                    self.assertEqual(st502, 502)

                    # 4. 504 Gateway Timeout on slow backend
                    st504, _, _ = await _http_call(gw_port, b"GET /slow-fcgi/slow HTTP/1.1\r\nHost: gw\r\nConnection: close\r\n\r\n")
                    self.assertEqual(st504, 504)

        asyncio.run(_run())

    def test_unix_socket_fcgi(self):
        async def _run():
            with tempfile.TemporaryDirectory() as tmpdir:
                sock_path = os.path.join(tmpdir, "php-fpm.sock")

                async def unix_backend(reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
                    try:
                        req_id, env, _ = await _read_fcgi_request(reader)
                        out = f"Content-Type: text/plain\n\nfcgi-unix:{env.get('SCRIPT_FILENAME')}".encode()
                        writer.write(
                            encode_stream_records(FCGI_STDOUT, req_id, out)
                            + encode_record(FCGI_END_REQUEST, req_id, struct.pack("!IB3x", 0, 0))
                        )
                        await writer.drain()
                    finally:
                        writer.close()
                        await writer.wait_closed()

                u_srv = await asyncio.start_unix_server(unix_backend, path=sock_path)
                fcgi_app = FastCGIApp(f"unix://{sock_path}", script_filename="/var/www/index.php")
                http_srv = await create_standalone_server("127.0.0.1", 0, fcgi_app, reuse_port=False)
                port = http_srv.sockets[0].getsockname()[1]

                async with u_srv, http_srv:
                    st, _, body = await _http_call(port, b"GET / HTTP/1.1\r\nHost: gw\r\nConnection: close\r\n\r\n")
                    self.assertEqual(st, 200)
                    self.assertEqual(body, b"fcgi-unix:/var/www/index.php")

        asyncio.run(_run())


if __name__ == "__main__":
    unittest.main()
