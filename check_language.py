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
    stored = lang in utils.languages.STORED_LANGUAGES
    need(stored, 'utils/languages.py: STORED_LANGUAGES', 'add it at the end, so the forms have a field for it')
    if lang != utils.languages.DEFAULT:
        countries = utils.MadBoulderDatabase.getCountriesData()
        states = {code: state for country in countries.values() for code, state in (country.get('states') or {}).items()}
        intros = generate_country_pages.load_region_intros()
        index = utils.languages.STORED_LANGUAGES.index(lang) if stored else None
        items = {'area_data': utils.MadBoulderDatabase.getAreasData(), 'country_data': countries,
                 'country_data states': {code: state for code, state in states.items() if code not in intros}}

        def lacks(texts):
            """Has an English text and not one in this language."""
            texts = [texts] if isinstance(texts, str) else texts or ['']
            return bool(texts[0]) and not (stored and len(texts) > index and texts[index])

        def report(keys, what, detail):
            need(not keys, what, f"{len(keys)} {detail}: {', '.join(keys[:5])}{'...' if len(keys) > 5 else ''}")

        report(sorted(code for code, item in {**countries, **states}.items() if lacks(item.get('name'))),
               'database: names of countries and regions', 'missing')
        for kind, records in items.items():
            report(sorted(key for key, record in records.items() if lacks(record.get('overview'))),
                   f'database: overviews of {kind}', 'missing')
            # the English text was edited after translating it: the form of the zone shows it too
            report(sorted(key for key, record in records.items() if lang in utils.languages.outdated_overviews(record)),
                   f'database: overviews of {kind}', 'translated from an older English text')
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
