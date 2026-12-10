"""Background job runners: analyze (image -> IR) and generate (IR -> GLB).

Each stage is recorded on the Job so failures are attributable (preprocess / detect / geometry /
ir / generate). A failed job never touches existing project data; new IR versions and files are
only written after every stage succeeded.
"""

from __future__ import annotations

import hashlib
import logging
import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select

from ai_engine.baseline_detector import detect_walls
from ai_engine.preprocessing import DrawingLoadError, load_drawing, preprocess, render_preview
from geometry_engine.extraction import calibrate_scale, extract_geometry
from geometry_engine.ir_builder import build_ir
from mesh_engine.builder import generate_glb
from shared.defaults import DEFAULTS
from shared.ir import assert_valid, dump_ir, load_ir

from .. import db as dbmod
from ..models import IRVersion, Job, Project, ProjectFile
from ..storage import get_storage

logger = logging.getLogger("immersion.jobs")


class StageError(Exception):
    def __init__(self, stage: str, message: str):
        self.stage, self.message = stage, message
        super().__init__(f"{stage}: {message}")


def next_version(db, project_id: str) -> int:
    cur = db.scalar(select(func.max(IRVersion.version)).where(IRVersion.project_id == project_id))
    return (cur or 0) + 1


def _store(db, project_id: str, data: bytes, ext: str, **kw) -> ProjectFile:
    key = f"{project_id}/{uuid.uuid4()}.{ext}"
    get_storage().put(key, data)
    pf = ProjectFile(project_id=project_id, storage_key=key, size_bytes=len(data),
                     sha256=hashlib.sha256(data).hexdigest(), **kw)
    db.add(pf)
    return pf


def _set(db, job: Job, **fields) -> None:
    for k, v in fields.items():
        setattr(job, k, v)
    db.commit()


def run_job(job_id: str) -> None:
    """Entry point executed in the background with its own DB session."""
    db = dbmod.SessionLocal()
    try:
        job = db.get(Job, job_id)
        if job is None:
            return
        _set(db, job, status="running", stage="starting")
        try:
            result = _analyze(db, job) if job.kind == "analyze" else _generate(db, job)
            _set(db, job, status="succeeded", stage="done", result=result,
                 finished_at=datetime.now(UTC))
        except StageError as exc:
            db.rollback()
            logger.warning("job %s failed at %s: %s", job_id, exc.stage, exc.message)
            _set(db, job, status="failed", stage=exc.stage, error=exc.message,
                 finished_at=datetime.now(UTC))
        except Exception:
            db.rollback()
            logger.exception("job %s crashed", job_id)
            _set(db, job, status="failed", error="Unexpected processing error",
                 finished_at=datetime.now(UTC))
    finally:
        db.close()


def _analyze(db, job: Job) -> dict:
    p = job.params
    project = db.get(Project, job.project_id)
    src = db.get(ProjectFile, p["file_id"])
    if src is None or src.project_id != job.project_id or src.kind != "original":
        raise StageError("preprocess", "Source file not found")

    _set(db, job, stage="preprocess")
    try:
        img = load_drawing(get_storage().get(src.storage_key), src.content_type)
        pre = preprocess(img)
    except DrawingLoadError as exc:
        raise StageError("preprocess", str(exc)) from exc

    _set(db, job, stage="detect")
    walls = detect_walls(pre.binary)
    if not walls:
        raise StageError(
            "detect",
            "No walls were detected. Immersion v0.x supports clean, dimensioned, axis-aligned "
            "single-floor plans.",
        )

    _set(db, job, stage="geometry")
    ppm = p.get("pixels_per_meter")
    scale_supplied = ppm is not None
    if ppm is None and p.get("known_pixel_distance") and p.get("known_real_meters"):
        # Distance was measured on the original image; convert to the normalised frame.
        ppm = calibrate_scale(p["known_pixel_distance"] * pre.scale_factor, p["known_real_meters"])
        scale_supplied = True
    elif ppm is not None:
        ppm = ppm * pre.scale_factor  # user ppm refers to the original image
    if ppm is None:
        ppm = DEFAULTS.assumed_pixels_per_meter
    geo = extract_geometry(walls, pixels_per_meter=ppm, image_height_px=pre.binary.shape[0])

    _set(db, job, stage="ir")
    ir = build_ir(geo, project_name=project.name, source_file_id=src.id,
                  scale_supplied=scale_supplied)
    try:
        issues = assert_valid(ir)
    except Exception as exc:
        raise StageError("ir", f"Generated IR failed validation: {exc}") from exc

    version = next_version(db, job.project_id)
    db.add(IRVersion(project_id=job.project_id, version=version, source="detected",
                     note=f"Automatic analysis of {src.original_filename}", ir=dump_ir(ir),
                     created_by=job.created_by))
    preview = _store(db, job.project_id, render_preview(pre), "png", kind="preview",
                     original_filename=f"preview-v{version}.png", content_type="image/png",
                     parent_file_id=src.id, ir_version=version)
    db.commit()
    return {
        "ir_version": version,
        "preview_file_id": preview.id,
        "walls": len(ir.floors[0].walls),
        "rooms": len(ir.floors[0].rooms),
        "openings": len(ir.floors[0].openings),
        "scale_supplied": scale_supplied,
        "warnings": [i.message for i in issues if i.level == "warning"] + pre.warnings,
    }


def _generate(db, job: Job) -> dict:
    _set(db, job, stage="generate")
    wanted = job.params.get("version")
    q = select(IRVersion).where(IRVersion.project_id == job.project_id)
    q = q.where(IRVersion.version == wanted) if wanted else q.order_by(IRVersion.version.desc())
    row = db.scalars(q.limit(1)).first()
    if row is None:
        raise StageError("generate", "No IR version available. Run analysis first.")
    try:
        glb = generate_glb(load_ir(row.ir))
    except Exception as exc:
        raise StageError("generate", f"3D generation failed: {exc}") from exc
    pf = _store(db, job.project_id, glb, "glb", kind="model",
                original_filename=f"model-v{row.version}.glb",
                content_type="model/gltf-binary", ir_version=row.version)
    db.commit()
    return {"ir_version": row.version, "model_file_id": pf.id, "size_bytes": len(glb)}
