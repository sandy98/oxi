#! -*- coding: utf_8 -*-

import asyncio, enum, hashlib, html as _html, inspect, json, logging, os, random, re, threading
from collections import OrderedDict
from io import StringIO
from typing import Any
from urllib.parse import quote as _url_quote
import xml.etree.ElementTree as ET
from xml.dom import minidom
from html.parser import HTMLParser

logger = logging.getLogger("oxi.template")
logger.addHandler(logging.NullHandler())

try:
    from . import __version__ as tina_version
    from .tinaserver import TinaHandler
    from .utils import SmartDict, aopen
except ImportError:
    try:
        from tina import __version__ as tina_version  # type: ignore[import-not-found]
        from tina.tinaserver import TinaHandler  # type: ignore[import-not-found]
        from tina.utils import SmartDict, aopen  # type: ignore[import-not-found]
    except ImportError:
        from __init__ import __version__ as tina_version  # type: ignore[import-not-found]
        from tinaserver import TinaHandler  # type: ignore[import-not-found]
        from utils import SmartDict, aopen  # type: ignore[import-not-found]
       
#############################################################################################################################

class Carets(enum.Enum):
    CARET_UP = "&#9650;"
    CARET_DOWN = "&#9660;"

MenuColors = {
    'MAINBACKNORMAL':  "#676767",
    'MAINBACKSELECTED':  "steelblue",
    'MAINFORENORMAL':  "#ffffff",
    'MAINFORESELECTED':  "#020582",
    'ITEMBACKNORMAL':  "#f9f9f9",
    'ITEMBACKSELECTED':  "#dddddd",
    'ITEMFORENORMAL':  "#000000",
    'ITEMFORESELECTED':  "#020281",
}


class Menu:
    """
    Handles menu display stuff
    """

    mainBack = MenuColors.get("MAINBACKNORMAL")
    mainBackSelected = MenuColors.get("MAINBACKSELECTED")
    itemBack = MenuColors.get("ITEMBACKNORMAL")
    itemBackSelected = MenuColors.get("ITEMBACKSELECTED")

    style = """
    .navbar {{
        overflow: hidden;
        background-color: {0};
    }}

    .navheader {{
        color: #e4e4e4; 
        font-size: 150%; 
        font-weight: bold;
        float: left;
        display: flex;
        flex-direction: row;
        align-items: center;
        padding: 10px;
    }}

    .navbar a {{
        float: left;
        font-size: 16px;
        color: white;
        text-align: center;
        padding: 14px 16px;
        text-decoration: none;
    }}

    .dropdown {{
        float: left;
        overflow: hidden;
    }}

    .dropdown .dropbtn {{
        font-size: 16px;
        border: none;
        outline: none;
        color: white;
        padding: 14px 16px;
        background-color: inherit;
        font-family: inherit;
        margin: 0;
    }}

    .navbar a:hover, .dropdown:hover .dropbtn {{
        background-color: {1};
    }}

    .dropdown-content {{
        display: none;
        position: absolute;
        background-color: {2};
        min-width: 160px;
        box-shadow: 0px 8px 16px 0px rgba(0,0,0,0.2);
        z-index: 1;
    }}

    .dropdown-content a {{
        float: none;
        color: black;
        padding: 12px 16px;
        text-decoration: none;
        display: block;
        text-align: left;
    }}

    .dropdown-content a:hover {{
        background-color: {3};
    }}

    .dropdown:hover .dropdown-content {{
        display: block;
    }}
    """

    @classmethod
    def getStyle(cls, mB = mainBack, mBS= mainBackSelected, iB= itemBack, iBS= itemBackSelected):
        return cls.style.format(mB, mBS, iB, iBS)


class MenuItem(Menu):
    def __init__(self, label: str, href: str):
        self.label = label
        self.href = href

    def __repr__(self):
        return '<a href="{0}">{1}</a>'.format(self.href, self.label)

class MenuSep(MenuItem):
    def __init__(self):
        super().__init__('', '')

    def __repr__(self):
        return '<hr>'


class DropdownMenu(Menu):
    def __init__(self, label="Dropdown", items: list[MenuItem] | None = None):
        self.label = label
        self.items: list[MenuItem] = items or []

    def addItem(self, item: MenuItem):
        if not isinstance(item, (MenuItem, DropdownMenu)):
            return False
        else:
            self.items.append(item)
            return True

    def __repr__(self):
        parts = []
        prefix = f"""
        <div class="dropdown">
            <button class="dropbtn">{self.label}
            <!--<i class="fa fa-caret-down"></i>-->
            <i style="font-size: 75%;">&nbsp;&#9660;</i>
            </button>
            <div class="dropdown-content">
        """
        parts.append(prefix)
        for i in self.items:
            parts.append(str(i))
        suffix = """
            </div>
        </div>
        """
        parts.append(suffix)
        return "".join(parts)


class MenuBar:

    def __init__(self, items: list[Menu] | None = None, mB=Menu.mainBack, mBS=Menu.mainBackSelected, iB=Menu.itemBack, iBS=Menu.itemBackSelected):
        self.items = items or []
        self.mB = mB
        self.mBS = mBS
        self.iB = iB
        self.iBS = iBS

    def setBackground(self, color):
        self.mB = color
        
    def addItem(self, item: MenuItem):
        if not isinstance(item, (MenuItem, DropdownMenu)):
            return False
        else:
            self.items.append(item)
            return True

    def __repr__(self):
        parts = []
        for i in self.items:
            parts.append(str(i))
        joined = "".join(parts)
        return f'<style>{Menu.getStyle(self.mB, self.mBS, self.iB, self.iBS)}</style><div class="navbar">{joined}</div>'


