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

from oxi.build_binary import (
    build_julia_sysimage,
    clean_julia_sysimage,
    sysimage_paths,
)
from oxi.run_julia import build_julia_command, resolve_julia_sysimage


class TestJuliaEngineParity(unittest.TestCase):
    def test_build_julia_command_forwards_all_flags(self):
        cmd = build_julia_command(
            ["--julia", "-h", "127.0.0.1", "-p", "9090", "--ws", "oxi", "myapp:app"],
            julia_bin="/usr/bin/julia",
        )
        self.assertEqual(cmd[0], "/usr/bin/julia")
        self.assertTrue(cmd[1].endswith(os.path.join("oxi", "server.jl")))
        self.assertEqual(cmd[2:], ["-h", "127.0.0.1", "-p", "9090", "--ws", "oxi", "myapp:app"])

    def test_build_julia_command_with_sysimage(self):
        cmd = build_julia_command(
            ["--jl", "-p", "8080", "myapp:app"],
            julia_bin="/usr/bin/julia",
            sysimage_path="/opt/oxi/oxi_sysimage.so",
        )
        self.assertEqual(cmd[:3], ["/usr/bin/julia", "--sysimage", "/opt/oxi/oxi_sysimage.so"])
        self.assertTrue(cmd[3].endswith(os.path.join("oxi", "server.jl")))
        self.assertEqual(cmd[4:], ["-p", "8080", "myapp:app"])

    def test_resolve_julia_sysimage_validation_and_fallback(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            so_path, meta_path = sysimage_paths(tmpdir)

            # 1. Absent sysimage -> (None, None)
            self.assertEqual(
                resolve_julia_sysimage(tmpdir, cache_dir=tmpdir, julia_version="1.11.3", python_version="3.12.0"),
                (None, None),
            )

            # 2. Present with matching metadata -> returns sysimage path
            with open(so_path, "wb") as fd:
                fd.write(b"\x7fELF" + b"\x00" * 64)
            with open(meta_path, "w", encoding="utf-8") as fd:
                json.dump({"julia_version": "1.11.2", "python_version": "3.12.4"}, fd)

            resolved, warn = resolve_julia_sysimage(
                tmpdir, cache_dir=tmpdir, julia_version="1.11.5", python_version="3.12.9"
            )
            self.assertEqual(resolved, so_path)
            self.assertIsNone(warn)

            # 3. Julia minor version mismatch -> graceful fallback + warning
            resolved, warn = resolve_julia_sysimage(
                tmpdir, cache_dir=tmpdir, julia_version="1.12.0", python_version="3.12.9"
            )
            self.assertIsNone(resolved)
            self.assertIn("Julia 1.11.2", warn or "")
            self.assertIn("oxibuild --julia", warn or "")

            # 4. Python minor version mismatch -> graceful fallback + warning
            resolved, warn = resolve_julia_sysimage(
                tmpdir, cache_dir=tmpdir, julia_version="1.11.5", python_version="3.14.0"
            )
            self.assertIsNone(resolved)
            self.assertIn("Python 3.12.4", warn or "")

            # 5. OXI_JULIA_NO_SYSIMAGE=1 disables sysimage cleanly
            prev = os.environ.get("OXI_JULIA_NO_SYSIMAGE")
            try:
                os.environ["OXI_JULIA_NO_SYSIMAGE"] = "1"
                self.assertEqual(
                    resolve_julia_sysimage(
                        tmpdir, cache_dir=tmpdir, julia_version="1.11.5", python_version="3.12.9"
                    ),
                    (None, None),
                )
            finally:
                if prev is None:
                    os.environ.pop("OXI_JULIA_NO_SYSIMAGE", None)
                else:
                    os.environ["OXI_JULIA_NO_SYSIMAGE"] = prev

            # 6. clean_julia_sysimage removes both .so and .meta.json
            self.assertEqual(clean_julia_sysimage(tmpdir, cache_dir=tmpdir), 0)
            self.assertFalse(os.path.exists(so_path))
            self.assertFalse(os.path.exists(meta_path))

    def test_build_julia_sysimage_writes_so_and_metadata(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            cache_dir = os.path.join(tmpdir, "shared_cache")
            # Copy the real precompile workload script into tmpdir
            repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            src_precompile = os.path.join(repo_root, "oxi", "julia_precompile.jl")
            self.assertTrue(os.path.isfile(src_precompile))
            with open(src_precompile, encoding="utf-8") as src, open(
                os.path.join(tmpdir, "julia_precompile.jl"), "w", encoding="utf-8"
            ) as dst:
                dst.write(src.read())

            # Create a fake executable 'julia' that simulates --version and PackageCompiler.create_sysimage
            fake_julia = os.path.join(tmpdir, "fake_julia.py")
            with open(fake_julia, "w", encoding="utf-8") as fd:
                fd.write(
                    f"#!{sys.executable}\n"
                    "import os, re, sys\n"
                    "if '--version' in sys.argv:\n"
                    "    print('julia version 1.11.3')\n"
                    "    sys.exit(0)\n"
                    "assert os.environ.get('JULIA_CONDAPKG_BACKEND') == 'Null'\n"
                    "assert os.environ.get('JULIA_PYTHONCALL_EXE')\n"
                    "code = sys.argv[-1]\n"
                    "assert 'sysimage_build_args=`-O1`' in code, code\n"
                    "m = re.search(r'sysimage_path=\"([^\"]+)\"', code)\n"
                    "assert m, code\n"
                    "with open(m.group(1), 'wb') as out:\n"
                    "    out.write(b'FAKE_SYSIMAGE_BYTES')\n"
                )
            os.chmod(fake_julia, 0o755)

            rc = build_julia_sysimage(tmpdir, julia_bin=fake_julia, cache_dir=cache_dir)
            self.assertEqual(rc, 0)

            py_ver = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
            so_path, meta_path = sysimage_paths(cache_dir, julia_version="1.11.3", python_version=py_ver)
            self.assertTrue(os.path.isfile(so_path))
            self.assertTrue(os.path.isfile(meta_path))
            self.assertIn("jl1.11_py", os.path.basename(so_path))
            with open(meta_path, encoding="utf-8") as fd:
                meta = json.load(fd)
            self.assertEqual(meta["julia_version"], "1.11.3")
            self.assertTrue(meta["python_executable"])
            self.assertTrue(meta["oxi_version"])

            # Verify another venv (different package_dir) resolves the shared sysimage automatically
            resolved, warn = resolve_julia_sysimage(
                os.path.join(tmpdir, "other_venv_pkg"),
                cache_dir=cache_dir,
                julia_version="1.11.3",
                python_version=py_ver,
            )
            self.assertEqual(resolved, so_path)
            self.assertIsNone(warn)

    def test_run_julia_direct_script_import(self):
        """Verify oxi/run_julia.py can be executed directly as a script (as rundemo --jl does)."""
        repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        script = os.path.join(repo_root, "oxi", "run_julia.py")
        proc = subprocess.run(
            [sys.executable, script, "--help"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        # No ImportError even if julia is not installed in this environment
        self.assertNotIn("ImportError", proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)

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
