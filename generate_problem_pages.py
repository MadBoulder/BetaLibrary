import os
from jinja2 import Environment, FileSystemLoader
import utils.helpers
import utils.pdf_guides
import utils.zone_helpers
import utils.MadBoulderDatabase
import utils.channel
from utils.grades import format_grade
from slugify import slugify

CLIMBER_FIELD = 'climber'
CLIMBER_CODE_FIELD = 'climber_code'
TITLE_FIELD = 'title'
NAME_FIELD = 'name'
GRADE_FIELD = 'grade'
GRADE_WITH_INFO_FIELD = 'grade_with_info'
ZONE_FIELD = 'zone'
ZONE_CODE_FIELD = 'zone_code'
SECTOR_FIELD = 'sector'
SECTOR_CODE_FIELD = 'sector_code'
BOULDER_FIELD = 'boulder'
BOULDER_CODE_FIELD = 'boulder_code'
GUIDES_FIELD = 'guides'
LINKS_FIELD = 'links'
LINK_FIELD = 'link'

UNKNOWN = 'Unknown'
# How many problems each "more problems" block shows
RELATED_LIMIT = 6


def _views(problem):
    try:
        return int(problem.get('viewCount') or 0)
    except (TypeError, ValueError):
        return 0


def _card(problem):
    """The few fields a problem card or a previous/next link needs."""
    name = problem[NAME_FIELD]
    return {
        'slug': problem['secure_slug'],
        'name': problem[TITLE_FIELD] if name == UNKNOWN else name,
        'grade': problem[GRADE_WITH_INFO_FIELD],
        'video_id': problem['id'],
    }


def _has_sector(problem):
    return bool(problem.get(SECTOR_CODE_FIELD)) and problem.get(SECTOR_FIELD, UNKNOWN) != UNKNOWN


def _order_key(problem):
    # Same order as the sector pages (generate_sector_pages.py sorts by name); the slug breaks ties.
    return (problem[NAME_FIELD], problem['secure_slug'])


def build_zone_navigation(problems):
    """
    Work out, for every problem of one zone, the problems its page links to.
    Everything is computed here, when the pages are generated, so the browser does no work.

    Returns {secure_slug: {'group_is_sector', 'more', 'prev', 'next', 'same_grade'}}:
      - group: the problems of the same sector, or the whole zone when the sector is unknown.
      - more: up to RELATED_LIMIT problems of the group, most viewed first.
      - prev / next: neighbours in the group's order (alphabetical, as on the sector pages).
      - same_grade: up to RELATED_LIMIT problems of the zone with the same grade, other sectors
        first, then most viewed, leaving out the ones already in "more".
    """
    zone_problems = sorted(problems, key=_order_key)
    by_sector = {}
    for problem in zone_problems:
        if _has_sector(problem):
            by_sector.setdefault(problem[SECTOR_CODE_FIELD], []).append(problem)
    by_grade = {}
    for problem in zone_problems:
        grade = format_grade(problem.get(GRADE_FIELD))
        if grade and grade != UNKNOWN:
            by_grade.setdefault(grade, []).append(problem)

    popular = lambda group: sorted(group, key=lambda p: (-_views(p), _order_key(p)))
    groups = {code: (group, {p['secure_slug']: i for i, p in enumerate(group)}, popular(group))
              for code, group in by_sector.items()}
    groups[None] = (zone_problems, {p['secure_slug']: i for i, p in enumerate(zone_problems)}, popular(zone_problems))
    by_grade = {grade: popular(group) for grade, group in by_grade.items()}

    navigation = {}
    for problem in zone_problems:
        slug = problem['secure_slug']
        in_sector = _has_sector(problem)
        sector_code = problem[SECTOR_CODE_FIELD] if in_sector else None
        group, positions, group_popular = groups[sector_code]
        index = positions[slug]

        more = [p for p in group_popular[:RELATED_LIMIT + 1] if p['secure_slug'] != slug][:RELATED_LIMIT]
        shown = {slug} | {p['secure_slug'] for p in more}

        grade = format_grade(problem.get(GRADE_FIELD))
        same_grade = [p for p in by_grade.get(grade, []) if p['secure_slug'] not in shown]
        # stable sort: keeps "most viewed first" inside each half
        same_grade.sort(key=lambda p: in_sector and p.get(SECTOR_CODE_FIELD) == sector_code)

        navigation[slug] = {
            'group_is_sector': in_sector,
            'more': [_card(p) for p in more],
            'prev': _card(group[index - 1]) if index > 0 else None,
            'next': _card(group[index + 1]) if index + 1 < len(group) else None,
            'same_grade': [_card(p) for p in same_grade[:RELATED_LIMIT]],
        }
    return navigation


