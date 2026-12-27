import os
import sys
sys.path.insert(0, os.path.abspath('..'))

project = 'Oxi'
copyright = '2026, Domingo E. Savoretti'
author = 'Domingo E. Savoretti'

try:
    from oxi._version import __version__
    release = __version__
except ImportError:
    release = '1.6.03'

extensions = [
    'myst_parser',
    'sphinx.ext.autodoc',
    'sphinx.ext.napoleon',
    'sphinx_autodoc_typehints',
]
napoleon_google_docstring = True
napoleon_numpy_docstring = True
autodoc_member_order = 'bysource'
html_theme = 'furo'
locale_dirs = ['locale/']
gettext_compact = False
exclude_patterns = ['_build', '.venv']


def _configure_lang_announcement(app, config):
    lang = (config.language or 'en').split('_')[0].split('-')[0].lower()
    langs = [('en', 'English'), ('es', 'Español'), ('it', 'Italiano')]
    pills = []
    for code, label in langs:
        url = f'https://oxi.readthedocs.io/{code}/latest/'
        if code == lang:
            pills.append(
                f'<strong style="padding:2px 8px;border-radius:4px;'
                f'background:rgba(255,255,255,0.22);">{label}</strong>'
            )
        else:
            pills.append(
                f'<a href="{url}" data-oxi-lang="{code}" '
                f'style="padding:2px 8px;border-radius:4px;text-decoration:none;">{label}</a>'
            )
    script = (
        '<script>(function(){document.querySelectorAll("a[data-oxi-lang]").forEach(function(a){'
        'var c=a.getAttribute("data-oxi-lang");'
        'var m=window.location.pathname.match(/^\\/(en|es|it)(\\/.*)$/);'
        'if(m){a.href="/"+c+m[2]+window.location.hash;}'
        '});})();</script>'
    )
    theme_opts = dict(getattr(config, 'html_theme_options', {}) or {})
    theme_opts['announcement'] = '🌐 ' + ' &middot; '.join(pills) + script
    config.html_theme_options = theme_opts


def setup(app):
    app.connect('config-inited', _configure_lang_announcement)
