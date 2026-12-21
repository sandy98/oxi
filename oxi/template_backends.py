# -*- coding: utf-8 -*-
"""Pluggable template engine backends for :class:`~oxi.oxiapp.OxiApp`.

Oxi follows a *"Batteries Included, Zero Lock-In"* philosophy:

* Out of the box, :class:`OxiApp` uses :class:`TinaTemplateBackend`
  (``"tina"`` / ``"oxi"`` / ``"light"``), backed by Oxi's zero-dependency
  :class:`~oxi.tina.template.TemplateLight` engine with mtime-validated caching,
  safe ``{#include ... #}`` expansion, and built-in filters.
* Applications needing template inheritance, macros, or an existing ecosystem
  can switch to Jinja2 (``"jinja2"``), Mako (``"mako"``), or any custom
  :class:`TemplateBackend` implementation (passed as an instance or
  ``"module:attr"`` import path) without changing route signatures.
"""

from __future__ import annotations

import asyncio
import importlib
import logging
import os
from typing import Any, Callable

logger = logging.getLogger("oxi.template")
logger.addHandler(logging.NullHandler())

try:
    from .tina.template import (
        TemplateLight,
        TemplateSyntaxError,
        clear_template_cache,
        compile_template,
        get_template_fullpath,
    )
except ImportError:
    from tina.template import (  # type: ignore
        TemplateLight,
        TemplateSyntaxError,
        clear_template_cache,
        compile_template,
        get_template_fullpath,
    )


class TemplateBackend:
    """Base interface for pluggable ``OxiApp`` template engines.

    Subclasses must implement :meth:`render` and :meth:`render_string`.
    Async variants (:meth:`arender` and :meth:`arender_string`) default to
    offloading the synchronous methods via ``asyncio.to_thread`` and may be
    overridden by engines with native async rendering (such as Jinja2 with
    ``enable_async=True``).
    """

    name: str = "custom"

    def __init__(self, template_dir: str = "templates") -> None:
        self.template_dir: str = os.path.abspath(template_dir)
        self.filters: dict[str, Callable[..., Any]] = {}
        self.globals: dict[str, Any] = {}

    def add_filter(self, name: str, func: Callable[..., Any]) -> None:
        """Register a template filter callable under ``name``."""
        self.filters[name] = func

    def add_global(self, name: str, value: Any) -> None:
        """Register a global variable or helper available to every template."""
        self.globals[name] = value

    def clear_cache(self) -> None:
        """Clear any compiled-template cache maintained by this backend."""

    def render(self, template_name: str, **context: Any) -> str:
        """Render a template file located under :attr:`template_dir`."""
        raise NotImplementedError

    def render_string(self, source: str, **context: Any) -> str:
        """Render a template directly from an in-memory ``source`` string."""
        raise NotImplementedError

    async def arender(self, template_name: str, **context: Any) -> str:
        """Asynchronously render a template file from :attr:`template_dir`."""
        return await asyncio.to_thread(self.render, template_name, **context)

    async def arender_string(self, source: str, **context: Any) -> str:
        """Asynchronously render a template from an in-memory ``source`` string."""
        return await asyncio.to_thread(self.render_string, source, **context)


class TinaTemplateBackend(TemplateBackend):
    """Zero-dependency default template backend powered by :class:`~oxi.tina.template.TemplateLight`.

    Features mtime-validated LRU compilation caching (auto-reloading when files
    or included partials change on disk), path-traversal and cycle-safe
    ``{#include ... #}`` directives, optional HTML auto-escaping, and
    per-backend filters/globals isolated from other app instances.

    Args:
        template_dir (str): Root directory for template files. Defaults to
            ``"templates"``.
        autoescape (bool): Enable HTML auto-escaping on ``{{ ... }}`` outputs
            (bypassable with ``|safe`` or :class:`~oxi.tina.template.Markup`).
            Defaults to ``False`` for backwards compatibility.
        use_cache (bool): Enable mtime-validated compiled-template caching.
            Defaults to ``True``.
    """

    name: str = "tina"

    def __init__(
        self,
        template_dir: str = "templates",
        *,
        autoescape: bool = False,
        use_cache: bool = True,
    ) -> None:
        super().__init__(template_dir=template_dir)
        self.autoescape = bool(autoescape)
        self.use_cache = bool(use_cache)

    def _merged_context(self, context: dict[str, Any]) -> dict[str, Any]:
        merged: dict[str, Any] = {}
        if self.filters:
            merged.update(self.filters)
        if self.globals:
            merged.update(self.globals)
        if context:
            merged.update(context)
        return merged

    def clear_cache(self) -> None:
        clear_template_cache()

    def render(self, template_name: str, **context: Any) -> str:
        fullpath = get_template_fullpath(template_name, template_dir=self.template_dir)
        if not os.path.isfile(fullpath):
            raise FileNotFoundError(
                f"Template '{template_name}' not found in '{self.template_dir}'."
            )
        compiled = compile_template(
            template_name,
            template_dir=self.template_dir,
            autoescape=self.autoescape,
            use_cache=self.use_cache,
        )
        if compiled is None:
            return ""
        return compiled.render(**self._merged_context(context))

    def render_string(self, source: str, **context: Any) -> str:
        compiled = compile_template(
            source,
            template_dir=self.template_dir,
            autoescape=self.autoescape,
            use_cache=self.use_cache,
        )
        if compiled is None:
            return ""
        return compiled.render(**self._merged_context(context))


