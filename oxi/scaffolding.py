# -*- coding: utf-8 -*-
"""Project scaffolding CLI for Oxi applications (part of Oxi Studio)."""

import argparse
import json
import re
import shutil
import sys
from pathlib import Path

OXI_PKG_DIR = Path(__file__).resolve().parent

MOBILE_FIRST_CSS = """/* Mobile-first sticky shell & base styles for your Oxi application */
:root {
    --oxi-primary: #008080;
    --oxi-primary-dark: #006666;
    --oxi-accent: #4682b4;
    --oxi-accent-dark: #356691;
    --oxi-bg: #f4f6f8;
    --oxi-card: #ffffff;
    --oxi-text: #1f2933;
    --oxi-muted: #52606d;
    --oxi-border: #d9e2ec;
    --oxi-radius: 10px;
    --oxi-shadow: 0 2px 10px rgba(15, 23, 42, 0.06);
}

*,
*::before,
*::after {
    box-sizing: border-box;
}

html {
    font-size: 16px;
    -webkit-text-size-adjust: 100%;
    height: 100%;
}

body {
    margin: 0;
    padding: 0;
    height: 100vh;
    height: 100dvh;
    display: flex;
    flex-direction: column;
    overflow: hidden;
    background-color: var(--oxi-bg);
    color: var(--oxi-text);
    font-family: system-ui, -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
    line-height: 1.55;
}

nav.oxi-nav {
    flex: 0 0 auto;
    width: 100%;
    z-index: 20;
    padding-top: env(safe-area-inset-top, 0px);
}

flex-menu:not(:defined) {
    opacity: 0;
    visibility: hidden;
    transition: opacity 0.25s ease;
}

main.oxi-main {
    flex: 1 1 auto;
    min-height: 0;
    padding-top: 2.5rem;
    overflow-y: auto;
    overflow-x: hidden;
    -webkit-overflow-scrolling: touch;
    display: flex;
    flex-direction: column;
}

.oxi-container {
    width: 100%;
    max-width: 960px;
    margin: 0 auto;
    padding: 1rem;
    flex: 1;
}

.oxi-hero {
    text-align: center;
    padding: 1.25rem 1rem 1rem;
}

.oxi-logo {
    width: 80px;
    height: 80px;
    border-radius: 16px;
    object-fit: cover;
    box-shadow: var(--oxi-shadow);
    margin-bottom: 0.75rem;
}

.oxi-badge {
    display: inline-block;
    padding: 0.2rem 0.65rem;
    border-radius: 999px;
    background: #e0f2f1;
    color: var(--oxi-primary-dark);
    font-size: 0.82rem;
    font-weight: 600;
}

.card {
    background: var(--oxi-card);
    border: 1px solid var(--oxi-border);
    border-radius: var(--oxi-radius);
    box-shadow: var(--oxi-shadow);
    padding: 1.25rem;
    margin-bottom: 1rem;
}

.stack {
    display: flex;
    flex-direction: column;
    gap: 0.75rem;
}

.grid {
    display: grid;
    grid-template-columns: 1fr;
    gap: 1rem;
}

.btn {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    min-height: 44px;
    padding: 0.65rem 1.15rem;
    border-radius: 8px;
    border: none;
    background: var(--oxi-primary);
    color: #fff;
    font-weight: 600;
    cursor: pointer;
    text-decoration: none;
}

.btn:hover {
    background: var(--oxi-primary-dark);
    text-decoration: none;
}

.btn-accent {
    background: var(--oxi-accent);
}

.btn-accent:hover {
    background: var(--oxi-accent-dark);
}

h1, h2, h3 {
    color: var(--oxi-accent);
    margin-top: 0;
    line-height: 1.25;
}

h1 {
    font-size: clamp(1.5rem, 4.5vw, 2.2rem);
}

code {
    background: #eaf0f6;
    color: #102a43;
    padding: 0.12rem 0.38rem;
    border-radius: 4px;
    font-size: 0.9em;
}

img, video {
    max-width: 100%;
    height: auto;
}

a {
    color: var(--oxi-primary);
    text-decoration: none;
}

a:hover {
    text-decoration: underline;
}

footer.oxi-footer {
    flex: 0 0 auto;
    text-align: center;
    padding: 0.65rem 1rem max(0.65rem, env(safe-area-inset-bottom, 0px));
    font-family: monospace;
    font-size: 0.82rem;
    color: var(--oxi-muted);
    border-top: 1px solid var(--oxi-border);
    background: #fff;
}

/* Tablet enhancements */
@media (min-width: 640px) {
    .oxi-container {
        padding: 1.5rem 1.25rem;
    }

    .card {
        padding: 1.6rem 2rem;
    }

    .grid {
        grid-template-columns: repeat(2, minmax(0, 1fr));
    }
}

/* Desktop enhancements */
@media (min-width: 960px) {
    .grid {
        grid-template-columns: repeat(3, minmax(0, 1fr));
    }
}
"""