class NavBar(MenuBar):

    def __init__(self, head: str | None = None, items: list[Menu] | None = None):
        super().__init__(items)
        self.head = head or ''

    def __repr__(self):
        parentrepr = super().__repr__()
        replace = f'<div class="navbar"><div class="navheader">&nbsp;{self.head}&nbsp;&nbsp;&nbsp;</div>'
        return parentrepr.replace('<div class="navbar">', replace)
    

class Head:
    def __init__(self, title: str, links: list[str] | None = None, styles: list[str] | None = None, scripts: list[str] | None = None):
        self.title = title
        self.links = links or []
        self.styles = styles or []
        self.scripts = scripts or []

    @property
    def links_list(self) -> str:
        return('\n'.join(self.links))

    @property
    def styles_list(self) -> str:
        return('\n'.join(self.styles))

    @property
    def scripts_list(self) -> str:
        return('\n'.join(self.scripts))

    def add_item(self, item_type: str = 'script', content: str = ''):
        if item_type == 'link':
            target_list = self.links
        elif item_type == 'style':
            target_list = self.styles
        elif item_type == 'script':
            target_list = self.scripts
        else:
            return False
        target_list.append(f"{content}")
        return True
    
    def __repr__(self):
        return """
        <head>
            <meta charset="utf-8">
            <title>{0}</title>
            <meta name="viewport" content="width=device-width, initial-scale=1.0, shrink-to-fit=no">
            <!--LINKS-->\n{1}
            <!--STYLES-->\n{2}
            <!--SCRIPTS-->\n{3}
        </head>
        """.format(self.title, self.links_list, self.styles_list, self.scripts_list )


class Body:
    def __init__(self, navbar: NavBar | None = None, font_family: str = "sans-serif"):
        self.navbar = navbar
        self.font_family = font_family

    def __repr__(self):
        retval =  '<body style="font-family: ' + self.font_family + ';">'
        retval += '<div id="main">'
        retval += str(self.navbar) if self.navbar else ''
        retval += ' <div id="contents">'
        retval += '  {{ contents }}'
        retval += '</div>'
        retval += '</div>'
        retval += '</body>'
        
        return retval


class HTMLApp:
    def __init__(self, head: Head, body: Body, lang: str = 'en'):
        self.lang = lang
        self.head = head
        self.body = body

    def __repr__(self):
        return f"""
        <!DOCTYPE html>
        <html lang={self.lang}>
        {repr(self.head)}
        {repr(self.body)}
        </html>
        """


#############################################################################################################################

######################################################################################

# Templates related code

class CodeBuilder:
    """Build source code conveniently."""

    def __init__(self, indent=0):
        self.code = []
        self.indent_level = indent

    def add_line(self, line):
        """Add a line of source to the code.
        Indentation and newline will be added for you, don't provide them.
        """
        self.code.extend([" " * self.indent_level, line, "\n"])

    INDENT_STEP = 4      # PEP8 says so!

    def indent(self):
        """Increase the current indent for following lines."""
        self.indent_level += self.INDENT_STEP

    def dedent(self):
        """Decrease the current indent for following lines."""
        self.indent_level -= self.INDENT_STEP

    def add_section(self):
        """Add a section, a sub-CodeBuilder."""
        section = CodeBuilder(self.indent_level)
        self.code.append(section)
        return section

    def __str__(self):
        return "".join(str(c) for c in self.code)

    def get_globals(self):
        """Execute the code, and return a dict of globals it defines."""
        # A check that the caller really finished all the blocks they started.
        assert self.indent_level == 0
        # Get the Python source as a single string.
        python_source = str(self)
        # Execute the source, defining globals, and return them.
        global_namespace = {}
        exec(python_source, global_namespace)
        return global_namespace


class TemplateSyntaxError(Exception):
    """Raised when a ``TemplateLight`` template contains invalid syntax or an unsafe include."""
    pass


class Markup(str):
    """String subclass marking content as already HTML-safe (exempt from auto-escaping)."""
    pass


def escape_html(value) -> Markup:
    """HTML-escape ``value`` unless it is already wrapped in :class:`Markup`."""
    if isinstance(value, Markup):
        return value
    if value is None:
        return Markup("")
    return Markup(_html.escape(str(value), quote=True))


def safe(value) -> Markup:
    """Mark ``value`` as safe HTML so auto-escaping will not escape it."""
    if isinstance(value, Markup):
        return value
    return Markup("" if value is None else str(value))


def _split_pipes(expr: str) -> list[str]:
    """Split a template expression on top-level ``|`` pipe operators (respecting quotes)."""
    parts: list[str] = []
    buf: list[str] = []
    quote: str | None = None
    i = 0
    n = len(expr)
    while i < n:
        ch = expr[i]
        if quote is not None:
            buf.append(ch)
            if ch == "\\" and i + 1 < n:
                i += 1
                buf.append(expr[i])
            elif ch == quote:
                quote = None
        else:
            if ch in ("'", '"'):
                quote = ch
                buf.append(ch)
            elif ch == "|":
                # Preserve Python '||' if ever written, though not valid Python
                if i + 1 < n and expr[i + 1] == "|":
                    buf.append("||")
                    i += 1
                else:
                    parts.append("".join(buf).strip())
                    buf = []
            else:
                buf.append(ch)
        i += 1
    parts.append("".join(buf).strip())
    return parts


