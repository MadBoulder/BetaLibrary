import os
import re
from jinja2 import Environment, FileSystemLoader
import json
import html
import utils.helpers
import utils.zone_helpers
import utils.MadBoulderDatabase
import utils.pdf_guides
import utils.problem_list
import utils.zone_seo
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

MAX_SECTOR_LINKS = 3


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
        for guide in guides:
            guide["affiliate"] = utils.helpers.is_affiliate_link(guide["link"])

        # problems (per zone: a zone without videos must not inherit the previous zone's)
        problems_dict = videoData.get(areaCode, {}) or {}
        problems_list = sorted(problems_dict.values(), key=lambda x: x['name'])

        # sectors
        sectors = utils.zone_helpers.getSectors(problems_dict) or []
        sectors.sort(key= lambda x: x)

        has_sectors = any(sector[0] != 'Unknown' for sector in sectors)

        # problem list: first page in the HTML, the whole list in a JSON file per zone
        problem_rows = utils.problem_list.build_rows(problems_list)
        problems_json_url = utils.problem_list.write_zone_json(areaCode, problem_rows, sectors)
        problem_list = {
            'rows': problem_rows[:utils.problem_list.PAGE_SIZE],
            'top': problem_rows[:utils.problem_list.TOP_SIZE],
            'total': len(problem_rows),
            'grades': [row['grade'] for row in problem_rows],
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
        overview = linkSectors(overviewHtml(area.get("overview", [""])[0]), sectors, areaCode, area[NAME_FIELD])

        
        output = templatePage.render(
            problems=problems_list,
            sectors=sectors,
            area_code=areaCode,
            name=area[NAME_FIELD],
            rock_type=utils.zone_helpers.getRockTypeStr(area.get(ROCK_TYPE_FIELD, "")),
            overview=overview,
            tag_name=area[NAME_FIELD].replace("'", r"\'"),
            links_list=[dict(link, link=utils.pdf_guides.page_link(link[LINK_FIELD], 'en')) for link in links],
            guides_list=guides,
            has_sectors=has_sectors,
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
        for guide in guides_es:
            guide["affiliate"] = utils.helpers.is_affiliate_link(guide["link"])
        overviews = area.get("overview", [""])
        overview_es = linkSectors(overviewHtml(overviews[1] if len(overviews) > 1 else overviews[0]),
                                  sectors, areaCode, area[NAME_FIELD], lang_prefix='/es')

        output = templatePage_es.render(
            problems=problems_list,
            sectors=sectors,
            area_code=areaCode,
            name=area[NAME_FIELD],
            rock_type=utils.zone_helpers.getRockTypeStr(area.get(ROCK_TYPE_FIELD, "")),
            overview=overview_es,
            tag_name=area[NAME_FIELD].replace("'", r"\'"),
            links_list=[dict(link, link=utils.pdf_guides.page_link(link[LINK_FIELD], 'es')) for link in links],
            guides_list=guides_es,
            has_sectors=has_sectors,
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


def linkSectors(overview, sectors, areaCode, areaName, lang_prefix=''):
    """Link the first mention of each sector in the overview to its page, up to MAX_SECTOR_LINKS.
    Case-sensitive: "Techos" is the sector, "techos" are just roofs."""
    slugs = {html.escape(name, quote=False): slug for name, slug, *_rest in sectors
             if name not in ('Unknown', areaName) and len(name) > 3}
    # "Calico Basin - Kraft Boulders" is also found as "Kraft Boulders" (not one word: "Upper" is too vague)
    for name, slug in list(slugs.items()):
        short_name = name.split(' - ')[-1]
        if ' ' in short_name:
            slugs.setdefault(short_name, slug)
    if not slugs:
        return overview
    # longest first: "La Fuente Este" before "La Fuente"
    names = '|'.join(re.escape(name) for name in sorted(slugs, key=len, reverse=True))
    # existing links and tags are matched first, so they are left as they are
    pattern = re.compile(rf"<a\b.*?</a>|<[^>]*>|(?<!\w)({names})(?!\w)", re.DOTALL)
    linked = set()

    def link(match):
        name = match.group(1)
        if not name or slugs[name] in linked or len(linked) >= MAX_SECTOR_LINKS:
            return match.group(0)
        linked.add(slugs[name])
        return f'<a href="{lang_prefix}/sectors/{areaCode}/{slugs[name]}">{name}</a>'

    return pattern.sub(link, overview)


def zonePageEnvironment(language):
    """Jinja environment for the zone pages, with _() translating to language (None: English)."""
    env = Environment(loader=FileSystemLoader(searchpath='.'), extensions=[jinja_i18n])
    translations = Translations.load('translations', [language]) if language else Translations()
    env.install_gettext_translations(translations, newstyle=True)
    env.filters['format_grade'] = format_grade
    env.filters['format_views'] = utils.helpers.format_views
    env.globals['zone_title'] = utils.zone_seo.zone_title
    env.globals['zone_description'] = utils.zone_seo.zone_description
    env.globals['zone_intro'] = utils.zone_seo.zone_intro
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
    """
    Areas list page (/bouldering-areas-list) and the static GeoJSON the areas map (/map) loads.
    Both are generated from the same list of areas, so they always show the same areas.
    """
    country_data = utils.MadBoulderDatabase.getCountriesData()
    rockTypes_data = utils.zone_helpers.getRockTypeList()
    templatePageList = template_env.get_template('templates/templates/areas_list_page_template.html')

    area_items = areasIndexItems(areas, playlists, country_data)
    used_countries = sorted({item['country'] for item in area_items if item['country']},
                            key=lambda code: areaCountryName(country_data, code, 0))
    used_rocks = [code for code in rockTypes_data if any(item['rock'] == code for item in area_items)]

    output = templatePageList.render(
        areas=area_items,
        countries=[{'code': code,
                    'name_en': areaCountryName(country_data, code, 0),
                    'name_es': areaCountryName(country_data, code, 1)} for code in used_countries],
        rocks=[{'code': code, 'name': rockTypes_data[code]} for code in used_rocks],
    )
    with open('templates/bouldering-areas-list.html', 'w', encoding='utf-8') as template:
        template.write(output)

    generateAreasGeoJSON(area_items, country_data, used_countries)


# Rock codes stored in the area data that are spellings of a code in utils.zone_helpers.getRockTypeList()
AREAS_INDEX_ROCK_ALIASES = {'granite': 'gran', 'aren': 'sand'}
AREAS_GEOJSON_PATH = 'static/data/areas.geojson'


def areaCountryName(country_data, country_code, lang_index):
    """Country name in English (0) or Spanish (1); the stored name is [en, es] or a plain string."""
    name = (country_data or {}).get(country_code, {}).get('name', country_code)
    if isinstance(name, list):
        return name[lang_index] if len(name) > lang_index else name[0]
    return name


def areaThumbnail(playlist, size):
    """YouTube thumbnail of the area's playlist: 'medium' is 320x180, 'high' is 480x360."""
    thumbnails = (playlist or {}).get('thumbnails', {}) or {}
    return thumbnails.get(size) or thumbnails.get('medium') or thumbnails.get('high') or thumbnails.get('default') or ''


def areasIndexItems(areas, playlists, country_data):
    """One entry per area with what the areas list and the areas map show, sorted by name."""
    import unicodedata
    items = []
    for zone_code, area in (areas or {}).items():
        playlist = (playlists or {}).get(zone_code)
        if not playlist:
            # Same rule as the previous list: an area without a playlist has no videos to show yet
            continue
        rock = str(area.get(ROCK_TYPE_FIELD, '') or '').lower()
        rock = AREAS_INDEX_ROCK_ALIASES.get(rock, rock)
        items.append({
            'code': zone_code,
            'name': area.get(NAME_FIELD, zone_code),
            'country': area.get(COUNTRY_CODE_FIELD, '') or '',
            'rock': rock,
            'problems': int(playlist.get('video_count', 0) or 0),
            'altitude': area.get(ALTITUDE_FIELD),
            'lat': area.get(LATITUDE_FIELD),
            'lng': area.get(LONGITUDE_FIELD),
            'thumb_320': areaThumbnail(playlist, 'medium'),
            'thumb_480': areaThumbnail(playlist, 'high'),
        })
    def sort_key(item):
        # Accents folded; names in other scripts ("恵那笠置山 (Ena Kasagiyama)") sort by their Latin part
        folded = unicodedata.normalize('NFKD', item['name']).encode('ascii', 'ignore').decode().lower()
        return folded.lstrip(' ()-.,\'"') or item['name'].lower()
    items.sort(key=sort_key)
    return items


def generateAreasGeoJSON(area_items, country_data, used_countries):
    """
    Static GeoJSON of all the areas for the areas map, regenerated with the areas list every day.
    Besides the features it carries "countries": {code: [English name, Spanish name]} for the filters.
    """
    features = []
    for item in area_items:
        try:
            lat = round(float(item['lat']), 5)
            lng = round(float(item['lng']), 5)
        except (TypeError, ValueError):
            continue
        features.append({
            'type': 'Feature',
            'geometry': {'type': 'Point', 'coordinates': [lng, lat]},
            'properties': {
                'code': item['code'],
                'name': item['name'],
                'url_en': '/' + item['code'],
                'url_es': '/es/' + item['code'],
                'country': item['country'],
                'rock': item['rock'],
                'problems': item['problems'],
                'thumb': item['thumb_320'],
            },
        })
    collection = {
        'type': 'FeatureCollection',
        'countries': {code: [areaCountryName(country_data, code, 0), areaCountryName(country_data, code, 1)]
                      for code in used_countries},
        'features': features,
    }
    os.makedirs(os.path.dirname(AREAS_GEOJSON_PATH), exist_ok=True)
    with open(AREAS_GEOJSON_PATH, 'w', encoding='utf-8') as geojson_file:
        json.dump(collection, geojson_file, ensure_ascii=False, separators=(',', ':'))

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
