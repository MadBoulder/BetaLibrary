"""
Site search: /area-problem-finder (results page) and /search-api (live results of the menu).

Areas, sectors and problems are searched by name in an index kept in memory. The index is built
once per process from the area, country and problem data. Every day (at REFRESH_HOUR:REFRESH_MINUTE)
the area and country data are read again and, if the problem data was updated after the index was
built, a new index is built too. Building one takes about 50 MB for a few seconds, and the daily
update ends in a deploy (a new process), so most days there is nothing to build. While a new index
is being built, searches keep using the previous one. The first one is built in the background when
the process starts (a few seconds: the problem data is ~9 MB): a search made meanwhile waits for it
FIRST_BUILD_WAIT seconds at most, so searches cannot hold all the threads of the site.

It is kept in a module variable and not in flask_caching: the 'simple' cache pickles what it
stores, so every search would unpickle 16,000 problems.

Matching: the query and the names are folded (lowercase, no accents, punctuation as spaces) and
every word of the query must be in the name, or in its context (the area of a sector; the area and
sector of a problem) as long as one word is in the name: "pedriza charlotte" finds the problem
Charlotte of La Pedriza, "albarracin techos" the sector Techos of Albarracín.
"""
import difflib
import re
import threading
import unicodedata
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeoutError
from datetime import datetime, timedelta

from slugify import slugify

import utils.database
import utils.MadBoulderDatabase
from utils.grades import FONT_SCALE, format_grade, grade_filter_label, grade_index

REFRESH_HOUR, REFRESH_MINUTE = 11, 10
TYPES = ('areas', 'sectors', 'problems')
MAX_QUERY_LENGTH = 100
# words of a query that are used (bounds the work of one search)
MAX_QUERY_WORDS = 8
# results of each type shown in the "all results" view, and per page in the view of one type
PREVIEW_SIZE = {'areas': 10, 'sectors': 10, 'problems': 20}
PAGE_SIZE = 50
# /search-api (live results of the menu): items returned per type (the menu shows 4)
API_LIMIT = 4
UNKNOWN_SECTORS = {'', 'unknown'}

_NON_WORD = re.compile(r'[\W_]+', re.UNICODE)


def fold(text):
    """'Clot d'en Goda' -> 'clot d en goda': lowercase, without accents, punctuation as spaces."""
    if not text:
        return ''
    text = unicodedata.normalize('NFKD', str(text))
    text = ''.join(c for c in text if not unicodedata.combining(c))
    return _NON_WORD.sub(' ', text.lower()).strip()


def _views(problem):
    try:
        return int(problem.get('viewCount') or 0)
    except (TypeError, ValueError):
        return 0


