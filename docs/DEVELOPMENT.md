# Development
- Python 3.11+ (tested 3.13), Node 22. `pip install -r backend/requirements.txt`.
- Tests need `PYTHONPATH` handled by `pytest.ini` (`pythonpath = . backend tests`). Run `pytest` at repo root.
- Lint: `ruff check .`. Frontend: `npm run typecheck`, `npm test`, `npm run build`.
- Migrations: `cd backend && alembic revision --autogenerate -m msg && alembic upgrade head`.
- `tests/plan_factory.py` generates synthetic plans with ground truth; it is test-only.
