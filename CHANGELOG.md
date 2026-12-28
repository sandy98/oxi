# Changelog

All notable changes to **Oxi** (`OxiServer` & `OxiApp`) will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

---

## [2.9.7] - 2026-12-28 — PWA `offline.html` Fallback for Demo App & `makeapp` Scaffolding

### Added
- **PWA `offline.html` fallback (`oxi/apps/static/offline.html`, `oxi/scaffolding.py`)**: Added a self-contained, mobile-first `offline.html` fallback page (with **Try Again**, **Back to Home**, and automatic reload when the browser regains connectivity) to both `oxi/apps/static/` (Demo App & `makeapp --demo`) and default `makeapp` scaffolded projects (`build_offline_html()`).
- **Service Worker offline navigation fallback (`oxi/apps/static/sw.js`, `oxi/scaffolding.py`)**: Precached `/offline.html` during `install` (bumping Demo App cache to `oxi-demo-v3`) and served `/offline.html` for uncached HTML/navigation requests when offline.
- **Tests (`tests/test_scaffolding.py`)**: Added assertions verifying `static/offline.html` and `/offline.html` service worker wiring in both plain and `--demo` scaffolded projects.

---

## [2.9.6] - 2026-12-28 — `makeapp` Far-Right Navbar Auth Alignment & Dismissible Flashes

### Fixed
- **Navbar auth widget alignment & sizing (`oxi/scaffolding.py`)**: Pinned `.oxi-nav-auth` flush to the far right of `<flex-menu>` in landscape (`@media (min-width: 960px)`, `position: fixed; top: 0; right: 0.6rem; height: 26px; z-index: 10001;`) with compact `20px` inputs/buttons to prevent vertical protrusion, and stacked it cleanly at full width inside the hamburger drawer on portrait viewports (`< 960px`).

### Added
- **Dismissible flash messages (`oxi/scaffolding.py`)**: Added a right-aligned `×` close button (`.flash-close`) to `.flash` banners in `templates/layout.html` so users can dismiss notifications with a click.

---

## [2.9.5] - 2026-12-28 — `makeapp` Auth/Users Scaffolding, C++ SVG MIME Types & Pylance Cleanup

### Added
- **Starter Auth & Users CRUD in `makeapp` (`oxi/scaffolding.py`)**: Default scaffolded projects now include a SQLite `users` table (`User(OxiModel)` in `data/app.sqlite`) auto-seeded with two `scrypt`-hashed accounts (`user` / `user`, `user@oximail.com`, role `user`; and `admin` / `admin`, `admin@oximail.com`, role `admin`), far-right `<flex-menu>` navbar login/logout widgets (inline CSRF-protected login form when logged out; `fullname` + `Logout` when signed in), a conditional **Users** `<menu-list>` (`View/Edit` for admins, `View` for regular users), and role-enforced `/users` view/create/edit/delete pages (`templates/users.html`, `templates/user_edit.html`).
- **Tests & Docs (`tests/test_scaffolding.py`, `docs/studio.md`, `docs/locale/{es,it}/LC_MESSAGES/studio.po`)**: Added end-to-end ASGI auth/role/CRUD tests for scaffolded projects and updated English, Spanish, and Italian documentation.

### Fixed
- **C++ engine web MIME types (`oxi/src/server.cpp`)**: Added `.svg` (`image/svg+xml`), `.webp`, `.woff2`, `.woff`, `.mjs`, `.webmanifest`, `.xml`, `.pdf`, and `.wasm` to `get_mime_type()` so SVG logos and modern web assets render properly in browsers on the C++ engine.
- **`OxiModelMeta` Pylance annotations (`oxi/model.py`)**: Declared `_fields: dict[str, Field]` and `__table__: str` on `OxiModelMeta`, clearing all 3 Pylance diagnostics.

---

## [2.9.4] - 2026-12-28 — Refactored `makeapp` (`layout.html` Inheritance & Standalone `--demo` Copy)

### Changed
- **`makeapp` / `oxi.scaffolding` template inheritance & sticky layout (`oxi/scaffolding.py`)**: Refactored default project scaffolding to use `TemplateLight` `{#extends "layout.html" #}` / `{#block contents #}` inheritance (`templates/layout.html`, `index.html`, `contents.html`, `about.html`) with the same mobile-first sticky navbar + footer + vertically scrollable `<main class="oxi-main">` (`100dvh`) shell as the Demo App (without the language selector).
- **Standalone `--demo` copy mode (`makeapp <name> --demo`)**: Instead of mounting `demo.py` inside a wrapper `app.py`, `--demo` now copies the complete, self-contained Demo App (`app.py`, `static/`, `templates/`, `locales/`) directly into the target directory so users can run `oxiserver app:app --dev` and customize it freely.
- **Tests & Docs (`tests/test_scaffolding.py`, `docs/studio.md`, `docs/locale/{es,it}/LC_MESSAGES/studio.po`)**: Updated scaffolding unit tests (including rendering all generated child templates) and refreshed English, Spanish, and Italian documentation.

---

## [2.9.3] - 2026-12-27 — Demo App Template Inheritance, Sticky Mobile Shell & Iframe Framing

### Changed
- **Demo App layout inheritance (`oxi/apps/demo.py`, `oxi/apps/templates/layout.html` + 16 child templates)**: Refactored all non-static Demo App HTML routes (`/`, `/home`, `/about`, `/nada`, `/test_visitors`, `/test_error`, `/showtime`, `/auth`, `/auth/dashboard`, `/auth/admin`, `/notes`, `POST /handle_form`, `/links_list`, `/login_test`, `/chatroom`, `/echoroom`) to extend a central `layout.html` via `TemplateLight` `{#extends}` / `{#block contents #}`.
- **Mobile-first sticky shell & navbar language switcher (`oxi/apps/static/css/index.css`, `oxi/apps/templates/layout.html`)**: Kept the `<flex-menu>` navbar and footer always visible with vertical scrolling in `<main class="oxi-main">` (`100dvh`, top breathing clearance), and moved the **🌐 EN / ES / IT** language switcher into a native `<flex-menu>` `<menu-list>` dropdown so it works cleanly across all routes in both landscape and portrait.
- **Iframe framing for External Apps, Admin UI, VisualOxi, Metrics & CGI/PHP (`oxi/apps/templates/iframe.html`, `/ext/<app_key>`)**: Added reusable iframe wrapper routes for `/ext/admin`, `/ext/visualform`, `/ext/metrics`, `/ext/wsgi`, `/ext/flask`, `/ext/simple_asgi`, `/ext/fast_app`, `/ext/tina`, `/ext/php_info`, and all `/cgi-bin/*` demos while keeping **Static Contents** direct to avoid parent-directory nesting.
- **Packaging hygiene (`MANIFEST.in`, `pyproject.toml`)**: Explicitly excluded `.venv` directories (including `oxi/apps/.venv`) from PyPI wheel and sdist distributions.

---

## [2.9.1] - 2026-12-27 — Visible Multilingual Docs Switcher & Locale-Aware Demo Docs Links

### Added
- **Visible `🌐 English · Español · Italiano` docs switcher (`docs/conf.py`)**: Added an always-visible Furo top announcement bar highlighting the active language and preserving the current subpage & anchor when switching between `/en/`, `/es/`, and `/it/` on Read the Docs.
- **Locale-aware Docs links (`oxi/apps/demo.py`, `oxi/apps/templates/index.html`, `README.md`)**: Demo App **Docs** links on `/` and `/about` now point to `https://oxi.readthedocs.io/{locale}/latest/`, and `README.md` includes direct English, Spanish, and Italian documentation links under the header badges.

---

## [2.9.0] - 2026-12-26 — Multilingual Sphinx Documentation (`en`, `es`, `it`)

### Added
- **Spanish (`es`) and Italian (`it`) Sphinx documentation (`docs/conf.py`, `docs/locale/{es,it}/LC_MESSAGES/*.po`, `docs/update_i18n.sh`)**: Enabled Sphinx `gettext` i18n (`locale_dirs = ['locale/']`, `gettext_compact = False`) and translated all 8 narrative documentation guides (`index`, `credits`, `quickstart`, `architecture`, `oxiapp`, `realtime`, `forms_sessions`, `studio` — 505 entries each in Spanish and Italian), verified with strict `sphinx -W` builds across `en`, `es`, and `it`. Ready for Read the Docs multi-language publishing (`/en/`, `/es/`, `/it/`).

---

## [2.8.0] - 2026-12-26 — Zero-Dependency Internationalization (`oxi.i18n`) & Demo App EN/ES/IT Switcher

### Added
- **Zero-dependency i18n engine (`oxi/i18n.py`)**: Added pluggable `I18nBackend` protocol with `JSONI18nBackend` (auto-reload on file mtime), `DictI18nBackend`, and stdlib `GettextI18nBackend` (`.mo`), RFC 9110 `Accept-Language` negotiation (`parse_accept_language`, `negotiate_locale` with `q`-weights & region fallback), nested keys, safe `{placeholder}` interpolation, `tn()` pluralization (`zero` / `one` / `other`), and `TranslationAccessor` supporting dot notation (`{{ t.hero.welcome }}`), pipe filter (`{{ "hero.welcome"|t }}`), and callable (`t("greet", name=...)`) idioms.
- **`OxiApp` & config integration (`oxi/oxiapp.py`, `oxi/config.py`, `oxi/__init__.py`)**: Added opt-in `OxiApp(..., i18n=..., default_locale="en")`, request-scoped `app.locale` (`?lang=` → session → `oxi_lang` cookie → `Accept-Language` → `default_locale`), `app.set_locale()`, `app.t()`, `app.tn()`, `app._()`, and automatic injection of `t`, `_`, `tn`, `locale`, and `locales` into `app.render()` / `app.render_string()`.
- **Demo App EN / ES / IT switcher (`oxi/apps/demo.py`, `oxi/apps/templates/index.html`, `oxi/apps/locales/{en,es,it}.json`, `MANIFEST.in`)**: Added live `EN | ES | IT` language switcher pills on `/` and `/about` backed by `/lang/<code:str>` with cookie/session persistence.
- **Tests & Docs (`tests/test_i18n.py`, `docs/forms_sessions.md`, `docs/api.md`, `README.md`)**: Added 8 unit/ASGI integration tests and full documentation for `oxi.i18n`.

---

## [2.7.3] - 2026-12-26 — Credits & Acknowledgements (Docs & Demo App)

### Added
- **Credits & Acknowledgements (`docs/credits.md`, `docs/index.md`, `README.md`, `oxi/apps/demo.py`)**: Added a dedicated Credits page to the Sphinx documentation (under *Project History*), a Credits section to `README.md`, and a Credits & Acknowledgements card to the Demo App's `/about` page recognizing **Eduardo Vieyra** (*Writing a Python Web Server From Scratch — HTTP & WebSocket*) and **Ned Batchelder** (*A Template Engine / Templite* in *500 Lines or Less*).

---

## [2.7.2] - 2026-12-26 — Zero Pylance Diagnostics Across `oxi/tina/` & Version Re-Export

### Fixed
- **Clean `oxi.tina.__version__` re-export (`oxi/tina/__init__.py`)**: Directly re-exports `__version__` from `oxi._version` (with quote-stripping fallback when imported standalone), eliminating stray quotes.
- **Zero Pylance diagnostics across `oxi/tina/` (`template.py`, `mp4parser.py`, `utils.py`, `tinapp.py`, `tinaserver.py`)**: Cleared all 116 Pylance type diagnostics (including real bug fixes: `mp4parser.stream_range` empty-`beginner` assignment, `TinApp.scaffold` mutable default & `menu_items=None` guard, `tinaserver.main_sigint_handler(_signum, _frame)` signal signature, `os.cpu_count() or 1`, and `os.sys` → `sys`).

---

## [2.7.1] - 2026-12-26 — Pylance Type-Annotation Cleanup in `oxi/tina/template.py`

### Fixed
- **Pylance type annotations in `oxi/tina/template.py`**: Updated optional parameter annotations (`X = None` → `X | None = None`) on `DropdownMenu`, `MenuBar`, `NavBar`, `Head`, and `Body`, narrowed `render_template(...)` return values in `swiss_army_knife()` and `test1()`, and annotated fallback imports cleanly.

