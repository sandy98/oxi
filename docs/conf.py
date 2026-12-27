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