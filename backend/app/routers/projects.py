import hashlib
import re
import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, UploadFile
from fastapi.responses import Response
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from interior_engine.layout import furnish
from shared.ir import IRValidationError, assert_valid, dump_ir, load_ir, validate_integrity

from ..config import get_settings
from ..db import get_db
from ..deps import current_user, get_owned_project
from ..models import IRVersion, Job, Project, ProjectFile, User
from ..schemas import (
    AnalyzeIn,
    FileOut,
    GenerateIn,
    InteriorIn,
    IRSaveIn,
    IRVersionOut,
    JobOut,
    ProjectIn,
    ProjectOut,
    ProjectPatch,
)
from ..services.pipeline import next_version, run_job
from ..storage import get_storage

router = APIRouter(tags=["projects"])

_SIGNATURES = {
    b"\x89PNG\r\n\x1a\n": ("image/png", "png"),
    b"\xff\xd8\xff": ("image/jpeg", "jpg"),
    b"%PDF-": ("application/pdf", "pdf"),
}


def _sniff(head: bytes) -> tuple[str, str] | None:
    for sig, info in _SIGNATURES.items():
        if head.startswith(sig):
            return info
    return None


def _safe_name(name: str | None) -> str:
    base = (name or "upload").replace("\\", "/").split("/")[-1]
    return re.sub(r"[^\w.\- ]", "_", base)[:200] or "upload"


# ------------------------------------------------------------------ projects


@router.post("/projects", response_model=ProjectOut, status_code=201)
def create_project(body: ProjectIn, user: User = Depends(current_user),
                   db: Session = Depends(get_db)):
    project = Project(name=body.name, description=body.description, owner_id=user.id,
                      organization_id=user.organization_id)
    db.add(project)
    db.commit()
    return project


@router.get("/projects", response_model=list[ProjectOut])
def list_projects(user: User = Depends(current_user), db: Session = Depends(get_db)):
    cond = Project.owner_id == user.id
    if user.organization_id:
        cond = or_(cond, Project.organization_id == user.organization_id)
    return db.scalars(select(Project).where(cond).order_by(Project.updated_at.desc())).all()


@router.get("/projects/{project_id}", response_model=ProjectOut)
def get_project(project_id: str, user: User = Depends(current_user),
                db: Session = Depends(get_db)):
    return get_owned_project(project_id, user, db)


@router.patch("/projects/{project_id}", response_model=ProjectOut)
def patch_project(project_id: str, body: ProjectPatch, user: User = Depends(current_user),
                  db: Session = Depends(get_db)):
    p = get_owned_project(project_id, user, db)
    for k, v in body.model_dump(exclude_unset=True).items():
        if v is not None:
            setattr(p, k, v)
    db.commit()
    return p


@router.delete("/projects/{project_id}", status_code=204)
def delete_project(project_id: str, user: User = Depends(current_user),
                   db: Session = Depends(get_db)):
    p = get_owned_project(project_id, user, db)
    if p.owner_id != user.id:
        raise HTTPException(status_code=403, detail="Only the owner can delete a project")
    db.delete(p)
    db.commit()


# ------------------------------------------------------------------ files


@router.post("/projects/{project_id}/files", response_model=FileOut, status_code=201)
async def upload_file(project_id: str, file: UploadFile = File(...),
                      user: User = Depends(current_user), db: Session = Depends(get_db)):
    project = get_owned_project(project_id, user, db)
    limit = get_settings().max_upload_mb * 1024 * 1024
    chunks, size = [], 0
    while chunk := await file.read(1024 * 1024):
        size += len(chunk)
        if size > limit:
            raise HTTPException(status_code=413,
                                detail=f"File exceeds {get_settings().max_upload_mb} MB limit")
        chunks.append(chunk)
    data = b"".join(chunks)
    if not data:
        raise HTTPException(status_code=422, detail="Empty file")
    info = _sniff(data[:16])
    if info is None:  # content-based check; client-declared type/extension is not trusted
        raise HTTPException(status_code=415, detail="Unsupported file type. Use PNG, JPG or PDF")
    content_type, ext = info
    key = f"{project.id}/{uuid.uuid4()}.{ext}"
    get_storage().put(key, data)
    pf = ProjectFile(project_id=project.id, kind="original", storage_key=key,
                     original_filename=_safe_name(file.filename), content_type=content_type,
                     size_bytes=size, sha256=hashlib.sha256(data).hexdigest())
    db.add(pf)
    db.commit()
    return pf


