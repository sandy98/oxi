# -*- coding: utf-8 -*-
"""Zero-dependency Internationalization (i18n) for OxiApp.

Provides:

- **Pluggable backends** (:class:`I18nBackend`):

  - :class:`JSONI18nBackend`: Loads ``<locale>.json`` catalogs from a directory
    (default, zero dependencies, supports nested dicts, ``{placeholder}``
    formatting, singular/plural objects, and automatic mtime reload).
  - :class:`DictI18nBackend`: In-memory dictionary catalogs (great for tests,
    single-file apps, and embedded UI strings).
  - :class:`GettextI18nBackend`: Standard-library :mod:`gettext` ``.mo`` loader.

- **RFC 9110 ``Accept-Language`` negotiation** (:func:`parse_accept_language`,
  :func:`negotiate_locale`) with ``q``-value sorting and region fallback
  (e.g. ``es-AR`` -> ``es`` -> ``default_locale``).
- **Template-friendly accessor** (:class:`TranslationAccessor`):

  - Callable: ``t("hero.title", version="2.8.0")`` (Python & Jinja2)
  - Pipe filter: ``{{ "hero.title"|t }}`` (TemplateLight & Jinja2)
  - Dot notation: ``{{ t.hero.title }}`` (TemplateLight & Jinja2)
"""

from __future__ import annotations

import gettext as _gettext
import json
import os
import re
from pathlib import Path
from typing import Any, Callable, Mapping, Protocol, Sequence, runtime_checkable


# ---------------------------------------------------------------------------
# Locale Normalization & Accept-Language Negotiation
# ---------------------------------------------------------------------------

_LOCALE_CLEAN_RE = re.compile(r"^[A-Za-z]{2,8}(?:[-_][A-Za-z0-9]{2,8})*$")


def normalize_locale(locale: str | None) -> str:
    """Normalize a locale tag such as ``'es_AR'`` or ``'EN-us'`` to ``'es-AR'`` / ``'en-US'``.

    Single subtags are lowercased (``'ES'`` -> ``'es'``). Two-letter region
    subtags are uppercased (``'pt-br'`` -> ``'pt-BR'``); script subtags (4
    letters) are title-cased (``'zh-hans'`` -> ``'zh-Hans'``).
    Returns ``""`` for empty or invalid tags.
    """
    if not locale or not isinstance(locale, str):
        return ""
    raw = locale.strip()
    if not raw or not _LOCALE_CLEAN_RE.match(raw):
        return ""
    parts = re.split(r"[-_]", raw)
    out = [parts[0].lower()]
    for part in parts[1:]:
        if len(part) == 2 and part.isalpha():
            out.append(part.upper())
        elif len(part) == 4 and part.isalpha():
            out.append(part.title())
        else:
            out.append(part.lower())
    return "-".join(out)


def parse_accept_language(header: str | bytes | None) -> list[tuple[str, float]]:
    """Parse an HTTP ``Accept-Language`` header into ``[(locale, q), ...]`` sorted by preference.

    Example::

        >>> parse_accept_language("es-AR,es;q=0.9,it;q=0.8,en;q=0.7")
        [('es-AR', 1.0), ('es', 0.9), ('it', 0.8), ('en', 0.7)]
    """
    if not header:
        return []
    text = header.decode("latin-1", errors="ignore") if isinstance(header, (bytes, bytearray)) else str(header)
    parsed: list[tuple[str, float, int]] = []
    for idx, item in enumerate(text.split(",")):
        item = item.strip()
        if not item:
            continue
        pieces = [p.strip() for p in item.split(";")]
        tag = pieces[0]
        if tag == "*":
            continue
        norm = normalize_locale(tag)
        if not norm:
            continue
        q = 1.0
        for param in pieces[1:]:
            if param.lower().startswith("q="):
                try:
                    q = max(0.0, min(1.0, float(param[2:].strip())))
                except ValueError:
                    q = 0.0
        if q > 0.0:
            parsed.append((norm, q, idx))
    parsed.sort(key=lambda t: (-t[1], t[2]))
    return [(tag, q) for tag, q, _ in parsed]


