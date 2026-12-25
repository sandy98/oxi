# oxi/rundemo.py
import argparse
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import webbrowser
from pathlib import Path


def _valid_port(value: str) -> int:
    try:
        port = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"Invalid port number: {value!r}") from exc
    if not (1 <= port <= 65535):
        raise argparse.ArgumentTypeError("Port must be between 1 and 65535.")
    return port


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse CLI arguments for the ``rundemo`` command."""
    parser = argparse.ArgumentParser(
        prog="rundemo",
        description="Launch the OxiServer & OxiApp demo in an isolated temporary workspace.",
    )
    parser.add_argument(
        "positional_port",
        nargs="?",
        type=_valid_port,
        metavar="PORT",
        help="Optional port number to bind to (default: 8086).",
    )
    parser.add_argument(
        "-p",
        "--port",
        type=_valid_port,
        default=None,
        help="Port to bind the demo server to (default: 8086).",
    )
    engine_group = parser.add_mutually_exclusive_group()
    engine_group.add_argument(
        "--python",
        "--py",
        action="store_const",
        const="python",
        dest="engine",
        help="Force the pure-Python ASGI/WSGI engine.",
    )
    engine_group.add_argument(
        "--cpp",
        action="store_const",
        const="cpp",
        dest="engine",
        help="Force the compiled C++ engine (requires 'oxibuild').",
    )
    engine_group.add_argument(
        "--jl",
        "--julia",
        action="store_const",
        const="julia",
        dest="engine",
        help="Force the Julia engine (requires Julia in PATH).",
    )
    parser.add_argument(
        "-w",
        "--workers",
        default=None,
        help="Number of worker processes via SO_REUSEPORT (e.g. 2, 4, or 'auto').",
    )
    parser.add_argument(
        "-b",
        "--browser",
        action="store_true",
        help="Automatically open the default web browser once the demo server is listening.",
    )
    args = parser.parse_args(argv)
    if args.positional_port is not None and args.port is not None and args.positional_port != args.port:
        parser.error("Specify the port either positionally or with -p/--port, not both.")
    args.port = args.port if args.port is not None else (args.positional_port if args.positional_port is not None else 8086)
    return args


def build_demo_command(
    port: int,
    *,
    engine: str | None = None,
    workers: str | None = None,
    package_dir: Path | None = None,
) -> tuple[list[str], str]:
    """Build the command list and status banner for launching the demo server."""
    pkg = (package_dir or Path(__file__).parent).resolve()
    cpp_binary_path = pkg / "server"
    is_cpp_compiled = cpp_binary_path.exists() and cpp_binary_path.stat().st_size > 4096

    if workers is not None:
        cmd = [sys.executable, "-m", "oxi"]
        if engine == "python":
            cmd.append("--python")
            banner = f"🐍 Using pure Python engine ({workers} workers)."
        elif engine == "cpp":
            if not is_cpp_compiled:
                raise RuntimeError("C++ engine is not compiled. Run 'oxibuild' first.")
            cmd.append("--cpp")
            banner = f"✅ Using compiled C++ engine ({workers} workers)."
        elif engine == "julia":
            cmd.append("--julia")
            banner = f"🟣 Using Julia engine ({workers} workers)."
        else:
            banner = f"🚀 Using default OxiServer engine ({workers} workers)."
        cmd.extend(["-w", str(workers), "--port", str(port), "apps.demo:app"])
        return cmd, banner

    if engine == "python":
        return (
            [sys.executable, str(pkg / "server.py"), "--port", str(port), "apps.demo:app"],
            "🐍 Using pure Python engine (--python).",
        )
    if engine == "cpp":
        if not is_cpp_compiled:
            raise RuntimeError("C++ engine is not compiled. Run 'oxibuild' first.")
        return (
            [str(cpp_binary_path), "--port", str(port), "apps.demo:app"],
            "✅ Using compiled C++ engine (--cpp).",
        )
    if engine == "julia":
        return (
            [sys.executable, str(pkg / "run_julia.py"), "--port", str(port), "apps.demo:app"],
            "🟣 Using Julia engine (--jl).",
        )

    if is_cpp_compiled:
        return (
            [str(cpp_binary_path), "--port", str(port), "apps.demo:app"],
            "✅ Using compiled C++ engine.",
        )
    return (
        [sys.executable, str(pkg / "server.py"), "--port", str(port), "apps.demo:app"],
        "🐍 C++ engine not compiled. Using pure Python engine.\n   (Run 'oxibuild' to enable the 1.45 GB/sec C++ engine)",
    )


def _open_browser_when_ready(port: int, stop_event: threading.Event, timeout: float = 15.0) -> None:
    """Poll localhost:port until the server accepts connections, then open the default browser."""
    url = f"http://localhost:{port}"
    deadline = time.monotonic() + timeout
    while not stop_event.is_set() and time.monotonic() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.25):
                if not stop_event.is_set():
                    webbrowser.open(url)
                return
        except OSError:
            stop_event.wait(0.15)


def main(argv: list[str] | None = None):
    """Run the built-in Oxi demo application in a temporary workspace."""
    args = parse_args(argv)
    port = args.port

    # 1. Find where the oxi package is installed
    package_dir = Path(__file__).parent.resolve()
    demo_static_dir = package_dir / "apps" / "static"

    # 2. Build engine command before creating temp workspace (fail fast on missing --cpp)
    try:
        cmd, banner = build_demo_command(
            port,
            engine=args.engine,
            workers=args.workers,
            package_dir=package_dir,
        )
    except RuntimeError as exc:
        print(f"❌ {exc}", file=sys.stderr)
        sys.exit(1)

    # 3. Create a temporary workspace
    print("🚀 Preparing OxiServer demo workspace...")
    with tempfile.TemporaryDirectory(prefix="oxi_demo_") as temp_dir:
        temp_path = Path(temp_dir)

        # Copy the static assets into the temporary workspace
        if demo_static_dir.exists():
            print(f"📂 Copying demo assets to {temp_path}/static...")
            shutil.copytree(demo_static_dir, temp_path / "static")
        else:
            print("⚠️ Warning: Demo static assets not found in package.")

        print(banner)

        print(f"\n🌐 Starting server at http://localhost:{port}")
        print(f"   Serving from temporary directory: {temp_path}")
        if args.browser:
            print(f"🖥️  Will open default browser at http://localhost:{port} once ready.")
        print("   Press Ctrl+C to stop.\n")

        stop_browser = threading.Event()
        if args.browser:
            threading.Thread(
                target=_open_browser_when_ready,
                args=(port, stop_browser),
                daemon=True,
            ).start()

        try:
            # 5. Run the server with the temporary directory as CWD
            subprocess.run(cmd, cwd=temp_path, check=True)
        except KeyboardInterrupt:
            print("\n\n👋 Demo server stopped. Cleaning up...")
        except subprocess.CalledProcessError as e:
            print(f"\n❌ Demo server exited with error code {e.returncode}")
            sys.exit(1)
        finally:
            stop_browser.set()


if __name__ == "__main__":
    main()
