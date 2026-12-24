# -*- coding: utf-8 -*-
"""VisualOxi — Browser-based drag-and-drop web form designer for Oxi.

A Visual Basic-inspired, zero-dependency form studio served directly by Oxi:

* **Controls Palette**: drag-and-drop (or click-to-add) text, email, password,
  number, decimal, textarea, date, datetime, file upload, dropdown, checkbox,
  radio group, heading, note, divider, and submit/reset buttons.
* **Interactive Canvas**: live 1-column or 2-column responsive layout with
  drag-and-drop reordering, up/down/duplicate/delete controls, and undo/redo.
* **Property Inspector**: live editing of field name, label, placeholder,
  default value, choices, validation constraints, help text, and column span.
* **OxiModel Bridge**: import any :class:`~oxi.model.OxiModel` schema straight
  onto the canvas, and generate clean **HTML5 / TemplateLight**,
  **OxiModel Python**, **OxiApp ASGI Routes**, and **`.oxiform.json`** specs.
* **Mountable or Standalone**: mount inside any :class:`~oxi.oxiapp.OxiApp` via
  :func:`mount_visualform`, or launch locally with the ``visualoxi`` CLI.
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import threading
import time
import webbrowser
from pathlib import Path
from typing import Any, Sequence, Type

try:
    from .model import OxiModel
except ImportError:
    from model import OxiModel  # type: ignore[no-redef]


_SAFE_NAME_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_IDENT_CLEAN_RE = re.compile(r"[^A-Za-z0-9_]+")

INPUT_CONTROL_TYPES = frozenset({
    "text",
    "email",
    "password",
    "oxi-password",
    "number",
    "float",
    "textarea",
    "date",
    "datetime",
    "select",
    "checkbox",
    "radio",
    "file",
})


def _safe_slug(name: str, default: str = "my_form") -> str:
    cleaned = _IDENT_CLEAN_RE.sub("_", str(name or "").strip()).strip("_").lower()
    if not cleaned or cleaned[0].isdigit():
        cleaned = f"form_{cleaned}" if cleaned else default
    return cleaned[:64]


def _pascal_case(name: str, default: str = "MyForm") -> str:
    parts = [p for p in _IDENT_CLEAN_RE.split(str(name or "")) if p]
    if not parts:
        return default
    out = "".join(p[:1].upper() + p[1:] for p in parts)
    if out[0].isdigit():
        out = f"Form{out}"
    return out


def model_to_form_spec(model_cls: Type[OxiModel]) -> dict[str, Any]:
    """Convert an :class:`~oxi.model.OxiModel` subclass into a VisualOxi form spec."""
    schema = model_cls.schema()
    controls: list[dict[str, Any]] = []
    idx = 1
    for f in schema.get("fields", []):
        if f.get("primary_key") and f.get("auto_increment"):
            continue
        if not f.get("editable", True):
            continue
        ft = f.get("field_type", "text")
        ctrl_type = ft
        if ft == "int":
            ctrl_type = "number"
        elif ft == "bool":
            ctrl_type = "checkbox"
        elif ft not in INPUT_CONTROL_TYPES:
            ctrl_type = "text"

        ctrl: dict[str, Any] = {
            "id": f"ctrl_{idx}",
            "type": ctrl_type,
            "name": f["name"],
            "label": f.get("label") or f["name"].replace("_", " ").title(),
            "placeholder": f.get("placeholder") or "",
            "default": "" if f.get("default") is None else str(f.get("default")),
            "help_text": f.get("help_text") or "",
            "required": bool(f.get("required", False)),
            "col_span": 2 if ctrl_type == "textarea" else 1,
        }
        if f.get("choices"):
            ctrl["options"] = [str(c) for c in f["choices"]]
        if f.get("min_value") is not None:
            ctrl["min"] = f["min_value"]
        if f.get("max_value") is not None:
            ctrl["max"] = f["max_value"]
        if f.get("max_length") is not None:
            ctrl["max_length"] = f["max_length"]
        controls.append(ctrl)
        idx += 1

    controls.append({
        "id": f"ctrl_{idx}",
        "type": "submit",
        "name": "submit_btn",
        "label": f"Save {schema['model']}",
        "button_style": "primary",
        "col_span": 2,
    })

    slug = _safe_slug(schema["table"] or schema["model"])
    return {
        "name": slug,
        "title": f"{schema['model']} Form",
        "action": f"/{slug}/submit",
        "method": "POST",
        "columns": 2,
        "csrf": True,
        "controls": controls,
    }


def generate_html(spec: dict[str, Any]) -> str:
    """Generate clean, mobile-first HTML5 / TemplateLight markup from a form spec."""
    title = html.escape(str(spec.get("title") or "Untitled Form"))
    action = html.escape(str(spec.get("action") or "/submit"))
    method = str(spec.get("method") or "POST").upper()
    if method not in ("GET", "POST"):
        method = "POST"
    columns = 2 if int(spec.get("columns", 1) or 1) == 2 else 1
    use_csrf = bool(spec.get("csrf", True)) and method == "POST"
    controls = spec.get("controls") or []
    has_file = any(c.get("type") == "file" for c in controls)
    has_oxi_pw = any(c.get("type") == "oxi-password" for c in controls)
    has_table = any(c.get("type") == "table" for c in controls)
    has_editable_table = any(c.get("type") == "table" and str(c.get("mode") or "display") == "editable" for c in controls)
    enctype = ' enctype="multipart/form-data"' if has_file else ""

    lines: list[str] = [
        "<!DOCTYPE html>",
        '<html lang="en">',
        "<head>",
        '    <meta charset="UTF-8">',
        '    <meta name="viewport" content="width=device-width, initial-scale=1.0">',
        f"    <title>{title}</title>",
    ]
    if has_oxi_pw:
        lines.append('    <script src="/js/oxi-password.js" defer></script>')
    lines.extend([
        "    <style>",
        "        * { box-sizing: border-box; }",
        "        body { margin: 0; font-family: system-ui, -apple-system, sans-serif; background: #f4f6f9; color: #1f2937; padding: 1.25rem; }",
        "        .vf-card { max-width: 720px; margin: 0 auto; background: #fff; border: 1px solid #e5e7eb; border-radius: 12px; padding: 1.5rem; box-shadow: 0 2px 8px rgba(0,0,0,0.05); }",
        "        .vf-card h1 { margin: 0 0 1rem; font-size: 1.45rem; color: #1e293b; }",
        f"        .vf-grid {{ display: grid; grid-template-columns: 1fr; gap: 1rem; }}",
    ])
    if columns == 2:
        lines.append("        @media (min-width: 640px) { .vf-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); } .vf-span-2 { grid-column: span 2; } }")
    lines.extend([
        "        .vf-field label { display: block; font-weight: 600; margin-bottom: 0.35rem; font-size: 0.93rem; }",
        "        .vf-field input, .vf-field select, .vf-field textarea { width: 100%; min-height: 42px; padding: 0.5rem 0.75rem; border: 1px solid #cbd5e1; border-radius: 7px; font-size: 0.95rem; font-family: inherit; }",
        "        .vf-field textarea { min-height: 100px; resize: vertical; }",
        "        .vf-check { display: inline-flex; align-items: center; gap: 0.5rem; font-weight: 600; cursor: pointer; }",
        "        .vf-check input { width: 18px; height: 18px; margin: 0; }",
        "        .vf-help { font-size: 0.82rem; color: #6b7280; margin-top: 0.25rem; }",
        "        .vf-btn { display: inline-flex; align-items: center; justify-content: center; min-height: 42px; padding: 0.5rem 1.15rem; border-radius: 7px; border: none; font-size: 0.95rem; font-weight: 600; cursor: pointer; color: #fff; background: #007acc; }",
        "        .vf-btn-success { background: #16a34a; } .vf-btn-secondary { background: #64748b; } .vf-btn-danger { background: #dc2626; }",
        "        hr.vf-hr { border: none; border-top: 1px solid #e5e7eb; margin: 0.25rem 0; }",
    ])
    if has_table:
        lines.extend([
            "        .vf-table-wrap { width: 100%; overflow-x: auto; border: 1px solid #e5e7eb; border-radius: 8px; }",
            "        table.vf-table { width: 100%; border-collapse: collapse; font-size: 0.92rem; background: #fff; }",
            "        table.vf-table th, table.vf-table td { text-align: left; padding: 0.55rem 0.7rem; border-bottom: 1px solid #e5e7eb; }",
            "        table.vf-table th { background: #f8fafc; font-weight: 700; color: #1e293b; white-space: nowrap; }",
            "        table.vf-table.vf-striped tbody tr:nth-child(even) { background: #f8fafc; }",
            "        table.vf-table.vf-bordered th, table.vf-table.vf-bordered td { border: 1px solid #e5e7eb; }",
            "        table.vf-table input { min-height: 34px; padding: 0.3rem 0.5rem; font-size: 0.88rem; }",
            "        .vf-grid-bar { display: flex; justify-content: space-between; align-items: center; margin-bottom: 0.45rem; gap: 0.5rem; }",
            "        .vf-btn-sm { min-height: 32px; padding: 0.25rem 0.65rem; font-size: 0.82rem; }",
        ])
    lines.extend([
        "    </style>",
        "</head>",
        "<body>",
        '    <main class="vf-card">',
        f"        <h1>{title}</h1>",
        f'        <form method="{method}" action="{action}"{enctype}>',
    ])
    if use_csrf:
        lines.append('            <input type="hidden" name="csrf_token" value="{{ csrf_token }}">')
    lines.append('            <div class="vf-grid">')

    for c in controls:
        ctype = str(c.get("type") or "text")
        cname = html.escape(_safe_slug(c.get("name") or "field"))
        clabel = html.escape(str(c.get("label") or ""))
        cph = html.escape(str(c.get("placeholder") or ""))
        cdef = html.escape(str(c.get("default") or ""))
        chelp = html.escape(str(c.get("help_text") or ""))
        req = " required" if c.get("required") else ""
        span_cls = " vf-span-2" if int(c.get("col_span", 1) or 1) >= 2 else ""
        help_html = f'<div class="vf-help">{chelp}</div>' if chelp else ""

        if ctype == "heading":
            lines.append(f'                <div class="vf-field{span_cls}"><h2 style="margin:0.25rem 0 0;font-size:1.15rem;">{clabel}</h2></div>')
        elif ctype == "image":
            src = html.escape(str(c.get("src") or "/img/oxi_logo.png"))
            alt = html.escape(str(c.get("alt") or clabel or "Image"))
            width = html.escape(str(c.get("width") or "140px"))
            align = str(c.get("align") or "center").lower()
            if align not in ("left", "center", "right"):
                align = "center"
            shape = str(c.get("shape") or "rounded").lower()
            radius = "50%" if shape == "circle" else ("0" if shape == "square" else "10px")
            cap_html = f'<figcaption style="font-size:0.84rem;color:#6b7280;margin-top:0.35rem;">{clabel}</figcaption>' if clabel else ""
            lines.append(
                f'                <div class="vf-field{span_cls}">'
                f'<figure style="margin:0;text-align:{align};">'
                f'<img src="{src}" alt="{alt}" style="max-width:100%;width:{width};height:auto;border-radius:{radius};display:inline-block;">'
                f'{cap_html}</figure></div>'
            )
        elif ctype == "note":
            lines.append(f'                <div class="vf-field{span_cls}"><p style="margin:0;color:#4b5563;">{clabel or chelp}</p></div>')
        elif ctype == "divider":
            lines.append(f'                <div class="vf-field vf-span-2"><hr class="vf-hr"></div>')
        elif ctype in ("submit", "reset"):
            style = str(c.get("button_style") or ("primary" if ctype == "submit" else "secondary"))
            btn_cls = "vf-btn" if style == "primary" else f"vf-btn vf-btn-{html.escape(style)}"
            lines.append(f'                <div class="vf-field{span_cls}"><button type="{ctype}" class="{btn_cls}">{clabel or ctype.title()}</button></div>')
        elif ctype == "checkbox":
            checked = " checked" if str(c.get("default", "")).lower() in ("1", "true", "yes", "on") else ""
            lines.append(
                f'                <div class="vf-field{span_cls}">'
                f'<label class="vf-check"><input type="checkbox" name="{cname}" value="1"{checked}{req}><span>{clabel}</span></label>'
                f'{help_html}</div>'
            )
        elif ctype == "textarea":
            ph_a = f' placeholder="{cph}"' if cph else ""
            ml_a = f' maxlength="{int(c["max_length"])}"' if c.get("max_length") not in (None, "") else ""
            lines.append(
                f'                <div class="vf-field{span_cls}">'
                f'<label for="f_{cname}">{clabel}</label>'
                f'<textarea id="f_{cname}" name="{cname}"{ph_a}{ml_a}{req}>{cdef}</textarea>'
                f'{help_html}</div>'
            )
        elif ctype == "select":
            opts = c.get("options") or ["Option 1", "Option 2"]
            opt_tags = "".join(
                f'<option value="{html.escape(str(o))}"{" selected" if str(o) == str(c.get("default", "")) else ""}>{html.escape(str(o))}</option>'
                for o in opts
            )
            lines.append(
                f'                <div class="vf-field{span_cls}">'
                f'<label for="f_{cname}">{clabel}</label>'
                f'<select id="f_{cname}" name="{cname}"{req}>{opt_tags}</select>'
                f'{help_html}</div>'
            )
        elif ctype == "radio":
            opts = c.get("options") or ["Option 1", "Option 2"]
            radios = " ".join(
                f'<label class="vf-check" style="margin-right:0.9rem;"><input type="radio" name="{cname}" value="{html.escape(str(o))}"{" checked" if str(o) == str(c.get("default", "")) else ""}{req}><span>{html.escape(str(o))}</span></label>'
                for o in opts
            )
            lines.append(
                f'                <div class="vf-field{span_cls}">'
                f'<label>{clabel}</label><div>{radios}</div>{help_html}</div>'
            )
        elif ctype == "oxi-password":
            attrs: list[str] = []
            if c.get("max_length") not in (None, ""):
                attrs.append(f'maxlength="{int(c["max_length"])}"')
            if cph:
                attrs.append(f'placeholder="{cph}"')
            if req:
                attrs.append("required")
            attr_str = (" " + " ".join(attrs)) if attrs else ""
            lines.append(
                f'                <div class="vf-field{span_cls}">'
                f'<label for="f_{cname}">{clabel}</label>'
                f'<oxi-password id="f_{cname}" name="{cname}"{attr_str}></oxi-password>'
                f'{help_html}</div>'
            )
        elif ctype == "table":
            cols = [str(x).strip() for x in (c.get("columns") or ["Name", "Category", "Status"]) if str(x).strip()]
            if not cols:
                cols = ["Name", "Value"]
            tmode = str(c.get("mode") or "display").lower()
            tclasses = ["vf-table"]
            if c.get("striped", True):
                tclasses.append("vf-striped")
            if c.get("bordered", True):
                tclasses.append("vf-bordered")
            tcls_str = " ".join(tclasses)
            col_slugs = [_safe_slug(col, f"col_{i+1}") for i, col in enumerate(cols)]
            if tmode == "editable":
                th_html = "".join(f"<th>{html.escape(col)}</th>" for col in cols) + '<th style="width:44px;"></th>'
                cols_attr = html.escape(json.dumps(col_slugs))
                lines.append(
                    f'                <div class="vf-field{span_cls}">'
                    f'<div class="vf-grid-bar"><label style="margin:0;">{clabel or "Data Grid"}</label>'
                    f'<button type="button" class="vf-btn vf-btn-success vf-btn-sm" onclick="vfGridAdd(\'{cname}\')">+ Add Row</button></div>'
                    f'<input type="hidden" name="{cname}" id="f_{cname}_json" value="[]">'
                    f'<div class="vf-table-wrap"><table class="{tcls_str}" id="vf_grid_{cname}" data-cols="{cols_attr}">'
                    f'<thead><tr>{th_html}</tr></thead>'
                    f'<tbody></tbody></table></div>'
                    f'{help_html}</div>'
                )
            else:
                show_act = bool(c.get("show_actions", False))
                th_html = "".join(f"<th>{html.escape(col)}</th>" for col in cols)
                if show_act:
                    th_html += "<th>Actions</th>"
                td_html = "".join(f"<td>{{{{ row['{cs}'] }}}}</td>" for cs in col_slugs)
                if show_act:
                    td_html += '<td><a href="#">Edit</a> &middot; <a href="#">Delete</a></td>'
                lines.append(
                    f'                <div class="vf-field{span_cls}">'
                    f'<label>{clabel or "Data Grid"}</label>'
                    f'<div class="vf-table-wrap"><table class="{tcls_str}">'
                    f'<thead><tr>{th_html}</tr></thead>'
                    f'<tbody>'
                    f'{{% for row in {cname}_rows %}}'
                    f'<tr>{td_html}</tr>'
                    f'{{% endfor %}}'
                    f'</tbody></table></div>'
                    f'{help_html}</div>'
                )
        else:
            html_type = "number" if ctype in ("number", "float") else ("datetime-local" if ctype == "datetime" else ctype)
            attrs: list[str] = []
            if ctype == "number":
                attrs.append('step="1"')
            elif ctype == "float":
                attrs.append('step="any"')
            if c.get("min") not in (None, ""):
                attrs.append(f'min="{html.escape(str(c["min"]))}"')
            if c.get("max") not in (None, ""):
                attrs.append(f'max="{html.escape(str(c["max"]))}"')
            if c.get("max_length") not in (None, "") and html_type in ("text", "email", "password"):
                attrs.append(f'maxlength="{int(c["max_length"])}"')
            if cph and html_type not in ("file", "date", "datetime-local"):
                attrs.append(f'placeholder="{cph}"')
            if cdef and html_type not in ("file", "password"):
                attrs.append(f'value="{cdef}"')
            if req:
                attrs.append("required")
            attr_str = (" " + " ".join(attrs)) if attrs else ""
            lines.append(
                f'                <div class="vf-field{span_cls}">'
                f'<label for="f_{cname}">{clabel}</label>'
                f'<input id="f_{cname}" name="{cname}" type="{html.escape(html_type)}"{attr_str}>'
                f'{help_html}</div>'
            )

    lines.extend([
        "            </div>",
        "        </form>",
        "    </main>",
    ])
    if has_editable_table:
        lines.extend([
            "    <script>",
            "    function vfGridSync(name) {",
            "        const tbl = document.getElementById('vf_grid_' + name);",
            "        const hid = document.getElementById('f_' + name + '_json');",
            "        if (!tbl || !hid) return;",
            "        const cols = JSON.parse(tbl.dataset.cols || '[]');",
            "        const rows = [];",
            "        tbl.querySelectorAll('tbody tr').forEach(tr => {",
            "            const obj = {};",
            "            const inps = tr.querySelectorAll('input');",
            "            cols.forEach((c, i) => { obj[c] = inps[i] ? inps[i].value : ''; });",
            "            rows.push(obj);",
            "        });",
            "        hid.value = JSON.stringify(rows);",
            "    }",
            "    function vfGridAdd(name) {",
            "        const tbl = document.getElementById('vf_grid_' + name);",
            "        if (!tbl) return;",
            "        const cols = JSON.parse(tbl.dataset.cols || '[]');",
            "        const tr = document.createElement('tr');",
            "        cols.forEach(c => {",
            "            const td = document.createElement('td');",
            "            const inp = document.createElement('input');",
            "            inp.type = 'text'; inp.placeholder = c;",
            "            inp.addEventListener('input', () => vfGridSync(name));",
            "            td.appendChild(inp); tr.appendChild(td);",
            "        });",
            "        const tdDel = document.createElement('td');",
            "        const btn = document.createElement('button');",
            "        btn.type = 'button'; btn.className = 'vf-btn vf-btn-danger vf-btn-sm'; btn.textContent = '✕';",
            "        btn.onclick = () => { tr.remove(); vfGridSync(name); };",
            "        tdDel.appendChild(btn); tr.appendChild(tdDel);",
            "        tbl.querySelector('tbody').appendChild(tr);",
            "        vfGridSync(name);",
            "    }",
            "    document.querySelectorAll('table[id^=\"vf_grid_\"]').forEach(t => {",
            "        vfGridAdd(t.id.replace('vf_grid_', ''));",
            "    });",
            "    </script>",
        ])
    lines.extend([
        "</body>",
        "</html>",
    ])
    return "\n".join(lines)


def generate_oxi_model(spec: dict[str, Any]) -> str:
    """Generate an :class:`~oxi.model.OxiModel` Python class matching the form spec."""
    slug = _safe_slug(spec.get("name") or spec.get("title") or "my_form")
    cls_name = _pascal_case(slug)
    lines = [
        "from oxi.model import OxiDB, OxiModel, Field",
        "",
        'db = OxiDB("data/app.sqlite")',
        "",
        "",
        f"class {cls_name}(OxiModel):",
        "    __db__ = db",
        f'    __table__ = "{slug}s"',
        "",
        "    id: int = Field(primary_key=True, auto_increment=True)",
    ]

    seen: set[str] = {"id"}
    for c in spec.get("controls") or []:
        ctype = str(c.get("type") or "")
        is_editable_table = ctype == "table" and str(c.get("mode") or "display").lower() == "editable"
        if ctype not in INPUT_CONTROL_TYPES and not is_editable_table:
            continue
        fname = _safe_slug(c.get("name") or "field")
        if fname in seen:
            continue
        seen.add(fname)

        py_type = "str"
        kwargs: list[str] = []
        if is_editable_table:
            kwargs.append('field_type="textarea"')
            kwargs.append('default="[]"')
        elif ctype == "number":
            py_type = "int"
        elif ctype == "float":
            py_type = "float"
        elif ctype == "checkbox":
            py_type = "bool"
            kwargs.append(f"default={str(c.get('default', '')).lower() in ('1', 'true', 'yes', 'on')}")
        elif ctype in ("textarea", "email", "password", "date", "datetime", "file"):
            kwargs.append(f'field_type="{ctype}"')
        elif ctype == "oxi-password":
            kwargs.append('field_type="password"')

        if c.get("required"):
            kwargs.append("required=True")
        if c.get("label"):
            kwargs.append(f"label={c['label']!r}")
        if c.get("placeholder"):
            kwargs.append(f"placeholder={c['placeholder']!r}")
        if c.get("help_text"):
            kwargs.append(f"help_text={c['help_text']!r}")
        if ctype in ("select", "radio") and c.get("options"):
            kwargs.append(f"choices={[str(o) for o in c['options']]!r}")
        if c.get("min") not in (None, ""):
            kwargs.append(f"min_value={c['min']}")
        if c.get("max") not in (None, ""):
            kwargs.append(f"max_value={c['max']}")
        if c.get("max_length") not in (None, ""):
            kwargs.append(f"max_length={int(c['max_length'])}")

        lines.append(f"    {fname}: {py_type} = Field({', '.join(kwargs)})")

    lines.append('    created_at: str = Field(field_type="datetime", auto_now_add=True, editable=False)')
    return "\n".join(lines)


def generate_oxi_routes(spec: dict[str, Any]) -> str:
    """Generate ready-to-use :class:`~oxi.oxiapp.OxiApp` routes for the form spec."""
    slug = _safe_slug(spec.get("name") or spec.get("title") or "my_form")
    cls_name = _pascal_case(slug)
    action = str(spec.get("action") or f"/{slug}/submit")
    use_csrf = bool(spec.get("csrf", True))

    csrf_dec = f'@app.csrf_protect(redirect_to="/{slug}", failure_msg="Invalid CSRF token.")\n' if use_csrf else ""
    display_tables = [
        _safe_slug(c.get("name") or "grid")
        for c in (spec.get("controls") or [])
        if c.get("type") == "table" and str(c.get("mode") or "display").lower() != "editable"
    ]
    extra_ctx = "".join(f"\n        {t}_rows=[]," for t in display_tables)
    return f"""from oxi.oxiapp import OxiApp
