# -*- coding: utf-8 -*-

import os
import signal
import subprocess
import sys
import time

_DEV_IGNORE_DIRS = {
    ".git",
    "__pycache__",
    ".venv",
    "venv",
    ".virtual-env",
    "virtual-env",
    "node_modules",
    "sessions",
    "logs",
    "dist",
    "build",
    "_build",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    "oxi.egg-info",
}


def is_real_binary(path):
    """Check if the file at path is the real compiled binary, not the stub."""
    if not os.path.exists(path):
        return False

    # The real binary is an ELF/Mach-O executable (large). The stub is a tiny text file.
    # A simple size check is the most robust cross-platform way.
    try:
        size = os.path.getsize(path)
        return size > 4096  # Stub is ~500 bytes, real binary is megabytes
    except OSError:
        return False


def _snapshot_watched_files(root_dir: str) -> dict[str, int]:
    """Return a ``{rel_path: mtime_ns}`` map for ``.py`` files and ``config.json``."""
    snapshot: dict[str, int] = {}
    for dirpath, dirnames, filenames in os.walk(root_dir):
        dirnames[:] = [d for d in dirnames if d not in _DEV_IGNORE_DIRS and not d.endswith(".egg-info")]
        for fname in filenames:
            if fname.endswith(".py") or fname == "config.json":
                full_path = os.path.join(dirpath, fname)
                try:
                    mtime_ns = os.stat(full_path).st_mtime_ns
                except OSError:
                    continue
                rel_path = os.path.relpath(full_path, root_dir)
                snapshot[rel_path] = mtime_ns
    return snapshot


def _find_changed_file(prev: dict[str, int], curr: dict[str, int]) -> str | None:
    """Return the first added, modified, or deleted file path between two snapshots."""
    for path, mtime in curr.items():
        if prev.get(path) != mtime:
            return path
    for path in prev:
        if path not in curr:
            return path
    return None


def _stop_child(proc: subprocess.Popen, timeout: float = 3.0) -> None:
    """Gracefully terminate a child server process, escalating to kill if needed."""
    if proc.poll() is not None:
        return
    try:
        proc.terminate()
    except OSError:
        return
    try:
        proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        try:
            proc.kill()
            proc.wait(timeout=2.0)
        except OSError:
            pass


def run_dev_supervisor(child_args: list[str], watch_dir: str | None = None, poll_interval: float = 0.5) -> None:
    """Run OxiServer under a lightweight file-watching supervisor for live reload.

    Watches ``.py`` files and ``config.json`` recursively under ``watch_dir``
    (defaults to ``os.getcwd()``). Whenever a file is created, modified, or
    deleted, sends ``SIGTERM`` to the running server child (triggering graceful
    ASGI ``lifespan.shutdown`` and WebSocket draining) and spawns a fresh child.
    If the child crashes on startup (e.g. ``SyntaxError``), the supervisor stays
    alive and automatically restarts as soon as the file is fixed and saved.
    """
    root_dir = os.path.abspath(watch_dir or os.getcwd())
    package_parent = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    child_env = os.environ.copy()
    existing_py_path = child_env.get("PYTHONPATH", "")
    path_parts = [p for p in existing_py_path.split(os.pathsep) if p]
    if package_parent not in path_parts:
        path_parts.insert(0, package_parent)
    child_env["PYTHONPATH"] = os.pathsep.join(path_parts)

    child_cmd = [sys.executable, "-m", "oxi", *child_args]

    if "--julia" in child_args or "--jl" in child_args:
        print("\033[33m[Oxi --dev]\033[0m Note: Julia reloads include JIT warmup; --python or --cpp offer faster reloads.", flush=True)

    print(f"\033[36m[Oxi --dev]\033[0m Watching '{root_dir}' for .py and config.json changes...", flush=True)

    stop_requested = False

    def _handle_sigterm(_signum, _frame):
        nonlocal stop_requested
        stop_requested = True

    signal.signal(signal.SIGTERM, _handle_sigterm)

    prev_snapshot = _snapshot_watched_files(root_dir)
    proc: subprocess.Popen | None = None

    try:
        while not stop_requested:
            proc = subprocess.Popen(child_cmd, env=child_env)
            reported_exit = False

            while not stop_requested:
                time.sleep(poll_interval)

                rc = proc.poll()
                if rc is not None and not reported_exit:
                    if rc == 0:
                        return
                    print(
                        f"\n\033[33m[Oxi --dev]\033[0m Server exited with code {rc}. "
                        "Waiting for file changes to restart...",
                        flush=True,
                    )
                    reported_exit = True

                curr_snapshot = _snapshot_watched_files(root_dir)
                changed = _find_changed_file(prev_snapshot, curr_snapshot)
                if changed is not None:
                    prev_snapshot = curr_snapshot
                    print(f"\n\033[36m[Oxi --dev]\033[0m Change detected in '{changed}'. Reloading server...\n", flush=True)
                    _stop_child(proc)
                    break
    except KeyboardInterrupt:
        # Ctrl+C delivers SIGINT to the foreground process group; give child time to finish cleanly
        if proc is not None and proc.poll() is None:
            try:
                proc.wait(timeout=5.0)
            except subprocess.TimeoutExpired:
                _stop_child(proc, timeout=2.0)
        print("\n\033[36m[Oxi --dev]\033[0m Dev supervisor stopped.", flush=True)
    finally:
        if proc is not None and proc.poll() is None:
            _stop_child(proc)


