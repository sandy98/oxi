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
    --oxi-danger: #c62828;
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

/* Far-right navbar auth widget (inline login form or user + logout) */
.oxi-nav-auth {
    display: flex;
    flex-direction: column;
    align-items: stretch;
    gap: 0.35rem;
    padding: 0.4rem 0.5rem;
    width: 100%;
    background: var(--oxi-primary);
    color: #ffffff;
}

.oxi-nav-login {
    display: flex;
    flex-direction: column;
    align-items: stretch;
    gap: 0.35rem;
    margin: 0;
}

.oxi-nav-login input[type="text"],
.oxi-nav-login input[type="password"] {
    width: 100%;
    min-height: 26px;
    height: 26px;
    padding: 0.1rem 0.45rem;
    border: 1px solid rgba(255, 255, 255, 0.35);
    border-radius: 4px;
    font-size: 0.8rem;
    background: #ffffff;
    color: var(--oxi-text);
}

.oxi-nav-pw {
    position: relative;
    display: flex;
    align-items: center;
}

.oxi-nav-pw input {
    padding-right: 1.7rem !important;
}

.oxi-nav-eye {
    position: absolute;
    right: 2px;
    top: 50%;
    transform: translateY(-50%);
    width: 20px;
    height: 20px;
    min-height: 20px;
    padding: 0;
    border: none;
    background: transparent;
    color: var(--oxi-muted);
    cursor: pointer;
    display: inline-flex;
    align-items: center;
    justify-content: center;
}

.oxi-nav-btn {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    min-height: 24px;
    height: 24px;
    padding: 0 0.65rem;
    border-radius: 4px;
    border: 1px solid rgba(255, 255, 255, 0.45);
    background: rgba(0, 0, 0, 0.22);
    color: #ffffff;
    font-size: 0.78rem;
    font-weight: 600;
    cursor: pointer;
    text-decoration: none;
    white-space: nowrap;
}

.oxi-nav-btn:hover {
    background: rgba(0, 0, 0, 0.38);
    color: #ffffff;
    text-decoration: none;
}

.oxi-nav-user {
    font-size: 0.82rem;
    font-weight: 600;
    color: #ffffff;
    white-space: nowrap;
}

