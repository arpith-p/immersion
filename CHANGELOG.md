# Changelog

## 0.13.0
- Renamed the product to **Immersion** (env prefix `IMMERSION_`).
- IR schema 0.10.0: `furniture` on floors (+ migration 0.9 -> 0.10), footprint validation.
- `interior_engine`: deterministic rule-based layout for bedroom, living, dining, kitchen, bathroom.
- `shared/furniture_catalog.py` (13 procedural items); GLB now contains furniture/upholstery/fixtures.
- `POST /projects/{id}/interior`; editor draws/moves/rotates/removes furniture; viewer collides with furniture.

## 0.12.0 — end-to-end alpha (unreleased)
- Backend: FastAPI, SQLAlchemy 2, Alembic, JWT auth (bcrypt), organizations, projects, uploads
  (magic-byte validation, size limit, immutable originals), background jobs with stage errors.
- AI/CV: preprocessing (PDF render, normalise, denoise, threshold, deskew, boundary, lines) and a
  classical wall-detection baseline with precision/recall evaluation.
- Geometry: scale calibration, door/window gap inference, corner snapping, room polygonization.
- IR schema 0.9.0 with provenance, validation, migration (0.8.0→0.9.0), append-only versions.
- mesh_engine: deterministic procedural walls/openings/floors/ceilings → GLB.
- Frontend: auth, dashboard, project workspace, plan editor, Three.js viewer (orbit + walk).
