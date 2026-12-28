# Oxi Studio & Developer Toolbelt

**Oxi Studio** is Oxi's zero-dependency developer toolbelt — uniting project scaffolding, declarative async data models, an auto-generated Admin UI, a browser-based drag-and-drop form designer (**VisualOxi**), and the demo/server utilities under one roof.

---

## 1. Unified CLI Launcher (`oxi-studio`)

Installed automatically with `pip install oxi` (aliased as both `oxi-studio` and `oxistudio`):

```bash
# Open the interactive numbered menu
oxi-studio

# Or run any subcommand directly:
oxi-studio demo                        # Launch the Oxi Demo App (rundemo)
oxi-studio scaffold myapp --demo       # Scaffold a new mobile-first project
oxi-studio visual --port 8090          # Open VisualOxi Form Designer in browser
oxi-studio serve app:app               # Start OxiServer (oxiserver)
oxi-studio build                       # Compile the native C++ OxiServer binary
oxi-studio models oxi.apps.demo        # Inspect OxiModel schemas in a module
oxi-studio models oxi.apps.demo --json # Emit JSON schema array
```

### All Installed Console Scripts

| Command | Module | Purpose |
| :--- | :--- | :--- |
| `oxi-studio` / `oxistudio` | `oxi.studio:main` | Unified interactive menu & subcommand launcher |
| `rundemo` | `oxi.rundemo:main` | Launch the full-stack Oxi Demo App |
| `makeapp` / `scaffolding` | `oxi.scaffolding:main` | Create a mobile-first, installable PWA OxiApp project skeleton |
| `visualoxi` | `oxi.visualform:main` | Launch VisualOxi drag-and-drop form designer |
| `oxiserver` | `oxi.__main__:main` | Run OxiServer (C++, Julia, or Python engine) |
| `oxibuild` | `oxi.build_binary:main` | Build/clean the native C++ binary (`--cpp`) and/or Julia AOT sysimage (`--julia`/`--jl`/`--all`) |
| `mp4parser` | `oxi.tina.mp4parser:main` | Inspect MP4 atoms / streaming metadata |

---

## 2. New App Generator (`makeapp` / `oxi-studio new`)

Generate a ready-to-run, **mobile-first, installable PWA** `OxiApp` project using `TemplateLight` `{#extends "layout.html" #}` inheritance, an always-visible `<flex-menu>` navbar & footer, `static/css/styles.css`, `manifest.json`, `sw.js`, and stock app icons:

```bash
makeapp myapp                   # aliases: oxi-studio new myapp, scaffolding myapp
# Or copy a complete standalone Oxi Demo App (app.py, static/, templates/, locales/) to tweak freely:
makeapp myapp --demo
```

Generated layout (default):

```text
myapp/
├── app.py                      # OxiApp routes, User(OxiModel) in data/app.sqlite, auth & Users CRUD
├── templates/
│   ├── layout.html             # Base mobile-first sticky shell (<flex-menu>, inline login / logout, conditional Users menu)
│   ├── index.html              # Home page ({#extends "layout.html" #})
│   ├── contents.html           # Contents page ({#extends "layout.html" #})
│   ├── about.html              # About page ({#extends "layout.html" #})
│   ├── users.html              # Users View (logged-in) / View+Edit+Create+Delete (admin)
│   └── user_edit.html          # Admin user edit form
└── static/
    ├── manifest.json           # Web App Manifest (display: standalone)
    ├── sw.js                   # Network-first Service Worker for PWA installability
    ├── favicon.ico
    ├── css/styles.css          # Mobile-first sticky-shell stylesheet (100dvh, safe-area insets, .grid, .btn)
    ├── js/index.js             # Password visibility helper & Service Worker registration
    ├── js/oxi-password.js      # Bundled <oxi-password> Web Component
    └── img/
        ├── app-icon.svg        # Customizable circular SVG stock icon (project initials)
        ├── app-icon-192.png    # 192x192 PNG icon for PWA install prompt
        ├── app-icon-512.png    # 512x512 PNG icon for PWA install prompt & splash screen
        └── oxi_logo.png
```

The default project seeds two `scrypt`-hashed accounts in `data/app.sqlite` (`users` table): `user` / `user` (`user@oximail.com`, role `user`) and `admin` / `admin` (`admin@oximail.com`, role `admin`). When signed in, a conditional **Users** `<menu-list>` appears in the navbar showing **View/Edit** for admins and **View** for regular users.

When `--demo` is passed, `makeapp` copies Oxi's complete Demo App directly into `myapp/` (`app.py`, `templates/`, `static/`, and `locales/`) so you can run `oxiserver app:app --dev` and customize everything freely.

---

## 3. Declarative Async Models (`oxi.model`)

