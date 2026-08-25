# Tests

| File | Touches the database | Run it |
|---|---|---|
| `test_core.py` | No | `../venv/bin/python tests/test_core.py` |
| `test_sql.py` | No | `../venv/bin/python tests/test_sql.py` |
| `verify_replay.py` | **Yes, it writes** | `../venv/bin/python tests/verify_replay.py http://127.0.0.1:5055` |

`test_core.py` and `test_sql.py` are offline. They run anywhere, need no server and no database, and are safe to run at any time.

`verify_replay.py` is an integration script, not an offline test. It posts the real sample exports at a running server, which imports tasks, writes audit rows and creates a project. Point it only at a database you are willing to have written to. It uses a fresh random file_guid each run unless you pass one as the third argument.

## fixtures/

The three real MS Project exports of `Commercial Construction.mpp`, 144 tasks each.
They are byte identical apart from `exportedAt`, which is exactly the case that breaks
a naive import, so they are the most useful test data available. All three test files
read from here.
