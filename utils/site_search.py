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
every word of the query must be in the name, or in its context (the region and country of an area;
those and the area of a sector; those and the area and sector of a problem) as long as one word is in
the name: "pedriza charlotte" finds the problem Charlotte of La Pedriza, "albarracin techos" the
sector Techos of Albarracín.

Besides areas, sectors and problems there are countries and regions ('places'), climbers with videos
and, for a town or a mountain range that is not the name of any place of the site, the areas whose
description mentions it ('mentions': "Barcelona").

A search that finds nothing as it was written is tried again with its words joined or separated
("canchoislazo") and with the misspelled ones corrected (utils/search_typos.py). What is clearly the
same name is returned as a result (SearchResults.similar); the rest are only suggestions.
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
import utils.search_typos
from utils.grades import FONT_SCALE, format_grade, grade_filter_label, grade_index

REFRESH_HOUR, REFRESH_MINUTE = 11, 10
# in the order they are shown when they match equally well
TYPES = ('places', 'areas', 'sectors', 'problems', 'climbers', 'mentions')
MAX_QUERY_LENGTH = 100
# words of a query that are used (bounds the work of one search)
MAX_QUERY_WORDS = 8
# results of each type shown in the "all results" view, and per page in the view of one type
PREVIEW_SIZE = {'places': 5, 'areas': 10, 'sectors': 10, 'problems': 20, 'climbers': 5, 'mentions': 20}
PAGE_SIZE = 50
# /search-api (live results of the menu): items returned per type (the menu shows 4)
API_LIMIT = 4
# areas offered before anything is written
POPULAR_AREAS = 6
UNKNOWN_SECTORS = {'', 'unknown'}

# other names of countries and regions, besides the ones they have in the languages of the site
PLACE_ALIASES = {
    'united-states-of-america': ['usa', 'us', 'united states', 'estados unidos', 'eeuu', 'america'],
    'united-kingdom': ['uk', 'great britain', 'england', 'scotland', 'wales', 'inglaterra', 'escocia', 'gales'],
    'czech-republic': ['czechia', 'chequia'], 'turkiye': ['turkey', 'turquia'],
    'catalonia': ['catalonia', 'cataluna'], 'basque-country': ['euskadi', 'euskal herria'],
    'valencian-community': ['comunitat valenciana', 'valencia'], 'canarias': ['canary islands', 'islas canarias'],
    'balearic-islands': ['islas baleares', 'illes balears'], 'castilla-leon': ['castile and leon'],
    'navarra': ['nafarroa'],
}
# words that say what is searched and not its name: left out if nothing is found with them
GENERIC_WORDS = {'boulder', 'boulders', 'bouldering', 'bloc', 'blocs', 'bloque', 'bloques', 'climbing',
                 'escalada', 'area', 'zona', 'sector', 'problem', 'problema', 'beta', 'video'}
# wrong letters per letter written: up to the first number the name is taken as the one searched,
# up to the second it is only suggested. Areas and regions are few and with well-known names: a
# little more is accepted
CLEAR_TYPO, CLEAR_TYPO_AREA, POSSIBLE_TYPO = 0.15, 0.2, 0.25
# what joining or separating words counts as
JOINED_WORDS = 0.5

_NON_WORD = re.compile(r'[\W_]+', re.UNICODE)


def fold(text):
    """'Clot d'en Goda' -> 'clot d en goda': lowercase, without accents, punctuation as spaces."""
    if not text:
        return ''
    text = unicodedata.normalize('NFKD', str(text))
    text = ''.join(c for c in text if not unicodedata.combining(c))
    return _NON_WORD.sub(' ', text.lower()).strip()


def _has_word(text, word):
    """A word of the text starts with word. Japanese and Chinese have no spaces: anywhere in the text."""
    return text.startswith(word) or (' ' + word) in text or (not word.isascii() and word in text)


def _sentences(overview):
    """The text of a description without tags nor accents, with its capital letters, to look for the
    names it mentions: ' . ' where a sentence starts."""
    if isinstance(overview, (list, tuple)):
        overview = overview[0] if overview else ''
    text = re.sub(r'<[^>]+>', ' ', str(overview or ''))
    text = ''.join(c for c in unicodedata.normalize('NFKD', text) if not unicodedata.combining(c))
    text = re.sub(r'[.!?:]+(?=\s|$)', '\n', text)
    return ' . ' + ' . '.join(_NON_WORD.sub(' ', part).strip() for part in text.split('\n')) + ' '


class SearchResults(dict):
    """{type: items} of a search, and how they were found."""
    # types with results, the one with the best match first
    order = ()
    # True: nothing is called as it was written, these are the closest names
    similar = False


def _views(problem):
    try:
        return int(problem.get('viewCount') or 0)
    except (TypeError, ValueError):
        return 0


