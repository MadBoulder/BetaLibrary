"""
The page generators, with invented data and in a temporary folder.

The names come from YouTube and Firebase: whatever they have inside, the pages must work and show it as
a text. The generated pages are also asked to Flask, that reads them again as Jinja templates.
"""
import os
import shutil
from pathlib import Path
from xml.etree import ElementTree

import pytest
from bs4 import BeautifulSoup
from jinja2 import FileSystemLoader
from jinja2.utils import htmlsafe_json_dumps
from markupsafe import escape
from slugify import slugify

import application
import check_update
import generate_boulder_pages
import generate_contributor_pages
import generate_country_pages
import generate_maps
import generate_pages
import utils.zone_stats
import generate_problem_pages
import generate_sector_pages
import sitemap_generator
import utils.MadBoulderDatabase
import utils.site_search
from conftest import ROOT, database
from utils.page_environment import PageEnvironment, escape_map_name

# HTML, the three openings of Jinja, the end of a quote and of a JavaScript text, and a brace at the end
NASTY = '''<script>alert(1)</script> {{ 42*42 }} {% endif %} {# "q" 'a' `b` ${c} \\ &lt; </title> {'''
KINDS = ('Problem', 'Climber', 'Zone', 'Sector', 'Boulder')


def invented_data(names):
    zone_code = slugify(names['Zone'])
    videos, contributor = {}, {}
    for number in range(4):
        name = f'{number} {names["Problem"]}'
        partial_slug = slugify(name) + '-7a'
        video = {
            'title': f'{name}, 7a. {names["Zone"]}', 'id': f'video{number}', 'date': f'2024-0{number + 1}-01T10:00:00Z',
            'viewCount': '1500', 'name': name, 'grade': '7a', 'grade_with_info': '7a', 'climber': names['Climber'],
            'zone': names['Zone'], 'sector': names['Sector'], 'boulder': names['Boulder'], 'isShort': False,
            'zone_code': zone_code, 'partial_slug': partial_slug, 'secure_slug': f'{zone_code}/{partial_slug}',
            'sector_code': slugify(names['Sector']), 'climber_code': slugify(names['Climber']),
            'boulder_code': slugify(names['Boulder']),
        }
        videos[partial_slug] = video
        contributor[video['secure_slug'].replace('/', '___')] = video
    return {
        'area_data': {zone_code: {
            'name': names['Zone'], 'latitude': 40.1, 'longitude': -1.4, 'zoom': 15, 'altitude': 100, 'country': 'spain',
            'state': 'aragon', 'rock_type': 'sand', 'overview': ['<b>Good</b> sandstone.<br>'] * 4,
            'guides': [{'name': names['Zone'], 'link': 'https://amzn.to/x', 'thumbnail': 'https://example.com/x.jpg'}],
        }},
        'country_data': {'spain': {'code': 'es',
            'name': ['Spain', 'España', 'Spanien', 'Espagne'], 'overview': ['A <b>sunny</b> country.'] * 4,
            'states': {'aragon': {'name': ['Aragon', 'Aragón', 'Aragonien', 'Aragon'], 'overview': ['<b>Dry</b> air.<br><br>See <a href="/x">the blog</a>.'] * 4,
                                  'meta_description': ['Own description'] * 3, 'main_areas': [zone_code, 'gone']}},
        }},
        'problem_data': {'items': {zone_code: videos}},
        'playlist_data': {'items': {zone_code: {
            'title': names['Zone'], 'zone_code': zone_code, 'video_count': 4, 'thumbnails': {
                size: 'https://i.ytimg.com/x.jpg' for size in ('default', 'medium', 'high', 'standard', 'maxres')}}}},
        'contributors': {slugify(names['Climber']): {'name': names['Climber'], 'videos': contributor, 'view_count': 6000}},
        'boulder_data': {zone_code: {slugify(names['Boulder']): {
            'name': names['Boulder'], 'coordinates': {'latitude': 40.1, 'longitude': -1.4}}}},
        'video_count': 4,
        'contributor_count': 1,
    }


def forget_what_was_read():
    for function in vars(utils.MadBoulderDatabase).values():
        if hasattr(function, 'cache_clear'):
            function.cache_clear()
    with application.app.app_context():
        application.cache.clear()
    application.app.jinja_env.cache.clear()
    utils.site_search._state = None


