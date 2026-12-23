# -*- coding: utf-8 -*-
"""Zero-dependency, mobile-first Admin UI for :class:`~oxi.model.OxiModel`.

Following Oxi's *"Batteries Included, Zero Lock-In"* philosophy, :class:`OxiAdmin`
inspects registered :class:`~oxi.model.OxiModel` classes via
:meth:`~oxi.model.OxiModel.schema` and automatically mounts a complete,
CSRF-protected CRUD interface onto any :class:`~oxi.oxiapp.OxiApp`:

* **Dashboard** (``GET {prefix}``): model cards with live record counts and
  quick links.
* **List View** (``GET {prefix}/<model>``): mobile-first responsive table,
  full-text search, column sorting, pagination, foreign-key label resolution,
  and CSV / JSON export.
* **Create & Edit Views** (``GET/POST {prefix}/<model>/new`` and
  ``GET/POST {prefix}/<model>/<pk>/edit``): auto-generated forms for every
  :class:`~oxi.model.Field` type (text, textarea, email, password with visibility
  toggle, int/float, bool, date, datetime, select choices, and foreign-key
  dropdowns) with inline :class:`~oxi.model.ValidationError` feedback.
* **Delete Action** (``POST {prefix}/<model>/<pk>/delete``): CSRF-protected
  deletion with browser confirmation.
* **Schema Introspection** (``GET {prefix}/schema.json``): JSON schema for all
  registered models.

By default, Admin UI requires an authenticated user with the ``"admin"`` role
(via ``OxiApp``'s pluggable auth backend). Pass ``roles=None, require_login=False``
for open development or demo setups.
"""

from __future__ import annotations

import csv
import html
import inspect
import io
import json
import math
import sqlite3
from dataclasses import dataclass, field as dc_field
from typing import Any, Callable, Iterable, Sequence, Type
from urllib.parse import urlencode

try:
    from .model import Field, OxiDB, OxiModel, ValidationError
except ImportError:
    from model import Field, OxiDB, OxiModel, ValidationError  # type: ignore[no-redef]


