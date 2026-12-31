"""
Safety check of the daily update: compares the pages just generated with the published ones (the last
commit) and fails if something looks wrong, so they are not committed nor deployed.

    python check_update.py                          stops if the update is broken or loses too much
    python check_update.py --allow-large-changes    stops only if the update is broken

There are two kinds of problems:
  - Something is broken: a page that is empty, cut or that Flask could not serve, a data file or a
    sitemap that cannot be read. It is never right, so it always stops the update.
  - Too much has gone: pages, zones, videos or text. It can be right (a cleanup, a redesign), and then
    the workflow is run by hand with its option "allow_large_changes".

It only reads files. It does not undo what the update has already written in Firebase.
"""
import json
import os
import re
import subprocess
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from xml.etree import ElementTree

from jinja2 import Environment, TemplateSyntaxError

# How many published pages may disappear in one update, by folder of templates/. A page whose name
# changes counts too: its address stops working just the same.
# Taken from the 440 automatic updates between 2025-11 and 2026-12. The most that one of them removed was
# 15 problems, 34 sectors (a one-time cleanup of repeated names; without it, 2), 6 contributors and
# 1 boulder. No zone, map, country, region or medal page has ever disappeared.
MAX_LOST_PAGES = {
    'problems': 50,
    'sectors': 50,
    'contributors': 20,
    'boulders': 10,
    'zones': 12,       # 3 zones in 4 languages
    'maps': 3,
    'states': 8,       # 2 regions in 4 languages
    'countries': 4,    # 1 country in 4 languages
    'medals': 2,
    'area-medals': 2,
}
# The pages of a zone stay in templates/ when the zone is gone, so the zones are counted in the areas list
MAX_LOST_ZONES = 3
# Counters of the home page. The videos went down once in 440 updates, by 2.
MAX_COUNTER_FALL = {'STAT_VIDEOS': 50, 'STAT_CONTRIBUTORS': 20, 'STAT_AREAS': 3}
# Addresses that may leave each sitemap; the ones not listed here, OTHER_SITEMAPS_MAX_LOST
MAX_LOST_URLS = {
    'sitemap-problems.xml': 50, 'sitemap-problems-es.xml': 50,
    'sitemap-sectors.xml': 50, 'sitemap-sectors-es.xml': 50,
    'sitemap-contributors.xml': 20, 'sitemap-zones.xml': 12, 'sitemap-states.xml': 8,
}
OTHER_SITEMAPS_MAX_LOST = 4
# How much smaller all the pages of a folder together may become: a sign that the pages are there but
# have lost their content. The daily changes are under 1%; the largest redesign was 22%.
MAX_SIZE_FALL = 0.30

# The smallest generated page has 4,400 bytes
MIN_PAGE_BYTES = 1000
MAX_EXAMPLES = 5
AREAS_FILE = 'static/data/areas.geojson'
HOME_FILE = 'templates/home.html'
SITEMAP_INDEX = 'sitemap.xml'
SITE_URL = 'https://www.madboulder.org'
SITEMAP_TAG = '{http://www.sitemaps.org/schemas/sitemap/0.9}'
READERS = 16


# ---- Reading the two versions of the site ----
def _git(*args):
    return subprocess.run(['git', '-c', 'core.quotepath=off', *args], check=True, capture_output=True).stdout


class Commit:
    """The files of the site in a git commit."""

    def __init__(self, revision='HEAD'):
        self.revision = revision
        self.sizes = {}
        for line in _git('ls-tree', '-r', '-l', revision).decode('utf-8').splitlines():
            details, path = line.split('\t', 1)
            size = details.split()[3]
            if size != '-':
                self.sizes[path] = int(size)

    def read(self, path):
        return _git('show', f'{self.revision}:{path}') if path in self.sizes else None


class Folder:
    """The files of the site on disk."""

    def __init__(self, root='.'):
        self.root = root
        self.sizes = {}
        for name in os.listdir(root):
            if name.endswith('.xml'):
                self.sizes[name] = os.path.getsize(os.path.join(root, name))
        for top in ('templates', os.path.join('static', 'data')):
            for folder, _, names in os.walk(os.path.join(root, top)):
                for name in names:
                    path = os.path.join(folder, name)
                    self.sizes[os.path.relpath(path, root).replace(os.sep, '/')] = os.path.getsize(path)

    def read(self, path):
        if path not in self.sizes:
            return None
        with open(os.path.join(self.root, path), 'rb') as file:
            return file.read()