---

## [2.7.0] - 2026-12-26 — `TemplateLight` Inheritance (`{#extends}`, `{#block}`, `{#endblock}`, `{#super}`)

### Added
- **Zero-dependency template inheritance in `TemplateLight` (`oxi/tina/template.py`)**: Added Jinja-style `{#extends "layout.html" #}`, `{#block name #} ... {#endblock #}` (plus optional closing `{#endblock name #}` and shorthand `{#extends "layout.html"}` / `{#block name}` / `{#endblock}`), and `{#super #}` / `{{ super() }}` parent block composition. Supports multi-level inheritance chains, nested blocks, combined `{#include ... #}` + `{#extends ... #}` layouts, automatic mtime cache invalidation across parent & included files, path-traversal protection, and circular inheritance detection.
- **Tests & Docs (`tests/test_templates.py`, `docs/forms_sessions.md`)**: Added full coverage for single- and 3-level inheritance, `{#super #}` / `{{ super() }}`, layout+include mtime cache reload, and traversal/cycle/syntax error guards.

---

## [2.6.1] - 2026-12-26 — Remove Stale `global_loop` Shutdown Warning in Julia

### Fixed
- **Clean Julia `error.log` on `CTRL-C` (`oxi/server.jl`)**: Removed two leftover `global_loop.stop()` / `global_loop.close()` blocks from `run_server()` that logged `UndefVarError(:global_loop, ..., Main.OxiServer)` on every graceful interrupt; all three engines now exit with clean 0-byte `error.<timestamp>.log` files on normal runs.

---

## [2.6.0] - 2026-12-26 — Unified Access & Error File Logging + Shutdown Archiving

### Added
- **Unified file logging across all 3 engines (`oxi/server.py`, `oxi/src/server.cpp`, `oxi/server.jl`)**: All three engines (`--python`, `--cpp`, `--julia`) now mirror access and error output to `logs/access.log` and `logs/error.log` (creating `logs/` automatically, stripping ANSI color codes from log files while preserving colorful terminal output). Python uses stdlib `logging` (`oxi.access` & `oxi.error` loggers with `FileHandler` in append mode); C++ and Julia use mutex/lock-protected file streams.
- **Automatic shutdown log archiving**: On graceful exit (`SIGINT`/`SIGTERM`), the primary engine flushes, closes, and renames `logs/access.log` and `logs/error.log` to `logs/access.<YYYY-MM-DD_HH-MM-SS>.log` and `logs/error.<YYYY-MM-DD_HH-MM-SS>.log` (with `_<pid>` collision guard). In hybrid C++/Julia modes, the embedded/worker Python process appends without prematurely rotating.
- **Conformance & docs (`tests/test_conformance.py`, `README.md`, `docs/architecture.md`)**: Added check #10 to the shared multi-engine conformance suite verifying `logs/access.log` & `logs/error.log` creation, ANSI-free request entries, and shutdown timestamp archiving across all engines.

### Changed
- **Silenced legacy `oxi/tina/` console output (`oxi/tina/tinaserver.py`, `oxi/tina/formhandler.py`)**: Commented out 69 legacy `print()` statements (including `WSGI: (PID ...) ...`) so all request/error logging is owned cleanly by OxiServer.

---

## [2.5.4] - 2026-12-26 — Shared Per-User Julia Sysimage Cache & Low-RAM Safeguards

### Changed
- **Shared Julia AOT sysimage cache (`oxi/build_binary.py`, `oxi/run_julia.py`)**: Moved compiled Julia sysimages from per-venv `site-packages/oxi/` to a shared per-user cache (`~/.cache/oxi/julia/oxi_sysimage_jl<M.m>_py<M.m>.{so|dylib|dll}` + `.meta.json`, overridable via `OXI_JULIA_SYSIMAGE_DIR`, with fallback to legacy package-local sysimages). A single `oxibuild --julia` build is now reused across every virtualenv on the machine and survives `pip install --upgrade oxi`.
- **Lower peak LLVM memory & RAM pre-check (`oxi/build_binary.py`)**: Passed `sysimage_build_args=\`-O1\`` to `PackageCompiler.create_sysimage` to reduce peak RAM and compile time, and added a `/proc/meminfo` free-RAM check warning when `< 2.5 GiB` is available before compilation starts.
- **Tests & Docs (`tests/test_julia_bridge.py`, `README.md`, `docs/quickstart.md`, `docs/architecture.md`)**: Added tests for shared-cache cross-venv sysimage resolution, versioned filenames, and `-O1` build args, and updated all documentation.

---

## [2.5.3] - 2026-12-26 — Julia Engine Architecture Documentation

### Changed
- **Expanded Julia engine & polyglot architecture docs (`docs/architecture.md`)**: Documented the Julia engine's full parity architecture (per-PID `OXI_JULIA_SOCK` + `SCM_RIGHTS` FD handoff, RFC 7233 `Range` 206 / `HEAD` static serving, CGI/PHP, graceful `SIGTERM` → `SIGINT` → ASGI `lifespan.shutdown`, `oxibuild --julia` AOT sysimage & `oxi_sysimage.meta.json` fallback, and `reuseport=true` multi-worker support), alongside updated C++, Python, and 3-engine ASGI Lifespan sections.

---

## [2.5.2] - 2026-12-26 — `makeapp` / `oxi-studio new` & Installable Mobile-First PWA Scaffolding

### Added
- **Friendlier project generator aliases (`pyproject.toml`, `oxi/studio.py`, `oxi/scaffolding.py`)**: Added the standalone `makeapp` console script (keeping `scaffolding` for backwards compatibility) and promoted `new` as the primary `oxi-studio` command and interactive menu label (`New OxiApp Project (new / makeapp)`), with `makeapp`, `make-app`, `make_app`, `scaffold`, and `scaffolding` all working as aliases.
- **Installable Mobile-First PWA scaffolding (`oxi/scaffolding.py`)**: Generated projects now ship with an enhanced mobile-first `static/css/styles.css` (`100dvh`, `safe-area-inset-*`, 44px touch targets, `.stack`, responsive `.grid` at `640px`/`960px`), per-project `static/manifest.json` (`display: standalone`), network-first `static/sw.js` registered in `static/js/index.js`, a customizable circular SVG stock icon (`static/img/app-icon.svg`) with project initials, bundled `app-icon-192.png` / `app-icon-512.png` / `favicon.ico`, and full PWA/OG `<head>` tags in `templates/index.html`.
- **Tests & Docs (`tests/test_scaffolding.py`, `tests/test_studio.py`, `README.md`, `docs/quickstart.md`, `docs/studio.md`)**: Verified PWA manifest, Service Worker, stock icons, mobile-first CSS, and `oxi-studio new` / `makeapp` aliases.

---

## [2.5.1] - 2026-12-26 — Direct-Script Julia Launcher Fix & English Shutdown Logs

### Fixed
- **Direct-script execution of `oxi/run_julia.py` and `oxi/build_binary.py`**: Added relative/top-level import fallback so `rundemo --jl` (which executes `oxi/run_julia.py` directly) no longer raises `ImportError: attempted relative import with no known parent package`, plus a direct-script regression test in `tests/test_julia_bridge.py`.
- **English shutdown logs in `oxi/server.jl`**: Translated the Julia engine's `CTRL-C` and graceful shutdown messages to English for consistency across all three engines.

---

## [2.5.0] - 2026-12-25 — Julia AOT Sysimage Builder (`oxibuild --julia` / `--jl`)

### Added
- **Julia AOT sysimage compilation (`oxi/build_binary.py`, `oxi/julia_precompile.jl`)**: Extended `oxibuild` with `--julia` / `--jl`, `--cpp`, `--all`, and `--clean` flags. `oxibuild --julia` installs `JSON`, `PythonCall`, and `PackageCompiler` (if missing), compiles a custom sysimage (`oxi/oxi_sysimage.{so|dylib|dll}`) using the `oxi/julia_precompile.jl` workload (atomically replacing via `.tmp`), and writes an `oxi/oxi_sysimage.meta.json` sidecar recording Julia version, Python executable/version, Oxi version, and timestamp — dropping Julia cold-start latency from ~6–10s to <1s while keeping `oxi/server.jl` dynamically editable.
- **Automatic sysimage detection & safe version fallback (`oxi/run_julia.py`)**: `oxiserver --julia` and `rundemo --julia` automatically detect `oxi_sysimage.*` and launch Julia with `--sysimage`. If `oxi_sysimage.meta.json` indicates a Julia or Python minor version mismatch (or `OXI_JULIA_NO_SYSIMAGE=1` is set), Oxi safely falls back to standard JIT with a clear rebuild prompt.
- **Tests, packaging & docs (`tests/test_julia_bridge.py`, `MANIFEST.in`, `.gitignore`, `README.md`, `docs/quickstart.md`, `docs/studio.md`)**: Added unit tests for sysimage command building, metadata version validation/fallback, cleanup, and AOT build orchestration; ensured `oxi/julia_precompile.jl` is packaged while `oxi_sysimage.*` is gitignored and excluded from PyPI distributions.

---

## [2.4.3] - 2026-12-25 — Packaging Polish & Slimmer PyPI Wheel

### Changed
- **Slimmer PyPI wheel & sdist (`MANIFEST.in`, `pyproject.toml`, `.gitignore`, `todo.md`)**: Excluded unused/legacy demo images (preserved in git), the non-portable compiled `oxi/apps/static/cgi-bin/hello` ELF binary, `*.bak`/`*.sqlite*`/`*.db`, and internal `oxi/tina/{test,testing,code_examples_from_ai}` scratch folders from packaged distributions, and added `data/` and `*.sqlite*` to `.gitignore`.

### Removed
- **Scratch static files**: Deleted `oxi/apps/static/payload.bin` and `oxi/apps/static/index.html.bak`.

---

## [2.4.2] - 2026-12-25 — Julia Graceful Shutdown (`Base.exit_on_sigint(false)`)

### Fixed
- **Julia ASGI `lifespan.shutdown` on `SIGINT`/`SIGTERM` (`oxi/server.jl`)**: Changed `Base.exit_on_sigint(true)` to `Base.exit_on_sigint(false)` in `run_server()` so `SIGINT` raises `InterruptException`, executes the `finally` block, sends `SIGTERM` to the Python IPC worker, and waits for ASGI `lifespan.shutdown` to complete cleanly. All 3 engines (`--cpp`, `--julia`, `--python`) now pass the full 9-point conformance suite (`tests/test_conformance.py`).

---

## [2.4.1] - 2026-12-25 — Julia Conformance Parity & ASGI Bridge Fixes

### Added
- **HTTP `Range` (`206 Partial Content`) & `HEAD` support in Julia static file handler (`oxi/server.jl`)**: `handle_send_file` now parses RFC 7233 `Range: bytes=start-end` headers (emitting `206 Partial Content`, `Accept-Ranges: bytes`, `Content-Range`, or `416 Range Not Satisfiable`) and skips the response body on `HEAD` requests, matching `--cpp` and `--python`.

### Fixed
- **Julia ASGI IPC empty-body serialization (`oxi/server.jl`)**: Replaced `dict_request[:body] = pybytes(codeunits(""))` with `""` before `JSON.json(dict_request)` so `GET`/`HEAD` requests no longer serialize a `PythonCall.Py` object that caused the Python worker's `base64.b64decode` to fail and close the socket with `b''`.
- **Julia `sys.path` CWD lookup (`oxi/server.jl`)**: Inserted `pwd()` at index `0` of Python's `sys.path` so `pyimport` reliably resolves app modules in the current working directory.
- **Julia graceful `SIGTERM` -> ASGI `lifespan.shutdown` (`oxi/run_julia.py`, `oxi/server.jl`)**: Translated `SIGTERM` to `SIGINT` when forwarding to Julia so `run_server`'s `finally` block sends `SIGTERM` to `py_worker_proc` and waits up to 3s for ASGI `lifespan.shutdown` to finish.
- **Unix `SCM_RIGHTS` FD adoption (`oxi/server.py`)**: Updated `ancillary2sock()` to adopt the received file descriptor directly via `socket.socket(..., fileno=raw_fd)` with `setblocking(False)` instead of `socket.fromfd()`, preventing per-request FD leaks.
- **Conformance harness diagnostics (`tests/test_conformance.py`)**: Extended Julia readiness timeout to 25s and included captured `stdout`/`stderr`/`logs/error.log` on readiness failure.