def _absolute_path(url):
    """Guide thumbnails stored as 'static/...' must start with '/', or /problems/<zone>/... pages ask for /problems/<zone>/static/..."""
    if url and not url.startswith(('http://', 'https://', '/')):
        return '/' + url
    return url


def get_zone_guides(area):
    """
    The guidebooks and links the zone page shows (same data and filters as generate_pages.py).
    A guide's link can be a list [english, spanish]; the page picks one by language when served.
    """
    guides = []
    for guide in area.get(GUIDES_FIELD, []) or []:
        link = guide.get(LINK_FIELD)
        if not link:
            continue
        if isinstance(link, list):
            link_en = link[0] if link else ''
            link_es = link[1] if len(link) > 1 else link_en
        else:
            link_en = link_es = link
        if not link_en and not link_es:
            continue
        guides.append({
            'name': guide.get('name', ''),
            'link': link_en or link_es,
            'link_es': link_es or link_en,
            'thumbnail': _absolute_path(guide.get('thumbnail', '')),
            'affiliate': any(utils.helpers.is_affiliate_link(l) for l in (link_en, link_es)),
        })
    # guide_zone: the zone of a free PDF that has its own page (/guides/<zone>), else None
    links = [dict(link, guide_zone=utils.pdf_guides.zone_of_download(link[LINK_FIELD]))
             for link in area.get(LINKS_FIELD, []) or [] if link.get(LINK_FIELD)]
    return guides, links


def main():
    """
    Generate html templates for all the problems listed in the processed_data file
    IMPORTANT: the processed_data file should be up to date. It can be extracted from
    """
    videoData = utils.MadBoulderDatabase.getAllVideoData()
    boulderData = utils.MadBoulderDatabase.getAllBoulderData()
    areasData = utils.MadBoulderDatabase.getAreasData()
    countriesData = utils.MadBoulderDatabase.getCountriesData()

    dir_path_countries = 'templates/problems'
    utils.helpers.empty_and_create_dir(dir_path_countries)

    template_loader = FileSystemLoader(searchpath='.')
    template_env = Environment(loader=template_loader)
    template_env.filters['format_grade'] = format_grade
    # The page is generated once for both languages: the data the served page needs goes in as a
    # tojson literal (Jinja parses it). ensure_ascii=False keeps accents and emoji as they are.
    template_env.policies['json.dumps_kwargs'] = {'sort_keys': True, 'ensure_ascii': False}
    template = template_env.get_template('templates/templates/problem_template.html')

    for zone_code, problems in videoData.items():
        print(f"Generating Problems for {zone_code}")

        areaInfo = utils.zone_helpers.getStateAndCountryInfoFromData(areasData, countriesData, zone_code)
        navigation = build_zone_navigation(list(problems.values()))
        guides, links = get_zone_guides(areasData.get(zone_code, {}))

        for problem in problems.values():
            coordinates = None
            boulder_code = ''
            if zone_code in boulderData:
                boulder_code = problem.get(BOULDER_CODE_FIELD)
                if boulder_code and boulder_code in boulderData[zone_code]:
                    coordinates = boulderData[zone_code][boulder_code]['coordinates']

            boulder_name = problem.get(BOULDER_FIELD, '')

            file_name = problem['secure_slug']
            output = template.render(
                climber=problem[CLIMBER_FIELD],
                climber_code=problem[CLIMBER_CODE_FIELD],
                name=problem[NAME_FIELD],
                title=problem[TITLE_FIELD],
                grade=problem[GRADE_WITH_INFO_FIELD],
                base_grade=problem[GRADE_FIELD],
                zone=problem[ZONE_FIELD],
                zone_code=zone_code,
                sector=problem[SECTOR_FIELD],
                sector_code=problem[SECTOR_CODE_FIELD],
                video_url=utils.channel.getEmbedUrl(problem['id']),
                video_id=problem['id'],
                upload_date=problem.get('date', ''),
                areaInfo=areaInfo,
                file_name=file_name,
                coordinates=coordinates,
                boulder_code=boulder_code,
                boulder_name=boulder_name,
                nav=navigation[file_name],
                guides=guides,
                links=links
            )
            if not os.path.exists(f'templates/problems/{zone_code}'):
                os.mkdir(f'templates/problems/{zone_code}')

            with open(f'templates/problems/{file_name}.html', 'w', encoding='utf-8') as template_file:
                template_file.write(output)


if __name__ == '__main__':
    main()