def negotiate_locale(
    accept_language: str | bytes | None,
    available: Sequence[str],
    default: str = "en",
) -> str:
    """Choose the best matching locale from ``available`` for an ``Accept-Language`` header.

    Matches exact tags first (case-insensitive), then primary language subtags
    (e.g. ``es-AR`` -> ``es``, or ``it`` -> ``it-IT``), falling back to
    ``default``.
    """
    norm_default = normalize_locale(default) or "en"
    if not available:
        return norm_default

    avail_map: dict[str, str] = {}
    primary_map: dict[str, str] = {}
    for loc in available:
        n = normalize_locale(loc)
        if not n:
            continue
        avail_map.setdefault(n.lower(), n)
        primary = n.split("-", 1)[0].lower()
        primary_map.setdefault(primary, n)

    for tag, _q in parse_accept_language(accept_language):
        low = tag.lower()
        if low in avail_map:
            return avail_map[low]
        primary = low.split("-", 1)[0]
        if primary in avail_map:
            return avail_map[primary]
        if primary in primary_map:
            return primary_map[primary]

    if norm_default.lower() in avail_map:
        return avail_map[norm_default.lower()]
    return norm_default


# ---------------------------------------------------------------------------
# Safe Formatting & Nested Lookup Helpers
# ---------------------------------------------------------------------------

class _SafeFormatDict(dict):
    """Leave unknown ``{placeholders}`` intact instead of raising ``KeyError``."""

    def __missing__(self, key: str) -> str:
        return "{" + key + "}"


def _format_message(template: str, params: dict[str, Any]) -> str:
    if not params:
        return template
    try:
        return template.format_map(_SafeFormatDict(params))
    except Exception:
        return template


def _lookup_dotted(catalog: Mapping[str, Any], key: str) -> Any:
    """Resolve ``'a.b.c'`` in a flat or nested dict; returns ``None`` if absent."""
    if key in catalog:
        return catalog[key]
    node: Any = catalog
    for part in key.split("."):
        if isinstance(node, Mapping) and part in node:
            node = node[part]
        else:
            return None
    return node


def _select_plural(entry: Any, count: int | float) -> str | None:
    """Pick a plural variant from a dict (``zero``/``one``/``other``) or 2-element list."""
    if isinstance(entry, str):
        return entry
    if isinstance(entry, Mapping):
        if count == 0 and "zero" in entry:
            return str(entry["zero"])
        if count == 1 and "one" in entry:
            return str(entry["one"])
        if "other" in entry:
            return str(entry["other"])
        if "many" in entry:
            return str(entry["many"])
        if "one" in entry:
            return str(entry["one"])
    if isinstance(entry, (list, tuple)) and entry:
        if len(entry) >= 2:
            return str(entry[0] if count == 1 else entry[1])
        return str(entry[0])
    return None


# ---------------------------------------------------------------------------
# Backend Protocol & Built-in Backends
# ---------------------------------------------------------------------------

@runtime_checkable
class I18nBackend(Protocol):
    """Protocol for pluggable Oxi i18n backends."""

    name: str

    def available_locales(self) -> list[str]:
        ...

    def get_message(self, locale: str, key: str) -> Any:
        ...

    def get_plural(self, locale: str, key: str, count: int | float) -> str | None:
        ...

    def reload(self) -> None:
        ...


class DictI18nBackend:
    """In-memory dictionary catalog backend (zero dependencies)."""

    name = "dict"

    def __init__(self, catalogs: Mapping[str, Mapping[str, Any]] | None = None):
        self._catalogs: dict[str, dict[str, Any]] = {}
        if catalogs:
            for loc, data in catalogs.items():
                norm = normalize_locale(loc)
                if norm:
                    self._catalogs[norm] = dict(data)

    def add_catalog(self, locale: str, messages: Mapping[str, Any]) -> None:
        norm = normalize_locale(locale)
        if not norm:
            raise ValueError(f"Invalid locale tag: {locale!r}")
        existing = self._catalogs.setdefault(norm, {})
        existing.update(messages)

    def available_locales(self) -> list[str]:
        return sorted(self._catalogs.keys())

    def get_message(self, locale: str, key: str) -> Any:
        cat = self._catalogs.get(locale)
        if cat is None:
            return None
        return _lookup_dotted(cat, key)

    def get_plural(self, locale: str, key: str, count: int | float) -> str | None:
        entry = self.get_message(locale, key)
        return _select_plural(entry, count)

    def reload(self) -> None:
        return None


