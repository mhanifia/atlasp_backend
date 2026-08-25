import os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fixtures')
import json, glob, copy, sys, uuid
import requests

BASE = sys.argv[1] if len(sys.argv) > 1 else 'http://127.0.0.1:5000'
USER = sys.argv[2] if len(sys.argv) > 2 else '2'
GUID = sys.argv[3] if len(sys.argv) > 3 else str(uuid.uuid4())
HEAD = {'X-User-Id': USER, 'Content-Type': 'application/json'}
FILES = sorted(glob.glob(os.path.join(FIXTURES, '0_2026*.json')))
ok, fail = 0, 0

def check(label, cond, extra=''):
    global ok, fail
    if cond: ok += 1; print('  PASS  %s' % label)
    else: fail += 1; print('  FAIL  %s  %s' % (label, extra))

def post(doc):
    body = {'fileGuid': GUID, 'fileName': 'Commercial Construction.mpp',
            'userId': USER, 'userName': 'replay-script',
            'tasks': doc['tasks'], 'assignments': [], 'dependencies': []}
    r = requests.post(BASE + '/api/project/snapshot', headers=HEAD,
                      data=json.dumps(body), timeout=120)
    try: return r.status_code, r.json()
    except ValueError: return r.status_code, {'raw': r.text[:300]}

print('\nTarget %s   file_guid %s' % (BASE, GUID))

docs = [json.load(open(f)) for f in FILES]

print('\n1. First import')
code, r1 = post(docs[0])
check('HTTP 200', code == 200, code)
check('status synced', r1.get('status') == 'synced', r1)
check('tasksProcessed is 144 (the key the add-in reads)',
      r1.get('tasksProcessed') == 144, r1)
check('144 tasks created', r1.get('created') == 144, r1)
check('no field changes on first import', r1.get('fieldChanges') == 0, r1)

print('\n2. Republish the same work twice')
for n, doc in ((2, docs[1]), (3, docs[2])):
    code, r = post(doc)
    check('file %d detected as duplicate' % n, r.get('status') == 'duplicate', r)
    check('file %d wrote zero changes' % n, r.get('fieldChanges') == 0, r)

print('\n3. One real edit')
edited = copy.deepcopy(docs[0])
edited['tasks'][2]['percentComplete'] = 75
edited['tasks'][4]['notes'] = 'Delayed by weather'
code, r3 = post(edited)
check('accepted', r3.get('status') == 'synced', r3)
check('exactly 2 tasks modified', r3.get('modified') == 2, r3)
check('exactly 2 field changes logged', r3.get('fieldChanges') == 2, r3)
check('142 tasks untouched', r3.get('unchanged') == 142, r3)

print('\n4. A new custom field appears')
withfield = copy.deepcopy(edited)
withfield['tasks'][6]['Text1'] = 'ABC-123'
code, r4 = post(withfield)
check('accepted', r4.get('status') == 'synced', r4)
check('one ADD logged', r4.get('fieldChanges') == 1, r4)

print('\n5. A deleted task')
deleted = copy.deepcopy(withfield)
gone = deleted['tasks'].pop(10)
code, r5 = post(deleted)
check('one task soft deleted', r5.get('deleted') == 1, r5)
check('tasksProcessed reflects the smaller payload',
      r5.get('tasksProcessed') == 143, r5)

print('\n6. A truncated payload must be refused')
trunc = copy.deepcopy(docs[0]); trunc['tasks'] = trunc['tasks'][:40]
code, r6 = post(trunc)
check('rejected with 409', code == 409, (code, r6))
check('reason is SUSPECTED_TRUNCATION', r6.get('error') == 'SUSPECTED_TRUNCATION', r6)
check('nothing was imported', r6.get('tasksProcessed') == 0, r6)

print('\n7. A malformed payload must be refused and kept')
badbody = {'fileGuid': GUID, 'schemaVersion': 2, 'taskCount': 144,
           'tasks': copy.deepcopy(docs[0]['tasks'][:40])}
r = requests.post(BASE + '/api/project/snapshot', headers=HEAD,
                  data=json.dumps(badbody), timeout=60)
r7 = r.json()
check('rejected with 422', r.status_code == 422, (r.status_code, r7))
check('reason is TASK_COUNT_MISMATCH', r7.get('error') == 'TASK_COUNT_MISMATCH', r7)
check('a batch id was still issued so the file is retained',
      r7.get('batchId') is not None, r7)

print('\n%d passed, %d failed' % (ok, fail))
print('\nInspect what was recorded:')
print("  SELECT status, reject_code, task_count_actual FROM ingest_batch "
      "WHERE file_guid='%s' ORDER BY batch_id;" % GUID)
print("  SELECT task_uid, field_name, old_value, new_value, change_type "
      "FROM task_field_change WHERE file_guid='%s' ORDER BY change_sk;" % GUID)
print("  SELECT field_name, display_name, non_empty_count FROM project_field "
      "WHERE file_guid='%s' AND non_empty_count > 0;" % GUID)
sys.exit(1 if fail else 0)
