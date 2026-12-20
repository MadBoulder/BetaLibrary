import datetime
import json
import os
import re

import requests

import utils.MadBoulderDatabase as MadBoulderDatabase
from utils.grades import format_grade

# (template path, thousands separator used in that language)
HOME_TEMPLATES = [
    ('templates/home.html', ','),
    ('templates/es/home.html', '.'),
]

# Areas in the "Weekend conditions" block of each home, in display order.
HOME_WEATHER_ZONES = {
    'templates/home.html': ['fontainebleau', 'magic-wood', 'albarracin', 'red-rocks', 'rocklands'],
    'templates/es/home.html': ['albarracin', 'la-pedriza', 'cavallers', 'targasonne', 'fontainebleau'],
}

LATEST_VIDEOS_COUNT = 8

# Same OpenWeather One Call 3.0 API as the weather comparator widget
# (templates/elements/weather-widget.html). The key comes from the environment
# (GitHub secret OPENWEATHER_API_KEY); without it the weekend block is not refreshed.
OPENWEATHER_URL = 'https://api.openweathermap.org/data/3.0/onecall'
OPENWEATHER_KEY = os.environ.get('OPENWEATHER_API_KEY')

UNKNOWN = 'Unknown'


def get_areas_count():
    # Count the areas that actually have a page. The stored 'areas_count'
    # value is only refreshed by setAreaData (full channel sync), so it
    # falls behind every time an area is added with addArea.
    return len(MadBoulderDatabase.getAreasData() or {})


def get_problems_count():
    # 'video_count' is the number of problems with a beta video
    # (one video per problem), summed over every area in problem_data.
    return MadBoulderDatabase.getVideoCount()


# Exact counters: <!-- STAT_KEY -->1234+
STAT_MARKERS = {
    'STAT_AREAS': get_areas_count,
    'STAT_VIDEOS': get_problems_count,
    'STAT_CONTRIBUTORS': MadBoulderDatabase.getContributorsCount,
}

# Rounded-down figures used in the title, H1 and description:
# {% set STAT_KEY_ROUNDED = "16,000" %}
ROUNDED_STATS = {
    'STAT_PROBLEMS_ROUNDED': ('STAT_VIDEOS', 1000),
    'STAT_AREAS_ROUNDED': ('STAT_AREAS', 10),
}


