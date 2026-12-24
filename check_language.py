"""
What is missing to publish a language: python check_language.py de
Reads the database, changes nothing. The steps are in "Add new language" in README.md.
"""
import os
import sys

from babel.messages.mofile import read_mo
from babel.messages.pofile import read_po

import generate_country_pages
import utils.languages
import utils.MadBoulderDatabase
import utils.zone_seo


def missing(lang):
    """[(what, detail)] still to do for a language."""
    problems = []

    def need(condition, what, detail=''):
        if not condition:
            problems.append((what, detail))

    # menus, buttons and messages
    po_path = f'translations/{lang}/LC_MESSAGES/messages.po'
    mo_path = po_path[:-2] + 'mo'
    if os.path.isfile(po_path):
        with open(po_path, 'rb') as f:
            messages = [m for m in read_po(f) if m.id]
        empty = [m for m in messages if m.fuzzy or not (all(m.string) if isinstance(m.string, (list, tuple)) else m.string)]
        need(not empty, po_path, f'{len(empty)} of {len(messages)} texts without translation')
        known = {m.id for m in messages}
        # texts added to the site after this language was translated
        with open('translations/es/LC_MESSAGES/messages.po', 'rb') as f:
            new = [m.id for m in read_po(f) if m.id and m.id not in known]
        need(not new, po_path, f'{len(new)} texts of the Spanish catalog are not in it: {new[:3]}')
        flat = lambda text: [text] if isinstance(text, str) else list(text)  # plurals are lists or tuples
        compiled = {}
        if os.path.isfile(mo_path):
            with open(mo_path, 'rb') as f:
                compiled = {str(flat(m.id)): flat(m.string) for m in read_mo(f)}
        need(all(compiled.get(str(flat(m.id))) == flat(m.string) for m in messages if m not in empty),
             mo_path, 'compile it: pybabel compile -d translations')
    else:
        need(False, po_path, f'create it: pybabel init -i messages.pot -d translations -l {lang}')

    # pages with their own template, and the sentences of the zones
    need(os.path.isfile(f'templates/{lang}/home.html'), f'templates/{lang}/home.html', 'home page')
    language = utils.languages.LANGUAGES.get(lang)
    if language:
        path = f'templates/{language.folder}{language.weather_slug}.html'
        need(os.path.isfile(path), path, 'weather comparator')
        if language.detail_pages and language.prefix:
            with open('static/robots.txt', encoding='utf-8') as f:
                robots = f.read()
            for kind in ('problems', 'sectors'):
                need(f'sitemap-{kind}-{lang}.xml' in robots, 'static/robots.txt', f'add sitemap-{kind}-{lang}.xml')
    need(lang in utils.zone_seo.TEXTS, 'utils/zone_seo.py', 'titles, descriptions and first sentence of the zones')

    # texts of the database
    if lang not in utils.languages.STORED_LANGUAGES:
        texts = utils.languages.translations(lang)
        countries = utils.MadBoulderDatabase.getCountriesData()
        states = {code: state for country in countries.values() for code, state in (country.get('states') or {}).items()}
        intros = generate_country_pages.load_region_intros()
        english = lambda item, field: utils.languages.stored_value(item.get(field), utils.languages.DEFAULT)
        expected = {
            'names': {english(item, 'name') for item in [*countries.values(), *states.values()]},
            'zones': {code for code, area in utils.MadBoulderDatabase.getAreasData().items() if english(area, 'overview')},
            'countries': {code for code, country in countries.items() if english(country, 'overview')},
            'states': {code for code, state in states.items() if english(state, 'overview') and code not in intros},
        }
        for kind, keys in expected.items():
            left = sorted(key for key in keys if key and not texts.get(kind, {}).get(key))
            need(not left, f'data/translations/{lang}.json: {kind}',
                 f"{len(left)} of {len(keys)} missing: {', '.join(left[:5])}{'...' if len(left) > 5 else ''}")
        # the English text was edited after translating it: check the translation, update its text_id
        sources = texts.get('sources', {})
        items = {'zones': utils.MadBoulderDatabase.getAreasData(), 'countries': countries, 'states': states}
        old = sorted(f'{kind}/{key}' for kind in items for key in expected[kind] if texts.get(kind, {}).get(key)
                     and sources.get(f'{kind}/{key}') != utils.languages.text_id(english(items[kind][key], 'overview')))
        need(not old, f'data/translations/{lang}.json: outdated',
             f"{len(old)} translated from an older English text: {', '.join(old[:5])}{'...' if len(old) > 5 else ''}")
        left = [code for code, intro in intros.items() if not intro.get(lang) or not intro.get('meta_' + lang)]
        need(not left, generate_country_pages.REGION_INTROS_FILE,
             f'"{lang}" and "meta_{lang}" missing in {len(left)} of {len(intros)} regions')

    # last, because it publishes the language
    need(language, 'utils/languages.py', 'entry in LANGUAGES: add it when everything else is done')
    return problems


def main():
    if len(sys.argv) != 2:
        sys.exit('Usage: python check_language.py <language code>')
    lang = sys.argv[1]
    problems = missing(lang)
    for what, detail in problems:
        print(f'- {what}: {detail}')
    print(f'{lang}: {len(problems)} things to do' if problems else f'{lang}: ready')
    sys.exit(1 if problems else 0)


if __name__ == '__main__':
    main()
