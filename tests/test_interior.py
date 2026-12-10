
import pytest

from interior_engine.layout import furnish
from shared.furniture_catalog import CATALOG
from shared.ir import (
    ArchitecturalIR,
    FloatValue,
    Floor,
    Furniture,
    Opening,
    OpeningKind,
    Origin,
    Point,
    Provenance,
    Room,
    RoomType,
    Wall,
    dump_ir,
    furniture_footprint,
    load_ir,
    validate_integrity,
)


def _room_ir(w, d, rtype, door=True, t=0.115) -> ArchitecturalIR:
    pts = [(0, 0), (w, 0), (w, d), (0, d)]
    walls = [
        Wall(id=f"w{i}", start=Point(x=a[0], y=a[1]), end=Point(x=b[0], y=b[1]),
             thickness=FloatValue.supplied(t), height=FloatValue.supplied(2.7))
        for i, (a, b) in enumerate(zip(pts, pts[1:] + pts[:1], strict=True))
    ]
    ops = []
    if door:  # door near the start of the bottom wall
        ops.append(Opening(id="o1", wall_id="w0", kind=OpeningKind.DOOR,
                           offset=FloatValue.supplied(0.3), width=FloatValue.supplied(0.9),
                           height=FloatValue.supplied(2.1), sill_height=FloatValue.supplied(0)))
    room = Room(id="r1", name="R", room_type=rtype, polygon=[Point(x=x, y=y) for x, y in pts])
    floor = Floor(id="f0", elevation=FloatValue.default(0), ceiling_height=FloatValue.default(2.7),
                  floor_thickness=FloatValue.default(0.15), walls=walls, openings=ops, rooms=[room])
    return ArchitecturalIR(floors=[floor])


def _check_layout(ir):
    floor = ir.floors[0]
    issues = [i for i in validate_integrity(ir) if i.level in ("error",) or "overlaps" in i.message
              or "outside" in i.message]
    assert not issues, issues
    room = floor.rooms[0].shapely()
    for f in floor.furniture:
        assert room.contains(furniture_footprint(f).buffer(-1e-6)), f.id
    # doors keep clear
    from shapely.geometry import box
    for op in floor.openings:
        w = next(x for x in floor.walls if x.id == op.wall_id)
        cx = w.start.x + (w.end.x - w.start.x) / w.length * (op.offset.value + op.width.value / 2)
        cy = w.start.y + (w.end.y - w.start.y) / w.length * (op.offset.value + op.width.value / 2)
        zone = box(cx - 0.4, cy - 0.5, cx + 0.4, cy + 0.5).intersection(room)
        for f in floor.furniture:
            assert furniture_footprint(f).intersection(zone).area < 1e-6, f"{f.id} blocks door"


@pytest.mark.parametrize("rtype,w,d,must", [
    (RoomType.BEDROOM, 4.0, 3.5, {"bed_double", "wardrobe"}),
    (RoomType.LIVING, 5.5, 4.2, {"sofa", "coffee_table", "tv_unit"}),
    (RoomType.DINING, 4.0, 3.5, {"dining_table"}),
    (RoomType.KITCHEN, 4.0, 2.8, {"kitchen_base"}),
    (RoomType.BATHROOM, 2.4, 2.2, {"wc", "basin", "shower"}),
])
def test_rooms_get_valid_furniture(rtype, w, d, must):
    out, report = furnish(_room_ir(w, d, rtype))
    ids = {f.catalog_id for f in out.floors[0].furniture}
    assert must <= ids, (ids, report)
    _check_layout(out)


def test_all_furniture_is_flagged_as_inferred_defaults():
    out, _ = furnish(_room_ir(4, 3.5, RoomType.BEDROOM))
    for f in out.floors[0].furniture:
        assert f.placement_provenance == Provenance.INFERRED
        assert f.width.provenance == Provenance.DEFAULT and f.origin == Origin.DETECTED


def test_unknown_room_type_is_skipped_not_guessed():
    out, report = furnish(_room_ir(4, 4, RoomType.UNKNOWN))
    assert out.floors[0].furniture == []
    assert "not set" in report[0]["skipped"][0]["reason"]


def test_tiny_room_skips_items_with_reasons_instead_of_overlapping():
    out, report = furnish(_room_ir(1.8, 1.8, RoomType.BEDROOM))
    assert report[0]["skipped"]
    _check_layout(out)


def test_layout_is_deterministic_and_idempotent():
    a, _ = furnish(_room_ir(4, 3.5, RoomType.BEDROOM))
    b, _ = furnish(_room_ir(4, 3.5, RoomType.BEDROOM))
    assert dump_ir(a)["floors"][0]["furniture"] == dump_ir(b)["floors"][0]["furniture"]
    again, _ = furnish(a)  # re-running replaces automatic items, does not duplicate
    assert len(again.floors[0].furniture) == len(a.floors[0].furniture)


def test_manual_furniture_is_preserved_and_respected():
    base = _room_ir(4, 3.5, RoomType.BEDROOM)
    cat = CATALOG["sofa"]
    base.floors[0].furniture.append(Furniture(
        id="m1", catalog_id="sofa", room_id="r1", x=2.0, y=1.75, rotation_deg=90,
        width=FloatValue.supplied(cat.width), depth=FloatValue.supplied(cat.depth),
        height=FloatValue.supplied(cat.height), placement_provenance=Provenance.SUPPLIED,
        origin=Origin.MANUAL, confidence=1.0))
    out, _ = furnish(base)
    ids = [f.id for f in out.floors[0].furniture]
    assert "m1" in ids
    _check_layout(out)


def test_furnished_ir_roundtrips_and_old_ir_migrates():
    out, _ = furnish(_room_ir(4, 3.5, RoomType.BEDROOM))
    assert dump_ir(load_ir(dump_ir(out))) == dump_ir(out)
    legacy = dump_ir(_room_ir(4, 4, RoomType.BEDROOM))
    legacy["schema_version"] = "0.9.0"
    for fl in legacy["floors"]:
        fl.pop("furniture")
    assert load_ir(legacy).floors[0].furniture == []


def test_validation_flags_bad_furniture():
    ir = _room_ir(4, 4, RoomType.BEDROOM)
    cat = CATALOG["wardrobe"]
    ir.floors[0].furniture.append(Furniture(
        id="x", catalog_id="wardrobe", room_id="nope", x=1, y=1,
        width=FloatValue.default(cat.width), depth=FloatValue.default(cat.depth),
        height=FloatValue.default(cat.height)))
    msgs = [i.message for i in validate_integrity(ir) if i.level == "error"]
    assert any("unknown room" in m for m in msgs)


def test_kitchen_gets_a_contiguous_counter_run_with_fridge():
    out, _ = furnish(_room_ir(4.0, 2.8, RoomType.KITCHEN))
    mods = [f for f in out.floors[0].furniture if f.catalog_id == "kitchen_base"]
    assert len(mods) >= 4, len(mods)
    # modules share a wall line and touch end to end
    ys = {round(m.y, 3) for m in mods}
    xs = sorted(m.x for m in mods)
    assert len(ys) == 1 or len({round(m.x, 3) for m in mods}) == 1
    span = (xs[-1] - xs[0]) if len(ys) == 1 else 0
    if len(ys) == 1:
        assert span == pytest.approx(0.6 * (len(mods) - 1), abs=1e-3)
    assert any(f.catalog_id == "fridge" for f in out.floors[0].furniture)
    _check_layout(out)
