"""The main pages answer in every language, with the right language, addresses and cache."""
import pytest

import application
from bs4 import BeautifulSoup

import utils.languages
from conftest import ZONE

SITE = 'https://www.madboulder.org'
LANGUAGES = list(utils.languages.LANGUAGES)
# English address of the pages with one address per language
TRANSLATED_PAGES = ['/', f'/{ZONE}', '/countries/spain', '/states/aragon']
# Pages with a single address: their language depends on the visitor
SINGLE_PAGES = ['/bouldering-areas-list', '/guidebooks', '/contributors/contributors-list', '/medals',
                '/area-problem-finder?search_query=albarracin', '/bouldering-areas-map']


def address(path, language):
    return utils.languages.page_paths(path)[language].rstrip('/') or '/'


def translated_addresses():
    pages = [(address(path, language), language) for path in TRANSLATED_PAGES for language in LANGUAGES]
    return pages + [(utils.languages.get(language).weather_path, language) for language in LANGUAGES]


def head(response):
    return BeautifulSoup(response.get_data(as_text=True).split('</head>')[0], 'html.parser')


def alternates(soup):
    return {link['hreflang']: link['href'] for link in soup.find_all('link', rel='alternate') if link.get('hreflang')}


def check_language_and_links(client, path, language, languages):
    response = client.get(path)
    assert response.status_code == 200
    soup = head(response)
    assert soup.html['lang'] == language
    assert soup.title.text.strip()
    assert soup.find('link', rel='canonical')['href'].rstrip('/') == (SITE + path).rstrip('/')
    links = alternates(soup)
    assert set(links) == {*languages, 'x-default'}
    assert links[language].rstrip('/') == (SITE + path).rstrip('/')
    assert links['x-default'] == links['en']
    return links


def test_the_site_is_in_the_four_languages():
    assert {'en', 'es', 'de', 'fr'} <= set(LANGUAGES)


@pytest.mark.parametrize('path, language', translated_addresses())
def test_translated_page(client, path, language):
    links = check_language_and_links(client, path, language, LANGUAGES)
    # the other languages exist and point to the same group of pages
    for code, link in links.items():
        other = client.get(link.removeprefix(SITE) or '/')
        assert other.status_code == 200, link
        assert alternates(head(other)) == links


@pytest.mark.parametrize('kind', ['problems', 'sectors'])
@pytest.mark.parametrize('language', [code for code, lang in utils.languages.LANGUAGES.items() if lang.detail_pages])
def test_problem_and_sector_pages(client, first_page, kind, language):
    detail = [code for code, lang in utils.languages.LANGUAGES.items() if lang.detail_pages]
    path = utils.languages.get(language).detail_prefix + first_page(kind)
    check_language_and_links(client, path, language, detail)


@pytest.mark.parametrize('language', LANGUAGES)
@pytest.mark.parametrize('path', SINGLE_PAGES)
def test_page_with_a_single_address(client, path, language):
    response = client.get(path, headers={'Accept-Language': language})
    assert response.status_code == 200
    assert head(response).html['lang'] == language


@pytest.mark.parametrize('path', [
    '/no-such-page', '/es/no-such-page', '/de/no-such-page', '/fr/no-such-page', f'/problems/{ZONE}/no-such-problem',
    f'/es/problems/{ZONE}/no-such-problem', f'/sectors/{ZONE}/no-such-sector', '/boulders/no/no',
    '/countries/no-such-country', '/de/countries/no-such-country', '/states/no-such-region',
    '/contributors/no-such-contributor', '/medals/no-such-medal', '/maps/no-such-map', '/no/such/page/at/all',
])
def test_unknown_page(client, path):
    assert client.get(path).status_code == 404


@pytest.mark.parametrize('path, language', translated_addresses())
def test_the_address_decides_the_language(client, path, language):
    """Whatever the browser asks for or the visitor chose before."""
    other = 'fr' if language != 'fr' else 'es'
    with client.session_transaction() as session:
        session['language'] = other
    response = client.get(path, headers={'Accept-Language': other})
    assert head(response).html['lang'] == language


