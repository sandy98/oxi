# -*- coding: utf-8 -*-
"""Project scaffolding CLI for Oxi applications (part of Oxi Studio)."""

import argparse
import json
import re
import shutil
import sys
from pathlib import Path

OXI_PKG_DIR = Path(__file__).resolve().parent

MOBILE_FIRST_CSS = """/* Mobile-first base styles for your Oxi application */
:root {
    --oxi-primary: #008080;
    --oxi-primary-dark: #006666;
    --oxi-accent: #4682b4;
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
}

body {
    margin: 0;
    padding: 0;
    min-height: 100dvh;
    display: flex;
    flex-direction: column;
    background-color: var(--oxi-bg);
    color: var(--oxi-text);
    font-family: system-ui, -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
    line-height: 1.55;
    padding-bottom: env(safe-area-inset-bottom, 0px);
}

nav {
    width: 100%;
    padding-top: env(safe-area-inset-top, 0px);
}

flex-menu:not(:defined) {
    opacity: 0;
    visibility: hidden;
    transition: opacity 0.25s ease;
}

main {
    width: 100%;
    max-width: 960px;
    margin: 0 auto;
    padding: 1rem;
    flex: 1;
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

h1, h2, h3 {
    color: var(--oxi-accent);
    margin-top: 0;
    line-height: 1.25;
}

h1 {
    font-size: clamp(1.5rem, 4.5vw, 2.2rem);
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

footer {
    text-align: center;
    padding: 1rem;
    font-family: monospace;
    font-size: 0.85rem;
    color: var(--oxi-muted);
    border-top: 1px solid var(--oxi-border);
    background: #fff;
    margin-top: auto;
}

/* Tablet enhancements */
@media (min-width: 640px) {
    main {
        padding: 1.75rem 1.5rem;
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

document.addEventListener('DOMContentLoaded', () => {
    const hashRoutes = {
        '#home': '/',
        '#contents': '/contents',
        '#about': '/about',
    };

    const navigateForHash = () => {
        const target = hashRoutes[window.location.hash];
        if (target && window.location.pathname !== target) {
            window.location.assign(target);
        }
    };

    window.addEventListener('hashchange', navigateForHash);
});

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


def build_index_template(include_demo: bool = False, project_name: str = "Oxi App") -> str:
    demo_item = ""
    if include_demo:
        demo_item = (
            '            <menu-item href="/demo" use-default-handler>\n'
            '                Demo\n'
            '            </menu-item>\n'
        )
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
    <title>{{{{ title }}}} &mdash; {project_name}</title>
    <link rel="manifest" href="/manifest.json">
    <link rel="icon" type="image/svg+xml" href="/img/app-icon.svg">
    <link rel="icon" type="image/png" sizes="192x192" href="/img/app-icon-192.png">
    <link rel="apple-touch-icon" href="/img/app-icon-192.png">
    <link rel="stylesheet" href="/css/styles.css">
    <script src="https://unpkg.com/@esavoretti/flexmenu" type="module"></script>
    <script src="/js/index.js" type="module"></script>
</head>
<body>
    <nav>
        <flex-menu bg-color="teal">
            <menu-item href="#home" use-default-handler>
                Home
            </menu-item>
            <menu-item href="#contents" use-default-handler>
                Contents
            </menu-item>
{demo_item}            <menu-item href="#about" use-default-handler>
                About
            </menu-item>
        </flex-menu>
    </nav>
    <main>
        <section class="card">
            {{{{ contents }}}}
        </section>
    </main>
    <footer>
        Powered by OxiServer &amp; OxiApp
    </footer>
</body>
</html>
"""


def build_app_py(project_name: str, include_demo: bool = False) -> str:
    if include_demo:
        next_setup = """from demo import app as demo_app

# Mount the Oxi demo home at /demo and chain remaining demo/static routes
app.mount(demo_app, "/demo", "/home")
app.set_next(demo_app)
"""
    else:
        next_setup = """app.set_next(static_app)
"""

    return f'''# -*- coding: utf-8 -*-
"""Main OxiApp entry point for {project_name}."""

from oxi.oxiapp import OxiApp
from oxi.static import static_app

app = OxiApp("{project_name}", template_dir="templates")


@app.get("/")
async def home():
    body = """
    <h1 id="home">Welcome to {project_name}!</h1>
    <p>Your new mobile-first <strong>Oxi</strong> application is up and running.</p>
    <p>Edit <code>app.py</code>, <code>templates/index.html</code>, and <code>static/css/styles.css</code> to start building.</p>
    """
    return await app.render("index.html", title="Home", contents=body)


@app.get("/contents")
async def contents():
    body = """
    <h1 id="contents">Contents</h1>
    <p>Add your application sections, models, forms, and API endpoints here.</p>
    """
    return await app.render("index.html", title="Contents", contents=body)


@app.get("/about")
async def about():
    body = f"""
    <h1 id="about">About {project_name}</h1>
    <p>Built with <strong>Oxi v.{{app.version}}</strong> &mdash; Batteries Included, Zero Lock-In.</p>
    """
    return await app.render("index.html", title="About", contents=body)


{next_setup}'''


def write_file(path: Path, content: str, executable: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    if executable:
        path.chmod(0o755)
    print(f"  📄 Created {path}")


def scaffold_project(target_dir: Path, *, include_demo: bool = False, app_name: str | None = None) -> Path:
    """Create the Oxi project directory structure inside ``target_dir``."""
    target_dir = Path(target_dir).resolve()
    project_name = app_name or target_dir.name or "My Oxi App"

    # Required directories
    (target_dir / "static" / "js").mkdir(parents=True, exist_ok=True)
    (target_dir / "static" / "img").mkdir(parents=True, exist_ok=True)
    (target_dir / "static" / "css").mkdir(parents=True, exist_ok=True)
    (target_dir / "templates").mkdir(parents=True, exist_ok=True)

    # Static assets (mobile-first CSS, JS + PWA manifest & service worker)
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

    # Template
    write_file(
        target_dir / "templates" / "index.html",
        build_index_template(include_demo=include_demo, project_name=project_name),
    )

    # Optional demo.py + demo static assets copied when --demo is opted
    if include_demo:
        demo_src = OXI_PKG_DIR / "apps" / "demo.py"
        demo_dst = target_dir / "demo.py"
        shutil.copy2(demo_src, demo_dst)
        print(f"  📋 Copied {demo_dst}")

        demo_static_src = OXI_PKG_DIR / "apps" / "static"
        demo_static_files = [
            "css/index.css",
            "js/chat.js",
            "chatroom.html",
            "echoroom.html",
            "login.html",
            "test_visitors.html",
            "favicon.ico",
            "oxi_info.php",
            "cgiform.php",
        ]
        for rel in demo_static_files:
            src_file = demo_static_src / rel
            if src_file.is_file():
                dst_file = target_dir / "static" / rel
                dst_file.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src_file, dst_file)
                print(f"  📦 Copied {dst_file}")

        cgi_src = demo_static_src / "cgi-bin"
        if cgi_src.is_dir():
            shutil.copytree(cgi_src, target_dir / "static" / "cgi-bin", dirs_exist_ok=True)
            print(f"  📦 Copied {target_dir / 'static' / 'cgi-bin'}")

    # Main app.py
    write_file(
        target_dir / "app.py",
        build_app_py(project_name, include_demo=include_demo),
    )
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
        help="Copy Oxi's demo.py alongside app.py, mount it at /demo, and add a Demo menu item.",
    )

    args = parser.parse_args()
    target_dir = Path(args.name).resolve()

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
