import json

import pytest
from plan_factory import encode_png, two_room_plan

from ai_engine.baseline_detector import detect_walls, evaluate_walls
from ai_engine.preprocessing import (
    DrawingLoadError,
    estimate_skew,
    load_drawing,
    normalize_resolution,
    preprocess,
    render_preview,
)
from geometry_engine.extraction import (
    CalibrationError,
    calibrate_scale,
    extract_geometry,
)
from geometry_engine.ir_builder import build_ir
from shared.ir import (
    ArchitecturalIR,
    IRValidationError,
    Opening,
    Provenance,
    UnsupportedSchemaVersion,
    assert_valid,
    dump_ir,
    load_ir,
    migrate,
    validate_integrity,
)

# ------------------------------------------------------------------ preprocessing (v0.5)


def test_load_png_and_reject_garbage():
    img, _, _ = two_room_plan()
    assert load_drawing(encode_png(img), "image/png").shape[2] == 3
    with pytest.raises(DrawingLoadError):
        load_drawing(b"not an image", "image/png")


def test_load_pdf_renders_first_page():
    import pymupdf as fitz

    doc = fitz.open()
    page = doc.new_page(width=400, height=300)
    page.draw_rect(fitz.Rect(50, 50, 350, 250), color=(0, 0, 0), width=6)
    data = doc.tobytes()
    img = load_drawing(data, "application/pdf")
    assert img.shape[0] > 300 and img.shape[1] > 400


@pytest.mark.parametrize("scale", [0.5, 1.0, 2.0])
def test_resolution_normalisation_handles_different_sizes(scale):
    import cv2

    img, _, _ = two_room_plan()
    img = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    norm, factor = normalize_resolution(img)
    assert max(norm.shape[:2]) == 2400
    assert factor == pytest.approx(2400 / max(img.shape[:2]), rel=1e-3)


def test_preprocess_produces_outputs_and_preview():
    img, _, _ = two_room_plan(noise=True)
    res = preprocess(img)
    assert res.binary.max() == 255 and res.line_mask.sum() > 0
    assert len(res.line_segments) > 0
    png = render_preview(res)
    assert png.startswith(b"\x89PNG")


def test_deskew_recovers_rotation():
    img, _, _ = two_room_plan(skew_deg=3.0)
    res = preprocess(img)
    assert abs(abs(res.deskew_angle_deg) - 3.0) < 0.6
    _, _, _ = two_room_plan()
    # after correction the residual skew is tiny
    assert abs(estimate_skew(res.binary)) < 0.6


# ------------------------------------------------------- detection baseline (v0.6) metrics


def test_baseline_detector_metrics_on_synthetic_plan():
    img, truth, _ = two_room_plan()
    res = preprocess(img, deskew=False)
    # Truth is in original-image px; compare in the cropped/normalised frame.
    x0, y0, _, _ = res.crop_box
    f = res.scale_factor
    from ai_engine.baseline_detector import DetectedWall

    truth_n = [
        DetectedWall(t.x1 * f - x0, t.y1 * f - y0, t.x2 * f - x0, t.y2 * f - y0,
                     t.thickness_px * f, 1.0)
        for t in truth
    ]
    pred = detect_walls(res.binary)
    m = evaluate_walls(pred, truth_n, center_tol_px=10 * f)
    # Baseline must beat these floors on clean synthetic data (documented, regression-guarded).
    assert m["precision"] >= 0.9 and m["recall"] >= 0.9, m


def test_detector_ignores_dimension_lines_and_text():
    img, truth, _ = two_room_plan()
    res = preprocess(img, deskew=False)
    pred = detect_walls(res.binary)
    assert len(pred) <= len(truth) + 1  # thin dimension line must not become a wall


# --------------------------------------------------------------- geometry extraction (v0.7)


def _geometry(door_gap=True):
    img, _, ppm = two_room_plan(door_gap=door_gap)
    res = preprocess(img, deskew=False)
    ppm_norm = ppm * res.scale_factor
    walls = detect_walls(res.binary)
    return extract_geometry(
        walls, pixels_per_meter=ppm_norm, image_height_px=res.binary.shape[0]
    )


def test_calibration():
    assert calibrate_scale(1000, 10.0) == pytest.approx(100.0)
    with pytest.raises(CalibrationError):
        calibrate_scale(0, 5)


