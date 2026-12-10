import numpy as np
import pytest
from plan_factory import two_room_plan

from ai_engine.baseline_detector import detect_walls
from ai_engine.preprocessing import preprocess
from geometry_engine.extraction import extract_geometry
from geometry_engine.ir_builder import build_ir
from mesh_engine.builder import generate_glb, glb_bounds
from mesh_engine.glb import read_glb
from shared.ir import (
    ArchitecturalIR,
    FloatValue,
    Floor,
    IRValidationError,
    Point,
    Room,
    Wall,
)


def _rect_ir(w=5.0, d=4.0, t=0.2, h=2.7) -> ArchitecturalIR:
    pts = [(0, 0), (w, 0), (w, d), (0, d)]
    walls = [
        Wall(id=f"w{i}", start=Point(x=a[0], y=a[1]), end=Point(x=b[0], y=b[1]),
             thickness=FloatValue.supplied(t), height=FloatValue.supplied(h))
        for i, (a, b) in enumerate(zip(pts, pts[1:] + pts[:1], strict=True))
    ]
    room = Room(id="r1", name="Room", polygon=[Point(x=x, y=y) for x, y in pts])
    floor = Floor(id="f0", elevation=FloatValue.default(0), ceiling_height=FloatValue.supplied(h),
                  floor_thickness=FloatValue.default(0.15), walls=walls, rooms=[room])
    return ArchitecturalIR(floors=[floor])


def test_glb_is_valid_and_has_named_meshes():
    glb = generate_glb(_rect_ir())
    doc, binary = read_glb(glb)
    assert doc["asset"]["version"] == "2.0"
    assert {n["name"] for n in doc["nodes"]} >= {"walls", "floors", "ceilings"}
    assert doc["buffers"][0]["byteLength"] <= len(binary)


def test_dimensions_preserved_within_tolerance():
    lo, hi = glb_bounds(generate_glb(_rect_ir(5.0, 4.0, 0.2, 2.7)))
    size = hi - lo
    # footprint = room + one wall thickness (walls straddle centre-lines); height = wall height
    assert size[0] == pytest.approx(5.2, abs=1e-4)
    assert size[1] == pytest.approx(4.2, abs=1e-4)
    assert size[2] == pytest.approx(2.7, abs=1e-4)


def test_generation_is_deterministic():
    assert generate_glb(_rect_ir()) == generate_glb(_rect_ir())


def test_openings_cut_real_geometry():
    from shared.ir import Opening, OpeningKind

    ir = _rect_ir()
    solid = generate_glb(ir)
    ir.floors[0].openings.append(Opening(
        id="o1", wall_id="w0", kind=OpeningKind.DOOR, offset=FloatValue.supplied(1.0),
        width=FloatValue.supplied(0.9), height=FloatValue.supplied(2.1),
        sill_height=FloatValue.supplied(0.0)))
    ir.floors[0].openings.append(Opening(
        id="o2", wall_id="w1", kind=OpeningKind.WINDOW, offset=FloatValue.supplied(1.0),
        width=FloatValue.supplied(1.2), height=FloatValue.supplied(1.2),
        sill_height=FloatValue.supplied(0.9)))
    cut = generate_glb(ir)
    doc, _ = read_glb(cut)
    assert "glass" in {n["name"] for n in doc["nodes"]}
    assert cut != solid


def test_invalid_ir_refuses_generation():
    ir = _rect_ir()
    ir.floors[0].walls[0].thickness = FloatValue.supplied(-1)
    with pytest.raises(IRValidationError):
        generate_glb(ir)


def test_full_pipeline_image_to_glb():
    img, _, ppm = two_room_plan()
    res = preprocess(img, deskew=False)
    geo = extract_geometry(detect_walls(res.binary), pixels_per_meter=ppm * res.scale_factor,
                           image_height_px=res.binary.shape[0])
    ir = build_ir(geo, scale_supplied=True)
    lo, hi = glb_bounds(generate_glb(ir))
    size = hi - lo
    assert size[0] == pytest.approx(10.0 + 0.23, abs=0.35)
    assert size[1] == pytest.approx(6.0 + 0.23, abs=0.35)
    assert np.all(size > 0)


def test_furniture_appears_in_glb_and_stays_inside_room():
    from interior_engine.layout import furnish
    from shared.ir import RoomType

    ir = _rect_ir(4.0, 3.5)
    ir.floors[0].rooms[0].room_type = RoomType.BEDROOM
    bare = generate_glb(ir)
    furnished_ir, _ = furnish(ir)
    glb = generate_glb(furnished_ir)
    doc, _ = read_glb(glb)
    names = {n["name"] for n in doc["nodes"]}
    assert {"furniture"} <= names and glb != bare
    lo, hi = glb_bounds(glb)
    lo0, hi0 = glb_bounds(bare)
    assert np.allclose(lo, lo0, atol=1e-4) and np.allclose(hi, hi0, atol=1e-4)  # nothing pokes out
    assert generate_glb(furnished_ir) == glb  # deterministic