class TemplateLight:

    test_tpl = """
        <h2> Hello, I am {{ user  }}. </h2>
        <p>These are my favourite teams, in no particular order.<p>
        <p>
          <ul>
            {% for team in teams %}
              <li> {{ team }} </li>
            {% endfor %}
          </ul>
        </p>
        """

    def __init__(self, text, autoescape: bool = False, **contexts):
        """Construct a ``TemplateLight`` with the given ``text``.

        Args:
            text (str): Raw template source string.
            autoescape (bool): When ``True``, all ``{{ ... }}`` expressions are
                HTML-escaped via :func:`escape_html` unless wrapped in
                :class:`Markup` (or piped through ``|safe``). Defaults to
                ``False`` for backwards compatibility.
            **contexts: Default filter/global key-value pairs for rendering.
        """
        self._template_text = text
        self.autoescape = bool(autoescape)
        self.context = {}
        self.context.update(contexts)
        self.all_vars = set()
        self.loop_vars = set()

        code = CodeBuilder()
        code.add_line("def render_function(context, do_dots, to_out):")
        code.indent()
        vars_code = code.add_section()
        code.add_line("result = []")
        code.add_line("append_result = result.append")
        code.add_line("extend_result = result.extend")

        buffered = []

        def flush_output():
            """Force ``buffered`` to the code builder."""
            if len(buffered) == 1:
                code.add_line("append_result(%s)" % buffered[0])
            elif len(buffered) > 1:
                code.add_line("extend_result([%s])" % ", ".join(buffered))
            del buffered[:]

        ops_stack = []
        tokens = re.split(r"(?s)({{.*?}}|{%.*?%}|{#.*?#})", text)

        for token in tokens:
            if token.startswith('{#'):
                # Comment: ignore it and move on.
                continue
            elif token.startswith('{{'):
                # An expression to evaluate.
                inner = token[2:-2].strip()
                if not inner:
                    self._syntax_error("Empty expression tag", token)
                expr = self._expr_code(inner)
                buffered.append("to_out({0})".format(expr))
            elif token.startswith('{%'):
                # Action tag: split into words and parse further.
                flush_output()
                tag_body = token[2:-2].strip()
                if not tag_body:
                    self._syntax_error("Empty action tag", token)
                words = tag_body.split()
                if words[0] == 'if':
                    if len(words) < 2:
                        self._syntax_error("Don't understand if", token)
                    ops_stack.append('if')
                    code.add_line("if {0}:".format(
                        self._expr_code(' '.join(words[1:]))))
                    code.indent()
                elif words[0] == 'elif':
                    if len(words) < 2:
                        self._syntax_error("Don't understand elif", token)
                    if not ops_stack:
                        self._syntax_error(
                            "'elif' without previous 'if'", token)
                    start_what = ops_stack.pop()
                    if start_what != "if":
                        self._syntax_error(
                            "'elif' without previous 'if'", token)
                    ops_stack.append('if')
                    code.dedent()
                    code.add_line("elif {0}:".format(
                        self._expr_code(' '.join(words[1:]))))
                    code.indent()
                elif words[0] == 'else':
                    if len(words) != 1:
                        self._syntax_error("Don't understand else", token)
                    if not ops_stack:
                        self._syntax_error(
                            "'Else' without previous 'if'", token)
                    start_what = ops_stack.pop()
                    if start_what != "if":
                        self._syntax_error(
                            "'Else' without previous 'if'", token)
                    ops_stack.append('else')
                    code.dedent()
                    code.add_line("else:")
                    code.indent()
                elif words[0] == 'for':
                    # Parse: {% for k, v in iterable_expr %}
                    for_body = tag_body[3:].strip()
                    in_idx = for_body.rfind(" in ")
                    if in_idx == -1:
                        self._syntax_error("Don't understand for", token)
                    targets_str = for_body[:in_idx].strip()
                    iter_expr = for_body[in_idx + 4:].strip()
                    if not targets_str or not iter_expr:
                        self._syntax_error("Don't understand for", token)
                    loopvars = [v.strip() for v in targets_str.split(",") if v.strip()]
                    if not loopvars:
                        self._syntax_error("Don't understand for", token)
                    ops_stack.append('for')
                    for loopvar in loopvars:
                        self._variable(loopvar, self.loop_vars)
                    deco_loopvars = [f"c_{v}" for v in loopvars]
                    line_to_add = "for {0} in {1}:".format(
                        ", ".join(deco_loopvars), self._expr_code(iter_expr))
                    code.add_line(line_to_add)
                    code.indent()
                elif words[0].startswith('end'):
                    if len(words) != 1:
                        self._syntax_error("Don't understand end", token)
                    end_what = words[0][3:]
                    if not ops_stack:
                        self._syntax_error("Too many ends", token)
                    start_what = ops_stack.pop()
                    if (start_what != end_what) and (start_what != "else" or end_what != "if"):
                        self._syntax_error("Mismatched end tag", end_what)
                    code.dedent()
                else:
                    self._syntax_error("Don't understand tag", words[0])
            else:
                # Literal content. If it isn't empty, output it verbatim.
                if token:
                    buffered.append(repr(token))

        if ops_stack:
            self._syntax_error("Unmatched action tag", ops_stack[-1])

        flush_output()

        for var_name in self.all_vars - self.loop_vars:
            vars_code.add_line("c_%s = context[%r]" % (var_name, var_name))

        code.add_line("return ''.join(result)")
        code.dedent()

        self._code = code
        self._render_function = code.get_globals()['render_function']

    @staticmethod
    def _is_string(name):
        pattrn = r"""^(\"|\')(.*?)\1$"""
        return re.match(pattrn, name)

    @staticmethod
    def _is_reserved(name):
        if name == "true":
            name = "True"
        if name == "false":
            name = "False"
