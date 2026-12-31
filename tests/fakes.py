"""
What the site needs from outside, invented: settings, secrets, Google and the Firebase database.

install() must run before application.py or any generator is imported (tests/conftest.py does it),
because they read their settings while they are imported.
"""
import copy
import os
from unittest import mock

SETTINGS = {
    'SECRET_KEY': '00' * 32,
    'MAILERLITE_API_KEY': 'test',
    'YOUTUBE_API_KEY': 'test',
    'YOUTUBE_API_KEY_HANDLE_DATA': 'test',
    'GEMINI_API_KEY': 'test',
    'WT_KEY': 'test',
    'FLASK_ENV': 'testing',
    'EMAIL_USER': 'test@example.com',
    'EMAIL_PASSWORD': 'test',
    'EMAIL_RECIPIENTS': 'test@example.com',
    'FEEDBACK_MAIL_RECIPIENTS': 'test@example.com',
}


class FakeDatabase:
    """The functions of utils/database.py that read and write values, over a dictionary."""

    def __init__(self, data=None):
        self.data = data or {}

    def _find(self, path):
        value = self.data
        for key in path.split('/'):
            if not isinstance(value, dict) or key not in value:
                return None
            value = value[key]
        return value

    def getValue(self, path, shallow=False):
        value = copy.deepcopy(self._find(path))
        return {key: True for key in value} if shallow and isinstance(value, dict) else value

    def getChildsValue(self, path, ids):
        return {key: self.getValue(f'{path}/{key}') for key in ids}

    def getKeys(self, path):
        return self.getValue(path, shallow=True)

    def checkExists(self, path):
        return self._find(path) is not None

    def getValueByField(self, path, field, wanted):
        return [item for item in (self.getValue(path) or {}).values() if item.get(field) == wanted]

    def setValue(self, path, value):
        *parents, last = path.split('/')
        place = self.data
        for key in parents:
            place = place.setdefault(key, {})
        place[last] = copy.deepcopy(value)

    def updateValue(self, path, value):
        self.setValue(path, {**(self.getValue(path) or {}), **value})

    def updateDate(self, path):
        pass

    def delete(self, path):
        parent, _, last = path.rpartition('/')
        (self._find(parent) if parent else self.data).pop(last, None)


def _not_faked(*args, **kwargs):
    raise RuntimeError('A test tried to reach Firebase: fake that function in tests/fakes.py')


def install(data=None):
    """Replace everything outside and return the database, to put data in it."""
    import dotenv
    import google.auth.credentials
    import google.oauth2.service_account
    import googleapiclient.discovery

    os.environ.update(SETTINGS)
    # On a developer's computer there may be a real .env: it must not be read
    dotenv.load_dotenv = lambda *args, **kwargs: False
    google.oauth2.service_account.Credentials.from_service_account_file = (
        lambda *args, **kwargs: google.auth.credentials.AnonymousCredentials())
    googleapiclient.discovery.build = lambda *args, **kwargs: mock.MagicMock(name='YouTube or Drive')

    import utils.database
    database = FakeDatabase(data)
    utils.database.init = _not_faked
    for name in ('getValue', 'getChildsValue', 'getKeys', 'checkExists', 'getValueByField', 'setValue',
                 'updateValue', 'updateDate', 'delete'):
        setattr(utils.database, name, getattr(database, name))
    return database
