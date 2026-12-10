# Testing
`pytest` at repo root. Engines (`tests/`): preprocessing (PNG, PDF, resolutions, deskew), detector precision/recall,
geometry (scale, rooms, openings, determinism), IR (validation, provenance, migration), mesh (GLB validity,
dimensions, openings, determinism, image→GLB). Backend (`backend/tests/`): migrations, auth, isolation, uploads
(valid/invalid/size/traversal), end-to-end jobs, manual edit protection, error hygiene.
Frontend: `npm run typecheck`, `npm test` (geometry helpers), `npm run build`. **No browser/E2E tests yet.**
