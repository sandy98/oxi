# -*- coding: utf-8 -*-
"""Build and clean native OxiServer engines (C++23 binary & Julia AOT sysimage)."""

import argparse
import datetime
import glob
import json
import os
import platform
import re
import shutil
import subprocess
import sys

try:
    from ._version import __version__ as OXI_VERSION
except ImportError:
    _pkg_dir = os.path.dirname(os.path.abspath(__file__))
    if _pkg_dir not in sys.path:
        sys.path.insert(0, _pkg_dir)
    from _version import __version__ as OXI_VERSION


def _major_minor(version_str: str | None) -> str | None:
    if not version_str:
        return None
    parts = version_str.strip().split(".")
    if len(parts) < 2:
        return None
    return f"{parts[0]}.{parts[1]}"


def default_sysimage_dir() -> str:
    """Return the shared per-user cache directory for Oxi Julia AOT sysimages.

    Stored outside ``site-packages`` (default: ``~/.cache/oxi/julia``) so a
    single compiled sysimage is reused across all virtualenvs and survives
    ``pip install --upgrade oxi``. Override with ``OXI_JULIA_SYSIMAGE_DIR``.
    """
    override = os.environ.get("OXI_JULIA_SYSIMAGE_DIR", "").strip()
    if override:
        return os.path.expanduser(override)
    xdg_cache = os.environ.get("XDG_CACHE_HOME", "").strip() or os.path.join(os.path.expanduser("~"), ".cache")
    return os.path.join(xdg_cache, "oxi", "julia")


def sysimage_filename(
    julia_version: str | None = None,
    python_version: str | None = None,
) -> str:
    """Return the platform-appropriate filename for the Oxi Julia sysimage."""
    system = platform.system()
    ext = ".dylib" if system == "Darwin" else (".dll" if system == "Windows" else ".so")
    jl_mm = _major_minor(julia_version)
    py_mm = _major_minor(python_version)
    if jl_mm and py_mm:
        return f"oxi_sysimage_jl{jl_mm}_py{py_mm}{ext}"
    return f"oxi_sysimage{ext}"


def sysimage_paths(
    cache_dir: str | None = None,
    *,
    julia_version: str | None = None,
    python_version: str | None = None,
) -> tuple[str, str]:
    """Return ``(sysimage_path, meta_path)`` in ``cache_dir`` (default: shared user cache)."""
    base = cache_dir if cache_dir is not None else default_sysimage_dir()
    fname = sysimage_filename(julia_version=julia_version, python_version=python_version)
    stem = os.path.splitext(fname)[0]
    return (
        os.path.join(base, fname),
        os.path.join(base, f"{stem}.meta.json"),
    )


def _available_memory_mib() -> float | None:
    """Return available system memory in MiB on Linux (from ``/proc/meminfo``), else ``None``."""
    try:
        with open("/proc/meminfo", encoding="utf-8") as fd:
            for line in fd:
                if line.startswith("MemAvailable:"):
                    parts = line.split()
                    if len(parts) >= 2:
                        return int(parts[1]) / 1024.0
    except OSError:
        pass
    return None


def get_julia_version(julia_bin: str = "julia") -> str | None:
    """Return the installed Julia version string (e.g. ``'1.11.3'``) or ``None``."""
    try:
        proc = subprocess.run(
            [julia_bin, "--version"],
            text=True,
            capture_output=True,
            timeout=10,
            check=False,
        )
        if proc.returncode != 0:
            return None
        match = re.search(r"(\d+\.\d+\.\d+)", proc.stdout or proc.stderr or "")
        return match.group(1) if match else None
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        return None


def check_cpp23(compiler: str) -> bool:
    """Check if the compiler supports C++23."""
    try:
        code = "#include <generator>\nint main() { return 0; }"
        proc = subprocess.run(
            [compiler, "-std=c++23", "-x", "c++", "-", "-o", "/dev/null"],
            input=code,
            text=True,
            capture_output=True,
            check=False,
        )
        return proc.returncode == 0
    except FileNotFoundError:
        return False


def is_real_binary(path: str) -> bool:
    """Check if the file is the real compiled binary, not the stub."""
    if not os.path.exists(path):
        return False
    try:
        # The real binary is an ELF/Mach-O executable (large).
        # The stub is a tiny text file (< 1 KB).
        return os.path.getsize(path) > 4096
    except OSError:
        return False