_DEFAULT_ADMIN_CSS = """
:root {
    --adm-bg: #f4f6f9;
    --adm-surface: #ffffff;
    --adm-text: #1f2937;
    --adm-muted: #6b7280;
    --adm-border: #e5e7eb;
    --adm-primary: #007acc;
    --adm-primary-dark: #005fa3;
    --adm-header: #1e293b;
    --adm-success: #16a34a;
    --adm-danger: #dc2626;
    --adm-warning-bg: #fff8e1;
    --adm-warning-fg: #92400e;
    --adm-warning-bd: #fde68a;
    --adm-info-bg: #e0f2fe;
    --adm-info-fg: #075985;
    --adm-info-bd: #bae6fd;
    --adm-ok-bg: #dcfce7;
    --adm-ok-fg: #166534;
    --adm-ok-bd: #bbf7d0;
    --adm-err-bg: #fee2e2;
    --adm-err-fg: #991b1b;
    --adm-err-bd: #fecaca;
    --adm-radius: 10px;
}
*, *::before, *::after { box-sizing: border-box; }
body {
    margin: 0;
    font-family: system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
    background: var(--adm-bg);
    color: var(--adm-text);
    line-height: 1.5;
    -webkit-text-size-adjust: 100%;
}
a { color: var(--adm-primary); text-decoration: none; }
a:hover { text-decoration: underline; }
.adm-topbar {
    background: var(--adm-header);
    color: #fff;
    padding: 0.75rem 1rem;
    position: sticky;
    top: 0;
    z-index: 20;
    box-shadow: 0 2px 6px rgba(0, 0, 0, 0.14);
}
.adm-topbar-inner {
    max-width: 1120px;
    margin: 0 auto;
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 0.6rem;
}
.adm-brand {
    font-size: 1.1rem;
    font-weight: 700;
    color: #fff;
    display: inline-flex;
    align-items: center;
    gap: 0.5rem;
}
.adm-brand:hover { text-decoration: none; opacity: 0.92; }
.adm-top-nav {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0.5rem;
    font-size: 0.9rem;
}
.adm-top-nav a {
    color: #e2e8f0;
    padding: 0.35rem 0.65rem;
    border-radius: 6px;
}
.adm-top-nav a:hover {
    background: rgba(255, 255, 255, 0.12);
    text-decoration: none;
    color: #fff;
}
.adm-user-pill {
    background: rgba(255, 255, 255, 0.12);
    color: #f8fafc;
    padding: 0.25rem 0.65rem;
    border-radius: 999px;
    font-size: 0.82rem;
    font-weight: 600;
}
.adm-wrap {
    max-width: 1120px;
    margin: 0 auto;
    padding: 1rem;
}
.adm-breadcrumbs {
    font-size: 0.88rem;
    color: var(--adm-muted);
    margin-bottom: 0.85rem;
    display: flex;
    flex-wrap: wrap;
    gap: 0.35rem;
    align-items: center;
}
.adm-card {
    background: var(--adm-surface);
    border: 1px solid var(--adm-border);
    border-radius: var(--adm-radius);
    padding: 1.1rem;
    margin-bottom: 1rem;
    box-shadow: 0 1px 3px rgba(0, 0, 0, 0.04);
}
.adm-header-row {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 0.75rem;
    margin-bottom: 1rem;
}
.adm-header-row h1 {
    margin: 0;
    font-size: 1.4rem;
    color: var(--adm-header);
}
.adm-subtitle {
    margin: 0.2rem 0 0;
    font-size: 0.9rem;
    color: var(--adm-muted);
}
.adm-flash {
    padding: 0.75rem 1rem;
    border-radius: 8px;
    border: 1px solid transparent;
    margin-bottom: 0.85rem;
    font-size: 0.94rem;
    font-weight: 500;
}
.adm-flash-info { background: var(--adm-info-bg); color: var(--adm-info-fg); border-color: var(--adm-info-bd); }
.adm-flash-success { background: var(--adm-ok-bg); color: var(--adm-ok-fg); border-color: var(--adm-ok-bd); }
.adm-flash-warning { background: var(--adm-warning-bg); color: var(--adm-warning-fg); border-color: var(--adm-warning-bd); }
.adm-flash-error, .adm-flash-danger { background: var(--adm-err-bg); color: var(--adm-err-fg); border-color: var(--adm-err-bd); }
.adm-btn {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 0.35rem;
    min-height: 40px;
    padding: 0.45rem 0.9rem;
    border-radius: 7px;
    border: 1px solid transparent;
    font-size: 0.92rem;
    font-weight: 600;
    cursor: pointer;
    text-decoration: none;
    background: var(--adm-primary);
    color: #fff;
    transition: background 0.15s ease, opacity 0.15s ease;
}
.adm-btn:hover { background: var(--adm-primary-dark); text-decoration: none; color: #fff; }
.adm-btn-sm { min-height: 34px; padding: 0.25rem 0.65rem; font-size: 0.84rem; }
.adm-btn-alt { background: #f1f5f9; color: var(--adm-text); border-color: var(--adm-border); }
.adm-btn-alt:hover { background: #e2e8f0; color: var(--adm-text); }
.adm-btn-success { background: var(--adm-success); color: #fff; }
.adm-btn-success:hover { background: #15803d; color: #fff; }
.adm-btn-danger { background: var(--adm-danger); color: #fff; }
.adm-btn-danger:hover { background: #b91c1c; color: #fff; }
.adm-actions {
    display: flex;
    flex-wrap: wrap;
    gap: 0.5rem;
    align-items: center;
}
.adm-grid {
    display: grid;
    grid-template-columns: 1fr;
    gap: 1rem;
}
@media (min-width: 640px) {
    .adm-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
@media (min-width: 960px) {
    .adm-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); }
}
.adm-model-card {
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    gap: 0.75rem;
}
.adm-model-meta {
    display: flex;
    align-items: baseline;
    justify-content: space-between;
    gap: 0.5rem;
}
.adm-count-badge {
    background: #eff6ff;
    color: #1d4ed8;
    padding: 0.2rem 0.65rem;
    border-radius: 999px;
    font-size: 0.84rem;
    font-weight: 700;
}
.adm-toolbar {
    display: flex;
    flex-wrap: wrap;
    gap: 0.6rem;
    align-items: center;
    justify-content: space-between;
    margin-bottom: 0.9rem;
}
.adm-search-form {
    display: flex;
    flex: 1 1 240px;
    gap: 0.45rem;
}
.adm-search-form input[type="search"] {
    flex: 1;
    min-width: 0;
}
.adm-table-wrap {
    width: 100%;
    overflow-x: auto;
    -webkit-overflow-scrolling: touch;
}
table.adm-table {
    width: 100%;
    border-collapse: collapse;
    font-size: 0.92rem;
}
table.adm-table th, table.adm-table td {
    text-align: left;
    padding: 0.65rem 0.75rem;
    border-bottom: 1px solid var(--adm-border);
    vertical-align: middle;
}
table.adm-table th {
    background: #f8fafc;
    font-weight: 700;
    color: var(--adm-header);
    white-space: nowrap;
}
table.adm-table th a { color: inherit; }
table.adm-table tr:hover td { background: #f9fafb; }
.adm-badge {
    display: inline-block;
    padding: 0.18rem 0.55rem;
    border-radius: 999px;
    font-size: 0.8rem;
    font-weight: 600;
}
.adm-badge-yes { background: var(--adm-ok-bg); color: var(--adm-ok-fg); }
.adm-badge-no { background: #f3f4f6; color: #4b5563; }
.adm-field {
    margin-bottom: 1rem;
}
.adm-field label {
    display: block;
    font-weight: 600;
    margin-bottom: 0.35rem;
    font-size: 0.93rem;
}
.adm-req { color: var(--adm-danger); margin-left: 0.15rem; }
input[type="text"], input[type="email"], input[type="password"],
input[type="number"], input[type="date"], input[type="datetime-local"],
input[type="search"], select, textarea {
    width: 100%;
    min-height: 42px;
    padding: 0.5rem 0.75rem;
    border: 1px solid #cbd5e1;
    border-radius: 7px;
    font-size: 0.95rem;
    font-family: inherit;
    background: #fff;
    color: var(--adm-text);
}
textarea { min-height: 110px; resize: vertical; }
input:focus, select:focus, textarea:focus {
    outline: 2px solid rgba(0, 122, 204, 0.25);
    border-color: var(--adm-primary);
}
.adm-check-row {
    display: inline-flex;
    align-items: center;
    gap: 0.5rem;
    min-height: 36px;
    cursor: pointer;
    font-weight: 600;
}
.adm-check-row input[type="checkbox"] {
    width: 18px;
    height: 18px;
    margin: 0;
}
.adm-pw-wrap {
    position: relative;
    display: flex;
    align-items: center;
}
.adm-pw-wrap input { padding-right: 2.6rem; }
.adm-pw-toggle {
    position: absolute;
    right: 0.35rem;
    background: transparent;
    border: none;
    cursor: pointer;
    padding: 0.35rem;
    color: var(--adm-muted);
    display: inline-flex;
    align-items: center;
}
.adm-help { font-size: 0.82rem; color: var(--adm-muted); margin-top: 0.25rem; }
.adm-err { font-size: 0.84rem; color: var(--adm-danger); margin-top: 0.25rem; font-weight: 600; }
.adm-readonly {
    background: #f8fafc;
    border: 1px solid var(--adm-border);
    border-radius: 7px;
    padding: 0.5rem 0.75rem;
    color: var(--adm-muted);
    font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
    font-size: 0.9rem;
}
.adm-pagination {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 0.75rem;
    margin-top: 1rem;
    font-size: 0.9rem;
    color: var(--adm-muted);
}
.adm-empty {
    text-align: center;
    padding: 2rem 1rem;
    color: var(--adm-muted);
}
.adm-footer {
    text-align: center;
    font-size: 0.82rem;
    color: var(--adm-muted);
    padding: 1rem 0 2rem;
}
"""

_EYE_JS = """
<script>
const ADM_EYE_OPEN = '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"/><circle cx="12" cy="12" r="3"/></svg>';
const ADM_EYE_OFF = '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M17.94 17.94A10.07 10.07 0 0 1 12 20c-7 0-11-8-11-8a18.45 18.45 0 0 1 5.06-5.94"/><path d="M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 11 8 11 8a18.5 18.5 0 0 1-2.16 3.19"/><line x1="1" y1="1" x2="23" y2="23"/></svg>';
function admTogglePw(id, btn) {
    const inp = document.getElementById(id);
    if (!inp) return;
    const show = inp.type === 'password';
    inp.type = show ? 'text' : 'password';
    btn.innerHTML = show ? ADM_EYE_OFF : ADM_EYE_OPEN;
    btn.setAttribute('aria-label', show ? 'Hide password' : 'Show password');
}
</script>
"""


def _record_display_label(obj: OxiModel) -> str:
    """Derive a concise human-readable label for a model instance."""
    cls = obj.__class__
    if cls.__str__ is not object.__str__:
        s = str(obj).strip()
        if s:
            return s
    pk_name = cls.primary_key_name()
    pk_val = getattr(obj, pk_name, None)
    preferred = ("name", "title", "label", "fullname", "username", "email")
    for candidate in preferred:
        if candidate in cls._fields and candidate != pk_name:
            val = getattr(obj, candidate, None)
            if val not in (None, ""):
                return f"{val} (#{pk_val})" if pk_val is not None else str(val)
    for fname, f in cls._fields.items():
        if fname != pk_name and f.field_type in ("text", "email"):
            val = getattr(obj, fname, None)
            if val not in (None, ""):
                return f"{val} (#{pk_val})" if pk_val is not None else str(val)
    return f"{cls.__name__} #{pk_val}"


