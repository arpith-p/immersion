# Immersion

AI-assisted conversion of 2D residential floor plans into editable, browser-walkable 3D models.

**Status: v0.12 (end-to-end alpha). See `docs/ROADMAP.md` for what is and is not done.**
V1.0 has NOT been reached: it requires a real-plan acceptance test and ML-grade recognition.

## Pipeline
upload → preprocess (OpenCV) → wall detection (classical baseline) → geometry (Shapely) →
versioned IR (provenance-tagged) → architect review/edit → procedural 3D → GLB → Three.js viewer.

## Quick start (no Docker)
```bash
# backend
python -m venv .venv && source .venv/bin/activate
pip install -r backend/requirements.txt
cp .env.example .env
export PYTHONPATH=$PWD:$PWD/backend
cd backend && alembic upgrade head && uvicorn app.main:app --reload   # http://localhost:8000/docs

# frontend (new terminal)
cd frontend && npm install && npm run dev                             # http://localhost:3000
```
Docker: `cp .env.example .env && docker compose up --build`.

## Tests
`pytest` (from repo root) · `cd frontend && npm run typecheck && npm test && npm run build`

## Supported input (honest scope)
Clean, dimensioned, **axis-aligned, single-floor** residential plans (PNG/JPG/PDF first page).
Not supported yet: angled/curved walls, scanned/photographed plans, symbol-based door/window
detection, stairs, multiple floors, DXF/DWG/IFC, furniture, sharing, billing.

## Layout
`backend/` API · `ai_engine/` preprocessing + detection · `geometry_engine/` metric geometry + IR build ·
`shared/` IR schema · `mesh_engine/` procedural GLB · `frontend/` Next.js app · `docs/`