@pytest.fixture(scope='module')
def site(tmp_path_factory):
    """site(names): generate the pages of an invented zone; returns their folder. The generators delete
    the pages that they find, so they must never run in the repository."""
    folder = tmp_path_factory.mktemp('site')
    generated = list(check_update.MAX_LOST_PAGES)
    shutil.copytree(ROOT / 'templates', folder / 'templates', ignore=lambda path, names: (
        generated if Path(path) == ROOT / 'templates' else []))
    for name in generated:
        (folder / 'templates' / name).mkdir()
    for path in ('translations', 'static/images/marker'):
        (folder / path).parent.mkdir(parents=True, exist_ok=True)
        if (ROOT / path).is_dir():
            shutil.copytree(ROOT / path, folder / path)
        else:
            shutil.copy(ROOT / path, folder / path)

    data, loader = database.data, application.app.jinja_loader
    os.chdir(folder)
    application.app.jinja_loader = FileSystemLoader(str(folder / 'templates'))

    def generate(names):
        database.data = invented_data(names)
        forget_what_was_read()
        for generator in (generate_pages, generate_problem_pages, generate_sector_pages, generate_boulder_pages,
                          generate_contributor_pages, generate_country_pages, generate_maps):
            generator.main()
        return folder

    yield generate
    os.chdir(ROOT)
    database.data, application.app.jinja_loader = data, loader
    forget_what_was_read()


NAMES = {
    'normal': {kind: f"{kind} d'Aragó & Co" for kind in KINDS},
    'nasty': {kind: f'{kind} {NASTY}' for kind in KINDS},
}


@pytest.fixture(scope='module', params=NAMES)
def generated(request, site):
    names = NAMES[request.param]
    return names, site(names)


def addresses(names):
    zone, sector = slugify(names['Zone']), slugify(names['Sector'])
    problem = slugify('0 ' + names['Problem']) + '-7a'
    return {
        'zones': [f'{prefix}/{zone}' for prefix in ('', '/es', '/de', '/fr')],
        'countries': [f'{prefix}/countries/spain' for prefix in ('', '/es', '/de', '/fr')],
        'states': [f'{prefix}/states/aragon' for prefix in ('', '/es', '/de', '/fr')],
        'problems': [f'{prefix}/problems/{zone}/{problem}' for prefix in ('', '/es')],
        'sectors': [f'{prefix}/sectors/{zone}/{sector}' for prefix in ('', '/es')],
        'boulders': [f'/boulders/{zone}/{slugify(names["Boulder"])}'],
        'contributors': [f'/contributors/{slugify(names["Climber"])}', '/contributors/contributors-list', '/medals/views'],
        'lists': ['/bouldering-areas-list'],
    }


# The name that must be readable in the visible text of each kind of page
SHOWN = {'zones': 'Zone', 'countries': 'Zone', 'states': 'Zone', 'problems': 'Problem', 'sectors': 'Sector',
         'boulders': 'Problem', 'contributors': 'Climber', 'lists': 'Zone'}


@pytest.mark.parametrize('kind', SHOWN)
def test_generated_pages_work(client, generated, kind):
    names, _ = generated
    for path in addresses(names)[kind]:
        response = client.get(path)
        assert response.status_code == 200, path
        html = response.get_data(as_text=True)
        assert html.rstrip().endswith('</html>')
        soup = BeautifulSoup(html, 'html.parser')
        assert not [script for script in soup.find_all('script') if script.text.strip() == 'alert(1)'], path
        assert '1764' not in html, f'{path}: Jinja has run the name'
        assert ' '.join(names[SHOWN[kind]].split()) in ' '.join(soup.body.get_text(' ').split()), path
        # a quote in a name would add attributes that do not exist
        assert not [tag.name for tag in soup.find_all(True) if 'q"' in tag.attrs or 'q&quot;' in tag.attrs], path