@router.get("/projects/{project_id}/files", response_model=list[FileOut])
def list_files(project_id: str, kind: str | None = None, user: User = Depends(current_user),
               db: Session = Depends(get_db)):
    get_owned_project(project_id, user, db)
    q = select(ProjectFile).where(ProjectFile.project_id == project_id)
    if kind:
        q = q.where(ProjectFile.kind == kind)
    return db.scalars(q.order_by(ProjectFile.created_at)).all()


@router.get("/projects/{project_id}/files/{file_id}/download")
def download_file(project_id: str, file_id: str, user: User = Depends(current_user),
                  db: Session = Depends(get_db)):
    get_owned_project(project_id, user, db)
    pf = db.get(ProjectFile, file_id)
    if pf is None or pf.project_id != project_id:
        raise HTTPException(status_code=404, detail="File not found")
    return Response(
        get_storage().get(pf.storage_key), media_type=pf.content_type,
        headers={"Content-Disposition": f'inline; filename="{_safe_name(pf.original_filename)}"',
                 "X-Content-Type-Options": "nosniff"},
    )


# ------------------------------------------------------------------ jobs


def _enqueue(db: Session, project_id: str, kind: str, params: dict, user: User,
             tasks: BackgroundTasks) -> Job:
    job = Job(project_id=project_id, kind=kind, params=params, created_by=user.id)
    db.add(job)
    db.commit()
    tasks.add_task(run_job, job.id)
    return job


@router.post("/projects/{project_id}/analyze", response_model=JobOut, status_code=202)
def analyze(project_id: str, body: AnalyzeIn, tasks: BackgroundTasks,
            user: User = Depends(current_user), db: Session = Depends(get_db)):
    get_owned_project(project_id, user, db)
    src = db.get(ProjectFile, body.file_id)
    if src is None or src.project_id != project_id or src.kind != "original":
        raise HTTPException(status_code=404, detail="File not found")
    latest = db.scalars(select(IRVersion).where(IRVersion.project_id == project_id)
                        .order_by(IRVersion.version.desc()).limit(1)).first()
    if latest and latest.source == "manual" and not body.confirm_overwrite:
        raise HTTPException(
            status_code=409,
            detail="This project has manual edits. Re-running detection creates a new version "
                   "that supersedes them; resend with confirm_overwrite=true to proceed "
                   "(previous versions are kept).",
        )
    if (body.known_pixel_distance is None) != (body.known_real_meters is None):
        raise HTTPException(status_code=422, detail="Provide both known_pixel_distance and "
                                                    "known_real_meters")
    params = body.model_dump(exclude={"confirm_overwrite"})
    return _enqueue(db, project_id, "analyze", params, user, tasks)


@router.post("/projects/{project_id}/generate", response_model=JobOut, status_code=202)
def generate(project_id: str, body: GenerateIn, tasks: BackgroundTasks,
             user: User = Depends(current_user), db: Session = Depends(get_db)):
    get_owned_project(project_id, user, db)
    return _enqueue(db, project_id, "generate", body.model_dump(), user, tasks)