@pytest.mark.parametrize('path, language', translated_addresses())
def test_cloudflare_keeps_the_page_of_a_visitor_without_session(client, path, language):
    cache = client.get(path).cache_control
    assert cache.public and not cache.private and not cache.no_store
    assert int(cache.s_maxage) > 0


def test_cloudflare_keeps_problem_and_sector_pages(client, first_page):
    for kind in ('problems', 'sectors'):
        cache = client.get(first_page(kind)).cache_control
        assert cache.public and int(cache.s_maxage) > 0


def test_nobody_else_gets_the_page_of_a_logged_in_visitor(client, log_in, first_page):
    log_in()
    for path in [path for path, _ in translated_addresses()] + [first_page('problems'), first_page('sectors')]:
        cache = client.get(path).cache_control
        assert cache.private and not cache.public and not cache.s_maxage, path


@pytest.mark.parametrize('path', SINGLE_PAGES)
def test_pages_that_depend_on_the_visitor_are_not_shared(client, path):
    cache = client.get(path).cache_control
    assert not cache.public and not cache.s_maxage


def test_not_found_is_not_kept(client):
    assert not client.get('/no-such-page').cache_control.public


def test_static_files_are_kept(client):
    assert client.get('/static/css/layout.css').cache_control.public


@pytest.mark.parametrize('path', ['/sitemap.xml', '/sitemap-problems-es.xml'])
def test_sitemap(client, path):
    response = client.get(path)
    assert (response.status_code, response.mimetype) == (200, 'application/xml')


@pytest.mark.parametrize('path', ['/sitemap-nothing.xml', '/sitemapnothing.xml', '/nothing.xml', '/sitemap-..xml'])
def test_unknown_sitemap(client, path):
    assert client.get(path).status_code == 404


# ---- Search ----
def test_search_page_with_a_mistake(client):
    page = client.get('/area-problem-finder?search_query=albaracin').get_data(as_text=True)
    assert 'href="/albarracin"' in page


def test_live_results(client):
    answer = client.get('/search-api?lang=es&query=albarracin').get_json()
    assert answer['groups'][0]['kind'] == 'areas'
    assert answer['groups'][0]['items'][0]['url'] == '/es/albarracin'
    # for the pages that were kept with the previous menu
    assert answer['areas'][0][0] == 'albarracin'


def test_addresses_of_the_results(client):
    """Every type of result links to a page that exists, in the language of the page."""
    with application.app.test_request_context('/es/albarracin'):
        assert application.page_url('/countries/spain') == '/es/countries/spain'
        assert application.page_url('/states/aragon') == '/es/states/aragon'
        assert application.page_url('/contributors/nuria-cases') == '/contributors/nuria-cases'
    for path in ('/es/countries/spain', '/es/states/aragon', '/contributors/nuria-cases'):
        assert client.get(path).status_code == 200


def test_live_suggestions(client):
    answer = client.get('/search-api?lang=en&query=albarasin').get_json()
    assert not answer['groups'] and answer['suggestions'][0]['url'] == '/albarracin'


def test_popular_areas(client):
    response = client.get('/search-api/popular?lang=fr')
    assert response.get_json()['items'][0]['url'] == '/fr/albarracin'
    assert response.cache_control.public


def test_admin_page_of_searches_without_results(log_in, monkeypatch):
    monkeypatch.setattr(application, 'is_current_admin', lambda uid: True)
    monkeypatch.setattr(application.utils.search_misses, 'get_all',
                        lambda: [{'query': 'Guadalest', 'count': 3, 'last': '2026-12-31'}])
    page = log_in(is_admin=True).get('/settings/admin/missing-searches')
    assert page.status_code == 200 and 'Guadalest' in page.get_data(as_text=True)
