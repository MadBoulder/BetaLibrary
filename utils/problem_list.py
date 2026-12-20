"""Data for the problem lists of the zone and sector pages.

The pages render the first page of the list in the HTML (for search engines and
for people without JavaScript). The full list is written once per zone to
``static/data/zone-problems/<zone_code>.json`` and drawn in the browser by
``static/js/zone-problems.js``, which filters it by grade and sector and sorts it
by views, name or grade.
"""
import hashlib
import json
import os
import re

from slugify import slugify

from utils.grades import format_grade

JSON_DIR = os.path.join('static', 'data', 'zone-problems')
JSON_URL = '/static/data/zone-problems/'
PAGE_SIZE = 30
TOP_SIZE = 10
UNKNOWN = 'Unknown'

# Grade bands for the grade filter. A band is (key, label, lowest grade key).
# Font grades use the number (6A-6C+ is the "6" band). V grades use V bands.
_FONT_BANDS = [
    ('f-5', '≤ 5+', 0),
    ('f-6', '6A – 6C+', 60),
    ('f-7', '7A – 7C+', 70),
    ('f-8', '8A – 8C+', 80),
    ('f-9', '9A +', 90),
]
_V_BANDS = [
    ('v-0', 'V0 – V2', 0),
    ('v-3', 'V3 – V5', 3),
    ('v-6', 'V6 – V8', 6),
    ('v-9', 'V9 – V11', 9),
    ('v-12', 'V12 +', 12),
]
BAND_ORDER = [b[0] for b in _FONT_BANDS] + [b[0] for b in _V_BANDS] + ['none']
BAND_LABELS = dict([(b[0], b[1]) for b in _FONT_BANDS + _V_BANDS])

_FONT = re.compile(r'^\s*([1-9])([abcABC])?(\+)?(-)?')
_V = re.compile(r'^\s*[vV](\d{1,2})')
_PAREN_FONT = re.compile(r'\(([1-9][abcABC]?\+?)\)')
# Font equivalent of each V grade, to sort a list that mixes both scales.
_V_TO_FONT = [44, 50, 54, 60, 63, 66, 70, 71, 73, 76, 77, 80, 81, 83, 84, 86, 87, 90]


def _font_key(match):
    number = int(match.group(1))
    letter = (match.group(2) or '').lower()
    key = number * 10 + {'': 0, 'a': 0, 'b': 3, 'c': 6}[letter]
    if match.group(3):
        key += 1 if letter else 2
    if match.group(4):
        key -= 1
    return key


def grade_info(problem):
    """Return (sort key, band key) of a problem. Unknown grades get (-1, 'none')."""
    grade = str(problem.get('grade') or '').strip()
    match = _V.match(grade)
    if match:
        v = int(match.group(1))
        key = _V_TO_FONT[min(v, len(_V_TO_FONT) - 1)] + (0.5 if re.match(r'^\s*[vV]\d+\s*[/+_-]', grade) else 0)
        band = [b for b in _V_BANDS if v >= b[2]][-1][0]
        return key, band
    match = _FONT.match(grade)
    if not match:
        # Dan/kyu grades come with their Font equivalent: "初段 (7a+)"
        paren = _PAREN_FONT.search(str(problem.get('grade_with_info') or ''))
        match = _FONT.match(paren.group(1)) if paren else None
    if match:
        key = _font_key(match)
        if '/' in grade:
            key += 0.5
        band = [b for b in _FONT_BANDS if key >= b[2]][-1][0]
        return key, band
    return -1, 'none'


def views(problem):
    try:
        return int(problem.get('viewCount') or 0)
    except (TypeError, ValueError):
        return 0


def build_rows(problems):
    """Problems as display rows, most viewed first."""
    rows = []
    for p in problems:
        key, band = grade_info(p)
        grade = str(p.get('grade_with_info') or p.get('grade') or '').strip()
        name = p.get('name', '')
        sector = p.get('sector', '')
        rows.append({
            # problems without a name are shown with their video title, as on the problem page
            'name': (p.get('title') or name) if name == UNKNOWN else name,
            'slug': p.get('secure_slug', ''),
            'id': p.get('id', ''),
            # '' for ungraded problems: the page shows a translated "No grade"
            'grade': '' if grade.lower() in ('', 'unknown') else format_grade(grade),
            'grade_key': key,
            'band': band,
            # '' when the sector is unknown: the list then shows no sector
            'sector': '' if sector == UNKNOWN else sector,
            'sector_code': slugify(sector),
            'views': views(p),
        })
    # the slug breaks ties, so the order (and the JSON) is the same whatever the input order
    rows.sort(key=lambda r: (-r['views'], r['name'].lower(), r['slug']))
    return rows


def bands_present(rows):
    present = {r['band'] for r in rows}
    return [b for b in BAND_ORDER if b in present]


def zone_json(zone_code, rows, sectors):
    """The zone's full list as JSON text, and its URL (with a content hash for caching)."""
    sector_codes = [s[1] for s in sectors]
    sector_index = {code: i for i, code in enumerate(sector_codes)}
    bands = bands_present(rows)
    band_index = {b: i for i, b in enumerate(bands)}
    data = {
        'sectors': [['' if s[0] == UNKNOWN else s[0], s[1]] for s in sectors],
        'bands': bands,
        # name, problem slug, grade, grade sort key, band, sector, views, YouTube id
        'p': [[r['name'], r['slug'], r['grade'], r['grade_key'], band_index[r['band']],
               sector_index.get(r['sector_code'], -1), r['views'], r['id']] for r in rows],
    }
    text = json.dumps(data, ensure_ascii=False, separators=(',', ':'))
    return text, JSON_URL + zone_code + '.json?v=' + hashlib.md5(text.encode('utf-8')).hexdigest()[:8]


def write_zone_json(zone_code, rows, sectors):
    """Write the zone's full list (only generate_pages.py does) and return its URL."""
    text, url = zone_json(zone_code, rows, sectors)
    os.makedirs(JSON_DIR, exist_ok=True)
    path = os.path.join(JSON_DIR, zone_code + '.json')
    old = None
    if os.path.exists(path):
        with open(path, encoding='utf-8') as f:
            old = f.read()
    if old != text:
        with open(path, 'w', encoding='utf-8', newline='') as f:
            f.write(text)
    return url


def guide_thumbnail(url):
    """Guide thumbnails stored as 'static/...' must be absolute, or /es/ pages ask for /es/static/..."""
    if url and not url.startswith(('http://', 'https://', '/')):
        return '/' + url
    return url


def parking_links(area):
    """Google Maps directions links for the zone's parkings (only those with valid coordinates)."""
    links = []
    for parking in area.get('parkings', []) or []:
        try:
            lat = float(parking.get('parking_latitude'))
            lng = float(parking.get('parking_longitude'))
        except (TypeError, ValueError):
            continue
        if not (-90 <= lat <= 90 and -180 <= lng <= 180) or (lat == 0 and lng == 0):
            continue
        links.append('https://www.google.com/maps/dir/?api=1&destination={:.6f},{:.6f}'.format(lat, lng))
    return links