def _extract_username(user: Any) -> str:
    if user is None:
        return ""
    if isinstance(user, dict):
        for k in ("username", "name", "email", "sub", "id"):
            v = user.get(k)
            if v:
                return str(v)
        return "user"
    for k in ("username", "name", "email", "id"):
        v = getattr(user, k, None)
        if v:
            return str(v)
    return str(user)


@dataclass
class ModelAdminConfig:
    """Per-model display and behavior options for :class:`OxiAdmin`."""

    model: Type[OxiModel]
    slug: str = ""
    label: str = ""
    list_display: list[str] | None = None
    readonly_fields: set[str] = dc_field(default_factory=set)
    per_page: int | None = None
    can_create: bool = True
    can_edit: bool = True
    can_delete: bool = True
    can_export: bool = True

    def __post_init__(self) -> None:
        if not self.slug:
            self.slug = self.model.__table__ or self.model.__name__.lower()
        if not self.label:
            self.label = self.model.__name__

    def visible_columns(self) -> list[Field]:
        fields = self.model._fields
        if self.list_display:
            return [fields[c] for c in self.list_display if c in fields]
        cols = [f for f in fields.values() if f.show_in_list]
        return cols or list(fields.values())


class OxiAdmin:
    """Auto-generated CRUD Admin UI for :class:`~oxi.model.OxiModel` classes.

    By default, access is restricted to authenticated users having the
    ``"admin"`` role. Set ``roles=None, require_login=False`` for open access
    in local development or demo environments.

    Args:
        title (str): Title displayed in the admin header and browser tab.
        prefix (str): URL prefix where admin routes are mounted (default ``"/admin"``).
        roles (Iterable[str] | None): Required role(s) for access. Defaults to
            ``("admin",)``. Pass ``None`` or ``()`` to disable role checks.
        require_login (bool): Require an authenticated user even when ``roles``
            is empty. Defaults to ``True``.
        require_all_roles (bool): If ``True``, user must hold *all* listed roles.
        login_url (str): Redirect URL when an unauthenticated user visits admin.
        forbidden_url (str): Redirect URL when a signed-in user lacks required roles.
        home_url (str): Link target for the "Back to Site" button in the top bar.
        per_page (int): Default page size for list views.
        custom_css (str): Extra CSS appended inside ``<style>`` on all admin pages.
        on_access (Callable | None): Optional sync/async hook ``(app, user) -> None``
            invoked after access checks pass (useful for audit logging or demo
            mode flash banners).
    """

    def __init__(
        self,
        *,
        title: str = "Oxi Admin",
        prefix: str = "/admin",
        roles: Iterable[str] | None = ("admin",),
        require_login: bool = True,
        require_all_roles: bool = False,
        login_url: str = "/login",
        forbidden_url: str = "/",
        home_url: str = "/",
        per_page: int = 20,
        custom_css: str = "",
        on_access: Callable[[Any, Any], Any] | None = None,
    ) -> None:
        self.title = title
        cleaned = "/" + prefix.strip("/")
        self.prefix = "" if cleaned == "/" else cleaned
        self.roles: tuple[str, ...] = tuple(roles) if roles else ()
        self.require_login = bool(require_login) or bool(self.roles)
        self.require_all_roles = bool(require_all_roles)
        self.login_url = login_url
        self.forbidden_url = forbidden_url
        self.home_url = home_url
        self.per_page = max(1, int(per_page))
        self.custom_css = custom_css
        self.on_access = on_access
        self._registry: dict[str, ModelAdminConfig] = {}
        self._table_map: dict[str, Type[OxiModel]] = {}

    def register(
        self,
        model_cls: Type[OxiModel],
        *,
        slug: str = "",
        label: str = "",
        list_display: Sequence[str] | None = None,
        readonly_fields: Iterable[str] = (),
        per_page: int | None = None,
        can_create: bool = True,
        can_edit: bool = True,
        can_delete: bool = True,
        can_export: bool = True,
    ) -> "OxiAdmin":
        """Register an :class:`~oxi.model.OxiModel` subclass with this admin site."""
        if not (isinstance(model_cls, type) and issubclass(model_cls, OxiModel)):
            raise TypeError(f"Expected an OxiModel subclass, got {model_cls!r}")
        cfg = ModelAdminConfig(
            model=model_cls,
            slug=slug,
            label=label,
            list_display=list(list_display) if list_display is not None else None,
            readonly_fields=set(readonly_fields),
            per_page=per_page,
            can_create=can_create,
            can_edit=can_edit,
            can_delete=can_delete,
            can_export=can_export,
        )
        self._registry[cfg.slug] = cfg
        self._table_map[model_cls.__table__] = model_cls
        return self

    def register_db(self, db: OxiDB) -> "OxiAdmin":
        """Register every model currently tracked by an :class:`~oxi.model.OxiDB`."""
        for m in db.models:
            self.register(m)
        return self

    @property
    def models(self) -> dict[str, ModelAdminConfig]:
        """Return a copy of registered ``{slug: ModelAdminConfig}`` entries."""
        return dict(self._registry)

    def _url(self, subpath: str = "") -> str:
        if not subpath:
            return self.prefix or "/"
        sub = subpath if subpath.startswith("/") else f"/{subpath}"
        return f"{self.prefix}{sub}"

    def _resolve_fk_model(self, field: Field) -> Type[OxiModel] | None:
        fk = field.foreign_key
        if fk is None:
            return None
        if isinstance(fk, type) and issubclass(fk, OxiModel):
            return fk
        if isinstance(fk, str):
            table = fk.split(".", 1)[0].strip()
            return self._table_map.get(table)
        return None

    async def _fk_choices(self, field: Field) -> list[tuple[str, str]]:
        fk_model = self._resolve_fk_model(field)
        if fk_model is None:
            return []
        try:
            rows = await fk_model.all(limit=500)
        except Exception:
            return []
        pk_name = fk_model.primary_key_name()
        return [(str(getattr(r, pk_name, "")), _record_display_label(r)) for r in rows]

    async def _fk_lookup_map(self, model_cls: Type[OxiModel]) -> dict[str, dict[str, str]]:
        lookup: dict[str, dict[str, str]] = {}
        for fname, f in model_cls._fields.items():
            if f.foreign_key is not None:
                choices = await self._fk_choices(f)
                if choices:
                    lookup[fname] = dict(choices)
        return lookup

    async def _check_access(self, app: Any) -> tuple[bool, Any]:
        user = None
        if hasattr(app, "current_user"):
            try:
                user = await app.current_user()
            except Exception:
                user = None

        if self.roles:
            if not user:
                await app._on_unauthorized(
                    redirect_to=self.login_url,
                    failure_msg="Administrator sign-in required.",
                    next_param="next",
                )
                return False, None
            if not app._user_has_roles(user, list(self.roles), require_all=self.require_all_roles):
                await app._on_forbidden(
                    redirect_to=self.forbidden_url,
                    failure_msg="Administrator privileges required to access Admin UI.",
                )
                return False, user
        elif self.require_login:
            if not user:
                await app._on_unauthorized(
                    redirect_to=self.login_url,
                    failure_msg="Please sign in to access Admin UI.",
                    next_param="next",
                )
                return False, None

        if self.on_access is not None:
            res = self.on_access(app, user)
            if inspect.isawaitable(res):
                await res

        return True, user

    async def _render_flashes(self, app: Any) -> str:
        flashes = await app.get_flashes()
        if not flashes:
            return ""
        parts = []
        for f in flashes:
            lvl = html.escape(str(f.get("level", "info")).lower())
            msg = html.escape(str(f.get("msg", "")))
            parts.append(f'<div class="adm-flash adm-flash-{lvl}">{msg}</div>')
        return "".join(parts)

    def _layout(
        self,
        page_title: str,
        body_html: str,
        *,
        user: Any = None,
        breadcrumbs: Sequence[tuple[str, str | None]] = (),
        flashes_html: str = "",
    ) -> str:
        user_badge = ""
        if user:
            uname = html.escape(_extract_username(user))
            user_badge = f'<span class="adm-user-pill">{uname}</span>'
        else:
            user_badge = f'<a class="adm-user-pill" href="{html.escape(self.login_url)}">Sign in</a>'

        crumb_html = ""
        if breadcrumbs:
            items = []
            for idx, (label, href) in enumerate(breadcrumbs):
                if idx > 0:
                    items.append("<span>/</span>")
                if href:
                    items.append(f'<a href="{html.escape(href)}">{html.escape(label)}</a>')
                else:
                    items.append(f"<span>{html.escape(label)}</span>")
            crumb_html = f'<nav class="adm-breadcrumbs" aria-label="Breadcrumb">{"".join(items)}</nav>'

        extra_css = f"\n{self.custom_css}" if self.custom_css else ""
        return f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{html.escape(page_title)} — {html.escape(self.title)}</title>
    <style>{_DEFAULT_ADMIN_CSS}{extra_css}</style>
