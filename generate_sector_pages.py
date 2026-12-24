import html
import os
import re
from jinja2 import Environment, FileSystemLoader
import utils.helpers
import utils.zone_helpers
import utils.MadBoulderDatabase
import utils.problem_list
from utils.grades import format_grade
from slugify import slugify
from generate_pages import overviewHtml

MAX_META_DESCRIPTION = 160


def metaDescription(overview_html):
    """First sentences of the overview as plain text, as many as fit in a search result."""
    text = html.unescape(re.sub(r'<[^>]*>', '', overview_html.replace('</p><p>', ' ')))
    description = ''
    for sentence in re.split(r'(?<=[.!?])\s+', text.strip()):
        if len(description) + len(sentence) + 1 > MAX_META_DESCRIPTION:
            break
        description = f'{description} {sentence}'.strip()
    if description or not text.strip():
        return description
    return text[:MAX_META_DESCRIPTION - 1].rsplit(' ', 1)[0].rstrip(',;:') + '…'


def main():
    """
    Generate html templates for all the sectors listed in the processed_data file
    IMPORTANT: the processed_data file should be up to date. It can be extracted from 
    """

    
    dir_path_countries = 'templates/sectors'
    utils.helpers.empty_and_create_dir(dir_path_countries)

    areasData = utils.MadBoulderDatabase.getAreasData()
    videoData = utils.MadBoulderDatabase.getAllVideoData()
    countriesData = utils.MadBoulderDatabase.getCountriesData()
    playlistsData = utils.MadBoulderDatabase.getPlaylistsData()
    sectorsData = utils.MadBoulderDatabase.getSectorsData()

    template_loader = FileSystemLoader(searchpath='.')
    template_env = Environment(loader=template_loader)
    template_env.filters['format_grade'] = format_grade
    # The page is generated once for both languages: the data the served page needs goes in as a
    # tojson literal (Jinja parses it). ensure_ascii=False keeps accents and emoji as they are.
    template_env.policies['json.dumps_kwargs'] = {'sort_keys': True, 'ensure_ascii': False}
    template_env.filters['format_views'] = utils.helpers.format_views

    for areaCode, area in areasData.items():
        print("generating sectors for: " + area['name'])
        # per zone: a zone without videos or playlist must not inherit the previous zone's
        problems_zone = videoData.get(areaCode, {}) or {}
        sectors = utils.zone_helpers.getSectors(problems_zone) or []
        playlist = playlistsData.get(areaCode, {}) or {}
        # the sector lists filter the zone's JSON, which generate_pages.py writes (same rows and
        # sector order, so the same content hash in the URL)
        zone_rows = utils.problem_list.build_rows(problems_zone.values())
        _, problems_json_url = utils.problem_list.zone_json(areaCode, zone_rows, sorted(sectors))
        areaInfo = utils.zone_helpers.getStateAndCountryInfoFromData(areasData, countriesData, areaCode)


        for sector in sectors:
            problems = utils.zone_helpers.get_problems_from_sector(problems_zone, sector[1])
            problems.sort(key= lambda x: x['name'])
               
            video_id = ""
            video_thumbnail = ""
            if 'sectors' in playlist:
                for sectorPlaylistCode, sectorPLaylist in playlist['sectors'].items():
                    if slugify(sector[1]) == sectorPlaylistCode:
                        video_id = sectorPLaylist['id']
                        thumbs = sectorPLaylist.get('thumbnails', {}) or {}
                        video_thumbnail = thumbs.get('high') or thumbs.get('medium') or thumbs.get('default') or ''
            # Video used as the social-preview image: the most viewed problem of the sector
            image_video_id = ""
            if problems:
                image_video_id = max(problems, key=lambda x: int(x.get('viewCount', 0) or 0)).get('id', '')
            if video_id and not video_thumbnail and image_video_id:
                video_thumbnail = 'https://i.ytimg.com/vi/' + image_video_id + '/hqdefault.jpg'
            rows = utils.problem_list.build_rows(problems)
            # every problem of the sector is in the HTML (links for search engines); the JSON only
            # serves filtering and sorting
            problem_list = {
                'rows': rows,
                'total': len(rows),
                'bands': [(b, utils.problem_list.BAND_LABELS.get(b, '')) for b in utils.problem_list.bands_present(rows)],
                'json_url': problems_json_url,
                'page_size': max(len(rows), 1),
            }
            # [english, spanish]: the served page picks the language. Most sectors have no text.
            overviews = (sectorsData.get(areaCode, {}) or {}).get(slugify(sector[1]), {}).get('overview') or []
            overview = [overviewHtml(text) for text in overviews]
            template = template_env.get_template(
                'templates/templates/sector_page_template.html')
            output = template.render(
                zone_code=areaCode,
                zone_name=area['name'],
                sector=sector,
                sector_code=slugify(sector[1]),
                problems=problems,
                video_id=video_id,
                video_thumbnail=video_thumbnail,
                image_video_id=image_video_id,
                problem_list=problem_list,
                overview=overview,
                meta_description=[metaDescription(text) for text in overview],
                areaInfo=areaInfo
            )
            if not os.path.exists(f'templates/sectors/{areaCode}'):
                os.mkdir(f'templates/sectors/{areaCode}')

            with open(f'templates/sectors/{areaCode}/{slugify(sector[1])}.html', 'w', encoding='utf-8') as template:
                template.write(output)


if __name__ == '__main__':
    main()
