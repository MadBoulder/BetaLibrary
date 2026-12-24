"""Numbers, charts and medals of each contributor, for their public page.

Everything comes from the contributors' videos and the areas, so it is recalculated every time the
pages are generated. The texts (names, descriptions) are in templates/elements/climber-stats.html.
"""
from collections import Counter, defaultdict

from utils.grades import FONT_SCALE, FONT_TO_V, format_grade, grade_index

# Medal -> what it takes to get bronze, silver and gold.
# Set so that about one contributor in four has some bronze and only a handful have a gold.
MEDALS = {
    'videos': (10, 50, 200),          # videos
    'areas': (5, 15, 40),             # different areas
    'home_area': (10, 25, 75),        # videos in one single area
    'countries': (3, 5, 8),           # different countries
    'rock_types': (3, 5, 7),          # different kinds of rock
    'ladder': (5, 9, 13),             # consecutive grades, none missing
    'grade': tuple(FONT_SCALE.index(g) for g in ('7A', '8A', '8C')),  # hardest problem
    'first': (1, 5, 20),              # areas whose first video is theirs
    'alone': (1, 3, 10),              # areas where nobody else has videos
    'streak': (3, 6, 12),             # months in a row with some video
    'views': (1000, 10000, 100000),   # views of their most watched video
    'years': (3, 5, 7),               # different years with some video
}
LEVELS = ('bronze', 'silver', 'gold')

# Being the only number one of the whole site in any of these is a record
RECORDS = ('videos', 'areas', 'home_area', 'countries', 'first', 'alone', 'streak', 'views')

# To lead an area: at least this many videos there, and other contributors to beat
LEADER_MIN_VIDEOS = 5
LEADER_MIN_CONTRIBUTORS = 3

TOP_AREAS = 8
NEXT_GOALS = 3


def _month(video):
    return int(video['date'][:4]) * 12 + int(video['date'][5:7]) - 1


def _longest_run(numbers):
    """(length, first, last) of the longest run of consecutive numbers."""
    best = (0, None, None)
    start = previous = None
    for number in sorted(set(numbers)):
        if previous is None or number != previous + 1:
            start = number
        previous = number
        if number - start + 1 > best[0]:
            best = (number - start + 1, start, number)
    return best


def _link(video):
    return {'name': video['name'], 'slug': video['secure_slug'], 'grade': format_grade(video['grade_with_info'])}


def _numbers(videos, areas):
    """What one contributor has done, without looking at the others."""
    zones = Counter(v['zone_code'] for v in videos)
    zone_names = {v['zone_code']: v['zone'] for v in videos}
    # areas without a page have no country or rock type
    countries = Counter()
    rocks = Counter()
    for code, count in zones.items():
        area = areas.get(code) or {}
        if area.get('country'):
            countries[area['country']] += count
        if area.get('rock_type'):
            rocks[area['rock_type'][:4]] += count  # one area has 'granite' instead of 'gran'

    graded = [(index, v) for v in videos if (index := grade_index(v['grade_with_info'])) is not None]
    hardest = max(graded, key=lambda item: (item[0], int(item[1]['viewCount'])), default=None)
    most_viewed = max(videos, key=lambda v: int(v['viewCount']))
    home, home_count = zones.most_common(1)[0]
    ladder, ladder_from, ladder_to = _longest_run(index for index, _ in graded)

    return {
        'values': {
            'videos': len(videos),
            'areas': len(zones),
            'home_area': home_count,
            'countries': len(countries),
            'rock_types': len(rocks),
            'ladder': ladder,
            'grade': hardest[0] if hardest else -1,
            'streak': _longest_run(_month(v) for v in videos)[0],
            'views': int(most_viewed['viewCount']),
            'years': len({v['date'][:4] for v in videos}),
        },
        'zones': zones,
        'zone_names': zone_names,
        'countries': countries,
        'rocks': rocks,
        'grades': Counter(index for index, _ in graded),
        'hardest': _link(hardest[1]) if hardest else None,
        'most_viewed': _link(most_viewed),
        'home': zone_names[home],
        'ladder_range': (FONT_SCALE[ladder_from], FONT_SCALE[ladder_to]) if ladder else None,
        'months': Counter(_month(v) for v in videos),
        'views_total': sum(int(v['viewCount']) for v in videos),
    }


def _level(medal, value):
    """0 without the medal, 1 bronze, 2 silver, 3 gold."""
    return sum(value >= needed for needed in MEDALS[medal])


