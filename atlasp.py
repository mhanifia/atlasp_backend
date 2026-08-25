import os
import re
import io
import gzip
import json
import hashlib
import datetime
from decimal import Decimal, InvalidOperation

import pymysql
from pymysql.cursors import DictCursor
from dotenv import load_dotenv
from cryptography.fernet import Fernet
from flask import Flask, request, jsonify
from flask_cors import CORS

load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), '.env'),
            override=True)

app = Flask(__name__)
CORS(app, supports_credentials = True)

MAX_PAYLOAD_BYTES = int(os.getenv('MAX_PAYLOAD_MB', '25')) * 1024 * 1024
TRUNCATION_THRESHOLD = float(os.getenv('TRUNCATION_THRESHOLD', '0.20'))
AUTO_PROVISION_USERS = os.getenv('AUTO_PROVISION_USERS', 'true').lower() == 'true'

HOT_FIELDS = {
    'uid': 'task_uid',
    'name': 'task_name',
    'taskId': 'task_id',
    'wbs': 'wbs',
    'start': 'start_dt',
    'finish': 'finish_dt',
    'duration': 'duration_txt',
    'percentComplete': 'percent_complete',
    'cost': 'cost',
    'work': 'work_txt',
    'outlineLevel': 'outline_level',
    'isSummary': 'is_summary',
    'isMilestone': 'is_milestone',
}

CATALOG_NAME = {
    'uid': 'UniqueID',
    'name': 'Name',
    'start': 'Start',
    'finish': 'Finish',
    'percentComplete': 'PercentComplete',
    'notes': 'Notes',
    'predecessors': 'Predecessors',
    'taskId': 'OutlineNumber',
    'wbs': 'WBS',
    'outlineLevel': 'OutlineLevel',
    'isSummary': 'Summary',
    'isMilestone': 'Milestone',
    'duration': 'Duration',
    'work': 'Work',
    'cost': 'Cost',
}

TASK_COLUMNS = [
    'task_id', 'wbs', 'task_name', 'start_dt', 'finish_dt', 'duration_txt',
    'percent_complete', 'cost', 'work_txt', 'outline_level', 'is_summary',
    'is_milestone',
]

DATE_KEYS = ('start', 'finish')
NUMERIC_KEYS = ('percentComplete', 'cost', 'outlineLevel')
BOOL_KEYS = ('isSummary', 'isMilestone')

_con_params = None


# Split "host=x,user=y" into a dict.
def parse_connection_string(connection_string):
    params = {}
    for part in connection_string.split(','):
        key, value = part.split('=', 1)
        params[key.strip()] = value.strip()
    return params


# Decrypt the connection string from .env, or fall back to plain DB_ variables.
def connection_params():
    global _con_params
    if _con_params is not None:
        return _con_params
    encrypted = os.getenv('ENCRYPTED_CONNECTION_STRING')
    enc_key = os.getenv('CONNECTION_ENCRYPTION_KEY')
    if encrypted and enc_key:
        fernet = Fernet(enc_key.encode())
        _con_params = parse_connection_string(fernet.decrypt(encrypted.encode()).decode())
    elif os.getenv('DB_HOST') and os.getenv('DB_USER') and os.getenv('DB_NAME'):
        _con_params = {
            'host': os.getenv('DB_HOST'),
            'user': os.getenv('DB_USER'),
            'password': os.getenv('DB_PASS', ''),
            'port': os.getenv('DB_PORT', '3306'),
            'database': os.getenv('DB_NAME', 'atlasp'),
        }
    else:
        raise RuntimeError(
            'No database configuration. Set ENCRYPTED_CONNECTION_STRING plus '
            'CONNECTION_ENCRYPTION_KEY, or the plain DB_HOST style variables.')
    return _con_params


