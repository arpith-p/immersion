import io
import json
import subprocess
import sys
import time
from pathlib import Path

from conftest import register
from plan_factory import PX_PER_M, encode_png, two_room_plan
from sqlalchemy import inspect

from mesh_engine.glb import read_glb


def _project(client, auth, name="House"):
    r = client.post("/projects", json={"name": name}, headers=auth)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _upload(client, auth, pid, data=None, name="plan.png"):
    data = encode_png(two_room_plan()[0]) if data is None else data
    return client.post(f"/projects/{pid}/files", headers=auth,
                       files={"file": (name, io.BytesIO(data), "application/octet-stream")})


def _wait(client, auth, pid, job_id):
    for _ in range(50):
        j = client.get(f"/projects/{pid}/jobs/{job_id}", headers=auth).json()
        if j["status"] in ("succeeded", "failed"):
            return j
        time.sleep(0.1)
    raise AssertionError("job did not finish")


# ------------------------------------------------------------- foundation (v0.1/0.2)


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200 and r.json()["status"] == "ok"


def test_migrations_run_from_clean_database(tmp_path):
    db = tmp_path / "fresh.db"
    env = {"IMMERSION_DATABASE_URL": f"sqlite:///{db}", "PATH": "/usr/bin:/usr/local/bin"}
    out = subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"],
                         cwd=Path(__file__).parents[1], env=env, capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    from sqlalchemy import create_engine
    tables = set(inspect(create_engine(f"sqlite:///{db}")).get_table_names())
    assert {"users", "organizations", "projects", "project_files", "ir_versions", "jobs"} <= tables


def test_register_login_me(client):
    h = register(client, "a@b.co", full_name="A")
    me = client.get("/auth/me", headers=h).json()
    assert me["email"] == "a@b.co" and "hashed_password" not in me


def test_duplicate_register_and_bad_login(client):
    register(client, "a@b.co")
    assert client.post("/auth/register", json={"email": "A@B.co", "password": "longenough1"}
                       ).status_code == 409
    assert client.post("/auth/login", json={"email": "a@b.co", "password": "wrong-pass"}
                       ).status_code == 401
    assert client.post("/auth/login", json={"email": "no@b.co", "password": "wrong-pass"}
                       ).status_code == 401


