import json
from collections import Counter
import utils.zone_helpers
import utils.helpers
import handle_channel_data
from slugify import slugify
from generate_pages import zonePageEnvironment

REGION_INTROS_FILE = 'data/region_intros.json'


def load_region_intros():
    """Own intro texts for region pages, by state code: {'en', 'es', 'meta_en', 'meta_es', 'areas'}."""
    with open(REGION_INTROS_FILE, encoding='utf-8') as intros_file:
        intros = json.load(intros_file)
    intros = {code: intro for code, intro in intros.items() if not code.startswith('_')}
    # The texts go into a page that Flask renders again as a Jinja template, where { and } would break it.
    for code, intro in intros.items():
        for field in ('en', 'es', 'meta_en', 'meta_es'):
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
    index = 1 if lang == 'es' else 0

    def name(state):
        names = state.get('name') or ['']
        return slugify(names[index] if len(names) > index and names[index] else names[0])
    return dict(sorted(states.items(), key=lambda item: name(item[1])))


def main():
    dir_path_countries = 'templates/countries'
    utils.helpers.empty_and_create_dir(dir_path_countries)
    dir_path_countries_es = 'templates/countries/es'
    utils.helpers.empty_and_create_dir(dir_path_countries_es)
    dir_path_states = 'templates/states'
    utils.helpers.empty_and_create_dir(dir_path_states)
    dir_path_states_es = 'templates/states/es'
    utils.helpers.empty_and_create_dir(dir_path_states_es)

    country_data = utils.MadBoulderDatabase.getCountriesData()
    playlists = utils.MadBoulderDatabase.getPlaylistsData()
    areasData = utils.MadBoulderDatabase.getAreasData()
    region_intros = load_region_intros()

    # One template per page type for both languages; _() translates when the page is generated,
    # so there is one environment per language (as for the zone pages).
    country_template = zonePageEnvironment(None).get_template('templates/templates/country_page_template.html')
    country_template_es = zonePageEnvironment('es').get_template('templates/templates/country_page_template.html')
    state_template = zonePageEnvironment(None).get_template('templates/templates/state_page_template.html')
    state_template_es = zonePageEnvironment('es').get_template('templates/templates/state_page_template.html')

    for country_code, country in country_data.items():
        print("generating country: " + country_code)
        country_name = country.get("name", [""])[0]
        areas = utils.zone_helpers.get_areas_from_country(country_code, areasData)
        states=country.get("states", {})
        overview=country['overview'][0]
        
        area_state_codes = [area.get("state", '') for area in areas.values()]
        state_code_counts = Counter(area_state_codes)

        for state_code, state in states.items():
            if 'count' in state:
                state['count'] += state_code_counts[state_code]
            else:
                state['count'] = state_code_counts[state_code]

        output = country_template.render(
            lang='en',
            country_code=country_code,
            country_name=country_name,
            states=states_by_name(states, 'en'),
            areas=areas,
            playlists=playlists,
            overview=overview
        )

        with open(f'templates/countries/{slugify(country_name)}.html', 'w', encoding='utf-8') as template:
            template.write(output)

        country_name_es = country.get("name", [""])[1]
        overview_es=country['overview'][1]
        output = country_template_es.render(
            lang='es',
            country_code=country_code,
            country_name=country_name_es,
            states=states_by_name(states, 'es'),
            areas=areas,
            playlists=playlists,
            overview=overview_es
        )

        with open(f'templates/countries/es/{slugify(country_name)}.html', 'w', encoding='utf-8') as template:
            template.write(output)

        for state_code, state in states.items():
            state_name = state.get("name", [""])[0]
            state_name_es = state.get("name", ["", ""])[1] if len(state.get("name", [])) > 1 else state_name
            state_overview = state.get("overview", ["", ""])
            state_overview_en = state_overview[0] if len(state_overview) > 0 else ""
            state_overview_es = state_overview[1] if len(state_overview) > 1 else ""
            print("generating state: " + state_code)

            state_areas = utils.zone_helpers.get_areas_from_state(state_code, areasData)
            state_output = state_template.render(
                lang='en',
                country_code=country_code,
                country_name=country_name,
                state_code=state_code,
                state_name=state_name,
                areas=state_areas,
                playlists=playlists,
                overview=state_overview_en,
                intro=region_intro(region_intros, state_code, 'en')
            )

            with open(f'templates/states/{state_code}.html', 'w', encoding='utf-8') as state_template_file:
                state_template_file.write(state_output)

            state_output_es = state_template_es.render(
                lang='es',
                country_code=country_code,
                country_name=country_name_es,
                state_code=state_code,
                state_name=state_name_es,
                areas=state_areas,
                playlists=playlists,
                overview=state_overview_es,
                intro=region_intro(region_intros, state_code, 'es')
            )

            with open(f'templates/states/es/{state_code}.html', 'w', encoding='utf-8') as state_template_es_file:
                state_template_es_file.write(state_output_es)

if __name__ == '__main__':
    main()