INDEX_JS = """console.log('Loaded');

// Register PWA Service Worker for installability & offline shell caching
if ('serviceWorker' in navigator) {
    window.addEventListener('load', () => {
        navigator.serviceWorker.register('/sw.js').catch(() => {});
    });
}
"""


def build_manifest_json(project_name: str) -> str:
    """Return a Web App Manifest enabling PWA installation on desktop & mobile."""
    short_name = project_name[:12] if len(project_name) > 12 else project_name
    manifest = {
        "name": project_name,
        "short_name": short_name,
        "description": f"{project_name} — Mobile-first Oxi web application.",
        "start_url": "/",
        "scope": "/",
        "display": "standalone",
        "background_color": "#f4f6f8",
        "theme_color": "#008080",
        "icons": [
            {
                "src": "/img/app-icon-192.png",
                "sizes": "192x192",
                "type": "image/png",
                "purpose": "any maskable",
            },
            {
                "src": "/img/app-icon-512.png",
                "sizes": "512x512",
                "type": "image/png",
                "purpose": "any maskable",
            },
            {
                "src": "/img/app-icon.svg",
                "sizes": "any",
                "type": "image/svg+xml",
                "purpose": "any",
            },
        ],
    }
    return json.dumps(manifest, indent=2) + "\n"


def build_service_worker_js(project_name: str) -> str:
    """Return a lightweight network-first PWA Service Worker."""
    slug = re.sub(r"[^a-z0-9]+", "-", project_name.lower()).strip("-") or "oxi-app"
    return f"""// Lightweight PWA Service Worker for {project_name}
const CACHE_NAME = '{slug}-v1';
const SHELL_ASSETS = [
  '/',
  '/css/styles.css',
  '/js/index.js',
  '/manifest.json',
  '/img/app-icon.svg',
  '/img/app-icon-192.png'
];

self.addEventListener('install', (event) => {{
  event.waitUntil(
    caches.open(CACHE_NAME)
      .then((cache) => cache.addAll(SHELL_ASSETS))
      .then(() => self.skipWaiting())
  );
}});

self.addEventListener('activate', (event) => {{
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(
        keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k))
      ))
      .then(() => self.clients.claim())
  );
}});

self.addEventListener('fetch', (event) => {{
  if (event.request.method !== 'GET') return;
  event.respondWith(
    fetch(event.request)
      .then((response) => {{
        if (response && response.status === 200 && response.type === 'basic') {{
          const copy = response.clone();
          caches.open(CACHE_NAME).then((cache) => cache.put(event.request, copy));
        }}
        return response;
      }})
      .catch(() => caches.match(event.request))
  );
}});
"""