def _extract_ws_option(argv: list[str]) -> tuple[str | None, list[str]]:
    """Extract ``--ws <backend>`` or ``--ws=<backend>`` from ``argv``.

    Returns ``(backend_spec, remaining_args)``. Exits with status 2 if ``--ws``
    is provided without a value.
    """
    ws_spec: str | None = None
    remaining: list[str] = []
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg == "--ws":
            if i + 1 >= len(argv) or argv[i + 1].startswith("-"):
                print("\033[31m[OxiServer]\033[0m Error: --ws requires a backend argument (oxi, wsproto, websockets, none, or module:callable).", file=sys.stderr)
                sys.exit(2)
            ws_spec = argv[i + 1]
            i += 2
        elif arg.startswith("--ws="):
            ws_spec = arg.split("=", 1)[1]
            if not ws_spec:
                print("\033[31m[OxiServer]\033[0m Error: --ws= requires a non-empty backend name.", file=sys.stderr)
                sys.exit(2)
            i += 1
        else:
            remaining.append(arg)
            i += 1
    return ws_spec, remaining


def _extract_workers_option(argv: list[str]) -> tuple[int | None, list[str]]:
    """Extract ``-w N`` / ``--workers N`` / ``--workers=N`` (or ``auto``) from ``argv``."""
    workers: int | None = None
    remaining: list[str] = []
    i = 0

    def _parse_count(raw: str) -> int:
        if raw.strip().lower() == "auto":
            return max(1, os.cpu_count() or 1)
        try:
            n = int(raw)
        except ValueError:
            print(f"\033[31m[OxiServer]\033[0m Error: invalid --workers value {raw!r} (expected positive integer or 'auto').", file=sys.stderr)
            sys.exit(2)
        if n < 1:
            print("\033[31m[OxiServer]\033[0m Error: --workers must be >= 1.", file=sys.stderr)
            sys.exit(2)
        return n

    while i < len(argv):
        arg = argv[i]
        if arg in ("-w", "--workers"):
            if i + 1 >= len(argv) or argv[i + 1].startswith("-"):
                print("\033[31m[OxiServer]\033[0m Error: --workers requires an integer count or 'auto'.", file=sys.stderr)
                sys.exit(2)
            workers = _parse_count(argv[i + 1])
            i += 2
        elif arg.startswith("--workers="):
            workers = _parse_count(arg.split("=", 1)[1])
            i += 1
        else:
            remaining.append(arg)
            i += 1
    return workers, remaining


def run_multi_worker_supervisor(workers: int, child_args: list[str]) -> None:
    """Spawn ``workers`` independent OxiServer processes sharing the port via ``SO_REUSEPORT``."""
    package_parent = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    base_env = os.environ.copy()
    existing_py_path = base_env.get("PYTHONPATH", "")
    path_parts = [p for p in existing_py_path.split(os.pathsep) if p]
    if package_parent not in path_parts:
        path_parts.insert(0, package_parent)
    base_env["PYTHONPATH"] = os.pathsep.join(path_parts)

    child_cmd = [sys.executable, "-m", "oxi", *child_args]
    procs: list[subprocess.Popen] = []
    stop_requested = False

    def _handle_stop(_signum, _frame):
        nonlocal stop_requested
        stop_requested = True

    signal.signal(signal.SIGTERM, _handle_stop)

    print(
        f"\033[36m[OxiSupervisor]\033[0m Launching {workers} worker processes (SO_REUSEPORT)...",
        flush=True,
    )

    try:
        for idx in range(1, workers + 1):
            env = base_env.copy()
            env["OXI_WORKER_ID"] = str(idx)
            env["OXI_WORKERS"] = "1"
            procs.append(subprocess.Popen(child_cmd, env=env))

        while not stop_requested:
            alive = [p for p in procs if p.poll() is None]
            if not alive:
                break
            time.sleep(0.2)
    except KeyboardInterrupt:
        stop_requested = True
    finally:
        for p in procs:
            if p.poll() is None:
                try:
                    p.terminate()
                except OSError:
                    pass
        for p in procs:
            _stop_child(p, timeout=5.0)
        print("\n\033[36m[OxiSupervisor]\033[0m All worker processes stopped.", flush=True)