class SearchIndex:
    # the types that are found by their name
    _NAMED = tuple(kind for kind in TYPES if kind != 'mentions')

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
        used_countries = {}  # country or (country, region) -> number of areas
        for area in areas_data.values():
            country, state = (area or {}).get('country'), (area or {}).get('state')
            used_countries[country] = used_countries.get(country, 0) + 1
            if state:
                used_countries[(country, state)] = used_countries.get((country, state), 0) + 1
        self.country_codes = sorted(c for c in used_countries if c in self.countries)

        self.places = []
        place_names = {}  # the same keys -> their names in every language, as context of their areas
        for key, count in used_countries.items():
            country, state = key if isinstance(key, tuple) else (key, None)
            if country not in self.countries:
                continue
            names = self.countries[country]
            if state:
                region = ((countries_data.get(country) or {}).get('states') or {}).get(state) or {}
                names = region.get('name')
                if not names:
                    continue  # it has no page
                names = [names] if isinstance(names, str) else list(names)
            folds = list(dict.fromkeys(fold(n) for n in names + PLACE_ALIASES.get(state or country, []) if n))
            place_names[key] = ' '.join(folds)
            self.places.append({
                'code': state or country, 'names': names, 'name': names[0], 'folds': folds, 'fold': folds[0],
                'context': '', 'country': country, 'is_region': bool(state), 'count': count,
                'url': ('/states/' if state else '/countries/') + (state or country),
            })
        self.places.sort(key=lambda p: -p['count'])

        def place_context(area):
            country, state = (area or {}).get('country'), (area or {}).get('state')
            return ' '.join(filter(None, (place_names.get(country), place_names.get((country, state)))))

        self.areas = []
        self._mentions = []  # (text of the description, area)
        for code, area in areas_data.items():
            area = area or {}
            name = area.get('name') or code
            self.areas.append({
                'code': code, 'name': name, 'fold': fold(name), 'context': place_context(area),
                'country': area.get('country', ''), 'url': '/' + code, 'views': 0,
            })
            self._mentions.append((_sentences(area.get('overview')), self.areas[-1]))
        by_code = {a['code']: a for a in self.areas}
        self.areas.sort(key=lambda a: a['fold'])

        self.sectors = []
        self.problems = []
        climbers = {}  # slug -> {name: number of videos}
        for zone_code, problems in video_data.items():
            area = areas_data.get(zone_code)
            country = (area or {}).get('country', '')
            sectors = {}
            zone_context = place_context(area)
            contexts = {}  # one text for all the problems of a sector
            for problem in (problems or {}).values():
                if not isinstance(problem, dict) or not problem.get('secure_slug'):
                    continue
                zone_name = (area or {}).get('name') or problem.get('zone') or zone_code
                sector = (problem.get('sector') or '').strip()
                sector_code = slugify(sector)
                has_sector = sector_code not in UNKNOWN_SECTORS
                views = _views(problem)
                if area:
                    by_code[zone_code]['views'] += views
                shown_sector = sector if has_sector else ''
                if shown_sector not in contexts:
                    contexts[shown_sector] = ' '.join(
                        filter(None, (fold(zone_name + ' ' + shown_sector), zone_context)))
                name = problem.get('name') or ''
                if problem.get('climber'):
                    written = climbers.setdefault(slugify(problem['climber']), {})
                    written[problem['climber']] = written.get(problem['climber'], 0) + 1
                self.problems.append({
                    'name': name, 'fold': fold(name),
                    'context': contexts[shown_sector],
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
                            'context': ' '.join(filter(None, (fold(zone_name), zone_context))), 'zone': zone_name, 'zone_code': zone_code,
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

        self.climbers = []
        for slug, written in climbers.items():
            name = max(written, key=written.get)
            if slug and fold(name):
                self.climbers.append({'code': slug, 'name': name, 'fold': fold(name), 'context': '', 'country': '',
                                      'count': sum(written.values()), 'url': '/contributors/' + slug})
        self.climbers.sort(key=lambda c: -c['count'])

        self.popular_areas = sorted(self.areas, key=lambda a: -a['views'])[:POPULAR_AREAS]

        self._vocabulary = utils.search_typos.Vocabulary(
            word for kind in self._NAMED for item in getattr(self, kind)
            for name in item.get('folds') or (item['fold'],) for word in name.split())
        # the last word may be half written ("fontainbl"): only looked up in the names of areas and regions
        self._area_words = {word for item in self.places + self.areas
                            for name in item.get('folds') or (item['fold'],) for word in name.split()}
        self._last_close = (None, None)

        # names for the "did you mean" suggestions of a search without results
        self._suggestion_pool = {}
        for kind in self._NAMED:
            for item in getattr(self, kind):
                if item['fold'] and item['fold'] not in self._suggestion_pool:
                    self._suggestion_pool[item['fold']] = (kind, item)

    # ---- matching ----
    @staticmethod
    def _rank(name, context, query_fold, words):
        """0-4 when the item matches (lower is better), None otherwise."""
        in_name = [w in name for w in words]
        if not any(in_name):
            return None
        if name == query_fold:
            return 0
        if name.startswith(query_fold):
            return 1
        starts = [found and _has_word(name, w) for w, found in zip(words, in_name)]
        if all(starts):
            return 2
        in_context = [_has_word(context, w) for w in words]
        if any(starts) and all(s or c for s, c in zip(starts, in_context)):
            return 3
        # inside a word ("leon" in "napoleon"): the last ones, and never for one or two letters
        if all(c or (found and (len(w) > 2 or not w.isascii())) for w, found, c in zip(words, in_name, in_context)):
            return 4
        return None

    @staticmethod
    def _passes(item, country, grade_range):
        if country and item['country'] != country:
            return False
        if grade_range is not None:
            index = item['grade_index']
            return index is not None and grade_range[0] <= index <= grade_range[1]
        return True

    def _match(self, kind, query_fold, words, country=None, grade_range=None):
        """[(rank, position, item)] of the items of a type that match, the best first."""
        results = []
        for position, item in enumerate(getattr(self, kind)):
            if not self._passes(item, country, grade_range):
                continue
            rank = 0
            if words:
                if kind == 'places':
                    ranks = [self._rank(name, '', query_fold, words) for name in item['folds']]
                    rank = min((r for r in ranks if r is not None), default=None)
                else:
                    rank = self._rank(item['fold'], item['context'], query_fold, words)
                # of countries and climbers, only the ones with a word that starts like that
                if rank is None or (rank == 4 and kind in ('places', 'climbers')):
                    continue
            # position keeps the default order (views or name) inside a rank
            results.append((rank, position, item))
        results.sort(key=lambda r: r[:2])
        return results

    def _match_mentions(self, words, country=None):
        """Areas whose description mentions the query as a proper name, the ones that do it most first."""
        if len(''.join(words)) < 4:
            return []
        phrase = ' ' + ' '.join(w if len(w) < 3 else w.capitalize() for w in words) + ' '
        if words and len(words[0]) < 3:
            phrase = ' ' + phrase[1:2].upper() + phrase[2:]
        results = []
        for position, (text, area) in enumerate(self._mentions):
            if country and area['country'] != country:
                continue
            # the first word of a sentence has a capital letter whatever it is
            count = text.count(phrase) - text.count(' .' + phrase)
            if count > 0:
                results.append((1.5, -count, position, area))
        results.sort(key=lambda r: r[:3])
        return results

    def _exact(self, words, country, grade_range):
        """{type: [(rank, ..., item)]} with the words as they are."""
        query_fold = ' '.join(words)
        # without words, areas and sectors are only listed for a country (the grade filter is
        # about problems)
        list_places = bool(words) or bool(country)
        found = {
            'places': self._match('places', query_fold, words, country) if words else [],
            'areas': self._match('areas', query_fold, words, country) if list_places else [],
            'sectors': self._match('sectors', query_fold, words, country) if list_places else [],
            'problems': self._match('problems', query_fold, words, country, grade_range)
            if (words or country or grade_range is not None) else [],
            # a climber is not of a country
            'climbers': self._match('climbers', query_fold, words) if words and not country else [],
            'mentions': [],
        }
        if words and not (found['places'] or found['areas'] or found['sectors']):
            found['mentions'] = self._match_mentions(words, country)
        return found

    def _close(self, words, kinds=_NAMED, country=None, grade_range=None):
        """
        [((wrong letters per letter, wrong in the context), type, item)] of the names closest to the
        query, best first: a mistake in the name of the area says less of a problem than one in its own.
        """
        key = (tuple(words), tuple(kinds), country, grade_range)
        last_key, last_results = self._last_close
        if key == last_key:  # the suggestions of the search that has just been made
            return last_results
        joined = ''.join(words)
        if len(joined) < utils.search_typos.MIN_LENGTH:
            return []
        options = [self._vocabulary.close_words(word) for word in words]
        for word, wrong in utils.search_typos.half_written(words[-1], self._area_words).items():
            options[-1].setdefault(word, wrong)
        # every word or a close one has to be there: this discards nearly all the names at once
        needed = [re.compile('|'.join(
            [('(?:^| )' if word.isascii() else '') + re.escape(word)] + ['(?:^| )%s(?: |$)' % re.escape(w) for w in close]
        )).search for word, close in zip(words, options)]

        in_contexts = {}  # context -> wrong letters of each word in it (None: it is not there)

        def closest(text, word, close):
            if _has_word(text, word):
                return 0
            return min((close[w] for w in text.split() if w in close), default=None)

        def wrong_letters(name, context):
            if len(joined) > 4 and name.replace(' ', '').startswith(joined):
                return JOINED_WORDS, False
            if context not in in_contexts:
                in_contexts[context] = [closest(context, word, close) for word, close in zip(words, options)]
            in_context = in_contexts[context]
            if not all(c is not None or search(name) for c, search in zip(in_context, needed)):
                return None
            total, in_name, wrong_context = 0, False, False
            for word, close, other in zip(words, options, in_context):
                best = closest(name, word, close)
                if best is not None:
                    in_name = True
                elif other is not None:
                    best = other
                    wrong_context = wrong_context or other > 0
                else:
                    return None
                total += best
            return (total, wrong_context) if in_name and total else None

        results = []
        for kind in kinds:
            if country and kind == 'climbers':
                continue
            for position, item in enumerate(getattr(self, kind)):
                if not self._passes(item, country, grade_range if kind == 'problems' else None):
                    continue
                found = [wrong_letters(name, item['context']) for name in item.get('folds') or (item['fold'],)]
                wrong = min((f for f in found if f is not None), default=None)
                if wrong is not None and wrong[0] / len(joined) <= POSSIBLE_TYPO:
                    # of the names with the same mistakes, the one with least other words
                    extra = abs(len(item['fold']) - len(joined))
                    results.append(((wrong[0] / len(joined), wrong[1]), extra, position, kind, item))
        results.sort(key=lambda r: (r[0], TYPES.index(r[3]), r[1], r[2]))
        results = [(wrong, kind, item) for wrong, _, _, kind, item in results]
        self._last_close = (key, results)
        return results

    @staticmethod
    def _is_clear(match, words):
        """The name is the one searched, badly written, and not just one that looks like it."""
        (wrong, _), kind, item = match
        if kind in ('places', 'areas'):
            return wrong <= CLEAR_TYPO_AREA
        length = len(''.join(words))
        # the whole name, not one word of a longer one ("patones" is not "Techo patrones")
        return wrong <= CLEAR_TYPO and len(item['fold'].replace(' ', '')) - length <= max(2, length // 4)

    @staticmethod
    def _words(query):
        return fold(query)[:MAX_QUERY_LENGTH].split()[:MAX_QUERY_WORDS]

    def search(self, query='', country=None, grade_range=None):
        """SearchResults {type: items} of the matching items, with every type of TYPES."""
        words = self._words(query)
        found = self._exact(words, country, grade_range)
        similar = False
        # "val masino boulder": without the last word it is the name of an area
        specific = [w for w in words if w not in GENERIC_WORDS]
        if specific and specific != words and self._best_rank(found) >= 3:
            without = self._exact(specific, country, grade_range)
            if self._best_rank(without) < self._best_rank(found) or not any(found.values()):
                words, found = specific, without
        if words and not any(found.values()):
            # something with that name exists, but not with these filters
            if (country or grade_range is not None) and any(self._exact(words, None, None).values()):
                return self._results(found, False)
            clear = [c for c in self._close(words, country=country, grade_range=grade_range)
                     if self._is_clear(c, words)]
            # with fewer mistakes there is no reason to show the names with more
            for wrong, kind, item in clear:
                if wrong == clear[0][0]:
                    found[kind].append((wrong, item))
            similar = bool(clear)
        elif words and not (found['places'] or found['areas'] or found['sectors'] or found['climbers']
                            or found['mentions']) and found['problems'][0][0] >= 2:
            # an area with another spelling that is only in the name of some problem ("targassonne")
            for match in self._close(words, ('places', 'areas'), country):
                if self._is_clear(match, words):
                    found[match[1]].append((match[0][0], match[2]))
        return self._results(found, similar)

    @staticmethod
    def _best_rank(found):
        return min((matches[0][0] for matches in found.values() if matches), default=5)

    @staticmethod
    def _results(found, similar):
        results = SearchResults({kind: [match[-1] for match in found[kind]] for kind in TYPES})
        results.order = sorted((kind for kind in TYPES if found[kind]),
                               key=lambda kind: (found[kind][0][0], TYPES.index(kind)))
        results.similar = similar
        return results

    def suggestions(self, query, limit=5):
        """Closest names to a query that found nothing: [(kind, item)]."""
        words = self._words(query)
        query_fold = ' '.join(words)
        if len(query_fold) < 3:
            return []
        suggested = {item['url']: (kind, item) for (_, in_context), kind, item in self._close(words)
                     if not in_context}
        for name in difflib.get_close_matches(query_fold, list(self._suggestion_pool), n=limit, cutoff=0.75):
            kind, item = self._suggestion_pool[name]
            suggested.setdefault(item['url'], (kind, item))
        return list(suggested.values())[:limit]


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
