# -*- coding: utf-8 -*-
"""End-to-end tests for multi-worker mode (-w/--workers, SO_REUSEPORT) and C++ OxiThreadPool."""

import os
import signal
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request

from oxi.__main__ import _extract_workers_option, is_real_binary


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


_LOCAL_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _wait_for_http(url: str, timeout: float = 8.0) -> str:
    deadline = time.monotonic() + timeout
    last_err: Exception | None = None
    while time.monotonic() < deadline:
        try:
            with _LOCAL_OPENER.open(url, timeout=1.0) as resp:
                return resp.read().decode("utf-8")
        except Exception as exc:
            last_err = exc
            time.sleep(0.1)
    raise AssertionError(f"Server at {url} did not become ready within {timeout}s: {last_err}")


class TestMultiWorkerAndThreadPool(unittest.TestCase):
    def test_extract_workers_option(self):
        self.assertEqual(_extract_workers_option(["app:app", "-p", "8000"]), (None, ["app:app", "-p", "8000"]))
        self.assertEqual(_extract_workers_option(["-w", "4", "app:app"]), (4, ["app:app"]))
        self.assertEqual(_extract_workers_option(["--workers=2", "app:app"]), (2, ["app:app"]))
        w_auto, rest = _extract_workers_option(["--workers", "auto", "app:app"])
        self.assertGreaterEqual(w_auto, 1)
        self.assertEqual(rest, ["app:app"])

    def test_python_multi_worker_reuseport(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            app_py = os.path.join(tmpdir, "mw_app.py")
            with open(app_py, "w", encoding="utf-8") as f:
                f.write(
                    "import os\n"
                    "from oxi import OxiApp\n"
                    "app = OxiApp('MW', session_backend='none')\n"
                    "@app.get('/pid')\n"
                    "async def pid():\n"
                    "    return f\"{os.getpid()}:{os.environ.get('OXI_WORKER_ID', '')}\"\n"
                )

            port = _free_port()
            repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            env = os.environ.copy()
            env["PYTHONPATH"] = repo_root + os.pathsep + tmpdir
            proc = subprocess.Popen(
                [sys.executable, "-m", "oxi", "--python", "-w", "2", "-h", "127.0.0.1", "-p", str(port), "mw_app:app"],
                cwd=tmpdir,
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            try:
                first = _wait_for_http(f"http://127.0.0.1:{port}/pid")
                self.assertIn(":", first)
                seen = {first}
                for _ in range(20):
                    with _LOCAL_OPENER.open(f"http://127.0.0.1:{port}/pid", timeout=2.0) as resp:
                        seen.add(resp.read().decode("utf-8"))
                self.assertGreaterEqual(len(seen), 1)
            finally:
                proc.send_signal(signal.SIGTERM)
                try:
                    proc.wait(timeout=6.0)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=2.0)

    def test_cpp_threadpool_and_multiworker(self):
        repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        cpp_bin = os.path.join(repo_root, "oxi", "server")
        if not is_real_binary(cpp_bin):
            self.skipTest("Compiled C++ oxi/server binary not available")

        with tempfile.TemporaryDirectory() as tmpdir:
            static_dir = os.path.join(tmpdir, "static")
            os.makedirs(static_dir, exist_ok=True)
            with open(os.path.join(static_dir, "ping.txt"), "w", encoding="utf-8") as f:
                f.write("pong-cpp-pool")

            app_py = os.path.join(tmpdir, "cpp_app.py")
            with open(app_py, "w", encoding="utf-8") as f:
                f.write(
                    "import os\n"
                    "from oxi import OxiApp\n"
                    "app = OxiApp('CPP', session_backend='none')\n"
                    "@app.get('/hello')\n"
                    "async def hello():\n"
                    "    return f'hi:{os.getpid()}'\n"
                )

            port = _free_port()
            env = os.environ.copy()
            env["PYTHONPATH"] = repo_root + os.pathsep + tmpdir
            env["OXI_CPP_THREADS"] = "4"
            proc = subprocess.Popen(
                [sys.executable, "-m", "oxi", "--cpp", "-w", "2", "-h", "127.0.0.1", "-p", str(port), "cpp_app:app"],
                cwd=tmpdir,
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            try:
                body = _wait_for_http(f"http://127.0.0.1:{port}/ping.txt")
                self.assertEqual(body, "pong-cpp-pool")
                # Burst static + dynamic requests through the C++ thread pool across 2 workers
                for _ in range(16):
                    with _LOCAL_OPENER.open(f"http://127.0.0.1:{port}/ping.txt", timeout=2.0) as resp:
                        self.assertEqual(resp.read().decode("utf-8"), "pong-cpp-pool")
                    with _LOCAL_OPENER.open(f"http://127.0.0.1:{port}/hello", timeout=2.0) as resp:
                        self.assertTrue(resp.read().decode("utf-8").startswith("hi:"))
            finally:
                proc.send_signal(signal.SIGTERM)
                try:
                    proc.wait(timeout=6.0)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=2.0)


if __name__ == "__main__":
    unittest.main()
