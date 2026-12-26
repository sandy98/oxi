# -*- coding: utf-8 -*-
"""Shared Multi-Engine Conformance Suite for OxiServer.

Runs the exact same end-to-end protocol matrix against every available engine
(``--python``, ``--cpp`` when compiled, and ``--julia`` when installed and
enabled via ``OXI_TEST_JULIA=1``) to prevent behavioral drift across engines:

1. ASGI Lifespan ``startup`` and ``shutdown`` hooks
2. HTTP/1.1 ``GET`` with path params & query string
3. HTTP/1.1 ``POST`` with JSON body
4. HTTP/1.1 ``HEAD`` (headers only, empty body)
5. HTTP/1.1 ``404 Not Found``
6. Static file serving (``200``) & ``Range`` partial content (``206``)
7. Server-Sent Events (``@app.sse``)
8. RFC 6455 WebSocket handshake & text frame round-trip
9. Native CGI script execution (``/cgi-bin/hello.py``)
10. Unified file logging (``logs/access.log`` & ``logs/error.log``) and shutdown
    archiving to ``logs/access.<timestamp>.log`` & ``logs/error.<timestamp>.log``
"""

import base64
import glob
import json
import os
import shutil
import signal
import socket
import stat
import struct
import subprocess
import sys
import tempfile
import time
import unittest

from oxi.__main__ import is_real_binary


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _raw_http(port: int, raw_req: bytes, timeout: float = 5.0) -> tuple[int, dict[str, str], bytes]:
    with socket.create_connection(("127.0.0.1", port), timeout=timeout) as sock:
        sock.settimeout(timeout)
        sock.sendall(raw_req)
        chunks: list[bytes] = []
        while True:
            try:
                data = sock.recv(65536)
            except socket.timeout:
                break
            if not data:
                break
            chunks.append(data)
    raw = b"".join(chunks)
    if b"\r\n\r\n" not in raw:
        raise AssertionError(f"Malformed HTTP response: {raw!r}")
    head, body = raw.split(b"\r\n\r\n", 1)
    lines = head.decode("latin-1").splitlines()
    status = int(lines[0].split(" ")[1])
    hdrs: dict[str, str] = {}
    for line in lines[1:]:
        if ":" in line:
            k, v = line.split(":", 1)
            hdrs[k.strip().lower()] = v.strip()
    return status, hdrs, body


def _wait_ready(port: int, timeout: float = 10.0) -> None:
    deadline = time.monotonic() + timeout
    last_err: Exception | None = None
    while time.monotonic() < deadline:
        try:
            st, _, body = _raw_http(port, b"GET /health HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n", timeout=1.0)
            if st == 200 and body == b"ready":
                return
        except Exception as exc:
            last_err = exc
        time.sleep(0.1)
    raise AssertionError(f"Engine on port {port} did not become ready in {timeout}s: {last_err}")


def _ws_encode_client_text(text: str) -> bytes:
    payload = text.encode("utf-8")
    mask = b"\x11\x22\x33\x44"
    hdr = bytearray([0x81, 0x80 | len(payload)])
    hdr.extend(mask)
    return bytes(hdr) + bytes(b ^ mask[i & 3] for i, b in enumerate(payload))


def _recv_exact(sock: socket.socket, n: int) -> bytes:
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise EOFError("Unexpected EOF on WebSocket")
        buf.extend(chunk)
    return bytes(buf)