def generated_pages(site):
    """{folder of templates/: {path: size}} of the generated pages."""
    pages = {folder: {} for folder in MAX_LOST_PAGES}
    for path, size in site.sizes.items():
        parts = path.split('/')
        if parts[0] == 'templates' and len(parts) > 2 and parts[1] in pages and path.endswith('.html'):
            pages[parts[1]][path] = size
    return pages


def zone_codes(site):
    """The zones of the areas list and map. Empty if the file cannot be read (find_broken says it)."""
    try:
        return {feature['properties']['code'] for feature in json.loads(site.read(AREAS_FILE))['features']}
    except (TypeError, ValueError, KeyError):
        return set()


def home_counters(site):
    html = (site.read(HOME_FILE) or b'').decode('utf-8', 'replace')
    found = {key: re.search(rf'<!-- {key} -->(\d+)\+', html) for key in MAX_COUNTER_FALL}
    return {key: int(match.group(1)) if match else 0 for key, match in found.items()}


def sitemap_names(site):
    return sorted(name for name in site.sizes if re.fullmatch(r'sitemap[\w-]*\.xml', name))


def sitemap_urls(content):
    """The addresses of a sitemap, or of the sitemaps of an index. ValueError if it is not a sitemap."""
    try:
        root = ElementTree.fromstring(content)
    except ElementTree.ParseError as error:
        raise ValueError(f'it is not valid XML ({error})') from error
    if root.tag not in (SITEMAP_TAG + 'urlset', SITEMAP_TAG + 'sitemapindex'):
        raise ValueError('it is not a sitemap')
    urls = [(loc.text or '').strip() for loc in root.iter(SITEMAP_TAG + 'loc')]
    if not urls:
        raise ValueError('it has no addresses')
    wrong = [url for url in urls if not url.startswith(SITE_URL)]
    if wrong:
        raise ValueError(f'it has addresses of another site: {_examples(wrong)}')
    return urls


# ---- The checks ----
def _examples(items):
    items = sorted(items)
    return ', '.join(items[:MAX_EXAMPLES]) + (f' and {len(items) - MAX_EXAMPLES} more' if len(items) > MAX_EXAMPLES else '')


def find_losses(published, new):
    """What has gone from one version of the site to the next, beyond the limits: a list of messages."""
    losses = []
    pages_before, pages_now = generated_pages(published), generated_pages(new)
    for folder, limit in MAX_LOST_PAGES.items():
        before, now = pages_before[folder], pages_now[folder]
        lost = before.keys() - now.keys()
        if len(lost) > limit:
            losses.append(f'{len(lost)} of the {len(before)} published pages of templates/{folder} would disappear '
                          f'(limit: {limit}; there are {len(now)} now): {_examples(lost)}')
        size_before, size_now = sum(before.values()), sum(now.values())
        if size_now < size_before * (1 - MAX_SIZE_FALL):
            losses.append(f'The pages of templates/{folder} have {1 - size_now / size_before:.0%} less content '
                          f'(limit: {MAX_SIZE_FALL:.0%})')

    lost_zones = zone_codes(published) - zone_codes(new)
    if len(lost_zones) > MAX_LOST_ZONES:
        losses.append(f'{len(lost_zones)} zones would leave the areas list (limit: {MAX_LOST_ZONES}): '
                      f'{_examples(lost_zones)}')

    counters_before, counters_now = home_counters(published), home_counters(new)
    for key, limit in MAX_COUNTER_FALL.items():
        if counters_before[key] - counters_now[key] > limit:
            losses.append(f'{key} of the home page falls from {counters_before[key]} to {counters_now[key]} '
                          f'(limit: {limit})')

    names_now = set(sitemap_names(new))
    for name in sitemap_names(published):
        if name not in names_now:
            losses.append(f'{name} would disappear')
            continue
        try:
            lost = set(sitemap_urls(published.read(name))) - set(sitemap_urls(new.read(name)))
        except ValueError:
            continue  # find_broken tells it for the new one
        limit = MAX_LOST_URLS.get(name, OTHER_SITEMAPS_MAX_LOST)
        if len(lost) > limit:
            losses.append(f'{len(lost)} addresses would leave {name} (limit: {limit}): {_examples(lost)}')
    return losses


_jinja = Environment(extensions=['jinja2.ext.i18n'])