main.oxi-main {
    flex: 1 1 auto;
    min-height: 0;
    padding-top: 2.75rem;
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

.oxi-field {
    margin-bottom: 0.85rem;
}

.oxi-field label {
    display: block;
    font-weight: 600;
    margin-bottom: 0.25rem;
    color: var(--oxi-text);
}

input[type="text"],
input[type="email"],
input[type="password"],
select {
    width: 100%;
    min-height: 42px;
    padding: 0.5rem 0.7rem;
    border: 1px solid #cbd2d9;
    border-radius: 6px;
    font-size: 0.96rem;
    font-family: inherit;
    background: #ffffff;
    color: var(--oxi-text);
}

input:focus,
select:focus {
    outline: 2px solid rgba(0, 128, 128, 0.28);
    border-color: var(--oxi-primary);
}

.btn {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 0.35rem;
    min-height: 42px;
    padding: 0.55rem 1.05rem;
    border-radius: 8px;
    border: none;
    background: var(--oxi-primary);
    color: #fff;
    font-size: 0.94rem;
    font-weight: 600;
    font-family: inherit;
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

.btn-danger {
    background: var(--oxi-danger);
}

.btn-danger:hover {
    background: #a31f1f;
}

.btn-sm {
    min-height: 34px;
    padding: 0.3rem 0.7rem;
    font-size: 0.85rem;
}

.actions {
    display: flex;
    flex-wrap: wrap;
    gap: 0.5rem;
    align-items: center;
}

.table-wrap {
    width: 100%;
    overflow-x: auto;
}

table.oxi-table {
    width: 100%;
    border-collapse: collapse;
    font-size: 0.93rem;
}

table.oxi-table th,
table.oxi-table td {
    text-align: left;
    padding: 0.65rem 0.75rem;
    border-bottom: 1px solid var(--oxi-border);
}

table.oxi-table th {
    background: #f8fafc;
    color: var(--oxi-muted);
    font-size: 0.8rem;
    text-transform: uppercase;
    letter-spacing: 0.04em;
}

.flash {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 0.75rem;
    padding: 0.65rem 0.9rem;
    margin-bottom: 0.85rem;
    border-radius: 6px;
    font-weight: 600;
    border-left: 4px solid var(--oxi-primary);
    background: #e0f2f1;
    color: var(--oxi-primary-dark);
}

.flash-close {
    flex: 0 0 auto;
    width: 26px;
    height: 26px;
    min-height: 26px;
    padding: 0;
    border: none;
    border-radius: 50%;
    background: rgba(0, 0, 0, 0.08);
    color: inherit;
    font-size: 1.05rem;
    line-height: 1;
    cursor: pointer;
    display: inline-flex;
    align-items: center;
    justify-content: center;
}

.flash-close:hover {
    background: rgba(0, 0, 0, 0.18);
}

.flash-success { background: #e8f5e9; color: #2e7d32; border-left-color: #2e7d32; }
.flash-info    { background: #e3f2fd; color: #1565c0; border-left-color: #1565c0; }
.flash-warning { background: #fff8e1; color: #e65100; border-left-color: #e65100; }
.flash-error   { background: #ffebee; color: #c62828; border-left-color: #c62828; }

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

/* Tablet & landscape navbar enhancements */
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

@media (min-width: 960px) {
    .oxi-nav-auth {
        position: fixed;
        top: 0;
        right: 0.6rem;
        width: auto;
        height: 26px;
        flex-direction: row;
        align-items: center;
        gap: 0.45rem;
        padding: 0;
        background: transparent;
        z-index: 10001;
    }

    .oxi-nav-login {
        flex-direction: row;
        align-items: center;
        gap: 0.35rem;
    }

    .oxi-nav-login input[type="text"],
    .oxi-nav-login input[type="password"] {
        width: 132px;
        min-height: 20px;
        height: 20px;
        font-size: 0.76rem;
    }

    .oxi-nav-btn {
        min-height: 20px;
        height: 20px;
        padding: 0 0.55rem;
        font-size: 0.75rem;
    }

    .grid {
        grid-template-columns: repeat(3, minmax(0, 1fr));
    }
}
"""

INDEX_JS = """console.log('Loaded');

window.togglePasswordField = function (inputId, btn) {
    const inp = document.getElementById(inputId);
    if (!inp) return;
    const show = inp.type === 'password';
    inp.type = show ? 'text' : 'password';
    if (btn) {
        btn.setAttribute('aria-label', show ? 'Hide password' : 'Show password');
    }
};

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
    """Return a lightweight network-first PWA Service Worker with offline fallback."""
    slug = re.sub(r"[^a-z0-9]+", "-", project_name.lower()).strip("-") or "oxi-app"
    return f"""// Lightweight PWA Service Worker for {project_name}
const CACHE_NAME = '{slug}-v1';
const OFFLINE_URL = '/offline.html';
const SHELL_ASSETS = [
  '/',
  OFFLINE_URL,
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
  const req = event.request;
  if (req.method !== 'GET') return;
  event.respondWith(
    fetch(req)
      .then((response) => {{
        if (response && response.status === 200 && response.type === 'basic') {{
          const copy = response.clone();
          caches.open(CACHE_NAME).then((cache) => cache.put(req, copy));
        }}
        return response;
      }})
      .catch(() =>
        caches.match(req).then((cached) => {{
          if (cached) return cached;
          if (req.mode === 'navigate' || (req.headers.get('accept') || '').includes('text/html')) {{
            return caches.match(OFFLINE_URL);
          }}
          return cached;
        }})
      )
  );
}});
"""


def build_offline_html(project_name: str) -> str:
    """Return a self-contained mobile-first ``static/offline.html`` PWA fallback page."""
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0, viewport-fit=cover">
    <meta name="theme-color" content="#008080">
    <title>Offline — {project_name}</title>
    <link rel="icon" type="image/svg+xml" href="/img/app-icon.svg">
    <style>
        :root {{
            --oxi-primary: #008080;
            --oxi-primary-dark: #006666;
            --oxi-accent: #4682b4;
            --oxi-bg: #f4f6f8;
            --oxi-card: #ffffff;
            --oxi-text: #1f2933;
            --oxi-muted: #52606d;
            --oxi-border: #d9e2ec;
        }}
        *, *::before, *::after {{ box-sizing: border-box; }}
        html, body {{
            margin: 0;
            padding: 0;
            min-height: 100vh;
            min-height: 100dvh;
            background: var(--oxi-bg);
            color: var(--oxi-text);
            font-family: system-ui, -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
            display: flex;
            align-items: center;
            justify-content: center;
        }}
        .offline-card {{
            width: min(92vw, 440px);
            background: var(--oxi-card);
            border: 1px solid var(--oxi-border);
            border-radius: 12px;
            box-shadow: 0 4px 18px rgba(15, 23, 42, 0.08);
            padding: 2rem 1.5rem;
            text-align: center;
        }}
        .offline-logo {{
            width: 72px;
            height: 72px;
            border-radius: 16px;
            object-fit: cover;
            margin-bottom: 1rem;
            box-shadow: 0 2px 8px rgba(15, 23, 42, 0.1);
        }}
        .offline-badge {{
            display: inline-block;
            padding: 0.2rem 0.7rem;
            border-radius: 999px;
            background: #e0f2f1;
            color: var(--oxi-primary-dark);
            font-size: 0.8rem;
            font-weight: 700;
            letter-spacing: 0.03em;
            text-transform: uppercase;
            margin-bottom: 0.65rem;
        }}
        h1 {{
            margin: 0 0 0.5rem;
            font-size: 1.5rem;
            color: var(--oxi-accent);
        }}
        p {{
            margin: 0 0 1.4rem;
            color: var(--oxi-muted);
            line-height: 1.55;
            font-size: 0.96rem;
        }}
        .offline-actions {{
            display: flex;
            flex-wrap: wrap;
            gap: 0.65rem;
            justify-content: center;
        }}
        .btn {{
            display: inline-flex;
            align-items: center;
            justify-content: center;
            min-height: 42px;
            padding: 0.55rem 1.2rem;
            border-radius: 8px;
            border: none;
            font-size: 0.95rem;
            font-weight: 600;
            cursor: pointer;
            text-decoration: none;
            background: var(--oxi-primary);
            color: #ffffff;
        }}
        .btn:hover {{ background: var(--oxi-primary-dark); }}
        .btn-secondary {{
            background: #ffffff;
            color: var(--oxi-accent);
            border: 1px solid var(--oxi-border);
        }}
        .btn-secondary:hover {{ background: #f0f4f8; }}
    </style>
</head>
<body>
    <main class="offline-card">
        <img class="offline-logo" src="/img/app-icon.svg" alt="{project_name} Logo" onerror="this.style.display='none'">
        <div class="offline-badge">Offline</div>
        <h1>No internet connection</h1>
        <p>
            This page is not available offline yet. Check your network connection and try again — {project_name} will reload automatically once you're back online.
        </p>
        <div class="offline-actions">
            <button type="button" class="btn" onclick="window.location.reload()">Try Again</button>
            <a class="btn btn-secondary" href="/">Back to Home</a>
        </div>
    </main>
    <script>
        window.addEventListener("online", () => window.location.reload());
    </script>
</body>
</html>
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
            {{% if current_user %}}
            <menu-list menu-title="Users">
                <menu-item href="/users" use-default-handler>
                    {{% if is_admin %}}View/Edit{{% else %}}View{{% endif %}}
                </menu-item>
            </menu-list>
            {{% endif %}}
            <menu-item href="/about" use-default-handler>
                About
            </menu-item>
            <div class="oxi-nav-auth">
                {{% if current_user %}}
                    <span class="oxi-nav-user">{{{{ current_user.fullname }}}}</span>
                    <a class="oxi-nav-btn" href="/logout">Logout</a>
                {{% else %}}
                    <form method="POST" action="/login" class="oxi-nav-login">
                        <input type="hidden" name="csrf_token" value="{{{{ csrf_token }}}}">
                        <input type="text" name="identifier" placeholder="Email or user" aria-label="Email or user" required>
                        <div class="oxi-nav-pw">
                            <input id="nav-password" type="password" name="password" placeholder="Password" aria-label="Password" required>
                            <button type="button" class="oxi-nav-eye" aria-label="Show password" title="Show/hide password" onclick="togglePasswordField('nav-password', this)">
                                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"/><circle cx="12" cy="12" r="3"/></svg>
                            </button>
                        </div>
                        <button type="submit" class="oxi-nav-btn">Sign In</button>
                    </form>
                {{% endif %}}
            </div>
        </flex-menu>
    </nav>

    <main class="oxi-main">
        {{{{ flashes_html|safe }}}}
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

    {{% if current_user %}}
    <section class="grid">
        <article class="card">
            <h2>Signed In</h2>
            <p>Welcome back, <strong>{{{{ current_user.fullname }}}}</strong> (role: <code>{{{{ current_user.role }}}}</code>).</p>
            <div class="actions">
                <a class="btn" href="/users">{{% if is_admin %}}Manage Users{{% else %}}View Users{{% endif %}}</a>
                <a class="btn btn-danger" href="/logout">Logout</a>
            </div>
        </article>
        <article class="card">
            <h2>Template Inheritance</h2>
            <p>Edit <code>templates/layout.html</code> for the shared navbar &amp; footer, and extend it in every page via <code>&#123;#extends "layout.html" #&#125;</code>.</p>
            <a class="btn btn-accent" href="/contents">Explore Contents</a>
        </article>
        <article class="card">
            <h2>PWA Ready</h2>
            <p>Customize <code>static/css/styles.css</code>, <code>static/manifest.json</code>, and <code>static/img/app-icon.svg</code> to match your brand.</p>
        </article>
    </section>
    {{% else %}}
    <section class="grid">
        <article class="card">
            <h2>Sign In</h2>
            <p style="color: var(--oxi-muted); font-size: 0.92rem;">
                Starter accounts (<code>scrypt</code> hashed in <code>data/app.sqlite</code>):<br>
                &bull; <code>user</code> / <code>user</code> (<code>user@oximail.com</code>, role: <code>user</code>)<br>
                &bull; <code>admin</code> / <code>admin</code> (<code>admin@oximail.com</code>, role: <code>admin</code>)
            </p>
            <form method="POST" action="/login">
                <input type="hidden" name="csrf_token" value="{{{{ csrf_token }}}}">
                <div class="oxi-field">
                    <label for="login-id">Email or Nickname</label>
                    <input id="login-id" type="text" name="identifier" placeholder="admin@oximail.com or admin" required>
                </div>
                <div class="oxi-field">
                    <label for="login-pw">Password</label>
                    <input id="login-pw" type="password" name="password" placeholder="Password" required>
                </div>
                <button type="submit" class="btn">Sign In</button>
            </form>
        </article>
        <article class="card">
            <h2>Template Inheritance</h2>
            <p>Edit <code>templates/layout.html</code> for the shared navbar &amp; footer, and extend it in every page via <code>&#123;#extends "layout.html" #&#125;</code>.</p>
            <a class="btn btn-accent" href="/contents">Explore Contents</a>
        </article>
        <article class="card">
            <h2>PWA Ready</h2>
            <p>Customize <code>static/css/styles.css</code>, <code>static/manifest.json</code>, and <code>static/img/app-icon.svg</code> to match your brand.</p>
            <a class="btn btn-accent" href="/about">About This App</a>
        </article>
    </section>
    {{% endif %}}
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


def build_users_template(project_name: str = "Oxi App") -> str:
    """Return ``templates/users.html`` (View for users, View/Edit for admins)."""
    return f"""{{#extends "layout.html" #}}

{{#block title #}}Users &mdash; {project_name}{{#endblock #}}

{{#block contents #}}
<div class="oxi-container">
    <section class="card">
        <h1>{{% if is_admin %}}Users (View / Edit){{% else %}}Users (View){{% endif %}}</h1>
        <p style="color: var(--oxi-muted);">
            Stored in SQLite (<code>data/app.sqlite</code>) via <code>User(OxiModel)</code>.
        </p>
        <div class="table-wrap">
            <table class="oxi-table">
                <thead>
                    <tr>
                        <th>ID</th>
                        <th>Full Name</th>
                        <th>Nickname</th>
                        <th>Email</th>
                        <th>Role</th>
                        {{% if is_admin %}}<th>Actions</th>{{% endif %}}
                    </tr>
                </thead>
                <tbody>
                    {{{{ users_rows_html|safe }}}}
                </tbody>
            </table>
        </div>
    </section>

    {{% if is_admin %}}
    <section class="card">
        <h2>Add User</h2>
        <form method="POST" action="/users/create">
            <input type="hidden" name="csrf_token" value="{{{{ csrf_token }}}}">
            <div class="grid">
                <div class="oxi-field">
                    <label for="u-fullname">Full Name</label>
                    <input id="u-fullname" type="text" name="fullname" required maxlength="120">
                </div>
                <div class="oxi-field">
                    <label for="u-nickname">Nickname</label>
                    <input id="u-nickname" type="text" name="nickname" required maxlength="60">
                </div>
                <div class="oxi-field">
                    <label for="u-email">Email</label>
                    <input id="u-email" type="email" name="email" required maxlength="120">
                </div>
                <div class="oxi-field">
                    <label for="u-role">Role</label>
                    <select id="u-role" name="role">
                        <option value="user">user</option>
                        <option value="admin">admin</option>
                    </select>
                </div>
                <div class="oxi-field">
                    <label for="u-password">Password</label>
                    <input id="u-password" type="password" name="password" required>
                </div>
            </div>
            <button type="submit" class="btn">Create User</button>
        </form>
    </section>
    {{% endif %}}
</div>
{{#endblock #}}
"""


def build_user_edit_template(project_name: str = "Oxi App") -> str:
    """Return ``templates/user_edit.html`` for admin editing of a user record."""
    return f"""{{#extends "layout.html" #}}

{{#block title #}}Edit User &mdash; {project_name}{{#endblock #}}

{{#block contents #}}
<div class="oxi-container">
    <section class="card">
        <h1>Edit User #{{{{ target_id }}}}</h1>
        <form method="POST" action="/users/{{{{ target_id }}}}/edit">
            <input type="hidden" name="csrf_token" value="{{{{ csrf_token }}}}">
            <div class="oxi-field">
                <label for="e-fullname">Full Name</label>
                <input id="e-fullname" type="text" name="fullname" value="{{{{ target_fullname }}}}" required maxlength="120">
            </div>
            <div class="oxi-field">
                <label for="e-nickname">Nickname</label>
                <input id="e-nickname" type="text" name="nickname" value="{{{{ target_nickname }}}}" required maxlength="60">
            </div>
            <div class="oxi-field">
                <label for="e-email">Email</label>
                <input id="e-email" type="email" name="email" value="{{{{ target_email }}}}" required maxlength="120">
            </div>
            <div class="oxi-field">
                <label for="e-role">Role</label>
                <select id="e-role" name="role">
                    <option value="user" {{{{ sel_user }}}}>user</option>
                    <option value="admin" {{{{ sel_admin }}}}>admin</option>
                </select>
            </div>
            <div class="oxi-field">
                <label for="e-password">New Password (leave blank to keep current)</label>
                <input id="e-password" type="password" name="password" placeholder="Optional">
            </div>
            <div class="actions">
                <button type="submit" class="btn">Save Changes</button>
                <a class="btn btn-accent" href="/users">Cancel</a>
            </div>
        </form>
    </section>
</div>
{{#endblock #}}
"""


def build_app_py(project_name: str) -> str:
    return f'''# -*- coding: utf-8 -*-
"""Main OxiApp entry point for {project_name}."""

import html
from pathlib import Path

from oxi.auth_backends import hash_password, verify_password
from oxi.model import Field, OxiDB, OxiModel
from oxi.oxiapp import OxiApp
from oxi.static import static_app

BASE_DIR = Path(__file__).resolve().parent
app = OxiApp("{project_name}", template_dir=str(BASE_DIR / "templates"))

# ---------------------------------------------------------------------------
# Database & Users Model (SQLite WAL in data/app.sqlite)
# ---------------------------------------------------------------------------

db = OxiDB(str(BASE_DIR / "data" / "app.sqlite")).bind(app)


class User(OxiModel):
    __db__ = db
    __table__ = "users"

    id: int = Field(primary_key=True, auto_increment=True, label="ID")
    fullname: str = Field(required=True, max_length=120, label="Full Name")
    nickname: str = Field(required=True, unique=True, max_length=60, label="Nickname")
    email: str = Field(field_type="email", required=True, unique=True, max_length=120, label="Email")
    role: str = Field(default="user", choices=["user", "admin"], label="Role")
    password_hash: str = Field(required=True, show_in_list=False, editable=False)


_db_ready = False


async def _ensure_db() -> None:
    global _db_ready
    if _db_ready:
        return
    await User.create_table()
    if await User.count() == 0:
        await User.create(
            fullname="Lonely User",
            nickname="user",
            email="user@oximail.com",
            role="user",
            password_hash=hash_password("user"),
        )
        await User.create(
            fullname="Master Admin",
            nickname="admin",
            email="admin@oximail.com",
            role="admin",
            password_hash=hash_password("admin"),
        )
    _db_ready = True


@app.on_startup
async def _startup() -> None:
    await _ensure_db()


# ---------------------------------------------------------------------------
# Template & Flash Helpers
# ---------------------------------------------------------------------------


async def _render_flashes() -> str:
    flashes = await app.get_flashes()
    if not flashes:
        return ""
    items = []
    for f in flashes:
        lvl = html.escape(str(f.level))
        msg = html.escape(str(f.msg))
        items.append(
            f'<div class="flash flash-{{lvl}}" role="status">'
            f'<span>{{msg}}</span>'
            f'<button type="button" class="flash-close" aria-label="Dismiss" onclick="this.parentElement.remove()">&times;</button>'
            f'</div>'
        )
    return '<div class="oxi-container" style="flex:0 0 auto;padding-bottom:0;">' + "".join(items) + "</div>"


async def _render_page(template_name: str, **context):
    await _ensure_db()
    user = await app.current_user()
    is_admin = bool(user and user.get("role") == "admin")
    context.setdefault("version", app.version)
    context.setdefault("current_user", user)
    context.setdefault("is_admin", is_admin)
    context.setdefault("csrf_token", html.escape(str(app.session.get("csrf_token", ""))))
    context.setdefault("flashes_html", await _render_flashes())
    return await app.render(template_name, **context)


# ---------------------------------------------------------------------------
# Public Pages & Authentication
# ---------------------------------------------------------------------------


@app.get("/")
async def home():
    return await _render_page("index.html")


@app.get("/contents")
async def contents():
    return await _render_page("contents.html")


@app.get("/about")
async def about():
    return await _render_page("about.html")


@app.post("/login")
@app.csrf_protect(redirect_to="/", failure_msg="Invalid or missing CSRF token.")
async def login():
    await _ensure_db()
    identifier = str(app.form.get("identifier", "") or "").strip()
    password = str(app.form.get("password", "") or "")
    matches = await User.filter(email=identifier)
    if not matches:
        matches = await User.filter(nickname=identifier)
    record = matches[0] if matches else None

    if record and verify_password(password, record.password_hash):
        await app.login({{
            "id": record.id,
            "fullname": record.fullname,
            "nickname": record.nickname,
            "email": record.email,
            "role": record.role,
        }})
        await app.flash(f"Welcome, {{record.fullname}}!", "success")
        await app.redirect("/")
        return b""

    await app.flash("Invalid email/nickname or password.", "error")
    await app.redirect("/")
    return b""


@app.get("/logout")
async def logout():
    await app.logout()
    await app.flash("You have been signed out.", "info")
    await app.redirect("/")
    return b""


# ---------------------------------------------------------------------------
# Users View (logged-in) & Edit/Create/Delete (admin only)
# ---------------------------------------------------------------------------


@app.get("/users")
@app.login_required(redirect_to="/", failure_msg="Please sign in to view users.")
async def users_list():
    await _ensure_db()
    user = (await app.current_user()) or {{}}
    is_admin = user.get("role") == "admin"
    csrf = html.escape(str(app.session.get("csrf_token", "")))
    all_users = await User.all(order_by="id")

    rows = []
    for u in all_users:
        actions_cell = ""
        if is_admin:
            del_btn = ""
            if u.id != user.get("id"):
                del_btn = (
                    f'<form method="POST" action="/users/{{u.id}}/delete" style="display:inline;margin:0;">'
                    f'<input type="hidden" name="csrf_token" value="{{csrf}}">'
                    f'<button type="submit" class="btn btn-danger btn-sm">Delete</button>'
                    f"</form>"
                )
            actions_cell = (
                f'<td><div class="actions">'
                f'<a class="btn btn-accent btn-sm" href="/users/{{u.id}}/edit">Edit</a>'
                f"{{del_btn}}"
                f"</div></td>"
            )
        rows.append(
            f"<tr>"
            f"<td>{{u.id}}</td>"
            f"<td>{{html.escape(u.fullname)}}</td>"
            f"<td><code>{{html.escape(u.nickname)}}</code></td>"
            f"<td>{{html.escape(u.email)}}</td>"
            f'<td><span class="oxi-badge">{{html.escape(u.role)}}</span></td>'
            f"{{actions_cell}}"
            f"</tr>"
        )
    return await _render_page("users.html", users_rows_html="".join(rows))


@app.post("/users/create")
@app.roles_required("admin", redirect_to="/users", failure_msg="Sign in required.", forbidden_msg="Admins only.")
@app.csrf_protect(redirect_to="/users", failure_msg="Invalid or missing CSRF token.")
async def users_create():
    await _ensure_db()
    fullname = str(app.form.get("fullname", "") or "").strip()
    nickname = str(app.form.get("nickname", "") or "").strip()
    email = str(app.form.get("email", "") or "").strip()
    role = str(app.form.get("role", "user") or "user").strip()
    password = str(app.form.get("password", "") or "")
    if role not in ("user", "admin"):
        role = "user"
    if not (fullname and nickname and email and password):
        await app.flash("All fields are required.", "error")
        await app.redirect("/users")
        return b""
    try:
        await User.create(
            fullname=fullname,
            nickname=nickname,
            email=email,
            role=role,
            password_hash=hash_password(password),
        )
        await app.flash(f"User '{{nickname}}' created.", "success")
    except Exception as exc:
        await app.flash(f"Could not create user: {{exc}}", "error")
    await app.redirect("/users")
    return b""


@app.get("/users/<user_id:int>/edit")
@app.roles_required("admin", redirect_to="/users", failure_msg="Sign in required.", forbidden_msg="Admins only.")
async def users_edit_form(user_id: int):
    await _ensure_db()
    target = await User.get(user_id)
    if target is None:
        await app.flash("User not found.", "error")
        await app.redirect("/users")
        return b""
    return await _render_page(
        "user_edit.html",
        target_id=target.id,
        target_fullname=html.escape(target.fullname),
        target_nickname=html.escape(target.nickname),
        target_email=html.escape(target.email),
        sel_user="selected" if target.role == "user" else "",
        sel_admin="selected" if target.role == "admin" else "",
    )


@app.post("/users/<user_id:int>/edit")
@app.roles_required("admin", redirect_to="/users", failure_msg="Sign in required.", forbidden_msg="Admins only.")
@app.csrf_protect(redirect_to="/users", failure_msg="Invalid or missing CSRF token.")
async def users_edit_save(user_id: int):
    await _ensure_db()
    target = await User.get(user_id)
    if target is None:
        await app.flash("User not found.", "error")
        await app.redirect("/users")
        return b""
    updates = {{
        "fullname": str(app.form.get("fullname", target.fullname) or "").strip() or target.fullname,
        "nickname": str(app.form.get("nickname", target.nickname) or "").strip() or target.nickname,
        "email": str(app.form.get("email", target.email) or "").strip() or target.email,
        "role": str(app.form.get("role", target.role) or target.role).strip(),
    }}
    if updates["role"] not in ("user", "admin"):
        updates["role"] = target.role
    new_pw = str(app.form.get("password", "") or "")
    if new_pw:
        updates["password_hash"] = hash_password(new_pw)
    try:
        await target.update(**updates)
        await app.flash(f"Updated user '{{updates['nickname']}}'.", "success")
    except Exception as exc:
        await app.flash(f"Could not update user: {{exc}}", "error")
    await app.redirect("/users")
    return b""


@app.post("/users/<user_id:int>/delete")
@app.roles_required("admin", redirect_to="/users", failure_msg="Sign in required.", forbidden_msg="Admins only.")
@app.csrf_protect(redirect_to="/users", failure_msg="Invalid or missing CSRF token.")
async def users_delete(user_id: int):
    await _ensure_db()
    me = (await app.current_user()) or {{}}
    if me.get("id") == user_id:
        await app.flash("You cannot delete your own active account.", "warning")
        await app.redirect("/users")
        return b""
    target = await User.get(user_id)
    if target is not None:
        await target.delete()
        await app.flash(f"Deleted user '{{target.nickname}}'.", "warning")
    await app.redirect("/users")
    return b""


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

    # Static assets (mobile-first sticky shell CSS, JS + PWA manifest, service worker & offline fallback)
    write_file(target_dir / "static" / "js" / "index.js", INDEX_JS)
    write_file(target_dir / "static" / "css" / "styles.css", MOBILE_FIRST_CSS)
    write_file(target_dir / "static" / "manifest.json", build_manifest_json(project_name))
    write_file(target_dir / "static" / "sw.js", build_service_worker_js(project_name))
    write_file(target_dir / "static" / "offline.html", build_offline_html(project_name))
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
    write_file(target_dir / "templates" / "users.html", build_users_template(project_name))
    write_file(target_dir / "templates" / "user_edit.html", build_user_edit_template(project_name))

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