# Open a MySQL connection, with SSL if a CA file is configured.
def get_db_connection():
    params = connection_params()
    kwargs = {
        'host': params.get('host'),
        'user': params.get('user'),
        'password': params.get('password'),
        'port': int(params.get('port', 3306)),
        'database': params.get('database'),
        'charset': 'utf8mb4',
        'cursorclass': DictCursor,
        'autocommit': False,
    }
    ssl_ca = os.getenv('DATABASE_CA')
    if ssl_ca:
        kwargs['ssl_ca'] = ssl_ca
        client_cert = os.getenv('DATABASE_CLIENT_CERT')
        client_key = os.getenv('DATABASE_CLIENT_KEY')
        if client_cert and client_key:
            kwargs['ssl_cert'] = client_cert
            kwargs['ssl_key'] = client_key
    return pymysql.connect(**kwargs)


_DT_RE = re.compile(
    r'^(\d{4})-(\d{2})-(\d{2})'
    r'(?:[T ](\d{2}):(\d{2})(?::(\d{2}))?(?:\.(\d+))?)?'
    r'\s*(Z|z|[+-]\d{2}:?\d{2})?$')


# Read any date the add-in sends, convert to UTC only if it carries a timezone.
def parse_dt(value):
    if value is None:
        return None
    if isinstance(value, datetime.datetime):
        if value.tzinfo is None:
            return value
        return value.astimezone(datetime.timezone.utc).replace(tzinfo=None)
    text = str(value).strip()
    if not text:
        return None
    match = _DT_RE.match(text)
    if not match:
        return None
    year, month, day = int(match.group(1)), int(match.group(2)), int(match.group(3))
    hour = int(match.group(4) or 0)
    minute = int(match.group(5) or 0)
    second = int(match.group(6) or 0)
    frac = match.group(7) or ''
    micro = int((frac + '000000')[:6]) if frac else 0
    try:
        stamp = datetime.datetime(year, month, day, hour, minute, second, micro)
    except ValueError:
        return None
    zone = match.group(8)
    if zone:
        if zone in ('Z', 'z'):
            offset = 0
        else:
            digits = zone.replace(':', '')
            sign = 1 if digits[0] == '+' else -1
            offset = sign * (int(digits[1:3]) * 60 + int(digits[3:5]))
        stamp = stamp - datetime.timedelta(minutes=offset)
    return stamp


# Turn a value into a number, or None if it is not one.
def to_decimal(value):
    if value is None or value == '':
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None


# Turn a value into a whole number, or None if it is not one.
def to_int(value):
    if value is None or value == '':
        return None
    try:
        return int(Decimal(str(value)))
    except (InvalidOperation, ValueError):
        return None


# Turn yes/no/true/false/1/0 into a real boolean.
def to_bool(value):
    if value is None or value == '':
        return None
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in ('true', 'yes', '1'):
        return True
    if text in ('false', 'no', '0'):
        return False
    return None


# Decide if a value counts as blank. Zero and false are NOT blank.
def is_empty(value):
    if value is None:
        return True
    if isinstance(value, str) and value.strip() == '':
        return True
    if isinstance(value, (list, dict, tuple)) and len(value) == 0:
        return True
    return False


# Render any value as one predictable string so two values can be compared fairly.
def canon_value(value):
    if value is None:
        return None
    if isinstance(value, bool):
        return 'true' if value else 'false'
    if isinstance(value, datetime.datetime):
        return value.strftime('%Y-%m-%dT%H:%M:%S')
    if isinstance(value, datetime.date):
        return value.strftime('%Y-%m-%d')
    if isinstance(value, (int, float, Decimal)):
        number = to_decimal(value)
        if number is None:
            return str(value)
        number = number.normalize()
        if number == number.to_integral_value():
            number = number.quantize(Decimal(1))
        return format(number, 'f')
    if isinstance(value, (list, dict, tuple)):
        return json.dumps(value, sort_keys=True, separators=(',', ':'), default=str)
    text = str(value)
    return text if text.strip() != '' else None