def round_down(value, step):
    return (int(value) // step) * step


def format_number(value, separator):
    return f"{value:,}".replace(',', separator)


# --- Latest videos -------------------------------------------------------

def get_latest_videos(count=LATEST_VIDEOS_COUNT):
    """The problems whose beta video was published last (one video per problem)."""
    problems = []
    for area in (MadBoulderDatabase.getAllVideoData() or {}).values():
        for problem in (area or {}).values():
            if problem.get('id') and problem.get('secure_slug') and problem.get('date'):
                problems.append(problem)
    problems.sort(key=lambda p: (p['date'], p['secure_slug']), reverse=True)

    latest = []
    for p in problems[:count]:
        name = p.get('name') or ''
        grade = str(p.get('grade_with_info') or p.get('grade') or '').strip()
        zone = p.get('zone') or ''
        latest.append({
            # problems without a name are shown with their video title, as on the problem page
            'name': (p.get('title') or name) if name in ('', UNKNOWN) else name,
            'grade': '' if grade.lower() in ('', 'unknown') else format_grade(grade),
            'zone': '' if zone == UNKNOWN else zone,
            'zone_code': p.get('zone_code') or '',
            'slug': p['secure_slug'],
            'id': p['id'],
        })
    return latest


# --- Weekend conditions --------------------------------------------------

def weekend_dates(today):
    """The Saturday and Sunday shown: this weekend from Monday to Saturday, next one on Sunday."""
    saturday = today + datetime.timedelta(days=(5 - today.weekday()) % 7)
    return [saturday, saturday + datetime.timedelta(days=1)]


def sky(weather_id):
    """OpenWeather condition code -> Font Awesome 5 icon name used on the home."""
    if 200 <= weather_id < 300:
        return 'bolt'
    if 300 <= weather_id < 500 or weather_id in (500, 501, 520):
        return 'cloud-rain'
    if 500 <= weather_id < 600:
        return 'cloud-showers-heavy'
    if 600 <= weather_id < 700:
        return 'snowflake'
    if 700 <= weather_id < 800:
        return 'smog'
    if weather_id == 800:
        return 'sun'
    if weather_id in (801, 802):
        return 'cloud-sun'
    return 'cloud'


def condition_score(pop, precip_mm, wind_kmh, tmax):
    """Penalty points for a bouldering day: lower is better.

    Same formula as scoreDay() in static/js/weather-comparator.js: rain chance and
    amount weigh most, then wind above 20 km/h and a day too cold or too hot for
    the skin and the rock (best with a maximum between 8 and 22 degrees).
    """
    score = pop * 0.6 + min(precip_mm, 15) * 2 + max(0, wind_kmh - 20) * 0.8
    if tmax < 8:
        score += (8 - tmax) * 4
    elif tmax > 22:
        score += (tmax - 22) * 3
    return round(score, 1)


def condition_rating(score):
    if score < 15:
        return 'good'
    if score < 35:
        return 'fair'
    return 'poor'


def fetch_daily_forecast(latitude, longitude):
    response = requests.get(OPENWEATHER_URL, params={
        'lat': latitude, 'lon': longitude, 'units': 'metric',
        'exclude': 'current,minutely,hourly,alerts', 'appid': OPENWEATHER_KEY,
    }, timeout=20)
    response.raise_for_status()
    return response.json()


def zone_weekend(forecast, dates):
    """The forecast of the given dates (local to the area), or None if one is missing."""
    offset = forecast.get('timezone_offset', 0)
    by_date = {}
    for day in forecast.get('daily', []):
        local = datetime.datetime.fromtimestamp(day['dt'] + offset, datetime.timezone.utc).date()
        by_date[local] = day

    days = []
    for date in dates:
        day = by_date.get(date)
        if not day:
            return None
        pop = round(day.get('pop', 0) * 100)
        precip = round(day.get('rain', 0) + day.get('snow', 0), 1)
        wind = round(day.get('wind_speed', 0) * 3.6)
        tmax = round(day['temp']['max'])
        score = condition_score(pop, precip, wind, tmax)
        days.append({
            'date': date.isoformat(),
            'day': date.day,
            'dow': date.weekday(),
            'tmax': tmax,
            'tmin': round(day['temp']['min']),
            'rain_chance': pop,
            'precip': precip,
            'wind': wind,
            'sky': sky(day['weather'][0]['id']) if day.get('weather') else 'cloud',
            'score': score,
            'rating': condition_rating(score),
        })
    return days


def get_weekend_conditions(zone_codes, today, cache):
    """Weekend forecast of each area; areas whose forecast fails are left out."""
    dates = weekend_dates(today)
    areas = MadBoulderDatabase.getAreasData() or {}
    zones = []
    for code in zone_codes:
        area = areas.get(code)
        if not area:
            print(f"  Weekend conditions: unknown area {code}")
            continue
        try:
            if code not in cache:
                cache[code] = fetch_daily_forecast(area['latitude'], area['longitude'])
            days = zone_weekend(cache[code], dates)
        except Exception as e:  # network or API error: skip this area, keep the rest
            print(f"  Weekend conditions: forecast failed for {code}: {e}")
            continue
        if days:
            zones.append({'code': code, 'name': area.get('name', code), 'days': days})

    best = None
    for zone in zones:
        for day in zone['days']:
            if best is None or day['score'] < best['score']:
                best = {'code': zone['code'], 'name': zone['name'], 'date': day['date'],
                        'dow': day['dow'], 'day': day['day'], 'score': day['score'], 'rating': day['rating']}
    return {
        'updated': today.isoformat(),
        'start': dates[0].isoformat(),
        'end': dates[-1].isoformat(),
        'zones': zones,
        'best': best or {},
    }


# --- Writing the data into the templates ---------------------------------

_JINJA_DELIMITERS = re.compile(r'[{}%#]')


def to_jinja(value):
    """A Jinja literal for lists, dicts, strings, numbers and booleans.

    Strings are JSON-escaped and every brace, % and # in them is written as a \\u escape
    (Jinja decodes those), so problem names can never open or close a Jinja tag.
    Braces of dicts are always followed or preceded by a space for the same reason.
    """
    if isinstance(value, bool):
        return 'true' if value else 'false'
    if value is None:
        return 'none'
    if isinstance(value, (int, float)):
        return json.dumps(value)
    if isinstance(value, str):
        text = json.dumps(value, ensure_ascii=True)
        return _JINJA_DELIMITERS.sub(lambda m: '\\u%04x' % ord(m.group(0)), text)
    if isinstance(value, (list, tuple)):
        return '[ ' + ', '.join(to_jinja(v) for v in value) + ' ]'
    if isinstance(value, dict):
        return '{ ' + ', '.join(f'{to_jinja(str(k))}: {to_jinja(v)}' for k, v in value.items()) + ' }'
    raise TypeError(f'Cannot write {type(value)} as a Jinja literal')


def set_template_variable(content, name, value):
    """Replace the line {% set NAME = ... %} (it must exist in the template)."""
    pattern = re.compile(r'^([ \t]*)\{% set ' + name + r' = .*? %\}[ \t]*(\r?)$', re.M)
    literal = to_jinja(value)
    content, count = pattern.subn(lambda m: f'{m.group(1)}{{% set {name} = {literal} %}}{m.group(2)}', content)
    if count != 1:
        print(f"  WARNING: {count} lines with '{{% set {name} = ... %}}'")
    return content


def main():
    stats = {}
    for key, fn in STAT_MARKERS.items():
        stats[key] = fn()
        print(f"  {key}: {stats[key]}")

    # The new home blocks must never stop the daily update: on any error the
    # templates keep the values written the day before.
    try:
        latest_videos = get_latest_videos()
        print(f"  Latest videos: {[v['slug'] for v in latest_videos]}")
    except Exception as e:
        latest_videos = []
        print(f"  WARNING: latest videos not updated: {e!r}")
    today = datetime.datetime.now(datetime.timezone.utc).date()
    forecast_cache = {}
    if not OPENWEATHER_KEY:
        print("  WARNING: OPENWEATHER_API_KEY is not set: weekend conditions not updated")

    for template_path, separator in HOME_TEMPLATES:
        with open(template_path, 'r', encoding='utf-8', newline='') as f:
            content = f.read()

        for key, value in stats.items():
            # Replace: <!-- STAT_KEY -->OLD_VALUE+ with <!-- STAT_KEY -->NEW_VALUE+
            pattern = rf'(<!-- {key} -->)\S+?\+'
            replacement = rf'\g<1>{value}+'
            content = re.sub(pattern, replacement, content)

        for key, (source, step) in ROUNDED_STATS.items():
            rounded = format_number(round_down(stats[source], step), separator)
            pattern = rf'(\{{% set {key} = ")[^"]*(" %\}})'
            content = re.sub(pattern, rf'\g<1>{rounded}\g<2>', content)

        if latest_videos:
            try:
                content = set_template_variable(content, 'HOME_LATEST_VIDEOS', latest_videos)
            except Exception as e:
                print(f"  WARNING: latest videos not written to {template_path}: {e!r}")

        if OPENWEATHER_KEY:
            try:
                weekend = get_weekend_conditions(HOME_WEATHER_ZONES.get(template_path, []), today, forecast_cache)
                print(f"  Weekend conditions {weekend['start']}: {[z['code'] for z in weekend['zones']]}")
                # With no forecast at all, keep the previous one: the page hides it once its weekend is over.
                if weekend['zones']:
                    content = set_template_variable(content, 'HOME_WEEKEND', weekend)
            except Exception as e:
                print(f"  WARNING: weekend conditions not updated in {template_path}: {e!r}")

        with open(template_path, 'w', encoding='utf-8', newline='') as f:
            f.write(content)

        print(f"  Updated {template_path}")


if __name__ == '__main__':
    main()