def test_geometry_dimensions_scaled_to_metres():
    geo = _geometry()
    minx, miny, maxx, maxy = geo.bounds
    assert maxx - minx == pytest.approx(10.0, abs=0.15)
    assert maxy - miny == pytest.approx(6.0, abs=0.15)


def test_geometry_finds_two_rooms_and_door_opening():
    geo = _geometry(door_gap=True)
    assert len(geo.rooms) == 2
    areas = sorted(r.area for r in geo.rooms)
    assert areas == [pytest.approx(24.0, rel=0.08), pytest.approx(36.0, rel=0.08)]
    assert sum(areas) == pytest.approx(60.0, rel=0.06)
    doors = [o for o in geo.openings if o.kind == "door"]
    assert len(doors) == 1 and doors[0].width == pytest.approx(0.9, abs=0.15)
    assert not geo.issues


def test_geometry_without_gap_has_no_openings():
    geo = _geometry(door_gap=False)
    assert geo.openings == [] and len(geo.rooms) == 2


def test_geometry_is_deterministic():
    a, b = _geometry(), _geometry()
    assert [vars(w) for w in a.walls] == [vars(w) for w in b.walls]


def test_geometry_reports_no_walls():
    geo = extract_geometry([], pixels_per_meter=100, image_height_px=100)
    assert geo.issues and not geo.rooms


# ----------------------------------------------------------------------- IR (v0.8)


def _ir(scale_supplied=True):
    return build_ir(_geometry(), project_name="t", scale_supplied=scale_supplied)


def test_ir_roundtrip_and_validation():
    ir = _ir()
    assert_valid(ir)
    raw = json.dumps(dump_ir(ir))
    again = load_ir(raw)
    assert dump_ir(again) == dump_ir(ir)


def test_ir_provenance_rules():
    ir = _ir(scale_supplied=True)
    wall = ir.floors[0].walls[0]
    assert wall.height.provenance == Provenance.DEFAULT           # never read from a 2D plan
    assert wall.thickness.provenance == Provenance.EXTRACTED
    assert all(o.offset.provenance == Provenance.INFERRED for o in ir.floors[0].openings)
    assert ir.scale.pixels_per_meter.provenance == Provenance.SUPPLIED


def test_assumed_scale_downgrades_provenance_and_notes():
    ir = _ir(scale_supplied=False)
    assert ir.floors[0].walls[0].thickness.provenance == Provenance.INFERRED
    assert ir.scale.pixels_per_meter.provenance == Provenance.DEFAULT
    assert any("ASSUMED" in n for n in ir.metadata.notes)


def test_invalid_structures_rejected():
    ir = _ir()
    data = dump_ir(ir)
    data["floors"][0]["openings"].append(
        {**dump_ir(ir)["floors"][0]["openings"][0], "id": "bad", "wall_id": "nope"}
    )
    with pytest.raises(IRValidationError):
        assert_valid(load_ir(data))
    with pytest.raises(IRValidationError):
        load_ir({"schema_version": "0.10.0", "units": "feet", "floors": []})
    with pytest.raises(IRValidationError):
        load_ir({"schema_version": "0.10.0", "floors": [], "surprise": 1})


def test_opening_beyond_wall_and_overlap_detected():
    ir = _ir()
    floor = ir.floors[0]
    op = floor.openings[0]
    wall = next(w for w in floor.walls if w.id == op.wall_id)
    big = Opening(**{**op.model_dump(), "id": "big",
                     "width": op.width.model_copy(update={"value": wall.length + 1})})
    floor.openings.append(big)
    msgs = [i.message for i in validate_integrity(ir) if i.level == "error"]
    assert any("beyond" in m for m in msgs) and any("overlap" in m for m in msgs)


def test_low_confidence_flagged_for_review():
    ir = _ir()
    warnings = [i for i in validate_integrity(ir) if i.level == "warning"]
    assert any("low-confidence opening" in w.message for w in warnings)


def test_schema_migration_from_0_8():
    data = dump_ir(_ir())
    data["schema_version"] = "0.8.0"
    for key in ("walls", "openings", "rooms"):
        for item in data["floors"][0][key]:
            item.pop("origin")
    upgraded = load_ir(data)
    assert isinstance(upgraded, ArchitecturalIR)
    assert upgraded.floors[0].walls[0].origin == "detected"
    with pytest.raises(UnsupportedSchemaVersion):
        migrate({"schema_version": "0.1.0"})
