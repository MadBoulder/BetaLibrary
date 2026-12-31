"""Numbers, charts and medals of each contributor, for their public page, and the ranking of each medal.

Everything comes from the contributors' videos and the areas, so it is recalculated every time the
pages are generated. The texts (names, descriptions) are in templates/elements/medal-texts.html.
"""
import re
from calendar import monthrange
from collections import Counter, defaultdict
from datetime import date

from utils.continents import CONTINENTS, continent_of
from utils.grades import (FONT_SCALE, FONT_TO_V, JAPANESE_SCALE, V_SCALE, font_step, format_grade, grade_index,
                          japanese_step, v_step)

# A length of time as one number that goes back to its exact years, months and days (see time_parts)
MONTH = 31
YEAR = 12 * MONTH

# Medal -> what it takes to get bronze, silver and gold.
# Set so that about one contributor in four has some bronze and only a handful have a gold.
MEDALS = {
    'videos': (10, 50, 200),          # videos
    'areas': (5, 15, 40),             # different areas
    'home_area': (10, 25, 75),        # videos in one single area
    'countries': (3, 5, 8),           # different countries
    'continents': (2, 3, 4),          # different continents
    'rock_types': (3, 5, 7),          # different kinds of rock
    'ladder': (5, 9, 13),             # consecutive Font grades, none missing
    'ladder_v': (4, 7, 10),           # the same in V grades, each of them is wider
    'ladder_japan': (3, 5, 8),        # and in Japanese grades, kyu and dan
    'grade': tuple(FONT_SCALE.index(g) for g in ('7A', '8A', '8C')),  # hardest problem with a Font grade
    'grade_v': tuple(V_SCALE.index(g) for g in ('V6', 'V11', 'V15')),  # the same grades in V
    'grade_japan': tuple(JAPANESE_SCALE.index(g) for g in ('1 kyu', '3 dan', '5 dan')),
    'first': (1, 5, 20),              # areas whose first video is theirs
    'alone': (1, 3, 10),              # areas where nobody else has videos
    'streak': (3, 6, 12),             # months in a row with some video
    'views': (1000, 10000, 100000),   # views of their most watched video
    'views_total': (10000, 50000, 250000),  # views of all their videos
    'years': (2 * YEAR, 4 * YEAR, 6 * YEAR),  # time between their first video and the last one
}
LEVELS = ('bronze', 'silver', 'gold')

# The ladders: each one only counts the grades written in its scale, so nothing is converted
LADDERS = {
    'ladder': (FONT_SCALE, font_step),
    'ladder_v': (V_SCALE, v_step),
    'ladder_japan': (JAPANESE_SCALE, japanese_step),
}
# The hardest problem of each scale, counted in the same way
HARDEST = {'grade': LADDERS['ladder'], 'grade_v': LADDERS['ladder_v'], 'grade_japan': LADDERS['ladder_japan']}
HARDEST_SCALES = {medal: scale for medal, (scale, _) in HARDEST.items()}

# Being the only number one of the whole site in any of these is a record
RECORDS = ('videos', 'areas', 'home_area', 'countries', 'continents', 'first', 'alone', 'streak', 'views',
           'views_total')

# To lead an area: at least this many videos there, and other contributors to beat
LEADER_MIN_VIDEOS = 5
LEADER_MIN_CONTRIBUTORS = 3

# Videos whose climber is not known: they are not a person, so they have no medals or positions
NOT_A_PERSON = ('unknown', 'unknown-sabotage-productions', 'anonim')

TOP_AREAS = 8
NEXT_GOALS = 3

RANKING_ROWS = 100     # positions in the page of each medal
RANKING_CASES = 3      # examples next to each of them (areas, countries...)
NEIGHBOURS_ABOVE = 3   # in the panel of a medal, contributors just above
NEIGHBOURS_BELOW = 1   # and just below
NEIGHBOURS_TIED = 3    # and with the same position
TOP_VIDEOS = 10        # in the panel of the medals about views and grades


def contributor_display_name(name):
    """The name as shown: some contributors gave a link to their Instagram profile, shown as @user."""
    return re.sub(r'(?:https?://)?(?:www\.)?instagram\.com/([\w.]+)/?(?:\?\S*)?', r'@\1', name)


def medal_slug(medal):
    """Name of a medal in the url of its page: home_area -> home-area."""
    return medal.replace('_', '-')


def month_number(video):
    return int(video['date'][:4]) * 12 + int(video['date'][5:7]) - 1