#        if name == "null" or name == "nil":
#            name = "None"
        return name in ["|", "if", "else", "and", "or", "not", "in", "is", "True", "False", "None"]

    @staticmethod
    def _is_variable(name):
        if TemplateLight._is_reserved(name) or TemplateLight._is_string(name):
            return False
        pattrn = r"(?P<varname>[_a-zA-Z][_a-zA-Z0-9]*)(?P<subscript>\[(?P<subvar>.+)\])?$"
        return re.match(pattrn, name)

    def _variable(self, name, vars_set):
        """Track that `name` is used as a variable.
        Adds the name to `vars_set`, a set of variable names.
        Raises an syntax error if `name` is not a valid name.
        """
        m = self._is_variable(name)
        if not m:
            self._syntax_error("Not a valid name", name)
        d = m.groupdict()
        vars_set.add(d.get("varname"))
        #subvar = d.get("subvar")
        # if subvar and self._is_variable(subvar):
        #    vars_set.add(self._expr_code(subvar))

    def _expr_code(self, expr):
        """Generate a Python expression for ``expr``."""
        pipes = _split_pipes(expr)
        if len(pipes) > 1:
            code = self._expr_code(pipes[0])
            for func in pipes[1:]:
                if not func:
                    self._syntax_error("Empty filter name", expr)
                self._variable(func, self.all_vars)
                code = "c_%s(%s)" % (func, code)
        elif "." in expr and not self._is_string(expr.strip()):
            dots = expr.split(".")
            code = self._expr_code(dots[0])
            args = ", ".join(repr(d) for d in dots[1:])
            code = "do_dots(%s, %s)" % (code, args)
        else:
            subexprs = expr.split()
            code = ""
            for subexpr in subexprs:
                m = self._is_variable(subexpr)
                if m:
                    self._variable(subexpr, self.all_vars)
                    d = m.groupdict()
                    varname = f"c_{d.get('varname')}"
                    subscript = d.get('subscript', '')
                    if subscript:
                        subvar = d.get('subvar')
                        if subvar and self._is_variable(subvar):
                            subscript = subscript.replace(
                                subvar, f"c_{subvar}")
                    code += "{0}{1} ".format(varname,
                                             subscript if subscript else "")
                else:
                    code += f"{subexpr} "
        return code

    def _syntax_error(self, msg, thing):
        """Raise a syntax error using ``msg``, and showing ``thing``."""
        raise TemplateSyntaxError("%s: %r" % (msg, thing))

    def _do_dots(self, value: Any, *dots: Any) -> Any:
        """Evaluate dotted expressions at runtime."""
        for dot in dots:
            try:
                value = getattr(value, dot)
            except AttributeError:
                if isinstance(value, (list, tuple)) and isinstance(dot, str) and dot.isnumeric():
                    value = value[int(dot)]
                else:
                    target: Any = value
                    value = target[dot]
            if callable(value):
                value = value()
        return value

    def render(self, **context):
        """Render this template by applying it to ``context``.

        Args:
            **context: Variables and filters for this render call.

        Returns:
            str: Rendered output string.
        """
        render_context = dict(self.template_filters)
        if self.context:
            render_context.update(self.context)
        if context:
            render_context.update(context)
        to_out = escape_html if self.autoescape else str
        return self._render_function(render_context, self._do_dots, to_out)

    template_filters = {}

TemplateLight.template_filters['title'] = str.title
TemplateLight.template_filters['capitalize'] = str.capitalize
TemplateLight.template_filters['upper'] = str.upper
TemplateLight.template_filters['lower'] = str.lower
TemplateLight.template_filters['toJson'] = lambda x: json.dumps(x, ensure_ascii=False)
TemplateLight.template_filters['escape'] = escape_html
TemplateLight.template_filters['e'] = escape_html
TemplateLight.template_filters['safe'] = safe
TemplateLight.template_filters['trim'] = lambda x: "" if x is None else str(x).strip()
TemplateLight.template_filters['length'] = len
TemplateLight.template_filters['urlencode'] = lambda x: _url_quote("" if x is None else str(x), safe="")

_TEMPLATE_CACHE_LOCK = threading.Lock()
_TEMPLATE_CACHE_MAX = 128
# File cache: (abs_path, autoescape) -> (deps_mtimes_tuple, TemplateLight)
_FILE_TEMPLATE_CACHE: OrderedDict[tuple[str, bool], tuple[tuple[tuple[str, float], ...], TemplateLight]] = OrderedDict()
# String cache: (sha256_hex, template_dir, autoescape) -> (deps_mtimes_tuple, TemplateLight)
_STR_TEMPLATE_CACHE: OrderedDict[tuple[str, str, bool], tuple[tuple[tuple[str, float], ...], TemplateLight]] = OrderedDict()


def clear_template_cache() -> None:
    """Clear the compiled ``TemplateLight`` file and string caches."""
    with _TEMPLATE_CACHE_LOCK:
        _FILE_TEMPLATE_CACHE.clear()
        _STR_TEMPLATE_CACHE.clear()


def _cache_put(cache: OrderedDict, key, value) -> None:
    cache[key] = value
    cache.move_to_end(key)
    while len(cache) > _TEMPLATE_CACHE_MAX:
        cache.popitem(last=False)


def _deps_valid(deps_mtimes: tuple[tuple[str, float], ...]) -> bool:
    for dep_path, saved_mtime in deps_mtimes:
        try:
            if os.path.getmtime(dep_path) != saved_mtime:
                return False
        except OSError:
            return False
    return True


