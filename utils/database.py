import firebase_admin
import firebase_admin.exceptions
from firebase_admin import credentials
from firebase_admin import db, auth
import google.auth.exceptions
import requests
import functools
import threading
import time
from datetime import date
import datetime
import json
import sys


# Errors caused by a pooled HTTP connection that Google closed while idle
# (e.g. during a long video upload). Retrying opens a fresh connection.
CONNECTION_ERRORS = (
    google.auth.exceptions.TransportError,       # access token refresh
    firebase_admin.exceptions.UnavailableError,  # Realtime Database request
    requests.exceptions.ConnectionError,
)

# Seconds Firebase may take to start answering (the library's default). The library makes a second
# attempt by itself. The website lowers it (application.py): its visitors are waiting.
HTTP_TIMEOUT = 120


def _retry_on_connection_error(func):
    """Retry once when the connection drops. Only for idempotent operations. A dropped connection
    fails at once: an error after HTTP_TIMEOUT means that Firebase does not answer, and is not retried."""
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        start = time.monotonic()
        try:
            return func(*args, **kwargs)
        except CONNECTION_ERRORS as e:
            if time.monotonic() - start >= HTTP_TIMEOUT:
                raise
            print(f"{func.__name__}: connection error ({e}), retrying once")
            time.sleep(1)
            return func(*args, **kwargs)
    return wrapper


def estimate_data_size(data):
    size_bytes = sys.getsizeof(json.dumps(data))
    if size_bytes < 1024:
        return f"{size_bytes} bytes"
    size_kb = size_bytes / 1024
    if size_kb < 1024:
        return f"{size_kb:.2f} KB"
    size_mb = size_kb / 1024
    return f"{size_mb:.2f} MB"


firebase_lock = threading.Lock()


def init():
    with firebase_lock:
        if not firebase_admin._apps:
            cred = credentials.Certificate('madboulder.json') 
            firebase_admin.initialize_app(cred, { 
                'databaseURL': 'https://madboulder.firebaseio.com',
                'httpTimeout': HTTP_TIMEOUT
            }) 


@_retry_on_connection_error
def getValue(refPath, shallow=False):
    init()
    value = db.reference(refPath).get(shallow=shallow)
    
    print(f"getValue {refPath}: {estimate_data_size(value)}")

    return value


@_retry_on_connection_error
def getChildsValue(refPath, problem_ids):
    init()

    values = {}
    ref = db.reference(refPath)
    for problem_id in problem_ids:
        values[problem_id] = ref.child(problem_id).get()

    print(f"getChildsValue {refPath}: {estimate_data_size(values)}")
    return values


@_retry_on_connection_error
def getValueByField(referencePath, fieldName, fieldValue):
    init()

    ref = db.reference(referencePath)
    query = ref.order_by_child(fieldName).equal_to(fieldValue)
    results = query.get()
    
    if not results:
        print(f"No data found for {fieldName}: {fieldValue}")
        return []

    print(f"getValueByField {referencePath},{fieldName}: {estimate_data_size(results)}")
    dataList = [data for data in results.values()]
    return dataList


@_retry_on_connection_error
def checkExists(refPath):
    init()
    
    snapshot = db.reference(refPath).get(shallow=True)
    print(f"checkExists {refPath}: {estimate_data_size(snapshot)}")

    return snapshot is not None


@_retry_on_connection_error
def getKeys(refPath):
    init()
    value = db.reference(refPath).get(shallow=True)

    print(f"getKeys {refPath}: {estimate_data_size(value)}")

    return value


@_retry_on_connection_error
def setValue(refPath, value):
    """ Set value for a specific path, overwriting existing data """
    init()
    db.reference(refPath).set(value)


@_retry_on_connection_error
def updateValue(refPath, value):
    """ Update value for a specific path, without overwriting existing data """
    init()
    db.reference(refPath).update(value)


def addChildWithUniqueId(refPath, newData):
    init()
    try:
        ref = db.reference(refPath)
        newRef = ref.push(newData)
        return newRef.key
    except Exception as e:
        print(f"Failed to add child at {refPath}: {e}")
        return None


def delete(refPath):
    init()
    return db.reference(refPath).delete()


@_retry_on_connection_error
def getDate(refPath):
    init()
    return db.reference(f'{refPath}/date').get()


@_retry_on_connection_error
def updateDate(refPath):
    init()
    db.reference(refPath).update({'date': datetime.datetime.now().isoformat()})


def getAllUsers():
    init()
    users = []
    page = auth.list_users()
    while page:
        users.extend(page.users)
        page = page.get_next_page()
    return users


def getUserRecord(uid):
    init()
    return auth.get_user(uid)


def getUserMetadata(uid):
    init()
    user_record = getUserRecord(uid)
    return user_record.user_metadata


@_retry_on_connection_error
def getUserDetails(uid):
    init()
    user_details_ref = db.reference(f'users/{uid}')
    return user_details_ref.get()


def verifyToken(token):
    init()
    return auth.verify_id_token(token)


def updateUserDisplayName(uid, display_name):
    init()
    auth.update_user(uid, display_name=display_name)


def updateUserDetails(uid, detailKey, detailValue):
    init()
    userDetails = {}
    userDetails[detailKey] = detailValue

    user_details_ref = db.reference(f'users/{uid}')
    user_details_ref.update(userDetails)


def updateUserAdminRole(uid, admin=False):
    init()
    if admin:
        auth.set_custom_user_claims(uid, {'admin': True})
    else:
        auth.set_custom_user_claims(uid, None)


def deleteUser(uid):
    init()
    user_details_ref = db.reference(f'users/{uid}')
    user_details_ref.delete()
    auth.delete_user(uid)


def removeUser(uid):
    init()
    user_details_ref = db.reference(f'users/{uid}')
    user_details_ref.delete()
    firebase_admin.auth.delete_user(uid)