`OxiModel` and `OxiDB` provide zero-dependency async SQLite (WAL mode, `foreign_keys=ON`, `busy_timeout=5000`, non-destructive `ALTER TABLE ADD COLUMN` migrations) while supporting pluggable `DatabaseBackend` implementations:

```python
from oxi import OxiApp, OxiDB, OxiModel, Field, ValidationError

app = OxiApp("Notes App")
db = OxiDB("data/app.sqlite")

class Note(OxiModel):
    __db__ = db
    __table__ = "notes"

    id: int = Field(primary_key=True, auto_increment=True)
    title: str = Field(required=True, max_length=120, label="Title")
    category: str = Field(default="general", choices=["general", "work", "idea"])
    done: bool = Field(default=False)
    created_at: str = Field(field_type="datetime", auto_now_add=True, editable=False)

# Create tables on startup and close cleanly on shutdown
db.bind(app)

@app.post("/notes")
async def create_note():
    cleaned = Note.from_form(app.form)
    note = await Note.create(**cleaned)
    return note.to_dict()
```

Every `OxiModel` exposes `Note.schema()`, which powers both **OxiAdmin** and **VisualOxi**.

---

## 4. Auto-Generated Admin UI (`oxi.admin`)

Mount a complete, mobile-first, CSRF-protected CRUD Admin UI for your models in one call:

```python
from oxi.admin import mount_admin

mount_admin(
    app,
    models=[Note],           # or db=db to register every model in an OxiDB
    prefix="/admin",
    title="My App Admin",
    roles=("admin",),        # Default: requires authenticated user with 'admin' role
    login_url="/auth",
)
```

Features included out of the box:
- **Dashboard (`GET /admin`)**: live row counts and quick **Browse** / **+ New** cards.
- **List View (`GET /admin/<model>`)**: search (`?q=`), column sorting (`?sort=`), pagination, FK label resolution, masked password display, and **CSV / JSON export** (`/export.csv`, `/export.json`).
- **Create & Edit Forms (`GET/POST /admin/<model>/new`, `/<pk>/edit`)**: auto-generated inputs for every `Field` type (including foreign-key dropdowns, password eye toggle, inline `ValidationError` feedback, and CSRF verification).
- **Delete (`POST /admin/<model>/<pk>/delete`)** & **Schema JSON (`GET /admin/schema.json`)**.
- **Access Control**: protected by `roles=("admin",)` by default. Pass `roles=None, require_login=False` for open local/demo setups, and optionally provide an `on_access(app, user)` hook for custom banners or audit logging.

---

## 5. VisualOxi Form Designer (`oxi.visualform` / `visualoxi`)

**VisualOxi** is a browser-based, Visual Basic-inspired drag-and-drop form designer served directly by Oxi:

```bash
# Standalone mode — opens http://127.0.0.1:8090/ in your browser
visualoxi
# Or via oxi-studio:
oxi-studio visual --port 8090 --dir ./forms
```

Or mount it inside any `OxiApp` (with `OxiModel` schema import enabled):

```python
from oxi.visualform import mount_visualform

mount_visualform(
    app,
    prefix="/visualform",
    models=[Note],
    allow_save=True,
    forms_dir="./forms",
)
```

Capabilities:
- **Controls Palette**: drag-and-drop (or click-to-add) Text, Email, Password, **Oxi Password (`<oxi-password>` Web Component)**, Integer, Decimal, Textarea, Date, Date & Time, File Upload, Dropdown Select, Checkbox, Radio Group, **Data Grid (`<table>` — Display & Editable Line Items)**, **Image (`<img>`)**, Heading, Note, Divider, Submit & Reset Buttons.
- **Interactive Canvas**: responsive 1- or 2-column grid, drag-and-drop reordering, quick up/down/duplicate/delete, and Undo/Redo.
- **Property Inspector**: live editing of control attributes and form settings.
- **OxiModel Import & 4-Tab Code Generation**: import any `OxiModel`, preview live in an iframe, and export **HTML5 / TemplateLight**, **`OxiModel` Python**, **`OxiApp` ASGI Routes**, and **`.oxiform.json`**.

---

## 6. Try Everything in the Demo App (`rundemo`)

Try the live hosted demo at **[https://oxidemo.servepics.com](https://oxidemo.servepics.com)**, or run it locally:

```bash
rundemo
# or: oxi-studio demo
```

The demo app includes live interactive pages for all Oxi Studio features:
- [`/auth`](https://oxidemo.servepics.com/auth) — Session Auth (`scrypt`), CSRF, Roles, and HS256 Bearer JWT
- [`/notes`](https://oxidemo.servepics.com/notes) — Live `OxiModel` async SQLite CRUD
- [`/admin`](https://oxidemo.servepics.com/admin) — Live `OxiAdmin` managing `DemoNote` & `DemoContact`
- [`/visualform`](https://oxidemo.servepics.com/visualform) — Live `VisualOxi` Form Designer with `DemoNote` & `DemoContact` model import
