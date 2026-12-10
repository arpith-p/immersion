# Roadmap & release status

Current version: **0.13 (alpha) = 0.12 + rule-based interiors (a pulled-forward slice of 1.4). V1.0 is NOT complete.**

| Ver | Status | Notes |
|---|---|---|
| 0.1 Repo/env | Done | Frontend + backend start, `/health`, tests, `.env.example`, Docker files. **Docker images not built or run here (no Docker in sandbox).** |
| 0.2 DB/auth | Done | SQLite used in tests/dev; PostgreSQL via URL + compose **untested**. Alembic migration verified on SQLite only. |
| 0.3 Dashboard | Done (functional) | Login, register, projects, new project, project page. Account-settings page NOT built. Not browser-tested. |
| 0.4 Upload | Done | PNG/JPG/PDF, magic-byte check, size limit, immutable originals, auth-gated download. |
| 0.5 Preprocessing | Done | Tested on synthetic plans and a generated PDF only. No real scans tested. |
| 0.6 Detection experiments | **Partial** | Classical baseline + metrics only. CubiCasa5K/RPLAN/YOLO/PaddleOCR NOT evaluated (no network datasets/GPU). Licence notes in AI_PIPELINE.md. |
| 0.7 Geometry | Done (orthogonal only) | Calibration, snapping, polygonize, issue reporting. |
| 0.8 IR | Done | Schema 0.9.0, validation, one real migration, JSON Schema export. |
| 0.9 Editor | Done (basic) | Edit wall thickness/height, delete wall, add wall, edit openings, rename rooms; persisted as new versions; detection won't supersede edits without confirmation. Room outlines are NOT recomputed after wall changes. Not browser-tested. |
| 0.10 Procedural 3D | **Partial** | Pure-Python GLB (walls, openings, glass, floors, ceilings). **Blender automation not implemented.** |
| 0.11 Browser viewer | Done (unverified in browser) | Orbit + first-person with collision/floor detection written and type-checked/built; no real-browser run. |
| 0.12 Integration | Done on API level | Upload→GLB verified by API tests. Celery/Redis NOT used; FastAPI BackgroundTasks instead (jobs lost if server restarts mid-job). |
| 1.4 (slice) | **Partial, pulled forward** | Rule-based furniture for bedroom/living/dining/kitchen/bathroom rooms whose type the architect set; 13 procedural catalog items; door zones, front clearances, no overlaps; suggestions are `inferred`, editable, manual items survive re-layout; furniture in GLB and collidable in viewer. NOT done: recognising furniture in the drawing, materials/textures, lighting fixtures, decor, replacement from catalog UI, windows-aware bed placement, non-rectangular-room tuning, visual review in a real browser. |
| 1.0 | **Not met** | Needs real licensed residential plan acceptance test, browser E2E, ML-grade detection, door/window symbol detection. |

## Known issues / technical debt
- Interior layout quality is only verified on rectangular rooms (top-down renders reviewed by eye + constraint tests); L-shaped or tiny rooms may skip items. Furniture is not moved when walls are edited.
- Env vars were renamed `ARCHVISTA_*` -> `IMMERSION_*` with the app rename; update any existing `.env`.
- Wall detection is a classical baseline: orthogonal walls of similar thickness only; interior walls
  thinner than 40% of dominant thickness are dropped; hatched/filled walls may fail.
- Doors/windows are inferred only from gaps between collinear walls (confidence ≤0.45) and flagged for review.
- Corner z-fighting possible where wall boxes overlap (coplanar tops).
- No rate limiting, token revocation, email verification, password reset.
- Frontend has no component/E2E tests (only geometry helper unit tests).
- Local filesystem storage only (S3 adapter not written).

## Next recommended actions
1. Run Playwright E2E against the live stack and fix viewer issues.
2. Obtain a real licensed plan; build a ground-truth evaluation set; evaluate a CubiCasa5K-pretrained model.
3. Door/window symbol detection + OCR for dimension labels (auto scale calibration).
4. Move jobs to Celery/Redis; add S3 storage adapter; PostgreSQL CI.