class Jinja2TemplateBackend(TemplateBackend):
    """Optional Jinja2 template backend (requires ``pip install jinja2``).

    Provides full Jinja2 template inheritance (``{% extends %}`` /
    ``{% block %}``), macros, automatic HTML/XML escaping, and optional native
    async rendering (``enable_async=True``).

    Args:
        template_dir (str): Root directory for ``FileSystemLoader``.
        autoescape (bool | Callable): Passed to ``jinja2.Environment``. When
            ``True`` (default), uses ``select_autoescape(["html", "htm", "xml"])``.
        auto_reload (bool): Reload modified templates automatically. Defaults
            to ``True``.
        enable_async (bool): Enable Jinja2's native ``render_async()`` inside
            :meth:`arender` / :meth:`arender_string`. Defaults to ``False``.
        **env_options: Additional keyword arguments forwarded to
            ``jinja2.Environment``.
    """

    name: str = "jinja2"

    def __init__(
        self,
        template_dir: str = "templates",
        *,
        autoescape: Any = True,
        auto_reload: bool = True,
        enable_async: bool = False,
        **env_options: Any,
    ) -> None:
        super().__init__(template_dir=template_dir)
        try:
            import jinja2
        except ImportError as exc:
            raise ImportError(
                "Jinja2TemplateBackend requires the 'jinja2' package. "
                "Install it with: pip install jinja2"
            ) from exc

        if autoescape is True:
            autoescape = jinja2.select_autoescape(
                enabled_extensions=("html", "htm", "xml"),
                default_for_string=True,
            )
        self.enable_async = bool(enable_async)
        self.env = jinja2.Environment(
            loader=jinja2.FileSystemLoader(self.template_dir),
            autoescape=autoescape,
            auto_reload=auto_reload,
            enable_async=self.enable_async,
            **env_options,
        )

    def add_filter(self, name: str, func: Callable[..., Any]) -> None:
        super().add_filter(name, func)
        self.env.filters[name] = func

    def add_global(self, name: str, value: Any) -> None:
        super().add_global(name, value)
        self.env.globals[name] = value

    def clear_cache(self) -> None:
        if self.env.cache is not None:
            self.env.cache.clear()

    def render(self, template_name: str, **context: Any) -> str:
        if self.enable_async:
            raise RuntimeError(
                "Jinja2TemplateBackend was initialized with enable_async=True; "
                "use 'await app.render(...)' or 'await backend.arender(...)'."
            )
        return self.env.get_template(template_name).render(**context)

    def render_string(self, source: str, **context: Any) -> str:
        if self.enable_async:
            raise RuntimeError(
                "Jinja2TemplateBackend was initialized with enable_async=True; "
                "use 'await app.render_string(...)' or 'await backend.arender_string(...)'."
            )
        return self.env.from_string(source).render(**context)

    async def arender(self, template_name: str, **context: Any) -> str:
        if self.enable_async:
            return await self.env.get_template(template_name).render_async(**context)
        return await super().arender(template_name, **context)

    async def arender_string(self, source: str, **context: Any) -> str:
        if self.enable_async:
            return await self.env.from_string(source).render_async(**context)
        return await super().arender_string(source, **context)