---

## [2.4.0] - 2026-12-25 — Shared Multi-Engine Conformance Suite

### Added
- **Shared Multi-Engine Conformance Suite (`tests/test_conformance.py`, `todo.md`)**: Added an end-to-end conformance matrix that runs the identical 9-point protocol test suite (ASGI Lifespan `startup`/`shutdown`, HTTP/1.1 `GET` with path/query params, `POST` JSON, `HEAD`, `404`, static `200` & `206` `Range` partial content, `@app.sse` Server-Sent Events, RFC 6455 WebSockets, and native CGI execution) against `--python`, `--cpp` (when compiled), and `--julia` (when installed and `OXI_TEST_JULIA=1`), preventing behavioral drift across engines.

---

## [2.3.4] - 2026-12-25 — Julia Syntax Fix in `oxi/server.jl`

### Fixed
- **Julia syntax in `oxi/server.jl`**: Wrapped `(@__FILE__)` in parentheses before `&& !_IS_INFO_CLI` and restored the `function probe_php_runtime()` definition accidentally matched during the `2.3.3` edit.

---

## [2.3.3] - 2026-12-25 — Unified `--py` / `-v` CLI, Python 3.14 `SyntaxWarning` Fixes & Quiet Julia `-v`

### Added
- **`--py` alias alongside `--python` (`oxi/__main__.py`, `oxi/server.py`, `oxi/rundemo.py`)**: Both `oxiserver` and `rundemo` now accept `--py` and `--python` interchangeably (matching `--jl` / `--julia`).

### Changed
- **Unified `-v` / `--version` banners (`oxi/src/server.cpp`, `oxi/server.py`, `oxi/server.jl`)**: Standardized version output across all three engines to `OxiServer <ver> ({C++/OpenSSL|C++|Python|Julia} Powered ASGI/WSGI Web Engine)`.

### Fixed
- **Python 3.14 PEP 765 `SyntaxWarning`s (`oxi/tina/tinaserver.py`)**: Removed all 4 `return`-inside-`finally` statements so Python 3.14 imports `oxi` with zero syntax warnings.
- **Quiet Julia `-v` / `--help` (`oxi/server.jl`)**: Skipped the missing-`static` directory alert and `probe_php_runtime()` log when invoked only for `-v`, `--version`, or `--help`.
- **Proxy-safe localhost tests (`tests/test_http2.py`, `tests/test_multiworker.py`)**: Bypassed `HTTP_PROXY` for `127.0.0.1` in `curl` (`--noproxy '*'`) and `urllib` (`ProxyHandler({})`).

---

## [2.3.2] - 2026-12-25 — `rundemo --browser` Auto-Open Support

### Added
- **Auto-open browser option for `rundemo` (`oxi/rundemo.py`)**: Added `-b` / `--browser` flag to `rundemo`, waiting until `localhost:<port>` is accepting connections (handling fast Python/C++ startup and Julia JIT warmup cleanly) before opening the system's default browser.

---

## [2.3.1] - 2026-12-25 — Python 3.14 & GCC 16 Compatibility Fixes

### Fixed
- **Python 3.14 `multiprocessing.resource_tracker` leaked semaphore (`oxi/tina/tinaserver.py`)**: Replaced unused import-time `g_lock = multiprocessing.Lock()` with `threading.Lock()`, eliminating the leaked semaphore warning on `os.execv()` (`oxiserver -v` / C++ launch) and avoiding spawning a `resource_tracker` helper process on every `import oxi`.
- **GCC 16 `-Wunused-result` warnings (`oxi/src/server.cpp`)**: Handled `write()` return values in `set_lifespan_fatal()` (also fixing an ANSI escape typo `\034[31m` -> `\033[31m`) and `handle_cgi()`, and updated the `-w`/`--workers` help text.

---

## [2.3.0] - 2026-12-24 — Built-in Production Middlewares (`oxi.middleware`) & Julia Startup Banner

### Added
- **Zero-dependency production ASGI 3.0 middlewares (`oxi/middleware.py`, `oxi/__init__.py`)**: Implemented `CORSMiddleware` (`enable_cors`), `GZipMiddleware` (`enable_gzip`, skipping SSE & pre-encoded responses), `SecurityHeadersMiddleware` (`enable_security_headers`, with HTTPS-only HSTS), and `RateLimitMiddleware` (`enable_rate_limit`, bounded-memory fixed-window limiter with `X-RateLimit-*` and `429` + `Retry-After`).
- **Tests & documentation (`tests/test_middleware.py`, `README.md`, `docs/quickstart.md`, `docs/api.md`)**: Added end-to-end middleware test coverage and Quickstart/API reference documentation.

### Fixed
- **Julia launcher startup message (`oxi/run_julia.py`)**: Restored immediate `🚀 Launching Julia server...` banner during JIT warmup (while keeping `--help` and `--version` output clean).

---

## [2.2.2] - 2026-12-24 — `rundemo` Engine Flags & Unified `--julia` / `--jl` CLI

### Added
- **Engine & worker flags for `rundemo` (`oxi/rundemo.py`)**: Added `--python`, `--cpp`, `--jl`/`--julia`, and `-w`/`--workers` options to `rundemo` (with fail-fast validation when `--cpp` is requested before `oxibuild`).

### Changed
- **Unified `--julia` and `--jl` flags (`oxi/__main__.py`, `oxi/run_julia.py`, `oxi/rundemo.py`)**: Both `oxiserver` and `rundemo` now accept `--julia` and `--jl` interchangeably.

---

## [2.2.1] - 2026-12-24 — Julia Engine Parity & Restored `AF_UNIX` `--worker` IPC Bridge

### Fixed
- **Restored Julia `--worker` IPC mode & ASGI Lifespan (`oxi/server.py`)**: Re-added `--worker` and `--worker-sock` CLI flags to `oxi/server.py`, wired full ASGI `lifespan.startup` / `lifespan.shutdown`, `SIGINT`/`SIGTERM` handlers, per-PID Unix socket paths (`OXI_JULIA_SOCK`), and automatic socket cleanup on exit.
- **Full CLI & signal forwarding in Julia launcher (`oxi/run_julia.py`)**: Forward all CLI flags (`-h`, `-p`, `--ws`, `--version`, `--help`, etc.) to `server.jl`, set `OXI_PYTHON=sys.executable` for virtualenv compatibility, propagate `SIGINT`/`SIGTERM`, and report a clean message when `julia` is not installed.
- **Julia engine parity (`oxi/server.jl`, `tests/test_julia_bridge.py`, `todo.md`)**: Isolated per-PID Unix sockets for multi-worker `-w N --julia` (`reuseport=true`), polled socket readiness, terminated the spawned Python worker cleanly on shutdown, added `--ws` / `--ssl-*` / `oxi._version` CLI parity, and added end-to-end `AF_UNIX` `SCM_RIGHTS` worker bridge tests.

---

## [2.2.0] - 2026-12-24 — Zero-Dependency Prometheus Metrics (`oxi.metrics`) & `OxiApp.add_middleware`

### Added
- **Zero-dependency Prometheus Text Exposition 0.0.4 module (`oxi/metrics.py`, `oxi/__init__.py`)**: Implemented thread-safe `Counter`, `Gauge`, `Histogram`, `MetricsRegistry` (with process uptime, RSS memory, and `oxi_build_info`), `MetricsMiddleware` (tracking HTTP requests/status codes, latency histograms, response bytes, active HTTP/WebSocket connections, and optional constant-time Bearer `auth_token` protection), and `mount_metrics()`.
- **First-class ASGI middleware hook (`oxi/oxiapp.py`)**: Added `OxiApp.add_middleware(factory)` so `mount_metrics(app, "/metrics")` and third-party ASGI 3.0 middlewares wrap `OxiApp` cleanly without changing the `oxiserver app:app` entrypoint.
- **Demo `/metrics`, tests & docs (`oxi/apps/demo.py`, `oxi/apps/templates/index.html`, `oxi/apps/static/index.html`, `tests/test_metrics.py`, `README.md`, `docs/quickstart.md`, `docs/api.md`, `todo.md`)**: Mounted `/metrics` in the Demo App with a **Prometheus Metrics** menu item, added unit and end-to-end tests, and documented Prometheus metrics in Quickstart and API docs.

---

## [2.1.0] - 2026-12-24 — Multi-Worker Mode (`-w`/`--workers`, `SO_REUSEPORT`) & Bounded C++ Thread Pool

### Added
- **Multi-worker supervisor (`oxi/__main__.py`, `oxi/config.py`, `oxi/server.py`)**: Added `-w` / `--workers N` (plus `auto`, `OXI_WORKERS`, and `config.json` `"workers"`) to spawn multiple independent C++ or pure-Python worker processes sharing the listening port via `SO_REUSEPORT`, with graceful `SIGINT`/`SIGTERM` shutdown.
- **Bounded C++ thread pool & `SO_REUSEPORT` (`oxi/src/server.cpp`)**: Added `OxiThreadPool` (default `max(4, hardware_concurrency * 2)`, tunable via `OXI_CPP_THREADS`) for plain-HTTP `handle_client` connections with clean shutdown draining while keeping long-lived TLS WebSockets/SSE/HTTP/2 on detached threads to avoid pool starvation, and enabled `SO_REUSEPORT` on the C++ listening socket.
- **Tests & documentation (`tests/test_multiworker.py`, `README.md`, `docs/quickstart.md`, `todo.md`)**: Added end-to-end tests covering `--workers` CLI parsing, live multi-worker `--python -w 2`, and live `--cpp -w 2` with `OxiThreadPool`, plus Quickstart and Roadmap updates.

---

## [2.0.1] - 2026-12-24 — Demo Template Root (`Welcome to Oxi v.{{ version }}`) & Pylance Typing Polish

### Changed
- **Idiomatic Oxi template for Demo root (`oxi/apps/templates/index.html`, `oxi/apps/demo.py`)**: Added `oxi/apps/templates/index.html` with `<h1 id="oxi-hero-title">Welcome to Oxi v.{{ version }}</h1>`, configured `OxiApp(..., template_dir=...)`, and rendered `/` via `await app.render("index.html", version=app.version)` (also eliminating the `MANIFEST.in` empty-templates build warning).

### Fixed
- **Pylance/Pyright typing for `OxiModel` & `demo.py` (`oxi/model.py`, `oxi/apps/demo.py`)**: Added a `TYPE_CHECKING`-only `Field.__new__(...) -> Any` signature so annotated model fields (`id: int = Field(...)`, `title: str = Field(...)`, etc.) pass static type checking with full parameter autocomplete and zero runtime overhead, and guarded `current_user()` subscripts in `auth_dashboard` / `auth_admin`.

---

## [2.0.0] - 2026-12-24 — Native Async FastCGI (`oxi.fcgi`) & Full Dual-Stack Roadmap Milestone

### Added
- **Zero-dependency FastCGI 1.0 ASGI 3.0 client (`oxi/fcgi.py`, `oxi/__init__.py`)**: Implemented `FastCGIApp` and `mount_fcgi()` supporting TCP (`host:port`, `fcgi://host:port`, `(host, port)`), Unix domain sockets (`unix:///run/php/php-fpm.sock`), round-robin pools, full FastCGI 1.0 binary record framing (`FCGI_BEGIN_REQUEST`, `FCGI_PARAMS` with 1/4-byte NV length encoding, 64 KiB `FCGI_STDIN` chunking, streaming `FCGI_STDOUT`, `FCGI_STDERR` logging, `FCGI_END_REQUEST`), PHP-FPM `SCRIPT_FILENAME` + `REDIRECT_STATUS=200` support, and `502`/`504` error handling.
- **Tests & documentation (`tests/test_fcgi.py`, `README.md`, `docs/quickstart.md`, `docs/api.md`, `todo.md`)**: Added unit and live end-to-end TCP & Unix socket FastCGI tests (including > 64 KiB `FCGI_STDIN` chunking, 4-byte NV pairs, `FCGI_STDERR`, `mount_fcgi()` on `OxiApp`, `502`, and `504`), completing 100% of both the **Oxi Studio** (`scaffolding`, `OxiModel`, `OxiAdmin`, `VisualOxi`, `oxi-studio`) and **Server Transport** (Native TLS, HTTP/2 `h2`/`h2c`, Reverse Proxy, SCGI, FastCGI) roadmaps.

