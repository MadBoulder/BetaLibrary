"""
How the website loads its page templates, so that a few large ones do not fill the memory (512 MB).

- The video table of a contributor is most of the page (up to 2.3 MB) and is not a template: it only
  has two prefixes to fill in. Compiling it with Jinja took 45 MB. PageLoader leaves a mark in its place
  and with_rows() puts the table there when the page is served.
- KEPT_TEMPLATES take 20-26 MB each to compile, for a moment: they are compiled once and never leave the
  cache. The rest of the cache only has the last pages used.
"""

from jinja2 import FileSystemLoader
from jinja2.utils import LRUCache

KEPT_TEMPLATES = {'bouldering-areas-list.html', 'contributors/contributors-list.html'}

# around the table in the contributors' pages (generate_contributor_pages.py)
ROWS_START = "{% filter replace('DETAIL_PREFIX', detail_prefix)|replace('LANG_PREFIX', lang_prefix) %}{% raw %}"
ROWS_END = '{% endraw %}{% endfilter %}'
ROWS_MARK = '<!--contributor-rows-->'


class TemplateCache(LRUCache):
    """Jinja's cache of compiled templates, that never drops the ones in KEPT_TEMPLATES."""

    def __init__(self, capacity):
        super().__init__(capacity)
        self._kept = {}

    def __getitem__(self, key):
        return self._kept[key] if key in self._kept else super().__getitem__(key)

    def __setitem__(self, key, template):
        if key[1] in KEPT_TEMPLATES:
            self._kept[key] = template
        else:
            super().__setitem__(key, template)

    def clear(self):
        self._kept.clear()
        super().clear()


class PageLoader(FileSystemLoader):
    def get_source(self, environment, template):
        source, filename, uptodate = super().get_source(environment, template)
        if template.startswith('contributors/'):
            start, end = source.find(ROWS_START), source.rfind(ROWS_END)
            if 0 <= start < end:
                source = source[:start] + ROWS_MARK + source[end + len(ROWS_END):]
        return source, filename, uptodate


def with_rows(html, path, detail_prefix, lang_prefix):
    """The page (bytes) of a contributor: html, rendered from the template of that path, with its table."""
    html = html.encode('utf-8')
    mark = ROWS_MARK.encode()
    if mark not in html:
        return html
    with open(path, 'rb') as file:
        rows = file.read()
    rows = rows[rows.find(ROWS_START.encode()) + len(ROWS_START):rows.rfind(ROWS_END.encode())]
    rows = rows.replace(b'DETAIL_PREFIX', detail_prefix.encode())
    rows = rows.replace(b'LANG_PREFIX', lang_prefix.encode())
    before, after = html.split(mark, 1)
    return b''.join((before, rows, after))
