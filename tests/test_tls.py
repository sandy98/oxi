# -*- coding: utf-8 -*-
"""End-to-end tests for Native TLS (HTTPS & WSS) in OxiServer."""

import asyncio
import base64
import json
import os
import ssl
import struct
import tempfile
import unittest
from pathlib import Path

from oxi.oxiapp import OxiApp
from oxi.server import create_standalone_server
from oxi.tina.websocket import WebSocket, WSDisconnection
from oxi.tls import build_ssl_context, generate_self_signed_cert, resolve_tls_config


def _make_client_ssl_ctx(certfile: Path) -> ssl.SSLContext:
    ctx = ssl.create_default_context(cafile=str(certfile))
    ctx.check_hostname = True
    return ctx


def _ws_encode_client_text(text: str) -> bytes:
    payload = text.encode("utf-8")
    mask = b"\x12\x34\x56\x78"
    header = bytearray([0x81])  # FIN + text opcode
    n = len(payload)
    if n < 126:
        header.append(0x80 | n)
    elif n < 65536:
        header.append(0x80 | 126)
        header.extend(struct.pack("!H", n))
    else:
        header.append(0x80 | 127)
        header.extend(struct.pack("!Q", n))
    header.extend(mask)
    masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
    return bytes(header) + masked


class TestNativeTLS(unittest.TestCase):
    def test_build_and_resolve_tls_config(self):
        self.assertIsNone(build_ssl_context(None, None))
        with self.assertRaises(FileNotFoundError):
            build_ssl_context("/nonexistent/cert.pem", "/nonexistent/key.pem")

        cert, key, pwd, ca = resolve_tls_config(
            config={"ssl_certfile": "cfg_c.pem", "ssl_keyfile": "cfg_k.pem"}
        )
        self.assertEqual((cert, key, pwd, ca), ("cfg_c.pem", "cfg_k.pem", None, None))

        old_env = os.environ.get("OXI_SSL_CERTFILE")
        try:
            os.environ["OXI_SSL_CERTFILE"] = "env_c.pem"
            cert2, _, _, _ = resolve_tls_config(config={"ssl_certfile": "cfg_c.pem"})
            self.assertEqual(cert2, "env_c.pem")
            cert3, _, _, _ = resolve_tls_config(ssl_certfile="arg_c.pem", config={"ssl_certfile": "cfg_c.pem"})
            self.assertEqual(cert3, "arg_c.pem")
        finally:
            if old_env is None:
                os.environ.pop("OXI_SSL_CERTFILE", None)
            else:
                os.environ["OXI_SSL_CERTFILE"] = old_env

    def test_end_to_end_https_and_wss(self):
        async def _run():
            with tempfile.TemporaryDirectory() as td:
                cert_path, key_path = generate_self_signed_cert(
                    Path(td) / "cert.pem",
                    Path(td) / "key.pem",
                    common_name="localhost",
                )
                server_ctx = build_ssl_context(cert_path, key_path)
                self.assertIsNotNone(server_ctx)
                self.assertGreaterEqual(server_ctx.minimum_version, ssl.TLSVersion.TLSv1_2)

                app = OxiApp("TLS Demo", session_backend="memory")

                @app.get("/info", content_type="application/json")
                async def info():
                    await app.set_session_value("visited", True)
                    return json.dumps({
                        "scheme": app.scope.get("scheme"),
                        "method": app.scope.get("method"),
                    })

                @app.post("/echo", content_type="application/json")
                async def echo_post():
                    return json.dumps({
                        "scheme": app.scope.get("scheme"),
                        "msg": app.form.get("msg"),
                    })

                ws_seen_scheme = {"value": None}

                @app.websocket("/ws")
                async def ws_echo(ws: WebSocket):
                    ws_seen_scheme["value"] = app.scope.get("scheme")
                    await ws.accept()
                    try:
                        msg = await ws.receive_text()
                        await ws.send_text(f"tls-echo:{msg}")
                    except WSDisconnection:
                        pass

                server = await create_standalone_server(
                    "127.0.0.1",
                    0,
                    app,
                    ssl_context=server_ctx,
                    reuse_port=False,
                )
                port = server.sockets[0].getsockname()[1]
                client_ctx = _make_client_ssl_ctx(cert_path)

                async with server:
                    # 1. HTTPS GET -> verifies TLS handshake, scheme=="https", and Secure cookie
                    reader, writer = await asyncio.open_connection(
                        "127.0.0.1", port, ssl=client_ctx, server_hostname="localhost"
                    )
                    writer.write(b"GET /info HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n")
                    await writer.drain()
                    raw = await reader.read()
                    writer.close()
                    await writer.wait_closed()

                    head_bytes, body_bytes = raw.split(b"\r\n\r\n", 1)
                    head_text = head_bytes.decode("latin-1")
                    self.assertIn("200", head_text.splitlines()[0])
                    self.assertIn("Secure", head_text)
                    data = json.loads(body_bytes.decode("utf-8"))
                    self.assertEqual(data["scheme"], "https")
                    self.assertEqual(data["method"], "GET")

                    # 2. HTTPS POST JSON
                    reader, writer = await asyncio.open_connection(
                        "127.0.0.1", port, ssl=client_ctx, server_hostname="localhost"
                    )
                    payload = json.dumps({"msg": "hello-tls"}).encode("utf-8")
                    req = (
                        b"POST /echo HTTP/1.1\r\n"
                        b"Host: localhost\r\n"
                        b"Content-Type: application/json\r\n"
                        + f"Content-Length: {len(payload)}\r\n".encode("latin-1")
                        + b"Connection: close\r\n\r\n"
                        + payload
                    )
                    writer.write(req)
                    await writer.drain()
                    raw2 = await reader.read()
                    writer.close()
                    await writer.wait_closed()

                    _, body2 = raw2.split(b"\r\n\r\n", 1)
                    data2 = json.loads(body2.decode("utf-8"))
                    self.assertEqual(data2["scheme"], "https")
                    self.assertEqual(data2["msg"], "hello-tls")

                    # 3. WSS WebSocket over TLS
                    reader, writer = await asyncio.open_connection(
                        "127.0.0.1", port, ssl=client_ctx, server_hostname="localhost"
                    )
                    ws_key = base64.b64encode(os.urandom(16)).decode("ascii")
                    hs = (
                        b"GET /ws HTTP/1.1\r\n"
                        b"Host: localhost\r\n"
                        b"Upgrade: websocket\r\n"
                        b"Connection: Upgrade\r\n"
                        + f"Sec-WebSocket-Key: {ws_key}\r\n".encode("latin-1")
                        + b"Sec-WebSocket-Version: 13\r\n\r\n"
                    )
                    writer.write(hs)
                    await writer.drain()
                    resp_head = await reader.readuntil(b"\r\n\r\n")
                    self.assertIn(b"101", resp_head.splitlines()[0])

                    writer.write(_ws_encode_client_text("ping-wss"))
                    await writer.drain()
                    # Read unmasked server text frame
                    hdr = await reader.readexactly(2)
                    self.assertEqual(hdr[0] & 0x0F, 1)
                    plen = hdr[1] & 0x7F
                    echo_payload = await reader.readexactly(plen)
                    self.assertEqual(echo_payload.decode("utf-8"), "tls-echo:ping-wss")
                    self.assertEqual(ws_seen_scheme["value"], "wss")

                    writer.close()
                    await writer.wait_closed()

        asyncio.run(_run())

    def test_cpp_openssl_engine_https(self):
        import socket as _sock
        import subprocess
        import time

        bin_path = Path(__file__).resolve().parent.parent / "oxi" / "server"
        if not bin_path.is_file() or bin_path.stat().st_size <= 4096:
            self.skipTest("Compiled C++ oxi/server binary not present")
        ver = subprocess.run([str(bin_path), "--version"], capture_output=True, text=True)
        if "OpenSSL" not in ver.stdout:
            self.skipTest("C++ binary compiled without OpenSSL")

        # Pick an ephemeral free port
        with _sock.socket(_sock.AF_INET, _sock.SOCK_STREAM) as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]

        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            cert_path, key_path = generate_self_signed_cert(
                td_path / "cert.pem", td_path / "key.pem", common_name="localhost"
            )
            (td_path / "static").mkdir()
            (td_path / "static" / "hello.txt").write_text("hello-cpp-tls", encoding="utf-8")
            (td_path / "tls_app.py").write_text(
                "import json\n"
                "from oxi.oxiapp import OxiApp\n"
                "app = OxiApp('CppTLS', session_backend='memory')\n"
                "@app.get('/api/scheme', content_type='application/json')\n"
                "async def scheme():\n"
                "    return json.dumps({'scheme': app.scope.get('scheme')})\n",
                encoding="utf-8",
            )

            env = os.environ.copy()
            repo_root = str(Path(__file__).resolve().parent.parent)
            env["PYTHONPATH"] = f"{td_path}{os.pathsep}{repo_root}"

            proc = subprocess.Popen(
                [
                    str(bin_path),
                    "-h", "127.0.0.1",
                    "-p", str(port),
                    "--ssl-certfile", str(cert_path),
                    "--ssl-keyfile", str(key_path),
                    "tls_app:app",
                ],
                cwd=str(td_path),
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            try:
                client_ctx = _make_client_ssl_ctx(cert_path)
                # Wait up to 5s for C++ TLS listener to accept
                deadline = time.monotonic() + 5.0
                connected = False
                while time.monotonic() < deadline:
                    if proc.poll() is not None:
                        self.fail(f"C++ server exited early with code {proc.returncode}")
                    try:
                        with _sock.create_connection(("127.0.0.1", port), timeout=0.3) as raw_s:
                            with client_ctx.wrap_socket(raw_s, server_hostname="localhost") as ss:
                                ss.sendall(b"GET /hello.txt HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n")
                                resp = b""
                                while True:
                                    chunk = ss.recv(4096)
                                    if not chunk:
                                        break
                                    resp += chunk
                                self.assertIn(b"200", resp.splitlines()[0])
                                self.assertIn(b"hello-cpp-tls", resp)
                                connected = True
                                break
                    except OSError:
                        time.sleep(0.1)
                self.assertTrue(connected, "Timed out waiting for C++ OpenSSL TLS listener")

                # Dynamic ASGI route over C++ OpenSSL -> socketpair -> Python bridge
                with _sock.create_connection(("127.0.0.1", port), timeout=3.0) as raw_s:
                    with client_ctx.wrap_socket(raw_s, server_hostname="localhost") as ss:
                        ss.sendall(b"GET /api/scheme HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n")
                        resp = b""
                        while True:
                            chunk = ss.recv(4096)
                            if not chunk:
                                break
                            resp += chunk
                _, body = resp.split(b"\r\n\r\n", 1)
                self.assertEqual(json.loads(body.decode("utf-8"))["scheme"], "https")
            finally:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=2)


if __name__ == "__main__":
    unittest.main()
