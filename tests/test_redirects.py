"""The old addresses keep going to the right page, with a permanent redirect."""
import os

import pytest

import application
import utils.sectors

# One example, or more, of each rule of LEGACY_REDIRECTS
OLD_ADDRESSES = [
    ('/home', '/'),
    ('/home.html', '/'),
    ('/es/home', '/es'),
    ('/de/home.html', '/de'),
    ('/fr/home', '/fr'),
    ('/es/comparador-prevision-tiempo', '/es/comparador-pronostico-tiempo'),
    ('/comparador-pronostico-tiempo', '/es/comparador-pronostico-tiempo'),
    ('/bouldercast', '/weather-forecast-comparator'),
    ('/weather-comparator', '/weather-forecast-comparator'),
    ('/moes-valley', '/moe-s-valley'),
    ('/templates/zones/moes-valley.html', '/moe-s-valley'),
    ('/es/moes-valley', '/es/moe-s-valley'),
    ('/sectors/moes-valley/x', '/sectors/moe-s-valley/x'),
    ('/es/sectors/moes-valley/x', '/es/sectors/moe-s-valley/x'),
    ('/sectors/helsinki/nykio', '/sectors/hyvinkaa/nykio'),
    ('/es/sectors/helsinki/nykio', '/es/sectors/hyvinkaa/nykio'),
    ('/albarracin/sector/techos', '/sectors/albarracin/techos'),
    ('/albarracin.html', '/albarracin'),
    ('/templates/zones/albarracin.html', '/albarracin'),
    ('/templates/sectors/albarracin/techos.html', '/sectors/albarracin/techos'),
    ('/problems/albarracin/x.html', '/problems/albarracin/x'),
    ('/templates/countries/spain.html', '/countries/spain'),
]
for code in ('es', 'de', 'fr'):
    OLD_ADDRESSES += [
        (f'/countries/{code}/spain', f'/{code}/countries/spain'),
        (f'/states/{code}/aragon', f'/{code}/states/aragon'),
        (f'/templates/zones/{code}/albarracin.html', f'/{code}/albarracin'),
        (f'/{code}/problems/albarracin/x.html', f'/{code}/problems/albarracin/x'),
        (f'/templates/countries/{code}/spain.html', f'/{code}/countries/spain'),
        (f'/{code}/albarracin.html', f'/{code}/albarracin'),
    ]


@pytest.mark.parametrize('old, new', OLD_ADDRESSES)
def test_old_address(client, old, new):
    response = client.get(old)
    assert (response.status_code, response.location) == (301, new)


def test_every_rule_has_an_example():
    """A new rule needs its example in OLD_ADDRESSES (the ones of MERGED_SECTORS have their own test)."""
    merged = {pattern for language in application.utils.languages.LANGUAGES.values()
              for pattern, _ in application.merged_sector_redirects(language.prefix)}
    without = [pattern.pattern for pattern, _ in application.LEGACY_REDIRECTS
               if pattern.pattern not in merged and not any(pattern.match(old) for old, _ in OLD_ADDRESSES)]
    # these two have the same shape in every language and are tested in one of them
    assert [p for p in without if not p.startswith(('^/de', '^/fr'))] == []


def test_the_query_is_kept(client):
    assert client.get('/bouldercast?default=albarracin').location == '/weather-forecast-comparator?default=albarracin'


def test_never_to_another_site(client):
    for path in ('//example.com/x.html', '/%2Fexample.com.html', '/%5Cexample.com.html'):
        location = client.get(path).location or '/'
        assert location.startswith('/') and not location.startswith(('//', '/\\')), path


def test_merged_sectors(client):
    """Each old sector goes to one that exists, in every language with sector pages."""
    for zone, sectors in utils.sectors.MERGED_SECTORS.items():
        for old, new in sectors.items():
            assert os.path.isfile(f'templates/sectors/{zone}/{new}.html'), f'{zone}/{new} has no page'
            for prefix in ('', '/es'):
                response = client.get(f'{prefix}/sectors/{zone}/{old}')
                assert (response.status_code, response.location) == (301, f'{prefix}/sectors/{zone}/{new}')