class SearchIndex:
    def __init__(self, areas_data, countries_data, video_data):
        areas_data = areas_data or {}
        countries_data = countries_data or {}
        video_data = video_data or {}

        # country code -> [English name, Spanish name], only countries with areas
        self.countries = {}
        for code, country in countries_data.items():
            names = (country or {}).get('name') or [code.replace('-', ' ').title()]
            if isinstance(names, str):
                names = [names]
            self.countries[code] = list(names)
        used_countries = {(a or {}).get('country') for a in areas_data.values()}
        self.country_codes = sorted(c for c in used_countries if c in self.countries)

        self.areas = []
        for code, area in areas_data.items():
            area = area or {}
            name = area.get('name') or code
            self.areas.append({
                'code': code, 'name': name, 'fold': fold(name), 'context': '',
                'country': area.get('country', ''), 'url': '/' + code,
            })
        self.areas.sort(key=lambda a: a['fold'])

        self.sectors = []
        self.problems = []
        climbers = {}  # slug -> {name: number of videos}
        for zone_code, problems in video_data.items():
            area = areas_data.get(zone_code)
            country = (area or {}).get('country', '')
            sectors = {}
            for problem in (problems or {}).values():
                if not isinstance(problem, dict) or not problem.get('secure_slug'):
                    continue
                zone_name = (area or {}).get('name') or problem.get('zone') or zone_code
                sector = (problem.get('sector') or '').strip()
                sector_code = slugify(sector)
                has_sector = sector_code not in UNKNOWN_SECTORS
                views = _views(problem)
                name = problem.get('name') or ''
                if problem.get('climber'):
                    written = climbers.setdefault(slugify(problem['climber']), {})
                    written[problem['climber']] = written.get(problem['climber'], 0) + 1
                self.problems.append({
                    'name': name, 'fold': fold(name),
                    'context': fold(zone_name + ' ' + (sector if has_sector else '')),
                    'grade': format_grade(problem.get('grade')),
                    'grade_index': grade_index(problem.get('grade')),
                    'zone': zone_name, 'sector': sector if has_sector else '',
                    'country': country, 'views': views,
                    'secure_slug': problem['secure_slug'],
                    'url': '/problems/' + problem['secure_slug'],
                })
                # sector pages are generated for the zones of the area data only
                if area and has_sector:
                    entry = sectors.get(sector_code)
                    if entry is None:
                        entry = sectors[sector_code] = {
                            'code': sector_code, 'name': sector, 'fold': fold(sector),
                            'context': fold(zone_name), 'zone': zone_name, 'zone_code': zone_code,
                            'country': country, 'count': 0, 'views': 0,
                            'url': '/sectors/%s/%s' % (zone_code, sector_code),
                        }
                    entry['count'] += 1
                    entry['views'] += views
            self.sectors.extend(sectors.values())

        # default order (no query): problems and sectors by views, areas by name
        self.problems.sort(key=lambda p: -p['views'])
        self.sectors.sort(key=lambda s: -s['views'])

        # one name per contributor (the page of a contributor is its slug): the most used spelling
        self.climber_names = sorted(max(written, key=written.get) for written in climbers.values())

        # names for the "did you mean" suggestions of a search without results
        self._suggestion_pool = {}
        for kind in TYPES:
            for item in getattr(self, kind):
                if item['fold'] and item['fold'] not in self._suggestion_pool:
                    self._suggestion_pool[item['fold']] = (kind, item)

    # ---- matching ----
    @staticmethod
    def _rank(item, query_fold, words):
        """0-3 when the item matches (lower is better), None otherwise."""
        name = item['fold']
        in_name = [w in name for w in words]
        if not any(in_name):
            return None
        if not all(in_name):
            context = item['context']
            if not all(found or w in context for w, found in zip(words, in_name)):
                return None
            return 3
        if name == query_fold:
            return 0
        if name.startswith(query_fold):
            return 1
        return 2

    def _match(self, kind, query_fold, words, country=None, grade_range=None):
        results = []
        for position, item in enumerate(getattr(self, kind)):
            if country and item['country'] != country:
                continue
            if grade_range is not None:
                index = item['grade_index']
                if index is None or not grade_range[0] <= index <= grade_range[1]:
                    continue
            if words:
                rank = self._rank(item, query_fold, words)
                if rank is None:
                    continue
            else:
                rank = 0
            # position keeps the default order (views or name) inside a rank
            results.append((rank, position, item))
        results.sort(key=lambda r: (r[0], r[1]))
        return [item for _, _, item in results]

    def search(self, query='', country=None, grade_range=None):
        """{'areas': [...], 'sectors': [...], 'problems': [...]} of the matching items."""
        words = fold(query)[:MAX_QUERY_LENGTH].split()[:MAX_QUERY_WORDS]
        query_fold = ' '.join(words)
        results = {}
        # without words, areas and sectors are only listed for a country (the grade filter is
        # about problems)
        list_places = bool(words) or bool(country)
        for kind in ('areas', 'sectors'):
            results[kind] = self._match(kind, query_fold, words, country) if list_places else []
        results['problems'] = self._match('problems', query_fold, words, country, grade_range) \
            if (words or country or grade_range is not None) else []
        return results

    def suggestions(self, query, limit=5):
        """Closest names to a query that found nothing: [(kind, item)]."""
        query_fold = ' '.join(fold(query)[:MAX_QUERY_LENGTH].split()[:MAX_QUERY_WORDS])
        if len(query_fold) < 3:
            return []
        names = difflib.get_close_matches(query_fold, list(self._suggestion_pool), n=limit, cutoff=0.75)
        return [self._suggestion_pool[name] for name in names]


# ---- the index of this process ----
# (index, time it expires, date of its problem data), replaced as one value so a request never sees
# one without the others
_state = None
_lock = threading.Lock()
_refreshing = False
# after a failed first build, no new attempt (a 9 MB download) before this time
_retry_after = None
FIRST_BUILD_RETRY = timedelta(seconds=60)
FIRST_BUILD_WAIT = 5
_first_build = None
_builder = ThreadPoolExecutor(max_workers=1, thread_name_prefix='search-index')
REFRESH_RETRY = timedelta(minutes=10)


class SearchUnavailable(Exception):
    """The index could not be built (the data could not be read): try again later."""


def _next_refresh(now):
    refresh = now.replace(hour=REFRESH_HOUR, minute=REFRESH_MINUTE, second=0, microsecond=0)
    if refresh <= now:
        refresh += timedelta(days=1)
    return refresh


def _data_date():
    """When the problem data was last updated, or None if it cannot be read."""
    try:
        return utils.MadBoulderDatabase.getVideoDataDate()
    except Exception as error:
        print(f"site_search: could not read the date of the data: {error}")
        return None


