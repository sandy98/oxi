# Changelog

All notable changes to **Oxi** (`OxiServer` & `OxiApp`) will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

---

## [1.6.09] - 2026-12-18 — PyPI Project Links Metadata

### Added
- **PyPI project URLs (`pyproject.toml`)**: Added `[project.urls]` metadata (`Homepage`, `Repository`, `Documentation`, `Changelog`, and `Issues`) so repository, docs, changelog, and issue tracker links appear in the PyPI project sidebar.

---

## [1.6.08] - 2026-12-18 — Changelog, Packaging & Release Workflow

### Added
- **Project changelog (`CHANGELOG.md`)**: Introduced a root Keep a Changelog file starting from `1.6.07`.
- **Read the Docs changelog integration (`docs/changelog.md`, `docs/index.md`)**: Included `CHANGELOG.md` directly in Sphinx documentation via MyST `{include}` under **Project History**.
- **Release automation skill & guidelines (`.agents/skills/release-oxi/SKILL.md`, `AGENTS.md`)**: Added a repeatable workspace release workflow for version bumping, changelog updates, GitHub sync, and PyPI publishing.

### Changed
- **Source distribution manifest (`MANIFEST.in`)**: Included `CHANGELOG.md` in PyPI `.tar.gz` source distributions alongside `README.md` and `LICENSE`.

---

## [1.6.07] - 2026-12-18 — Unified Server Configuration Mechanism

### Added
- **Unified `config.json` loader (`oxi/config.py`)**: Added `DEFAULT_CONFIG`, `load_config(base_dir=None)`, `reload_config(base_dir=None)`, and `save_config(...)` so all three server engines (`server.py`, `server.jl`, `src/server.cpp`), `oxi/static.py`, and `OxiApp` share a single source of truth for runtime configuration.
- **Automatic `CWD/config.json` discovery & partial overrides**: At module load time, `oxi/config.py` checks for `config.json` in the current working directory and merges its entries on top of `DEFAULT_CONFIG`, allowing minimal per-project overrides (e.g., `{"static_dir": "public"}`) without dropping unspecified defaults.

### Changed
- **C++ engine (`oxi/src/server.cpp`)**: Replaced temporary `current_path(exe_dir)` directory switching during Python initialization with direct insertion of `exe_dir` into Python's `sys.path`, preserving the user's working directory so `config.py` loads `CWD/config.json` before C++ caches `server.CONFIG`.
- **Python server & static handler (`oxi/server.py`, `oxi/static.py`)**: Switched to package-first imports of `oxi.config` (with standalone fallback) and reused the already-loaded `CONFIG` dictionary in `oxi/static.py` to avoid duplicate `config.json` parsing.
- **Julia engine (`oxi/server.jl`)**: Updated `load_config()` to merge `config.json` over `default_config` via `merge(...)` rather than replacing the dictionary.

### Fixed
- Prevented partial `config.json` files from causing `KeyError` crashes in `oxi/static.py` and `oxi/server.jl`.
- Always populated `CONFIG["version"]` from `oxi._version.__version__`, preventing potential `KeyError: "version"` lookups in `OxiApp.error()` and server error footers.
- Added graceful fallback to `DEFAULT_CONFIG` with a single `stderr` warning when `CWD/config.json` contains malformed or non-object JSON.