def find_compiler() -> str | None:
    """Find a C++23 compatible compiler."""
    print("🔍 Checking for a C++23 compatible compiler...")
    compilers = ["g++", "g++-14", "g++-13", "clang++", "clang++-18", "clang++-17"]

    for c in compilers:
        if check_cpp23(c):
            return c

    print("\n❌ No C++23 compatible compiler found.")
    print("OxiServer requires C++23 (specifically for <generator>).")

    if platform.system() == "Linux" and ("Ubuntu" in platform.version() or os.path.exists("/etc/lsb-release")):
        print("\n💡 On Ubuntu 22.04, you can install GCC 14 by running:")
        print("   sudo add-apt-repository ppa:ubuntu-toolchain-r/test")
        print("   sudo apt update")
        print("   sudo apt install g++-14")
        print("   sudo update-alternatives --install /usr/bin/g++ g++ /usr/bin/g++-14 100")
    elif platform.system() == "Darwin":
        print("\n💡 On macOS, install the latest Xcode Command Line Tools:")
        print("   xcode-select --install")
    else:
        print("\n💡 Please install GCC 13+ or Clang 16+.")
    return None


def clean_cpp(package_dir: str) -> int:
    """Clean the compiled C++ engine and restore ``oxi/server`` to the stub."""
    print("🧹 Cleaning the C++ engine...")
    try:
        subprocess.run(["make", "clean"], cwd=package_dir, check=True)
        print("✅ Cleaned. The 'server' binary has been restored to the placeholder.")
        return 0
    except subprocess.CalledProcessError as e:
        print(f"\n❌ Clean failed (Exit code {e.returncode}).")
        return 1


def build_cpp(package_dir: str) -> int:
    """Compile the C++23 OxiServer engine via ``make``."""
    server_path = os.path.join(package_dir, "server")
    stub_path = os.path.join(package_dir, "server.stub")

    compiler = find_compiler()
    if not compiler:
        return 1

    print(f"✅ Found {compiler} with C++23 support.")

    # Respect make philosophy: only remove the stub, not a real binary
    if os.path.exists(server_path) and not is_real_binary(server_path):
        os.remove(server_path)
        print("🧹 Removed placeholder stub.")

    print(f"🔨 Running make in {package_dir}...")

    env = os.environ.copy()
    env["CXX"] = compiler

    try:
        subprocess.run(["make"], cwd=package_dir, env=env, check=True)
        print(f"\n🚀 Success! The 'server' binary is ready at: {server_path}")
        print("   Run it from anywhere with: oxiserver apps.demo:app")
        return 0
    except subprocess.CalledProcessError as e:
        print(f"\n❌ Compilation failed (Exit code {e.returncode}).")
        # Self-healing: restore the stub if the build fails
        if os.path.exists(stub_path):
            shutil.copy(stub_path, server_path)
            os.chmod(server_path, 0o755)
            print("🩹 Restored placeholder stub due to build failure.")
        return 1


def clean_julia_sysimage(package_dir: str, *, cache_dir: str | None = None) -> int:
    """Remove compiled Julia AOT sysimages and metadata from shared cache and package dir."""
    dirs_to_check = [cache_dir if cache_dir is not None else default_sysimage_dir()]
    if package_dir and package_dir not in dirs_to_check:
        dirs_to_check.append(package_dir)

    removed = False
    for d in dirs_to_check:
        if not os.path.isdir(d):
            continue
        for path in sorted(glob.glob(os.path.join(d, "oxi_sysimage*"))):
            if os.path.isfile(path):
                os.remove(path)
                print(f"🧹 Removed {path}")
                removed = True
    if not removed:
        print("ℹ️  No Julia sysimage found to clean.")
    else:
        print("✅ Julia sysimage cleaned. 'oxiserver --julia' will use standard JIT startup.")
    return 0