def _build():
    # The problem data is read without utils.MadBoulderDatabase.getAllVideoData: its lru_cache
    # would keep the whole 9 MB dictionary in memory next to the index.
    video_data = utils.database.getValue('problem_data/items')
    index = SearchIndex(
        utils.MadBoulderDatabase.getAreasData(),
        utils.MadBoulderDatabase.getCountriesData(),
        video_data,
    )
    return index


def _refresh_in_background():
    global _state, _refreshing
    try:
        date = _data_date()
        if date is None:
            raise SearchUnavailable('Firebase is not answering')  # keep all the data there is
        # the area and country data are cached with lru_cache: read them again
        utils.MadBoulderDatabase.getAreasData.cache_clear()
        utils.MadBoulderDatabase.getCountriesData.cache_clear()
        # so that no visitor waits for them (every page uses both, for its footer)
        utils.MadBoulderDatabase.getAreasData()
        utils.MadBoulderDatabase.getCountriesData()
        index, _, built_with = _state
        if date != built_with:
            index = _build()
        _state = (index, _next_refresh(datetime.now()), date)
    except Exception as error:
        print(f"site_search: index refresh failed, keeping the previous one: {error}")
        _state = (_state[0], datetime.now() + REFRESH_RETRY, _state[2])
    finally:
        _refreshing = False


def _build_first():
    global _state, _retry_after
    now = datetime.now()
    try:
        # read before the data: an update in between is then seen by the next refresh
        date = _data_date()
        index = _build()
    except Exception as error:
        _retry_after = now + FIRST_BUILD_RETRY
        print(f"site_search: index build failed, next attempt in 60 s: {error}")
        raise SearchUnavailable(str(error)) from error
    _state = (index, _next_refresh(datetime.now()), date)


def _start_first_build():
    """The first build under way (a Future), starting it if there is none."""
    global _first_build
    with _lock:
        if _first_build is None or (_first_build.done() and _state is None):
            if _retry_after is not None and datetime.now() < _retry_after:
                raise SearchUnavailable('search index not built yet')
            _first_build = _builder.submit(_build_first)
        return _first_build


def get_index():
    """The index of this process; raises SearchUnavailable if there is none yet."""
    global _refreshing
    if _state is None:
        try:
            _start_first_build().result(timeout=FIRST_BUILD_WAIT)
        except FutureTimeoutError as error:
            raise SearchUnavailable('search index being built') from error
    state = _state
    index, expires, _ = state
    if datetime.now() >= expires and not _refreshing:
        with _lock:
            if not _refreshing:
                _refreshing = True
                try:
                    threading.Thread(target=_refresh_in_background, daemon=True).start()
                except Exception as error:
                    _refreshing = False
                    print(f"site_search: could not start the index refresh: {error}")
    return index


_warm_up_started = False


def warm_up():
    """Start building the index (the app calls it on its first request), so that the first search
    does not wait for it."""
    global _warm_up_started
    if _warm_up_started:
        return
    _warm_up_started = True
    try:
        _start_first_build()
    except SearchUnavailable:
        # a build has just failed; a search after FIRST_BUILD_RETRY tries again
        pass


# ---- parameters of the results page ----
def parse_params(args):
    """The search of a request: query, filters, view and page, with invalid values dropped."""
    index = get_index()
    query = (args.get('search_query') or '').strip()[:MAX_QUERY_LENGTH]
    country = args.get('country') or ''
    if country not in index.countries:
        country = ''
    grade_min = (args.get('grade_min') or '').upper()
    grade_max = (args.get('grade_max') or '').upper()
    grade_min = grade_min if grade_min in FONT_SCALE else ''
    grade_max = grade_max if grade_max in FONT_SCALE else ''
    if grade_min and grade_max and FONT_SCALE.index(grade_min) > FONT_SCALE.index(grade_max):
        grade_min, grade_max = grade_max, grade_min
    kind = args.get('type') or ''
    if kind not in TYPES:
        kind = ''
    try:
        page = max(1, int(args.get('page') or 1))
    except ValueError:
        page = 1
    return {
        'search_query': query, 'country': country,
        'grade_min': grade_min, 'grade_max': grade_max,
        'type': kind, 'page': page,
    }


def grade_range(params):
    if not params['grade_min'] and not params['grade_max']:
        return None
    low = FONT_SCALE.index(params['grade_min']) if params['grade_min'] else 0
    high = FONT_SCALE.index(params['grade_max']) if params['grade_max'] else len(FONT_SCALE) - 1
    return (low, high)


def grade_options():
    return [(grade, grade_filter_label(grade)) for grade in FONT_SCALE]


def country_options(localized):
    """[(code, name in the page's language)] of the countries with areas, by name."""
    index = get_index()
    options = [(code, localized(index.countries[code])) for code in index.country_codes]
    return sorted(options, key=lambda o: fold(o[1]))


def country_name(code, localized):
    names = get_index().countries.get(code)
    return localized(names) if names else ''