def _snapshot_mtimes(paths: list[str]) -> tuple[tuple[str, float], ...]:
    snap = []
    for p in paths:
        try:
            snap.append((p, os.path.getmtime(p)))
        except OSError:
            snap.append((p, -1.0))
    return tuple(snap)


def get_template_dir(template_dir: str | None = None) -> str:
    """Return the absolute path to the active templates directory."""
    if template_dir is not None:
        return os.path.abspath(template_dir)
    templates_root = (TinaHandler.config or {}).get('template-dir', 'templates')
    return os.path.abspath(os.path.join(os.getcwd(), templates_root))


def get_template_fullpath(template_file: str, template_dir: str | None = None) -> str:
    """Resolve ``template_file`` inside ``template_dir`` while rejecting path traversal."""
    base_dir = os.path.realpath(get_template_dir(template_dir))
    candidate = os.path.realpath(os.path.join(base_dir, template_file))
    try:
        inside = os.path.commonpath([base_dir, candidate]) == base_dir
    except ValueError:
        inside = False
    if not inside:
        raise TemplateSyntaxError(
            f"Template path escapes template directory: {template_file!r}"
        )
    return candidate


def _load_template_sync(template_filename: str, template_dir: str | None = None) -> str:
    path = get_template_fullpath(template_filename, template_dir=template_dir)
    with open(path, "r", encoding="utf-8") as fp:
        return fp.read()


def load_template(template_filename: str, template_dir: str | None = None) -> str:
    """Read a template file synchronously as UTF-8 from the templates directory."""
    return _load_template_sync(template_filename, template_dir=template_dir)


async def load_template_async(template_filename: str, template_dir: str | None = None) -> str:
    """Read a template file asynchronously in a worker thread."""
    return await asyncio.to_thread(_load_template_sync, template_filename, template_dir)


_INCLUDE_RE = re.compile(r"\{#\s*include\b([^#}]*)#?\}")
_EXTENDS_RE = re.compile(r"\{#\s*extends\s+([^\s#}]+)\s*#?\}")
_BLOCK_TAG_RE = re.compile(r"\{#\s*(block|endblock)\b([^#}]*)#?\}")
_SUPER_RE = re.compile(r"\{#\s*super\s*#?\}|\{\{\s*super\(\s*\)\s*\}\}")
_BLOCK_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _expand_includes(
    tpl_str: str,
    *,
    template_dir: str | None = None,
    seen: frozenset[str] = frozenset(),
    deps: list[str] | None = None,
) -> str:
    """Expand ``{#include filename #}`` directives recursively with traversal & cycle guards."""
    def _replace(match: re.Match[str]) -> str:
        arg = match.group(1).strip()
        if not arg:
            raise TemplateSyntaxError("Include directive must refer to a file")
        inc_file = re.split(r"\s+", arg)[0].strip("\"'")
        if not inc_file:
            raise TemplateSyntaxError("Include directive must refer to a file")
        fullpath = get_template_fullpath(inc_file, template_dir=template_dir)
        if fullpath in seen:
            raise TemplateSyntaxError(f"Circular template include detected: {inc_file!r}")
        if os.path.exists(fullpath) and os.path.isfile(fullpath):
            if deps is not None:
                deps.append(fullpath)
            with open(fullpath, "r", encoding="utf-8") as fp:
                new_tpl_str = fp.read()
            return _expand_includes(
                new_tpl_str,
                template_dir=template_dir,
                seen=seen | {fullpath},
                deps=deps,
            )
        return match.group(0)

    return _INCLUDE_RE.sub(_replace, tpl_str)


def _parse_block_tree(tpl_str: str) -> list[tuple]:
    """Parse ``{#block name #} ... {#endblock #}`` tags into a balanced AST."""
    root: list[tuple] = []
    stack: list[tuple[str, list[tuple]]] = []  # [(block_name, children_list), ...]
    pos = 0

    for match in _BLOCK_TAG_RE.finditer(tpl_str):
        start, end = match.span()
        target = stack[-1][1] if stack else root
        if start > pos:
            target.append(("text", tpl_str[pos:start]))

        kind = match.group(1)
        arg = match.group(2).strip()
        if kind == "block":
            if not arg or not _BLOCK_NAME_RE.match(arg):
                raise TemplateSyntaxError(f"Invalid block name in directive: {match.group(0)!r}")
            children: list[tuple] = []
            target.append(("block", arg, children))
            stack.append((arg, children))
        else:  # endblock
            if not stack:
                raise TemplateSyntaxError(f"Unexpected endblock without matching block: {match.group(0)!r}")
            open_name, _ = stack.pop()
            if arg and arg != open_name:
                raise TemplateSyntaxError(
                    f"Mismatched endblock name {arg!r} for open block {open_name!r}"
                )
        pos = end

    if stack:
        open_name = stack[-1][0]
        raise TemplateSyntaxError(f"Unclosed block tag: {open_name!r}")

    if pos < len(tpl_str):
        root.append(("text", tpl_str[pos:]))
    return root


def _render_block_nodes(nodes: list[tuple], overrides: dict[str, str] | None = None) -> str:
    """Render parsed block AST, applying ``overrides`` and resolving ``{#super #}`` / ``{{ super() }}``."""
    out: list[str] = []
    for node in nodes:
        if node[0] == "text":
            out.append(node[1])
        else:
            _, name, children = node
            default_body = _render_block_nodes(children, overrides)
            if overrides is not None and name in overrides:
                resolved = _SUPER_RE.sub(lambda _m, d=default_body: d, overrides[name])
                out.append(resolved)
            else:
                out.append(default_body)
    return "".join(out)