def build_stock_icon_svg(project_name: str) -> str:
    """Return a crisp, customizable circular SVG stock icon for the new app."""
    words = [w for w in re.split(r"[^A-Za-z0-9]+", project_name) if w]
    if len(words) >= 2:
        initials = (words[0][0] + words[1][0]).upper()
    elif words:
        initials = words[0][:2].upper()
    else:
        initials = "OX"
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512" role="img" aria-label="{project_name}">
  <defs>
    <linearGradient id="bg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#008080"/>
      <stop offset="100%" stop-color="#4682b4"/>
    </linearGradient>
  </defs>
  <circle cx="256" cy="256" r="244" fill="url(#bg)"/>
  <circle cx="256" cy="256" r="224" fill="none" stroke="rgba(255,255,255,0.28)" stroke-width="8"/>
  <text x="256" y="295" text-anchor="middle"
        font-family="system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif"
        font-size="188" font-weight="700" fill="#ffffff" letter-spacing="4">{initials}</text>
</svg>
"""


def build_layout_template(project_name: str = "Oxi App") -> str:
    """Return the base ``templates/layout.html`` shell extended by all pages."""
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0, viewport-fit=cover">
    <meta name="theme-color" content="#008080">
    <meta name="apple-mobile-web-app-capable" content="yes">
    <meta name="apple-mobile-web-app-status-bar-style" content="default">
    <meta name="apple-mobile-web-app-title" content="{project_name}">
    <meta property="og:title" content="{project_name}">
    <meta property="og:image" content="/img/app-icon-512.png">
    <title>{{#block title #}}{project_name}{{#endblock #}}</title>
    <link rel="manifest" href="/manifest.json">
    <link rel="icon" type="image/svg+xml" href="/img/app-icon.svg">
    <link rel="icon" type="image/png" sizes="192x192" href="/img/app-icon-192.png">
    <link rel="apple-touch-icon" href="/img/app-icon-192.png">
    <link rel="stylesheet" href="/css/styles.css">
    <script src="https://unpkg.com/@esavoretti/flexmenu" type="module"></script>
    <script src="/js/index.js" type="module"></script>
    {{#block extra_head #}}{{#endblock #}}
</head>
<body>
    <nav class="oxi-nav">
        <flex-menu bg-color="teal">
            <menu-item href="/" use-default-handler>
                Home
            </menu-item>
            <menu-item href="/contents" use-default-handler>
                Contents
            </menu-item>
            <menu-item href="/about" use-default-handler>
                About
            </menu-item>
        </flex-menu>
    </nav>

    <main class="oxi-main">
        {{#block contents #}}{{#endblock #}}
    </main>

    <footer class="oxi-footer">
        {project_name} &mdash; Powered by OxiServer &amp; OxiApp v.{{{{ version }}}}
    </footer>
    {{#block extra_scripts #}}{{#endblock #}}
</body>
</html>
"""


def build_index_template(project_name: str = "Oxi App") -> str:
    """Return ``templates/index.html`` extending ``layout.html``."""
    return f"""{{#extends "layout.html" #}}

{{#block title #}}Home &mdash; {project_name}{{#endblock #}}

{{#block contents #}}
<div class="oxi-container">
    <section class="oxi-hero">
        <img src="/img/app-icon.svg" alt="{project_name} Logo" class="oxi-logo">
        <h1>Welcome to {project_name}!</h1>
        <p style="color: var(--oxi-muted); max-width: 560px; margin: 0 auto 0.75rem;">
            Your new mobile-first, installable PWA <strong>Oxi</strong> application is up and running.
        </p>
        <span class="oxi-badge">Oxi v.{{{{ version }}}}</span>
    </section>

    <section class="grid">
        <article class="card">
            <h2>Template Inheritance</h2>
            <p>Edit <code>templates/layout.html</code> for the shared navbar &amp; footer, and extend it in every page via <code>&#123;#extends "layout.html" #&#125;</code>.</p>
            <a class="btn" href="/contents">Explore Contents</a>
        </article>
        <article class="card">
            <h2>Routes &amp; Models</h2>
            <p>Add async routes, WebSockets, SSE, <code>OxiModel</code> tables, or pluggable auth right inside <code>app.py</code>.</p>
            <a class="btn btn-accent" href="/about">About This App</a>
        </article>
        <article class="card">
            <h2>PWA Ready</h2>
            <p>Customize <code>static/css/styles.css</code>, <code>static/manifest.json</code>, and <code>static/img/app-icon.svg</code> to match your brand.</p>
        </article>
    </section>
</div>
{{#endblock #}}
"""


