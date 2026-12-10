# Architecture

```
frontend (Next.js/Three.js) ──HTTP/JSON──> backend (FastAPI)
                                              ├─ ai_engine        pixels in, pixel-space detections out
                                              ├─ geometry_engine  detections + scale -> metric geometry -> IR
                                              ├─ shared/ir.py     the contract (schema, validation, migration)
                                              └─ mesh_engine      validated IR -> deterministic GLB
```
Rule: AI never creates 3D objects. Only validated IR reaches `mesh_engine`.
The backend orchestrates (`app/services/pipeline.py`) and owns persistence/auth; engines are plain
Python packages with no web or DB dependencies and are tested independently.

Jobs: `analyze` (stages preprocess → detect → geometry → ir) and `generate`. Each stage updates `Job.stage`;
failures record the failing stage and a user-safe message, details go to logs. Nothing is persisted
(IR version, preview) until all stages succeed.

Versioning: `ir_versions` is append-only. Manual saves create `source=manual` versions. Re-running
detection over manual work returns 409 unless `confirm_overwrite=true`, and even then only appends.

Deviations from spec: Blender replaced by pure-Python procedural GLB (see blender_engine/README.md);
BackgroundTasks instead of Celery; SQLite for tests/dev.