def _extract_raw_blocks(nodes: list[tuple], out: dict[str, str]) -> None:
    """Collect block definitions from a child template's parsed block AST."""
    for node in nodes:
        if node[0] == "block":
            _, name, children = node
            # Preserve nested block content cleanly while recording top-level & nested overrides
            out[name] = _render_block_nodes(children, None)
            _extract_raw_blocks(children, out)


def preprocess_template(
    tpl_str=TemplateLight.test_tpl,
    *,
    template_dir: str | None = None,
    _seen: frozenset[str] | None = None,
    _deps: list[str] | None = None,
) -> str:
    """Expand ``{#include ... #}``, ``{#extends ... #}``, and ``{#block ... #}`` directives.

    Supports single- and multi-level template inheritance (``{#extends "layout.html" #}``),
    named/nested blocks (``{#block contents #} ... {#endblock #}``), ``{#super #}`` /
    ``{{ super() }}``, path-traversal protection, circular include/inheritance guards,
    and full dependency tracking for mtime-validated template caching.
    """
    seen = _seen or frozenset()
    expanded = _expand_includes(tpl_str, template_dir=template_dir, seen=seen, deps=_deps)

    # Walk the {#extends ... #} chain from child -> parent -> ... -> root base
    chain: list[str] = []
    current = expanded
    cur_seen = seen

    while True:
        ext_matches = list(_EXTENDS_RE.finditer(current))
        if len(ext_matches) > 1:
            raise TemplateSyntaxError("Multiple {#extends ... #} directives in the same template")
        if not ext_matches:
            chain.append(current)
            break

        ext_match = ext_matches[0]
        parent_file = ext_match.group(1).strip("\"'")
        if not parent_file:
            raise TemplateSyntaxError("Extends directive must refer to a file")

        parent_path = get_template_fullpath(parent_file, template_dir=template_dir)
        if parent_path in cur_seen:
            raise TemplateSyntaxError(f"Circular template inheritance detected: {parent_file!r}")
        if not (os.path.exists(parent_path) and os.path.isfile(parent_path)):
            raise TemplateSyntaxError(f"Parent template not found: {parent_file!r}")

        if _deps is not None:
            _deps.append(parent_path)

        # Strip the {#extends ... #} tag from this child level before recording it
        child_without_extends = current[:ext_match.start()] + current[ext_match.end():]
        chain.append(child_without_extends)

        with open(parent_path, "r", encoding="utf-8") as fp:
            parent_raw = fp.read()
        cur_seen = cur_seen | {parent_path}
        current = _expand_includes(parent_raw, template_dir=template_dir, seen=cur_seen, deps=_deps)

    # Standalone template (no {#extends ... #}): strip any {#block}/{#endblock} wrappers
    if len(chain) == 1:
        base_nodes = _parse_block_tree(chain[0])
        return _render_block_nodes(base_nodes, None)

    # Inheritance chain: chain[-1] is the root base, chain[0] is the leaf child.
    # Merge blocks top-down (base -> ... -> leaf) so {#super #} / {{ super() }}
    # resolves accurately at every level.
    base_nodes = _parse_block_tree(chain[-1])
    accumulated: dict[str, str] = {}
    _extract_raw_blocks(base_nodes, accumulated)

    for descendant_src in reversed(chain[:-1]):
        desc_nodes = _parse_block_tree(descendant_src)
        desc_blocks: dict[str, str] = {}
        _extract_raw_blocks(desc_nodes, desc_blocks)
        for name, body in desc_blocks.items():
            parent_body = accumulated.get(name, "")
            accumulated[name] = _SUPER_RE.sub(lambda _m, p=parent_body: p, body)

    return _render_block_nodes(base_nodes, accumulated)


def compile_template(
    tpl_str=TemplateLight.test_tpl,
    *,
    template_dir: str | None = None,
    autoescape: bool = False,
    use_cache: bool = True,
):
    """Compile a template filename or source string into a :class:`TemplateLight`.

    Compiled templates are cached in a bounded mtime-validated LRU cache so
    edits on disk are picked up automatically without recompiling on every
    request.
    """
    if not tpl_str:
        return None

    base_dir = get_template_dir(template_dir)
    words = tpl_str.split()
    is_file = False
    fullpath: str | None = None
    if len(words) == 1 and "\n" not in tpl_str and "{{" not in tpl_str and "{%" not in tpl_str:
        try:
            candidate = get_template_fullpath(tpl_str, template_dir=base_dir)
            if os.path.exists(candidate) and os.path.isfile(candidate):
                is_file = True
                fullpath = candidate
        except TemplateSyntaxError:
            # Literal single-word string that isn't a template filename
            pass

    if is_file and fullpath is not None:
        cache_key = (fullpath, bool(autoescape))
        if use_cache:
            with _TEMPLATE_CACHE_LOCK:
                hit = _FILE_TEMPLATE_CACHE.get(cache_key)
                if hit is not None and _deps_valid(hit[0]):
                    _FILE_TEMPLATE_CACHE.move_to_end(cache_key)
                    return hit[1]
        deps: list[str] = [fullpath]
        with open(fullpath, "r", encoding="utf-8") as fp:
            source = fp.read()
        expanded = preprocess_template(source, template_dir=base_dir, _seen=frozenset({fullpath}), _deps=deps)
        compiled = TemplateLight(expanded, autoescape=autoescape)
        if use_cache:
            with _TEMPLATE_CACHE_LOCK:
                _cache_put(_FILE_TEMPLATE_CACHE, cache_key, (_snapshot_mtimes(deps), compiled))
        return compiled

    digest = hashlib.sha256(tpl_str.encode("utf-8")).hexdigest()
    str_key = (digest, base_dir, bool(autoescape))
    if use_cache:
        with _TEMPLATE_CACHE_LOCK:
            hit = _STR_TEMPLATE_CACHE.get(str_key)
            if hit is not None and _deps_valid(hit[0]):
                _STR_TEMPLATE_CACHE.move_to_end(str_key)
                return hit[1]
    deps = []
    expanded = preprocess_template(tpl_str, template_dir=base_dir, _deps=deps)
    compiled = TemplateLight(expanded, autoescape=autoescape)
    if use_cache:
        with _TEMPLATE_CACHE_LOCK:
            _cache_put(_STR_TEMPLATE_CACHE, str_key, (_snapshot_mtimes(deps), compiled))
    return compiled


