"""The functions of utils/ with rules of their own: slugs, grades, languages, search and climber stats."""
import pytest

import utils.climber_stats as climber_stats
import utils.grades as grades
import utils.helpers as helpers
import utils.languages as languages
from utils import search_misses
from utils.search_typos import distance
from utils.site_search import SearchIndex, fold


# ---- From the description of a video to its address ----
DESCRIPTION = 'Name: {name}\nGrade: {grade}\nClimber: Ana Ruiz\nZone: {zone}\nSector: El Cañón\n#bouldering'


@pytest.mark.parametrize('name, grade, zone, slug', [
    ('Techo de la Ría', '7A+', 'Albarracín', 'albarracin/techo-de-la-ria-7a'),
    ("Moe's", 'V4-5 (sit)', "Moe's Valley", 'moe-s-valley/moe-s-v4-5-sit'),
    ('100% / 2', '6c', 'La Pedriza', 'la-pedriza/100-2-6c'),
    ('Ōkami', '二段', 'Mizugaki', 'mizugaki/okami-er-duan'),
])
def test_address_of_a_video(name, grade, zone, slug):
    info = helpers.ExtractInfoFromDescription(f'{name}, {grade}. {zone}', DESCRIPTION.format(
        name=name, grade=grade, zone=zone))
    assert info['secure_slug'] == slug
    assert (info['name'], info['grade'], info['grade_with_info']) == (name, grade.split(' ')[0], grade)
    assert (info['sector_code'], info['climber_code'], info['boulder_code']) == ('el-canon', 'ana-ruiz', 'unknown')


def test_video_without_name_in_the_description():
    info = helpers.ExtractInfoFromDescription('Techo, 7a. Albarracín', 'Grade: 7a\r\nZone: Albarracín\r\n')
    assert (info['name'], info['secure_slug'], info['climber']) == ('Techo', 'albarracin/techo-7a', 'Unknown')


def test_name_and_grade_of_the_title():
    info = {'zone_code': 'albarracin', 'climber': 'Ana', 'name': 'Another'}
    found = helpers.videoInfoFromTitle('One, two, 7a (sit). Albarracín', info)
    assert (found['name'], found['grade'], found['grade_with_info']) == ('One, two', '7a', '7a (sit)')
    assert (found['secure_slug'], found['climber']) == ('albarracin/one-two-7a-sit', 'Ana')
    assert helpers.videoInfoFromTitle('Best problems of the year', info) is None


# ---- Grades ----
@pytest.mark.parametrize('written, shown', [
    ('7a+', '7A+'), ('v4-5', 'V4-5'), ('7c+/8a', '7C+/8A'), ('3級 (6a)', '3級 (6A)'), ('Unknown', 'Unknown'),
    (None, ''), (' 6b ', '6B'), ('project', 'project'),
])
def test_grade_as_shown(written, shown):
    assert grades.format_grade(written) == shown


@pytest.mark.parametrize('written, font', [
    ('7a+', '7A+'), ('7c+/8a', '7C+'), ('V6', '7A'), ('V7', '7A+'), ('V8', '7B'), ('v4-5', '6B'), ('VB', '4'), ('5c', '5+'), ('6', '6A'), ('2+', '3'),
    ('9a+', '9A'), ('二段', '7B+'), ('1/2級', '6C'), ('3級 (6A)', '6A'), ('初段', '7A+'),
])
def test_grade_on_the_scale(written, font):
    assert grades.FONT_SCALE[grades.grade_index(written)] == font


@pytest.mark.parametrize('written', [None, '', 'Unknown', 'project', 'V101/12', 'B2'])
def test_grade_without_a_place_on_the_scale(written):
    assert grades.grade_index(written) is None


def test_each_scale_counts_only_its_grades():
    assert (grades.font_step('V6'), grades.v_step('7A'), grades.japanese_step('7A')) == (None, None, None)
    assert grades.V_SCALE[grades.v_step('v6-7')] == 'V6'
    assert grades.JAPANESE_SCALE[grades.japanese_step('三段 (7c+)')] == '3 dan'


# ---- Languages ----
@pytest.mark.parametrize('path, code, without', [
    ('/', 'en', '/'), ('/albarracin', 'en', '/albarracin'), ('/es', 'es', '/'), ('/es/albarracin', 'es', '/albarracin'),
    ('/de/countries/spain', 'de', '/countries/spain'), ('/fr', 'fr', '/'),
    # areas whose code starts like a language
    ('/essen', 'en', '/essen'), ('/fr-area', 'en', '/fr-area'),
])
def test_language_of_an_address(path, code, without):
    assert languages.from_path(path) == code
    assert languages.without_prefix(path) == without


def test_text_of_the_database_in_a_language():
    assert languages.stored_value(['Spain', 'España', 'Spanien', 'Espagne'], 'de') == 'Spanien'
    # English when there is no translation
    assert languages.stored_value(['Spain', 'España'], 'fr') == 'Spain'
    assert languages.stored_value(['Spain', '', 'Spanien'], 'es') == 'Spain'
    assert languages.stored_value('Spain', 'es') == 'Spain'
    assert languages.stored_value(None, 'es') == ''