class _EngineConformanceMixin:
    engine_flag: str = ""

    def _run_conformance_matrix(self) -> None:
        repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with tempfile.TemporaryDirectory(prefix=f"oxi_conf_{self.engine_flag.lstrip('-')}_") as tmpdir:
            static_dir = os.path.join(tmpdir, "static")
            cgi_dir = os.path.join(static_dir, "cgi-bin")
            os.makedirs(cgi_dir, exist_ok=True)

            # Static file for 200 & 206 Range checks
            with open(os.path.join(static_dir, "hello.txt"), "wb") as f:
                f.write(b"0123456789ABCDEF")

            # Executable Python CGI script
            cgi_script = os.path.join(cgi_dir, "hello.py")
            with open(cgi_script, "w", encoding="utf-8") as f:
                f.write(
                    f"#!{sys.executable}\n"
                    "print('Content-Type: text/plain\\r')\n"
                    "print('\\r')\n"
                    "print('hello-from-cgi', end='')\n"
                )
            os.chmod(cgi_script, os.stat(cgi_script).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

            lifespan_log = os.path.join(tmpdir, "lifespan.txt")
            app_py = os.path.join(tmpdir, "conf_app.py")
            with open(app_py, "w", encoding="utf-8") as f:
                f.write(
                    "import json\n"
                    "from oxi import OxiApp\n"
                    "from oxi.static import static_app\n"
                    "from oxi.tina.websocket import WebSocket, WSDisconnection\n"
                    "app = OxiApp('Conformance', session_backend='none')\n"
                    "app.next = static_app\n"
                    f"_LOG = {lifespan_log!r}\n"
                    "@app.on_startup\n"
                    "async def _up():\n"
                    "    with open(_LOG, 'a', encoding='utf-8') as fd:\n"
                    "        fd.write('startup\\n')\n"
                    "@app.on_shutdown\n"
                    "async def _down():\n"
                    "    with open(_LOG, 'a', encoding='utf-8') as fd:\n"
                    "        fd.write('shutdown\\n')\n"
                    "@app.get('/health')\n"
                    "async def health():\n"
                    "    return 'ready'\n"
                    "@app.get('/greet/<name:str>', content_type='application/json')\n"
                    "async def greet(name: str):\n"
                    "    return json.dumps({'name': name, 'lang': app.form.get('lang', 'none')})\n"
                    "@app.post('/echo', content_type='application/json')\n"
                    "async def echo():\n"
                    "    return json.dumps({'echo': app.form.get('msg')})\n"
                    "@app.sse('/events')\n"
                    "async def events():\n"
                    "    yield 'data: ev-0\\n\\n'\n"
                    "    yield 'data: ev-1\\n\\n'\n"
                    "@app.websocket('/ws')\n"
                    "async def ws_echo(ws: WebSocket):\n"
                    "    await ws.accept()\n"
                    "    try:\n"
                    "        msg = await ws.receive_text()\n"
                    "        await ws.send_text(f'echo:{msg}')\n"
                    "    except WSDisconnection:\n"
                    "        pass\n"
                )

            port = _free_port()
            env = os.environ.copy()
            env["PYTHONPATH"] = repo_root + os.pathsep + tmpdir
            proc = subprocess.Popen(
                [sys.executable, "-m", "oxi", self.engine_flag, "-h", "127.0.0.1", "-p", str(port), "conf_app:app"],
                cwd=tmpdir,
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            try:
                ready_timeout = 25.0 if self.engine_flag == "--julia" else 15.0
                try:
                    _wait_ready(port, timeout=ready_timeout)
                except AssertionError as exc:
                    proc.send_signal(signal.SIGTERM)
                    try:
                        out, err = proc.communicate(timeout=3.0)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        out, err = proc.communicate(timeout=2.0)
                    err_log = ""
                    err_log_path = os.path.join(tmpdir, "logs", "error.log")
                    if os.path.isfile(err_log_path):
                        with open(err_log_path, encoding="utf-8", errors="replace") as fd:
                            err_log = fd.read()[-1500:]
                    raise AssertionError(
                        f"{exc}\n--- stdout ---\n{out.decode('utf-8', 'replace')[-1500:]}"
                        f"\n--- stderr ---\n{err.decode('utf-8', 'replace')[-1500:]}"
                        + (f"\n--- logs/error.log ---\n{err_log}" if err_log else "")
                    ) from exc

                # 1. GET with path param & query string
                st, _, body = _raw_http(
                    port,
                    b"GET /greet/oxi?lang=en HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n",
                )
                self.assertEqual(st, 200)
                self.assertEqual(json.loads(body.decode("utf-8")), {"name": "oxi", "lang": "en"})

                # 2. POST with JSON body
                payload = json.dumps({"msg": "conformance"}).encode("utf-8")
                st, _, body = _raw_http(
                    port,
                    b"POST /echo HTTP/1.1\r\nHost: localhost\r\nContent-Type: application/json\r\n"
                    + f"Content-Length: {len(payload)}\r\nConnection: close\r\n\r\n".encode()
                    + payload,
                )
                self.assertEqual(st, 200)
                self.assertEqual(json.loads(body.decode("utf-8")), {"echo": "conformance"})

                # 3. HEAD returns 200 with empty body
                st, _, body = _raw_http(
                    port,
                    b"HEAD /greet/oxi HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n",
                )
                self.assertEqual(st, 200)
                self.assertEqual(body, b"")

                # 4. 404 Not Found
                st, _, _ = _raw_http(
                    port,
                    b"GET /does-not-exist HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n",
                )
                self.assertEqual(st, 404)

                # 5. Static file 200 & Range 206 Partial Content
                st, _, body = _raw_http(
                    port,
                    b"GET /hello.txt HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n",
                )
                self.assertEqual((st, body), (200, b"0123456789ABCDEF"))

                st, hdrs, body = _raw_http(
                    port,
                    b"GET /hello.txt HTTP/1.1\r\nHost: localhost\r\nRange: bytes=0-4\r\nConnection: close\r\n\r\n",
                )
                self.assertEqual(st, 206)
                self.assertEqual(body, b"01234")
                self.assertIn("bytes 0-4/16", hdrs.get("content-range", ""))

                # 6. Server-Sent Events (@app.sse)
                st, hdrs, body = _raw_http(
                    port,
                    b"GET /events HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n",
                )
                self.assertEqual(st, 200)
                self.assertIn("text/event-stream", hdrs.get("content-type", ""))
                self.assertIn(b"data: ev-0", body)
                self.assertIn(b"data: ev-1", body)

                # 7. RFC 6455 WebSocket round-trip
                with socket.create_connection(("127.0.0.1", port), timeout=5.0) as ws:
                    ws.settimeout(5.0)
                    ws_key = base64.b64encode(os.urandom(16)).decode("ascii")
                    ws.sendall(
                        b"GET /ws HTTP/1.1\r\nHost: localhost\r\nUpgrade: websocket\r\n"
                        b"Connection: Upgrade\r\n"
                        + f"Sec-WebSocket-Key: {ws_key}\r\nSec-WebSocket-Version: 13\r\n\r\n".encode()
                    )
                    head_buf = bytearray()
                    while b"\r\n\r\n" not in head_buf:
                        chunk = ws.recv(1024)
                        if not chunk:
                            break
                        head_buf.extend(chunk)
                    self.assertIn(b"101", bytes(head_buf).splitlines()[0])
                    ws.sendall(_ws_encode_client_text("ping-ws"))
                    fhdr = _recv_exact(ws, 2)
                    plen = fhdr[1] & 0x7F
                    msg = _recv_exact(ws, plen)
                    self.assertEqual(msg, b"echo:ping-ws")

                # 8. CGI execution
                st, _, body = _raw_http(
                    port,
                    b"GET /cgi-bin/hello.py HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n",
                )
                self.assertEqual(st, 200)
                self.assertIn(b"hello-from-cgi", body)
            finally:
                proc.send_signal(signal.SIGTERM)
                try:
                    proc.wait(timeout=6.0)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=2.0)
                if proc.stdout:
                    proc.stdout.close()
                if proc.stderr:
                    proc.stderr.close()

            # 9. Verify ASGI Lifespan startup & shutdown both fired
            with open(lifespan_log, encoding="utf-8") as fd:
                events = fd.read().splitlines()
            self.assertIn("startup", events)
            self.assertIn("shutdown", events)

            # 10. Verify unified logs/access.log & logs/error.log were archived on exit
            logs_dir = os.path.join(tmpdir, "logs")
            self.assertTrue(os.path.isdir(logs_dir), "logs/ directory was not created")
            self.assertFalse(os.path.exists(os.path.join(logs_dir, "access.log")), "access.log was not rotated on exit")
            self.assertFalse(os.path.exists(os.path.join(logs_dir, "error.log")), "error.log was not rotated on exit")

            archived_access = glob.glob(os.path.join(logs_dir, "access.*.log"))
            archived_error = glob.glob(os.path.join(logs_dir, "error.*.log"))
            self.assertTrue(archived_access, f"No archived access.<ts>.log in {os.listdir(logs_dir)}")
            self.assertTrue(archived_error, f"No archived error.<ts>.log in {os.listdir(logs_dir)}")

            with open(archived_access[0], encoding="utf-8") as fd:
                access_txt = fd.read()
            self.assertIn("/greet/oxi", access_txt)
            self.assertIn("/hello.txt", access_txt)
            self.assertNotIn("\x1b[", access_txt)


class TestPythonEngineConformance(_EngineConformanceMixin, unittest.TestCase):
    engine_flag = "--python"

    def test_python_engine_conformance(self):
        self._run_conformance_matrix()


class TestCppEngineConformance(_EngineConformanceMixin, unittest.TestCase):
    engine_flag = "--cpp"

    def test_cpp_engine_conformance(self):
        repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        if not is_real_binary(os.path.join(repo_root, "oxi", "server")):
            self.skipTest("Compiled C++ oxi/server binary not available")
        self._run_conformance_matrix()


class TestJuliaEngineConformance(_EngineConformanceMixin, unittest.TestCase):
    engine_flag = "--julia"

    def test_julia_engine_conformance(self):
        if not shutil.which("julia") or os.environ.get("OXI_TEST_JULIA") != "1":
            self.skipTest("Julia not installed or OXI_TEST_JULIA!=1")
        self._run_conformance_matrix()


if __name__ == "__main__":
    unittest.main()
