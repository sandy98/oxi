# -*- coding: utf-8 -*-
"""End-to-end tests for the Julia engine launcher and AF_UNIX SCM_RIGHTS --worker IPC bridge."""

import json
import os
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import time
import unittest

from oxi.run_julia import build_julia_command


class TestJuliaEngineParity(unittest.TestCase):
    def test_build_julia_command_forwards_all_flags(self):
        cmd = build_julia_command(
            ["--julia", "-h", "127.0.0.1", "-p", "9090", "--ws", "oxi", "myapp:app"],
            julia_bin="/usr/bin/julia",
        )
        self.assertEqual(cmd[0], "/usr/bin/julia")
        self.assertTrue(cmd[1].endswith(os.path.join("oxi", "server.jl")))
        self.assertEqual(cmd[2:], ["-h", "127.0.0.1", "-p", "9090", "--ws", "oxi", "myapp:app"])

    def test_server_jl_parity_markers(self):
        repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        jl_path = os.path.join(repo_root, "oxi", "server.jl")
        with open(jl_path, encoding="utf-8") as fd:
            src = fd.read()
        self.assertIn("OXI_JULIA_SOCK", src)
        self.assertIn("--worker-sock", src)
        self.assertIn("reuseport=true", src)
        self.assertIn("OXI_WS_BACKEND", src)
        self.assertIn('pyimport("oxi._version")', src)

    def test_python_worker_unix_scm_rights_bridge(self):
        """Simulate Julia sending a live TCP client FD + JSON metadata over AF_UNIX SCM_RIGHTS."""
        repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with tempfile.TemporaryDirectory() as tmpdir:
            sock_path = os.path.join(tmpdir, "julia_test.sock")
            lifespan_log = os.path.join(tmpdir, "lifespan.txt")
            app_py = os.path.join(tmpdir, "jl_app.py")
            with open(app_py, "w", encoding="utf-8") as f:
                f.write(
                    "from oxi import OxiApp\n"
                    "app = OxiApp('JuliaBridgeApp', session_backend='none')\n"
                    f"_LOG = {lifespan_log!r}\n"
                    "@app.on_startup\n"
                    "async def _up():\n"
                    "    with open(_LOG, 'a', encoding='utf-8') as fd:\n"
                    "        fd.write('started\\n')\n"
                    "@app.on_shutdown\n"
                    "async def _down():\n"
                    "    with open(_LOG, 'a', encoding='utf-8') as fd:\n"
                    "        fd.write('stopped\\n')\n"
                    "@app.get('/julia-ping')\n"
                    "async def ping():\n"
                    "    return 'pong-from-worker'\n"
                )

            env = os.environ.copy()
            env["PYTHONPATH"] = repo_root + os.pathsep + tmpdir
            proc = subprocess.Popen(
                [sys.executable, os.path.join(repo_root, "oxi", "server.py"), "jl_app:app", "--worker", "--worker-sock", sock_path],
                cwd=tmpdir,
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            try:
                deadline = time.monotonic() + 8.0
                while time.monotonic() < deadline and not os.path.exists(sock_path):
                    if proc.poll() is not None:
                        out, err = proc.communicate(timeout=2)
                        self.fail(f"Worker exited early ({proc.returncode}): {out.decode()} {err.decode()}")
                    time.sleep(0.05)
                self.assertTrue(os.path.exists(sock_path), "Worker Unix socket was not created")

                # Create a real loopback AF_INET TCP connection (matching Julia's Sockets.accept())
                with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
                    listener.bind(("127.0.0.1", 0))
                    listener.listen(1)
                    lport = listener.getsockname()[1]
                    client_end = socket.create_connection(("127.0.0.1", lport))
                    server_end, _ = listener.accept()
                try:
                    req_meta = json.dumps({
                        "version": "1.1",
                        "method": "GET",
                        "path": "/julia-ping",
                        "raw_path": "/julia-ping",
                        "query_string": "",
                        "protocol": "HTTP/1.1",
                        "headers": {"Host": "localhost", "Connection": "close"},
                    }).encode("utf-8")

                    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as ipc:
                        ipc.connect(sock_path)
                        anc = [(socket.SOL_SOCKET, socket.SCM_RIGHTS, struct.pack("i", server_end.fileno()))]
                        ipc.sendmsg([req_meta], anc)
                    server_end.close()

                    client_end.settimeout(5.0)
                    buf = bytearray()
                    while b"pong-from-worker" not in buf:
                        data = client_end.recv(4096)
                        if not data:
                            break
                        buf.extend(data)
                    raw_resp = bytes(buf).decode("latin-1")
                    self.assertIn("200 OK", raw_resp)
                    self.assertTrue(raw_resp.endswith("pong-from-worker"))
                finally:
                    client_end.close()
                    try:
                        server_end.close()
                    except OSError:
                        pass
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

            self.assertFalse(os.path.exists(sock_path), "Worker should unlink its Unix socket on exit")
            with open(lifespan_log, encoding="utf-8") as fd:
                events = fd.read().splitlines()
            self.assertIn("started", events)
            self.assertIn("stopped", events)


if __name__ == "__main__":
    unittest.main()
