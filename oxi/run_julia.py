# -*- coding: utf-8 -*-
"""Launcher for the OxiServer Julia ASGI/WSGI engine (``oxi/server.jl``)."""

import asyncio
import os
import shutil
import signal
import sys


def build_julia_command(argv: list[str] | None = None, *, julia_bin: str = "julia") -> list[str]:
    """Build the ``julia oxi/server.jl ...`` command forwarding all CLI flags."""
    serverfile = os.path.join(os.path.dirname(os.path.abspath(__file__)), "server.jl")
    raw_args = list(sys.argv[1:] if argv is None else argv)
    clean_args = [a for a in raw_args if a not in ("--julia", "--jl")]
    return [julia_bin, serverfile, *clean_args]


async def main(argv: list[str] | None = None) -> int:
    julia_bin = shutil.which("julia")
    if not julia_bin:
        print(
            "\033[31m[OxiServer Julia]\033[0m 'julia' executable not found in PATH. "
            "Install Julia (https://julialang.org/downloads/) or use --cpp / --python.",
            file=sys.stderr,
        )
        return 1

    cmd = build_julia_command(argv, julia_bin=julia_bin)
    env = os.environ.copy()
    env.setdefault("OXI_PYTHON", sys.executable)

    if not any(flag in cmd[2:] for flag in ("--help", "-v", "--version")):
        print(
            f"🚀 Launching Julia server: {' '.join(cmd)} (JIT warmup may take a few seconds...)",
            flush=True,
        )

    process = await asyncio.create_subprocess_exec(*cmd, env=env)
    loop = asyncio.get_running_loop()

    def _forward_signal(sig: int) -> None:
        if process.returncode is None:
            try:
                # Julia's Base.exit_on_sigint(true) handles SIGINT cleanly (running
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
