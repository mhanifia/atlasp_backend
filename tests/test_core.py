import os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fixtures')
import json, glob, copy, datetime, sys
from decimal import Decimal
import atlasp as A

FILES = sorted(glob.glob(os.path.join(FIXTURES, '0_2026*.json')))
raw = [json.load(open(f)) for f in FILES]
ok, fail = 0, 0

def check(label, cond, extra=''):
    global ok, fail
    if cond:
        ok += 1; print('  PASS  %s' % label)
    else:
        fail += 1; print('  FAIL  %s %s' % (label, extra))

def as_v1(doc):
    return {'fileGuid': 'F-TEST', 'userId': 'u-1', 'userName': 'aamir',
            'tasks': copy.deepcopy(doc['tasks']), 'assignments': [], 'dependencies': []}

print('\n1. The three real exports')
snaps = [A.normalize_payload(as_v1(d)) for d in raw]
check('all parse to 144 tasks', all(s['raw_task_count'] == 144 for s in snaps))
check('exportedAt differs across files',
      len({d['exportedAt'] for d in raw}) == 3)
check('payload_hash identical despite different exportedAt',
      len({s['payload_hash'] for s in snaps}) == 1,
      {s['payload_hash'][:12] for s in snaps})
check('every task hash stable across files',
      [t['content_hash'] for t in snaps[0]['tasks']] ==
      [t['content_hash'] for t in snaps[2]['tasks']])

print('\n2. Dates are never shifted')
t0 = snaps[0]['tasks'][0]
check('naive local start kept exactly',
      t0['start_dt'] == datetime.datetime(2020, 8, 3, 8, 0, 0), t0['start_dt'])
check('UTC exportedAt with 7 fractional digits parsed',
      A.parse_dt('2026-08-21T06:26:38.9880528Z') ==
      datetime.datetime(2026, 8, 21, 6, 26, 38, 988052))
check('offset time converted to UTC',
      A.parse_dt('2026-08-21T11:26:38+05:00') ==
      datetime.datetime(2026, 8, 21, 6, 26, 38))
check('junk date is None', A.parse_dt('not a date') is None)

print('\n3. is_empty matches the column hiding rule')
check('None empty', A.is_empty(None))
check('blank string empty', A.is_empty('   '))
check('empty list empty', A.is_empty([]))
check('zero is NOT empty', not A.is_empty(0))
check('false is NOT empty', not A.is_empty(False))
check('percentComplete 0.0 survives as a value',
      A.canon_value(Decimal('0.0')) == '0')
check('50000.00 keeps plain notation', A.canon_value(Decimal('50000.00')) == '50000')

print('\n4. Diff engine')
base = snaps[0]['tasks'][2]
cat = set(A.CATALOG_NAME.get(k, k) for k in base['provided'])
check('identical task yields zero changes',
      A.diff_task(base['comparable'], base['comparable'], cat, 1) == [])

edited = copy.deepcopy(raw[0]['tasks'][2]); edited['percentComplete'] = 75
new = A.normalize_task(edited, 1)
d = A.diff_task(base['comparable'], new['comparable'], cat, 1)
check('one edited field yields exactly one change', len(d) == 1, d)
check('change is a MODIFY of PercentComplete',
      d and d[0]['field_name'] == 'PercentComplete' and d[0]['change_type'] == 'MODIFY'
      and d[0]['old_value'] == '0' and d[0]['new_value'] == '75', d)
check('content hash moved', new['content_hash'] != base['content_hash'])

added = copy.deepcopy(raw[0]['tasks'][2]); added['Text1'] = 'ABC-123'
na = A.normalize_task(added, 1)
da = A.diff_task(base['comparable'], na['comparable'],
                 set(A.CATALOG_NAME.get(k, k) for k in na['provided']), 1)
check('new custom field is an ADD',
      len(da) == 1 and da[0]['field_name'] == 'Text1' and da[0]['change_type'] == 'ADD', da)
check('custom field lands in the JSON bag, not a column',
      na['fields'].get('Text1') == 'ABC-123' and 'Text1' not in A.HOT_FIELDS)

print('\n5. v1 absent key vs v2 explicit null')
dropped = copy.deepcopy(raw[0]['tasks'][2]); dropped.pop('notes')
nv1 = A.normalize_task(dropped, 1)
d1 = A.diff_task({'Notes': 'something'}, nv1['comparable'],
                 set(A.CATALOG_NAME.get(k, k) for k in nv1['provided']), 1)
check('v1 missing key produces NO clear', all(c['field_name'] != 'Notes' for c in d1), d1)
nulled = copy.deepcopy(raw[0]['tasks'][2]); nulled['notes'] = None
nv2 = A.normalize_task(nulled, 2)
d2 = A.diff_task({'Notes': 'something'}, nv2['comparable'],
                 set(A.CATALOG_NAME.get(k, k) for k in nv2['provided']), 2)
check('v2 explicit null produces a CLEAR',
      any(c['field_name'] == 'Notes' and c['change_type'] == 'CLEAR' for c in d2), d2)

print('\n6. Validation and rejection')
check('clean payload has no errors', A.validate_snapshot(snaps[0]) == [])
bad = as_v1(raw[0]); bad['tasks'] = bad['tasks'][:50]; bad['taskCount'] = 144
bad['schemaVersion'] = 2
e = A.validate_snapshot(A.normalize_payload(bad))
check('v2 taskCount mismatch is rejected',
      any(x['error_code'] == 'TASK_COUNT_MISMATCH' for x in e), e)
nouid = as_v1(raw[0]); nouid['tasks'][5].pop('uid')
e2 = A.validate_snapshot(A.normalize_payload(nouid))
check('missing uid is rejected',
      any(x['error_code'] == 'MISSING_REQUIRED_KEY' for x in e2), e2)
dup = as_v1(raw[0]); dup['tasks'][7]['uid'] = dup['tasks'][6]['uid']
e3 = A.validate_snapshot(A.normalize_payload(dup))
check('duplicate uid is rejected',
      any(x['error_code'] == 'DUPLICATE_TASK_UID' for x in e3), e3)
empty = as_v1(raw[0]); empty['tasks'] = []
check('empty task list is rejected',
      any(x['error_code'] == 'EMPTY_TASK_LIST'
          for x in A.validate_snapshot(A.normalize_payload(empty))))

print('\n7. Truncation changes the fingerprint')
trunc = A.normalize_payload({'fileGuid': 'F-TEST',
                             'tasks': copy.deepcopy(raw[0]['tasks'][:100])})
check('shorter payload hashes differently',
      trunc['payload_hash'] != snaps[0]['payload_hash'])

print('\n%d passed, %d failed' % (ok, fail))
sys.exit(1 if fail else 0)
