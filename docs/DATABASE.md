# Database
Tables: organizations, users, projects, project_files (kind original|preview|model), ir_versions (append-only,
unique project+version), jobs. UUID string keys. Alembic migration `0001`. Tested on SQLite; PostgreSQL via
`ARCHVISTA_DATABASE_URL` (driver `psycopg`) not yet exercised.