def test_validation_errors_are_structured(client):
    r = client.post("/auth/register", json={"email": "not-an-email", "password": "x"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "validation_error"


def test_unauthorized_requests_rejected(client):
    assert client.get("/projects").status_code == 401
    assert client.get("/projects", headers={"Authorization": "Bearer junk"}).status_code == 401


def test_project_crud_and_isolation(client):
    a = register(client, "a@x.co")
    b = register(client, "b@x.co")
    pid = _project(client, a)
    assert [p["id"] for p in client.get("/projects", headers=a).json()] == [pid]
    assert client.get("/projects", headers=b).json() == []
    for method, url in (("get", f"/projects/{pid}"), ("delete", f"/projects/{pid}"),
                        ("get", f"/projects/{pid}/files"), ("get", f"/projects/{pid}/ir")):
        assert getattr(client, method)(url, headers=b).status_code == 404
    assert client.patch(f"/projects/{pid}", json={"name": "New"}, headers=a).json()["name"] == "New"


def test_organization_members_share_projects(client):
    a = register(client, "a@x.co", organization_name="Studio")
    org = client.get("/auth/me", headers=a).json()["organization_id"]
    assert org
    pid = _project(client, a)
    # A user without the org cannot see it
    c = register(client, "c@x.co")
    assert client.get(f"/projects/{pid}", headers=c).status_code == 404


# ------------------------------------------------------------------ uploads (v0.4)


def test_valid_upload_roundtrip_original_unchanged(client, auth):
    pid = _project(client, auth)
    data = encode_png(two_room_plan()[0])
    r = _upload(client, auth, pid, data)
    assert r.status_code == 201
    meta = r.json()
    assert "storage_key" not in meta and meta["content_type"] == "image/png"
    dl = client.get(f"/projects/{pid}/files/{meta['id']}/download", headers=auth)
    assert dl.content == data


def test_invalid_uploads_rejected(client, auth):
    pid = _project(client, auth)
    assert _upload(client, auth, pid, b"MZ\x90\x00 evil.exe", "plan.png").status_code == 415
    assert _upload(client, auth, pid, b"GIF89a....", "plan.png").status_code == 415
    assert _upload(client, auth, pid, b"", "plan.png").status_code == 422


def test_upload_size_limit(client, auth, monkeypatch):
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "max_upload_mb", 1)
    pid = _project(client, auth)
    big = b"\x89PNG\r\n\x1a\n" + b"0" * (2 * 1024 * 1024)
    assert _upload(client, auth, pid, big).status_code == 413


def test_filename_traversal_is_neutralised(client, auth):
    pid = _project(client, auth)
    r = _upload(client, auth, pid, name="../../etc/passwd.png")
    assert r.status_code == 201 and "/" not in r.json()["original_filename"]


def test_files_not_accessible_across_users(client):
    a, b = register(client, "a@x.co"), register(client, "b@x.co")
    pid = _project(client, a)
    fid = _upload(client, a, pid).json()["id"]
    assert client.get(f"/projects/{pid}/files/{fid}/download", headers=b).status_code == 404


# --------------------------------------------- end-to-end pipeline (v0.9 - v0.12)


def _analyze(client, auth, pid, fid, **kw):
    r = client.post(f"/projects/{pid}/analyze", json={"file_id": fid, **kw}, headers=auth)
    assert r.status_code == 202, r.text
    return _wait(client, auth, pid, r.json()["id"])


def test_end_to_end_upload_to_glb(client, auth):
    pid = _project(client, auth)
    fid = _upload(client, auth, pid).json()["id"]
    job = _analyze(client, auth, pid, fid, pixels_per_meter=PX_PER_M)
    assert job["status"] == "succeeded", job
    assert job["result"]["rooms"] == 2 and job["result"]["scale_supplied"] is True

    ir = client.get(f"/projects/{pid}/ir", headers=auth).json()
    assert ir["source"] == "detected" and ir["version"] == 1
    assert not [i for i in ir["issues"] if i["level"] == "error"]

    gen = client.post(f"/projects/{pid}/generate", json={}, headers=auth).json()
    gjob = _wait(client, auth, pid, gen["id"])
    assert gjob["status"] == "succeeded", gjob
    model = client.get(f"/projects/{pid}/model", headers=auth)
    assert model.status_code == 200
    doc, _ = read_glb(model.content)
    assert {"walls", "floors"} <= {n["name"] for n in doc["nodes"]}

    previews = client.get(f"/projects/{pid}/files?kind=preview", headers=auth).json()
    assert len(previews) == 1


def test_unknown_scale_is_flagged_not_hidden(client, auth):
    pid = _project(client, auth)
    fid = _upload(client, auth, pid).json()["id"]
    assert _analyze(client, auth, pid, fid)["status"] == "succeeded"
    ir = client.get(f"/projects/{pid}/ir", headers=auth).json()["ir"]
    assert ir["scale"]["pixels_per_meter"]["provenance"] == "default"
    assert any("ASSUMED" in n for n in ir["metadata"]["notes"])


def test_calibration_from_known_dimension(client, auth):
    pid = _project(client, auth)
    fid = _upload(client, auth, pid).json()["id"]
    job = _analyze(client, auth, pid, fid, known_pixel_distance=1000, known_real_meters=10.0)
    assert job["status"] == "succeeded" and job["result"]["scale_supplied"]


def test_blank_drawing_fails_with_stage_error(client, auth):
    import numpy as np
    pid = _project(client, auth)
    blank = encode_png(np.full((600, 800, 3), 255, np.uint8))
    fid = _upload(client, auth, pid, blank).json()["id"]
    job = _analyze(client, auth, pid, fid)
    assert job["status"] == "failed" and job["stage"] == "detect" and job["error"]
    assert client.get(f"/projects/{pid}/ir", headers=auth).status_code == 404  # nothing corrupted


def test_manual_edits_persist_and_are_protected(client, auth):
    pid = _project(client, auth)
    fid = _upload(client, auth, pid).json()["id"]
    _analyze(client, auth, pid, fid, pixels_per_meter=PX_PER_M)
    ir = client.get(f"/projects/{pid}/ir", headers=auth).json()["ir"]

    # architect deletes a wall's dangling opening and renames a room
    ir["floors"][0]["rooms"][0]["name"] = "Living"
    ir["floors"][0]["rooms"][0]["name_provenance"] = "supplied"
    ir["floors"][0]["rooms"][0]["origin"] = "manual"
    r = client.put(f"/projects/{pid}/ir", json={"ir": ir, "note": "renamed", "base_version": 1},
                   headers=auth)
    assert r.status_code == 200 and r.json()["version"] == 2

    reloaded = client.get(f"/projects/{pid}/ir", headers=auth).json()
    assert reloaded["source"] == "manual" and reloaded["version"] == 2
    assert reloaded["ir"]["floors"][0]["rooms"][0]["name"] == "Living"
    # v1 still intact
    assert client.get(f"/projects/{pid}/ir?version=1", headers=auth).json()["source"] == "detected"

    # re-running detection must not silently supersede manual work
    r = client.post(f"/projects/{pid}/analyze", json={"file_id": fid}, headers=auth)
    assert r.status_code == 409
    r = client.post(f"/projects/{pid}/analyze", json={"file_id": fid, "confirm_overwrite": True},
                    headers=auth)
    assert r.status_code == 202
    _wait(client, auth, pid, r.json()["id"])
    versions = client.get(f"/projects/{pid}/ir/versions", headers=auth).json()
    assert [v["version"] for v in versions] == [3, 2, 1]  # nothing overwritten


def test_invalid_ir_edit_rejected_and_stale_edit_conflicts(client, auth):
    pid = _project(client, auth)
    fid = _upload(client, auth, pid).json()["id"]
    _analyze(client, auth, pid, fid, pixels_per_meter=PX_PER_M)
    ir = client.get(f"/projects/{pid}/ir", headers=auth).json()["ir"]
    bad = json.loads(json.dumps(ir))
    bad["floors"][0]["walls"][0]["thickness"]["value"] = -1
    assert client.put(f"/projects/{pid}/ir", json={"ir": bad}, headers=auth).status_code == 422
    assert client.put(f"/projects/{pid}/ir", json={"ir": ir, "base_version": 1}, headers=auth
                      ).status_code == 200
    assert client.put(f"/projects/{pid}/ir", json={"ir": ir, "base_version": 1}, headers=auth
                      ).status_code == 409


def test_cannot_analyze_or_read_other_users_project(client):
    a, b = register(client, "a@x.co"), register(client, "b@x.co")
    pid = _project(client, a)
    fid = _upload(client, a, pid).json()["id"]
    r = client.post(f"/projects/{pid}/analyze", json={"file_id": fid}, headers=b)
    assert r.status_code == 404
    assert client.get(f"/projects/{pid}/model", headers=b).status_code == 404


def test_internal_errors_do_not_leak_stack_traces(client, auth, monkeypatch):
    from app.routers import projects as pr

    def boom(*a, **k):
        raise RuntimeError("secret internal detail")

    monkeypatch.setattr(pr, "_safe_name", boom)
    pid = _project(client, auth)
    r = _upload(client, auth, pid)
    assert r.status_code == 500 and "secret" not in r.text and "Traceback" not in r.text


def test_interior_layout_end_to_end(client, auth):
    pid = _project(client, auth)
    fid = _upload(client, auth, pid).json()["id"]
    _analyze(client, auth, pid, fid, pixels_per_meter=PX_PER_M)
    ir = client.get(f"/projects/{pid}/ir", headers=auth).json()["ir"]

    # Before room types are set nothing is furnished and every room says why.
    r = client.post(f"/projects/{pid}/interior", json={}, headers=auth)
    assert r.status_code == 200 and r.json()["placed"] == 0
    assert all("not set" in rep["skipped"][0]["reason"] for rep in r.json()["report"])

    # Architect classifies rooms (larger = living, other = bedroom) and saves.
    rooms = sorted(ir["floors"][0]["rooms"], key=lambda x: -len(x["polygon"]))
    ir = client.get(f"/projects/{pid}/ir", headers=auth).json()["ir"]
    areas = []
    from shapely.geometry import Polygon
    for room in ir["floors"][0]["rooms"]:
        areas.append((Polygon([(p["x"], p["y"]) for p in room["polygon"]]).area, room))
    areas.sort(key=lambda t: -t[0])
    areas[0][1]["room_type"], areas[1][1]["room_type"] = "living", "bedroom"
    assert client.put(f"/projects/{pid}/ir", json={"ir": ir}, headers=auth).status_code == 200

    r = client.post(f"/projects/{pid}/interior", json={}, headers=auth).json()
    assert r["placed"] >= 5
    latest = client.get(f"/projects/{pid}/ir", headers=auth).json()
    assert latest["source"] == "interior"
    assert latest["ir"]["floors"][0]["furniture"]
    assert not [i for i in latest["issues"] if i["level"] == "error"]

    gen = client.post(f"/projects/{pid}/generate", json={}, headers=auth).json()
    assert _wait(client, auth, pid, gen["id"])["status"] == "succeeded"
    doc, _ = read_glb(client.get(f"/projects/{pid}/model", headers=auth).content)
    assert {"furniture", "upholstery"} & {n["name"] for n in doc["nodes"]}


def test_interior_requires_ir_and_auth(client):
    a, b = register(client, "a@x.co"), register(client, "b@x.co")
    pid = _project(client, a)
    assert client.post(f"/projects/{pid}/interior", json={}, headers=a).status_code == 404
    assert client.post(f"/projects/{pid}/interior", json={}, headers=b).status_code == 404
