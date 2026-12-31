"""What the Sectors tab of an area shows of each sector: a photo, how many problems and which grades."""
import re
from collections import Counter, defaultdict

from utils.grades import grade_index
from utils.zone_stats import difficulty

CHART_HEIGHT = 20


def _short(grade):
    """'8B (sit)' -> '8B'. A note that is a grade stays: '初段 (7a+)', '1級 (7A)'."""
    return re.sub(r'\s*\((?!\d|V\d)[^)]*\)', '', grade, flags=re.IGNORECASE)


def _chart(rows, first, last):
    """Path of an SVG with one column per difficulty of the area, so its sectors can be compared."""
    counts = Counter(difficulty(index) for row in rows if (index := grade_index(row['grade'])) is not None)
    if not counts or first == last:
        return ''
    most = max(counts.values())
    path = ''
    for step in range(first, last + 1):
        if counts[step]:
            height = max(2, round(CHART_HEIGHT * counts[step] / most))
            path += f'M{(step - first) * 5} {CHART_HEIGHT}v-{height}h4v{height}z'
    return path


def build(rows, sectors):
    """{'cards': [...], 'named': how many sectors have a name, 'chart_width'}, who has more problems first and
    the problems without a sector at the end.

    `rows`: the problems of the area, from utils.problem_list.build_rows(), most viewed first.
    `sectors`: [[name, code, problems], ...] from utils.zone_helpers.getSectors().
    """
    of_sector = defaultdict(list)
    for row in rows:
        of_sector[row['sector_code']].append(row)
    steps = [difficulty(index) for row in rows if (index := grade_index(row['grade'])) is not None]
    first, last = (min(steps), max(steps)) if steps else (0, 0)

    cards = []
    for name, code, count in sectors:
        inside = of_sector[code]
        # the same order as the "hardest first" of the problem list
        graded = sorted((row for row in inside if row['grade_key'] >= 0), key=lambda row: row['grade_key'])
        cards.append({
            'name': '' if name == 'Unknown' else name,
            'code': code,
            'problems': count,
            'views': sum(row['views'] for row in inside),
            'photo': next((row['id'] for row in inside if row['id']), ''),
            'easiest': _short(graded[0]['grade']) if graded else '',
            'hardest': _short(graded[-1]['grade']) if graded else '',
            'hardest_key': graded[-1]['grade_key'] if graded else -1,
            # 'f-6:12 f-7:3', for the filter of grades
            'bands': ' '.join(f'{band}:{n}' for band, n in Counter(row['band'] for row in inside).items()),
            'chart': _chart(inside, first, last),
        })
    cards.sort(key=lambda card: (not card['name'], -card['problems'], card['name'].lower()))
    return {'cards': cards, 'named': sum(bool(card['name']) for card in cards),
            'chart_width': (last - first + 1) * 5 - 1, 'chart_height': CHART_HEIGHT}
