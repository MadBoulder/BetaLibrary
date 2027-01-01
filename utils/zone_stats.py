"""Numbers, charts and medals of each area, for the Stats tab of its page.

Everything comes from the videos and the areas, so it is recalculated every time the pages are generated.
The texts (names, descriptions) are in templates/elements/zone-stats.html.
"""
from collections import Counter, defaultdict
from datetime import date

from utils.climber_stats import (LEVELS, NOT_A_PERSON, calendar_rows, contributor_display_name, longest_run,
                                 month_number)
from utils.grades import FONT_SCALE, FONT_TO_V, V_SCALE, format_grade, grade_index, japanese_step, v_step

# Medal -> what it takes to get bronze, silver and gold.
# Set so that about one area in four has the bronze, one in ten the silver and a handful the gold.
MEDALS = {
    'videos': (25, 80, 250),
    'people': (6, 15, 40),             # contributors
    'views': (20000, 75000, 250000),   # views of all its videos
    'hit': (3500, 10000, 40000),       # views of its most watched video
    'sectors': (4, 10, 20),
    'ladder': (6, 10, 14),             # difficulties in a row, none missing (see difficulty)
    'hardest': tuple(FONT_SCALE.index(g) for g in ('8B', '8C', '9A')),
    'power': (3, 10, 25),              # problems of 8A or harder
    'easy': (3, 10, 35),               # problems of 5+ or easier
    'streak': (4, 8, 15),              # months in a row with some video
    'recent': (5, 15, 50),             # videos in the last 12 months
    'years': (4, 6, 8),                # different years with videos
    'altitude': (1200, 1900, 2500),    # metres
    'podium': (3, 2, 1),               # position in its country by videos
}
# Being the only number one of all the areas in any of these is a record
NOT_RECORDS = ('hardest', 'years', 'podium')
# More videos do not bring these closer in a way that a progress bar can show
NOT_GOALS = ('hardest', 'altitude', 'podium')

HARD_FROM = FONT_SCALE.index('8A')
EASY_TO = FONT_SCALE.index('5+')

PODIUM_MIN_AREAS = 4       # in the country, for a position in it to mean something
HARDER_MIN_PROBLEMS = 10   # with a grade, to compare how hard an area is
TOP_PEOPLE = 10            # the rest are folded
TOP_SECTORS = 8
NEXT_GOALS = 3
PANEL_TOP = 5              # in the panel of a medal, the first areas
PANEL_AROUND = 2           # and the ones just above and just below


def _views(video):
    return int(video['viewCount'])


def difficulty(index):
    """Position on V_SCALE of a position on FONT_SCALE. The V grades are the wider steps, so areas graded
    in V and in Font can be compared: every V grade has a Font grade, but not the other way round."""
    return V_SCALE.index(FONT_TO_V.get(FONT_SCALE[index], 'V0'))


def _is_converted(video, in_v):
    """Whether its grade is written in another scale than the one of the chart."""
    grade = video['grade_with_info']
    if in_v:
        return v_step(grade) is None
    # '三段 (7c+)' brings its Font grade
    return v_step(grade) is not None or (japanese_step(grade) is not None and '(' not in grade)


def _case(video):
    return {'name': video['name'], 'slug': video['secure_slug'], 'id': video['id'],
            'grade': format_grade(video['grade_with_info']), 'views': _views(video), 'date': video['date'][:10]}


def _numbers(videos, area, today):
    """What an area has, without looking at the others."""
    graded = [(index, video) for video in videos if (index := grade_index(video['grade_with_info'])) is not None]
    by_date = sorted(videos, key=lambda video: video['date'])
    most_viewed = max(videos, key=_views)
    hardest = max(graded, key=lambda item: (item[0], _views(item[1])), default=None)
    people = defaultdict(list)
    for video in videos:
        if video['climber_code'] not in NOT_A_PERSON:
            people[video['climber_code']].append(video)
    run, run_from, run_to = longest_run(difficulty(index) for index, _ in graded)
    a_year_ago = f'{today.year - 1}{today.isoformat()[4:]}'

    return {
        'values': {
            'videos': len(videos),
            'people': len(people),
            'views': sum(map(_views, videos)),
            'hit': _views(most_viewed),
            'sectors': len({v['sector_code'] for v in videos if v['sector'] != 'Unknown'}),
            'ladder': run,
            'hardest': hardest[0] if hardest else -1,
            'power': sum(index >= HARD_FROM for index, _ in graded),
            'easy': sum(index <= EASY_TO for index, _ in graded),
            'streak': longest_run(map(month_number, videos))[0],
            'recent': sum(video['date'][:10] > a_year_ago for video in videos),
            'years': len({video['date'][:4] for video in videos}),
            'altitude': int(float(area.get('altitude') or 0)),
        },
        'graded': graded,
        'in_v': sum(v_step(video['grade_with_info']) is not None for _, video in graded) * 2 > len(graded),
        'run': (run_from, run_to),
        'people': people,
        'hardest': _case(hardest[1]) if hardest else None,
        'most_viewed': _case(most_viewed),
        'first': _case(by_date[0]),
        'latest': _case(by_date[-1]),
    }


