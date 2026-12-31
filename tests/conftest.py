"""
Shared by all the tests. They need neither network nor secrets: everything outside is invented
(tests/fakes.py). The pages are the ones of the repository, the same ones that are published.
"""
import json
import os
import socket
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
# the site opens its files with paths relative to the root of the repository
os.chdir(ROOT)

import fakes  # noqa: E402

ZONE = 'albarracin'
CLIMBER_UID = 'climber-1'


def _repository_data():
    """The areas and countries of the repository (from the file of the areas map) and a few videos."""
    with open('static/data/areas.geojson', encoding='utf-8') as file:
        geojson = json.load(file)
    areas = {}
    for feature in geojson['features']:
        place = feature['properties']
        longitude, latitude = feature['geometry']['coordinates']
        areas[place['code']] = {
            'name': place['name'], 'country': place['country'], 'rock_type': place['rock'],
            'latitude': latitude, 'longitude': longitude, 'altitude': 100,
        }
    areas[ZONE]['guides'] = [{'name': 'Test guidebook', 'link': ['https://amzn.to/en', 'https://amzn.to/es'],
                              'thumbnail': 'https://example.com/cover.jpg'}]
    videos = {}
    for page in sorted(Path('templates/problems', ZONE).glob('*.html'))[:20]:
        videos[page.stem] = {
            'name': page.stem.replace('-', ' ').title(), 'zone': areas[ZONE]['name'], 'zone_code': ZONE,
            'sector': 'Techos', 'grade': '7A', 'viewCount': '10', 'secure_slug': f'{ZONE}/{page.stem}',
        }
    return {
        'area_data': areas,
        'country_data': {code: {'name': names} for code, names in geojson['countries'].items()},
        'problem_data': {'items': {ZONE: videos}},
        'playlist_data': {'items': {}},
    }


database = fakes.install(_repository_data())
import application  # noqa: E402

application.app.testing = True
application.limiter.enabled = False


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(self, address):
        raise RuntimeError(f'A test tried to connect to {address}')
    monkeypatch.setattr(socket.socket, 'connect', refuse)


@pytest.fixture
def client():
    return application.app.test_client()


@pytest.fixture
def log_in(client):
    """log_in(is_admin=False): open the session of an invented user."""
    def start(is_admin=False):
        with client.session_transaction() as session:
            session['uid'] = CLIMBER_UID
            session['is_admin'] = is_admin
        return client
    return start


@pytest.fixture
def first_page():
    """first_page('sectors'): address of a published page of the test zone, whichever it is today."""
    return lambda kind: f'/{kind}/{ZONE}/{sorted(Path("templates", kind, ZONE).glob("*.html"))[0].stem}'