def test_addresses_of_a_page_in_each_language():
    paths = languages.page_paths('/albarracin')
    assert (paths['en'], paths['es'], paths['de'], paths['fr']) == (
        '/albarracin', '/es/albarracin', '/de/albarracin', '/fr/albarracin')
    assert set(languages.page_paths('/problems/x', detail=True)) == {
        code for code, language in languages.LANGUAGES.items() if language.detail_pages}
    assert languages.alternates(paths)[-1] == ('x-default', '/albarracin')


def test_translation_of_an_older_english_text():
    saved = {'overview': ['Old text', 'Texto viejo']}
    saved['overview_sources'] = languages.overview_sources({}, saved['overview'])
    assert languages.outdated_overviews(saved) == []
    changed = ['New text', 'Texto viejo']
    sources = languages.overview_sources(saved, changed)
    assert languages.outdated_overviews({'overview': changed, 'overview_sources': sources}) == ['es']
    sources = languages.overview_sources(saved, changed, reviewed=['es'])
    assert languages.outdated_overviews({'overview': changed, 'overview_sources': sources}) == []


# ---- Search ----
@pytest.fixture(scope='module')
def index():
    def problem(zone, name, grade, sector, views):
        return {'name': name, 'grade': grade, 'sector': sector, 'viewCount': views,
                'secure_slug': f'{zone}/{name.lower()}'}
    return SearchIndex(
        {'albarracin': {'name': 'Albarracín', 'country': 'spain', 'state': 'aragon'},
         'la-pedriza': {'name': 'La Pedriza', 'country': 'spain',
                        'overview': ['Granite <b>near Madrid</b>. Techno music is not allowed.', 'Granito']},
         'brione': {'name': 'Brione', 'country': 'switzerland'}},
        {'spain': {'name': ['Spain', 'España'], 'states': {'aragon': {'name': ['Aragon', 'Aragón']}, 'murcia': {'name': 'Murcia'}}}, 'switzerland': {'name': ['Switzerland', 'Suiza']}, 'chile': {'name': 'Chile'}},
        {'albarracin': {'1': problem('albarracin', 'Techo', '7a', 'Techos', '5'),
                        '2': problem('albarracin', 'Techo Dos', 'V10', 'Techos', '900'),
                        '3': {'name': 'Without address'}},
         'la-pedriza': {'1': {**problem('la-pedriza', 'Charlotte', '6b', 'Unknown', None), 'climber': 'Núria Cases'}},
         'brione': {'1': problem('brione', 'Techo', '8a', '', '50')}},
    )


def found(results, kind='problems'):
    return [item['url'] for item in results[kind]]


def test_search_ignores_accents_and_capitals(index):
    assert fold("Clot d'en Gōda!") == 'clot d en goda'
    assert found(index.search('ALBARRACIN'), 'areas') == ['/albarracin']
    assert found(index.search('albarracín techos'), 'sectors') == ['/sectors/albarracin/techos']


def test_search_with_words_of_the_problem_and_its_area(index):
    assert found(index.search('pedriza charlotte')) == ['/problems/la-pedriza/charlotte']
    assert found(index.search('brione charlotte')) == []


def test_search_order(index):
    """The exact name first, and then the most watched."""
    assert found(index.search('techo')) == [
        '/problems/brione/techo', '/problems/albarracin/techo', '/problems/albarracin/techo dos']


def test_search_filters(index):
    assert found(index.search('techo', country='switzerland')) == ['/problems/brione/techo']
    scale = grades.FONT_SCALE
    assert found(index.search(grade_range=(scale.index('7C+'), scale.index('8A')))) == [
        '/problems/albarracin/techo dos', '/problems/brione/techo']
    assert index.country_codes == ['spain', 'switzerland']


def test_search_without_results(index):
    assert not any(index.search('nothing like this').values())
    assert not any(index.search('  ').values())
    assert index.suggestions('charlote')[0][1]['name'] == 'Charlotte'


def test_search_of_countries_regions_and_climbers(index):
    assert found(index.search('españa'), 'places') == ['/countries/spain']
    assert found(index.search('aragón'), 'places') == ['/states/aragon']
    assert found(index.search('nuria cases'), 'climbers') == ['/contributors/nuria-cases']
    # a region without areas has no page, and a country is not one of the problems of its areas
    assert not any(index.search('murcia').values())
    assert found(index.search('spain')) == []
    assert found(index.search('techo switzerland')) == ['/problems/brione/techo']


def test_search_of_a_place_of_a_description(index):
    assert found(index.search('madrid'), 'mentions') == ['/la-pedriza']
    # the first word of a sentence is not a name, nor is a word without capital letter
    assert not index.search('techno')['mentions'] and not index.search('music')['mentions']


