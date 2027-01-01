"""The safety check of the daily update (check_update.py) stops what it has to stop, and nothing else."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

import check_update

ROOT = Path(__file__).resolve().parent.parent
PAGE = '<!DOCTYPE html><html><body>' + 'A bouldering page. ' * 100 + '</body></html>\n'
SITEMAP = ('<?xml version="1.0" encoding="UTF-8"?>\n<{tag} xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
           '{entries}</{tag}>\n')


class Site:
    def __init__(self, files):
        self.files = {path: text.encode() for path, text in files.items()}
        self.sizes = {path: len(content) for path, content in self.files.items()}

    def read(self, path):
        return self.files.get(path)


def sitemap(paths, tag='urlset'):
    entry = 'url' if tag == 'urlset' else 'sitemap'
    return SITEMAP.format(tag=tag, entries=''.join(
        f'<{entry}><loc>https://www.madboulder.org/{path}</loc></{entry}>\n' for path in paths))


def files(problems=200, zones=20, videos=16000):
    """A small site that is right."""
    pages = {folder: 20 for folder in check_update.MAX_LOST_PAGES} | {'problems': problems}
    return {
        **{f'templates/{folder}/x/{n}.html': PAGE for folder, count in pages.items() for n in range(count)},
        'templates/home.html': f'<!-- STAT_VIDEOS -->{videos}+ <!-- STAT_CONTRIBUTORS -->700+ <!-- STAT_AREAS -->400+',
        'static/data/areas.geojson': json.dumps({'features': [{'properties': {'code': f'z{n}'}} for n in range(zones)]}),
        'static/data/zone-problems/x.json': '[]',
        'sitemap.xml': sitemap(['sitemap-problems.xml'], 'sitemapindex'),
        'sitemap-problems.xml': sitemap(f'problems/x/{n}' for n in range(problems)),
    }


def check(new, allow=False):
    return check_update.main(Site(files()), Site(new), allow_large_changes=allow)


def test_normal_updates():
    assert check(files())
    assert check(files(problems=300, zones=22, videos=16100))
    assert check(files(problems=160))


@pytest.mark.parametrize('new, message', [
    (files(problems=100), '100 of the 200 published pages of templates/problems would disappear'),
    (files(zones=15), '5 zones would leave the areas list'),
    (files(videos=15900), 'STAT_VIDEOS of the home page falls from 16000 to 15900'),
    ({**files(), 'sitemap-problems.xml': sitemap(['problems/x/1'])}, '199 addresses would leave sitemap-problems.xml'),
    ({path: text.replace('A bouldering page. ' * 40, '', 1) if '/zones/' in path else text
      for path, text in files().items()}, 'templates/zones have'),
])
def test_too_much_has_gone(capsys, new, message):
    assert not check(new)
    output = capsys.readouterr().out
    assert message in output and 'NOT PUBLISHED' in output and 'allow_large_changes' in output
    assert check(new, allow=True)


BROKEN = [
    ('templates/problems/x/1.html', '', 'it only has 0 bytes'),
    ('templates/problems/x/1.html', PAGE[:1500], 'it is cut'),
    ('templates/problems/x/1.html', PAGE.replace('<body>', '<body>{{ name'), 'Flask could not serve it'),
    ('templates/problems/x/1.html', PAGE.replace('<body>', '<body>{% endif %}'), 'Flask could not serve it'),
    ('static/data/areas.geojson', '{"features": [', 'cannot be read'),
    ('static/data/areas.geojson', '{"features": []}', 'has no zones'),
    ('static/data/zone-problems/x.json', '', 'cannot be read'),
    ('sitemap-problems.xml', '', 'it is not valid XML'),
    ('sitemap-problems.xml', sitemap(['a']).replace('/a<', '/a&b<'), 'it is not valid XML'),
    ('sitemap-problems.xml', sitemap([]), 'it has no addresses'),
    ('sitemap-problems.xml', sitemap(['a']).replace('www.madboulder.org', 'localhost'), 'addresses of another site'),
    ('sitemap.xml', sitemap(['sitemap-zones.xml'], 'sitemapindex'), 'lists sitemaps that do not exist'),
    ('templates/home.html', '<html></html>', 'STAT_VIDEOS of the home page is 0'),
]


@pytest.mark.parametrize('path, content, message', BROKEN)
def test_broken_files_always_stop_the_update(capsys, path, content, message):
    new = {**files(), path: content}
    assert not check(new) and not check(new, allow=True)
    assert message in capsys.readouterr().out


def test_empty_folder(capsys):
    assert not check({path: text for path, text in files().items() if '/zones/' not in path}, allow=True)
    assert 'templates/zones has no pages' in capsys.readouterr().out


def test_maps_are_not_read_as_jinja():
    """Flask sends them as they are."""
    assert check({**files(), 'templates/maps/x/1.html': PAGE.replace('<body>', '<body>{% raw {{')})


def test_as_the_workflow_runs_it(tmp_path):
    """In a repository, with the published site in the last commit and the new one on disk."""
    def run(*command):
        environment = {**os.environ, 'PYTHONIOENCODING': 'utf-8'}
        return subprocess.run(command, cwd=tmp_path, capture_output=True, text=True, encoding='utf-8', env=environment)

    def update(*options):
        result = run(sys.executable, str(ROOT / 'check_update.py'), *options)
        return result.returncode, result.stdout

    for path, text in files().items():
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_text(text, encoding='utf-8')
    run('git', 'init', '-q')
    run('git', 'add', '-A')
    run('git', '-c', 'user.name=Test', '-c', 'user.email=test@example.com', '-c', 'commit.gpgsign=false',
        'commit', '-qm', 'Published')
    assert update()[0] == 0

    for number in range(60):
        (tmp_path / f'templates/problems/x/{number}.html').unlink()
    code, output = update()
    assert code == 1 and '::error' in output and '60 of the 200' in output
    assert update('--allow-large-changes')[0] == 0

    (tmp_path / 'templates/problems/x/new.html').write_text('')
    code, output = update('--allow-large-changes')
    assert code == 1 and 'it only has 0 bytes: templates/problems/x/new.html' in output


def test_the_workflow_checks_before_it_publishes():
    workflow = (ROOT / '.github/workflows/update_madboulder.yml').read_text(encoding='utf-8')
    steps = [workflow.index(name) for name in (
        'name: Run Update Script', 'run: python check_update.py', 'name: Commit and Push Changes', 'name: Trigger Render Deploy')]
    assert steps == sorted(steps)


def test_the_published_site_is_right():
    """Its data files, counters and sitemaps (the pages are looked at when they change)."""
    broken = check_update.find_broken(check_update.Folder(str(ROOT)), changed=set())
    # the first update after adding these pages (2026-12-31) generates them: until then there is no folder
    if not (ROOT / 'templates/area-medals').exists():
        broken.remove('templates/area-medals has no pages')
    assert broken == []
