"""
Searches of the results page that found nothing, to know which areas and problems people look for and
the site does not have (/settings/admin/missing-searches).

Only what was searched is kept, with how many times and the last day: nothing about who did it. What
could be personal data (an email, a phone number, a link) is not kept.
"""
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import utils.database
from utils.site_search import fold

PATH = 'search_misses'
MIN_LENGTH, MAX_LENGTH = 3, 60
# a limit on what a crawler that invents searches can write
MAX_PER_DAY = 300

_BOT = re.compile(r'bot|crawl|spider|slurp|curl|python|scrapy|headless|preview', re.I)
_PERSONAL = re.compile(r'@|://|www\.|\.(?:com|net|org|in|ru|io)\b|(?:\d[\s().+-]*){6}', re.I)

# one at a time and in the background: the visitor does not wait for Firebase
_writer = ThreadPoolExecutor(max_workers=1, thread_name_prefix='search-misses')
_lock = threading.Lock()
_day, _written = None, 0


def _today():
    return datetime.now(timezone.utc).strftime('%Y-%m-%d')


def key_of(query, user_agent=''):
    """The key a search is kept with, or None if it is not kept."""
    key = fold(query)  # letters, numbers and spaces: always a valid key of Firebase
    if not user_agent or _BOT.search(user_agent) or _PERSONAL.search(query):
        return None
    # two characters are already a name in Japanese
    if not (MIN_LENGTH if key.isascii() else 2) <= len(key) <= MAX_LENGTH:
        return None
    return key


def _save(key, query):
    try:
        path = f'{PATH}/{key}'
        saved = utils.database.getValue(path) or {}
        utils.database.setValue(path, {
            'query': saved.get('query') or query, 'count': (saved.get('count') or 0) + 1, 'last': _today()})
    except Exception as error:
        print(f'search_misses: could not save a search: {error}')


def record(query, user_agent=''):
    """Count a search without results. Returns the pending write (a Future), or None if it is not kept."""
    global _day, _written
    query = ' '.join(query.split())
    key = key_of(query, user_agent)
    if key is None:
        return None
    with _lock:
        if _day != _today():
            _day, _written = _today(), 0
        if _written >= MAX_PER_DAY:
            return None
        _written += 1
    return _writer.submit(_save, key, query)


def get_all():
    """[{query, count, last}], the most searched first."""
    misses = [m for m in (utils.database.getValue(PATH) or {}).values() if isinstance(m, dict)]
    return sorted(misses, key=lambda m: (m.get('count') or 0, m.get('last') or ''), reverse=True)
