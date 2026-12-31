"""The numbers and medals of the Stats tab of the areas (utils/zone_stats.py)."""
from datetime import date

import utils.zone_stats

TODAY = date(2024, 12, 31)


def video(number, climber='ana', grade='7A', day='2024-01-01', views=10, sector='Unknown'):
    return {'name': f'P{number}', 'secure_slug': f'x/p{number}', 'id': str(number), 'climber': climber.title(),
            'climber_code': climber, 'grade_with_info': grade, 'date': day + 'T10:00:00Z', 'viewCount': str(views),
            'sector': sector, 'sector_code': sector.lower()}


def build(**areas):
    """{code: stats} of areas given as lists of videos, all of them in the same country."""
    return utils.zone_stats.build(
        {code: {'name': code, 'country': 'spain', 'altitude': 100} for code in areas},
        {code: {item['secure_slug']: item for item in videos} for code, videos in areas.items()}, TODAY)[0]


def medals(stats):
    return {medal['id']: medal for medal in stats['medals']}


def test_contributors_are_all_listed_and_ties_share_the_position():
    stats = build(a=[video(1), video(2), video(3, 'bea'), video(4, 'carl', views=99), video(5, 'unknown')])['a']
    assert [(row['code'], row['position'], row['videos']) for row in stats['contributors']] == [
        ('ana', 1, 2), ('carl', 2, 1), ('bea', 2, 1)]
    assert stats['people'] == 3 and stats['unknown_videos'] == 1


def test_sectors_come_from_the_videos():
    stats = build(a=[video(1, sector='Roof'), video(2, sector='Roof'), video(3, sector='Slab'), video(4)])['a']
    assert stats['sectors'] == 2
    assert [(row['name'], row['videos']) for row in stats['top_sectors']] == [('Roof', 2), ('Slab', 1)]


def test_grades_are_shown_in_the_scale_of_the_area():
    stats = build(a=[video(1, grade='V4'), video(2, grade='V6'), video(3, grade='7A'), video(4, grade='Unknown')],
                  b=[video(1, grade='6A'), video(2, grade='6B+')])
    assert [(bar['grade'], bar['videos']) for bar in stats['a']['grades']] == [('V4', 1), ('V5', 0), ('V6', 2)]
    assert stats['a']['converted'] == 1 and stats['a']['without_grade'] == 1
    assert [bar['grade'] for bar in stats['b']['grades']] == ['6A', '6A+', '6B', '6B+']


def test_a_row_of_grades_is_the_same_in_font_and_in_v():
    font = build(a=[video(n, grade=grade) for n, grade in enumerate(('6A', '6B', '6C', '7A', '7A+', '7B'))])['a']
    v = build(a=[video(n, grade=f'V{n}') for n in range(3, 9)])['a']
    assert medals(font)['ladder']['value'] == medals(v)['ladder']['value'] == 6
    assert font['run_range'] == ('6A', '7B') and v['run_range'] == ('V3', 'V8')


def test_medal_levels_records_and_podium():
    stats = build(a=[video(n) for n in range(80)], b=[video(n) for n in range(25)], c=[video(1)], d=[video(1)])
    assert medals(stats['a'])['videos']['level'] == 2 and medals(stats['a'])['videos']['record']
    assert medals(stats['b'])['videos']['level'] == 1 and not medals(stats['b'])['videos']['record']
    assert medals(stats['a'])['podium']['level'] == 3 and medals(stats['b'])['podium']['level'] == 2
    assert 'videos' not in medals(stats['c'])
    # in a country with few areas there is no podium
    assert 'podium' not in medals(build(a=[video(1)], b=[video(1)])['a'])


def test_growth_has_every_year_and_recent_only_the_last_twelve_months():
    stats = build(a=[video(1, day='2021-05-01'), video(2, day='2023-12-31'), video(3, day='2024-01-01')])['a']
    assert [(row['year'], row['total']) for row in stats['growth']] == [(2021, 1), (2022, 1), (2023, 2), (2024, 3)]
    assert stats['recent'] == 1


def test_areas_without_videos_have_no_stats():
    assert build(a=[video(1)], b=[]).keys() == {'a'}


def rankings(videos, countries):
    """The rankings of areas given as {code: number of videos} and {code: country}."""
    return utils.zone_stats.build(
        {code: {'name': code, 'country': countries[code]} for code in videos},
        {code: {str(n): video(n) for n in range(count)} for code, count in videos.items()}, TODAY)


def test_ranking_of_a_medal_has_every_area_that_won_it():
    _, found = rankings({'a': 30, 'b': 90, 'c': 30, 'd': 2}, dict.fromkeys('abcd', 'spain'))
    assert [(row['code'], row['position'], row['level'], row['record']) for row in found['videos']['rows']] == [
        ('b', 1, 2, True), ('a', 2, 1, False), ('c', 2, 1, False)]
    assert found['videos']['holders'] == [3, 1, 0]


def test_ranking_of_the_podium_goes_by_country():
    videos = {'a': 9, 'b': 8, 'c': 7, 'd': 6, 'e': 20, 'f': 2, 'g': 1, 'h': 1, 'alone': 50}
    _, found = rankings(videos, {**dict.fromkeys('abcd', 'spain'), **dict.fromkeys('efgh', 'italy'), 'alone': 'peru'})
    assert [(row['code'], row['position'], row['value']) for row in found['podium']['rows']] == [
        ('a', 1, 9), ('b', 2, 8), ('c', 3, 7), ('e', 1, 20), ('f', 2, 2), ('g', 3, 1), ('h', 3, 1)]


def test_panel_of_a_medal_has_the_first_areas_and_the_closest_ones():
    stats, _ = rankings({f'z{n}': 40 - n for n in range(12)}, {f'z{n}': 'spain' for n in range(12)})
    assert [row['code'] for row in medals(stats['z8'])['videos']['panel']] == [
        'z0', 'z1', 'z2', 'z3', 'z4', 'z6', 'z7', 'z8', 'z9', 'z10']
    assert [row['code'] for row in medals(stats['z0'])['podium']['panel']] == ['z0', 'z1', 'z2', 'z3', 'z4']
    assert medals(stats['z0'])['podium']['areas'] == 12