def render_template(tpl_str=TemplateLight.test_tpl, **kw):
    """Render a :class:`TemplateLight`, template filename, or template string."""
    if isinstance(tpl_str, TemplateLight):
        return tpl_str.render(**kw)
    if isinstance(tpl_str, str):
        compiled = compile_template(tpl_str)
        if compiled:
            return compiled.render(**kw)
        return None
    return None

    # End of template related stuff

# End of templates related code

#############################################################################################################################

#############################################################################################################################

# Special templates

swiss_army_knife_template = """
{{% if full %}}
    <{{{{parentElement}}}} class="{{{{parentClass}}}}" {{% if size %}} size="{{{{ size }}}}" {{% endif%}}>
{{% endif %}}
{header}
{{% for record in records %}}
    {{% if childElement == 'option' %}}
        <{{{{childElement}}}} {{% if record['{idColumn}'] == {selected} %}} selected {{% endif %}} value="{{{{ record['{idColumn}'] }}}}" data-id="{{{{ record['{idColumn}'] }}}}" data-json='{{{{ record|toJson }}}}'>
            {{{{ record['{nameColumn}'] }}}}
        </{{{{childElement}}}}>
    {{% elif childElement == 'li' %}}
        <{{{{childElement}}}} data-id="{{{{ record['{idColumn}'] }}}}" data-json='{{{{ record|toJson }}}}'>
            <span {{% if record['{idColumn}'] == {selected} %}} class="selected" {{% endif %}}>{{{{ record['{nameColumn}'] }}}}</span>
        </{{{{childElement}}}}>
    {{% elif childElement == 'tr' %}}
        <{{{{childElement}}}} data-id="{{{{ record['{idColumn}'] }}}}" data-json='{{{{ record|toJson }}}}' {{% if record['{idColumn}'] == {selected} %}} class="selected" {{% endif %}}>
            {{%for key in keyz %}}
                <{{{{grandchildElement}}}}> 
                    {{{{ record[key] }}}}
                </{{{{grandchildElement}}}}>
            {{%endfor%}}
        </{{{{childElement}}}}>
    {{% elif childElement == 'p' %}}
        <{{{{childElement}}}} data-id="{{{{ record['{idColumn}'] }}}}" data-json='{{{{ record|toJson }}}}' {{% if record['{idColumn}'] == {selected} %}} class="selected" {{% endif %}}>
            {{%for key in keyz %}}
                <{{{{grandchildElement}}}}> 
                    {{{{ record[key] }}}}
                </{{{{grandchildElement}}}}>
            {{%endfor%}}
        </{{{{childElement}}}}>
    {{% else %}}
        <p data-id="{{{{ record['{idColumn}'] }}}}" data-json='{{{{ record|toJson }}}}'>{{{{record['{nameColumn}']}}}}</p>
    {{% endif %}}
{{% endfor %}}
{footer}

{{% if full %}}
    </{{{{parentElement}}}}>
{{% endif %}}

"""

def swiss_army_knife(records, **kwargs):
    options = SmartDict({
        'parentElement': 'select',
        'childElement': 'option',
        'grandchildElement': 'span',
        'header': '',
        'footer': '',
        'selected': 0,
        'idColumn': 'id',
        'nameColumn': 'name',
        'titleColumn': 'description',
        'full': True,
        'parentClass': '',
        'emptyMsg': 'No records found.',
        'size': None
    })
    options.update(kwargs)
    if options.selected is None or (isinstance(options.selected, str) and not options.selected.strip()):
        options.selected = 0
    if not len(records):
        return f"""
        <p class='{options.parentClass}'>{options.emptyMsg}</p>
        """
    options.keyz = records[0].keys()
    options.headers = [key.title() for key in options.keyz]
    
    if options.parentElement.lower() == 'table':
        options.childElement = 'tr'
        options.grandchildElement = 'td'
        options.parentClass = options.parentClass or 'zebra'
        options.header = f"""
        <thead>
        <tr>
        {'<th>' + '</th><th>'.join(options.headers) + '</th>'}
        </tr>
        </thead>
        <tbody>
        """
        options.footer = '</tbody>'
    elif options.parentElement.lower() == 'div':
        options.childElement = 'p'
        options.grandchildElement = 'span'
        options.parentClass = options.parentClass or 'panel'
    elif options.parentElement.lower() == 'ul':
        options.childElement = 'li'
        options.grandchildElement = 'a'
        options.parentClass = options.parentClass or 'big'
    elif options.parentElement.lower() == 'select':
        options.childElement = 'option'
        options.grandchildElement = 'span'
        options.parentClass = options.parentClass or 'big'

    if options.nameColumn not in options.keyz:
        listkeyz = list(options.keyz)
        if len(listkeyz) > 1:
            options.nameColumn = list(options.keyz)[1] 
        else:
            options.nameColumn = list(options.keyz)[0]

    formatted_template = swiss_army_knife_template.format(**options)
    rendered = render_template(formatted_template, records=records, **options) or ""
    try: 
        prepared_rendered = rendered.strip('\n ').encode('utf-8').decode('utf-8')
        if not options.get('full'):
            return prepared_rendered
        prettyhtml = minidom.parseString(prepared_rendered).toprettyxml(indent="  ")
        return prettyhtml
    except Exception as e:
        logger.warning("Error pretty-printing swiss_army_knife template: %s", e)
        return rendered
    