class MakoTemplateBackend(TemplateBackend):
    """Optional Mako template backend (requires ``pip install mako``).

    Args:
        template_dir (str): Root directory for ``mako.lookup.TemplateLookup``.
        **lookup_options: Additional keyword arguments forwarded to
            ``TemplateLookup``.
    """

    name: str = "mako"

    def __init__(
        self,
        template_dir: str = "templates",
        **lookup_options: Any,
    ) -> None:
        super().__init__(template_dir=template_dir)
        try:
            from mako.lookup import TemplateLookup
            from mako.template import Template as MakoTemplate
        except ImportError as exc:
            raise ImportError(
                "MakoTemplateBackend requires the 'mako' package. "
                "Install it with: pip install mako"
            ) from exc

        self._mako_template_cls = MakoTemplate
        lookup_options.setdefault("input_encoding", "utf-8")
        lookup_options.setdefault("strict_undefined", False)
        self.lookup = TemplateLookup(directories=[self.template_dir], **lookup_options)

    def _merged_context(self, context: dict[str, Any]) -> dict[str, Any]:
        merged: dict[str, Any] = {}
        if self.filters:
            merged.update(self.filters)
        if self.globals:
            merged.update(self.globals)
        if context:
            merged.update(context)
        return merged

    def render(self, template_name: str, **context: Any) -> str:
        tpl = self.lookup.get_template(template_name)
        return str(tpl.render(**self._merged_context(context)))

    def render_string(self, source: str, **context: Any) -> str:
        tpl = self._mako_template_cls(source, lookup=self.lookup)
        return str(tpl.render(**self._merged_context(context)))


_BUILTIN_TEMPLATE_BACKENDS = ("tina", "oxi", "light", "jinja2", "jinja", "mako")


def resolve_template_backend(
    spec: str | TemplateBackend | None,
    *,
    template_dir: str = "templates",
    options: dict[str, Any] | None = None,
) -> TemplateBackend:
    """Resolve a template backend name, ``"module:attr"`` path, or instance.

    Supported values for ``spec``:

    * ``None`` / ``"tina"`` / ``"oxi"`` / ``"light"``:
      :class:`TinaTemplateBackend` (zero-dependency default).
    * ``"jinja2"`` / ``"jinja"``: :class:`Jinja2TemplateBackend`.
    * ``"mako"``: :class:`MakoTemplateBackend`.
    * ``"module.path:Attr"``: Custom :class:`TemplateBackend` subclass,
      instance, or factory callable.
    * An existing :class:`TemplateBackend` instance (returned as-is).

    Args:
        spec (str | TemplateBackend | None): Backend selector or instance.
        template_dir (str): Template directory passed to built-in or custom
            backend constructors. Defaults to ``"templates"``.
        options (dict | None): Extra keyword arguments forwarded to the
            backend constructor.

    Returns:
        TemplateBackend: Ready-to-use template backend instance.

    Raises:
        ValueError: If ``spec`` is unknown or does not resolve to a valid
            :class:`TemplateBackend`.
    """
    if isinstance(spec, TemplateBackend):
        return spec

    opts = dict(options or {})
    if spec is None:
        return TinaTemplateBackend(template_dir=template_dir, **opts)

    if not isinstance(spec, str) or not spec.strip():
        raise ValueError(
            f"Invalid template backend {spec!r}. Expected a TemplateBackend instance, "
            f"one of {_BUILTIN_TEMPLATE_BACKENDS}, or a 'module:attr' import path."
        )

    raw = spec.strip()
    key = raw.lower()

    if key in ("tina", "oxi", "light"):
        return TinaTemplateBackend(template_dir=template_dir, **opts)
    if key in ("jinja2", "jinja"):
        return Jinja2TemplateBackend(template_dir=template_dir, **opts)
    if key == "mako":
        return MakoTemplateBackend(template_dir=template_dir, **opts)

    if ":" in raw:
        mod_name, attr_name = raw.split(":", 1)
        mod = importlib.import_module(mod_name.strip())
        target = getattr(mod, attr_name.strip())
        if isinstance(target, TemplateBackend):
            return target
        if callable(target):
            instance = target(template_dir=template_dir, **opts)
            if not isinstance(instance, TemplateBackend):
                raise ValueError(
                    f"Custom template backend '{raw}' must return a TemplateBackend instance."
                )
            return instance
        raise ValueError(
            f"Custom template backend '{raw}' must be a TemplateBackend instance or callable."
        )

    raise ValueError(
        f"Unknown template backend {spec!r}. Valid built-ins: "
        f"{', '.join(_BUILTIN_TEMPLATE_BACKENDS)} (or 'module:attr')."
    )