def time_between(first, last):
    """Time between two dates ('2018-05-31...') as one number: years * YEAR + months * MONTH + days."""
    first, last = date.fromisoformat(first[:10]), date.fromisoformat(last[:10])
    months = (last.year - first.year) * 12 + last.month - first.month - (last.day < first.day)
    # the day of the last whole month: from the 31st, the last day of the shorter months
    year, month = divmod(first.year * 12 + first.month - 1 + months, 12)
    whole = date(year, month + 1, min(first.day, monthrange(year, month + 1)[1]))
    return months // 12 * YEAR + months % 12 * MONTH + (last - whole).days


def time_parts(value):
    """(years, months, days) of a time_between()."""
    return value // YEAR, value % YEAR // MONTH, value % MONTH


def longest_run(numbers):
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


def _video_case(video, **note):
    return {'name': video['name'], 'url': '/problems/' + video['secure_slug'], **note}


def _views(video):
    return int(video['viewCount'])


def _ladder(medal, videos):
    """The longest run of consecutive grades of a scale: its length, range and a problem of each grade."""
    scale, step = LADDERS[medal]
    example = {}  # the most watched
    for video in videos:
        index = step(video['grade_with_info'])
        if index is not None and (index not in example or _views(video) > _views(example[index])):
            example[index] = video
    length, first, last = longest_run(example)
    return {
        'length': length,
        'range': (scale[first], scale[last]) if length else None,
        'problems': [(scale[index], example[index]) for index in range(first, last + 1)] if length else [],
    }


def _hardest(medal, videos):
    """The videos with a grade of a scale as [(position on it, video)], hardest first."""
    step = HARDEST[medal][1]
    graded = [(index, video) for video in videos if (index := step(video['grade_with_info'])) is not None]
    # two problems of the same step can differ in the Font grade next to it: 五段 (8B+) and 五段+ (8C)
    return sorted(graded, key=lambda item: (-item[0], -grade_index(item[1]['grade_with_info']), -_views(item[1])))


def _numbers(videos, areas, continents):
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
    by_date = sorted(videos, key=lambda v: v['date'])
    home, home_count = zones.most_common(1)[0]
    ladders = {medal: _ladder(medal, videos) for medal in LADDERS}
    hardest_in = {medal: _hardest(medal, videos) for medal in HARDEST}
    streak, streak_from, streak_to = longest_run(month_number(v) for v in videos)
    in_continents = defaultdict(list)
    for country, _ in countries.most_common():
        if continents.get(country):
            in_continents[continents[country]].append(country)

    return {
        'values': {
            'videos': len(videos),
            'areas': len(zones),
            'home_area': home_count,
            'countries': len(countries),
            'continents': len(in_continents),
            'rock_types': len(rocks),
            **{medal: ladder['length'] for medal, ladder in ladders.items()},
            **{medal: found[0][0] if found else -1 for medal, found in hardest_in.items()},
            'streak': streak,
            'views': _views(most_viewed),
            'views_total': sum(_views(v) for v in videos),
            'years': time_between(by_date[0]['date'], by_date[-1]['date']),
        },
        'zones': zones,
        'zone_names': zone_names,
        'countries': countries,
        'continents': in_continents,
        'rocks': rocks,
        'grades': Counter(index for index, _ in graded),
        'hardest': _link(hardest[1]) if hardest else None,
        'most_viewed': _link(most_viewed),
        'home': zone_names[home],
        'home_code': home,
        'ladders': ladders,
        'hardest_in': hardest_in,
        'streak_months': range(streak_from, streak_to + 1),
        'months': Counter(month_number(v) for v in videos),
        'first_and_last': (by_date[0], by_date[-1]),
    }


def _level(medal, value):
    """0 without the medal, 1 bronze, 2 silver, 3 gold."""
    return sum(value >= needed for needed in MEDALS[medal])


