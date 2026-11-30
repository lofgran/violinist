# Database migrations

How the database changes over time without losing your data.

- `../schema.sql` always describes the **newest** schema. A brand-new database is
  created from it and stamped with the newest version number.
- Each change after v1 is also one file here: `002_<what>.sql`, `003_<what>.sql`, …
  (three digits, underscore, lowercase name). These upgrade **existing** databases.
- On start, `db.py` reads `PRAGMA user_version` from `violinist.db` and runs every
  file with a higher number, in order, each in one transaction, then sets
  `user_version` to that number.

## Adding a change

1. Write `migrations/00N_<what>.sql` with the `ALTER TABLE` / `CREATE TABLE` statements.
   Comment each new column with meaning + units.
2. Make the same change in `schema.sql` (so new databases match) and update the
   version number in its top comment.
3. Add a test in `tests/backend/test_db.py` that upgrades an old database.
4. Back up before running the app on real data (Settings → Back up now).

Never edit a migration that has already run on your real database; add a new one.