def main():
    # 🚀 Handle --ws <backend> early so C++, Julia, Python, and --dev all share it
    ws_spec, clean_args = _extract_ws_option(sys.argv[1:])
    if ws_spec is not None:
        from .ws_backends import resolve_ws_backend
        try:
            ws_name, _ = resolve_ws_backend(ws_spec)
        except (ValueError, RuntimeError) as exc:
            print(f"\033[31m[OxiServer]\033[0m {exc}", file=sys.stderr)
            sys.exit(1)
        os.environ["OXI_WS_BACKEND"] = ws_name
        sys.argv = [sys.argv[0], *clean_args]

    # 🚀 Handle -w / --workers N early (CLI -> OXI_WORKERS env -> config.json)
    workers, clean_args = _extract_workers_option(sys.argv[1:])
    sys.argv = [sys.argv[0], *clean_args]

    # 🚀 Handle --dev / --reload supervisor mode before engine dispatch
    dev_flags = ("--dev", "--reload")
    if any(flag in sys.argv[1:] for flag in dev_flags):
        child_args = [arg for arg in sys.argv[1:] if arg not in dev_flags]
        if not any(flag in child_args for flag in ("--help", "-v", "--version")):
            run_dev_supervisor(child_args)
            return
        sys.argv = [sys.argv[0], *child_args]

    if not os.environ.get("OXI_WORKER_ID") and not any(flag in sys.argv[1:] for flag in ("--help", "-v", "--version")):
        if workers is None:
            env_w = os.environ.get("OXI_WORKERS", "").strip()
            if env_w:
                workers = max(1, os.cpu_count() or 1) if env_w.lower() == "auto" else (int(env_w) if env_w.isdigit() else 1)
            else:
                from .config import __config__ as _cfg
                cfg_w = _cfg.get("workers", 1)
                if isinstance(cfg_w, int) and cfg_w > 1:
                    workers = cfg_w
        if workers is not None and workers > 1:
            run_multi_worker_supervisor(workers, sys.argv[1:])
            return

    # 🚀 Ensure CWD is first in sys.path (for `import app` to resolve to user's app.py)
    sys.path.insert(0, os.getcwd())

    package_dir = os.path.dirname(os.path.abspath(__file__))
    cpp_binary_path = os.path.join(package_dir, "server")

    if "--julia" in sys.argv or "--jl" in sys.argv:
        sys.argv = [a for a in sys.argv if a not in ("--julia", "--jl")]
        import asyncio
        from .run_julia import main as julia_main
        try:
            asyncio.run(julia_main())
        except KeyboardInterrupt:
            pass

    elif "--python" in sys.argv or "--py" in sys.argv:
        sys.argv = [a for a in sys.argv if a not in ("--python", "--py")]
        from .server import main as server_main
        sys.argv[0] = "oxiserver"
        server_main()

    elif "--cpp" in sys.argv:
        # 🚀 User explicitly forced the C++ engine
        sys.argv.remove("--cpp")

        if not os.path.exists(cpp_binary_path):
            print("\033[31m[OxiServer]\033[0m Error: C++ binary not found.")
            sys.exit(1)

        sys.argv[0] = cpp_binary_path
        try:
            os.execv(cpp_binary_path, sys.argv)
        except OSError as e:
            print(f"Error executing C++ server: {e}")
            sys.exit(1)

    elif is_real_binary(cpp_binary_path):
        # 🚀 Real C++ Engine found
        sys.argv[0] = cpp_binary_path
        try:
            os.execv(cpp_binary_path, sys.argv)
        except OSError as e:
            print(f"Error executing C++ server: {e}")
            sys.exit(1)

    else:
        # 🐍 Fallback to Python
        if os.path.exists(cpp_binary_path):
            print("\033[33m[OxiServer]\033[0m C++ binary placeholder found (not compiled).")
            print("\033[33m[OxiServer]\033[0m To enable the C++ engine, run: oxibuild\n")
        else:
            print("\033[33m[OxiServer]\033[0m C++ binary not found. Falling back to pure Python engine.\n")

        from .server import main as server_main
        sys.argv[0] = "oxiserver"
        server_main()


if __name__ == "__main__":
    main()
