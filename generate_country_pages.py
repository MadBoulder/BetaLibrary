import json
from collections import Counter
import utils.zone_helpers
import utils.helpers
import utils.languages
import utils.zone_seo
import handle_channel_data
from slugify import slugify
from generate_pages import zonePageEnvironment

REGION_INTROS_FILE = 'data/region_intros.json'


def load_region_intros():
    """Own intro texts for region pages, by state code: {'en', 'es'..., 'meta_en', 'meta_es'..., 'areas'}."""
    with open(REGION_INTROS_FILE, encoding='utf-8') as intros_file:
        intros = json.load(intros_file)
    intros = {code: intro for code, intro in intros.items() if not code.startswith('_')}
    # The texts go into a page that Flask renders again as a Jinja template, where { and } would break it.
    for code, intro in intros.items():
        for field in [prefix + lang for lang in utils.languages.LANGUAGES for prefix in ('', 'meta_')]:
            if '{' in intro.get(field, '') or '}' in intro.get(field, ''):
                raise ValueError(f"{REGION_INTROS_FILE}: '{code}' {field} has {{ or }}, which the page template cannot take")
    return intros


def region_intro(intros, state_code, lang):
    """The intro of a region in one language, or None if it has no own text in that language."""
    intro = intros.get(state_code)
    if not intro or not intro.get(lang):
        return None
    return {'paragraphs': [p.strip() for p in intro[lang].split('\n\n') if p.strip()],
            'meta': intro.get('meta_' + lang, ''),
            'areas': intro.get('areas', [])}


def states_by_name(states, lang):
    """The regions of a country in alphabetical order of their name in one language."""
    def name(state):
        return slugify(utils.languages.localized_name(state.get('name'), lang))
    return dict(sorted(states.items(), key=lambda item: name(item[1])))


def main():
    # templates/countries first: emptying it also removes the folders of the languages inside
    for language in utils.languages.LANGUAGES.values():
        utils.helpers.empty_and_create_dir(f'templates/countries/{language.folder}'.rstrip('/'))
        utils.helpers.empty_and_create_dir(f'templates/states/{language.folder}'.rstrip('/'))

    country_data = utils.MadBoulderDatabase.getCountriesData()
    playlists = utils.MadBoulderDatabase.getPlaylistsData()
    areasData = utils.MadBoulderDatabase.getAreasData()
    region_intros = load_region_intros()

    # One template per page type for all the languages; _() translates when the page is generated,
    # so there is one environment per language (as for the zone pages).
    environments = {lang: zonePageEnvironment(lang) for lang in utils.languages.LANGUAGES}

    for country_code, country in country_data.items():
        print("generating country: " + country_code)
        country_name = country.get("name", [""])[0]
        areas = utils.zone_helpers.get_areas_from_country(country_code, areasData)
        states=country.get("states", {})
        
        area_state_codes = [area.get("state", '') for area in areas.values()]
        state_code_counts = Counter(area_state_codes)

        for state_code, state in states.items():
            if 'count' in state:
                state['count'] += state_code_counts[state_code]
            else:
                state['count'] = state_code_counts[state_code]

        for lang, language in utils.languages.LANGUAGES.items():
            output = environments[lang].get_template('templates/templates/country_page_template.html').render(
                lang=lang,
                country_code=country_code,
                country_name=utils.languages.localized_name(country.get('name'), lang),
                overview_title=utils.zone_seo.region_title(utils.languages.localized_name(country.get('name'), lang), lang),
                states=states_by_name(states, lang),
                areas=areas,
                playlists=playlists,
                overview=utils.languages.overview('countries', country_code, country['overview'], lang)
            )

            with open(f'templates/countries/{language.folder}{slugify(country_name)}.html', 'w', encoding='utf-8') as template:
                template.write(output)

        for state_code, state in states.items():
            print("generating state: " + state_code)
            state_areas = utils.zone_helpers.get_areas_from_state(state_code, areasData)
            for lang, language in utils.languages.LANGUAGES.items():
                output = environments[lang].get_template('templates/templates/state_page_template.html').render(
                    lang=lang,
                    country_code=country_code,
                    country_name=utils.languages.localized_name(country.get('name'), lang),
                    state_code=state_code,
                    state_name=utils.languages.localized_name(state.get('name'), lang),
                    overview_title=utils.zone_seo.region_title(utils.languages.localized_name(state.get('name'), lang), lang),
                    areas=state_areas,
                    playlists=playlists,
                    overview=utils.languages.overview('states', state_code, state.get('overview'), lang),
                    intro=region_intro(region_intros, state_code, lang)
                )

                with open(f'templates/states/{language.folder}{state_code}.html', 'w', encoding='utf-8') as template:
                    template.write(output)

if __name__ == '__main__':
    main()