def page_error(path, content):
    """What is wrong with a generated page, or None."""
    if len(content) < MIN_PAGE_BYTES:
        return f'it only has {len(content)} bytes'
    if not content.rstrip().endswith(b'</html>'):
        return 'it is cut: it does not end with </html>'
    try:
        html = content.decode('utf-8')
        # the maps are served as they are, without Jinja
        if not path.startswith('templates/maps/'):
            _jinja.parse(html)
    except UnicodeDecodeError:
        return 'it is not UTF-8'
    except TemplateSyntaxError as error:
        return f'Flask could not serve it: {error.message} (line {error.lineno})'
    return None


def changed_files():
    """The files on disk that are not like in the last commit, new ones included."""
    status = _git('status', '--porcelain', '--no-renames', '--untracked-files=all', '-z').decode('utf-8')
    return {entry[3:] for entry in status.split('\0') if entry}


def find_broken(site, changed=None):
    """
    Files of the new version that are not right: a list of messages.
    changed: the only pages to look at (reading all of them as Jinja takes two minutes). None: all.
    """
    broken = []

    def check(path):
        content = site.read(path)
        return path, page_error(path, content)

    paths = [path for pages in generated_pages(site).values() for path in pages if changed is None or path in changed]
    for folder, pages in generated_pages(site).items():
        if not pages:
            broken.append(f'templates/{folder} has no pages')
    with ThreadPoolExecutor(READERS) as readers:
        errors = {path: error for path, error in readers.map(check, paths) if error}
    for error, count in Counter(errors.values()).most_common(MAX_EXAMPLES):
        broken.append(f'{count} broken pages, {error}: {_examples(p for p, e in errors.items() if e == error)}')

    for path in site.sizes:
        if path.startswith('static/data/') and path.endswith(('.json', '.geojson')):
            try:
                json.loads(site.read(path))
            except ValueError as error:
                broken.append(f'{path} cannot be read: {error}')
    if not zone_codes(site):
        broken.append(f'{AREAS_FILE} has no zones')
    broken += [f'{key} of the home page is 0 or is not there' for key, n in home_counters(site).items() if not n]

    for name in sitemap_names(site):
        try:
            urls = sitemap_urls(site.read(name))
        except ValueError as error:
            broken.append(f'{name}: {error}')
            continue
        if name == SITEMAP_INDEX:
            missing = {url.rsplit('/', 1)[1] for url in urls} - set(site.sizes)
            if missing:
                broken.append(f'{name} lists sitemaps that do not exist: {_examples(missing)}')
    if SITEMAP_INDEX not in site.sizes:
        broken.append(f'{SITEMAP_INDEX} does not exist')
    return broken


def summary(published, new):
    before, now = generated_pages(published), generated_pages(new)
    lines = [f'  {folder}: {len(before[folder])} -> {len(now[folder])} pages '
             f'(-{len(before[folder].keys() - now[folder].keys())} +{len(now[folder].keys() - before[folder].keys())})'
             for folder in MAX_LOST_PAGES]
    counters_before, counters_now = home_counters(published), home_counters(new)
    return '\n'.join(lines + [f'  {key}: {counters_before[key]} -> {counters_now[key]}' for key in MAX_COUNTER_FALL])


def main(published, new, changed=None, allow_large_changes=False):
    """True if the update can be published."""
    print(f'Published -> new\n{summary(published, new)}\n')
    broken, losses = find_broken(new, changed), find_losses(published, new)
    # "::error" and "::warning" are shown at the top of the run in GitHub
    for message in broken:
        print(f'::error title=The update is broken::{message}')
    for message in losses:
        print(f'::{"warning" if allow_large_changes else "error"} title=The update loses too much::{message}')

    if broken:
        print('\nNOT PUBLISHED: there are broken files. The website stays as it was.')
        return False
    if losses and not allow_large_changes:
        print('\nNOT PUBLISHED: the update removes more than usual. The website stays as it was.\n'
              'If the change is right, go to Actions > Update MadBoulder Website > Run workflow, tick '
              '"allow_large_changes" and run it.')
        return False
    print('\nThe update can be published.' + (' Large changes allowed by hand.' if losses else ''))
    return True


if __name__ == '__main__':
    can_publish = main(Commit('HEAD'), Folder(), changed_files(), '--allow-large-changes' in sys.argv[1:])
    sys.exit(0 if can_publish else 1)
