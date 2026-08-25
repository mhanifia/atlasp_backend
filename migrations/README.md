# Database migrations

Plain SQL migrations for the AtlasP database. There is no ORM migration tool, so
schema changes are tracked here as ordered `.sql` files and the database can be
rebuilt from scratch by applying them in order.

## Convention

- One file per change, named `NNN_short_description.sql`, zero padded and increasing.
- Files are applied in filename order.
- Never edit a file that has already been applied to a shared environment. Add a new
  one instead.
- Migrations contain no `CREATE DATABASE` and no `USE`. The connection already points
  at the right database, so a stray `USE` could send a migration to the wrong one.
- Migrations do not record themselves. `apply.py` owns the `schema_migrations` table
  and writes the row only after every statement in the file succeeded.

## Files

| File | Purpose |
|------|---------|
| `001_baseline_schema.sql` | AtlasP Data Model V2 baseline. 16 tables, 3 views, and 177 seeded rows in `field_catalog` covering the full MS Project custom field set. |

## Applying

Create the database once on the Cloud SQL instance, then let the runner build it:

```sql
CREATE DATABASE atlasp DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
```

**Option A, the runner.** Reuses the same `.env` connection as `atlasp.py` and only
applies what is new. Always dry run first, it prints the target host and database:

```bash
python migrations/apply.py --dry-run
python migrations/apply.py
```

**Option B, manual.**

```bash
mysql -h <host> -P <port> -u <user> -p atlasp < migrations/001_baseline_schema.sql
```

If you apply manually, record it yourself so the runner does not repeat it:

```sql
INSERT INTO schema_migrations (filename) VALUES ('001_baseline_schema.sql');
```

## Notes

- MySQL DDL auto-commits, so a file is not atomic. If one fails partway it is left
  unrecorded, so fix the cause and re-run.
- `001_baseline_schema.sql` needs MySQL 8.0.16 or later. It uses two `CHECK`
  constraints, and older 8.0 releases parse them but silently ignore them.
- Cloud SQL rejects unencrypted connections when Require SSL is on. Set `DATABASE_CA`
  in `.env` to the downloaded `server-ca.pem` if the connection is refused.