# Fingerprint a string.
def sha256_text(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


# Split one task into real columns plus a JSON bag, and fingerprint it.
def normalize_task(raw, schema_version):
    hot = {}
    bag = {}
    provided = set()
    for key, value in raw.items():
        provided.add(key)
        if key in DATE_KEYS:
            value = parse_dt(value)
        elif key in NUMERIC_KEYS:
            value = to_decimal(value) if key != 'outlineLevel' else to_int(value)
        elif key in BOOL_KEYS:
            value = to_bool(value)
        if key in HOT_FIELDS:
            hot[HOT_FIELDS[key]] = value
        else:
            bag[key] = value
    comparable = {}
    for key in provided:
        column = HOT_FIELDS.get(key)
        source = hot.get(column) if column else bag.get(key)
        comparable[CATALOG_NAME.get(key, key)] = canon_value(source)
    comparable.pop('UniqueID', None)
    return {
        'task_uid': to_int(hot.get('task_uid')),
        'task_name': hot.get('task_name'),
        'task_id': hot.get('task_id'),
        'wbs': hot.get('wbs'),
        'start_dt': hot.get('start_dt'),
        'finish_dt': hot.get('finish_dt'),
        'duration_txt': hot.get('duration_txt'),
        'percent_complete': hot.get('percent_complete'),
        'cost': hot.get('cost'),
        'work_txt': hot.get('work_txt'),
        'outline_level': hot.get('outline_level'),
        'is_summary': hot.get('is_summary'),
        'is_milestone': hot.get('is_milestone'),
        'fields': bag,
        'comparable': comparable,
        'provided': provided,
        'content_hash': sha256_text(json.dumps(comparable, sort_keys=True, default=str)),
        'schema_version': schema_version,
    }


# Flatten the whole upload so old and new add-in formats look the same.
def normalize_payload(raw):
    schema_version = to_int(raw.get('schemaVersion')) or 1
    tasks = raw.get('tasks')
    if not isinstance(tasks, list):
        tasks = []
    normalized = [normalize_task(t, schema_version) for t in tasks if isinstance(t, dict)]
    field_meta = raw.get('fieldMeta') if isinstance(raw.get('fieldMeta'), dict) else {}
    snapshot = {
        'schema_version': schema_version,
        'file_guid': (raw.get('fileGuid') or raw.get('projectGuid') or '').strip(),
        'file_name': raw.get('fileName'),
        'project_name': raw.get('projectName') or raw.get('fileName'),
        'exported_at': parse_dt(raw.get('exportedAt')),
        'client_version': raw.get('clientVersion'),
        'export_id': (raw.get('exportId') or '').strip() or None,
        'claimed_user_name': raw.get('userName'),
        'claimed_user_id': raw.get('userId'),
        'task_count_claimed': to_int(raw.get('taskCount')),
        'confirm_deletions': bool(raw.get('confirmDeletions')),
        'field_meta': field_meta,
        'tasks': normalized,
        'raw_task_count': len(tasks),
    }
    fingerprint = {
        'fileGuid': snapshot['file_guid'],
        'tasks': sorted(
            [{'uid': t['task_uid'], 'hash': t['content_hash']} for t in normalized],
            key=lambda item: (item['uid'] is None, item['uid']),
        ),
    }
    snapshot['payload_hash'] = sha256_text(
        json.dumps(fingerprint, sort_keys=True, default=str))
    return snapshot


# Check the upload for missing ids, duplicate ids and a wrong task count.
def validate_snapshot(snapshot):
    errors = []
    if not snapshot['file_guid']:
        errors.append({'task_index': None, 'task_uid': None, 'field_name': 'fileGuid',
                       'error_code': 'MISSING_FILE_GUID',
                       'detail': 'Payload has no fileGuid'})
    if snapshot['raw_task_count'] == 0:
        errors.append({'task_index': None, 'task_uid': None, 'field_name': 'tasks',
                       'error_code': 'EMPTY_TASK_LIST',
                       'detail': 'Payload contains no tasks'})
    if len(snapshot['tasks']) != snapshot['raw_task_count']:
        errors.append({'task_index': None, 'task_uid': None, 'field_name': 'tasks',
                       'error_code': 'MALFORMED_TASK_ENTRY',
                       'detail': 'One or more task entries are not JSON objects'})
    claimed = snapshot['task_count_claimed']
    if claimed is not None and claimed != snapshot['raw_task_count']:
        errors.append({'task_index': None, 'task_uid': None, 'field_name': 'taskCount',
                       'error_code': 'TASK_COUNT_MISMATCH',
                       'detail': 'taskCount says %s but payload carries %s tasks'
                                 % (claimed, snapshot['raw_task_count'])})
    seen = {}
    for index, task in enumerate(snapshot['tasks']):
        if task['task_uid'] is None:
            errors.append({'task_index': index, 'task_uid': None, 'field_name': 'uid',
                           'error_code': 'MISSING_REQUIRED_KEY',
                           'detail': 'Task has no usable uid'})
            continue
        if task['task_uid'] in seen:
            errors.append({'task_index': index, 'task_uid': task['task_uid'],
                           'field_name': 'uid', 'error_code': 'DUPLICATE_TASK_UID',
                           'detail': 'uid %s already appeared at index %s'
                                     % (task['task_uid'], seen[task['task_uid']])})
            continue
        seen[task['task_uid']] = index
        if 'name' not in task['provided']:
            errors.append({'task_index': index, 'task_uid': task['task_uid'],
                           'field_name': 'name', 'error_code': 'MISSING_REQUIRED_KEY',
                           'detail': 'Task has no name key'})
    return errors


# Read the request body, unzipping it if it arrived gzipped.
def read_request_body():
    data = request.get_data()
    if request.headers.get('Content-Encoding', '').lower() == 'gzip':
        data = gzip.decompress(data)
    return data


# Turn the X-User-Id header into a real user, creating one if allowed.
def resolve_user(cursor, claimed_name):
    header = (request.headers.get('X-User-Id') or '').strip()
    if not header:
        return None, 'X-User-Id header is required'
    cursor.execute('SELECT user_sk FROM app_user WHERE license_key = %s', (header,))
    row = cursor.fetchone()
    if row:
        return row['user_sk'], None
    if header.isdigit():
        cursor.execute('SELECT user_sk FROM app_user WHERE user_sk = %s', (int(header),))
        row = cursor.fetchone()
        if row:
            return row['user_sk'], None
    if not AUTO_PROVISION_USERS:
        return None, 'Unknown user %s and auto provisioning is off' % header
    display = claimed_name or ('user-' + header[:24])
    cursor.execute(
        'INSERT INTO app_user (email, display_name, persona_type, license_key) '
        'VALUES (%s, %s, %s, %s)',
        ('%s@unclaimed.atlasp' % header[:60].replace('@', '_'), display, 'Publisher', header))
    return cursor.lastrowid, None


# Make sure the project row exists before anything references it.
def ensure_project_file(cursor, snapshot):
    cursor.execute('SELECT file_guid, project_name FROM project_file WHERE file_guid = %s',
                   (snapshot['file_guid'],))
    row = cursor.fetchone()
    if row:
        if snapshot['file_name']:
            cursor.execute('UPDATE project_file SET file_name = %s WHERE file_guid = %s',
                           (snapshot['file_name'], snapshot['file_guid']))
        return
    cursor.execute(
        'INSERT INTO project_file (file_guid, project_name, file_name, project_timezone) '
        'VALUES (%s, %s, %s, %s)',
        (snapshot['file_guid'],
         snapshot['project_name'] or snapshot['file_guid'],
         snapshot['file_name'],
         os.getenv('DEFAULT_PROJECT_TIMEZONE')))


# Return who currently has this file checked out, if anyone.
def lock_holder(cursor, file_guid):
    cursor.execute('SELECT locked_by FROM project_lock WHERE file_guid = %s', (file_guid,))
    row = cursor.fetchone()
    return row['locked_by'] if row else None


# Record this upload attempt, keeping the raw file even if it is later rejected.
def insert_batch(cursor, snapshot, user_sk, status, payload, reject_code=None):
    cursor.execute(
        'INSERT INTO ingest_batch (file_guid, export_id, schema_version, exported_at, '
        'user_id, claimed_user_name, client_version, payload_hash, task_count_claimed, '
        'task_count_actual, status, reject_code, raw_payload) '
        'VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)',
        (snapshot['file_guid'], snapshot['export_id'], snapshot['schema_version'],
         snapshot['exported_at'], user_sk, snapshot['claimed_user_name'],
         snapshot['client_version'], snapshot['payload_hash'],
         snapshot['task_count_claimed'], snapshot['raw_task_count'], status,
         reject_code, json.dumps(payload, default=str)))
    return cursor.lastrowid


# Look for an earlier upload with the same fingerprint.
def find_duplicate_batch(cursor, snapshot):
    if snapshot['export_id']:
        cursor.execute(
            'SELECT batch_id FROM ingest_batch WHERE file_guid = %s AND export_id = %s '
            'AND status IN (%s, %s) LIMIT 1',
            (snapshot['file_guid'], snapshot['export_id'], 'Accepted', 'Duplicate'))
        row = cursor.fetchone()
        if row:
            return row['batch_id']
    cursor.execute(
        'SELECT batch_id FROM ingest_batch WHERE file_guid = %s AND payload_hash = %s '
        'AND status = %s ORDER BY batch_id DESC LIMIT 1',
        (snapshot['file_guid'], snapshot['payload_hash'], 'Accepted'))
    row = cursor.fetchone()
    return row['batch_id'] if row else None


# Fetch the current state of every task in this project.
def load_existing_tasks(cursor, file_guid):
    cursor.execute(
        'SELECT task_sk, task_uid, content_hash, revision_no, is_deleted, fields, ' +
        ', '.join(TASK_COLUMNS) + ' FROM task_current WHERE file_guid = %s', (file_guid,))
    result = {}
    for row in cursor.fetchall():
        result[row['task_uid']] = row
    return result


# Rebuild a stored task into the same shape used for comparing.
def existing_comparable(row):
    comparable = {}
    stored = row.get('fields')
    if isinstance(stored, str):
        try:
            stored = json.loads(stored)
        except ValueError:
            stored = {}
    for key, value in (stored or {}).items():
        comparable[CATALOG_NAME.get(key, key)] = canon_value(value)
    for key, column in HOT_FIELDS.items():
        if column == 'task_uid':
            continue
        if column in row and row[column] is not None:
            comparable[CATALOG_NAME.get(key, key)] = canon_value(row[column])
    return comparable


# Compare old against new and list exactly which fields changed.
def diff_task(old_comparable, new_comparable, provided_catalog, schema_version):
    changes = []
    keys = set(old_comparable) | set(new_comparable)
    for key in sorted(keys):
        old_value = old_comparable.get(key)
        new_value = new_comparable.get(key)
        if key not in provided_catalog and schema_version < 2:
            continue
        if old_value == new_value:
            continue
        if is_empty(old_value) and is_empty(new_value):
            continue
        if is_empty(old_value):
            change_type = 'ADD'
        elif is_empty(new_value):
            change_type = 'CLEAR'
        else:
            change_type = 'MODIFY'
        changes.append({'field_name': key, 'old_value': old_value,
                        'new_value': new_value, 'change_type': change_type})
    return changes


# Lay out a task in the fixed column order the SQL expects.
def task_row_values(task):
    return [task['task_id'], task['wbs'], task['task_name'], task['start_dt'],
            task['finish_dt'], task['duration_txt'], task['percent_complete'],
            task['cost'], task['work_txt'], task['outline_level'],
            task['is_summary'], task['is_milestone']]


# Stamp the previous history row as no longer current.
def close_history(cursor, file_guid, task_uid, now):
    cursor.execute(
        'UPDATE task_history SET valid_to = %s WHERE file_guid = %s AND task_uid = %s '
        'AND valid_to IS NULL', (now, file_guid, task_uid))


# Store a full copy of the task as it looks right now.
def write_history(cursor, batch_id, file_guid, task, task_sk, revision, is_deleted,
                  user_sk, now, close=True):
    if close:
        close_history(cursor, file_guid, task['task_uid'], now)
    cursor.execute(
        'INSERT INTO task_history (batch_id, task_sk, file_guid, task_uid, ' +
        ', '.join(TASK_COLUMNS) +
        ', fields, content_hash, revision_no, is_deleted, changed_by, valid_from) '
        'VALUES (%s, %s, %s, %s, ' + ', '.join(['%s'] * len(TASK_COLUMNS)) +
        ', %s, %s, %s, %s, %s, %s)',
        [batch_id, task_sk, file_guid, task['task_uid']] + task_row_values(task) +
        [json.dumps(task['fields'], default=str), task['content_hash'], revision,
         1 if is_deleted else 0, user_sk, now])


# Record any unseen field and count how many tasks actually filled each one.
def register_fields(cursor, file_guid, batch_id, snapshot):
    counts = {}
    types = {}
    for task in snapshot['tasks']:
        for key in task['provided']:
            if key == 'uid':
                continue
            name = CATALOG_NAME.get(key, key)
            counts.setdefault(name, 0)
            if not is_empty(task['comparable'].get(name)):
                counts[name] += 1
    for key, meta in (snapshot['field_meta'] or {}).items():
        if isinstance(meta, dict):
            types[CATALOG_NAME.get(key, key)] = meta
    for name, count in counts.items():
        meta = types.get(name, {})
        data_type = meta.get('type')
        display = meta.get('alias')
        cursor.execute(
            'INSERT IGNORE INTO field_catalog (field_name, data_type, is_custom, '
            'first_seen_batch_id) VALUES (%s, %s, %s, %s)',
            (name, data_type, 1 if re.match(r'^(Text|Number|Cost|Date|Flag|Duration|'
                                            r'Start|Finish|Outline Code)\d+$', name) else 0,
             batch_id))
        cursor.execute(
            'INSERT INTO project_field (file_guid, field_name, display_name, data_type, '
            'non_empty_count, last_seen_batch_id) VALUES (%s, %s, %s, %s, %s, %s) '
            'ON DUPLICATE KEY UPDATE display_name = COALESCE(%s, display_name), '
            'data_type = COALESCE(%s, data_type), non_empty_count = %s, '
            'last_seen_batch_id = %s',
            (file_guid, name, display, data_type, count, batch_id,
             display, data_type, count, batch_id))
    return len(counts)


# Work out what was created, changed, restored or deleted, and write it all down.
def apply_snapshot(cursor, snapshot, batch_id, user_sk, now):
    file_guid = snapshot['file_guid']
    existing = load_existing_tasks(cursor, file_guid)
    stats = {'created': 0, 'modified': 0, 'restored': 0, 'deleted': 0,
             'unchanged': 0, 'field_changes': 0}
    changes = []
    events = []
    incoming_uids = set()

    for task in snapshot['tasks']:
        uid = task['task_uid']
        incoming_uids.add(uid)
        fields_json = json.dumps(task['fields'], default=str)
        row = existing.get(uid)
        if row is None:
            cursor.execute(
                'INSERT INTO task_current (file_guid, task_uid, ' +
                ', '.join(TASK_COLUMNS) +
                ', fields, content_hash, revision_no, last_changed_at, last_changed_by) '
                'VALUES (%s, %s, ' + ', '.join(['%s'] * len(TASK_COLUMNS)) +
                ', %s, %s, %s, %s, %s)',
                [file_guid, uid] + task_row_values(task) +
                [fields_json, task['content_hash'], 1, now, user_sk])
            task_sk = cursor.lastrowid
            write_history(cursor, batch_id, file_guid, task, task_sk, 1, False, user_sk,
                          now, close=False)
            events.append((batch_id, file_guid, uid, 'CREATED', user_sk, now))
            stats['created'] += 1
            continue

        was_deleted = bool(row['is_deleted'])
        if row['content_hash'] == task['content_hash'] and not was_deleted:
            stats['unchanged'] += 1
            continue

        provided_catalog = set(CATALOG_NAME.get(k, k) for k in task['provided'])
        task_changes = diff_task(existing_comparable(row), task['comparable'],
                                 provided_catalog, snapshot['schema_version'])
        revision = int(row['revision_no']) + 1
        cursor.execute(
            'UPDATE task_current SET ' +
            ', '.join('%s = %%s' % col for col in TASK_COLUMNS) +
            ', fields = %s, content_hash = %s, revision_no = %s, is_deleted = 0, '
            'deleted_at = NULL, last_changed_at = %s, last_changed_by = %s '
            'WHERE task_sk = %s',
            task_row_values(task) + [fields_json, task['content_hash'], revision,
                                     now, user_sk, row['task_sk']])
        write_history(cursor, batch_id, file_guid, task, row['task_sk'], revision,
                      False, user_sk, now)
        for change in task_changes:
            changes.append((batch_id, file_guid, uid, change['field_name'],
                            change['old_value'], change['new_value'],
                            change['change_type'], 'DESKTOP', user_sk, now))
        events.append((batch_id, file_guid, uid,
                       'RESTORED' if was_deleted else 'UPDATED', user_sk, now))
        if was_deleted:
            stats['restored'] += 1
        else:
            stats['modified'] += 1

    for uid, row in existing.items():
        if uid in incoming_uids or row['is_deleted']:
            continue
        revision = int(row['revision_no']) + 1
        cursor.execute(
            'UPDATE task_current SET is_deleted = 1, deleted_at = %s, revision_no = %s, '
            'last_changed_at = %s, last_changed_by = %s WHERE task_sk = %s',
            (now, revision, now, user_sk, row['task_sk']))
        stored = row.get('fields')
        if isinstance(stored, str):
            try:
                stored = json.loads(stored)
            except ValueError:
                stored = {}
        gone = {'task_uid': uid, 'fields': stored or {},
                'content_hash': row['content_hash']}
        for column in TASK_COLUMNS:
            gone[column] = row.get(column)
        write_history(cursor, batch_id, file_guid, gone, row['task_sk'], revision,
                      True, user_sk, now)
        events.append((batch_id, file_guid, uid, 'DELETED', user_sk, now))
        stats['deleted'] += 1

    if changes:
        cursor.executemany(
            'INSERT INTO task_field_change (batch_id, file_guid, task_uid, field_name, '
            'old_value, new_value, change_type, source, changed_by, changed_at) '
            'VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)', changes)
        stats['field_changes'] = len(changes)
    if events:
        cursor.executemany(
            'INSERT INTO task_event (batch_id, file_guid, task_uid, event, source, '
            'changed_by, changed_at) VALUES (%s, %s, %s, %s, %s, %s, %s)',
            [(b, f, u, e, 'DESKTOP', usr, ts) for b, f, u, e, usr, ts in events])
    stats['fields_registered'] = register_fields(cursor, file_guid, batch_id, snapshot)
    return stats


@app.route('/api/project/snapshot', methods = ['POST'])
def project_snapshot():
    # Import a full task snapshot from MS Project and audit every field that changed.
    body = read_request_body()
    if len(body) > MAX_PAYLOAD_BYTES:
        return jsonify({'status': 'error', 'error': 'PAYLOAD_TOO_LARGE',
                        'maxBytes': MAX_PAYLOAD_BYTES}), 413
    try:
        payload = json.loads(body.decode('utf-8'))
    except (ValueError, UnicodeDecodeError) as error:
        return jsonify({'status': 'error', 'error': 'MALFORMED_JSON',
                        'detail': str(error)}), 400
    if not isinstance(payload, dict):
        return jsonify({'status': 'error', 'error': 'MALFORMED_JSON',
                        'detail': 'Body must be a JSON object'}), 400

    snapshot = normalize_payload(payload)
    if not snapshot['file_guid']:
        return jsonify({'status': 'error', 'error': 'MISSING_FILE_GUID'}), 400

    con = get_db_connection()
    try:
        with con.cursor() as cursor:
            user_sk, auth_error = resolve_user(cursor, snapshot['claimed_user_name'])
            if auth_error:
                con.rollback()
                return jsonify({'status': 'error', 'error': 'UNAUTHORIZED',
                                'detail': auth_error}), 401
            ensure_project_file(cursor, snapshot)
            con.commit()

            holder = lock_holder(cursor, snapshot['file_guid'])
            if holder is not None and holder != user_sk:
                return jsonify({'status': 'error', 'error': 'LOCK_NOT_OWNED',
                                'lockedBy': holder}), 403

            duplicate_of = find_duplicate_batch(cursor, snapshot)
            if duplicate_of:
                batch_id = insert_batch(cursor, snapshot, user_sk, 'Duplicate', payload)
                con.commit()
                return jsonify({'status': 'duplicate', 'fileGuid': snapshot['file_guid'],
                                'batchId': batch_id, 'duplicateOf': duplicate_of,
                                'tasksProcessed': snapshot['raw_task_count'],
                                'created': 0, 'modified': 0, 'deleted': 0,
                                'unchanged': snapshot['raw_task_count'],
                                'fieldChanges': 0}), 200

            batch_id = insert_batch(cursor, snapshot, user_sk, 'Received', payload)
            con.commit()

            errors = validate_snapshot(snapshot)
            if errors:
                cursor.executemany(
                    'INSERT INTO ingest_error (batch_id, task_index, task_uid, '
                    'field_name, error_code, detail) VALUES (%s, %s, %s, %s, %s, %s)',
                    [(batch_id, e['task_index'], e['task_uid'], e['field_name'],
                      e['error_code'], e['detail']) for e in errors])
                cursor.execute(
                    'UPDATE ingest_batch SET status = %s, reject_code = %s '
                    'WHERE batch_id = %s', ('Rejected', errors[0]['error_code'], batch_id))
                con.commit()
                return jsonify({'status': 'rejected', 'error': errors[0]['error_code'],
                                'batchId': batch_id, 'tasksProcessed': 0,
                                'errors': errors[:100],
                                'errorCount': len(errors)}), 422

            cursor.execute(
                'SELECT COUNT(*) AS live FROM task_current WHERE file_guid = %s '
                'AND is_deleted = 0', (snapshot['file_guid'],))
            live = cursor.fetchone()['live']
            if (live and not snapshot['confirm_deletions']
                    and snapshot['task_count_claimed'] is None
                    and snapshot['raw_task_count'] < live * (1 - TRUNCATION_THRESHOLD)):
                cursor.execute(
                    'UPDATE ingest_batch SET status = %s, reject_code = %s '
                    'WHERE batch_id = %s',
                    ('Rejected', 'SUSPECTED_TRUNCATION', batch_id))
                con.commit()
                return jsonify({'status': 'rejected', 'error': 'SUSPECTED_TRUNCATION',
                                'batchId': batch_id, 'tasksProcessed': 0,
                                'liveTasks': live,
                                'payloadTasks': snapshot['raw_task_count'],
                                'detail': 'Task count dropped sharply. Re-send with '
                                          'confirmDeletions true if this is intended.'}), 409

            now = datetime.datetime.utcnow()
            stats = apply_snapshot(cursor, snapshot, batch_id, user_sk, now)
            cursor.execute(
                'UPDATE ingest_batch SET status = %s WHERE batch_id = %s',
                ('Accepted', batch_id))
            cursor.execute(
                'UPDATE project_file SET status = %s, last_snapshot_at = %s, '
                'last_updated_by = %s WHERE file_guid = %s',
                ('Synced', now, user_sk, snapshot['file_guid']))
            con.commit()

        return jsonify({'status': 'synced', 'fileGuid': snapshot['file_guid'],
                        'batchId': batch_id,
                        'schemaVersion': snapshot['schema_version'],
                        'tasksProcessed': snapshot['raw_task_count'],
                        'created': stats['created'], 'modified': stats['modified'],
                        'restored': stats['restored'], 'deleted': stats['deleted'],
                        'unchanged': stats['unchanged'],
                        'fieldChanges': stats['field_changes'],
                        'fieldsRegistered': stats['fields_registered']}), 200
    except Exception as error:
        con.rollback()
        return jsonify({'status': 'error', 'error': 'INTERNAL_ERROR',
                        'detail': str(error)}), 500
    finally:
        con.close()


if __name__ == '__main__':
    app.run(host = '0.0.0.0', port = int(os.getenv('PORT', '5000')),
            debug = os.getenv('FLASK_DEBUG', 'false').lower() == 'true')