def build_contents_template(project_name: str = "Oxi App") -> str:
    """Return ``templates/contents.html`` extending ``layout.html``."""
    return f"""{{#extends "layout.html" #}}

{{#block title #}}Contents &mdash; {project_name}{{#endblock #}}

{{#block contents #}}
<div class="oxi-container">
    <section class="card">
        <h1>Contents</h1>
        <p>Add your application sections, <code>OxiModel</code> CRUD views, forms, and API endpoints here.</p>
        <p><a class="btn" href="/">Back to Home</a></p>
    </section>
</div>
{{#endblock #}}
"""


def build_about_template(project_name: str = "Oxi App") -> str:
    """Return ``templates/about.html`` extending ``layout.html``."""
    return f"""{{#extends "layout.html" #}}

{{#block title #}}About &mdash; {project_name}{{#endblock #}}

{{#block contents #}}
<div class="oxi-container">
    <section class="card">
        <h1>About {project_name}</h1>
        <p>Built with <strong>Oxi v.{{{{ version }}}}</strong> &mdash; Batteries Included, Zero Lock-In.</p>
        <p><a class="btn" href="/">Back to Home</a></p>
    </section>
</div>
{{#endblock #}}
"""


def build_app_py(project_name: str) -> str:
    return f'''# -*- coding: utf-8 -*-
"""Main OxiApp entry point for {project_name}."""

from oxi.oxiapp import OxiApp
from oxi.static import static_app

app = OxiApp("{project_name}", template_dir="templates")


async def _render_page(template_name: str, **context):
    context.setdefault("version", app.version)
    return await app.render(template_name, **context)


@app.get("/")
async def home():
    return await _render_page("index.html")


@app.get("/contents")
async def contents():
    return await _render_page("contents.html")


@app.get("/about")
async def about():
    return await _render_page("about.html")


app.set_next(static_app)
'''