</head>
<body>
    <header class="adm-topbar">
        <div class="adm-topbar-inner">
            <a class="adm-brand" href="{html.escape(self._url())}">{html.escape(self.title)}</a>
            <nav class="adm-top-nav">
                <a href="{html.escape(self._url())}">Dashboard</a>
                <a href="{html.escape(self._url('/schema.json'))}">Schema JSON</a>
                <a href="{html.escape(self.home_url)}">Back to Site</a>
                {user_badge}
            </nav>
        </div>
    </header>
    <main class="adm-wrap">
        {crumb_html}
        {flashes_html}
        {body_html}
    </main>
    <footer class="adm-footer">Powered by Oxi Admin UI</footer>
    {_EYE_JS}
</body>
</html>"""

    def _format_cell(self, field: Field, value: Any, fk_map: dict[str, dict[str, str]]) -> str:
        if value is None or value == "":
            return '<span style="color:var(--adm-muted);">—</span>'
        if field.field_type == "password":
            return "••••••••"
        if field.field_type == "bool":
            return (
                '<span class="adm-badge adm-badge-yes">Yes</span>'
                if bool(value)
                else '<span class="adm-badge adm-badge-no">No</span>'
            )
        if field.name in fk_map:
            lbl = fk_map[field.name].get(str(value))
            if lbl:
                return html.escape(lbl)
        text = str(value)
        if len(text) > 80:
            text = text[:77] + "..."
        return html.escape(text)

    async def _render_form_fields(
        self,
        cfg: ModelAdminConfig,
        values: dict[str, Any],
        errors: dict[str, str],
        *,
        is_edit: bool,
    ) -> str:
        blocks: list[str] = []
        for fname, f in cfg.model._fields.items():
            is_readonly = (not f.editable) or (fname in cfg.readonly_fields) or (is_edit and f.primary_key)
            if not is_edit and f.primary_key and f.auto_increment:
                continue
            if not is_edit and (f.auto_now_add or f.auto_now) and not f.editable:
                continue

            label_text = html.escape(f.label or fname)
            req_mark = '<span class="adm-req">*</span>' if (f.required and not is_readonly and not (is_edit and f.field_type == "password")) else ""
            val = values.get(fname)
            err_msg = errors.get(fname, "")
            err_html = f'<div class="adm-err">{html.escape(err_msg)}</div>' if err_msg else ""
            help_text = f.help_text
            if is_edit and f.field_type == "password" and not help_text:
                help_text = "Leave blank to keep the existing value."
            help_html = f'<div class="adm-help">{html.escape(help_text)}</div>' if help_text else ""
            inp_id = f"adm-f-{html.escape(fname)}"

            if is_readonly:
                disp = "••••••••" if (f.field_type == "password" and val) else ("—" if val in (None, "") else str(val))
                blocks.append(
                    f'<div class="adm-field">'
                    f'<label>{label_text}</label>'
                    f'<div class="adm-readonly">{html.escape(disp)}</div>'
                    f'{help_html}</div>'
                )
                continue

            if f.field_type == "bool":
                checked = " checked" if bool(val) else ""
                blocks.append(
                    f'<div class="adm-field">'
                    f'<label class="adm-check-row" for="{inp_id}">'
                    f'<input id="{inp_id}" name="{html.escape(fname)}" type="checkbox" value="1"{checked}>'
                    f'<span>{label_text}</span>'
                    f'</label>{help_html}{err_html}</div>'
                )
                continue

            fk_choices = await self._fk_choices(f) if f.foreign_key is not None else []
            if fk_choices:
                opts = ['<option value="">— Select —</option>'] if not f.required else []
                cur = "" if val is None else str(val)
                for cval, clbl in fk_choices:
                    sel = " selected" if cval == cur else ""
                    opts.append(f'<option value="{html.escape(cval)}"{sel}>{html.escape(clbl)}</option>')
                req_attr = " required" if f.required else ""
                blocks.append(
                    f'<div class="adm-field">'
                    f'<label for="{inp_id}">{label_text}{req_mark}</label>'
                    f'<select id="{inp_id}" name="{html.escape(fname)}"{req_attr}>{"".join(opts)}</select>'
                    f'{help_html}{err_html}</div>'
                )
                continue

            if f.choices is not None:
                opts = []
                if not f.required:
                    opts.append('<option value="">— None —</option>')
                cur = "" if val is None else str(val)
                for choice in f.choices:
                    cstr = str(choice)
                    sel = " selected" if cstr == cur else ""
                    opts.append(f'<option value="{html.escape(cstr)}"{sel}>{html.escape(cstr)}</option>')
                req_attr = " required" if f.required else ""
                blocks.append(
                    f'<div class="adm-field">'
                    f'<label for="{inp_id}">{label_text}{req_mark}</label>'
                    f'<select id="{inp_id}" name="{html.escape(fname)}"{req_attr}>{"".join(opts)}</select>'
                    f'{help_html}{err_html}</div>'
                )
                continue

            if f.field_type == "textarea":
                req_attr = " required" if f.required else ""
                ml_attr = f' maxlength="{f.max_length}"' if f.max_length is not None else ""
                ph_attr = f' placeholder="{html.escape(f.placeholder)}"' if f.placeholder else ""
                txt = "" if val is None else str(val)
                blocks.append(
                    f'<div class="adm-field">'
                    f'<label for="{inp_id}">{label_text}{req_mark}</label>'
                    f'<textarea id="{inp_id}" name="{html.escape(fname)}"{req_attr}{ml_attr}{ph_attr}>{html.escape(txt)}</textarea>'
                    f'{help_html}{err_html}</div>'
                )
                continue

            if f.field_type == "password":
                req_attr = " required" if (f.required and not is_edit) else ""
                ph_attr = f' placeholder="{html.escape(f.placeholder)}"' if f.placeholder else ""
                blocks.append(
                    f'<div class="adm-field">'
                    f'<label for="{inp_id}">{label_text}{req_mark}</label>'
                    f'<div class="adm-pw-wrap">'
                    f'<input id="{inp_id}" name="{html.escape(fname)}" type="password" value="" autocomplete="new-password"{req_attr}{ph_attr}>'
                    f'<button type="button" class="adm-pw-toggle" aria-label="Show password" onclick="admTogglePw(\'{inp_id}\', this)">'
                    f'<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"/><circle cx="12" cy="12" r="3"/></svg>'
                    f'</button></div>{help_html}{err_html}</div>'
                )
                continue

            html_type = "text"
            extra_attrs: list[str] = []
            str_val = "" if val is None else str(val)
            if f.field_type == "email":
                html_type = "email"
            elif f.field_type == "int":
                html_type = "number"
                extra_attrs.append('step="1"')
            elif f.field_type == "float":
                html_type = "number"
                extra_attrs.append('step="any"')
            elif f.field_type == "date":
                html_type = "date"
            elif f.field_type == "datetime":
                html_type = "datetime-local"
                if str_val.endswith("Z"):
                    str_val = str_val[:-1]
                if len(str_val) >= 16:
                    str_val = str_val[:16]

            if f.min_value is not None:
                extra_attrs.append(f'min="{f.min_value}"')
            if f.max_value is not None:
                extra_attrs.append(f'max="{f.max_value}"')
            if f.max_length is not None and html_type in ("text", "email"):
                extra_attrs.append(f'maxlength="{f.max_length}"')
            if f.placeholder:
                extra_attrs.append(f'placeholder="{html.escape(f.placeholder)}"')
            if f.required:
                extra_attrs.append("required")

            attrs_str = (" " + " ".join(extra_attrs)) if extra_attrs else ""
            blocks.append(
                f'<div class="adm-field">'
                f'<label for="{inp_id}">{label_text}{req_mark}</label>'
                f'<input id="{inp_id}" name="{html.escape(fname)}" type="{html_type}" value="{html.escape(str_val)}"{attrs_str}>'
                f'{help_html}{err_html}</div>'
            )

        return "".join(blocks)

    def _apply_form_to_instance(
        self,
        cfg: ModelAdminConfig,
        raw_form: dict[str, Any],
        *,
        existing: OxiModel | None = None,
    ) -> tuple[OxiModel, dict[str, Any], dict[str, str]]:
        is_edit = existing is not None
        obj = existing if existing is not None else cfg.model()
        submitted: dict[str, Any] = obj.to_dict()
        errors: dict[str, str] = {}

        for fname, f in cfg.model._fields.items():
            is_readonly = (not f.editable) or (fname in cfg.readonly_fields) or (is_edit and f.primary_key)
            if is_readonly:
                continue
            if not is_edit and f.primary_key and f.auto_increment:
                continue

            if f.field_type == "bool":
                raw = raw_form.get(fname)
                coerced = f.coerce(raw) if raw is not None else False
                setattr(obj, fname, coerced)
                submitted[fname] = coerced
                continue

            raw = raw_form.get(fname)
            if is_edit and f.field_type == "password" and (raw is None or str(raw) == ""):
                continue

            submitted[fname] = raw
            if raw is None or (isinstance(raw, str) and raw.strip() == ""):
                if f.field_type in ("int", "float") or f.nullable:
                    setattr(obj, fname, None)
                else:
                    setattr(obj, fname, "")
                continue

            try:
                coerced = f.coerce(raw)
                setattr(obj, fname, coerced)
                submitted[fname] = coerced
            except ValueError as exc:
                errors[fname] = str(exc)

        if not errors:
            try:
                obj.validate()
            except ValidationError as exc:
                errors.update(exc.errors)

        return obj, submitted, errors

    def _coerce_pk(self, model_cls: Type[OxiModel], pk_raw: str) -> Any:
        pk_name = model_cls.primary_key_name()
        pk_field = model_cls._fields[pk_name]
        return pk_field.coerce(pk_raw)

    def mount(self, app: Any) -> "OxiAdmin":
        """Register all Admin UI routes on ``app``."""

        # 1. Dashboard: GET {prefix}
        @app.get(self._url())
        async def admin_dashboard():
            ok, user = await self._check_access(app)
            if not ok:
                return b""

            cards = []
            for slug, cfg in self._registry.items():
                try:
                    cnt = await cfg.model.count()
                except Exception:
                    cnt = 0
                new_btn = (
                    f'<a class="adm-btn adm-btn-sm adm-btn-success" href="{html.escape(self._url(f"/{slug}/new"))}">+ New</a>'
                    if cfg.can_create
                    else ""
                )
                cards.append(
                    f'<div class="adm-card adm-model-card">'
                    f'  <div>'
                    f'    <div class="adm-model-meta">'
                    f'      <h2 style="margin:0;font-size:1.15rem;">{html.escape(cfg.label)}</h2>'
                    f'      <span class="adm-count-badge">{cnt} row{"s" if cnt != 1 else ""}</span>'
                    f'    </div>'
                    f'    <p class="adm-subtitle">Table: <code>{html.escape(cfg.model.__table__)}</code> &bull; {len(cfg.model._fields)} fields</p>'
                    f'  </div>'
                    f'  <div class="adm-actions">'
                    f'    <a class="adm-btn adm-btn-sm" href="{html.escape(self._url(f"/{slug}"))}">Browse</a>'
                    f'    {new_btn}'
                    f'  </div>'
                    f'</div>'
                )

            grid = (
                f'<div class="adm-grid">{"".join(cards)}</div>'
                if cards
                else '<div class="adm-card adm-empty">No models registered yet. Call <code>admin.register(MyModel)</code>.</div>'
            )
            body = (
                f'<div class="adm-header-row">'
                f'  <div><h1>{html.escape(self.title)}</h1>'
                f'  <p class="adm-subtitle">{len(self._registry)} registered model{"s" if len(self._registry) != 1 else ""}</p></div>'
                f'</div>{grid}'
            )
            flashes_html = await self._render_flashes(app)
            return self._layout("Dashboard", body, user=user, flashes_html=flashes_html)

        # 2. Schema JSON: GET {prefix}/schema.json
        @app.get(self._url("/schema.json"), content_type="application/json")
        async def admin_schema_json():
            ok, _ = await self._check_access(app)
            if not ok:
                return b""
            payload = {
                "title": self.title,
                "prefix": self.prefix,
                "models": {slug: cfg.model.schema() for slug, cfg in self._registry.items()},
            }
            return json.dumps(payload, indent=2)

        # 3. Export JSON: GET {prefix}/<model>/export.json
        @app.get(self._url("/<model>/export.json"), content_type="application/json")
        async def admin_export_json(model: str):
            ok, _ = await self._check_access(app)
            if not ok:
                return b""
            cfg = self._registry.get(model)
            if not cfg or not cfg.can_export:
                await app.error(404, f"Model '{model}' not found")
                return b""
            q = str(app.form.get("q", "") or "").strip() or None
            rows = await cfg.model.filter(search=q, order_by=f"-{cfg.model.primary_key_name()}")
            safe_rows = []
            for r in rows:
                d = r.to_dict()
                for fname, f in cfg.model._fields.items():
                    if f.field_type == "password" and d.get(fname):
                        d[fname] = "••••••••"
                safe_rows.append(d)
            return json.dumps(safe_rows, indent=2)

        # 4. Export CSV: GET {prefix}/<model>/export.csv
        @app.get(self._url("/<model>/export.csv"), content_type="text/csv; charset=utf-8")
        async def admin_export_csv(model: str):
            ok, _ = await self._check_access(app)
            if not ok:
                return b""
            cfg = self._registry.get(model)
            if not cfg or not cfg.can_export:
                await app.error(404, f"Model '{model}' not found")
                return b""
            q = str(app.form.get("q", "") or "").strip() or None
            rows = await cfg.model.filter(search=q, order_by=f"-{cfg.model.primary_key_name()}")
            buf = io.StringIO()
            field_names = list(cfg.model._fields.keys())
            writer = csv.writer(buf)
            writer.writerow(field_names)
            for r in rows:
                vals = []
                for fname in field_names:
                    f = cfg.model._fields[fname]
                    v = getattr(r, fname, None)
                    if f.field_type == "password" and v:
                        v = "••••••••"
                    vals.append("" if v is None else v)
                writer.writerow(vals)
            return buf.getvalue()

        # 5. Create form: GET {prefix}/<model>/new
        @app.get(self._url("/<model>/new"))
        async def admin_new_get(model: str):
            ok, user = await self._check_access(app)
            if not ok:
                return b""
            cfg = self._registry.get(model)
            if not cfg or not cfg.can_create:
                await app.error(404, f"Model '{model}' not found")
                return b""
            defaults = cfg.model().to_dict()
            csrf = app.session.get("csrf_token", "")
            fields_html = await self._render_form_fields(cfg, defaults, {}, is_edit=False)
            body = (
                f'<div class="adm-card">'
                f'  <div class="adm-header-row"><h1>New {html.escape(cfg.label)}</h1></div>'
                f'  <form method="POST" action="{html.escape(self._url(f"/{model}/new"))}">'
                f'    <input type="hidden" name="csrf_token" value="{html.escape(csrf)}">'
                f'    {fields_html}'
                f'    <div class="adm-actions">'
                f'      <button type="submit" class="adm-btn adm-btn-success">Create {html.escape(cfg.label)}</button>'
                f'      <a class="adm-btn adm-btn-alt" href="{html.escape(self._url(f"/{model}"))}">Cancel</a>'
                f'    </div>'
                f'  </form>'
                f'</div>'
            )
            flashes_html = await self._render_flashes(app)
            return self._layout(
                f"New {cfg.label}",
                body,
                user=user,
                breadcrumbs=[("Dashboard", self._url()), (cfg.label, self._url(f"/{model}")), ("New", None)],
                flashes_html=flashes_html,
            )

        # 6. Create submit: POST {prefix}/<model>/new
        @app.post(self._url("/<model>/new"))
        async def admin_new_post(model: str):
            ok, user = await self._check_access(app)
            if not ok:
                return b""
            cfg = self._registry.get(model)
            if not cfg or not cfg.can_create:
                await app.error(404, f"Model '{model}' not found")
                return b""
            if not app.verify_csrf():
                await app.flash("Invalid or missing CSRF token.", "error")
                await app.redirect(self._url(f"/{model}/new"))
                return b""

            obj, submitted, errors = self._apply_form_to_instance(cfg, dict(app.form or {}), existing=None)
            if not errors:
                try:
                    await obj.save()
                    await app.flash(f"{cfg.label} created successfully.", "success")
                    await app.redirect(self._url(f"/{model}"))
                    return b""
                except sqlite3.IntegrityError as exc:
                    errors["__all__"] = f"Database constraint error: {exc}"
                except ValidationError as exc:
                    errors.update(exc.errors)

            top_err = (
                f'<div class="adm-flash adm-flash-error">{html.escape(errors["__all__"])}</div>'
                if "__all__" in errors
                else '<div class="adm-flash adm-flash-error">Please fix the validation errors below.</div>'
            )
            csrf = app.session.get("csrf_token", "")
            fields_html = await self._render_form_fields(cfg, submitted, errors, is_edit=False)
            body = (
                f'<div class="adm-card">'
                f'  <div class="adm-header-row"><h1>New {html.escape(cfg.label)}</h1></div>'
                f'  {top_err}'
                f'  <form method="POST" action="{html.escape(self._url(f"/{model}/new"))}">'
                f'    <input type="hidden" name="csrf_token" value="{html.escape(csrf)}">'
                f'    {fields_html}'
                f'    <div class="adm-actions">'
                f'      <button type="submit" class="adm-btn adm-btn-success">Create {html.escape(cfg.label)}</button>'
                f'      <a class="adm-btn adm-btn-alt" href="{html.escape(self._url(f"/{model}"))}">Cancel</a>'
                f'    </div>'
                f'  </form>'
                f'</div>'
            )
            flashes_html = await self._render_flashes(app)
            return self._layout(
                f"New {cfg.label}",
                body,
                user=user,
                breadcrumbs=[("Dashboard", self._url()), (cfg.label, self._url(f"/{model}")), ("New", None)],
                flashes_html=flashes_html,
            )

        # 7. Edit form: GET {prefix}/<model>/<pk>/edit
        @app.get(self._url("/<model>/<pk>/edit"))
        async def admin_edit_get(model: str, pk: str):
            ok, user = await self._check_access(app)
            if not ok:
                return b""
            cfg = self._registry.get(model)
            if not cfg or not cfg.can_edit:
                await app.error(404, f"Model '{model}' not found")
                return b""
            try:
                pk_val = self._coerce_pk(cfg.model, pk)
            except ValueError:
                await app.error(404, "Invalid record ID")
                return b""
            obj = await cfg.model.get(pk_val)
            if obj is None:
                await app.error(404, f"{cfg.label} #{pk} not found")
                return b""

            csrf = app.session.get("csrf_token", "")
            fields_html = await self._render_form_fields(cfg, obj.to_dict(), {}, is_edit=True)
            del_form = ""
            if cfg.can_delete:
                del_form = (
                    f'<form method="POST" action="{html.escape(self._url(f"/{model}/{pk}/delete"))}" '
                    f'onsubmit="return confirm(\'Delete this {html.escape(cfg.label)}?\');" style="margin:0;">'
                    f'  <input type="hidden" name="csrf_token" value="{html.escape(csrf)}">'
                    f'  <button type="submit" class="adm-btn adm-btn-danger">Delete</button>'
                    f'</form>'
                )
            body = (
                f'<div class="adm-card">'
                f'  <div class="adm-header-row">'
                f'    <h1>Edit {html.escape(cfg.label)} #{html.escape(str(pk_val))}</h1>'
                f'    {del_form}'
                f'  </div>'
                f'  <form method="POST" action="{html.escape(self._url(f"/{model}/{pk}/edit"))}">'
                f'    <input type="hidden" name="csrf_token" value="{html.escape(csrf)}">'
                f'    {fields_html}'
                f'    <div class="adm-actions">'
                f'      <button type="submit" class="adm-btn">Save Changes</button>'
                f'      <a class="adm-btn adm-btn-alt" href="{html.escape(self._url(f"/{model}"))}">Cancel</a>'
                f'    </div>'
                f'  </form>'
                f'</div>'
            )
            flashes_html = await self._render_flashes(app)
            return self._layout(
                f"Edit {cfg.label} #{pk_val}",
                body,
                user=user,
                breadcrumbs=[
                    ("Dashboard", self._url()),
                    (cfg.label, self._url(f"/{model}")),
                    (f"Edit #{pk_val}", None),
                ],
                flashes_html=flashes_html,
            )

        # 8. Edit submit: POST {prefix}/<model>/<pk>/edit
        @app.post(self._url("/<model>/<pk>/edit"))
        async def admin_edit_post(model: str, pk: str):
            ok, user = await self._check_access(app)
            if not ok:
                return b""
            cfg = self._registry.get(model)
            if not cfg or not cfg.can_edit:
                await app.error(404, f"Model '{model}' not found")
                return b""
            if not app.verify_csrf():
                await app.flash("Invalid or missing CSRF token.", "error")
                await app.redirect(self._url(f"/{model}/{pk}/edit"))
                return b""
            try:
                pk_val = self._coerce_pk(cfg.model, pk)
            except ValueError:
                await app.error(404, "Invalid record ID")
                return b""
            existing = await cfg.model.get(pk_val)
            if existing is None:
                await app.error(404, f"{cfg.label} #{pk} not found")
                return b""

            obj, submitted, errors = self._apply_form_to_instance(cfg, dict(app.form or {}), existing=existing)
            if not errors:
                try:
                    await obj.save()
                    await app.flash(f"{cfg.label} #{pk_val} updated.", "success")
                    await app.redirect(self._url(f"/{model}"))
                    return b""
                except sqlite3.IntegrityError as exc:
                    errors["__all__"] = f"Database constraint error: {exc}"
                except ValidationError as exc:
                    errors.update(exc.errors)

            top_err = (
                f'<div class="adm-flash adm-flash-error">{html.escape(errors["__all__"])}</div>'
                if "__all__" in errors
                else '<div class="adm-flash adm-flash-error">Please fix the validation errors below.</div>'
            )
            csrf = app.session.get("csrf_token", "")
            fields_html = await self._render_form_fields(cfg, submitted, errors, is_edit=True)
            body = (
                f'<div class="adm-card">'
                f'  <div class="adm-header-row"><h1>Edit {html.escape(cfg.label)} #{html.escape(str(pk_val))}</h1></div>'
                f'  {top_err}'
                f'  <form method="POST" action="{html.escape(self._url(f"/{model}/{pk}/edit"))}">'
                f'    <input type="hidden" name="csrf_token" value="{html.escape(csrf)}">'
                f'    {fields_html}'
                f'    <div class="adm-actions">'
                f'      <button type="submit" class="adm-btn">Save Changes</button>'
                f'      <a class="adm-btn adm-btn-alt" href="{html.escape(self._url(f"/{model}"))}">Cancel</a>'
                f'    </div>'
                f'  </form>'
                f'</div>'
            )
            flashes_html = await self._render_flashes(app)
            return self._layout(
                f"Edit {cfg.label} #{pk_val}",
                body,
                user=user,
                breadcrumbs=[
                    ("Dashboard", self._url()),
                    (cfg.label, self._url(f"/{model}")),
                    (f"Edit #{pk_val}", None),
                ],
                flashes_html=flashes_html,
            )

        # 9. Delete: POST {prefix}/<model>/<pk>/delete
        @app.post(self._url("/<model>/<pk>/delete"))
        async def admin_delete_post(model: str, pk: str):
            ok, _ = await self._check_access(app)
            if not ok:
                return b""
            cfg = self._registry.get(model)
            if not cfg or not cfg.can_delete:
                await app.error(404, f"Model '{model}' not found")
                return b""
            if not app.verify_csrf():
                await app.flash("Invalid or missing CSRF token.", "error")
                await app.redirect(self._url(f"/{model}"))
                return b""
            try:
                pk_val = self._coerce_pk(cfg.model, pk)
            except ValueError:
                await app.error(404, "Invalid record ID")
                return b""
            obj = await cfg.model.get(pk_val)
            if obj is not None:
                await obj.delete()
                await app.flash(f"{cfg.label} #{pk_val} deleted.", "warning")
            else:
                await app.flash(f"{cfg.label} #{pk_val} not found.", "error")
            await app.redirect(self._url(f"/{model}"))
            return b""

        # 10. List view: GET {prefix}/<model>
        @app.get(self._url("/<model>"))
        async def admin_list(model: str):
            ok, user = await self._check_access(app)
            if not ok:
                return b""
            cfg = self._registry.get(model)
            if not cfg:
                await app.error(404, f"Model '{model}' not found")
                return b""

            pk_name = cfg.model.primary_key_name()
            q = str(app.form.get("q", "") or "").strip()
            sort = str(app.form.get("sort", "") or "").strip()
            if sort:
                sort_col = sort[1:] if sort.startswith("-") else sort
                if sort_col not in cfg.model._fields:
                    sort = f"-{pk_name}"
            else:
                sort = f"-{pk_name}"

            page_size = cfg.per_page or self.per_page
            try:
                page = max(1, int(app.form.get("page", 1) or 1))
            except (TypeError, ValueError):
                page = 1

            total = await cfg.model.count(search=q or None)
            total_pages = max(1, math.ceil(total / page_size))
            if page > total_pages:
                page = total_pages
            offset = (page - 1) * page_size

            rows = await cfg.model.filter(
                search=q or None,
                order_by=sort,
                limit=page_size,
                offset=offset,
            )
            fk_map = await self._fk_lookup_map(cfg.model)
            cols = cfg.visible_columns()
            csrf = app.session.get("csrf_token", "")

            def _qs(**overrides: Any) -> str:
                params = {"q": q, "sort": sort, "page": str(page)}
                params.update({k: str(v) for k, v in overrides.items()})
                cleaned_p = {k: v for k, v in params.items() if v not in ("", None)}
                return "?" + urlencode(cleaned_p) if cleaned_p else ""

            ths = []
            for col in cols:
                is_asc = sort == col.name
                is_desc = sort == f"-{col.name}"
                next_sort = f"-{col.name}" if is_asc else col.name
                arrow = " ▲" if is_asc else (" ▼" if is_desc else "")
                href = self._url(f"/{model}") + _qs(sort=next_sort, page=1)
                ths.append(
                    f'<th><a href="{html.escape(href)}">{html.escape(col.label or col.name)}{arrow}</a></th>'
                )
            if cfg.can_edit or cfg.can_delete:
                ths.append("<th>Actions</th>")

            trs = []
            for r in rows:
                pk_val = getattr(r, pk_name)
                tds = [f"<td>{self._format_cell(col, getattr(r, col.name, None), fk_map)}</td>" for col in cols]
                if cfg.can_edit or cfg.can_delete:
                    act_btns = []
                    if cfg.can_edit:
                        act_btns.append(
                            f'<a class="adm-btn adm-btn-sm adm-btn-alt" href="{html.escape(self._url(f"/{model}/{pk_val}/edit"))}">Edit</a>'
                        )
                    if cfg.can_delete:
                        act_btns.append(
                            f'<form method="POST" action="{html.escape(self._url(f"/{model}/{pk_val}/delete"))}" '
                            f'onsubmit="return confirm(\'Delete {html.escape(cfg.label)} #{html.escape(str(pk_val))}?\');" style="margin:0;">'
                            f'<input type="hidden" name="csrf_token" value="{html.escape(csrf)}">'
                            f'<button type="submit" class="adm-btn adm-btn-sm adm-btn-danger">Delete</button></form>'
                        )
                    tds.append(f'<td><div class="adm-actions">{"".join(act_btns)}</div></td>')
                trs.append(f"<tr>{''.join(tds)}</tr>")

            table_html = (
                f'<div class="adm-table-wrap"><table class="adm-table">'
                f'<thead><tr>{"".join(ths)}</tr></thead>'
                f'<tbody>{"".join(trs)}</tbody>'
                f'</table></div>'
                if trs
                else '<div class="adm-empty">No records found.</div>'
            )

            pag_btns = []
            if page > 1:
                pag_btns.append(
                    f'<a class="adm-btn adm-btn-sm adm-btn-alt" href="{html.escape(self._url(f"/{model}") + _qs(page=page - 1))}">&laquo; Prev</a>'
                )
            if page < total_pages:
                pag_btns.append(
                    f'<a class="adm-btn adm-btn-sm adm-btn-alt" href="{html.escape(self._url(f"/{model}") + _qs(page=page + 1))}">Next &raquo;</a>'
                )
            pagination_html = (
                f'<div class="adm-pagination">'
                f'  <span>Showing {len(rows)} of {total} record{"s" if total != 1 else ""} (page {page} of {total_pages})</span>'
                f'  <div class="adm-actions">{"".join(pag_btns)}</div>'
                f'</div>'
            )

            header_btns = []
            if cfg.can_create:
                header_btns.append(
                    f'<a class="adm-btn adm-btn-success" href="{html.escape(self._url(f"/{model}/new"))}">+ New {html.escape(cfg.label)}</a>'
                )
            if cfg.can_export:
                exp_q = ("?" + urlencode({"q": q})) if q else ""
                header_btns.append(
                    f'<a class="adm-btn adm-btn-alt" href="{html.escape(self._url(f"/{model}/export.csv") + exp_q)}">Export CSV</a>'
                )
                header_btns.append(
                    f'<a class="adm-btn adm-btn-alt" href="{html.escape(self._url(f"/{model}/export.json") + exp_q)}">Export JSON</a>'
                )

            reset_link = (
                f'<a class="adm-btn adm-btn-alt" href="{html.escape(self._url(f"/{model}"))}">Reset</a>'
                if q
                else ""
            )

            body = (
                f'<div class="adm-card">'
                f'  <div class="adm-header-row">'
                f'    <div><h1>{html.escape(cfg.label)}</h1>'
                f'    <p class="adm-subtitle">Table <code>{html.escape(cfg.model.__table__)}</code> &bull; {total} total</p></div>'
                f'    <div class="adm-actions">{"".join(header_btns)}</div>'
                f'  </div>'
                f'  <div class="adm-toolbar">'
                f'    <form class="adm-search-form" method="GET" action="{html.escape(self._url(f"/{model}"))}">'
                f'      <input type="search" name="q" value="{html.escape(q)}" placeholder="Search {html.escape(cfg.label)}...">'
                f'      <button type="submit" class="adm-btn">Search</button>'
                f'      {reset_link}'
                f'    </form>'
                f'  </div>'
                f'  {table_html}'
                f'  {pagination_html}'
                f'</div>'
            )
            flashes_html = await self._render_flashes(app)
            return self._layout(
                cfg.label,
                body,
                user=user,
                breadcrumbs=[("Dashboard", self._url()), (cfg.label, None)],
                flashes_html=flashes_html,
            )

        return self


def mount_admin(
    app: Any,
    *,
    models: Sequence[Type[OxiModel]] = (),
    db: OxiDB | None = None,
    prefix: str = "/admin",
    title: str = "Oxi Admin",
    roles: Iterable[str] | None = ("admin",),
    require_login: bool = True,
    require_all_roles: bool = False,
    login_url: str = "/login",
    forbidden_url: str = "/",
    home_url: str = "/",
    per_page: int = 20,
    custom_css: str = "",
    on_access: Callable[[Any, Any], Any] | None = None,
) -> OxiAdmin:
    """Create, populate, and mount an :class:`OxiAdmin` instance on ``app``.

    By default, access is restricted to authenticated users with the ``"admin"``
    role. Pass ``roles=None, require_login=False`` for open access.

    Example:
        .. code-block:: python

            from oxi.admin import mount_admin

            mount_admin(app, models=[Note, Contact], prefix="/admin", login_url="/auth")
    """
    admin = OxiAdmin(
        title=title,
        prefix=prefix,
        roles=roles,
        require_login=require_login,
        require_all_roles=require_all_roles,
        login_url=login_url,
        forbidden_url=forbidden_url,
        home_url=home_url,
        per_page=per_page,
        custom_css=custom_css,
        on_access=on_access,
    )
    if db is not None:
        admin.register_db(db)
    for m in models:
        admin.register(m)
    admin.mount(app)
    return admin