def _cases(medal, own, videos, zones, areas, country_names, rock_names):
    """What is behind the value of a medal: its areas, countries, problems...

    Each one has a `name` (a text, or [english, spanish]), the `url` of its page if it has one (without
    the language prefix) and one of these notes: videos, views, grade, date or places (list of names).
    `zones`: {'first': {area code: its first video}, 'alone': [area codes]} of this contributor.
    """
    def area(code, **note):
        return {'name': own['zone_names'][code], 'url': '/' + code if code in areas else None, **note}

    by_views = sorted(videos, key=_views, reverse=True)
    if medal == 'areas':
        return [area(code, videos=count) for code, count in own['zones'].most_common()]
    if medal == 'home_area':
        return [area(own['home_code'], videos=own['values']['home_area'])]
    if medal == 'countries':
        return [{'name': country_names[code], 'url': '/countries/' + code, 'videos': count}
                for code, count in own['countries'].most_common()]
    if medal == 'continents':
        return [{'name': CONTINENTS[continent], 'url': None, 'places': [country_names[code] for code in codes]}
                for continent, codes in own['continents'].items()]
    if medal == 'rock_types':
        return [{'name': rock_names.get(code, code), 'url': None, 'videos': count, 'translate': True}
                for code, count in own['rocks'].most_common()]
    if medal in LADDERS:
        return [_video_case(video, grade=grade) for grade, video in own['ladders'][medal]['problems']]
    if medal in HARDEST:
        return [_video_case(video, grade=format_grade(video['grade_with_info']))
                for _, video in own['hardest_in'][medal][:TOP_VIDEOS]]
    if medal == 'first':
        return [area(code, date=video['date'][:10])
                for code, video in sorted(zones['first'].items(), key=lambda item: item[1]['date'], reverse=True)]
    if medal == 'alone':
        return [area(code, videos=own['zones'][code])
                for code in sorted(zones['alone'], key=lambda code: (-own['zones'][code], own['zone_names'][code]))]
    if medal == 'streak':
        return [{'name': f'{month % 12 + 1:02}/{month // 12}', 'url': None, 'videos': own['months'][month]}
                for month in own['streak_months']]
    if medal == 'views':
        return [_video_case(by_views[0], views=_views(by_views[0]))]
    if medal == 'views_total':
        return [_video_case(video, views=_views(video)) for video in by_views[:TOP_VIDEOS]]
    if medal == 'years':
        return [_video_case(video, date=video['date'][:10]) for video in own['first_and_last']]
    return []  # videos: all of them are already in the contributor's page