from oxi.model import ValidationError
# Import {cls_name} from your models module

app = OxiApp("{cls_name} App")


@app.get("/{slug}")
async def {slug}_form():
    return app.render(
        "{slug}.html",
        csrf_token=app.session.get("csrf_token", ""),{extra_ctx}
    )


@app.post("{action}")
{csrf_dec}async def {slug}_submit():
    try:
        cleaned = {cls_name}.from_form(app.form)
        await {cls_name}.create(**cleaned)
        await app.flash("{cls_name} saved successfully!", "success")
    except ValidationError as exc:
        await app.flash("; ".join(exc.errors.values()), "error")
    await app.redirect("/{slug}")
    return b""
"""


# ---------------------------------------------------------------------------
# VisualOxi Browser IDE (Self-Contained HTML / CSS / JS)
# ---------------------------------------------------------------------------

def _render_studio_html(
    *,
    title: str,
    prefix: str,
    home_url: str,
    allow_save: bool,
    model_names: list[str],
) -> str:
    cfg_json = json.dumps({
        "prefix": prefix,
        "allowSave": allow_save,
        "models": model_names,
    })
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{html.escape(title)}</title>
<style>
:root {{
    --vo-bg: #eef2f6;
    --vo-surface: #ffffff;
    --vo-dark: #0f172a;
    --vo-dark-2: #1e293b;
    --vo-border: #dbe3ec;
    --vo-text: #1e293b;
    --vo-muted: #64748b;
    --vo-primary: #007acc;
    --vo-primary-dark: #005fa3;
    --vo-success: #16a34a;
    --vo-danger: #dc2626;
    --vo-select: #e0f2fe;
}}
*, *::before, *::after {{ box-sizing: border-box; }}
body {{
    margin: 0;
    font-family: system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
    background: var(--vo-bg);
    color: var(--vo-text);
    height: 100vh;
    display: flex;
    flex-direction: column;
    overflow: hidden;
}}
.vo-topbar {{
    background: var(--vo-dark);
    color: #fff;
    padding: 0.55rem 0.9rem;
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 0.5rem;
    border-bottom: 1px solid #334155;
    flex-shrink: 0;
}}
.vo-brand {{
    font-weight: 800;
    font-size: 1.05rem;
    letter-spacing: 0.01em;
    display: inline-flex;
    align-items: center;
    gap: 0.45rem;
}}
.vo-brand-badge {{
    background: var(--vo-primary);
    color: #fff;
    font-size: 0.7rem;
    padding: 0.12rem 0.45rem;
    border-radius: 999px;
    font-weight: 700;
    text-transform: uppercase;
}}
.vo-toolbar {{
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0.4rem;
}}
.vo-btn {{
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 0.3rem;
    padding: 0.38rem 0.72rem;
    border-radius: 6px;
    border: 1px solid #334155;
    background: var(--vo-dark-2);
    color: #f1f5f9;
    font-size: 0.84rem;
    font-weight: 600;
    cursor: pointer;
    text-decoration: none;
}}
.vo-btn:hover {{ background: #334155; }}
.vo-btn-primary {{ background: var(--vo-primary); border-color: var(--vo-primary); color: #fff; }}
.vo-btn-primary:hover {{ background: var(--vo-primary-dark); }}
.vo-btn-success {{ background: var(--vo-success); border-color: var(--vo-success); color: #fff; }}
.vo-btn-success:hover {{ background: #15803d; }}
.vo-btn-danger {{ background: var(--vo-danger); border-color: var(--vo-danger); color: #fff; }}
.vo-btn-light {{ background: #f1f5f9; border-color: var(--vo-border); color: var(--vo-text); }}
.vo-btn-light:hover {{ background: #e2e8f0; }}
.vo-select-top {{
    background: var(--vo-dark-2);
    color: #f1f5f9;
    border: 1px solid #334155;
    border-radius: 6px;
    padding: 0.36rem 0.55rem;
    font-size: 0.84rem;
}}
.vo-workspace {{
    flex: 1;
    min-height: 0;
    display: grid;
    grid-template-columns: 230px minmax(0, 1fr) 300px;
    overflow: hidden;
}}
@media (max-width: 960px) {{
    body {{ height: auto; overflow: auto; }}
    .vo-workspace {{ grid-template-columns: 1fr; overflow: visible; }}
}}
.vo-pane {{
    background: var(--vo-surface);
    border-right: 1px solid var(--vo-border);
    display: flex;
    flex-direction: column;
    min-height: 0;
    overflow: hidden;
}}
.vo-pane:last-child {{ border-right: none; border-left: 1px solid var(--vo-border); }}
.vo-pane-hdr {{
    padding: 0.65rem 0.85rem;
    font-size: 0.78rem;
    font-weight: 800;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    color: var(--vo-muted);
    background: #f8fafc;
    border-bottom: 1px solid var(--vo-border);
    display: flex;
    align-items: center;
    justify-content: space-between;
}}
.vo-pane-body {{
    padding: 0.75rem;
    overflow-y: auto;
    flex: 1;
}}
.vo-palette-group {{
    font-size: 0.72rem;
    font-weight: 700;
    text-transform: uppercase;
    color: var(--vo-muted);
    margin: 0.7rem 0 0.35rem;
    letter-spacing: 0.05em;
}}
.vo-palette-group:first-child {{ margin-top: 0; }}
.vo-palette-item {{
    display: flex;
    align-items: center;
    gap: 0.5rem;
    padding: 0.48rem 0.65rem;
    margin-bottom: 0.35rem;
    border: 1px solid var(--vo-border);
    border-radius: 7px;
    background: #fff;
    font-size: 0.86rem;
    font-weight: 600;
    cursor: grab;
    user-select: none;
    transition: border-color 0.12s, background 0.12s, transform 0.08s;
}}
.vo-palette-item:hover {{
    border-color: var(--vo-primary);
    background: #f0f9ff;
}}
.vo-palette-item:active {{ cursor: grabbing; transform: scale(0.98); }}
.vo-canvas-wrap {{
    background: var(--vo-bg);
    overflow-y: auto;
    padding: 1.25rem;
    display: flex;
    flex-direction: column;
    align-items: center;
}}
.vo-form-sheet {{
    width: 100%;
    max-width: 760px;
    background: #fff;
    border: 1px solid var(--vo-border);
    border-radius: 12px;
    padding: 1.35rem;
    box-shadow: 0 4px 16px rgba(15, 23, 42, 0.06);
}}
.vo-sheet-header {{
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    border-bottom: 1px solid var(--vo-border);
    padding-bottom: 0.7rem;
    margin-bottom: 1rem;
    gap: 0.5rem;
    flex-wrap: wrap;
}}
.vo-sheet-header h2 {{ margin: 0; font-size: 1.3rem; color: var(--vo-dark); }}
.vo-sheet-meta {{ font-size: 0.8rem; color: var(--vo-muted); font-family: ui-monospace, monospace; }}
.vo-canvas-grid {{
    display: grid;
    grid-template-columns: 1fr;
    gap: 0.75rem;
    min-height: 220px;
    padding: 0.35rem;
    border-radius: 8px;
    border: 2px dashed transparent;
    transition: border-color 0.15s, background 0.15s;
}}
.vo-canvas-grid.cols-2 {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
.vo-canvas-grid.drag-over {{
    border-color: var(--vo-primary);
    background: #f0f9ff;
}}
.vo-ctrl-box {{
    position: relative;
    border: 2px solid transparent;
    border-radius: 8px;
    padding: 0.65rem 0.75rem;
    background: #fafcff;
    cursor: pointer;
    transition: border-color 0.12s, background 0.12s;
}}
.vo-ctrl-box:hover {{ border-color: #93c5fd; }}
.vo-ctrl-box.selected {{
    border-color: var(--vo-primary);
    background: var(--vo-select);
}}
.vo-ctrl-box.span-2 {{ grid-column: 1 / -1; }}
.vo-ctrl-box.drop-before {{ box-shadow: inset 0 3px 0 0 var(--vo-primary); }}
.vo-ctrl-actions {{
    position: absolute;
    top: 4px;
    right: 6px;
    display: none;
    gap: 3px;
}}
.vo-ctrl-box.selected .vo-ctrl-actions,
.vo-ctrl-box:hover .vo-ctrl-actions {{ display: flex; }}
.vo-mini-btn {{
    border: 1px solid var(--vo-border);
    background: #fff;
    color: var(--vo-text);
    border-radius: 4px;
    font-size: 0.72rem;
    padding: 2px 6px;
    cursor: pointer;
    font-weight: 700;
}}
.vo-mini-btn:hover {{ background: #e2e8f0; }}
.vo-mini-btn.del:hover {{ background: var(--vo-danger); color: #fff; border-color: var(--vo-danger); }}
.vo-preview-lbl {{ display: block; font-weight: 600; font-size: 0.88rem; margin-bottom: 0.3rem; }}
.vo-preview-inp {{
    width: 100%;
    padding: 0.42rem 0.6rem;
    border: 1px solid #cbd5e1;
    border-radius: 6px;
    background: #fff;
    font-size: 0.88rem;
    color: var(--vo-text);
    pointer-events: none;
}}
.vo-empty-canvas {{
    grid-column: 1 / -1;
    text-align: center;
    padding: 3rem 1rem;
    color: var(--vo-muted);
    border: 2px dashed #cbd5e1;
    border-radius: 10px;
}}
.vo-prop-group {{ margin-bottom: 0.75rem; }}
.vo-prop-group label {{
    display: block;
    font-size: 0.78rem;
    font-weight: 700;
    color: var(--vo-muted);
    margin-bottom: 0.25rem;
}}
.vo-prop-group input[type="text"],
.vo-prop-group input[type="number"],
.vo-prop-group select,
.vo-prop-group textarea {{
    width: 100%;
    padding: 0.42rem 0.55rem;
    border: 1px solid #cbd5e1;
    border-radius: 6px;
    font-size: 0.86rem;
    font-family: inherit;
}}
.vo-prop-check {{
    display: flex;
    align-items: center;
    gap: 0.45rem;
    font-size: 0.86rem;
    font-weight: 600;
    cursor: pointer;
}}
.vo-tabs {{
    display: flex;
    gap: 0.25rem;
    border-bottom: 1px solid var(--vo-border);
    margin-bottom: 0.75rem;
}}
.vo-tab {{
    padding: 0.4rem 0.7rem;
    border: none;
    background: transparent;
    font-size: 0.82rem;
    font-weight: 700;
    color: var(--vo-muted);
    cursor: pointer;
    border-bottom: 2px solid transparent;
}}
.vo-tab.active {{ color: var(--vo-primary); border-bottom-color: var(--vo-primary); }}
.vo-modal-bg {{
    position: fixed;
    inset: 0;
    background: rgba(15, 23, 42, 0.58);
    display: none;
    align-items: center;
    justify-content: center;
    padding: 1rem;
    z-index: 50;
}}
.vo-modal-bg.open {{ display: flex; }}
.vo-modal {{
    background: #fff;
    border-radius: 12px;
    width: 100%;
    max-width: 860px;
    max-height: 88vh;
    display: flex;
    flex-direction: column;
    overflow: hidden;
    box-shadow: 0 20px 50px rgba(0, 0, 0, 0.28);
}}
.vo-modal-hdr {{
    padding: 0.85rem 1.1rem;
    background: var(--vo-dark);
    color: #fff;
    display: flex;
    align-items: center;
    justify-content: space-between;
}}
.vo-modal-body {{
    padding: 1rem 1.1rem;
    overflow-y: auto;
    flex: 1;
}}
.vo-code-box {{
    width: 100%;
    min-height: 360px;
    font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
    font-size: 0.84rem;
    background: #0f172a;
    color: #e2e8f0;
    border: none;
    border-radius: 8px;
    padding: 0.9rem;
    resize: vertical;
}}
.vo-toast {{
    position: fixed;
    bottom: 1rem;
    right: 1rem;
    background: var(--vo-dark);
    color: #fff;
    padding: 0.6rem 1rem;
    border-radius: 8px;
    font-size: 0.86rem;
    font-weight: 600;
    opacity: 0;
    pointer-events: none;
    transition: opacity 0.2s;
    z-index: 60;
}}
.vo-toast.show {{ opacity: 1; }}
</style>
</head>
<body>
<header class="vo-topbar">
    <div class="vo-brand">
        <span>VisualOxi</span>
        <span class="vo-brand-badge">Form Studio</span>
    </div>
    <div class="vo-toolbar">
        <select id="vo-model-import" class="vo-select-top" title="Import fields from an OxiModel" style="display:none;">
            <option value="">Import OxiModel…</option>
        </select>
        <button class="vo-btn" id="btn-undo" title="Undo">↩ Undo</button>
        <button class="vo-btn" id="btn-redo" title="Redo">↪ Redo</button>
        <button class="vo-btn" id="btn-load">📂 Load</button>
        <button class="vo-btn vo-btn-success" id="btn-save">💾 Save</button>
        <button class="vo-btn" id="btn-preview">👁 Preview</button>
        <button class="vo-btn vo-btn-primary" id="btn-export">&lt;/&gt; Export Code</button>
        <a class="vo-btn" href="{html.escape(home_url)}">Home</a>
    </div>
</header>

<div class="vo-workspace">
    <!-- Left Pane: Controls Palette -->
    <aside class="vo-pane">
        <div class="vo-pane-hdr"><span>Controls Palette</span><span>Drag or Click</span></div>
        <div class="vo-pane-body" id="vo-palette"></div>
    </aside>

    <!-- Center Pane: Interactive Form Canvas -->
    <section class="vo-canvas-wrap">
        <div class="vo-form-sheet">
            <div class="vo-sheet-header">
                <h2 id="canvas-title">Contact Form</h2>
                <span class="vo-sheet-meta" id="canvas-meta">POST /contact/submit</span>
            </div>
            <div class="vo-canvas-grid cols-2" id="vo-canvas"></div>
        </div>
    </section>

    <!-- Right Pane: Property Inspector -->
    <aside class="vo-pane">
        <div class="vo-pane-hdr"><span>Inspector</span></div>
        <div class="vo-pane-body">
            <div class="vo-tabs">
                <button class="vo-tab active" data-tab="control">Control</button>
                <button class="vo-tab" data-tab="form">Form Settings</button>
            </div>
            <div id="vo-inspector"></div>
        </div>
    </aside>
</div>

<!-- Export / Preview / Load Modal -->
<div class="vo-modal-bg" id="vo-modal-bg">
    <div class="vo-modal">
        <div class="vo-modal-hdr">
            <strong id="vo-modal-title">Export Code</strong>
            <button class="vo-btn" id="vo-modal-close">✕ Close</button>
        </div>
        <div class="vo-modal-body" id="vo-modal-body"></div>
    </div>
</div>

<div class="vo-toast" id="vo-toast"></div>
<input type="file" id="vo-file-upload" accept=".json,.oxiform.json" style="display:none;">

<script>
const VO_CFG = {cfg_json};

const PALETTE = [
    {{ group: "Inputs", items: [
        {{ type: "text", label: "Text Input", icon: "Aa" }},
        {{ type: "email", label: "Email", icon: "@" }},
        {{ type: "password", label: "Password", icon: "🔑" }},
        {{ type: "oxi-password", label: "Oxi Password (Eye)", icon: "👁" }},
        {{ type: "number", label: "Integer Number", icon: "#" }},
        {{ type: "float", label: "Decimal Number", icon: ".0" }},
        {{ type: "textarea", label: "Text Area", icon: "¶" }},
        {{ type: "date", label: "Date Picker", icon: "📅" }},
        {{ type: "datetime", label: "Date & Time", icon: "🕒" }},
        {{ type: "file", label: "File Upload", icon: "📎" }},
    ]}},
    {{ group: "Selection", items: [
        {{ type: "select", label: "Dropdown Select", icon: "▾" }},
        {{ type: "checkbox", label: "Checkbox", icon: "☑" }},
        {{ type: "radio", label: "Radio Group", icon: "◉" }},
    ]}},
    {{ group: "Layout & Actions", items: [
        {{ type: "table", label: "Data Grid (Table)", icon: "▦" }},
        {{ type: "image", label: "Image (<img>)", icon: "🖼" }},
        {{ type: "heading", label: "Section Heading", icon: "H" }},
        {{ type: "note", label: "Info Paragraph", icon: "ℹ" }},
        {{ type: "divider", label: "Divider Line", icon: "—" }},
        {{ type: "submit", label: "Submit Button", icon: "▶" }},
        {{ type: "reset", label: "Reset Button", icon: "↺" }},
    ]}},
];

let state = {{
    name: "contact_form",
    title: "Contact Form",
    action: "/contact/submit",
    method: "POST",
    columns: 2,
    csrf: true,
    controls: [
        {{ id: "ctrl_1", type: "text", name: "full_name", label: "Full Name", placeholder: "Ada Lovelace", default: "", help_text: "", required: true, col_span: 1 }},
        {{ id: "ctrl_2", type: "email", name: "email", label: "Email Address", placeholder: "ada@example.com", default: "", help_text: "", required: true, col_span: 1 }},
        {{ id: "ctrl_3", type: "select", name: "topic", label: "Topic", options: ["General", "Support", "Feedback"], default: "General", help_text: "", required: false, col_span: 1 }},
        {{ id: "ctrl_4", type: "checkbox", name: "subscribe", label: "Subscribe to updates", default: "true", help_text: "", required: false, col_span: 1 }},
        {{ id: "ctrl_5", type: "textarea", name: "message", label: "Message", placeholder: "How can we help?", default: "", help_text: "", required: true, col_span: 2 }},
        {{ id: "ctrl_6", type: "submit", name: "submit_btn", label: "Send Message", button_style: "primary", col_span: 2 }},
    ]
}};

let selectedId = "ctrl_1";
let inspectorTab = "control";
let undoStack = [];
let redoStack = [];
let nextId = 10;
let dragPayload = null;

function toast(msg) {{
    const el = document.getElementById("vo-toast");
    el.textContent = msg;
    el.classList.add("show");
    setTimeout(() => el.classList.remove("show"), 2400);
}}

function snapshot() {{
    undoStack.push(JSON.stringify(state));
    if (undoStack.length > 40) undoStack.shift();
    redoStack = [];
}}

function makeControl(type) {{
    const id = "ctrl_" + (nextId++);
    const base = {{
        id,
        type,
        name: type + "_" + nextId,
        label: type.charAt(0).toUpperCase() + type.slice(1),
        placeholder: "",
        default: "",
        help_text: "",
        required: false,
        col_span: (type === "textarea" || type === "table" || type === "image" || type === "heading" || type === "note" || type === "divider" || type === "submit") ? 2 : 1,
    }};
    if (type === "oxi-password") {{ base.name = "password_" + nextId; base.label = "Password"; base.placeholder = "Enter password"; }}
    if (type === "table") {{ base.name = "grid_" + nextId; base.label = "Data Grid"; base.mode = "display"; base.columns = ["Name", "Category", "Status"]; base.striped = true; base.bordered = true; base.show_actions = false; }}
    if (type === "image") {{ base.name = "image_" + nextId; base.label = ""; base.src = "/img/oxi_logo.png"; base.alt = "Oxi Logo"; base.width = "120px"; base.align = "center"; base.shape = "circle"; }}
    if (type === "select" || type === "radio") base.options = ["Option 1", "Option 2", "Option 3"];
    if (type === "submit") {{ base.label = "Submit"; base.button_style = "primary"; }}
    if (type === "reset") {{ base.label = "Reset"; base.button_style = "secondary"; }}
    if (type === "heading") base.label = "Section Title";
    if (type === "note") base.label = "Add helpful instructions here.";
    return base;
}}

function esc(s) {{
    return String(s ?? "").replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;").replace(/"/g,"&quot;");
}}

function renderPalette() {{
    const host = document.getElementById("vo-palette");
    host.innerHTML = "";
    PALETTE.forEach(grp => {{
        const h = document.createElement("div");
        h.className = "vo-palette-group";
        h.textContent = grp.group;
        host.appendChild(h);
        grp.items.forEach(item => {{
            const el = document.createElement("div");
            el.className = "vo-palette-item";
            el.draggable = true;
            el.innerHTML = `<span style="width:20px;text-align:center;">${{item.icon}}</span><span>${{esc(item.label)}}</span>`;
            el.addEventListener("dragstart", e => {{
                dragPayload = {{ kind: "new", type: item.type }};
                e.dataTransfer.setData("text/plain", item.type);
            }});
            el.addEventListener("click", () => {{
                snapshot();
                const c = makeControl(item.type);
                state.controls.push(c);
                selectedId = c.id;
                inspectorTab = "control";
                renderAll();
            }});
            host.appendChild(el);
        }});
    }});
}}

function renderControlPreview(c) {{
    const req = c.required ? ' <span style="color:#dc2626;">*</span>' : '';
    const help = c.help_text ? `<div style="font-size:0.78rem;color:#64748b;margin-top:0.2rem;">${{esc(c.help_text)}}</div>` : '';
    if (c.type === "heading") return `<h3 style="margin:0;font-size:1.1rem;">${{esc(c.label)}}</h3>`;
    if (c.type === "image") {{
        const rad = c.shape === "circle" ? "50%" : (c.shape === "square" ? "0" : "10px");
        const cap = c.label ? `<div style="font-size:0.78rem;color:#64748b;margin-top:0.25rem;">${{esc(c.label)}}</div>` : "";
        return `<div style="text-align:${{esc(c.align || "center")}};"><img src="${{esc(c.src || "/img/oxi_logo.png")}}" alt="${{esc(c.alt || "Image")}}" style="max-width:100%;width:${{esc(c.width || "120px")}};height:auto;border-radius:${{rad}};display:inline-block;">${{cap}}</div>`;
    }}
    if (c.type === "note") return `<p style="margin:0;color:#475569;font-size:0.9rem;">${{esc(c.label)}}</p>`;
    if (c.type === "divider") return `<hr style="border:none;border-top:1px solid #cbd5e1;margin:0.4rem 0;">`;
    if (c.type === "submit" || c.type === "reset") {{
        const bg = c.button_style === "success" ? "#16a34a" : c.button_style === "danger" ? "#dc2626" : c.button_style === "secondary" ? "#64748b" : "#007acc";
        return `<button type="button" class="vo-btn" style="background:${{bg}};border-color:${{bg}};pointer-events:none;">${{esc(c.label || c.type)}}</button>`;
    }}
    if (c.type === "checkbox") {{
        return `<label style="display:inline-flex;align-items:center;gap:0.45rem;font-weight:600;"><input type="checkbox" disabled ${{c.default === "true" || c.default === "1" ? "checked" : ""}}><span>${{esc(c.label)}}${{req}}</span></label>${{help}}`;
    }}
    if (c.type === "textarea") {{
        return `<span class="vo-preview-lbl">${{esc(c.label)}}${{req}}</span><textarea class="vo-preview-inp" rows="2" placeholder="${{esc(c.placeholder)}}" readonly>${{esc(c.default)}}</textarea>${{help}}`;
    }}
    if (c.type === "select") {{
        const opts = (c.options || []).map(o => `<option>${{esc(o)}}</option>`).join("");
        return `<span class="vo-preview-lbl">${{esc(c.label)}}${{req}}</span><select class="vo-preview-inp" disabled>${{opts}}</select>${{help}}`;
    }}
    if (c.type === "radio") {{
        const opts = (c.options || []).map(o => `<label style="margin-right:0.75rem;font-size:0.86rem;"><input type="radio" disabled> ${{esc(o)}}</label>`).join("");
        return `<span class="vo-preview-lbl">${{esc(c.label)}}${{req}}</span><div>${{opts}}</div>${{help}}`;
    }}
    if (c.type === "oxi-password") {{
        return `<span class="vo-preview-lbl">${{esc(c.label)}}${{req}}</span><div style="position:relative;display:flex;align-items:center;"><input class="vo-preview-inp" type="password" placeholder="${{esc(c.placeholder)}}" value="${{esc(c.default)}}" style="padding-right:2rem;" readonly><span style="position:absolute;right:0.5rem;color:#64748b;font-size:0.9rem;">👁</span></div>${{help}}`;
    }}
    if (c.type === "table") {{
        const cols = (c.columns && c.columns.length) ? c.columns : ["Name", "Category", "Status"];
        const isEdit = c.mode === "editable";
        const ths = cols.map(col => `<th style="padding:0.35rem 0.5rem;background:#f1f5f9;border:1px solid #cbd5e1;text-align:left;font-size:0.78rem;">${{esc(col)}}</th>`).join("")
            + (isEdit ? '<th style="width:28px;border:1px solid #cbd5e1;background:#f1f5f9;"></th>' : (c.show_actions ? '<th style="padding:0.35rem 0.5rem;background:#f1f5f9;border:1px solid #cbd5e1;font-size:0.78rem;">Actions</th>' : ''));
        const row1 = cols.map(col => `<td style="padding:0.32rem 0.5rem;border:1px solid #e2e8f0;font-size:0.78rem;color:#475569;">${{isEdit ? `<input class="vo-preview-inp" style="padding:0.2rem 0.35rem;font-size:0.76rem;" placeholder="${{esc(col)}}" readonly>` : `Sample ${{esc(col)}}`}}</td>`).join("")
            + (isEdit ? '<td style="border:1px solid #e2e8f0;text-align:center;color:#dc2626;font-size:0.76rem;">✕</td>' : (c.show_actions ? '<td style="padding:0.32rem 0.5rem;border:1px solid #e2e8f0;font-size:0.76rem;color:#007acc;">Edit · Del</td>' : ''));
        const badge = isEdit ? '<span style="font-size:0.72rem;background:#dcfce7;color:#166534;padding:1px 6px;border-radius:999px;font-weight:700;">Editable (+ Add Row)</span>' : '<span style="font-size:0.72rem;background:#e0f2fe;color:#075985;padding:1px 6px;border-radius:999px;font-weight:700;">Display Table</span>';
        return `<div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:0.35rem;"><span class="vo-preview-lbl" style="margin:0;">${{esc(c.label)}}</span>${{badge}}</div><div style="overflow-x:auto;"><table style="width:100%;border-collapse:collapse;background:#fff;"><thead><tr>${{ths}}</tr></thead><tbody><tr>${{row1}}</tr></tbody></table></div>${{help}}`;
    }}
    const ht = c.type === "number" || c.type === "float" ? "number" : (c.type === "datetime" ? "datetime-local" : c.type);
    return `<span class="vo-preview-lbl">${{esc(c.label)}}${{req}}</span><input class="vo-preview-inp" type="${{esc(ht)}}" placeholder="${{esc(c.placeholder)}}" value="${{esc(c.default)}}" readonly>${{help}}`;
}}

function renderCanvas() {{
    document.getElementById("canvas-title").textContent = state.title || "Untitled Form";
    document.getElementById("canvas-meta").textContent = `${{state.method}} ${{state.action}}${{state.csrf ? " · CSRF" : ""}}`;
    const grid = document.getElementById("vo-canvas");
    grid.className = "vo-canvas-grid" + (Number(state.columns) === 2 ? " cols-2" : "");
    grid.innerHTML = "";

    if (!state.controls.length) {{
        grid.innerHTML = '<div class="vo-empty-canvas">Drag controls here from the palette (or click any control on the left) to start designing your form.</div>';
        return;
    }}

    state.controls.forEach((c, idx) => {{
        const box = document.createElement("div");
        box.className = "vo-ctrl-box" + (c.id === selectedId ? " selected" : "") + (Number(c.col_span) >= 2 ? " span-2" : "");
        box.draggable = true;
        box.dataset.idx = idx;
        box.innerHTML = `
            <div class="vo-ctrl-actions">
                <button class="vo-mini-btn" data-act="up" title="Move Up">↑</button>
                <button class="vo-mini-btn" data-act="down" title="Move Down">↓</button>
                <button class="vo-mini-btn" data-act="dup" title="Duplicate">⧉</button>
                <button class="vo-mini-btn del" data-act="del" title="Delete">✕</button>
            </div>
            ${{renderControlPreview(c)}}
        `;
        box.addEventListener("click", e => {{
            const act = e.target.dataset && e.target.dataset.act;
            if (act) {{
                e.stopPropagation();
                snapshot();
                if (act === "up" && idx > 0) {{
                    [state.controls[idx - 1], state.controls[idx]] = [state.controls[idx], state.controls[idx - 1]];
                }} else if (act === "down" && idx < state.controls.length - 1) {{
                    [state.controls[idx + 1], state.controls[idx]] = [state.controls[idx], state.controls[idx + 1]];
                }} else if (act === "dup") {{
                    const clone = JSON.parse(JSON.stringify(c));
                    clone.id = "ctrl_" + (nextId++);
                    clone.name = clone.name + "_copy";
                    state.controls.splice(idx + 1, 0, clone);
                    selectedId = clone.id;
                }} else if (act === "del") {{
                    state.controls.splice(idx, 1);
                    selectedId = state.controls[0] ? state.controls[0].id : null;
                }}
                renderAll();
                return;
            }}
            selectedId = c.id;
            inspectorTab = "control";
            renderAll();
        }});
        box.addEventListener("dragstart", e => {{
            dragPayload = {{ kind: "move", fromIdx: idx }};
            e.dataTransfer.setData("text/plain", String(idx));
        }});
        box.addEventListener("dragover", e => {{
            e.preventDefault();
            box.classList.add("drop-before");
        }});
        box.addEventListener("dragleave", () => box.classList.remove("drop-before"));
        box.addEventListener("drop", e => {{
            e.preventDefault();
            e.stopPropagation();
            box.classList.remove("drop-before");
            if (!dragPayload) return;
            snapshot();
            if (dragPayload.kind === "new") {{
                const nc = makeControl(dragPayload.type);
                state.controls.splice(idx, 0, nc);
                selectedId = nc.id;
            }} else if (dragPayload.kind === "move" && dragPayload.fromIdx !== idx) {{
                const [moved] = state.controls.splice(dragPayload.fromIdx, 1);
                const target = dragPayload.fromIdx < idx ? idx - 1 : idx;
                state.controls.splice(target, 0, moved);
            }}
            dragPayload = null;
            renderAll();
        }});
        grid.appendChild(box);
    }});
}}

function renderInspector() {{
    document.querySelectorAll(".vo-tab").forEach(t => t.classList.toggle("active", t.dataset.tab === inspectorTab));
    const host = document.getElementById("vo-inspector");

    if (inspectorTab === "form") {{
        host.innerHTML = `
            <div class="vo-prop-group"><label>Form Slug (file/model name)</label><input type="text" id="fp-name" value="${{esc(state.name)}}"></div>
            <div class="vo-prop-group"><label>Form Title</label><input type="text" id="fp-title" value="${{esc(state.title)}}"></div>
            <div class="vo-prop-group"><label>Action URL</label><input type="text" id="fp-action" value="${{esc(state.action)}}"></div>
            <div class="vo-prop-group"><label>HTTP Method</label>
                <select id="fp-method">
                    <option value="POST" ${{state.method === "POST" ? "selected" : ""}}>POST</option>
                    <option value="GET" ${{state.method === "GET" ? "selected" : ""}}>GET</option>
                </select>
            </div>
            <div class="vo-prop-group"><label>Grid Columns</label>
                <select id="fp-cols">
                    <option value="1" ${{Number(state.columns) === 1 ? "selected" : ""}}>1 Column</option>
                    <option value="2" ${{Number(state.columns) === 2 ? "selected" : ""}}>2 Columns (Responsive)</option>
                </select>
            </div>
            <div class="vo-prop-group"><label class="vo-prop-check"><input type="checkbox" id="fp-csrf" ${{state.csrf ? "checked" : ""}}> Include CSRF hidden field</label></div>
            <button class="vo-btn vo-btn-danger" id="fp-clear" style="width:100%;margin-top:0.5rem;">Clear Canvas</button>
        `;
        const bind = (id, key, conv = v => v) => {{
            document.getElementById(id).addEventListener("input", e => {{
                state[key] = conv(e.target.type === "checkbox" ? e.target.checked : e.target.value);
                renderCanvas();
            }});
        }};
        bind("fp-name", "name");
        bind("fp-title", "title");
        bind("fp-action", "action");
        bind("fp-method", "method");
        bind("fp-cols", "columns", Number);
        bind("fp-csrf", "csrf", Boolean);
        document.getElementById("fp-clear").onclick = () => {{
            snapshot();
            state.controls = [];
            selectedId = null;
            renderAll();
        }};
        return;
    }}

    const ctrl = state.controls.find(c => c.id === selectedId);
    if (!ctrl) {{
        host.innerHTML = '<p style="color:#64748b;font-size:0.88rem;">Select a control on the canvas to edit its properties.</p>';
        return;
    }}

    const isLayout = ["heading", "note", "divider", "image"].includes(ctrl.type);
    const isImage = ctrl.type === "image";
    const isTable = ctrl.type === "table";
    const isBtn = ["submit", "reset"].includes(ctrl.type);
    const hasOpts = ["select", "radio"].includes(ctrl.type);
    const isNum = ["number", "float"].includes(ctrl.type);

    host.innerHTML = `
        <div class="vo-prop-group"><label>Type</label><input type="text" value="${{esc(ctrl.type)}}" disabled></div>
        ${{!isLayout ? `<div class="vo-prop-group"><label>Field Name</label><input type="text" id="cp-name" value="${{esc(ctrl.name)}}"></div>` : ""}}
        ${{ctrl.type !== "divider" ? `<div class="vo-prop-group"><label>${{isImage ? "Caption (optional)" : "Label / Text"}}</label><input type="text" id="cp-label" value="${{esc(ctrl.label)}}"></div>` : ""}}
        ${{isImage ? `
            <div class="vo-prop-group"><label>Image URL (src)</label><input type="text" id="cp-imgsrc" value="${{esc(ctrl.src || "/img/oxi_logo.png")}}" placeholder="/img/logo.png or https://..."></div>
            <div class="vo-prop-group"><label>Alt Text</label><input type="text" id="cp-imgalt" value="${{esc(ctrl.alt || "")}}"></div>
            <div class="vo-prop-group"><label>Width (CSS)</label><input type="text" id="cp-imgwidth" value="${{esc(ctrl.width || "120px")}}" placeholder="120px, 50%, 100%"></div>
            <div class="vo-prop-group"><label>Alignment</label><select id="cp-imgalign">
                <option value="left" ${{ctrl.align === "left" ? "selected" : ""}}>Left</option>
                <option value="center" ${{(ctrl.align || "center") === "center" ? "selected" : ""}}>Center</option>
                <option value="right" ${{ctrl.align === "right" ? "selected" : ""}}>Right</option>
            </select></div>
            <div class="vo-prop-group"><label>Shape</label><select id="cp-imgshape">
                <option value="circle" ${{ctrl.shape === "circle" ? "selected" : ""}}>Circle (50%)</option>
                <option value="rounded" ${{(ctrl.shape || "rounded") === "rounded" ? "selected" : ""}}>Rounded (10px)</option>
                <option value="square" ${{ctrl.shape === "square" ? "selected" : ""}}>Square (0px)</option>
            </select></div>
        ` : ""}}
        ${{(!isLayout && !isBtn && !isTable && ctrl.type !== "checkbox" && ctrl.type !== "select" && ctrl.type !== "radio") ? `<div class="vo-prop-group"><label>Placeholder</label><input type="text" id="cp-ph" value="${{esc(ctrl.placeholder || "")}}"></div>` : ""}}
        ${{(!isLayout && !isBtn && !isTable && ctrl.type !== "file") ? `<div class="vo-prop-group"><label>Default Value</label><input type="text" id="cp-def" value="${{esc(ctrl.default || "")}}"></div>` : ""}}
        ${{hasOpts ? `<div class="vo-prop-group"><label>Options (comma-separated)</label><textarea id="cp-opts" rows="2">${{esc((ctrl.options || []).join(", "))}}</textarea></div>` : ""}}
        ${{isTable ? `
            <div class="vo-prop-group"><label>Grid Mode</label><select id="cp-tmode">
                <option value="display" ${{(ctrl.mode || "display") === "display" ? "selected" : ""}}>Display Table (TemplateLight)</option>
                <option value="editable" ${{ctrl.mode === "editable" ? "selected" : ""}}>Editable Line Items (JSON)</option>
            </select></div>
            <div class="vo-prop-group"><label>Columns (comma-separated)</label><textarea id="cp-tcols" rows="2">${{esc((ctrl.columns || ["Name", "Category", "Status"]).join(", "))}}</textarea></div>
            <div class="vo-prop-group"><label class="vo-prop-check"><input type="checkbox" id="cp-tstriped" ${{ctrl.striped !== false ? "checked" : ""}}> Striped rows</label></div>
            <div class="vo-prop-group"><label class="vo-prop-check"><input type="checkbox" id="cp-tbordered" ${{ctrl.bordered !== false ? "checked" : ""}}> Bordered cells</label></div>
            ${{(ctrl.mode || "display") === "display" ? `<div class="vo-prop-group"><label class="vo-prop-check"><input type="checkbox" id="cp-tactions" ${{ctrl.show_actions ? "checked" : ""}}> Show Edit / Delete column</label></div>` : ""}}
        ` : ""}}
        ${{isNum ? `<div class="vo-prop-group"><label>Min / Max</label><div style="display:flex;gap:0.4rem;"><input type="number" id="cp-min" placeholder="Min" value="${{esc(ctrl.min ?? "")}}"><input type="number" id="cp-max" placeholder="Max" value="${{esc(ctrl.max ?? "")}}"></div></div>` : ""}}
        ${{isBtn ? `<div class="vo-prop-group"><label>Button Style</label><select id="cp-bstyle">
            <option value="primary" ${{ctrl.button_style === "primary" ? "selected" : ""}}>Primary (Blue)</option>
            <option value="success" ${{ctrl.button_style === "success" ? "selected" : ""}}>Success (Green)</option>
            <option value="secondary" ${{ctrl.button_style === "secondary" ? "selected" : ""}}>Secondary (Slate)</option>
            <option value="danger" ${{ctrl.button_style === "danger" ? "selected" : ""}}>Danger (Red)</option>
        </select></div>` : ""}}
        ${{(!isLayout && !isBtn) ? `<div class="vo-prop-group"><label>Help Text</label><input type="text" id="cp-help" value="${{esc(ctrl.help_text || "")}}"></div>` : ""}}
        <div class="vo-prop-group"><label>Column Width</label>
            <select id="cp-span">
                <option value="1" ${{Number(ctrl.col_span) === 1 ? "selected" : ""}}>Half (1 col)</option>
                <option value="2" ${{Number(ctrl.col_span) >= 2 ? "selected" : ""}}>Full Width (2 cols)</option>
            </select>
        </div>
        ${{(!isLayout && !isBtn && !isTable) ? `<div class="vo-prop-group"><label class="vo-prop-check"><input type="checkbox" id="cp-req" ${{ctrl.required ? "checked" : ""}}> Required field</label></div>` : ""}}
    `;

    const bindC = (id, key, conv = v => v) => {{
        const el = document.getElementById(id);
        if (!el) return;
        el.addEventListener("input", e => {{
            ctrl[key] = conv(e.target.type === "checkbox" ? e.target.checked : e.target.value);
            renderCanvas();
        }});
    }};
    bindC("cp-name", "name");
    bindC("cp-label", "label");
    bindC("cp-ph", "placeholder");
    bindC("cp-def", "default");
    bindC("cp-help", "help_text");
    bindC("cp-span", "col_span", Number);
    bindC("cp-req", "required", Boolean);
    bindC("cp-bstyle", "button_style");
    bindC("cp-min", "min", v => v === "" ? undefined : Number(v));
    bindC("cp-max", "max", v => v === "" ? undefined : Number(v));
    bindC("cp-opts", "options", v => v.split(",").map(s => s.trim()).filter(Boolean));
    bindC("cp-tcols", "columns", v => v.split(",").map(s => s.trim()).filter(Boolean));
    bindC("cp-tstriped", "striped", Boolean);
    bindC("cp-tbordered", "bordered", Boolean);
    bindC("cp-tactions", "show_actions", Boolean);
    bindC("cp-imgsrc", "src");
    bindC("cp-imgalt", "alt");
    bindC("cp-imgwidth", "width");
    bindC("cp-imgalign", "align");
    bindC("cp-imgshape", "shape");
    const tmodeEl = document.getElementById("cp-tmode");
    if (tmodeEl) {{
        tmodeEl.addEventListener("input", e => {{
            ctrl.mode = e.target.value;
            renderAll();
        }});
    }}
}}

function renderAll() {{
    renderCanvas();
    renderInspector();
}}

// Canvas drop zone for appending
const canvasEl = document.getElementById("vo-canvas");
canvasEl.addEventListener("dragover", e => {{ e.preventDefault(); canvasEl.classList.add("drag-over"); }});
canvasEl.addEventListener("dragleave", () => canvasEl.classList.remove("drag-over"));
canvasEl.addEventListener("drop", e => {{
    e.preventDefault();
    canvasEl.classList.remove("drag-over");
    if (!dragPayload) return;
    snapshot();
    if (dragPayload.kind === "new") {{
        const nc = makeControl(dragPayload.type);
        state.controls.push(nc);
        selectedId = nc.id;
    }} else if (dragPayload.kind === "move") {{
        const [moved] = state.controls.splice(dragPayload.fromIdx, 1);
        state.controls.push(moved);
    }}
    dragPayload = null;
    renderAll();
}});

document.querySelectorAll(".vo-tab").forEach(btn => {{
    btn.addEventListener("click", () => {{
        inspectorTab = btn.dataset.tab;
        renderInspector();
    }});
}});

document.getElementById("btn-undo").onclick = () => {{
    if (!undoStack.length) return toast("Nothing to undo");
    redoStack.push(JSON.stringify(state));
    state = JSON.parse(undoStack.pop());
    renderAll();
}};
document.getElementById("btn-redo").onclick = () => {{
    if (!redoStack.length) return toast("Nothing to redo");
    undoStack.push(JSON.stringify(state));
    state = JSON.parse(redoStack.pop());
    renderAll();
}};

function openModal(title, htmlBody) {{
    document.getElementById("vo-modal-title").textContent = title;
    document.getElementById("vo-modal-body").innerHTML = htmlBody;
    document.getElementById("vo-modal-bg").classList.add("open");
}}
document.getElementById("vo-modal-close").onclick = () => document.getElementById("vo-modal-bg").classList.remove("open");
document.getElementById("vo-modal-bg").onclick = e => {{
    if (e.target.id === "vo-modal-bg") document.getElementById("vo-modal-bg").classList.remove("open");
}};

async function fetchGenerated() {{
    const res = await fetch(VO_CFG.prefix + "/api/generate", {{
        method: "POST",
        headers: {{ "Content-Type": "application/json" }},
        body: JSON.stringify(state),
    }});
    return await res.json();
}}

document.getElementById("btn-preview").onclick = async () => {{
    const data = await fetchGenerated();
    openModal("Live Form Preview", `<iframe id="vo-prev-frame" style="width:100%;height:520px;border:1px solid #cbd5e1;border-radius:8px;background:#f4f6f9;"></iframe>`);
    document.getElementById("vo-prev-frame").srcdoc = data.html;
}};

document.getElementById("btn-export").onclick = async () => {{
    const data = await fetchGenerated();
    const tabs = [
        ["html", "HTML5 / TemplateLight", data.html, (state.name || "form") + ".html"],
        ["model", "OxiModel (Python)", data.model, (state.name || "form") + "_model.py"],
        ["routes", "OxiApp Routes (Python)", data.routes, (state.name || "form") + "_routes.py"],
        ["json", ".oxiform.json", JSON.stringify(state, null, 2), (state.name || "form") + ".oxiform.json"],
    ];
    let active = 0;
    const renderCodeModal = () => {{
        const t = tabs[active];
        openModal("Export Generated Code", `
            <div class="vo-tabs" id="exp-tabs">
                ${{tabs.map((x, i) => `<button class="vo-tab ${{i === active ? "active" : ""}}" data-i="${{i}}">${{x[1]}}</button>`).join("")}}
            </div>
            <textarea class="vo-code-box" id="exp-code" readonly></textarea>
            <div style="display:flex;gap:0.5rem;margin-top:0.75rem;justify-content:flex-end;">
                <button class="vo-btn vo-btn-light" id="exp-copy">📋 Copy</button>
                <button class="vo-btn vo-btn-primary" id="exp-dl">⬇ Download ${{esc(t[3])}}</button>
            </div>
        `);
        document.getElementById("exp-code").value = t[2];
        document.querySelectorAll("#exp-tabs .vo-tab").forEach(b => {{
            b.onclick = () => {{ active = Number(b.dataset.i); renderCodeModal(); }};
        }});
        document.getElementById("exp-copy").onclick = async () => {{
            await navigator.clipboard.writeText(t[2]);
            toast("Copied to clipboard!");
        }};
        document.getElementById("exp-dl").onclick = () => {{
            const blob = new Blob([t[2]], {{ type: "text/plain;charset=utf-8" }});
            const a = document.createElement("a");
            a.href = URL.createObjectURL(blob);
            a.download = t[3];
            a.click();
        }};
    }};
    renderCodeModal();
}};

document.getElementById("btn-save").onclick = async () => {{
    if (!VO_CFG.allowSave) {{
        const blob = new Blob([JSON.stringify(state, null, 2)], {{ type: "application/json" }});
        const a = document.createElement("a");
        a.href = URL.createObjectURL(blob);
        a.download = (state.name || "form") + ".oxiform.json";
        a.click();
        toast("Downloaded .oxiform.json (server save disabled in demo mode)");
        return;
    }}
    const res = await fetch(VO_CFG.prefix + "/api/forms", {{
        method: "POST",
        headers: {{ "Content-Type": "application/json" }},
        body: JSON.stringify(state),
    }});
    const data = await res.json();
    if (res.ok) toast("Saved " + data.file);
    else toast("Save failed: " + (data.error || res.status));
}};

document.getElementById("btn-load").onclick = async () => {{
    let serverListHtml = "";
    if (VO_CFG.allowSave) {{
        const res = await fetch(VO_CFG.prefix + "/api/forms");
        const data = await res.json();
        if (data.forms && data.forms.length) {{
            serverListHtml = '<p style="margin-top:0;font-weight:700;">Saved Forms on Disk</p><div style="display:flex;flex-wrap:wrap;gap:0.45rem;margin-bottom:1rem;">'
                + data.forms.map(n => `<button class="vo-btn vo-btn-light" data-load-name="${{esc(n)}}">📄 ${{esc(n)}}.oxiform.json</button>`).join("")
                + '</div>';
        }} else {{
            serverListHtml = '<p style="color:#64748b;">No saved .oxiform.json files on disk yet.</p>';
        }}
    }}
    openModal("Load Form", `
        ${{serverListHtml}}
        <p style="font-weight:700;">Or upload a local .oxiform.json file</p>
        <button class="vo-btn vo-btn-primary" id="btn-upload-json">Upload JSON File…</button>
    `);
    document.querySelectorAll("[data-load-name]").forEach(b => {{
        b.onclick = async () => {{
            const r = await fetch(VO_CFG.prefix + "/api/forms/" + encodeURIComponent(b.dataset.loadName));
            if (r.ok) {{
                snapshot();
                state = await r.json();
                selectedId = state.controls[0] ? state.controls[0].id : null;
                document.getElementById("vo-modal-bg").classList.remove("open");
                renderAll();
                toast("Loaded " + b.dataset.loadName);
            }}
        }};
    }});
    document.getElementById("btn-upload-json").onclick = () => document.getElementById("vo-file-upload").click();
}};

document.getElementById("vo-file-upload").onchange = e => {{
    const file = e.target.files[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => {{
        try {{
            snapshot();
            state = JSON.parse(reader.result);
            selectedId = state.controls[0] ? state.controls[0].id : null;
            document.getElementById("vo-modal-bg").classList.remove("open");
            renderAll();
            toast("Imported " + file.name);
        }} catch (err) {{
            toast("Invalid JSON file");
        }}
    }};
    reader.readAsText(file);
    e.target.value = "";
}};

// OxiModel import dropdown
if (VO_CFG.models && VO_CFG.models.length) {{
    const sel = document.getElementById("vo-model-import");
    sel.style.display = "inline-block";
    VO_CFG.models.forEach(m => {{
        const opt = document.createElement("option");
        opt.value = m;
        opt.textContent = "Import Model: " + m;
        sel.appendChild(opt);
    }});
    sel.onchange = async () => {{
        const name = sel.value;
        if (!name) return;
        const r = await fetch(VO_CFG.prefix + "/api/models/" + encodeURIComponent(name));
        if (r.ok) {{
            snapshot();
            state = await r.json();
            selectedId = state.controls[0] ? state.controls[0].id : null;
            renderAll();
            toast("Imported OxiModel: " + name);
        }}
        sel.value = "";
    }};
}}

renderPalette();
renderAll();
</script>
</body>
</html>"""


