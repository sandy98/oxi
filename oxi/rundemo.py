# oxi/rundemo.py
import argparse
import shutil
import subprocess
import sys
import tempfile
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
    args = parser.parse_args(argv)
    if args.positional_port is not None and args.port is not None and args.positional_port != args.port:
        parser.error("Specify the port either positionally or with -p/--port, not both.")
    args.port = args.port if args.port is not None else (args.positional_port if args.positional_port is not None else 8086)
    return args


def main(argv: list[str] | None = None):
    """Run the built-in Oxi demo application in a temporary workspace."""
    args = parse_args(argv)
    port = args.port

    # 1. Find where the oxi package is installed
    package_dir = Path(__file__).parent.resolve()
    demo_static_dir = package_dir / "apps" / "static"

    # 2. Find the C++ binary (if compiled)
    cpp_binary_path = package_dir / "server"
    is_cpp_compiled = cpp_binary_path.exists() and cpp_binary_path.stat().st_size > 4096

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

        # 4. Determine which engine to use
        if is_cpp_compiled:
            print("✅ Using compiled C++ engine.")
            cmd = [str(cpp_binary_path), "--port", str(port), "apps.demo:app"]
        else:
            print("🐍 C++ engine not compiled. Using pure Python engine.")
            print("   (Run 'oxibuild' to enable the 1.45 GB/sec C++ engine)")
            cmd = [sys.executable, str(package_dir / "server.py"), "--port", str(port), "apps.demo:app"]

        print(f"\n🌐 Starting server at http://localhost:{port}")
        print(f"   Serving from temporary directory: {temp_path}")
        print("   Press Ctrl+C to stop.\n")

        try:
            # 5. Run the server with the temporary directory as CWD
            subprocess.run(cmd, cwd=temp_path, check=True)
        except KeyboardInterrupt:
            print("\n\n👋 Demo server stopped. Cleaning up...")
        except subprocess.CalledProcessError as e:
            print(f"\n❌ Demo server exited with error code {e.returncode}")
            sys.exit(1)


if __name__ == "__main__":
    main()