class JSONI18nBackend:
    """Directory-based JSON catalog backend (``locales/<lang>.json``) with mtime auto-reload."""

    name = "json"

    def __init__(
        self,
        locales_dir: str | os.PathLike[str] = "locales",
        *,
        auto_reload: bool = True,
    ):
        self.locales_dir = Path(locales_dir)
        self.auto_reload = auto_reload
        self._catalogs: dict[str, dict[str, Any]] = {}
        self._mtimes: dict[str, float] = {}
        self.reload()

    def _scan_files(self) -> dict[str, Path]:
        found: dict[str, Path] = {}
        if not self.locales_dir.is_dir():
            return found
        for entry in sorted(self.locales_dir.glob("*.json")):
            norm = normalize_locale(entry.stem)
            if norm:
                found[norm] = entry
        return found

    def _load_file(self, locale: str, path: Path) -> None:
        try:
            mtime = path.stat().st_mtime
            if self._mtimes.get(locale) == mtime and locale in self._catalogs:
                return
            with open(path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            if isinstance(data, dict):
                self._catalogs[locale] = data
                self._mtimes[locale] = mtime
        except Exception:
            pass

    def _maybe_refresh(self, locale: str | None = None) -> None:
        if not self.auto_reload:
            return
        if locale is not None:
            files = self._scan_files()
            path = files.get(locale)
            if path is not None:
                self._load_file(locale, path)
            return
        self.reload()

    def reload(self) -> None:
        files = self._scan_files()
        for loc, path in files.items():
            self._load_file(loc, path)
        for stale in list(self._catalogs.keys()):
            if stale not in files:
                self._catalogs.pop(stale, None)
                self._mtimes.pop(stale, None)

    def available_locales(self) -> list[str]:
        self._maybe_refresh()
        return sorted(self._catalogs.keys())

    def get_message(self, locale: str, key: str) -> Any:
        self._maybe_refresh(locale)
        cat = self._catalogs.get(locale)
        if cat is None:
            return None
        return _lookup_dotted(cat, key)

    def get_plural(self, locale: str, key: str, count: int | float) -> str | None:
        entry = self.get_message(locale, key)
        return _select_plural(entry, count)


class GettextI18nBackend:
    """Standard-library GNU ``gettext`` (``.mo``) backend."""

    name = "gettext"

    def __init__(
        self,
        locales_dir: str | os.PathLike[str] = "locales",
        *,
        domain: str = "messages",
    ):
        self.locales_dir = Path(locales_dir)
        self.domain = domain
        self._translations: dict[str, _gettext.GNUTranslations] = {}
        self.reload()

    def reload(self) -> None:
        self._translations.clear()
        if not self.locales_dir.is_dir():
            return
        for child in sorted(self.locales_dir.iterdir()):
            if not child.is_dir():
                continue
            mo_path = child / "LC_MESSAGES" / f"{self.domain}.mo"
            if not mo_path.is_file():
                continue
            norm = normalize_locale(child.name)
            if not norm:
                continue
            try:
                with open(mo_path, "rb") as fh:
                    self._translations[norm] = _gettext.GNUTranslations(fh)
            except Exception:
                pass

    def available_locales(self) -> list[str]:
        return sorted(self._translations.keys())

    def get_message(self, locale: str, key: str) -> Any:
        tr = self._translations.get(locale)
        if tr is None:
            return None
        res = tr.gettext(key)
        return res if res != key else None

    def get_plural(self, locale: str, key: str, count: int | float) -> str | None:
        tr = self._translations.get(locale)
        if tr is None:
            return None
        n = int(count)
        res = tr.ngettext(key, key, n)
        return res if res != key else None


# ---------------------------------------------------------------------------
# Template-Friendly Dot & Callable Accessor
# ---------------------------------------------------------------------------

class _TranslationNamespace:
    """Non-callable dot-access proxy for nested translation sections in ``TemplateLight``.

    Returning a non-callable object for intermediate namespaces ensures
    ``TemplateLight._do_dots`` traverses ``{{ t.hero.title }}`` without
    prematurely invoking the proxy.
    """

    __slots__ = ("_i18n", "_locale", "_prefix")

    def __init__(self, i18n: "I18n", locale: str, prefix: str):
        self._i18n = i18n
        self._locale = locale
        self._prefix = prefix

    def _resolve(self, name: str) -> Any:
        full_key = f"{self._prefix}.{name}" if self._prefix else name
        raw = self._i18n.get_raw(full_key, locale=self._locale)
        if isinstance(raw, Mapping):
            # If this dict is a plural spec (e.g. {"one": ..., "other": ...}),
            # return its default string when accessed without a count; otherwise
            # keep descending as a nested namespace.
            if set(raw.keys()) <= {"zero", "one", "two", "few", "many", "other"} and "other" in raw:
                return str(raw["other"])
            return _TranslationNamespace(self._i18n, self._locale, full_key)
        if raw is not None:
            return str(raw)
        return full_key

    def __getattr__(self, name: str) -> Any:
        if name.startswith("_"):
            raise AttributeError(name)
        return self._resolve(name)

    def __getitem__(self, name: str) -> Any:
        return self._resolve(str(name))

    def __str__(self) -> str:
        return self._prefix


class TranslationAccessor:
    """Dual-mode translator exposed as ``t`` (and ``_``) inside templates.

    Supports all three idioms seamlessly:
    - ``t("hero.title", version="2.8.0")`` (Python & Jinja2)
    - ``{{ "hero.title"|t }}`` (TemplateLight & Jinja2 pipe filter)
    - ``{{ t.hero.title }}`` (TemplateLight & Jinja2 dot notation)
    """

    __slots__ = ("_i18n", "_locale")

    def __init__(self, i18n: "I18n", locale: str):
        self._i18n = i18n
        self._locale = locale

    def __call__(self, key: str, default: str | None = None, **params: Any) -> str:
        return self._i18n.t(key, locale=self._locale, default=default, **params)

    def __getattr__(self, name: str) -> Any:
        if name.startswith("_"):
            raise AttributeError(name)
        return _TranslationNamespace(self._i18n, self._locale, "")._resolve(name)

    def __getitem__(self, name: str) -> Any:
        return _TranslationNamespace(self._i18n, self._locale, "")._resolve(str(name))

    def __str__(self) -> str:
        return self._locale


# ---------------------------------------------------------------------------
# Main I18n Manager
# ---------------------------------------------------------------------------

class I18n:
    """Zero-dependency Internationalization manager for ``OxiApp``.

    Args:
        locales_dir (str | Path | None): Directory containing ``<lang>.json``
            files (used when ``backend`` and ``catalogs`` are not passed).
        default_locale (str): Fallback locale code (default ``"en"``).
        catalogs (Mapping | None): Optional in-memory ``{locale: {key: value}}``
            dictionary; when given, uses :class:`DictI18nBackend`.
        backend (I18nBackend | None): Optional custom backend instance.
        cookie_name (str): Cookie used to persist user locale choice
            (default ``"oxi_lang"``).
        query_param (str | None): Optional query parameter name to override
            locale per request (default ``"lang"``; set ``None`` to disable).
        session_key (str): Key stored in ``app.session`` when persisting locale
            (default ``"lang"``).
        auto_reload (bool): Reload JSON catalog files on mtime change
            (default ``True``).
    """

    def __init__(
        self,
        locales_dir: str | os.PathLike[str] | None = None,
        *,
        default_locale: str = "en",
        catalogs: Mapping[str, Mapping[str, Any]] | None = None,
        backend: I18nBackend | None = None,
        cookie_name: str = "oxi_lang",
        query_param: str | None = "lang",
        session_key: str = "lang",
        auto_reload: bool = True,
    ):
        self.default_locale = normalize_locale(default_locale) or "en"
        self.cookie_name = cookie_name
        self.query_param = query_param
        self.session_key = session_key

        if backend is not None:
            self.backend: I18nBackend = backend
        elif catalogs is not None:
            self.backend = DictI18nBackend(catalogs)
        elif locales_dir is not None:
            self.backend = JSONI18nBackend(locales_dir, auto_reload=auto_reload)
        else:
            self.backend = DictI18nBackend()

    @property
    def name(self) -> str:
        return getattr(self.backend, "name", self.backend.__class__.__name__)

    @property
    def available_locales(self) -> list[str]:
        locales = self.backend.available_locales()
        if not locales:
            return [self.default_locale]
        return locales

    def _fallback_chain(self, locale: str | None) -> list[str]:
        chain: list[str] = []
        norm = normalize_locale(locale) if locale else self.default_locale
        for candidate in (
            norm,
            norm.split("-", 1)[0] if "-" in norm else "",
            self.default_locale,
            self.default_locale.split("-", 1)[0] if "-" in self.default_locale else "",
        ):
            if candidate and candidate not in chain:
                chain.append(candidate)
        return chain

    def match_locale(self, candidate: str | None) -> str | None:
        """Return the canonical available locale matching ``candidate``, or ``None``."""
        norm = normalize_locale(candidate)
        if not norm:
            return None
        avail = self.backend.available_locales()
        if not avail:
            return norm
        avail_map = {a.lower(): a for a in avail}
        if norm.lower() in avail_map:
            return avail_map[norm.lower()]
        primary = norm.split("-", 1)[0].lower()
        if primary in avail_map:
            return avail_map[primary]
        for a in avail:
            if a.split("-", 1)[0].lower() == primary:
                return a
        return None

    def negotiate(self, accept_language: str | bytes | None) -> str:
        """Negotiate the best available locale from an ``Accept-Language`` header."""
        return negotiate_locale(
            accept_language,
            self.available_locales,
            default=self.default_locale,
        )

    def get_raw(self, key: str, *, locale: str | None = None) -> Any:
        """Return the raw catalog entry (string, nested dict, or plural spec) with fallback."""
        for loc in self._fallback_chain(locale):
            val = self.backend.get_message(loc, key)
            if val is not None:
                return val
        return None

    def t(
        self,
        key: str,
        *,
        locale: str | None = None,
        default: str | None = None,
        **params: Any,
    ) -> str:
        """Translate ``key`` for ``locale`` (with fallback to ``default_locale``)."""
        raw = self.get_raw(key, locale=locale)
        if isinstance(raw, Mapping):
            selected = _select_plural(raw, params.get("count", 1))
            if selected is not None:
                return _format_message(selected, params)
            return default if default is not None else key
        if raw is not None:
            return _format_message(str(raw), params)
        fallback_text = default if default is not None else key
        return _format_message(fallback_text, params)

    def tn(
        self,
        key: str,
        count: int | float,
        *,
        locale: str | None = None,
        default: str | None = None,
        **params: Any,
    ) -> str:
        """Translate a pluralized message ``key`` for ``count`` (auto-injects ``count`` param)."""
        fmt_params = {"count": count, **params}
        for loc in self._fallback_chain(locale):
            msg = self.backend.get_plural(loc, key, count)
            if msg is not None:
                return _format_message(msg, fmt_params)
        fallback_text = default if default is not None else key
        return _format_message(fallback_text, fmt_params)

    def accessor(self, locale: str | None = None) -> TranslationAccessor:
        """Build a :class:`TranslationAccessor` bound to ``locale``."""
        resolved = normalize_locale(locale) or self.default_locale
        return TranslationAccessor(self, resolved)

    def reload(self) -> None:
        """Reload underlying translation catalogs."""
        self.backend.reload()


def resolve_i18n(
    spec: str | os.PathLike[str] | Mapping[str, Mapping[str, Any]] | I18n | I18nBackend | None,
    *,
    default_locale: str = "en",
    options: dict[str, Any] | None = None,
) -> I18n | None:
    """Resolve an ``i18n`` argument passed to :class:`~oxi.oxiapp.OxiApp`."""
    if spec is None:
        return None
    if isinstance(spec, I18n):
        return spec
    opts = dict(options or {})
    if isinstance(spec, I18nBackend):
        return I18n(default_locale=default_locale, backend=spec, **opts)
    if isinstance(spec, Mapping):
        return I18n(default_locale=default_locale, catalogs=spec, **opts)
    if isinstance(spec, (str, os.PathLike)):
        return I18n(locales_dir=spec, default_locale=default_locale, **opts)
    raise TypeError(f"Unsupported i18n specification: {type(spec).__name__}")


__all__ = [
    "I18n",
    "I18nBackend",
    "DictI18nBackend",
    "JSONI18nBackend",
    "GettextI18nBackend",
    "TranslationAccessor",
    "normalize_locale",
    "parse_accept_language",
    "negotiate_locale",
    "resolve_i18n",
]