def build_julia_sysimage(
    package_dir: str,
    *,
    julia_bin: str | None = None,
    cache_dir: str | None = None,
) -> int:
    """Compile a shared AOT Julia sysimage via ``PackageCompiler.create_sysimage``."""
    resolved_julia = julia_bin or shutil.which("julia")
    if not resolved_julia:
        print(
            "❌ 'julia' executable not found in PATH.\n"
            "   Install Julia from https://julialang.org/downloads/ and re-run: oxibuild --julia",
            file=sys.stderr,
        )
        return 1

    julia_ver = get_julia_version(resolved_julia)
    if not julia_ver:
        print(f"❌ Could not determine Julia version from '{resolved_julia} --version'.", file=sys.stderr)
        return 1

    py_exe = os.environ.get("OXI_PYTHON") or sys.executable
    py_ver = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"

    target_cache = cache_dir if cache_dir is not None else default_sysimage_dir()
    os.makedirs(target_cache, exist_ok=True)
    so_path, meta_path = sysimage_paths(target_cache, julia_version=julia_ver, python_version=py_ver)
    tmp_so_path = so_path + ".tmp"

    precompile_script = os.path.join(package_dir, "julia_precompile.jl")
    if not os.path.isfile(precompile_script):
        print(f"❌ Missing precompile workload script: {precompile_script}", file=sys.stderr)
        return 1

    avail_mib = _available_memory_mib()
    if avail_mib is not None and avail_mib < 2560.0:
        print(
            f"⚠️  Low free RAM detected ({avail_mib / 1024:.2f} GiB available). "
            "PackageCompiler typically needs ~2.5–3.5 GiB during LLVM codegen; "
            "consider closing heavy apps (browsers/IDEs) if compilation is OOM-killed.",
            file=sys.stderr,
        )

    print(f"🔍 Found Julia {julia_ver} at {resolved_julia}")
    print(f"🐍 Pinning PythonCall to {py_exe} (Python {py_ver})")
    print(f"📁 Shared sysimage cache: {target_cache}")
    print(f"🔨 Building AOT Julia sysimage at {so_path} (this may take several minutes)...")

    env = os.environ.copy()
    env.setdefault("JULIA_CONDAPKG_BACKEND", "Null")
    env.setdefault("JULIA_PYTHONCALL_EXE", py_exe)
    env["OXI_PYTHON"] = py_exe

    julia_code = (
        "import Pkg\n"
        "for pkg in (\"JSON\", \"PythonCall\", \"PackageCompiler\")\n"
        "    if Base.find_package(pkg) === nothing\n"
        "        println(\"📦 Installing Julia package: \", pkg)\n"
        "        Pkg.add(pkg)\n"
        "    end\n"
        "end\n"
        "using PackageCompiler\n"
        "PackageCompiler.create_sysimage(\n"
        "    [:JSON, :PythonCall];\n"
        f"    sysimage_path={json.dumps(tmp_so_path)},\n"
        f"    precompile_execution_file={json.dumps(precompile_script)},\n"
        "    sysimage_build_args=`-O1`,\n"
        ")\n"
    )

    try:
        subprocess.run([resolved_julia, "-e", julia_code], cwd=package_dir, env=env, check=True)
        os.replace(tmp_so_path, so_path)
    except (subprocess.CalledProcessError, OSError) as exc:
        if os.path.exists(tmp_so_path):
            try:
                os.remove(tmp_so_path)
            except OSError:
                pass
        print(f"\n❌ Julia sysimage compilation failed: {exc}", file=sys.stderr)
        return 1

    meta = {
        "julia_version": julia_ver,
        "python_executable": py_exe,
        "python_version": py_ver,
        "oxi_version": OXI_VERSION,
        "built_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    with open(meta_path, "w", encoding="utf-8") as fd:
        json.dump(meta, fd, indent=2)
        fd.write("\n")

    size_mb = os.path.getsize(so_path) / (1024 * 1024)
    print(f"\n🚀 Success! Shared Julia AOT sysimage ready at: {so_path} ({size_mb:.1f} MB)")
    print(f"📝 Metadata written to: {meta_path}")
    print("   Every virtualenv on this machine using Julia "
          f"{_major_minor(julia_ver)} + Python {_major_minor(py_ver)} will reuse it automatically!")
    return 0


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="oxibuild",
        description="Compile or clean OxiServer native engines (C++23 binary and/or Julia AOT sysimage).",
    )
    parser.add_argument(
        "action",
        nargs="?",
        default="build",
        choices=["build", "clean"],
        help="Action to perform: 'build' (default) or 'clean'",
    )
    parser.add_argument(
        "--cpp",
        action="store_true",
        help="Target the C++23/OpenSSL engine (default when no engine flag is passed)",
    )
    parser.add_argument(
        "--julia",
        "--jl",
        dest="julia",
        action="store_true",
        help="Target the shared Julia AOT sysimage (via PackageCompiler.create_sysimage)",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="Target both the C++23 engine and the Julia AOT sysimage",
    )
    parser.add_argument(
        "--clean",
        dest="clean_flag",
        action="store_true",
        help="Alias for the 'clean' action (e.g. 'oxibuild --julia --clean')",
    )

    args = parser.parse_args(argv)
    action = "clean" if args.clean_flag else args.action

    target_cpp = args.all or args.cpp or not args.julia
    target_julia = args.all or args.julia

    package_dir = os.path.dirname(os.path.abspath(__file__))
    rc = 0

    if target_cpp:
        rc = clean_cpp(package_dir) if action == "clean" else build_cpp(package_dir)
        if rc != 0:
            sys.exit(rc)

    if target_julia:
        rc = clean_julia_sysimage(package_dir) if action == "clean" else build_julia_sysimage(package_dir)
        if rc != 0:
            sys.exit(rc)


if __name__ == "__main__":
    main()