def mount_visualform(
    app: Any,
    *,
    prefix: str = "/visualform",
    title: str = "VisualOxi — Form Designer",
    forms_dir: str | Path | None = None,
    models: Sequence[Type[OxiModel]] = (),
    allow_save: bool = True,
    home_url: str = "/",
) -> dict[str, Any]:
    """Mount the VisualOxi drag-and-drop form designer onto an :class:`~oxi.oxiapp.OxiApp`.

    Args:
        app: Target ``OxiApp`` instance.
        prefix (str): URL prefix (default ``"/visualform"``; use ``""`` or ``"/"``
            for standalone root mounting).
        title (str): Browser title for the designer.
        forms_dir (str | Path | None): Directory where ``.oxiform.json`` files are
            saved/loaded when ``allow_save=True`` (defaults to ``./forms``).
        models (Sequence[Type[OxiModel]]): Optional ``OxiModel`` classes available
            in the *"Import OxiModel"* toolbar dropdown.
        allow_save (bool): Allow saving/loading ``.oxiform.json`` files on disk.
            Set ``False`` on public/shared demo servers (client-side download &
            upload still work).
        home_url (str): Link target for the top-bar *Home* button.
    """
    cleaned = "/" + prefix.strip("/")
    base = "" if cleaned == "/" else cleaned
    save_dir = Path(forms_dir) if forms_dir is not None else (Path.cwd() / "forms")
    model_map: dict[str, Type[OxiModel]] = {m.__name__: m for m in models}

    def _u(sub: str = "") -> str:
        if not sub:
            return base or "/"
        return f"{base}{sub if sub.startswith('/') else '/' + sub}"

    @app.get(_u())
    async def visualform_index():
        return _render_studio_html(
            title=title,
            prefix=base,
            home_url=home_url,
            allow_save=allow_save,
            model_names=list(model_map.keys()),
        )

    # Serve bundled <oxi-password> Web Component & default logo so live preview works standalone too
    _oxi_pw_js = Path(__file__).resolve().parent / "apps" / "static" / "js" / "oxi-password.js"
    _oxi_logo_png = Path(__file__).resolve().parent / "apps" / "static" / "img" / "oxi_logo.png"

    @app.get("/js/oxi-password.js", content_type="application/javascript; charset=utf-8")
    async def visualform_oxi_password_js():
        if _oxi_pw_js.is_file():
            return _oxi_pw_js.read_text(encoding="utf-8")
        await app.error(404, "oxi-password.js not found")
        return b""

    @app.get("/img/oxi_logo.png", content_type="image/png")
    async def visualform_oxi_logo_png():
        if _oxi_logo_png.is_file():
            return _oxi_logo_png.read_bytes()
        await app.error(404, "oxi_logo.png not found")
        return b""

    def _read_json_payload() -> dict[str, Any] | None:
        if isinstance(app.form, dict) and app.form:
            return dict(app.form)
        raw = getattr(app, "body", b"")
        if raw:
            try:
                data = json.loads(raw.decode("utf-8") if isinstance(raw, (bytes, bytearray)) else str(raw))
                return data if isinstance(data, dict) else None
            except Exception:
                return None
        return {}

    @app.post(_u("/api/generate"), content_type="application/json")
    async def visualform_generate():
        spec = _read_json_payload()
        if spec is None:
            await app.error(400, "Invalid JSON payload")
            return b""
        return json.dumps({
            "html": generate_html(spec),
            "model": generate_oxi_model(spec),
            "routes": generate_oxi_routes(spec),
        })

    @app.get(_u("/api/models/<name>"), content_type="application/json")
    async def visualform_model_import(name: str):
        model_cls = model_map.get(name)
        if model_cls is None:
            await app.error(404, f"Model '{name}' not registered")
            return b""
        return json.dumps(model_to_form_spec(model_cls), indent=2)

    @app.get(_u("/api/forms"), content_type="application/json")
    async def visualform_list_forms():
        if not allow_save or not save_dir.is_dir():
            return json.dumps({"forms": []})
        names = sorted(
            p.name[:-len(".oxiform.json")]
            for p in save_dir.glob("*.oxiform.json")
            if p.is_file()
        )
        return json.dumps({"forms": names})

    @app.get(_u("/api/forms/<name>"), content_type="application/json")
    async def visualform_get_form(name: str):
        if not allow_save or not _SAFE_NAME_RE.match(name):
            await app.error(404, "Form not found")
            return b""
        target = save_dir / f"{name}.oxiform.json"
        if not target.is_file():
            await app.error(404, "Form not found")
            return b""
        return target.read_text(encoding="utf-8")

    @app.post(_u("/api/forms"), content_type="application/json")
    async def visualform_save_form():
        if not allow_save:
            await app.error(403, "Server-side save is disabled")
            return b""
        spec = _read_json_payload()
        if spec is None:
            await app.error(400, "Invalid JSON payload")
            return b""
        slug = _safe_slug(spec.get("name") or spec.get("title") or "my_form")
        if not _SAFE_NAME_RE.match(slug):
            await app.error(400, "Invalid form name")
            return b""
        save_dir.mkdir(parents=True, exist_ok=True)
        target = save_dir / f"{slug}.oxiform.json"
        target.write_text(json.dumps(spec, indent=2, ensure_ascii=False), encoding="utf-8")
        return json.dumps({"saved": True, "name": slug, "file": str(target)})

    return {"prefix": base or "/", "forms_dir": str(save_dir), "models": list(model_map.keys())}