@pytest.mark.parametrize('written, kind, url', [
    ('albaraccin', 'areas', '/albarracin'),
    ('albarasin', None, None),  # too different: only suggested
    ('lapedriza', 'areas', '/la-pedriza'),
    ('la pedrza', 'areas', '/la-pedriza'),
    ('pedriza charlote', 'problems', '/problems/la-pedriza/charlotte'),
    ('albarracin boulder', 'areas', '/albarracin'),
])
def test_search_with_mistakes(index, written, kind, url):
    results = index.search(written)
    if kind is None:
        assert not any(results.values())
        assert index.suggestions(written)[0][1]['url'] == '/albarracin'
    else:
        assert results.order[0] == kind and url in found(results, kind)
        assert results.similar == ('boulder' not in written)


def test_search_with_mistakes_respects_the_filters(index):
    # it exists in another country: another name is not offered as if it did not
    assert not any(index.search('albarracin', country='switzerland').values())


def test_distance_between_words():
    assert distance('siurana', 'suirana', 2) == 1
    assert distance('boquet', 'bouquet', 2) == 1
    assert distance('boquet', 'brione', 2) == 3


# ---- Searches without results ----
def test_searches_without_results_are_counted(monkeypatch):
    data = {}
    monkeypatch.setattr(search_misses.utils.database, 'getValue', lambda path: data.get(path) or (
        {k.split('/')[1]: v for k, v in data.items()} if path == search_misses.PATH else None))
    monkeypatch.setattr(search_misses.utils.database, 'setValue', data.__setitem__)
    for query in ('Guadalest', 'guadalest ', 'Swanage'):
        search_misses.record(query, 'Mozilla/5.0').result(timeout=5)
    assert [(m['query'], m['count']) for m in search_misses.get_all()] == [('Guadalest', 2), ('Swanage', 1)]


@pytest.mark.parametrize('query, agent', [
    ('guadalest', 'Googlebot/2.1'), ('guadalest', ''), ('me@example.com', 'Mozilla'), ('+34 600 123 456', 'Mozilla'),
    ('www.example', 'Mozilla'), ('ab', 'Mozilla'), ('x' * 61, 'Mozilla')])
def test_searches_that_are_not_kept(query, agent):
    assert search_misses.key_of(query, agent) is None


# ---- Climber stats ----
def test_time_between_two_videos():
    parts = lambda first, last: climber_stats.time_parts(climber_stats.time_between(first, last))
    assert parts('2018-05-31T10:00:00Z', '2020-06-01T00:00:00Z') == (2, 0, 1)
    assert parts('2023-01-31', '2023-02-28') == (0, 0, 28)
    assert parts('2023-02-28', '2024-02-28') == (1, 0, 0)


def test_instagram_link_as_a_name():
    assert climber_stats.contributor_display_name('https://www.instagram.com/ana.ruiz/?hl=es') == '@ana.ruiz'
    assert climber_stats.contributor_display_name('Ana Ruiz') == 'Ana Ruiz'


def test_climber_stats():
    def video(number, zone, grade, date, views):
        return {'name': f'Problem {number}', 'secure_slug': f'{zone}/{number}', 'zone': zone.title(), 'zone_code': zone,
                'grade_with_info': grade, 'date': date + 'T10:00:00Z', 'viewCount': views}
    contributors = {
        'ana': {'name': 'Ana', 'videos': {'1': video(1, 'albarracin', '6A', '2024-01-05', '10'),
                                          '2': video(2, 'albarracin', '6A+', '2024-02-05', '2000'),
                                          '3': video(3, 'brione', '7A', '2024-03-05', '30')}},
        'bea': {'name': 'Bea', 'videos': {'4': video(4, 'albarracin', 'V11', '2023-01-05', '40')}},
        'unknown': {'name': 'Unknown', 'videos': {'5': video(5, 'brione', '9A', '2020-01-05', '50')}},
        'nobody': {'name': 'Nobody', 'videos': {}},
    }
    climbers, rankings = climber_stats.build(
        contributors, {'albarracin': {'country': 'spain', 'rock_type': 'sand'}, 'brione': {'country': 'switzerland'}},
        {'spain': {'name': ['Spain']}, 'switzerland': {'name': ['Switzerland']}}, {'sand': 'Sandstone'})

    assert set(climbers) == {'ana', 'bea', 'unknown'}
    ana = climbers['ana']
    assert (ana['videos'], ana['areas'], ana['countries'], ana['views']) == (3, 2, 2, 2040)
    assert (ana['home'], ana['hardest']['name'], ana['most_viewed']['name']) == ('Albarracin', 'Problem 3', 'Problem 2')
    assert ana['since'] == [2024, 1]
    assert ana['ladder_ranges']['ladder'] == ('6A', '6A+')
    medals = {medal['id']: medal for medal in ana['medals']}
    assert {medal: medals[medal]['level'] for medal in ('views', 'streak', 'grade')} == {'views': 1, 'streak': 1, 'grade': 1}
    # Bea has the first video of Albarracín
    assert [(medal['id'], medal['value']) for medal in climbers['bea']['medals'] if medal['id'] == 'first'] == [('first', 1)]
    # a video of an unknown climber counts for nobody
    assert climbers['unknown']['medals'] == []
    assert all(row['code'] != 'unknown' for ranking in rankings.values() for row in ranking['rows'])
    assert [row['code'] for row in rankings['grade_v']['rows']] == ['bea']
