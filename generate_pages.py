import os
from jinja2 import Environment, FileSystemLoader
import json
import html
import utils.helpers
import utils.zone_helpers
import utils.MadBoulderDatabase
import utils.problem_list
from utils.grades import format_grade
from babel.support import Translations
from jinja2.ext import i18n as jinja_i18n
from slugify import slugify
from flask_babel import Babel, _

LINK_FIELD = 'link'
NAME_FIELD = 'name'
ZONE_CODE_FIELD = 'zone_code'
LATITUDE_FIELD = 'latitude'
LONGITUDE_FIELD = 'longitude'
ALTITUDE_FIELD = 'altitude'
GUIDES_FIELD = 'guides'
SECTORS_FIELD = 'sectors'
LINKS_FIELD = 'links'
COUNTRY_CODE_FIELD = 'country'
STATE_CODE_FIELD = 'state'
ROCK_TYPE_FIELD = 'rock_type'
OVERVIEW_FIELD = 'overview'


def N_(text):
    return text


# Rock type names as shown on the zone pages, marked for pybabel (translated with _() in the template)
ROCK_TYPE_NAMES = [N_('Volcanic'), N_('Limestone'), N_('Granite'), N_('Sandstone'), N_('Conglomerate'),
                   N_('Gneiss'), N_('Igneous'), N_('Basalt'), N_('Slate'), N_('Schist'), N_('Quartzite'),
                   N_('Iron Rock'), N_('Serpentine'), N_('Gritstone'), N_('Diabase')]


def main():
    """
    Generate html map templates for all the areas located inside the data folder
    as well as a general map that contains all the areas
    """
    areas = utils.MadBoulderDatabase.getAreasData()
    countriesData = utils.MadBoulderDatabase.getCountriesData()
    playlistsData = utils.MadBoulderDatabase.getPlaylistsData()
    videoData = utils.MadBoulderDatabase.getAllVideoData()

    template_loader = FileSystemLoader(searchpath='.')
    template_env = Environment(loader=template_loader)

    generateFilterBoxElement(template_env)
    generateAreasListPage(template_env, areas, playlistsData)

    # Zone pages: one template for both languages, rendered once per language (lang='en'/'es').
    # The texts are translated when the page is generated, so each environment has its language.
    templatePage = zonePageEnvironment(None).get_template('templates/templates/area_page_template.html')
    templatePage_es = zonePageEnvironment('es').get_template('templates/templates/area_page_template.html')

    for areaCode, area in areas.items():
        print(f"Creating area page of {area[NAME_FIELD]}")
        
        # get external links
        links = [link for link in area.get(LINKS_FIELD, []) if link.get(LINK_FIELD)]
        # get external guides
        guides = [
            {
                "name": guide["name"],
                "link": guide["link"][0] if isinstance(guide["link"], list) else guide["link"],
                "thumbnail": utils.problem_list.guide_thumbnail(guide["thumbnail"])
            }
            for guide in area.get(GUIDES_FIELD, [])
            if guide.get(LINK_FIELD)
        ]
        guides = [guide for guide in guides if guide.get(LINK_FIELD)]

        # problems (per zone: a zone without videos must not inherit the previous zone's)
        problems_dict = videoData.get(areaCode, {}) or {}
        problems_list = sorted(problems_dict.values(), key=lambda x: x['name'])

        # sectors
        sectors = utils.zone_helpers.getSectors(problems_dict) or []
        sectors.sort(key= lambda x: x)

        # problem list: first page in the HTML, the whole list in a JSON file per zone
        problem_rows = utils.problem_list.build_rows(problems_list)
        problems_json_url = utils.problem_list.write_zone_json(areaCode, problem_rows, sectors)
        problem_list = {
            'rows': problem_rows[:utils.problem_list.PAGE_SIZE],
            'top': problem_rows[:utils.problem_list.TOP_SIZE],
            'total': len(problem_rows),
            'bands': [(b, utils.problem_list.BAND_LABELS.get(b, '')) for b in utils.problem_list.bands_present(problem_rows)],
            'json_url': problems_json_url,
            'page_size': utils.problem_list.PAGE_SIZE,
        }
        parkings = utils.problem_list.parking_links(area)
        
        #playlists
        # per zone: a zone without playlists must not inherit the previous zone's
        playlists = playlistsData.get(areaCode, {})

        #country
        areaInfo = utils.zone_helpers.getStateAndCountryInfoFromData(areas, countriesData, areaCode)

        #statistics
        statistics = generateAreaStatistics(problems_list, playlists)

        #overview
        overview = overviewHtml(area.get("overview", [""])[0])

        
        output = templatePage.render(
            problems=problems_list,
            sectors=sectors,
            area_code=areaCode,
            name=area[NAME_FIELD],
            rock_type=utils.zone_helpers.getRockTypeStr(area.get(ROCK_TYPE_FIELD, "")),
            overview=overview,
            tag_name=area[NAME_FIELD].replace("'", r"\'"),
            links_list=links,
            guides_list=guides,
            map_url='maps/'+areaCode,
            playlists=playlists,
            lat=area[LATITUDE_FIELD],
            lng=area[LONGITUDE_FIELD],
            alt=int(area.get(ALTITUDE_FIELD,'0')),
            zone=area[NAME_FIELD],
            areaInfo=areaInfo,
            stats_list=statistics,
            lang='en',
            problem_list=problem_list,
            parkings=parkings
        )

        with open('templates/zones/'+areaCode+'.html', 'w', encoding='utf-8') as template:
            template.write(output)

        guides_es = [
            {
                "name": guide["name"],
                "link": guide["link"][1] if isinstance(guide["link"], list) else guide["link"],
                "thumbnail": utils.problem_list.guide_thumbnail(guide["thumbnail"])
            }
            for guide in area.get(GUIDES_FIELD, [])
            if guide.get(LINK_FIELD)
        ]
        guides_es = [guide for guide in guides_es if guide.get(LINK_FIELD)]
        overviews = area.get("overview", [""])
        overview_es = overviewHtml(overviews[1] if len(overviews) > 1 else overviews[0])

        output = templatePage_es.render(
            problems=problems_list,
            sectors=sectors,
            area_code=areaCode,
            name=area[NAME_FIELD],
            rock_type=utils.zone_helpers.getRockTypeStr(area.get(ROCK_TYPE_FIELD, "")),
            overview=overview_es,
            tag_name=area[NAME_FIELD].replace("'", r"\'"),
            links_list=links,
            guides_list=guides_es,
            map_url='maps/'+areaCode,
            playlists=playlists,
            lat=area[LATITUDE_FIELD],
            lng=area[LONGITUDE_FIELD],
            alt=int(area.get(ALTITUDE_FIELD,'0')),
            zone=area[NAME_FIELD],
            areaInfo=areaInfo,
            stats_list=statistics,
            lang='es',
            problem_list=problem_list,
            parkings=parkings
        )

        with open('templates/zones/es/'+areaCode+'.html', 'w', encoding='utf-8') as template_es:
            template_es.write(output)