---

## [1.18.0] - 2026-12-24 — Native Async SCGI Gateway (`oxi.scgi`)

### Added
- **Zero-dependency SCGI 1.0 ASGI 3.0 gateway (`oxi/scgi.py`, `oxi/__init__.py`)**: Implemented `SCGIApp` and `mount_scgi()` supporting TCP (`host:port`, `scgi://host:port`, `(host, port)`), Unix domain sockets (`unix:///path`, `/path`), round-robin worker pools, DJB netstring header encoding (`CONTENT_LENGTH` first, `SCGI=1`, CGI/1.1 meta-variables), streaming response bodies, `Status:` and multi-header CGI parsing, and `502`/`504` error responses.
- **Tests & documentation (`tests/test_scgi.py`, `README.md`, `docs/quickstart.md`, `docs/api.md`, `todo.md`)**: Added unit and live end-to-end tests for TCP and Unix domain socket SCGI backends, `mount_scgi()` on `OxiApp`, POST bodies, custom statuses, `Set-Cookie`, and `502`/`504` handling, along with README, Quickstart, and API documentation.

---

## [1.17.1] - 2026-12-24 — Demo Reverse Proxy (`/tina`) & Reverse Proxy Docs

### Added
- **Live Reverse Proxy demo route (`oxi/apps/demo.py`, `oxi/apps/static/index.html`)**: Mounted `mount_proxy(app, "/tina", "https://tina.servepics.com")` in the Oxi Demo App and added a **"Tina Demo Site (Proxy)"** (`href="/tina"`) item under **External Apps**.
- **Reverse Proxy Quickstart guide (`docs/quickstart.md`, `README.md`)**: Added Section 7 (*Zero-Dependency Reverse Proxy*) covering `mount_proxy`, `ProxyRouter`, request-forwarding behavior, and practical notes for proxying external websites (root-relative assets/redirects, `app.next = ReverseProxyApp(...)`, and `ssl_verify=False` / `timeout`).

---

## [1.17.0] - 2026-12-24 — Native Async Reverse Proxy (`oxi.proxy`)

### Added
- **Zero-dependency ASGI 3.0 Reverse Proxy (`oxi/proxy.py`, `oxi/__init__.py`, `oxi/config.py`)**: Implemented `ReverseProxyApp` (HTTP/HTTPS forwarding, chunked & SSE real-time streaming, bidirectional `ws://`/`wss://` WebSocket tunneling, RFC 9110 hop-by-hop header stripping, `X-Forwarded-For`/`Proto`/`Host`/`X-Real-IP`/`Via` injection, `502`/`504` error handling), `ProxyRouter` (longest-prefix multi-upstream routing with round-robin load balancing and optional fallback), and `mount_proxy()` for mounting proxy prefixes directly onto any `OxiApp`.
- **Tests & documentation (`tests/test_proxy.py`, `README.md`, `docs/api.md`, `todo.md`)**: Added end-to-end tests for HTTP GET/POST, `strip_prefix`, forwarded headers, live SSE pass-through, live WebSocket tunneling, `mount_proxy()` on `OxiApp`, round-robin `ProxyRouter`, `404`, `502`, and `504`, along with README and Sphinx API documentation.

### Fixed
- **ASGI 3.0 SSE stream termination (`oxi/tina/tinapp.py`)**: Ensure `@app.sse` async generators send a final `http.response.body` event with `more_body=False` when the generator finishes naturally without yielding an empty `""` chunk.

---

## [1.16.0] - 2026-12-24 — Zero-Dependency Native HTTP/2 (`h2` ALPN & `h2c`) Engine

### Added
- **Zero-dependency RFC 9113 HTTP/2 & RFC 7541 HPACK engine (`oxi/http2.py`, `oxi/__init__.py`, `docs/api.md`)**: Implemented `HTTP2Connection`, `HPACKDecoder` (complete Appendix A static table, dynamic table with FIFO eviction, and full Appendix B canonical Huffman decoder), `HPACKEncoder`, frame codec (`DATA`, `HEADERS`, `CONTINUATION`, `SETTINGS`, `PING`, `WINDOW_UPDATE`, `RST_STREAM`, `GOAWAY`, `PRIORITY`), multiplexed concurrent streams, flow-control replenishment, hop-by-hop header stripping, and direct ASGI 3.0 (`http_version="2"`) & WSGI dispatch.
- **ALPN `h2` & `h2c` wiring (`oxi/tls.py`, `oxi/server.py`, `oxi/src/server.cpp`)**: Updated default TLS ALPN to `("h2", "http/1.1")` in both Python and C++/OpenSSL engines, and added automatic `h2c` cleartext prior-knowledge preface detection (`PRI * HTTP/2.0\r\n\r\nSM\r\n\r\n`).
- **Tests & documentation (`tests/test_http2.py`, `README.md`, `docs/quickstart.md`, `todo.md`)**: Added HPACK Huffman/dynamic-table tests, multiplexed `h2c` + `PING ACK` tests, ALPN `h2` over TLS, and live `curl --http2` (nghttp2) end-to-end verification, plus README and Quickstart HTTP/2 guides.

---

## [1.15.2] - 2026-12-24 — VisualOxi Image (`<img>`) Widget

### Added
- **Image (`<img>`) control in VisualOxi (`oxi/visualform.py`, `tests/test_visualform.py`, `docs/studio.md`)**: Added an **Image (`<img>`)** widget to VisualOxi's Controls Palette with Property Inspector controls for `src`, `alt`, optional `figcaption`, CSS `width`, `align` (`left`/`center`/`right`), `shape` (`circle`/`rounded`/`square`), and `col_span`, emitting semantic `<figure><img><figcaption>` markup and serving `/img/oxi_logo.png` in standalone `visualoxi` for live previews.

---

## [1.15.1] - 2026-12-24 — Native TLS Documentation in README & Quickstart

### Changed
- **Native TLS documentation (`README.md`, `docs/quickstart.md`)**: Documented `--ssl-certfile`/`--cert`, `--ssl-keyfile`/`--key`, `--ssl-ca-certs`, `OXI_SSL_*` environment variables, `config.json` TLS settings, `oxi.tls.generate_self_signed_cert()`, C++/OpenSSL auto-detection in `oxibuild`, and updated the README roadmap.

---

## [1.15.0] - 2026-12-23 — Native TLS (HTTPS & WSS) in Python & C++/OpenSSL Engines

### Added
- **Shared TLS helpers & config (`oxi/tls.py`, `oxi/config.py`, `oxi/__init__.py`, `docs/api.md`)**: Introduced `build_ssl_context()` (TLS 1.2+ minimum, `OP_NO_COMPRESSION`, `OP_CIPHER_SERVER_PREFERENCE`, ALPN protocol negotiation, optional mTLS via `ca_certs`), `resolve_tls_config()` (CLI args → `OXI_SSL_*` env vars → `config.json`), and `generate_self_signed_cert()`.
- **Pure-Python asyncio TLS engine (`oxi/server.py`)**: Added `--ssl-certfile`/`--cert`, `--ssl-keyfile`/`--key`, `--ssl-keyfile-password`, `--ssl-ca-certs` CLI flags and `run(..., ssl_certfile=..., ssl_keyfile=...)` / `create_standalone_server(..., ssl_context=...)`; automatically propagates `scope["scheme"] = "https"`, `"wss"` for WebSockets, `wsgi.url_scheme = "https"`, and `alpn_protocol`.
- **C++23 OpenSSL TLS engine (`oxi/src/server.cpp`, `oxi/src/server.hpp`, `oxi/Makefile`)**: Auto-detects OpenSSL via `pkg-config` (`-DOXI_ENABLE_TLS -lssl -lcrypto`), terminates TLS 1.2/1.3 + ALPN natively, bridges connections over an `AF_UNIX` `socketpair` into both the C++ static/CGI fast path (with `pread`/`write_all` fallback when `sendfile` is unsupported) and the embedded Python ASGI/WSGI worker (`run_from_socket(..., scheme="https")`).
- **End-to-end TLS test suite (`tests/test_tls.py`)**: Live tests verifying HTTPS GET/POST, automatic `Secure` session cookies, `wss://` WebSocket echo, and live C++ OpenSSL static + ASGI HTTPS requests.

---

## [1.14.8] - 2026-12-23 — Circular Transparent Oxi Logos & Icons

### Changed
- **Perfectly round, transparent-background logos & icons (`oxi/apps/static/img/`, `oxi/apps/static/favicon.ico`, `README.md`, `docs/index.md`, `oxi/apps/demo.py`, `oxi/scaffolding.py`, `oxi/apps/static/sw.js`)**: Replaced squircle/white-corner logos with 4× anti-aliased circular RGBA PNGs (`oxi_logo.png`, `oxi_icon.png`, `oxi_icon_192.png`, `oxi_icon_512.png`, `oxi_icon_520.png`) and a multi-resolution circular `favicon.ico`, updating all references across README, Sphinx docs, Demo App, Service Worker precache, and `scaffolding`.

---

## [1.14.7] - 2026-12-23 — Demo PWA Manifest, Service Worker & Social Preview Icons

### Added
- **PWA & OpenGraph/Twitter preview assets (`oxi/apps/static/`)**: Added `manifest.json`, network-first `sw.js` (bypassing SSE, WebSockets, and `/api/`), and square PNG icons (`img/oxi_icon_520.png`, `img/oxi_icon_512.png`, `img/oxi_icon_192.png`), and wired `<link rel="manifest">`, `theme-color`, Apple touch icon, OpenGraph/Twitter Card meta tags, and Service Worker registration in `oxi/apps/static/index.html`.

---

## [1.14.6] - 2026-12-23 — Live Demo Site Links in README & Docs

### Changed
- **Live Demo showcase links (`README.md`, `docs/index.md`, `docs/studio.md`)**: Featured the live hosted Oxi Demo App (`https://oxidemo.servepics.com`) and direct links to its interactive `/auth`, `/notes`, `/admin`, and `/visualform` pages in the README and Sphinx documentation, and documented the `<oxi-password>` Web Component and Data Grid (`<table>`) widget in `docs/studio.md`.

---

## [1.14.5] - 2026-12-23 — VisualOxi Data Grid (`<table>`) Widget

### Added
- **Data Grid (`<table>`) control in VisualOxi (`oxi/visualform.py`, `tests/test_visualform.py`)**: Added a configurable Data Grid widget to the Controls Palette supporting two modes in the Property Inspector:
  - **Display Table (`mode: "display"`)**: configurable columns, striped/bordered toggles, optional Edit/Delete action column, generating a responsive TemplateLight `{% for row in <name>_rows %}` table and wiring `<name>_rows=[]` into generated `OxiApp` routes.
  - **Editable Line Items (`mode: "editable"`)**: interactive browser table with **+ Add Row** / **✕ Remove** controls that automatically serializes rows into a hidden JSON input and generates a matching `Field(field_type="textarea", default="[]")` column in `OxiModel`.

---

## [1.14.4] - 2026-12-23 — In-Repo `tests/` Suite, GitHub Actions CI, Rationale & Roadmap

### Added
- **Zero-dependency in-repo test suite (`tests/`)**: Added 11 tracked `unittest`-compatible test modules (`test_routing`, `test_tinapp_sessions`, `test_session_backends`, `test_flashes`, `test_templates`, `test_auth`, `test_model`, `test_admin`, `test_visualform`, `test_studio`, `test_scaffolding`), runnable via `python3 -m unittest discover -s tests -v` or `pytest`.
- **GitHub Actions CI (`.github/workflows/ci.yml`)**: Automated test matrix across Python 3.10, 3.11, and 3.12 plus strict Sphinx docs build (`sphinx -W`) on every push and pull request.
- **Architectural docs (`rationale.md`, `todo.md`)**: Documented Oxi's design rationale (*Batteries Included, Zero Lock-In*, polyglot engines, Oxi Studio integration) and technical roadmap (TLS, HTTP/2, Reverse Proxy, SCGI, FastCGI, and multi-engine conformance).