def write_file(path: Path, content: str, executable: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    if executable:
        path.chmod(0o755)
    print(f"  📄 Created {path}")


def _copy_demo_project(target_dir: Path) -> Path:
    """Copy a complete, standalone, editable Oxi Demo App into ``target_dir``."""
    apps_dir = OXI_PKG_DIR / "apps"
    target_dir.mkdir(parents=True, exist_ok=True)

    # Copy demo.py as app.py so `oxiserver app:app --dev` works directly
    shutil.copy2(apps_dir / "demo.py", target_dir / "app.py")
    print(f"  📋 Copied {target_dir / 'app.py'} (from Oxi Demo App)")

    # Copy static/, templates/, and locales/
    for subdir in ("static", "templates", "locales"):
        src = apps_dir / subdir
        if src.is_dir():
            dst = target_dir / subdir
            shutil.copytree(
                src,
                dst,
                dirs_exist_ok=True,
                ignore=shutil.ignore_patterns(".venv", "__pycache__", "*.pyc", "*.sqlite*", "*.bak"),
            )
            print(f"  📦 Copied {dst}")

    return target_dir


def scaffold_project(target_dir: Path, *, include_demo: bool = False, app_name: str | None = None) -> Path:
    """Create the Oxi project directory structure inside ``target_dir``.

    When ``include_demo=True``, copies a complete standalone copy of the Oxi
    Demo App (``app.py``, ``static/``, ``templates/``, ``locales/``) ready to
    run and customize freely.
    """
    target_dir = Path(target_dir).resolve()
    if include_demo:
        return _copy_demo_project(target_dir)

    project_name = app_name or target_dir.name or "My Oxi App"

    # Required directories
    (target_dir / "static" / "js").mkdir(parents=True, exist_ok=True)
    (target_dir / "static" / "img").mkdir(parents=True, exist_ok=True)
    (target_dir / "static" / "css").mkdir(parents=True, exist_ok=True)
    (target_dir / "templates").mkdir(parents=True, exist_ok=True)

    # Static assets (mobile-first sticky shell CSS, JS + PWA manifest & service worker)
    write_file(target_dir / "static" / "js" / "index.js", INDEX_JS)
    write_file(target_dir / "static" / "css" / "styles.css", MOBILE_FIRST_CSS)
    write_file(target_dir / "static" / "manifest.json", build_manifest_json(project_name))
    write_file(target_dir / "static" / "sw.js", build_service_worker_js(project_name))
    write_file(target_dir / "static" / "img" / "app-icon.svg", build_stock_icon_svg(project_name))

    # Copy bundled Oxi Web Components (e.g. <oxi-password>) into static/js/
    oxi_pw_src = OXI_PKG_DIR / "apps" / "static" / "js" / "oxi-password.js"
    if oxi_pw_src.is_file():
        shutil.copy2(oxi_pw_src, target_dir / "static" / "js" / oxi_pw_src.name)
        print(f"  🧩 Copied {target_dir / 'static' / 'js' / oxi_pw_src.name}")

    # Copy stock round PNG icons (192x192, 512x512, logo) and favicon for full PWA installability
    bundled_static = OXI_PKG_DIR / "apps" / "static"
    for src_rel, dst_rel in (
        ("img/oxi_icon_192.png", "img/app-icon-192.png"),
        ("img/oxi_icon_512.png", "img/app-icon-512.png"),
        ("img/oxi_logo.png", "img/oxi_logo.png"),
        ("favicon.ico", "favicon.ico"),
    ):
        src_file = bundled_static / src_rel
        if src_file.is_file():
            dst_file = target_dir / "static" / dst_rel
            dst_file.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src_file, dst_file)
            print(f"  🖼️  Copied {dst_file}")

    # Templates using TemplateLight {#extends "layout.html" #} inheritance
    write_file(target_dir / "templates" / "layout.html", build_layout_template(project_name))
    write_file(target_dir / "templates" / "index.html", build_index_template(project_name))
    write_file(target_dir / "templates" / "contents.html", build_contents_template(project_name))
    write_file(target_dir / "templates" / "about.html", build_about_template(project_name))

    # Main app.py
    write_file(target_dir / "app.py", build_app_py(project_name))
    return target_dir


def main() -> None:
    prog_name = Path(sys.argv[0]).name if sys.argv else "makeapp"
    if prog_name not in ("makeapp", "scaffolding"):
        prog_name = "makeapp"
    parser = argparse.ArgumentParser(
        prog=prog_name,
        description="Create a new mobile-first, installable PWA Oxi project (Oxi Studio).",
    )
    parser.add_argument(
        "name",
        nargs="?",
        default=".",
        help="Project directory name (default: current directory)",
    )
    parser.add_argument(
        "--demo",
        "--with-demo",
        dest="demo",
        action="store_true",
        help="Copy a complete, standalone editable Oxi Demo App (app.py, static/, templates/, locales/).",
    )

    args = parser.parse_args()
    target_dir = Path(args.name).resolve()

    if args.demo:
        print(f"\n🚀 Creating standalone Oxi Demo App copy in: {target_dir}\n")
    else:
        print(f"\n🚀 Scaffolding new Oxi project: {target_dir}\n")
    scaffold_project(target_dir, include_demo=args.demo)

    cd_hint = f"    cd {args.name}\n" if args.name != "." else ""
    print(f"""
✅ Project generated successfully!

To start your new Oxi project:

{cd_hint}    oxiserver app:app --dev

Then open http://localhost:8086 in your browser.
""")


if __name__ == "__main__":
    main()