def _calendar(months):
    """[{'year': 2026, 'months': [(videos, shade 0-4), ...]}, ...], newest first and with no year missing."""
    most = max(months.values())
    first, last = min(months) // 12, max(months) // 12
    return [
        {'year': year, 'months': [
            (count, -(-4 * count // most)) for count in (months.get(year * 12 + m, 0) for m in range(12))
        ]}
        for year in range(last, first - 1, -1)
    ]


def _grade_bars(grades):
    if not grades:
        return []
    most = max(grades.values())
    return [
        {'grade': FONT_SCALE[i], 'v': FONT_TO_V.get(FONT_SCALE[i]), 'videos': grades.get(i, 0),
         'share': round(100 * grades.get(i, 0) / most, 1)}
        for i in range(min(grades), max(grades) + 1)
    ]


def _bars(counter, names, limit=None):
    items = sorted(counter.items(), key=lambda item: (-item[1], str(names.get(item[0]))))
    most = items[0][1] if items else 1
    return [
        {'code': code, 'name': names.get(code, code), 'videos': count, 'share': round(100 * count / most, 1)}
        for code, count in items[:limit]
    ]


def build(contributors, areas, countries, rock_types):
    """{contributor code: the 'climber' that templates/elements/climber-stats.html shows}."""
    numbers = {
        code: _numbers(list(data['videos'].values()), areas)
        for code, data in contributors.items() if data.get('videos')
    }

    # What needs everybody's videos: who was first, who is alone and who leads in each area
    first_in = {}
    people_in = defaultdict(dict)
    for code, own in numbers.items():
        for zone, count in own['zones'].items():
            people_in[zone][code] = count
        for video in contributors[code]['videos'].values():
            key = (video['date'], code)
            if video['zone_code'] not in first_in or key < first_in[video['zone_code']]:
                first_in[video['zone_code']] = key
    firsts = Counter(code for _, code in first_in.values())
    alone = Counter(next(iter(people)) for people in people_in.values() if len(people) == 1)
    leads = defaultdict(list)
    for zone, people in people_in.items():
        if len(people) < LEADER_MIN_CONTRIBUTORS:
            continue
        (leader, count), (_, second) = Counter(people).most_common(2)
        if count >= LEADER_MIN_VIDEOS and count > second:
            leads[leader].append({
                'code': zone if zone in areas else None, 'name': numbers[leader]['zone_names'][zone], 'videos': count})
    for code, own in numbers.items():
        own['values']['first'] = firsts[code]
        own['values']['alone'] = alone[code]

    # How many contributors have each medal at each level, and the best value of each record
    holders = {medal: Counter() for medal in MEDALS}
    best = {}
    for medal in MEDALS:
        values = [own['values'][medal] for own in numbers.values()]
        for value in values:
            for level in range(1, _level(medal, value) + 1):
                holders[medal][level] += 1
        top = max(values)
        best[medal] = top if values.count(top) == 1 else None

    country_names = {code: country['name'] for code, country in countries.items()}
    result = {}
    for code, own in numbers.items():
        values = own['values']
        medals, goals = [], []
        for medal, needed in MEDALS.items():
            value = values[medal]
            level = _level(medal, value)
            if level:
                medals.append({
                    'id': medal, 'level': level, 'value': value,
                    'holders': holders[medal][level],
                    'record': medal in RECORDS and value == best[medal],
                })
            if level < 3 and medal != 'grade' and value:
                goals.append({
                    'id': medal, 'level': level + 1, 'value': value, 'needed': needed[level],
                    'share': round(100 * value / needed[level]),
                })
        medals.sort(key=lambda medal: (not medal['record'], -medal['level'], medal['holders']))
        goals.sort(key=lambda goal: -goal['share'])
        leads[code].sort(key=lambda area: (-area['videos'], area['name']))

        first_month = min(own['months'])
        result[code] = {
            'contributors': len(numbers),
            'videos': values['videos'],
            'areas': values['areas'],
            'countries': values['countries'],
            'views': own['views_total'],
            'since': [first_month // 12, first_month % 12 + 1],
            'hardest': own['hardest'],
            'most_viewed': own['most_viewed'],
            'home': own['home'],
            'ladder_range': own['ladder_range'],
            'medals': medals,
            'goals': [goal for goal in goals if goal['share'] >= 40][:NEXT_GOALS],
            'leads': leads[code],
            'calendar': _calendar(own['months']),
            'grades': _grade_bars(own['grades']),
            'top_areas': [
                dict(bar, code=bar['code'] if bar['code'] in areas else None)
                for bar in _bars(own['zones'], own['zone_names'], TOP_AREAS)
            ],
            'top_countries': _bars(own['countries'], country_names),
            'rocks': _bars(own['rocks'], rock_types),
            'located_videos': sum(own['countries'].values()),
        }
    return result
