DairyAI migrations: immutable revisions. Never edit an applied migration.

- New database: `alembic -c alembic.ini upgrade head`.
- Existing *exact same* schema created by `create_pilot_schema`: verify with
  `python -m scripts.verify_alembic_baseline`, then mark the initial revision
  with `alembic -c alembic.ini stamp 0001_initial` (schema must match).
- Changes: update models, `alembic -c alembic.ini revision --autogenerate -m "..."`,
  REVIEW generated SQL, then run `alembic -c alembic.ini upgrade head`.
- See `ALEMBIC_LOCAL_GUIDE.md` at the repository root.