def overviewHtml(overview_raw):
    """The stored overview is escaped HTML with <br><br> between paragraphs (same for EN and ES)."""
    overview = html.unescape(html.unescape(overview_raw or ''))
    paragraphs = [p.strip() for p in overview.split("<br><br>") if p.strip()]
    return "".join(f"<p>{p}</p>" for p in paragraphs)


def zonePageEnvironment(language):
    """Jinja environment for the zone pages, with _() translating to language (None: English)."""
    env = Environment(loader=FileSystemLoader(searchpath='.'), extensions=[jinja_i18n])
    translations = Translations.load('translations', [language]) if language else Translations()
    env.install_gettext_translations(translations, newstyle=True)
    env.filters['format_grade'] = format_grade
    env.filters['format_views'] = utils.helpers.format_views
    return env


def generateFilterBoxElement(template_env):
    country_data = utils.MadBoulderDatabase.getCountriesData()
    rockTypes_data = utils.zone_helpers.getRockTypeList()
    templatePageList = template_env.get_template('templates/templates/search-sort-filter-box-template.html')

    output = templatePageList.render(
        country_data=country_data,
        rockTypes_data=rockTypes_data
    )
    with open('templates/elements/search-sort-filter-box.html', 'w', encoding='utf-8') as template:
        template.write(output)

def generateAreasListPage(template_env, areas, playlists):
    country_data = utils.MadBoulderDatabase.getCountriesData()
    rockTypes_data = utils.zone_helpers.getRockTypeList()
    templatePageList = template_env.get_template('templates/templates/areas_list_page_template.html')

    output = templatePageList.render(
        zones=areas,
        playlists=playlists,
        country_data=country_data,
        rockTypes_data=rockTypes_data

    )
    with open('templates/bouldering-areas-list.html', 'w', encoding='utf-8') as template:
        template.write(output)

def generateAreaStatistics(problems, playlists):
    views_count = utils.zone_helpers.get_view_count_from_problems(problems)
    contributor_count = utils.zone_helpers.get_contributor_count_from_problems(problems)
    video_count = len(problems)
    sector_count =  len(playlists.get('sectors', []))
    data = [
        {
            'logo': 'fas fa-video-camera',
            'text': _('Videos'),
            'data': video_count
        },
        {
            'logo': 'fas fa-eye',
            'text': _('Views'),
            'data': views_count
        },
        {
            'logo': 'fas fa-user',
            'text': _('Contributors'),
            'data': contributor_count
        },
        {
            'logo': 'fa fa-map-marked',
            'text': _('Sectors'),
            'data': sector_count
        }
    ]

    return data



if __name__ == '__main__':
    main()