def calendar_rows(months):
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
    """(climbers, rankings).

    climbers: {contributor code: the 'climber' that templates/elements/climber-stats.html shows}.
    rankings: {medal: the 'ranking' that templates/elements/medal-ranking.html shows}.
    """
    continents = {code: continent_of(country) for code, country in countries.items()}
    numbers = {
        code: _numbers(list(data['videos'].values()), areas, continents)
        for code, data in contributors.items() if data.get('videos')
    }

    # What needs everybody's videos: who was first, who is alone and who leads in each area
    first_in = {}
    first_videos = defaultdict(dict)
    people_in = defaultdict(dict)
    for code, own in numbers.items():
        for zone, count in own['zones'].items():
            people_in[zone][code] = count
        for video in contributors[code]['videos'].values():
            key = (video['date'], code)
            if video['zone_code'] not in first_in or key < first_in[video['zone_code']][0]:
                first_in[video['zone_code']] = (key, video)
    for zone, ((_, code), video) in first_in.items():
        first_videos[code][zone] = video
    alone = defaultdict(list)
    for zone, people in people_in.items():
        if len(people) == 1:
            alone[next(iter(people))].append(zone)
    leads = defaultdict(list)
    for zone, people in people_in.items():
        if len(people) < LEADER_MIN_CONTRIBUTORS:
            continue
        (leader, count), (_, second) = Counter(people).most_common(2)
        if count >= LEADER_MIN_VIDEOS and count > second:
            leads[leader].append({
                'code': zone if zone in areas else None, 'name': numbers[leader]['zone_names'][zone], 'videos': count})
    for code, own in numbers.items():
        own['values']['first'] = len(first_videos[code])
        own['values']['alone'] = len(alone[code])

    # How many contributors have each medal at each level, and the position of everybody in each medal:
    # the same value shares the position, and among them goes first who has more videos
    names = {code: contributor_display_name(contributors[code]['name']) for code in numbers}
    people = {code: own for code, own in numbers.items() if code not in NOT_A_PERSON}
    holders = {medal: Counter() for medal in MEDALS}
    order, position, tied = {}, {}, {}
    for medal in MEDALS:
        values = {code: own['values'][medal] for code, own in people.items()}
        for value in values.values():
            for level in range(1, _level(medal, value) + 1):
                holders[medal][level] += 1
        order[medal] = sorted(values, key=lambda code: (-values[code], -numbers[code]['values']['videos'], names[code]))
        tied[medal] = Counter(values.values())
        position[medal] = {}
        for index, code in enumerate(order[medal]):
            previous = order[medal][index - 1] if index else None
            position[medal][code] = (position[medal][previous] if previous and values[previous] == values[code]
                                     else index + 1)

    def is_record(medal, code):
        return medal in RECORDS and position[medal][code] == 1 and tied[medal][numbers[code]['values'][medal]] == 1

    def neighbours(medal, code):
        """[just above, same position listed before, same position listed after, just below], in order."""
        ranked = order[medal]
        own_position = position[medal][code]
        above = ranked[max(0, own_position - 1 - NEIGHBOURS_ABOVE):own_position - 1]
        below_from = own_position - 1 + tied[medal][numbers[code]['values'][medal]]
        # the closest ones of those who share the position
        same = ranked[own_position - 1:below_from]
        own_index = same.index(code)
        same_from = max(0, min(own_index - 1, len(same) - 1 - NEIGHBOURS_TIED))
        same_before = same[same_from:own_index]
        same_after = same[own_index + 1:same_from + NEIGHBOURS_TIED + 1]
        # without anybody above there is room for more people below
        below = ranked[below_from:below_from + NEIGHBOURS_BELOW + NEIGHBOURS_ABOVE - len(above)]
        return [[{'code': other, 'name': names[other], 'value': numbers[other]['values'][medal],
                  'position': position[medal][other]} for other in group if numbers[other]['values'][medal] > 0]
                for group in (above, same_before, same_after, below)]

    country_names = {code: country['name'] for code, country in countries.items()}

    def cases(medal, code):
        return _cases(medal, numbers[code], list(contributors[code]['videos'].values()),
                      {'first': first_videos[code], 'alone': alone[code]}, areas, country_names, rock_types)

    climbers = {}
    for code, own in numbers.items():
        values = own['values']
        medals, goals = [], []
        for medal, needed in MEDALS.items() if code in people else ():
            value = values[medal]
            level = _level(medal, value)
            if level:
                above, tied_before, tied_after, below = neighbours(medal, code)
                medals.append({
                    'id': medal, 'level': level, 'value': value,
                    'holders': holders[medal][level],
                    'record': is_record(medal, code),
                    'position': position[medal][code], 'tied': tied[medal][value] - 1,
                    'above': above, 'tied_before': tied_before, 'tied_after': tied_after, 'below': below,
                    'cases': cases(medal, code),
                })
            if level < 3 and medal not in HARDEST and value:
                goals.append({
                    'id': medal, 'level': level + 1, 'value': value, 'needed': needed[level],
                    'share': round(100 * value / needed[level]),
                })
        medals.sort(key=lambda medal: (not medal['record'], -medal['level'], medal['holders']))
        goals.sort(key=lambda goal: -goal['share'])
        leads[code].sort(key=lambda area: (-area['videos'], area['name']))

        first_month = min(own['months'])
        climbers[code] = {
            'name': names[code],
            # for the list of contributors: how many of gold, silver and bronze, and which ones they lead
            'medal_counts': [sum(medal['level'] == level for medal in medals) for level in (3, 2, 1)],
            'leading': [medal['id'] for medal in medals if medal['position'] == 1],
            'contributors': len(people),
            'videos': values['videos'],
            'areas': values['areas'],
            'countries': values['countries'],
            'views': values['views_total'],
            'since': [first_month // 12, first_month % 12 + 1],
            'hardest': own['hardest'],
            'most_viewed': own['most_viewed'],
            'home': own['home'],
            'ladder_ranges': {medal: ladder['range'] for medal, ladder in own['ladders'].items()},
            'medals': medals,
            'goals': [goal for goal in goals if goal['share'] >= 40][:NEXT_GOALS],
            'leads': leads[code],
            'calendar': calendar_rows(own['months']),
            'grades': _grade_bars(own['grades']),
            'top_areas': [
                dict(bar, code=bar['code'] if bar['code'] in areas else None)
                for bar in _bars(own['zones'], own['zone_names'], TOP_AREAS)
            ],
            'top_countries': _bars(own['countries'], country_names),
            'rocks': _bars(own['rocks'], rock_types),
            'located_videos': sum(own['countries'].values()),
        }

    rankings = {}
    for medal in MEDALS:
        with_medal = [code for code in order[medal] if _level(medal, numbers[code]['values'][medal])]
        rows = []
        for code in with_medal[:RANKING_ROWS]:
            own = numbers[code]
            behind = cases(medal, code)
            rows.append({
                'code': code, 'name': names[code], 'value': own['values'][medal],
                'position': position[medal][code], 'level': _level(medal, own['values'][medal]),
                'record': is_record(medal, code),
                'cases': behind[:RANKING_CASES], 'more': len(behind[RANKING_CASES:]),
                'range': [behind[0]['name'], behind[-1]['name']] if medal == 'streak' else
                         ['/'.join(reversed(case['date'].split('-'))) for case in behind] if medal == 'years' else
                         own['ladders'][medal]['range'] if medal in LADDERS else None,
            })
        rankings[medal] = {
            'id': medal, 'rows': rows, 'holders': [holders[medal][level] for level in (1, 2, 3)],
            'contributors': len(people),
        }
    return climbers, rankings