---

## [1.14.3] - 2026-12-23 — `<oxi-password>` Custom Web Component

### Added
- **Form-associated `<oxi-password>` Web Component (`oxi/apps/static/js/oxi-password.js`)**: Added a zero-dependency Custom Element with Shadow DOM styling, accessible SVG eye/eye-off visibility toggle, native `<form>` submission & constraint validation (`ElementInternals`), Enter-to-submit, `<form>.reset()` handling, and `--oxi-pw-*` CSS theming variables.
- **Scaffolding & VisualOxi integration (`oxi/scaffolding.py`, `oxi/visualform.py`)**: Automatically copy `oxi-password.js` into `<project>/static/js/` on every scaffolded project, added **Oxi Password (Eye)** to VisualOxi's Controls Palette (emitting `<oxi-password>` + `<script src="/js/oxi-password.js" defer></script>` in generated HTML and `Field(field_type="password")` in generated `OxiModel`), and served `/js/oxi-password.js` in standalone `visualoxi` for live previews.

---

## [1.14.2] - 2026-12-23 — Oxi Studio Documentation & README Guide

### Added
- **Oxi Studio documentation (`docs/studio.md`, `docs/index.md`, `README.md`)**: Added a dedicated Sphinx guide and prominent README section documenting `oxi-studio` / `oxistudio`, all console scripts (`rundemo`, `scaffolding`, `visualoxi`, `oxiserver`, `oxibuild`, `mp4parser`), `OxiModel` & `OxiDB`, `OxiAdmin` (`mount_admin`), `VisualOxi` (`mount_visualform`), and the updated roadmap.

---

## [1.14.1] - 2026-12-23 — Unified `oxi-studio` CLI Launcher

### Added
- **Unified Oxi Studio CLI (`oxi/studio.py`, `oxi/__init__.py`, `pyproject.toml`, `docs/api.md`)**: Added the `oxi-studio` (and `oxistudio`) console entry point providing both an interactive numbered menu and direct subcommands (`demo`, `scaffold`, `visual`, `serve`, `build`, `models <module> [--json]`) uniting the Oxi developer toolbelt (`rundemo`, `scaffolding`, `visualoxi`, `oxiserver`, `oxibuild`, and `OxiModel` schema inspection).

---

## [1.14.0] - 2026-12-23 — `VisualOxi` Browser-Based Drag-and-Drop Form Designer

### Added
- **VisualOxi Form Designer (`oxi/visualform.py`, `oxi/__init__.py`, `pyproject.toml`, `docs/api.md`)**: Introduced a zero-dependency, Visual Basic-inspired browser form studio served by Oxi:
  - Three-pane IDE with drag-and-drop **Controls Palette** (inputs, selection, layout & action controls), responsive 1- or 2-column **Interactive Canvas** (drag reordering, up/down/duplicate/delete, undo/redo), and live **Property Inspector**.
  - **OxiModel Bridge & Code Generation**: import any `OxiModel.schema()` onto the canvas (`model_to_form_spec`), preview live in an iframe, and export **HTML5 / TemplateLight** (`generate_html`), **`OxiModel` Python** (`generate_oxi_model`), **`OxiApp` ASGI Routes** (`generate_oxi_routes`), and **`.oxiform.json`** specs.
  - Mountable in any `OxiApp` via `mount_visualform()` / `create_visualform_app()` and launchable standalone via the new `visualoxi` CLI entry point.
- **Demo VisualOxi showcase (`oxi/apps/demo.py`, `oxi/apps/static/index.html`)**: Mounted VisualOxi at `/visualform` with `DemoNote` and `DemoContact` available in the *Import OxiModel* dropdown (`allow_save=False` on public demo), linked under *Demo App goodies → VisualOxi Designer*.

---

## [1.13.0] - 2026-12-23 — Auto-Generated Mobile-First `OxiAdmin` UI

### Added
- **Zero-dependency Admin UI (`oxi/admin.py`, `oxi/__init__.py`, `docs/api.md`)**: Introduced `OxiAdmin`, `ModelAdminConfig`, and `mount_admin()` powered by `OxiModel.schema()`:
  - **Admin-protected by default** (`roles=("admin",)`, `require_login=True`) using `OxiApp`'s pluggable auth backend, with optional `on_access(app, user)` hook for custom notices or audit logging.
  - Auto-generated dashboard (`GET /admin`), mobile-first list view with search/sorting/pagination/FK label resolution (`GET /admin/<model>`), create & edit forms for all `Field` types including FK dropdowns and password visibility toggles (`GET/POST /admin/<model>/new`, `/<pk>/edit`), CSRF-protected delete (`POST /admin/<model>/<pk>/delete`), password-masked CSV/JSON exports (`/export.csv`, `/export.json`), and `/admin/schema.json` introspection.
- **Demo Admin UI showcase (`oxi/apps/demo.py`, `oxi/apps/static/index.html`)**: Added `DemoContact(OxiModel)` alongside `DemoNote` and mounted `OxiAdmin` at `/admin` in permissive demo mode (flashing a warning for guests / non-admin users and an info banner `"Admin user connected (alice)."` for admin sessions), linked under *Demo App goodies → Admin UI* and from `/notes`.

---

## [1.12.0] - 2026-12-22 — `OxiModel` Async Data Models, Pluggable `OxiDB` & Demo Notes CRUD

### Added
- **Declarative async models & pluggable database backends (`oxi/model.py`, `oxi/__init__.py`, `docs/api.md`)**: Introduced `OxiModel`, `Field`, `ValidationError`, `OxiDB`, `DatabaseBackend`, `SQLiteDatabaseBackend`, and `resolve_database_backend()`:
  - Zero-dependency SQLite WAL default (`foreign_keys=ON`, `busy_timeout=5000`, thread-safe via `asyncio.to_thread`, non-destructive `ALTER TABLE ADD COLUMN` schema sync, `db.bind(app)` lifespan integration).
  - Rich introspectable field metadata (`Model.schema()`) ready to drive Oxi Studio's Admin UI and VisualForm designer, plus `Model.from_form()` coercion/validation and full async CRUD (`create`, `get`, `get_by`, `all`, `filter`, `count`, `save`, `update`, `delete`, `to_dict`).
- **Live `OxiModel` CRUD showcase (`oxi/apps/demo.py`, `oxi/apps/static/index.html`)**: Added `DemoNote(OxiModel)` with mobile-first `/notes` (create, search, status filter, toggle done, delete, CSRF, FIFO flashes) and `/notes/json` (schema + items), linked under *Demo App goodies → Model CRUD (Notes)*.

---

## [1.11.6] - 2026-12-22 — Copy Demo Static Assets in `scaffolding --demo`

### Fixed
- **Bundle demo static resources on `scaffolding --demo` (`oxi/scaffolding.py`)**: Automatically copy `css/index.css`, `js/chat.js`, `chatroom.html`, `echoroom.html`, `login.html`, `test_visitors.html`, `favicon.ico`, `oxi_info.php`, `cgiform.php`, and `cgi-bin/` into `<project>/static/` when `--demo` is selected so the mounted `/demo` app renders with full styling and interactive features.

---

## [1.11.5] - 2026-12-22 — Upgraded Mobile-First `scaffolding` CLI & `--demo` Mode

### Changed
- **Modernized project scaffolding (`oxi/scaffolding.py`, `oxi/apps/demo.py`)**: Updated `scaffolding` to generate `app.py`, `templates/index.html` (with `@esavoretti/flexmenu` and `#home`/`#contents`/`#about` items), `static/css/styles.css` (mobile-first), `static/js/index.js`, and `static/img/`. Added `--demo` (keeping `--with-demo` as alias) to copy `oxi/apps/demo.py` alongside `app.py`, mount it at `/demo`, chain `app.set_next(demo_app)`, and insert a *Demo* menu item before *About*. Updated `oxi/apps/demo.py` to try `oxi.*` imports first so copied standalone `demo.py` files run from any directory.

---

## [1.11.4] - 2026-12-22 — Demo Password Visibility Toggle & Form Spacing Polish

### Changed
- **Password reveal/hide toggle & spacing (`oxi/apps/static/css/index.css`, `oxi/apps/demo.py`, `oxi/apps/static/login.html`)**: Added an inline eye/eye-off toggle button on password fields in `/auth` and `login.html`, and improved spacing above the *Sign In (CSRF-Protected)* submit button.

---

## [1.11.3] - 2026-12-22 — Mobile-First Demo App Redesign, Docs Menu & `/about` Page

### Added
- **Docs menu & `/about` page (`oxi/apps/static/index.html`, `oxi/apps/demo.py`)**: Added a rightmost *Docs* dropdown linking to Read the Docs (`https://oxi.readthedocs.io`), GitHub `README.md`, and the new `@app.get("/about")` page showcasing Oxi's philosophy, live runtime snapshot (version, Python runtime, active backends, registered route counts), and Bicchiere → TinA → Oxi lineage.

### Changed
- **Mobile-first styling across the entire demo app (`oxi/apps/static/css/index.css`, `oxi/apps/static/*.html`, `oxi/apps/demo.py`)**: Unified `index.html`, `chatroom.html`, `echoroom.html`, `login.html`, `test_visitors.html`, and all dynamic `demo.py` pages (`/home`, `/test_error`, `/showtime`, `/auth*`, `/about`) with a shared mobile-first design system featuring 44px touch targets, fluid typography, responsive cards/grids, and zero horizontal overflow.

---

## [1.11.2] - 2026-12-22 — Interactive Auth Showcase in `apps.demo`

### Added
- **Interactive Auth demo (`oxi/apps/demo.py`, `oxi/apps/static/index.html`)**: Added `/auth`, `/auth/login`, `/auth/dashboard`, `/auth/admin`, `/auth/logout`, `/auth/token`, and `/auth/api/me` demonstrating salted `scrypt` passwords (`alice` admin / `bob` viewer), `@app.csrf_protect`, session rotation via `await app.login()`, `@app.login_required(..., next_param="next")`, `@app.roles_required("admin")`, FIFO flash banners, and live HS256 Bearer JWT testing, linked as *Auth Test* in the demo menu.

---

## [1.11.1] - 2026-12-22 — `AuthBackend.has_roles` Type Annotation Fix

### Fixed
- **Accept `Iterable[str]` in `AuthBackend.has_roles` (`oxi/auth_backends.py`)**: Widened the `roles` parameter annotation from `Sequence[str]` to `Iterable[str]` so `set[str]` role collections type-check cleanly in Pylance/Pyright.

---

## [1.11.0] - 2026-12-22 — Pluggable Auth Backends, Password Hashing, HS256 JWT, CSRF & SSE Clock Demo

### Added
- **Pluggable authentication backends (`oxi/auth_backends.py`, `oxi/oxiapp.py`, `oxi/config.py`, `oxi/__init__.py`)**: Introduced `AuthBackend` and `resolve_auth_backend()` supporting:
  - `session` / `tina` / `oxi` *(default, zero dependencies)*: `SessionAuthBackend` backed by `app.session["user"]` with automatic session-ID rotation on `login()` and session cleanup on `logout()`.
  - `jwt` / `bearer` *(zero dependencies)*: `JWTAuthBackend` with stdlib HS256 JWT (`create_jwt()` / `verify_jwt()`), `app.create_token()` / `app.verify_token()`, optional cookie fallback, and `401 Unauthorized` + `WWW-Authenticate: Bearer`.
  - `basic` *(zero dependencies)*: `BasicAuthBackend` (RFC 7617) supporting custom `verify` callbacks or `users` maps (plaintext or salted hashes).
  - `apikey` *(zero dependencies)*: `APIKeyAuthBackend` (`X-API-Key` header or optional query param).
  - `CompositeAuthBackend`: Chain multiple backends (e.g., browser sessions + API Bearer JWT) on one app.
  - Custom `AuthBackend` instances or `"module:attr"` import paths, configurable via `OxiApp(..., auth_backend=..., auth_secret=..., auth_options=...)`, `app.set_auth_backend(...)`, `OXI_AUTH_BACKEND` / `OXI_AUTH_SECRET`, or `"auth_backend"` in `config.json`.
