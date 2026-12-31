"""The cookie policy, in every language."""
import pytest


@pytest.mark.parametrize('language, title, language_cookie', [
    ('en', 'Change your choice', 'remembers the language'), ('es', 'Cambiar tu elección', 'recuerda el idioma'),
    ('de', 'Deine Auswahl ändern', 'merkt sich die'), ('fr', 'Modifier votre choix', 'mémorise la langue')])
def test_cookie_policy_in_every_language(client, language, title, language_cookie):
    response = client.get('/madboulder-cookie-policy', headers={'Accept-Language': language})
    html = response.get_data(as_text=True)
    assert response.status_code == 200
    assert title in html
    assert 'MadBoulder (language)' in html and language_cookie in html