@router.get("/projects/{project_id}/jobs", response_model=list[JobOut])
def list_jobs(project_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    get_owned_project(project_id, user, db)
    return db.scalars(select(Job).where(Job.project_id == project_id)
                      .order_by(Job.created_at.desc()).limit(50)).all()


@router.get("/projects/{project_id}/jobs/{job_id}", response_model=JobOut)
def get_job(project_id: str, job_id: str, user: User = Depends(current_user),
            db: Session = Depends(get_db)):
    get_owned_project(project_id, user, db)
    job = db.get(Job, job_id)
    if job is None or job.project_id != project_id:
        raise HTTPException(status_code=404, detail="Job not found")
    return job


# ------------------------------------------------------------------ IR versions


@router.get("/projects/{project_id}/ir/versions", response_model=list[IRVersionOut])
def ir_versions(project_id: str, user: User = Depends(current_user),
                db: Session = Depends(get_db)):
    get_owned_project(project_id, user, db)
    return db.scalars(select(IRVersion).where(IRVersion.project_id == project_id)
                      .order_by(IRVersion.version.desc())).all()


@router.get("/projects/{project_id}/ir")
def get_ir(project_id: str, version: int | None = None, user: User = Depends(current_user),
           db: Session = Depends(get_db)):
    get_owned_project(project_id, user, db)
    q = select(IRVersion).where(IRVersion.project_id == project_id)
    q = q.where(IRVersion.version == version) if version else q.order_by(IRVersion.version.desc())
    row = db.scalars(q.limit(1)).first()
    if row is None:
        raise HTTPException(status_code=404, detail="No IR available yet")
    ir = load_ir(row.ir)
    return {"version": row.version, "source": row.source, "ir": dump_ir(ir),
            "issues": [i.model_dump() for i in validate_integrity(ir)]}


@router.put("/projects/{project_id}/ir", response_model=IRVersionOut)
def save_ir(project_id: str, body: IRSaveIn, user: User = Depends(current_user),
            db: Session = Depends(get_db)):
    """Persist an architect's corrections as a NEW immutable version (never overwrites)."""
    get_owned_project(project_id, user, db)
    try:
        ir = load_ir(body.ir)
        assert_valid(ir)
    except IRValidationError as exc:
        raise HTTPException(status_code=422, detail=f"Invalid IR: {exc}") from exc
    latest = db.scalars(select(IRVersion).where(IRVersion.project_id == project_id)
                        .order_by(IRVersion.version.desc()).limit(1)).first()
    if body.base_version is not None and latest and latest.version != body.base_version:
        raise HTTPException(status_code=409, detail="IR changed since you loaded it; reload")
    row = IRVersion(project_id=project_id, version=next_version(db, project_id), source="manual",
                    note=body.note or "Manual edit", ir=dump_ir(ir), created_by=user.id)
    db.add(row)
    db.commit()
    return row


@router.post("/projects/{project_id}/interior")
def furnish_project(project_id: str, body: InteriorIn, user: User = Depends(current_user),
                    db: Session = Depends(get_db)):
    """Suggest furniture for rooms whose type is set. Saved as a new IR version (source
    ``interior``); manual furniture is kept, earlier versions are untouched."""
    get_owned_project(project_id, user, db)
    latest = db.scalars(select(IRVersion).where(IRVersion.project_id == project_id)
                        .order_by(IRVersion.version.desc()).limit(1)).first()
    if latest is None:
        raise HTTPException(status_code=404, detail="No IR available yet. Run analysis first.")
    ir = load_ir(latest.ir)
    try:
        assert_valid(ir)
    except IRValidationError as exc:
        raise HTTPException(status_code=422, detail=f"Fix IR errors first: {exc}") from exc
    out, report = furnish(ir, room_ids=set(body.room_ids) if body.room_ids else None)
    placed = sum(len(r["placed"]) for r in report)
    row = IRVersion(project_id=project_id, version=next_version(db, project_id),
                    source="interior", note=f"Automatic interior layout ({placed} items)",
                    ir=dump_ir(out), created_by=user.id)
    db.add(row)
    db.commit()
    return {"version": row.version, "placed": placed, "report": report}


@router.get("/projects/{project_id}/model")
def get_model(project_id: str, version: int | None = None, user: User = Depends(current_user),
              db: Session = Depends(get_db)):
    get_owned_project(project_id, user, db)
    q = select(ProjectFile).where(ProjectFile.project_id == project_id, ProjectFile.kind == "model")
    if version:
        q = q.where(ProjectFile.ir_version == version)
    pf = db.scalars(q.order_by(ProjectFile.created_at.desc()).limit(1)).first()
    if pf is None:
        raise HTTPException(status_code=404, detail="No 3D model generated yet")
    return Response(get_storage().get(pf.storage_key), media_type="model/gltf-binary",
                    headers={"X-IR-Version": str(pf.ir_version or "")})