- **Zero-dependency password hashing & CSRF protection (`oxi/auth_backends.py`, `oxi/tina/tinapp.py`)**: Added salted `hash_password()` (`scrypt` / `pbkdf2_sha256`), constant-time `verify_password()`, and `needs_rehash()`, plus `app.verify_csrf()` (form field or `X-CSRF-Token` / `X-CSRFToken` header) and `@app.csrf_protect(...)`.
- **Upgraded auth helpers & role-based access control (`oxi/tina/tinapp.py`, `oxi/oxiapp.py`)**: Added `await app.login(user)`, `await app.logout()`, `await app.current_user()`, and `@app.roles_required(*roles)`, and extended `@app.login_required(...)` with `roles`, `require_all`, `check`, `api=True/False`, and `next_param` while keeping 100% backwards compatibility with existing callers.
- **SSE clock example in demo app (`oxi/apps/demo.py`, `oxi/apps/static/index.html`)**: Added `/showtime` and `@app.sse('/ssetime')` (ported from TinA's SSE time demo) and linked it in the navigation bar under *Real-Time (WS & SSE)*.
- **Documentation (`docs/forms_sessions.md`, `docs/api.md`)**: Documented password hashing, CSRF protection, session/JWT/Basic/APIKey/Composite auth backends, role checks, and full Sphinx autodoc API reference.

---

## [1.10.2] - 2026-12-22 — Guard Empty Duplicate Form Params & `swiss_army_knife` `selected` Default

### Fixed
- **Guard empty duplicate params in `form_list` (`oxi/tina/tinaserver.py`)**: Prevented an empty duplicate value (`""`) in query strings or `application/x-www-form-urlencoded` bodies from overwriting an earlier non-empty value for the same key (e.g., `?selected=5&selected=`), while preserving explicit single blank parameters such as `?search=`.
- **Safe `selected` default in `swiss_army_knife` (`oxi/tina/template.py`)**: Defaulted `options.selected` to `0` whenever it is `None`, `""`, or whitespace-only before formatting `{% if record['{idColumn}'] == {selected} %}`.

---

## [1.10.1] - 2026-12-21 — Request-Scoped `app.files` for Multipart Uploads

### Added
- **Request-scoped `app.files` property (`oxi/tina/tinapp.py`, `docs/forms_sessions.md`)**: Added `app.files` (`list[dict]`) backed by `current_session`, automatically populated during `multipart/form-data` parsing with all uploaded file parts containing a non-empty `"filename"` (excluding query-string dicts, plain fields, and blank `<input type="file">` submissions, and defaulting to `[]` on non-multipart requests) while keeping `app.form` and `app.forms` 100% backwards-compatible.

---

## [1.10.0] - 2026-12-21 — Hardened `TemplateLight` Engine & Pluggable Template Backends

### Added
- **Pluggable template backends (`oxi/template_backends.py`, `oxi/oxiapp.py`, `oxi/config.py`, `oxi/__init__.py`)**: Introduced a minimal `TemplateBackend` interface (`render`, `render_string`, `arender`, `arender_string`, `add_filter`, `add_global`, `clear_cache`) and `resolve_template_backend()` supporting:
  - `tina` / `oxi` / `light` *(default, zero dependencies)*: `TinaTemplateBackend` backed by Oxi's mtime-cached `TemplateLight`.
  - `jinja2` / `jinja` *(optional)*: `Jinja2TemplateBackend` with `FileSystemLoader`, `select_autoescape`, and optional native async rendering (`enable_async=True`).
  - `mako` *(optional)*: `MakoTemplateBackend` via `mako.lookup.TemplateLookup`.
  - Custom `TemplateBackend` instances or `"module:attr"` import paths, configurable via `OxiApp(..., template_backend=..., template_dir=..., template_options=...)`, `app.set_template_backend(...)`, `OXI_TEMPLATE_BACKEND` / `OXI_TEMPLATE_DIR`, or `"template_backend"` / `"template_dir"` in `config.json`.
- **First-class `OxiApp` rendering helpers (`oxi/oxiapp.py`)**: Added `await app.render(...)`, `await app.render_string(...)`, `app.render_sync(...)`, `app.render_string_sync(...)`, `app.add_template_filter(...)`, and `app.add_template_global(...)`.
- **`TemplateLight` escaping, filters & mtime caching (`oxi/tina/template.py`)**: Added `Markup`, `escape_html`, `safe`, optional `autoescape=True`, built-in `escape`/`e`, `safe`, `trim`, `length`, and `urlencode` filters, plus a thread-safe mtime-validated LRU compilation cache (tracking both root templates and included partials) and `clear_template_cache()`.
- **Documentation (`docs/forms_sessions.md`, `docs/api.md`)**: Documented built-in and pluggable template backends, configuration options, and full Sphinx autodoc API reference.

### Fixed
- **Literal comma corruption in `TemplateLight` (`oxi/tina/template.py`)**: Removed global `text.replace(",", " , ")` so commas in HTML, CSS, and JavaScript are preserved verbatim, scoping comma parsing exclusively to `{% for ... %}` loop targets.
- **`TemplateSyntaxError` hierarchy & empty tag validation (`oxi/tina/template.py`)**: Changed `TemplateSyntaxError` to inherit from `Exception` (instead of `BaseException`) so ASGI error handlers catch syntax errors cleanly, and raised `TemplateSyntaxError` on empty `{% %}` / `{{ }}` tags.
- **Spaced pipe filters (`oxi/tina/template.py`)**: Added quote-aware pipe splitting so both `{{ name | upper }}` and `{{ name|upper }}` work consistently.
- **Include security & resource handling (`oxi/tina/template.py`)**: Added path-traversal and circular-include guards in `get_template_fullpath()` / `preprocess_template()`, UTF-8 `with open(...)` file handling, relative-first imports, removal of `os.sys.exit(-1)`, and `logger.warning()` in `swiss_army_knife()`.

---

## [1.9.3] - 2026-12-21 — Streaming Flash Reload Fix, Blank Query Params & Clean Disconnect Handling

### Fixed
- **Prevent stale flash overwrites on streaming routes (`oxi/tina/tinapp.py`)**: Updated `get_flash()` and `get_flashes()` to call `await self.reload_session()` *before* popping when `self.session_id and self._should_reload_flashes(reload)` is true, preventing long-lived SSE/WebSocket handlers from popping stale in-memory flashes and overwriting newer flashes on `save_session()`.
- **Preserve blank query-string parameters (`oxi/tina/tinaserver.py`)**: Passed `keep_blank_values=True` to `parse_qsl()` in `TinaHandler.form_list()` for query strings (matching POST body parsing) so explicit empty parameters such as `?search=` are preserved as `""`.
- **Suppress noisy client disconnect logs (`oxi/tina/tinaserver.py`)**: Suppressed `ConnectionError` and `"Connection lost"` console noise in `http_handler`, `send`, `send_file`, and `send_mp4` on normal client/SSE disconnects while still re-raising on `writer.drain()` so SSE generators terminate cleanly.

---

## [1.9.1] - 2026-12-21 — Concurrency-Safe Routing, RFC 9110 `HEAD`, `405`/`OPTIONS` & Unified SSE/WS Routes

### Added
- **RFC 9110 `HEAD` support & `@app.options` (`oxi/tina/tinapp.py`)**: Every `@app.get` route now automatically serves `HEAD` requests (matching headers and `Content-Length` with an empty body), while explicit `@app.head` handlers take priority and response bodies are always suppressed on the wire for `HEAD` (including error pages and SSE probes). Added `@app.options`, `app.options_routes`, automatic `OPTIONS` (`204 No Content` + `Allow`, controlled by `app.auto_options`), `405 Method Not Allowed` with `Allow` header (controlled by `app.strict_methods`), and `app.allowed_methods(path)`.
- **Explicit `<name:path>` parameter type & stateless `Route.resolve()` (`oxi/tina/tinapp.py`)**: Added `<name:path>` for verbatim multi-segment captures without numeric coercion, and `Route.resolve(path)` returning per-request positional arguments with zero shared mutable state.

### Changed
- **Unified `@app.sse` and `@app.websocket` route registration (`oxi/tina/tinapp.py`)**: Both decorators now register real `Route` objects via `add_route(..., is_ws=..., is_sse=...)`, binding `route.app` / `func.app` consistently and supporting typed path parameters (e.g., `@app.sse("/events/<channel:str>")`, `@app.websocket("/ws/room/<room:str>/<uid:int>")`). `@app.sse` now validates `inspect.isasyncgenfunction(...)` at registration time.
- **Empty handler returns & `mount()` (`oxi/tina/tinapp.py`)**: Matched handlers returning `None` or `""` now return `204 No Content` instead of falling through to `next()` as a `404`. `mount()` now forwards `OPTIONS` requests as well. Default `content_type` of `@app.head` now matches `@app.get` (`text/html; charset=utf-8`), and mutable `methods=[...]` defaults were replaced with `None` across all route decorators.

### Fixed
- **Concurrent request path-parameter race (`oxi/tina/tinapp.py`)**: Eliminated shared `Route.args` mutation during dispatch so concurrent `POST`/`PUT`/`PATCH` requests hitting the same parameterized route can no longer overwrite each other's extracted arguments while awaiting `receive()`.
- **SSE matching & method enforcement (`oxi/tina/tinapp.py`)**: Replaced `startswith` matching on `sse_routes` (which could collide across similar prefixes and leak unclosed generators) with exact `Route.resolve()` matching, enforced `GET`/`HEAD` (returning `405` on `POST`), avoided starting generators on `HEAD`, and flushed valid session/custom cookies onto SSE responses.
- **Literal regex escaping & `Route` edge cases (`oxi/tina/tinapp.py`)**: Regex-escaped literal path characters (so `/sw.js` no longer matches `/swXjs`), narrowed `str` numeric coercion so `"inf"`, `"nan"`, and `"1_000"` remain strings, normalized `Route.methods` to uppercase, and improved signature-based parameter inference for defaults and `*args`/`**kwargs`.
- **`@app.login_required` for sync handlers (`oxi/tina/tinapp.py`)**: Fixed `func(*args, *kw)` unpacking bug and offloaded synchronous protected handlers via `asyncio.to_thread`.

---

## [1.9.0] - 2026-12-20 — FIFO Flash Queue, Custom Levels & Real-Time SSE Push (`wait_for_flash`)

### Added
- **FIFO flash queue & expanded flash API (`oxi/tina/tinapp.py`, `docs/forms_sessions.md`)**: Upgraded flash storage from a single overwriting slot to a bounded FIFO queue (`app.max_flashes = 20`) with automatic migration of legacy single-slot `session["flash"]` entries. Added `await app.flash(msg, level="info", timeout=5)` shorthand, `await app.get_flashes(level=None)`, `await app.peek_flashes(level=None)`, `await app.clear_flashes(level=None)`, plus `escape=True` HTML-escaping and `extra={...}` metadata support on `set_flash()` / `flash()`.
- **CSS-safe custom flash levels (`oxi/tina/tinapp.py`)**: Accepted standard categories (`info`, `success`, `warning`, `error`, `danger`, `debug`) and any CSS-safe custom identifier (`^[a-z][a-z0-9_-]{0,31}$`) while safely falling back invalid/unsafe strings to `"info"`. Added optional `app.flash_levels` allow-list for apps wanting strict enforcement.
- **Zero-polling SSE/WebSocket flash push (`oxi/tina/tinapp.py`)**: Added `await app.wait_for_flash(timeout=None, level=None, poll_interval=1.0)` using thread-safe, loop-safe per-session `asyncio.Event` notifications for instant in-process wake-up, with automatic periodic reload fallback for multi-process backends (e.g., Redis) and leak-free waiter cleanup on disconnect.

### Changed
- **Streaming-aware flash reloads (`oxi/tina/tinapp.py`)**: Marked WebSocket and SSE requests with `is_streaming=True` so ordinary HTTP `get_flash()` polls skip redundant second session-store reads when empty, while long-lived SSE/WebSocket handlers continue to auto-reload seamlessly.

### Fixed
- **Preserved `'success'` flash level & guaranteed `SmartDict` return (`oxi/tina/tinapp.py`)**: Stopped silently downgrading `'success'` flashes to `'info'`, and wrapped all popped/peeked flash items in `SmartDict` so attribute access (`flash.level`, `flash.msg`) always works after JSON deserialization from any session backend.

---

## [1.8.0] - 2026-12-20 — Pluggable Session Backends for `OxiApp`

### Added
- **Pluggable session backends (`oxi/session_backends.py`, `oxi/oxiapp.py`, `oxi/config.py`, `oxi/__init__.py`)**: Introduced a minimal async `SessionBackend` interface (`load`, `save`, `delete`, optional `initialize`/`cleanup`/`close`) and `resolve_session_backend()` supporting:
  - `sqlite` / `tina` / `oxi` *(default)*: Persistent SQLite WAL store (`SQLiteSessionBackend`).
  - `memory`: Thread-safe JSON-isolated in-memory store with TTL expiry and bounded `max_sessions` eviction (`MemorySessionBackend`).
  - `cookie`: Zero-dependency HMAC-SHA256 signed client-side cookie store with tamper/expiry validation, `max_cookie_size` guard, and `OXI_SESSION_SECRET` / `session_secret` support (`CookieSessionBackend`).
  - `redis`: Optional distributed Redis store via `redis.asyncio` with native `EX` TTL and automatic `lifespan.shutdown` teardown (`RedisSessionBackend`).
  - `none` / `null`: Stateless mode emitting no session cookies and creating no database files (`NullSessionBackend`).
  - Custom `SessionBackend` instances or `"module:attr"` import paths, configurable via `OxiApp(..., session_backend=...)`, `app.set_session_backend(...)`, `OXI_SESSION_BACKEND`, or `"session_backend"` / `"session_ttl"` in `config.json`.
- **Documentation (`docs/forms_sessions.md`, `docs/api.md`, `docs/architecture.md`)**: Documented all built-in and custom session backends, configuration examples, security notes for signed cookies, and full Sphinx autodoc API reference.

### Changed
- **Pre-header session commit & subclass hooks (`oxi/tina/tinapp.py`)**: Added clean subclass hooks (`_init_session_store()`, `_init_request_session()`, `_queue_initial_session_cookie()`, `session_cookie_name`) while keeping `TinApp` standalone, and committed `save_session()` prior to flushing headers on `200`, `redirect()`, `nocontent()`, and `reload()` responses (eliminating redirect-before-commit races and enabling signed client-side cookies).

### Fixed
- **`OxiApp(..., state=...)` initialization (`oxi/oxiapp.py`)**: Popped `state` before forwarding `**kw` to `TinApp.__init__()` so passing initial lifespan state no longer raises `TypeError`.

---

## [1.7.8] - 2026-12-20 — Hardened `TinApp` Sessions, Cookies, SQLite WAL Store & Concurrency

### Added
- **Session lifecycle & maintenance helpers (`oxi/tina/tinapp.py`, `docs/forms_sessions.md`)**: Added `await app.rotate_session()` (session fixation protection on login), `await app.delete_session()` (full DB deletion + cookie expiry on logout), `await app.reload_session()` (refresh snapshot in long-lived WS/SSE handlers), `await app.cleanup_expired_sessions()`, and configurable `app.session_ttl` (default `3600` seconds).
- **Cookie security attributes (`oxi/tina/tinapp.py`)**: Extended `set_cookie()` and `del_cookie()` with `path="/"`, `httponly`, `secure`, and `samesite="Lax"` keyword options. `session_id` cookies are now issued with `Path=/; HttpOnly; SameSite=Lax` and automatic `Secure` on HTTPS or `X-Forwarded-Proto: https`.

### Changed
- **SQLite WAL store, atomic upserts & TTL enforcement (`oxi/tina/tinapp.py`)**: Enabled `PRAGMA journal_mode=WAL` + `busy_timeout=5000`, replaced separate `SELECT`/`INSERT`/`UPDATE` logic with atomic `INSERT ... ON CONFLICT(sid) DO UPDATE`, added an indexed `expires_at` column with automatic `ALTER TABLE` migration for legacy databases, and added periodic lazy pruning of expired sessions.
- **Dirty-tracking & session fixation defense (`oxi/tina/tinapp.py`)**: Rejected unknown, malformed, or expired client-supplied `session_id` tokens in favor of fresh 256-bit `secrets.token_hex(32)` tokens. Skipped redundant SQLite writes on unmodified existing sessions (preventing read-only requests from overwriting concurrent writers) and skipped empty-row inserts on unmatched/404/`OPTIONS`/read-only WS & SSE traffic.
- **Loop-independent SQLite synchronization (`oxi/tina/tinapp.py`)**: Replaced module-level `asyncio.Lock()` with a `threading.Lock()` acquired inside `asyncio.to_thread()` workers so running multiple sequential event loops never raises cross-loop errors.

### Fixed
- **Cookie header parsing & `del_cookie()` (`oxi/tina/tinapp.py`)**: Safely parsed multiple `Cookie` headers using `latin-1` and `split("=", 1)` (fixing crashes when cookie values contain `=`), fixed `max_age=0` in `set_cookie()`/`del_cookie()` to emit `Max-Age=0; Expires=Thu, 01 Jan 1970 00:00:00 GMT`, and deduplicated queued `Set-Cookie` headers by cookie name.
- **Isolated `ContextVar` default & relative package imports (`oxi/tina/context.py`, `oxi/tina/tinapp.py`)**: Changed `current_session` default from a shared mutable `SmartDict` to `None`, and switched `tinapp.py` to try relative imports first so `oxi.tina.tinaserver.TinaHandler` and `oxi.tina.context.current_session` are never split into duplicate module instances.
- **Missing `csrf_token` regeneration & `get_flash()` persistence (`oxi/tina/tinapp.py`)**: Fixed the 3-argument `set_session_value` `TypeError` when regenerating a missing `csrf_token`, eliminated double-saves in `get_flash()`, and refreshed the snapshot via `reload_session()` so flash consumption in long-lived handlers always persists to SQLite.

---

## [1.7.7] - 2026-12-20 — Mounted `POST`/`PUT`/`PATCH` Sub-Apps & Multi-Chunk ASGI Uploads

### Fixed
- **Mounted sub-app HTTP methods & body forwarding (`oxi/tina/tinapp.py`)**: Updated `TinApp.mount()` to register all HTTP methods (`GET`, `POST`, `PUT`, `PATCH`, `DELETE`, `HEAD`) instead of `GET`-only, and skipped pre-consuming `receive()` in `TinApp.__call__()` for mounted routes (`_is_mounted = True`) so mounted ASGI/WSGI sub-apps receive the untouched request body stream.
- **Multi-chunk ASGI body assembly (`oxi/tina/tinapp.py`)**: Looped `receive()` until `more_body` is `False` for `POST`/`PUT`/`PATCH` requests (preventing truncation of large uploads on Uvicorn/Hypercorn), guarded `self.form = self.forms[0]` when `form_list` is empty, and added a defensive `hasattr(ws, "_cancel_heartbeat")` guard during WebSocket teardown.

---

## [1.7.6] - 2026-12-20 — Simplified `error(code, msg)` API & `TinApp` Lifecycle Fixes

### Changed
- **Simplified `TinApp.error()` and `OxiApp.error()` (`oxi/tina/tinapp.py`, `oxi/oxiapp.py`, `oxi/apps/demo.py`, `docs/oxiapp.md`)**: Reduced the method signature on both classes to `async def error(self, code: int = 404, msg: str = "")`, pulling `scope` and `send` automatically from the active request context and deriving the HTTP reason phrase via `http.HTTPStatus` (normalizing invalid/non-standard codes to `400 Bad Request`). Updated internal callers, `/raise` in `demo.py`, and Read the Docs examples.

### Fixed
- **Prevented duplicate ASGI responses after `error()` / `redirect()` (`oxi/tina/tinapp.py`)**: Tracked `http.response.start` via `tracked_send` (`response_sent`) and treated `None` route return values as `b""`, stopping matched handlers that already sent a response from emitting a second HTTP response or falling through to `self.next`.
- **Isolated route lists per app instance (`oxi/tina/tinapp.py`)**: Replaced mutable default list arguments (`routes=[]`, `ws_routes=[]`, `sse_routes=[]`) in `TinApp.__init__()` with `None` defaults so separate `TinApp`/`OxiApp` instances in the same process never share routes.
- **Accurate UTF-8 `Content-Length` in `TinApp.error()` (`oxi/tina/tinapp.py`)**: Computed `Content-Length` from UTF-8 encoded bytes rather than character length.

---

## [1.7.5] - 2026-12-20 — Demo Chatroom Drag-and-Drop File & Media Sharing

### Added
- **Drag-and-drop file & media sharing in Oxi Chat Room (`oxi/apps/static/chatroom.html`, `oxi/apps/static/js/chat.js`, `oxi/apps/demo.py`, `oxi/apps/chatroom.py`)**: Added full drag-and-drop overlay, **Share File** picker button, and `Ctrl+V` clipboard image paste (up to 700 KB per file) with safe DOM rendering for inline image thumbnails (click to view full size), `<audio>`/`<video>` players, downloadable attachment cards, and `chat.file` WebSocket broadcasting with bounded 100-message history.

### Fixed
- **Chatroom broadcast safety & layout (`oxi/apps/demo.py`, `oxi/apps/chatroom.py`, `oxi/apps/static/chatroom.html`, `oxi/apps/static/js/chat.js`)**: Iterated safely over `list(connections)` when pruning closed sockets, released `tlock` before awaiting `send2all()`, re-bound WebSocket event handlers on reconnect, switched message rendering from `innerHTML` to safe DOM nodes, and fixed `.msgcontainer` line height so multi-line messages and inline media never clip.

---

## [1.7.4] - 2026-12-20 — Static Typing Cleanup for WebSocket Dispatch

### Fixed
- **Pylance `reportOptionalCall` diagnostic (`oxi/server.py`)**: Added explicit `Callable[..., Awaitable[Any]]` type annotations to `_active_ws_handler` and `configure_ws_backend()`, and bound the resolved handler to a local variable in `dispatch_websocket()` for clean static type narrowing.

---

## [1.7.3] - 2026-12-20 — Pluggable WebSocket Backends (`--ws`)

### Added
- **Pluggable WebSocket backends (`oxi/ws_backends.py`, `oxi/__main__.py`, `oxi/server.py`, `oxi/config.py`)**: Added `--ws <backend>` CLI option, `OXI_WS_BACKEND` environment variable, and `"ws_backend"` setting in `config.json` (default: `"oxi"`) across all three engines (C++, Julia, and Python):
  - `oxi` (alias `native`): Oxi's built-in zero-dependency RFC 6455 engine.
  - `wsproto`: Sans-I/O `wsproto.WSConnection` adapter with `permessage-deflate` negotiation support.
  - `websockets`: Sans-I/O `websockets >= 11.0` `ServerProtocol` adapter with clear fail-fast version checks.
  - `none`: Disables WebSocket upgrades with HTTP `403 Forbidden`.
  - `module:callable`: Dynamically loads any user-supplied `async def handler(scope, reader, writer, app)`.
- **Documentation & CLI help (`oxi/src/server.cpp`, `README.md`, `docs/quickstart.md`, `docs/realtime.md`)**: Documented `--ws` options, precedence, and examples across CLI help, README, Quickstart, and the Real-Time guide.

---

## [1.7.2] - 2026-12-20 — Design Philosophy Documentation

### Added
- **Design philosophy documentation (`README.md`, `docs/index.md`, `docs/architecture.md`)**: Documented Oxi's *"Batteries Included, Zero Lock-In"* philosophy — zero-dependency built-in defaults (routing, native RFC 6455 WebSockets across all three engines, SSE, forms, uploads, SQLite sessions, flash, templates, static serving, CGI/PHP) paired with strict ASGI 3.0 / WSGI boundaries and composable, replaceable components.

---

## [1.7.1] - 2026-12-20 — Full RFC 6455 WebSocket Engine Hardening

### Added
- **Fragmented WebSocket message reassembly (`oxi/server.py`)**: Added RFC 6455 §5.4 multi-frame message reassembly (`FIN=0` + `opcode 0` continuations) for text and binary frames across all three server engines (C++, Julia, Python), including mid-message control frame interleaving, strict UTF-8 validation (`1007`), and total reassembled `MAX_WS_PAYLOAD` (`1009`) enforcement.
- **Transport-level Ping/Pong & handshake negotiation (`oxi/server.py`)**: Automatically answers incoming client Pings (`opcode 9`) with matching Pong frames (`opcode 10`) and absorbs incoming Pongs inside `websocket_handler()` for universal ASGI 3.0 framework compatibility (FastAPI, Starlette, Litestar, OxiApp), while preserving outgoing `websocket.ping` support; added `Sec-WebSocket-Protocol` and extra `websocket.accept` header echoing.
- **Close code/reason & pre-accept rejection support (`oxi/server.py`)**: Validated received RFC 6455 close codes (`_is_valid_ws_close_code`), decoded and forwarded UTF-8 close `reason` strings, echoed close handshakes back to clients, supported outgoing UTF-8 close reasons (UTF-8-safe ≤ 123-byte truncation), and returned `HTTP/1.1 403 Forbidden` when an app sends `websocket.close` prior to `websocket.accept`.

### Fixed
- **Large WebSocket payload decoding (`oxi/server.py`)**: Fixed little-endian extended payload length decoding (`<H`/`<Q` → big-endian `>H`/`>Q`), fixed the `len(l) < 8` check for 64-bit (`127`) frames, replaced `reader.read(n)` with `reader.readexactly(n)` to prevent multi-packet TCP truncation, added fast XOR unmasking (`_unmask_ws_payload`), and rejected unmasked client frames, non-zero RSV bits, fragmented control frames, and oversized control frames with close code `1002`.
- **Close frames with reason & abrupt disconnects (`oxi/server.py`)**: Fixed `struct.error` when receiving close frames containing a reason string (`payload[:2]`), rejected 1-byte close payloads (`1002`), and cleanly translated abrupt TCP EOF into ASGI `websocket.disconnect` (`1006`).
- **Case-insensitive WebSocket upgrade & ASGI scope metadata (`oxi/server.py`)**: Made `Connection: upgrade` / `Upgrade: websocket` detection case-insensitive in `get_scope()`, fixed `"extensions:"` → `"extensions"` (advertising `"websocket.ping": {}`), and normalized `scope["subprotocols"]` to `list[str]`.

---

## [1.6.18] - 2026-12-19 — Silent App Runtime & Isolated `oxi.app` / `oxi.form` Logging

### Changed
- **Isolated `oxi.app` logging (`oxi/tina/tinapp.py`, `oxi/oxiapp.py`)**: Replaced all runtime `print(...)` calls in `TinApp` (route matching, SQLite session persistence, ASGI lifespan, HTTP error handling, SSE streaming, fallback delegation, and `error()`) and `traceback.print_exc()` calls in `OxiApp` lifespan failure handlers with an isolated `oxi.app` logger (`NullHandler` by default) so application diagnostics never pollute server stdout/stderr.
- **Isolated `oxi.form` logging (`oxi/tina/tinaserver.py`)**: Replaced `print(...)` calls in `TinaHandler.form_list()` and `TinaHandler.form()` with an isolated `oxi.form` logger (`NullHandler`).
- **Demo chatroom console cleanup (`oxi/apps/demo.py`)**: Silenced verbose chatroom WebSocket debug `print(...)` statements in the demo app.

### Fixed
- **Clean lifecycle & resource teardown (`oxi/tina/tinapp.py`)**: Returned immediately after `lifespan.shutdown.complete` in `TinApp.__call__`, guarded `conn.close()` in all SQLite session helpers (including closing the connection in `create_session_db()`), suppressed expected client disconnect errors (`BrokenPipeError`, `ConnectionResetError`, `OSError`) during SSE streaming and `self.next` delegation while propagating `asyncio.CancelledError`, and ensured `current_session.reset(session_token)` always runs in `finally:`.

---

## [1.6.17] - 2026-12-19 — ASGI 3.0 WebSocket Compliance & Clean Exception Handling

### Changed
- **ASGI 3.0 heartbeat auto-detection (`oxi/tina/websocket.py`)**: `WebSocket(..., heartbeat_rate=None)` now enables app-level `websocket.ping` heartbeats only when running under servers that support it (OxiServer, TinA, or servers advertising a `websocket.ping` ASGI extension) and defaults to disabled (`0`) on standard ASGI 3.0 servers (Uvicorn, Hypercorn, Daphne) that manage RFC 6455 ping/pong at the transport layer.
- **Isolated WebSocket logging (`oxi/tina/websocket.py`)**: Removed all `print()` statements from `WebSocket` and added an isolated `oxi.websocket` logger with a `NullHandler` so application logs never bleed into server stdout.
- **Proper exception propagation (`oxi/tina/websocket.py`)**: Removed broad `except Exception` swallowing in `WebSocket.send()`; broken-socket `OSError`s translate cleanly to `WSDisconnection(code=1006)` while unexpected application exceptions bubble up to the ASGI server.

### Fixed
- **Uvicorn / ASGI 3.0 JSON frame compatibility (`oxi/tina/websocket.py`)**: Fixed `receive_json()` crashing with `AttributeError: 'NoneType' object has no attribute 'decode'` when standard ASGI servers include `"bytes": None` alongside `"text"` in `websocket.receive` events, and replaced bare `except:` with `(json.JSONDecodeError, ValueError)`.
- **WebSocket route dispatch & teardown (`oxi/tina/tinapp.py`)**: Switched WebSocket route matching from prefix (`startswith`) to exact normalized path matching, rejected unmatched WebSocket paths with `websocket.close` (code `1000`), silently unwound `(WSDisconnection, BrokenPipeError, ConnectionResetError)` while letting real application exceptions propagate, and guaranteed heartbeat cancellation, session saving, and `ContextVar` reset in `finally:`.
- **ASGI `websocket.close` payload (`oxi/tina/websocket.py`)**: Omitted empty `reason` keys from `websocket.close` events for broader ASGI 3.0 server compatibility.

---

## [1.6.16] - 2026-12-19 — Clean WebSocket Shutdown & `oxiserver --dev` Live Reload

### Added
- **Live auto-reload dev mode (`oxi/__main__.py`)**: Added `--dev` (and `--reload` alias) to `oxiserver`, powered by a lightweight cross-platform parent supervisor that recursively watches `.py` files and `config.json`, gracefully restarts the server on changes (triggering `lifespan.shutdown`), and survives syntax errors until fixed.
- **Pending-task shutdown helper (`oxi/server.py`)**: Added `cancel_pending_tasks()` to cancel and drain active WebSocket, heartbeat, and SSE tasks before closing the event loop.
- **CLI & documentation updates (`oxi/server.py`, `oxi/src/server.cpp`, `README.md`, `docs/quickstart.md`)**: Documented `--dev` / `--reload` in `--help` output and quickstart guides.

### Fixed
- **Clean WebSocket & heartbeat teardown (`oxi/tina/websocket.py`, `oxi/server.py`, `oxi/src/server.cpp`)**: Tracked and cancelled `WebSocket._heartbeat_task` on disconnect/close, stopped bare `except:` blocks from calling `await self.close()` on `CancelledError` / closed loops, handled `CancelledError` in `websocket_handler()` with a best-effort `1001 Going Away` frame, and added a 5-second lifespan timeout plus pending-task cancellation in C++'s `_stop_server()`.

---

## [1.6.15] - 2026-12-19 — Nested CGI Directory Protection in `static.py` & GitHub Language Stats

### Fixed
- **Nested `cgi-bin` directory listing protection (`oxi/static.py`)**: Added exact path-segment helper `in_cgi_dir()` and wired it into `handle_send_dir()` and `is_cgi_app()` so listing any CGI directory at any depth (e.g., `/img/cgi-bin/`, `/cgi-bin/other/`) returns `403 Forbidden`, matching `server.cpp` and `server.jl` without falsely blocking names like `/mycgi-bindata/`.
- **Non-directory 400 error formatting (`oxi/static.py`)**: Fixed a stray `$(web_path)` string interpolation typo in `handle_send_dir()`.

### Changed
- **GitHub Linguist rules (`.gitattributes`)**: Switched to an explicit allowlist so GitHub language statistics count only Python (`.py`), C++ (`.cpp`, `.hpp`), and Julia (`.jl`).

---

## [1.6.14] - 2026-12-19 — Clean Cross-Platform Wheel Packaging Safeguard

### Fixed
- **Prevented bundling compiled C++ binaries into `py3-none-any` wheels**: Added an automatic packaging safeguard in the release workflow (`.agents/skills/release-oxi/SKILL.md` and `setup.sh`) that temporarily swaps `oxi/server` with `oxi/server.stub` during `python3 -m build` and restores any locally compiled binary on exit. Republished clean stub-only distributions replacing `1.6.13`.

---

## [1.6.13] - 2026-12-19 — Unified Error Page Style Across All Engines

### Changed
- **Unified HTML error page UI (`oxi/src/server.cpp`, `oxi/server.jl`)**: Updated `send_error_html()` in the C++ engine to use the same card-based monospace `.error-container` layout, red heading, `.details` panel (including `Server Timestamp`), and footer used by `oxi/static.py`, `oxi/server.py`, and `OxiApp`, and aligned the Julia engine's error footer text.

---

## [1.6.12] - 2026-12-19 — Unified Directory Listing Style Across All Engines

### Added
- **Preserved legacy C++ directory listing renderer (`oxi/src/server.cpp`, `oxi/src/server.hpp`)**: Retained the previous C++ directory listing style as `handle_send_dir_old_style` to support future pluggable listing themes.

### Changed
- **Unified directory listing UI (`oxi/src/server.cpp`, `oxi/server.jl`)**: Updated `handle_send_dir_cpp` in the C++ engine to match `oxi/static.py`'s monospace Nginx-style HTML/CSS, parent directory navigation, and footer, and aligned the Julia engine's footer text so all three engines deliver an identical look.

### Fixed
- **Hidden file filtering in C++ directory listings (`oxi/src/server.cpp`)**: Skipped dot-prefixed entries (such as `.git` and `.env`) in `handle_send_dir_cpp`, matching `oxi/static.py` and `oxi/server.jl`.

---

## [1.6.11] - 2026-12-18 — README Version Header & Badges

### Added
- **README version & status badges (`README.md`)**: Added the `Current version` display along with PyPI version, Pepy total downloads, and Read the Docs status badges under the project header.

### Changed
- **Release workflow (`.agents/skills/release-oxi/SKILL.md`, `AGENTS.md`)**: Updated the release checklist to keep `Current version` in `README.md` synchronized with `oxi/_version.py` on every release.

---

## [1.6.10] - 2026-12-18 — Rename `oxi/app.py` to `oxi/oxiapp.py` & Fix `sys.path` Priority

### Added
- **Top-level `OxiApp` export (`oxi/__init__.py`)**: Re-exported `OxiApp` directly from `oxi` so users can import via `from oxi import OxiApp` as well as `from oxi.oxiapp import OxiApp`.
- **Zero-file `oxi.app` backwards-compatibility alias**: Registered `sys.modules.setdefault("oxi.app", oxiapp)` in `oxi/__init__.py` so existing `from oxi.app import OxiApp` imports keep working without keeping an `oxi/app.py` file on disk.

### Changed
- **Renamed `oxi/app.py` to `oxi/oxiapp.py`**: Eliminated filename collisions with user applications named `app.py` (including projects generated by `scaffolding`).
- **Updated scaffolding, demos, and documentation**: Switched internal demos, `oxi/scaffolding.py`, `README.md`, `taxonomy.md`, and all Read the Docs pages to `oxi.oxiapp`.

### Fixed
- **`sys.path` module resolution priority (`oxi/server.py`, `oxi/static.py`, `oxi/oxiapp.py`)**: Ensured `load_application_target()` always moves `CWD` to `sys.path[0]` and avoided prepending `oxi/` ahead of `CWD`, preventing user modules (`app.py`, `config.py`, `utils.py`, `apps/`) from being shadowed by internal `oxi` files.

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
