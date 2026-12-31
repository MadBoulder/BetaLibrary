"""The pages and actions of an account need a session, and the ones of the admins, an admin."""
import pytest

import application
import utils.MadBoulderDatabase

ACCOUNT = """
register_subscriber check_profile_completion complete_profile settings_profile settings_account
settings_my_videos settings_stats settings_projects settings_comments settings_ratings update_user
update_user_details complete_profile_info submit_rating delete_rating submit_comment delete_comment
check_subscription_status unsubscribe delete_account add_problem_to_projects remove_problem_from_projects
""".split()
ADMIN = """
upload_hub local_upload_hub compute_upload_metadata test_schedule authenticate oauth2callback
process_upload_youtube_from_local upload_progress process_upload_youtube_from_drive settings_admin_users
settings_admin_admins settings_admin_urls settings_admin_missing_areas settings_admin_missing_searches settings_admin_comments
settings_admin_ratings update_slug delete_slug add_admin_privileges revoke_admin_privileges
update_user_details_protected delete_rating_admin delete_comment_admin remove_user area_editor submit_area
fetch_altitude add_country add_state proxy_metadata statistics preview_video list_local_videos
""".split()


def requests_of(endpoint):
    """(method, address) of every way to call a view."""
    rules = [rule for rule in application.app.url_map.iter_rules() if rule.endpoint == endpoint]
    assert rules, f'{endpoint} does not exist: update the list of this test'
    with application.app.test_request_context():
        for rule in rules:
            path = application.app.url_map.bind('localhost').build(endpoint, {name: 'x' for name in rule.arguments})
            for method in rule.methods - {'HEAD', 'OPTIONS'}:
                yield method, path


@pytest.mark.parametrize('endpoint', ACCOUNT + ADMIN)
def test_without_session_it_goes_to_login(client, endpoint):
    for method, path in requests_of(endpoint):
        response = client.open(path, method=method)
        assert (response.status_code, response.location) == (302, '/login'), f'{method} {path}'


@pytest.mark.parametrize('endpoint', ADMIN)
def test_a_user_who_is_not_admin_is_refused(client, log_in, endpoint):
    log_in()
    for method, path in requests_of(endpoint):
        assert client.open(path, method=method).status_code == 403, f'{method} {path}'


def test_every_settings_and_admin_address_is_in_the_lists():
    private = {rule.endpoint for rule in application.app.url_map.iter_rules()
               if rule.rule.startswith(('/settings/', '/admin/'))}
    assert private <= {*ACCOUNT, *ADMIN}


def test_an_admin_who_lost_the_role_is_refused(client, log_in, monkeypatch):
    """The session still says admin, but Firebase no longer does."""
    monkeypatch.setattr(application, '_admin_checks', {})
    monkeypatch.setattr(utils.MadBoulderDatabase, 'checkAdminPrivileges', lambda uid: False)
    log_in(is_admin=True)
    assert client.get('/settings/admin/urls').status_code == 403


def test_an_admin_gets_in(client, log_in, monkeypatch):
    monkeypatch.setattr(application, '_admin_checks', {})
    monkeypatch.setattr(utils.MadBoulderDatabase, 'checkAdminPrivileges', lambda uid: True)
    log_in(is_admin=True)
    assert client.get('/area-editor').status_code == 200
