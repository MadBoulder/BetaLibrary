"""
The languages of the site. Everything that depends on the language (routes, menu, hreflang, page
generators, sitemaps) asks this module, so adding one starts with an entry in LANGUAGES. An entry
publishes the language, so it goes in last: see "Add new language" in README.md and check_language.py.

English is the base language: its URLs have no prefix and it is shown when a text has no translation.
The others live under /<code>/.
"""
import hashlib
from dataclasses import dataclass

DEFAULT = 'en'


@dataclass(frozen=True)
class Language:
    code: str
    name: str                  # in the language itself, for the switcher
    og_locale: str
    weather_slug: str          # page and template of the weather comparator
    thousands: str = '.'
    # Problem and sector pages have little text of their own: publishing them in one more language
    # adds 18,000 near-identical URLs. Without them, links go to the English ones.
    detail_pages: bool = False
    moment_integrity: str = ''  # hash of the moment.js 2.27.0 locale (weather widget dates)

    @property
    def prefix(self):
        return '' if self.code == DEFAULT else '/' + self.code

    @property
    def detail_prefix(self):
        """Prefix of the links to problem and sector pages."""
        return self.prefix if self.detail_pages else ''

    @property
    def weather_path(self):
        return f'{self.prefix}/{self.weather_slug}'

    @property
    def folder(self):
        """Subfolder of its generated pages: templates/zones/<folder>."""
        return '' if self.code == DEFAULT else self.code + '/'


LANGUAGES = {language.code: language for language in (
    Language('en', 'English', 'en_US', 'weather-forecast-comparator', thousands=',', detail_pages=True),
    Language('es', 'Español', 'es_ES', 'comparador-pronostico-tiempo', detail_pages=True,
             moment_integrity='sha512-tgY2qswcbQir80Vp67s5ZdbKikl99YmVXp3V/C4Acthk4gI29ONbQ+MR8B5tpESkNoa0N1P7HnSuzC6nOflrwA=='),
    Language('de', 'Deutsch', 'de_DE', 'wettervergleich-bouldern',
             moment_integrity='sha512-2xPqgWwEg9s0xYZzGEXtrNPzReBmd9u7ZNv2g9zcJxW7zOONVdZHhtlUC4lSJ/dG0Nf7Nh366o/yxatDTyofSA=='),
    Language('fr', 'Français', 'fr_FR', 'comparateur-meteo-bloc', thousands='\u00a0',
             moment_integrity='sha512-FdyYwPVGhYAZ83iS8NXHmex3ZLv44/R/9QGKvC6R/LDosWDbhviyZpprKY30ilfxZKcr6sx+LeoxBCBAbs45eg=='),
)}

# The texts of the database (names and overviews of zones, countries and regions) are lists with one
# text per language, in this order. A new language goes at the end: changing the order would mix them.
STORED_LANGUAGES = ('en', 'es', 'de', 'fr')


def get(code):
    return LANGUAGES.get(code) or LANGUAGES[DEFAULT]


def translated():
    """The languages other than English."""
    return [language for language in LANGUAGES.values() if language.code != DEFAULT]


def from_path(path):
    """The language of a URL path by its prefix: 'es' for /es and /es/..., 'en' for the rest."""
    first = path.split('/', 2)[1] if path.startswith('/') else ''
    return first if first in LANGUAGES and first != DEFAULT else DEFAULT


def without_prefix(path):
    """/es/albarracin -> /albarracin, /es -> /"""
    return path[len(get(from_path(path)).prefix):] or '/'


# ---- Texts ----
def stored_value(values, code):
    """The value for a language of a stored list (see STORED_LANGUAGES) or plain string; English if missing."""
    if not values or isinstance(values, str):
        return values or ''
    index = STORED_LANGUAGES.index(code) if code in STORED_LANGUAGES else 0
    return values[index] if len(values) > index and values[index] else values[0]


def own_value(values, code):
    """The value for a language of a stored list, '' if it is not translated."""
    return dict(zip(STORED_LANGUAGES, values or [])).get(code) or ''


def text_id(text):
    """Short fingerprint of an English text."""
    return hashlib.md5((text or '').encode('utf-8')).hexdigest()[:10]


def overview_sources(old, overview, reviewed=()):
    """{language: text_id of the English text it was translated from} of a record about to be saved with
    these overviews. A translation left as it was keeps its text_id, so check_language.py and the form
    can tell that the English text changed afterwards, unless it is in `reviewed`."""
    old = old or {}
    before = old.get('overview') or []
    sources = {}
    for index, code in enumerate(STORED_LANGUAGES):
        text = overview[index] if len(overview) > index else ''
        if code == DEFAULT or not text:
            continue
        unchanged = len(before) > index and before[index] == text
        source = (old.get('overview_sources') or {}).get(code)
        if not unchanged or code in reviewed:
            source = text_id(overview[0])
        if source:
            sources[code] = source
    return sources


def outdated_overviews(record):
    """Languages whose overview was translated from an older English text."""
    record = record or {}
    current = text_id(stored_value(record.get('overview'), DEFAULT))
    return [code for code, source in (record.get('overview_sources') or {}).items() if source != current]


def alternates(paths):
    """[(hreflang, path)] of a page, from its path in each language: one per language and x-default."""
    return list(paths.items()) + [('x-default', paths[DEFAULT])]


def og_alternates(code, codes=None):
    """og:locale of the other languages of a page."""
    return [LANGUAGES[other].og_locale for other in (codes or LANGUAGES) if other != code]


def page_paths(path, detail=False):
    """{language: path} of a page whose URL is <prefix><English path>."""
    return {code: language.prefix + path for code, language in LANGUAGES.items()
            if language.detail_pages or not detail}
