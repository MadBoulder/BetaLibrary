"""The cards of the Sectors tab of the areas (utils/sector_cards.py)."""
import utils.problem_list
import utils.sector_cards
import utils.zone_helpers


def build(*problems):
    """Cards of an area whose problems are (sector, grade, views)."""
    videos = {str(n): {
        'name': f'P{n}', 'secure_slug': f'x/p{n}', 'id': f'video{n}', 'grade': grade, 'grade_with_info': grade,
        'sector': sector, 'viewCount': str(views),
    } for n, (sector, grade, views) in enumerate(problems)}
    return utils.sector_cards.build(
        utils.problem_list.build_rows(videos.values()), utils.zone_helpers.getSectors(videos))


def test_order_photo_and_grades():
    result = build(('Unknown', '6A', 1), ('Unknown', '6A', 1), ('Unknown', '6A', 1), ('Slab', '6B', 5),
                   ('Roof', '8A', 10), ('Roof', '6C+', 90), ('Roof', 'Unknown', 1))
    assert [(card['name'], card['problems']) for card in result['cards']] == [('Roof', 3), ('Slab', 1), ('', 3)]
    assert result['named'] == 2
    roof = result['cards'][0]
    assert (roof['photo'], roof['easiest'], roof['hardest']) == ('video5', '6C+', '8A')
    assert sorted(roof['bands'].split()) == ['f-6:1', 'f-8:1', 'none:1']


def test_the_bars_of_all_the_sectors_have_the_same_grades():
    result = build(('Easy', 'V3', 1), ('Hard', 'V6', 1), ('Hard', 'V6', 1), ('Hard', 'V5', 1))
    assert result['chart_width'] == 19  # V3 to V6: four columns of 4 and the gaps of 1
    charts = {card['name']: card['chart'] for card in result['cards']}
    assert charts == {'Easy': 'M0 20v-20h4v20z', 'Hard': 'M10 20v-10h4v10zM15 20v-20h4v20z'}


def test_without_sectors_or_grades():
    assert build(('Unknown', 'Unknown', 1))['named'] == 0
    assert build(('Roof', 'Unknown', 1))['cards'][0]['chart'] == ''
    assert build()['cards'] == []


def test_grades_without_the_notes():
    card = build(('Roof', '6A (sans le socle)', 1), ('Roof', '8B (sit)', 1))['cards'][0]
    assert (card['easiest'], card['hardest']) == ('6A', '8B')
    assert build(('Roof', '1級 (7A)', 1))['cards'][0]['hardest'] == '1級 (7A)'