def _level(medal, value):
    """0 without the medal, 1 bronze, 2 silver, 3 gold."""
    if medal == 'podium':
        return 4 - value if 1 <= value <= 3 else 0
    return sum(value >= needed for needed in MEDALS[medal])


def _positions(values):
    """{code: position}, from the highest value: the same value shares the position."""
    first = {}
    for index, value in enumerate(sorted(values.values(), reverse=True)):
        first.setdefault(value, index + 1)
    return {code: first[value] for code, value in values.items()}


def _panel(code, ranked):
    """The rows of a ranking for the panel of a medal: the first ones and those around the area."""
    index = ranked.index(code)
    return [ranked[other] for other in range(len(ranked))
            if other < PANEL_TOP or abs(other - index) <= PANEL_AROUND]


def _share(value, most):
    return round(100 * value / most, 1)


def _grade_bars(own):
    """The problems of each grade, in the scale that the area uses."""
    if not own['graded']:
        return []
    scale = V_SCALE if own['in_v'] else FONT_SCALE
    counts = Counter(difficulty(index) if own['in_v'] else index for index, _ in own['graded'])
    most = max(counts.values())
    return [{'grade': scale[index], 'videos': counts[index], 'share': _share(counts[index], most)}
            for index in range(min(counts), max(counts) + 1)]


def _run_range(own):
    """First and last grade of the longest run, in the scale of the area."""
    first, last = own['run']
    if first is None:
        return None
    if own['in_v']:
        return V_SCALE[first], V_SCALE[last]
    inside = [index for index, _ in own['graded'] if first <= difficulty(index) <= last]
    return FONT_SCALE[min(inside)], FONT_SCALE[max(inside)]


def _growth(videos):
    """The videos that the area had at the end of each year, with no year missing."""
    years = Counter(int(video['date'][:4]) for video in videos)
    total, rows = 0, []
    for year in range(min(years), max(years) + 1):
        total += years[year]
        rows.append({'year': year, 'new': years[year], 'total': total})
    for index, row in enumerate(rows):
        row['x'] = round(100 * (index + 0.5) / len(rows), 2)
        row['y'] = _share(row['total'], total)
    return rows


def _people(own):
    """Every contributor of the area, who has more videos first."""
    rows = []
    for code, videos in own['people'].items():
        graded = [video for video in videos if grade_index(video['grade_with_info']) is not None]
        hardest = max(graded, key=lambda video: grade_index(video['grade_with_info']), default=None)
        rows.append({
            'code': code, 'name': contributor_display_name(videos[0]['climber']), 'videos': len(videos),
            'views': sum(map(_views, videos)),
            'hardest': format_grade(hardest['grade_with_info']) if hardest else '',
        })
    rows.sort(key=lambda row: (-row['videos'], -row['views'], row['name']))
    positions = _positions({row['code']: row['videos'] for row in rows})
    return [dict(row, position=positions[row['code']], share=_share(row['videos'], rows[0]['videos']))
            for row in rows]


def _sectors(videos):
    counts = Counter(video['sector_code'] for video in videos if video['sector'] != 'Unknown')
    names = {video['sector_code']: video['sector'] for video in videos}
    rows = sorted(counts.items(), key=lambda item: (-item[1], names[item[0]]))[:TOP_SECTORS]
    return [{'code': code, 'name': names[code], 'videos': count, 'share': _share(count, rows[0][1])}
            for code, count in rows]


def _highlights(own):
    """Its hardest problem, the most watched, the first and the latest, without repeating any."""
    found, seen = [], set()
    for kind in ('hardest', 'most_viewed', 'latest', 'first'):
        case = own[kind]
        if case and case['slug'] not in seen:
            seen.add(case['slug'])
            found.append(dict(case, kind=kind))
    return found


