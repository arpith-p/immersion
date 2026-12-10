# API (OpenAPI at `/docs`)
Auth: `POST /auth/register|login`, `GET /auth/me` (Bearer JWT).
Projects: `POST/GET /projects`, `GET/PATCH/DELETE /projects/{id}`.
Files: `POST /projects/{id}/files` (multipart), `GET .../files?kind=`, `GET .../files/{fid}/download`.
Jobs: `POST /projects/{id}/analyze` (202; body: file_id, pixels_per_meter | known_pixel_distance+known_real_meters, confirm_overwrite),
`POST /projects/{id}/generate`, `GET .../jobs`, `GET .../jobs/{jid}`.
IR: `GET /projects/{id}/ir[?version=]`, `GET .../ir/versions`, `PUT .../ir` (new manual version; `base_version` guards stale edits).
Model: `GET /projects/{id}/model[?version=]` (GLB).
Errors: `{"error": {"code", "message", "details?"}}`. Non-owned projects return 404.

Interior: `POST /projects/{id}/interior` body `{room_ids?: string[]}` -> `{version, placed, report[]}`; saves a new IR version with source `interior`.
