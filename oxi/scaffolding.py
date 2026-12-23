# -*- coding: utf-8 -*-
"""Project scaffolding CLI for Oxi applications (part of Oxi Studio)."""

import argparse
import shutil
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
    min-height: 100vh;
    display: flex;
    flex-direction: column;
    background-color: var(--oxi-bg);
    color: var(--oxi-text);
    font-family: system-ui, -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
    line-height: 1.55;
}

nav {
    width: 100%;
}

flex-menu:not(:defined) {
    opacity: 0;
    visibility: hidden;
    transition: opacity 0.25s ease;
}

main {
    width: 100%;
    max-width: 920px;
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

h1, h2, h3 {
    color: var(--oxi-accent);
    margin-top: 0;
    line-height: 1.25;
}

h1 {
    font-size: clamp(1.5rem, 4.5vw, 2.2rem);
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

/* Tablet and desktop enhancements */
@media (min-width: 640px) {
    main {
        padding: 1.75rem 1.5rem;
    }

    .card {
        padding: 1.6rem 2rem;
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
"""


def build_index_template(include_demo: bool = False) -> str:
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
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{{{{ title }}}} &mdash; Oxi App</title>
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

    # Static assets
    write_file(target_dir / "static" / "js" / "index.js", INDEX_JS)
    write_file(target_dir / "static" / "css" / "styles.css", MOBILE_FIRST_CSS)

    # Copy bundled Oxi Web Components (e.g. <oxi-password>) into static/js/
    oxi_pw_src = OXI_PKG_DIR / "apps" / "static" / "js" / "oxi-password.js"
    if oxi_pw_src.is_file():
        shutil.copy2(oxi_pw_src, target_dir / "static" / "js" / oxi_pw_src.name)
        print(f"  🧩 Copied {target_dir / 'static' / 'js' / oxi_pw_src.name}")

    # Copy circular transparent Oxi logo into static/img/ if available
    logo_src = OXI_PKG_DIR / "apps" / "static" / "img" / "oxi_logo.png"
    if logo_src.is_file():
        shutil.copy2(logo_src, target_dir / "static" / "img" / logo_src.name)
        print(f"  🖼️  Copied {target_dir / 'static' / 'img' / logo_src.name}")

    # Template
    write_file(
        target_dir / "templates" / "index.html",
        build_index_template(include_demo=include_demo),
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
    parser = argparse.ArgumentParser(
        prog="scaffolding",
        description="Generate a new mobile-first Oxi project structure (Oxi Studio).",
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
