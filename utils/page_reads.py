"""
Firebase reads made while a visitor waits for a page, with a limit on the wait.

The site has 4 threads for all its visitors. A read that gets no answer used to hold its thread for
about 8 minutes (the library waits 120 s and tries again, and so does utils.database), so 4 such pages
stopped the whole site, robots.txt included. Here a read runs in a pool of its own and the page waits
a few seconds at most: then it is served without that data, or with a 503. After a read without an
answer the pages do not ask again for PAUSE_SECONDS, so they do not each wait for nothing.
"""
import threading
import time
from concurrent.futures import CancelledError, ThreadPoolExecutor, TimeoutError as FutureTimeoutError

import firebase_admin.exceptions

import utils.database

# all the reads of one page (ratings, comments, their authors)
PAGE_SECONDS = 4
# data of the whole site (areas, countries...), read once per process and kept in memory
SITE_DATA_SECONDS = 8
PAUSE_SECONDS = 30

_NO_ANSWER = (FutureTimeoutError, TimeoutError, CancelledError,
              firebase_admin.exceptions.DeadlineExceededError) + utils.database.CONNECTION_ERRORS

_pool = ThreadPoolExecutor(max_workers=12, thread_name_prefix='firebase-read')
_paused_until = 0.0
_site_data_reads = {}
_lock = threading.Lock()


class Unavailable(Exception):
    """Firebase is not answering: try again later."""


def deadline(seconds=PAGE_SECONDS):
    return time.monotonic() + seconds


def start(function, *args):
    """Start a read; its result is asked for with result(). None while the reads are paused."""
    if time.monotonic() < _paused_until:
        return None
    return _pool.submit(function, *args)


def result(read, until):
    """The value of a read, waiting for it until that moment. Raises Unavailable if Firebase does not
    answer; any other error of the read is raised as it is."""
    global _paused_until
    if read is None:
        raise Unavailable('Firebase reads are paused')
    try:
        return read.result(timeout=max(0, until - time.monotonic()))
    except _NO_ANSWER as error:
        _paused_until = time.monotonic() + PAUSE_SECONDS
        print(f"page_reads: no answer from Firebase, no reads for {PAUSE_SECONDS} s: {error!r}")
        raise Unavailable(str(error)) from error


def site_data(function):
    """The value of a function of utils.MadBoulderDatabase that keeps it in memory (lru_cache). Only
    the first call reads it, once for all the requests that need it at the same time."""
    if function.cache_info().currsize:
        return function()
    if time.monotonic() < _paused_until:
        raise Unavailable('Firebase reads are paused')
    with _lock:
        read = _site_data_reads.get(function)
        if read is None or read.done():
            read = _site_data_reads[function] = start(function)
    return result(read, deadline(SITE_DATA_SECONDS))