def create_visualform_app(
    *,
    forms_dir: str | Path | None = None,
    models: Sequence[Type[OxiModel]] = (),
    allow_save: bool = True,
) -> Any:
    """Create a standalone :class:`~oxi.oxiapp.OxiApp` serving VisualOxi at ``/``."""
    try:
        from .oxiapp import OxiApp
    except ImportError:
        from oxiapp import OxiApp  # type: ignore[no-redef]

    vf_app = OxiApp("VisualOxi Studio", session_backend="memory")
    mount_visualform(
        vf_app,
        prefix="/",
        forms_dir=forms_dir,
        models=models,
        allow_save=allow_save,
        home_url="/",
    )
    return vf_app


def main(argv: Sequence[str] | None = None) -> None:
    """CLI entry point (``visualoxi``): launch VisualOxi Studio and open the browser."""
    parser = argparse.ArgumentParser(
        prog="visualoxi",
        description="Launch VisualOxi — Oxi's browser-based drag-and-drop form designer.",
    )
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8090, help="Bind port (default: 8090)")
    parser.add_argument("--dir", dest="forms_dir", default="forms", help="Directory for .oxiform.json files (default: ./forms)")
    parser.add_argument("--no-browser", action="store_true", help="Do not automatically open the browser")
    args = parser.parse_args(argv)

    try:
        from .server import run
    except ImportError:
        from server import run  # type: ignore[no-redef]

    vf_app = create_visualform_app(forms_dir=args.forms_dir, allow_save=True)
    url = f"http://{args.host}:{args.port}/"
    print(f"VisualOxi Form Designer running at {url} (saving to {os.path.abspath(args.forms_dir)})")

    if not args.no_browser:
        def _open_soon():
            time.sleep(0.8)
            try:
                webbrowser.open(url)
            except Exception:
                pass
        threading.Thread(target=_open_soon, daemon=True).start()

    run(vf_app, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