def build(areas, videos, today=None):
    """(stats, rankings).

    stats: {area code: what templates/elements/zone-stats.html shows}, for the areas with videos.
    rankings: {medal: what templates/elements/zone-medal-ranking.html shows}, with the areas that have it.
    """
    today = today or date.today()
    in_area = {code: list(videos[code].values()) for code in areas if videos.get(code)}
    numbers = {code: _numbers(in_area[code], areas[code], today) for code in in_area}

    countries = defaultdict(dict)
    for code, own in numbers.items():
        countries[areas[code].get('country')][code] = own['values']['videos']
    country_position = {}
    for country, counts in countries.items():
        if country:
            country_position.update(_positions(counts))
    for code, own in numbers.items():
        ranked = len(countries[areas[code].get('country')]) >= PODIUM_MIN_AREAS
        own['values']['podium'] = country_position.get(code, 0) if ranked else 0

    values = {medal: {code: own['values'][medal] for code, own in numbers.items()} for medal in MEDALS}
    position = {medal: _positions(values[medal]) for medal in MEDALS if medal != 'podium'}
    firsts = {medal: sum(place == 1 for place in places.values()) for medal, places in position.items()}
    holders = {medal: Counter(_level(medal, value) for value in values[medal].values()) for medal in MEDALS}

    # every medal has its ranking: with the same value goes first who has more videos. The podium is one
    # ranking per country, and in its page first go the countries with more videos.
    position['podium'] = values['podium']
    in_country = Counter()
    for code, own in numbers.items():
        in_country[areas[code].get('country')] += own['values']['videos']

    def ranked(medal, codes):
        def order(code):
            country = areas[code].get('country') or ''
            return ((-in_country[country], country, values[medal][code]) if medal == 'podium'
                    else (-values[medal][code],), -values['videos'][code], areas[code]['name'])
        return sorted(codes, key=order)

    order = {medal: ranked(medal, numbers) for medal in MEDALS if medal != 'podium'}

    def is_record(medal, code):
        return medal not in NOT_RECORDS and position[medal][code] == 1 and firsts[medal] == 1

    def row(medal, code):
        return {'code': code, 'name': areas[code]['name'], 'position': position[medal][code],
                # the figure of the podium is the videos: the position is already there
                'value': values['videos' if medal == 'podium' else medal][code]}

    rankings = {}
    for medal in MEDALS:
        rows = []
        for code in ranked(medal, [code for code, value in values[medal].items() if _level(medal, value)]):
            own = numbers[code]
            rows.append(dict(
                row(medal, code), country=areas[code].get('country') or '', level=_level(medal, values[medal][code]),
                record=is_record(medal, code),
                case=own['most_viewed'] if medal == 'hit' else own['hardest'] if medal == 'hardest' else None,
                range=_run_range(own) if medal == 'ladder' else None))
        rankings[medal] = {'id': medal, 'rows': rows, 'total_areas': len(numbers),
                           'holders': [sum(line['level'] >= level for line in rows) for level in (1, 2, 3)]}

    # how hard each area is: the average position of its grades
    average = {code: sum(index for index, _ in own['graded']) / len(own['graded'])
               for code, own in numbers.items() if len(own['graded']) >= HARDER_MIN_PROBLEMS}

    stats = {}
    for code, own in numbers.items():
        medals, goals = [], []
        for medal, needed in MEDALS.items():
            value = own['values'][medal]
            level = _level(medal, value)
            if level:
                place = position[medal][code]
                # the podium is only among the areas of its country
                others = order[medal] if medal != 'podium' else ranked(medal, countries[areas[code]['country']])
                medals.append({
                    'id': medal, 'level': level, 'value': value, 'position': place,
                    'record': is_record(medal, code),
                    'areas': len(others), 'panel': [row(medal, other) for other in _panel(code, others)],
                    'holders': sum(holders[medal][other] for other in range(level, len(LEVELS) + 1)),
                })
            if level < len(LEVELS) and medal not in NOT_GOALS and value:
                goals.append({'id': medal, 'level': level + 1, 'value': value, 'needed': needed[level],
                              'share': int(100 * value / needed[level])})
        # first the best ones, and among them the ones that fewer areas have
        medals.sort(key=lambda medal: (not medal['record'], -medal['level'], medal['holders']))
        goals.sort(key=lambda goal: -goal['share'])

        harder = None
        if code in average and len(average) > 1:
            harder = round(100 * sum(other < average[code] for other in average.values()) / (len(average) - 1))
        people = _people(own)
        country_areas = len(countries[areas[code].get('country')])
        stats[code] = {
            **own['values'],
            'total_areas': len(numbers),
            'position': position['videos'][code],
            'country_areas': country_areas,
            'country_position': country_position.get(code) if country_areas >= PODIUM_MIN_AREAS else None,
            'since': own['first']['date'][:4],
            'medals': medals,
            'goals': [goal for goal in goals if goal['share'] >= 40][:NEXT_GOALS],
            'run_range': _run_range(own),
            'hardest_problem': own['hardest'],
            'most_viewed': own['most_viewed'],
            'highlights': _highlights(own),
            'contributors': people,
            'unknown_videos': own['values']['videos'] - sum(row['videos'] for row in people),
            'grades': _grade_bars(own),
            'converted': sum(_is_converted(video, own['in_v']) for _, video in own['graded']),
            'without_grade': own['values']['videos'] - len(own['graded']),
            'harder_than': harder,
            'growth': _growth(in_area[code]),
            'calendar': calendar_rows(Counter(map(month_number, in_area[code]))),
            'top_sectors': _sectors(in_area[code]),
        }
    return stats, rankings
