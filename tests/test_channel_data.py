"""What the daily update does with the answers of YouTube, before it writes anything."""
from datetime import date, timedelta

import pytest

import handle_channel_data
import utils.channel
import utils.MadBoulderDatabase


def answer(video_id, name='Problem', grade='7a', privacy='public', title=None, day='2024-01-01'):
    return {
        'id': video_id,
        'snippet': {'title': title or f'{name}, {grade}. Albarracín', 'publishedAt': f'{day}T10:00:00Z',
                    'description': f'Name: {name}\nGrade: {grade}\nClimber: Ana\nZone: Albarracín\n'},
        'statistics': {'viewCount': '10'},
        'status': {'privacyStatus': privacy},
    }


@pytest.fixture
def update(monkeypatch):
    """update(stored, playlist, answers): the result of buildVideoUpdate()."""
    def run(stored, playlist, answers):
        records = [{**handle_channel_data.videoFromDetails(item), **extra} for item, extra in stored]
        monkeypatch.setattr(utils.MadBoulderDatabase, 'getAllVideoData', lambda: (
            {'albarracin': {video['partial_slug']: video for video in records}} if records else None))
        monkeypatch.setattr(utils.channel, 'fetchUploadedVideoIds', lambda: playlist)
        monkeypatch.setattr(utils.channel, 'fetchAllVideoDetails',
                            lambda ids: {item['id']: item for item in answers if item['id'] in ids})
        return handle_channel_data.buildVideoUpdate()
    return run


# enough videos for one of them to go without reaching the limit
MANY = [answer(f'id{n}', f'Problem {n}') for n in range(100)]


def test_new_video(update):
    result = update([(item, {}) for item in MANY], ['new'], MANY + [answer('new', 'New')])
    assert result['added'] == [['albarracin/new-7a', 'new']]
    assert len(result['videos']['albarracin']) == 101
    assert not result['removed'] and not result['moved'] and not result['disabled']


def test_private_video_is_removed(update):
    answers = MANY[1:] + [answer('id0', 'Problem 0', privacy='private')]
    result = update([(item, {}) for item in MANY], [], answers)
    assert result['removed'] == [['albarracin/problem-0-7a', 'id0', 'private']]
    assert result['disabled'] == ['albarracin/problem-0-7a']


def test_video_without_answer_waits_some_days(update):
    result = update([(item, {}) for item in MANY], [], MANY[1:])
    assert not result['removed']
    assert result['videos']['albarracin']['problem-0-7a']['missing_since'] == str(date.today())

    long_ago = str(date.today() - timedelta(days=handle_channel_data.MISSING_DAYS_BEFORE_REMOVAL))
    result = update([(MANY[0], {'missing_since': long_ago})] + [(item, {}) for item in MANY[1:]], [], MANY[1:])
    assert result['disabled'] == ['albarracin/problem-0-7a']


def test_renamed_video_keeps_its_old_address(update):
    result = update([(item, {}) for item in MANY], [], MANY[1:] + [answer('id0', 'Another Name')])
    assert result['moved'] == [['albarracin/problem-0-7a', 'albarracin/another-name-7a']]
    assert not result['added'] and not result['disabled']


def test_one_video_for_each_problem(update):
    newer = answer('newer', 'Problem 0', day='2025-01-01')
    result = update([(item, {}) for item in MANY], ['newer'], MANY + [newer])
    assert result['videos']['albarracin']['problem-0-7a']['id'] == 'newer'
    assert len(result['videos']['albarracin']) == 100
    assert result['repeated'][0][:3] == ['albarracin/problem-0-7a', 'newer', 'id0']


def test_description_of_another_problem(update):
    """Two videos with the same description: each one goes to the address of its title."""
    wrong = answer('wrong', 'Problem 0', title='The Good Name, 7b. Albarracín')
    result = update([(item, {}) for item in MANY], ['wrong'], MANY + [wrong])
    assert result['videos']['albarracin']['the-good-name-7b']['id'] == 'wrong'
    assert result['videos']['albarracin']['problem-0-7a']['id'] == 'id0'


def test_an_update_that_loses_many_videos_is_refused(update):
    private = [answer(f'id{n}', f'Problem {n}', privacy='private') for n in range(5)]
    with pytest.raises(RuntimeError, match='nothing has been changed'):
        update([(item, {}) for item in MANY], [], private + MANY[5:])


def test_an_empty_database_is_refused(update):
    with pytest.raises(RuntimeError, match='No video data'):
        update([], ['new'], [answer('new')])


def test_video_with_the_old_name_of_a_merged_sector(update):
    """The page of the old sector redirects, so nobody could open it: the video goes to the other one."""
    def video(video_id, name, sector, zone='Buttermilk Country'):
        item = answer(video_id, name, 'V8', title=f'{name}, V8. {zone}')
        item['snippet']['description'] = f'Name: {name}\nGrade: V8\nClimber: Ana\nZone: {zone}\nSector: {sector}\n'
        return item

    answers = [video('id1', 'One', 'Buttermilks Main'), video('id2', 'Two', 'Main'),
               video('id3', 'Three', 'Main', zone='Albarracín'), video('id4', 'Four', 'Get Carter')]
    result = update([(answers[0], {})], [item['id'] for item in answers], answers)
    sectors = {video['name']: (video['sector'], video['sector_code'])
               for zone in result['videos'].values() for video in zone.values()}
    assert sectors == {'One': ('Buttermilks Main', 'buttermilks-main'), 'Two': ('Buttermilks Main', 'buttermilks-main'),
                       'Three': ('Main', 'main'), 'Four': ('Get Carter', 'get-carter')}
    assert result['merged_sectors'] == [['buttermilk-country/two-v8', 'Main', 'Buttermilks Main']]
