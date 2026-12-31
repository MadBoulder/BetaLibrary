"""
Jinja environment of the page generators (generate_*.py).

A generated page is read twice: Flask renders it again as a Jinja template when it is served. So a name
from YouTube or Firebase can break a page in two ways: with HTML ("<", a quote inside an attribute) and
with Jinja ("{{", "{%", "{#"), which makes Flask fail and the page answer 404. PageEnvironment takes care
of both in everything the templates print, so a template does not have to remember it:

  {{ name }}          escaped for HTML and Jinja
  {{ name|e }}        the same
  {{ data|tojson }}   a JSON (and Jinja) literal, safe also outside a {% set %}
  {{ html|safe }}     HTML written by us (overviews): only made safe for Jinja

What the templates write themselves is left as it is.
"""
import json
import re

import markupsafe
from babel.support import Translations
from jinja2 import Environment, FileSystemLoader
from jinja2.ext import i18n as jinja_i18n
from markupsafe import Markup

# A brace that opens a Jinja expression, block or comment. One at the end of a text counts too: what the
# template writes next could complete it.
_JINJA_OPENING = re.compile(r'\{(?=[{%#]|\Z)')
# Only what can break a page is replaced: a lone "&" or an apostrophe is valid HTML where the templates
# print names (they always put attributes between double quotes). The backslash is for the names inside
# a JavaScript string.
_HTML_SPECIAL = re.compile(r'[<>"\\]|&(?=#|\w+;)')
_HTML_ENTITIES = {'<': '&lt;', '>': '&gt;', '"': '&quot;', '\\': '&#92;', '&': '&amp;'}
# A JavaScript template literal (`...`), where the maps put the names
_TEMPLATE_LITERAL_SPECIAL = re.compile(r'`|\$(?=\{)')


def _without_jinja(text):
    return _JINJA_OPENING.sub('&#123;', text)


def escape_name(value):
    """A text from outside, ready to be written in a generated page."""
    text = _HTML_SPECIAL.sub(lambda match: _HTML_ENTITIES[match.group()], str(value))
    return Markup(_without_jinja(text))


def escape_map_name(value):
    """The same for the HTML that folium writes inside a JavaScript template literal."""
    return Markup(_TEMPLATE_LITERAL_SPECIAL.sub(lambda match: f'&#{ord(match.group())};', escape_name(value)))


def _finalize(value):
    return value if hasattr(value, '__html__') else escape_name(value)


def _escape_filter(value):
    return Markup(_without_jinja(str(markupsafe.escape(value))))


def _safe_filter(value):
    return Markup(_without_jinja(str(value)))


def _dumps(value, **options):
    # \u007b is a brace for JSON, JavaScript and Jinja literals. In JSON itself a brace is never
    # followed by any of these characters, so only the texts change.
    return re.sub(r'\{(?=[{%#])', r'\\u007b', json.dumps(value, **options))


class PageEnvironment(Environment):
    def __init__(self, language=None):
        """language: the one _() translates to when the page is generated. None: the texts of the page
        are translated when it is served."""
        super().__init__(loader=FileSystemLoader(searchpath='.'), autoescape=True, finalize=_finalize,
                         extensions=[jinja_i18n])
        self.filters.update(e=_escape_filter, escape=_escape_filter, forceescape=_escape_filter, safe=_safe_filter)
        self.policies['json.dumps_function'] = _dumps
        if language:
            translations = Translations.load('translations', [language])

            # Not the functions of Jinja: they escape the names on their own when autoescape is on, and
            # those of a text that goes to tojson would be escaped twice.
            def gettext(message, **names):
                return translations.gettext(message) % names

            def ngettext(singular, plural, num, **names):
                return translations.ngettext(singular, plural, num) % {'num': num, **names}

            self.globals.update(_=gettext, gettext=gettext, ngettext=ngettext)
