# -*- coding: utf-8 -*-
"""Launcher for the OxiServer Julia ASGI/WSGI engine (``oxi/server.jl``)."""

import asyncio
import json
import os
import shutil
import signal
import sys

try:
    from .build_binary import default_sysimage_dir, get_julia_version, sysimage_paths
except ImportError:
    _pkg_dir = os.path.dirname(os.path.abspath(__file__))
    if _pkg_dir not in sys.path:
        sys.path.insert(0, _pkg_dir)
    from build_binary import default_sysimage_dir, get_julia_version, sysimage_paths


def _major_minor(version_str: str | None) -> tuple[str, str] | None:
    if not version_str:
        return None
    parts = version_str.strip().split(".")
    if len(parts) < 2:
        return None
    return (parts[0], parts[1])


def _validate_sysimage_meta(
    so_path: str,
    meta_path: str,
    live_jl_str: str | None,
    live_py_str: str,
) -> tuple[str | None, str | None]:
    if os.path.isfile(meta_path):
        try:
            with open(meta_path, encoding="utf-8") as fd:
                meta = json.load(fd)
        except (OSError, ValueError):
            meta = {}

        built_jl = _major_minor(meta.get("julia_version"))
        live_jl = _major_minor(live_jl_str)
        if built_jl and live_jl and built_jl != live_jl:
            return (
                None,
                f"Julia sysimage was built for Julia {meta.get('julia_version')}, "
                f"but active Julia is {live_jl_str}. Falling back to JIT; run 'oxibuild --julia' to rebuild.",
            )

        built_py = _major_minor(meta.get("python_version"))
        live_py = _major_minor(live_py_str)
        if built_py and live_py and built_py != live_py:
            return (
                None,
                f"Julia sysimage was built for Python {meta.get('python_version')}, "
                f"but active Python is {live_py_str}. Falling back to JIT; run 'oxibuild --julia' to rebuild.",
            )

    return so_path, None


def resolve_julia_sysimage(
    package_dir: str | None = None,
    *,
    julia_bin: str = "julia",
    julia_version: str | None = None,
    python_version: str | None = None,
    cache_dir: str | None = None,
) -> tuple[str | None, str | None]:
    """Locate a compatible AOT Julia sysimage (shared user cache or package dir).

    Search order:
    1. Versioned sysimage in shared cache (``~/.cache/oxi/julia/oxi_sysimage_jl<M.m>_py<M.m>.so``).
    2. Unversioned sysimage in shared cache (``~/.cache/oxi/julia/oxi_sysimage.so``).
    3. Legacy package-local sysimage next to ``oxi/server.jl``.

    Returns ``(sysimage_path, warning_message)``. When no sysimage is present or
    ``OXI_JULIA_NO_SYSIMAGE=1`` is set, returns ``(None, None)``.
    """
    if os.environ.get("OXI_JULIA_NO_SYSIMAGE", "").strip().lower() in ("1", "true", "yes"):
        return None, None

    live_jl_str = julia_version if julia_version is not None else get_julia_version(julia_bin)
    live_py_str = (
        python_version
        if python_version is not None
        else f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    )

    shared_dir = cache_dir if cache_dir is not None else default_sysimage_dir()
    pkg_dir = package_dir or os.path.dirname(os.path.abspath(__file__))

    candidates: list[tuple[str, str]] = [
        sysimage_paths(shared_dir, julia_version=live_jl_str, python_version=live_py_str),
        sysimage_paths(shared_dir),
    ]
    if pkg_dir != shared_dir:
        candidates.append(sysimage_paths(pkg_dir))

    last_warning: str | None = None
    seen: set[str] = set()
    for so_path, meta_path in candidates:
        if so_path in seen:
            continue
        seen.add(so_path)
        if not os.path.isfile(so_path):
            continue
        resolved, warning = _validate_sysimage_meta(so_path, meta_path, live_jl_str, live_py_str)
        if resolved:
            return resolved, None
        if warning:
            last_warning = warning

    return None, last_warning


def build_julia_command(
    argv: list[str] | None = None,
    *,
    julia_bin: str = "julia",
    sysimage_path: str | None = None,
) -> list[str]:
    """Build the ``julia [--sysimage ...] oxi/server.jl ...`` command forwarding all CLI flags."""
    serverfile = os.path.join(os.path.dirname(os.path.abspath(__file__)), "server.jl")
    raw_args = list(sys.argv[1:] if argv is None else argv)
    clean_args = [a for a in raw_args if a not in ("--julia", "--jl")]
    cmd = [julia_bin]
    if sysimage_path:
        cmd.extend(["--sysimage", sysimage_path])
    cmd.append(serverfile)
    cmd.extend(clean_args)
    return cmd


async def main(argv: list[str] | None = None) -> int:
    julia_bin = shutil.which("julia")
    if not julia_bin:
        print(
            "\033[31m[OxiServer Julia]\033[0m 'julia' executable not found in PATH. "
            "Install Julia (https://julialang.org/downloads/) or use --cpp / --python.",
            file=sys.stderr,
        )
        return 1

    sysimage_path, sysimage_warning = resolve_julia_sysimage(julia_bin=julia_bin)
    if sysimage_warning:
        print(f"\033[33m[OxiServer Julia]\033[0m ⚠️  {sysimage_warning}", file=sys.stderr)

    cmd = build_julia_command(argv, julia_bin=julia_bin, sysimage_path=sysimage_path)
    env = os.environ.copy()
    env.setdefault("OXI_PYTHON", sys.executable)
    if sysimage_path:
        env.setdefault("JULIA_CONDAPKG_BACKEND", "Null")
        env.setdefault("JULIA_PYTHONCALL_EXE", env["OXI_PYTHON"])

    is_info_cli = any(flag in cmd for flag in ("--help", "-v", "--version"))
    if not is_info_cli:
        if sysimage_path:
            print(f"🚀 Launching Julia server (AOT sysimage): {' '.join(cmd)}", flush=True)
        else:
            print(
                f"🚀 Launching Julia server: {' '.join(cmd)} "
                "(JIT warmup may take a few seconds; run 'oxibuild --julia' for <1s startup)",
                flush=True,
            )

    process = await asyncio.create_subprocess_exec(*cmd, env=env)
    loop = asyncio.get_running_loop()

    def _forward_signal(sig: int) -> None:
        if process.returncode is None:
            try:
                # Julia's Base.exit_on_sigint(false) handles SIGINT cleanly (running
                # run_server's finally block to shut down the Python ASGI worker);
                # translate SIGTERM to SIGINT so graceful lifespan.shutdown runs.
                target_sig = signal.SIGINT if sig == signal.SIGTERM else sig
                process.send_signal(target_sig)
            except ProcessLookupError:
                pass

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, _forward_signal, sig)
        except NotImplementedError:
            pass

    try:
        rc = await process.wait()
        return int(rc)
    except KeyboardInterrupt:
        _forward_signal(signal.SIGINT)
        try:
            return int(await asyncio.wait_for(process.wait(), timeout=5.0))
        except asyncio.TimeoutError:
            process.kill()
            return int(await process.wait())


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