def test_text_of_a_region_with_main_areas(client, generated):
    """It is shown whole, with its links and the main areas that exist; the description, in its language."""
    names, _ = generated
    for prefix, description in (('', 'Own description'), ('/de', 'Own description'), ('/fr', None)):
        soup = BeautifulSoup(client.get(f'{prefix}/states/aragon').data, 'html.parser')
        intro = soup.select_one('.region-intro')
        assert intro.find('b', string='Dry') and len(intro.find_all('p')) == 3
        assert [link['href'] for link in intro.find_all('a')] == ['/x', f'{prefix}/{slugify(names["Zone"])}']
        content = soup.find('meta', attrs={'name': 'description'})['content']
        assert content == description if description else 'Own description' not in content


def test_overviews_keep_their_html(client, generated):
    names, _ = generated
    soup = BeautifulSoup(client.get('/' + slugify(names['Zone'])).data, 'html.parser')
    assert soup.find('b', string='Good')
    assert BeautifulSoup(client.get('/countries/spain').data, 'html.parser').find('b', string='sunny')


def test_map_of_a_boulder_has_its_name(client, generated):
    names, _ = generated
    html = client.get(addresses(names)['boulders'][0]).get_data(as_text=True)
    popup = next(line for line in html.splitlines() if 'bindPopup' in line)
    assert 'Boulder' in popup.split('Boulder Location')[0], popup


def test_generated_pages_pass_the_safety_check(generated):
    _, folder = generated
    pages = check_update.generated_pages(check_update.Folder(str(folder)))
    assert all(pages.values())
    for path in (path for paths in pages.values() for path in paths):
        assert check_update.page_error(path, (folder / path).read_bytes()) is None, path


def test_maps(generated):
    names, folder = generated
    for name in (slugify(names['Zone']), 'world'):
        html = (folder / f'templates/maps/{name}.html').read_text(encoding='utf-8')
        assert names['Zone'].split()[0] in html
        # nothing of the name can close the JavaScript text it is in, nor open a tag
        assert '<script>alert' not in html and '`b`' not in html and '${c}' not in html


@pytest.mark.parametrize('name', ["Zone d'Aragó & Co", 'L&M', '二段 {x}', '100% (sit)', 'a/b $5'])
def test_normal_names_are_written_as_they_are(name):
    """Escaping must not change the pages of the names that have nothing special."""
    page = PageEnvironment().from_string('{{ name }} {{ name|e }} {{ name|tojson }}').render(name=name)
    assert page == f'{name} {escape(name)} {htmlsafe_json_dumps(name)}'
    assert escape_map_name(name) == name


def test_sitemap(tmp_path, monkeypatch):
    monkeypatch.setattr(sitemap_generator, 'ROOT_DIR', str(tmp_path))
    pages = {
        'good.html': '<link rel="canonical" href="https://www.madboulder.org/a?b=1&amp;c=2">',
        'hidden.html': '<meta name="robots" content="noindex"><link rel="canonical" href="https://www.madboulder.org/h">',
        'without.html': '<title>Nothing</title>',
    }
    for name, head in pages.items():
        (tmp_path / name).write_text(f'<html><head>{head}</head><body></body></html>', encoding='utf-8')
    sitemap = tmp_path / 'sitemap-test.xml'
    latest = sitemap_generator.create_sitemap(
        str(sitemap), [str(tmp_path / name) for name in pages], lastmods={'good.html': '2024-05-01'})
    assert latest == '2024-05-01'
    assert check_update.sitemap_urls(sitemap.read_bytes()) == ['https://www.madboulder.org/a?b=1&c=2']
    assert [node.text for node in ElementTree.parse(sitemap).iter(check_update.SITEMAP_TAG + 'lastmod')] == ['2024-05-01']


@pytest.mark.parametrize('language', ['en', 'es', 'de', 'fr'])
def test_medals_of_the_areas(client, generated, language):
    """Every medal has its page, in the language of the visitor, and the list links to all of them."""
    headers = {'Accept-Language': language}
    soup = BeautifulSoup(client.get('/area-medals', headers=headers).data, 'html.parser')
    assert soup.html['lang'] == language
    links = [link['href'] for link in soup.select('.mb-medals a')]
    assert links == [f'/area-medals/{medal}' for medal in utils.zone_stats.MEDALS]
    for link in links:
        response = client.get(link, headers=headers)
        assert response.status_code == 200, link
        assert '1764' not in response.get_data(as_text=True), link
    assert client.get('/area-medals/no-such-medal').status_code == 404
