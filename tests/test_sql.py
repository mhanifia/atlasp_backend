import os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fixtures')
import json, glob, copy, datetime, sys, re
import sqlglot
import atlasp as A

ok, fail = 0, 0
def check(label, cond, extra=''):
    global ok, fail
    if cond: ok += 1; print('  PASS  %s' % label)
    else: fail += 1; print('  FAIL  %s %s' % (label, extra))

SEEN = []

class FakeCursor:
    """Records SQL, validates it as MySQL, and checks placeholder/param counts."""
    def __init__(self, existing): self.existing = existing; self.lastrowid = 1; self._rows = []
    def execute(self, sql, params=None):
        SEEN.append((sql, params, False))
        self._rows = self._route(sql)
        self.lastrowid += 1
    def executemany(self, sql, seq):
        SEEN.append((sql, seq[0] if seq else None, True)); self._rows = []
    def fetchone(self): return self._rows[0] if self._rows else None
    def fetchall(self): return self._rows
    def _route(self, sql):
        s = ' '.join(sql.split()).upper()
        if s.startswith('SELECT') and 'FROM TASK_CURRENT' in s and 'COUNT(' not in s:
            return list(self.existing.values())
        if 'COUNT(*) AS LIVE' in s: return [{'live': len(self.existing)}]
        return []

def placeholders(sql): return sql.count('%s')

print('\n1. Every generated statement is valid MySQL')
files = sorted(glob.glob(os.path.join(FIXTURES, '0_2026*.json')))
raw = json.load(open(files[0]))
snap = A.normalize_payload({'fileGuid': 'F-TEST', 'userName': 'aamir',
                            'tasks': copy.deepcopy(raw['tasks'])})

cur = FakeCursor({})
A.apply_snapshot(cur, snap, 1, 1, datetime.datetime.utcnow())
check('insert path produced statements', len(SEEN) > 0)

bad_syntax, bad_params = [], []
for sql, params, many in SEEN:
    probe = re.sub(r'%s', 'NULL', sql)
    try: sqlglot.parse_one(probe, dialect='mysql')
    except Exception as e: bad_syntax.append((sql[:70], str(e)[:80]))
    if params is not None:
        n = len(params) if isinstance(params, (list, tuple)) else 1
        if n != placeholders(sql): bad_params.append((sql[:70], placeholders(sql), n))
check('all SQL parses as MySQL', not bad_syntax, bad_syntax[:3])
check('placeholder count matches params everywhere', not bad_params, bad_params[:3])
print('     statements exercised on insert path: %d' % len(SEEN))

print('\n2. Update, delete and restore paths')
existing = {}
for t in snap['tasks'][:5]:
    row = {'task_sk': t['task_uid'], 'task_uid': t['task_uid'],
           'content_hash': t['content_hash'], 'revision_no': 1, 'is_deleted': 0,
           'fields': json.dumps(t['fields'], default=str)}
    for c in A.TASK_COLUMNS: row[c] = None
    existing[t['task_uid']] = row
existing[snap['tasks'][0]['task_uid']]['content_hash'] = 'stale'
existing[snap['tasks'][1]['task_uid']]['is_deleted'] = 1
existing[999999] = dict(existing[snap['tasks'][2]['task_uid']],
                        task_sk=999999, task_uid=999999, is_deleted=0)

SEEN.clear()
cur2 = FakeCursor(existing)
stats = A.apply_snapshot(cur2, snap, 2, 1, datetime.datetime.utcnow())
check('modified detected', stats['modified'] == 1, stats)
check('restored detected', stats['restored'] == 1, stats)
check('deleted detected', stats['deleted'] == 1, stats)
check('unchanged detected', stats['unchanged'] == 3, stats)
check('created counts the rest', stats['created'] == 144 - 5, stats)
check('totals reconcile to 144',
      stats['created'] + stats['modified'] + stats['restored'] + stats['unchanged'] == 144,
      stats)

bad2 = []
for sql, params, many in SEEN:
    probe = re.sub(r'%s', 'NULL', sql)
    try: sqlglot.parse_one(probe, dialect='mysql')
    except Exception as e: bad2.append((sql[:70], str(e)[:80]))
    if params is not None:
        n = len(params) if isinstance(params, (list, tuple)) else 1
        if n != placeholders(sql): bad2.append((sql[:70], 'params', placeholders(sql), n))
check('update path SQL all valid', not bad2, bad2[:3])
print('     statements exercised on update path: %d' % len(SEEN))

print('\n3. Column list built by concatenation stays aligned')
ins = [s for s, p, m in SEEN if s.startswith('INSERT INTO task_current')][0]
check('task_current insert lists all hot columns',
      all(c in ins for c in A.TASK_COLUMNS))
hist = [s for s, p, m in SEEN if s.startswith('INSERT INTO task_history')][0]
check('task_history insert lists all hot columns',
      all(c in hist for c in A.TASK_COLUMNS))
upd = [s for s, p, m in SEEN if s.startswith('UPDATE task_current SET task_id')][0]
check('update assigns every hot column',
      upd.count('= %s') >= len(A.TASK_COLUMNS))

print('\n%d passed, %d failed' % (ok, fail))
sys.exit(1 if fail else 0)
