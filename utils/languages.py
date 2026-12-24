"""
The languages of the site. Everything that depends on the language (routes, menu, hreflang, page
generators, sitemaps) asks this module, so adding one starts with an entry in LANGUAGES. An entry
publishes the language, so it goes in last: see "Add new language" in README.md and check_language.py.

English is the base language: its URLs have no prefix and it is shown when a text has no translation.
The others live under /<code>/.
"""
import hashlib
import json
import os
from dataclasses import dataclass
from functools import lru_cache

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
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
    # Translated on 2026-12-24 and not published yet: uncomment to publish (run check_language.py first)
    # Language('de', 'Deutsch', 'de_DE', 'wettervergleich-bouldern',
    #          moment_integrity='sha512-2xPqgWwEg9s0xYZzGEXtrNPzReBmd9u7ZNv2g9zcJxW7zOONVdZHhtlUC4lSJ/dG0Nf7Nh366o/yxatDTyofSA=='),
    # Language('fr', 'Français', 'fr_FR', 'comparateur-meteo-bloc', thousands='\u00a0',
    #          moment_integrity='sha512-FdyYwPVGhYAZ83iS8NXHmex3ZLv44/R/9QGKvC6R/LDosWDbhviyZpprKY30ilfxZKcr6sx+LeoxBCBAbs45eg=='),
)}

# Position of the languages stored in the database as a list: [English, Spanish]
STORED_LANGUAGES = ('en', 'es')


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
# The database has the texts in English and Spanish. Those of any other language are in
# data/translations/<code>.json:
#   {"names": {"Spain": "Spanien"},            countries and regions, by their English name
#    "zones": {"albarracin": "<overview>"},     same format as the overview of the database
#    "countries": {"spain": "<overview>"}, "states": {"catalonia": "<overview>"},
#    "sources": {"zones/albarracin": "<text_id of the English text it was translated from>"}}
# check_language.py compares "sources" with the database to find the texts that changed afterwards.

@lru_cache(maxsize=None)
def translations(code):
    path = os.path.join(ROOT_DIR, 'data', 'translations', code + '.json')
    if not os.path.isfile(path):
        return {}
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def stored_value(values, code):
    """The value for a language of a stored [English, Spanish] list (or plain string); English if missing."""
    if not values or isinstance(values, str):
        return values or ''
    index = STORED_LANGUAGES.index(code) if code in STORED_LANGUAGES else 0
    return values[index] if len(values) > index and values[index] else values[0]


def localized_name(names, code):
    """Country or region name, stored as [English, Spanish], in a language."""
    if code in STORED_LANGUAGES:
        return stored_value(names, code)
    english = stored_value(names, DEFAULT)
    return translations(code).get('names', {}).get(english, english)


def text_id(text):
    """Short fingerprint of an English text."""
    return hashlib.md5((text or '').encode('utf-8')).hexdigest()[:10]


def overview(kind, key, values, code):
    """The overview of a zone, country or region (kind: 'zones', 'countries', 'states') in a language."""
    if code in STORED_LANGUAGES:
        return stored_value(values, code)
    return translations(code).get(kind, {}).get(key) or stored_value(values, DEFAULT)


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
