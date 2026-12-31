from collections import Counter
import utils.zone_helpers
import utils.helpers
import utils.languages
import utils.zone_seo
import handle_channel_data
from slugify import slugify
from generate_pages import zonePageEnvironment, overviewHtml


def states_by_name(states, lang):
    """The regions of a country in alphabetical order of their name in one language."""
    def name(state):
        return slugify(utils.languages.stored_value(state.get('name'), lang))
    return dict(sorted(states.items(), key=lambda item: name(item[1])))


def main():
    # templates/countries first: emptying it also removes the folders of the languages inside
    for language in utils.languages.LANGUAGES.values():
        utils.helpers.empty_and_create_dir(f'templates/countries/{language.folder}'.rstrip('/'))
        utils.helpers.empty_and_create_dir(f'templates/states/{language.folder}'.rstrip('/'))

    country_data = utils.MadBoulderDatabase.getCountriesData()
    playlists = utils.MadBoulderDatabase.getPlaylistsData()
    areasData = utils.MadBoulderDatabase.getAreasData()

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
                country_name=utils.languages.stored_value(country.get('name'), lang),
                overview_title=utils.zone_seo.region_title(utils.languages.stored_value(country.get('name'), lang), lang),
                states=states_by_name(states, lang),
                areas=areas,
                playlists=playlists,
                overview=utils.languages.stored_value(country['overview'], lang)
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
                    country_name=utils.languages.stored_value(country.get('name'), lang),
                    state_code=state_code,
                    state_name=utils.languages.stored_value(state.get('name'), lang),
                    overview_title=utils.zone_seo.region_title(utils.languages.stored_value(state.get('name'), lang), lang),
                    areas=state_areas,
                    playlists=playlists,
                    overview=utils.languages.stored_value(state.get('overview'), lang),
                    overview_html=overviewHtml(utils.languages.stored_value(state.get('overview'), lang)),
                    meta_description=utils.languages.own_value(state.get('meta_description'), lang),
                    main_areas=[code for code in state.get('main_areas') or [] if code in state_areas]
                )

                with open(f'templates/states/{language.folder}{state_code}.html', 'w', encoding='utf-8') as template:
                    template.write(output)

if __name__ == '__main__':
    main()