# End of special templates

#############################################################################################################################

def test1():
    import asyncio
    from .tinaserver import run_dev_server  # type: ignore[attr-defined]
    from .tinapp import TinApp

    head = Head("Tina Demo App")
    head.add_item('script', '<script>console.clear(); console.info("Tina Demo App loaded.");</script>')
    menubar = NavBar("TinA Demo App", [MenuItem("Home", "/"),
                       DropdownMenu("Text", [MenuItem("A", "/a"), MenuItem("B", "/b")]),
                       DropdownMenu("Numbers", [MenuItem("One", "/one"), MenuItem("Two", "/two")]),
                       DropdownMenu("Menu Colors", [MenuItem("Normal", "/colors"), MenuItem("Reversed", "/colors?reverse")]),
                       MenuItem("About", "/about")
                       ])
    # menubar.mB = '#008f00'
    menubar.mB = '#808080'
    htmlApp = HTMLApp(head=head, body=Body(menubar))

    app = TinApp()

    @app.get('/')
    async def home():
        return render_template(str(htmlApp), contents="<p></p><p></p><h2 style='color: steelblue; shadow: 3px;'>Home</h2>")

    @app.get('/a')
    async def a():
        return render_template(str(htmlApp), contents="<p></p><p></p><h2 style='color: red;'>A</h2>")

    @app.get('/b')
    async def b():
        return render_template(str(htmlApp), contents="<p></p><p></p><h2 style='color: green;'>B</h2>")

    @app.get('/one')
    async def one():
        return render_template(str(htmlApp), contents="<p></p><p></p><h2 style='color: magenta;'>One</h2>")

    @app.get('/two')
    async def two():
        return render_template(str(htmlApp), contents="<p></p><p></p><h2 style='color: silver;'>Two</h2>")

    @app.get('/colors')
    async def colors():

        def reversestr(s):
            l = list(s)
            l.reverse()
            return ''.join(l)


        template_filters_bak = TemplateLight.template_filters.copy()

        TemplateLight.template_filters['title'] = str.title
        TemplateLight.template_filters['capitalize'] = str.capitalize
        TemplateLight.template_filters['upper'] = str.upper
        TemplateLight.template_filters['lower'] = str.lower
        TemplateLight.template_filters['reverse'] = reversestr
        TemplateLight.template_filters['toJson'] = lambda x: json.dumps(x, ensure_ascii=False)

        retval = f"<p></p><p></p><h1 style='color: {random.choice(['red', 'green', 'blue'])}; text-align: center;'>Colors</h1>"
        retval += "<p>&nbsp;</p><p>&nbsp;</p>"
        retval += '<div>'

        reversefilter = True if b'reverse' in (app.scope or {}).get('query_string', b'') else False

        template = '''
        {% for k, v in items %}
            <div 
              style="display:flex; 
                flex-direction: row; 
                justify-content: space-around; 
                align-items: center; 
                font-size: 200%; 
                margin-bottom: 15px;"
            >
                <span style="width: 10em; max-width: 10em; min-width: 10em; font-weight: bodld;">
                {% if rf %}
                    {{ k|upper|reverse }}
                {% else %}
                    {{ k|upper }}
                {% endif %}
                </span>
                <span 
                  style="width: 1.5em, min-width: 1.5em, max-width: 1.5em; height: 1.5em; min-height: 1.5em; 
                  max-height: 1.5em; border: solid 1px; background: {{ v }};"
                >
                    &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;
                </span>
            </div>
        {% endfor %}
        '''

        retval += render_template(template, items=MenuColors.items(), rf=reversefilter) or ""  # type: ignore[name-defined]
        retval += '</div>'
        rendered = render_template(str(htmlApp), contents=retval) or ""
        TemplateLight.template_filters = template_filters_bak.copy()
        return rendered
    
    @app.get('/about')
    async def about():
        html="<p></p><p></p><h2 style='color: steelblue;'>Every app needs an 'about' page. This is it.</h2>"
        return render_template(str(htmlApp), contents=html)


    print("\nServer HTML content at port 8410.")
    asyncio.run(run_dev_server(app, '', 8410))

def test2():
    import sys, subprocess
    tpl = """
Hi, I am {{ user }}!
"""
    # pre = preprocess_template(tpl)
    subprocess.run(("clear",))
    usr = sys.argv[1] if len(sys.argv) > 1 else "Fico"
    src = sys.argv[2] if len(sys.argv) > 2 else "/nowhere/never"
    rendered = render_template(tpl, user= usr, source=src)
    print(rendered)

if __name__ == '__main__':
    try:
        test1()
    except KeyboardInterrupt:
        print("\nServer is going down.\nBye, bye...")
    except Exception as exc:
        print(f"\nUnexpected error: {exc}\nQuitting...")
