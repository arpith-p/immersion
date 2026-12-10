"""Deterministic rule-based furniture placement.

Principles
* Only rooms whose type is known (set by the architect) are furnished; ``unknown`` rooms are
  reported as skipped, never guessed.
* Everything stays inside the room's *usable* area (centre-line polygon inset by wall
  half-thickness), keeps door zones clear, keeps usable clearance in front of items and never
  overlaps other items. Items that cannot be placed legitimately are skipped with a reason.
* Output is a *suggestion*: placement provenance is ``inferred``; the architect can move,
  rotate or delete items, and manual items survive re-layout.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from shapely.geometry import Polygon
from shapely.geometry.polygon import orient

from shared.furniture_catalog import CatalogItem, item
from shared.ir import (
    ArchitecturalIR,
    FloatValue,
    Floor,
    Furniture,
    OpeningKind,
    Origin,
    Provenance,
    Room,
    RoomType,
    Wall,
)

GAP = 0.03             # minimum spacing between items (m)
DOOR_ZONE_DEPTH = 1.0  # keep this much clear in front of / behind each door (m)
SCAN_STEP = 0.25
WINDOW_ZONE_DEPTH = 0.5
TALL = 1.0             # items taller than this may not block windows


@dataclass
class Placement:
    catalog_id: str
    x: float
    y: float
    rotation_deg: float
    poly: Polygon


@dataclass
class RoomReport:
    room_id: str
    name: str
    room_type: str
    placed: list[str] = field(default_factory=list)
    skipped: list[dict] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {"room_id": self.room_id, "name": self.name, "room_type": self.room_type,
                "placed": self.placed, "skipped": self.skipped}


def _rect(cx: float, cy: float, theta: float, w: float, d: float, y_shift: float = 0.0) -> Polygon:
    """Footprint with front axis at ``theta``; ``y_shift`` moves the box along the front axis."""
    fx, fy = math.cos(theta), math.sin(theta)
    ax, ay = math.sin(theta), -math.cos(theta)
    ox, oy = cx + fx * y_shift, cy + fy * y_shift
    return Polygon([
        (ox + ax * sx * w / 2 + fx * sy * d / 2, oy + ay * sx * w / 2 + fy * sy * d / 2)
        for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))
    ])


class _Room:
    def __init__(self, room: Room, floor: Floor):
        self.room = room
        self.floor = floor
        poly = orient(room.shapely(), 1.0)
        walls_near = [w for w in floor.walls if _wall_line(w).distance(poly.exterior) < 0.35]
        half_t = max((w.thickness.value / 2 for w in walls_near), default=0.115)
        usable = poly.buffer(-(half_t + 0.02), join_style=2)
        if usable.geom_type == "MultiPolygon":
            usable = max(usable.geoms, key=lambda g: g.area)
        self.usable: Polygon = orient(usable, 1.0) if not usable.is_empty else usable
        self.placed: list[Placement] = []
        self.door_zones = self._zones(OpeningKind.DOOR, DOOR_ZONE_DEPTH)
        self.window_zones = self._zones(OpeningKind.WINDOW, WINDOW_ZONE_DEPTH)

    def _zones(self, kind: OpeningKind, depth: float) -> list[Polygon]:
        zones = []
        walls = {w.id: w for w in self.floor.walls}
        for op in self.floor.openings:
            if op.kind != kind or op.wall_id not in walls:
                continue
            w = walls[op.wall_id]
            length = w.length
            if length == 0:
                continue
            ux, uy = (w.end.x - w.start.x) / length, (w.end.y - w.start.y) / length
            mid = op.offset.value + op.width.value / 2
            cx, cy = w.start.x + ux * mid, w.start.y + uy * mid
            zone = _rect(cx, cy, math.atan2(ux, -uy), op.width.value + 0.2, 2 * depth)
            if zone.intersects(self.room.shapely().buffer(0.05)):
                zones.append(zone)
        return zones

    # ---- candidate generation -------------------------------------------------------------
    def wall_slots(self, w: float, d: float, align: str = "center"):
        """Yield (cx, cy, theta) for a w x d item flush against each usable wall, longest first."""
        coords = list(self.usable.exterior.coords)
        edges = []
        for p, q in zip(coords, coords[1:], strict=False):
            length = math.hypot(q[0] - p[0], q[1] - p[1])
            if length >= w - 1e-6:
                edges.append((length, p, q))
        edges.sort(key=lambda e: (-round(e[0], 3), round(e[1][1], 3), round(e[1][0], 3)))
        for length, p, q in edges:
            ux, uy = (q[0] - p[0]) / length, (q[1] - p[1]) / length
            nx, ny = -uy, ux  # inward normal (usable is CCW)
            if align == "start":
                positions = [w / 2]
            elif align == "end":
                positions = [length - w / 2]
            else:
                steps = int((length - w) / SCAN_STEP)
                positions = sorted(
                    {length / 2, *[w / 2 + k * SCAN_STEP for k in range(steps + 1)]},
                    key=lambda s: (abs(s - length / 2), s),
                )
            for s in positions:
                if s < w / 2 - 1e-6 or s > length - w / 2 + 1e-6:
                    continue
                yield (p[0] + ux * s + nx * d / 2, p[1] + uy * s + ny * d / 2,
                       math.atan2(ny, nx))

    # ---- constraint checks ----------------------------------------------------------------
    def fits(self, cat: CatalogItem, cx: float, cy: float, theta: float, *,
             w: float | None = None, d: float | None = None,
             check_front: bool = True, ignore_doors: bool = False, gap: float = GAP) -> bool:
        w, d = w or cat.width, d or cat.depth
        foot = _rect(cx, cy, theta, w, d)
        if not self.usable.buffer(1e-6).contains(foot):
            return False
        if not ignore_doors and any(foot.intersects(z) for z in self.door_zones):
            return False
        if cat.height > TALL and any(foot.intersects(z) for z in self.window_zones):
            return False
        halo = foot.buffer(gap / 2) if gap > 0 else foot
        if any(halo.intersection(p.poly).area > 1e-6 for p in self.placed):
            return False
        if check_front and cat.front_clearance > 0:
            clear = _rect(cx, cy, theta, w, cat.front_clearance, y_shift=d / 2 + cat.front_clearance / 2)
            clear = clear.buffer(-0.01)
            if any(clear.intersection(p.poly).area > 1e-6 for p in self.placed):
                return False
            if clear.difference(self.usable.buffer(0.05)).area > 0.02:
                return False
        return True

    def add(self, cat: CatalogItem, cx: float, cy: float, theta: float) -> Placement:
        pl = Placement(cat.id, cx, cy, math.degrees(theta) % 360.0,
                       _rect(cx, cy, theta, cat.width, cat.depth))
        self.placed.append(pl)
        return pl

    def place_on_wall(self, cat: CatalogItem, *, align: str = "center", prefer_normal=None,
                      exclude_edges: set | None = None) -> Placement | None:
        slots = list(self.wall_slots(cat.width, cat.depth, align))
        if prefer_normal is not None:
            tx, ty = prefer_normal
            slots.sort(key=lambda s: -round(2 * (math.cos(s[2]) * tx + math.sin(s[2]) * ty)))
        for cx, cy, theta in slots:
            if self.fits(cat, cx, cy, theta):
                return self.add(cat, cx, cy, theta)
        return None


def _wall_line(w: Wall):
    from shapely.geometry import LineString

    return LineString([w.start.as_tuple(), w.end.as_tuple()])


# ------------------------------------------------------------------------------ room recipes


def _bedroom(r: _Room, rep: RoomReport) -> None:
    bed = r.place_on_wall(item("bed_double"))
    if bed is None:
        rep.skipped.append({"item": "bed_double", "reason": "no wall long enough with clear foot space"})
    else:
        theta = math.radians(bed.rotation_deg)
        ns = item("nightstand")
        for side in (-1, 1):
            ax, ay = math.sin(theta), -math.cos(theta)
            off = item("bed_double").width / 2 + ns.width / 2 + GAP + 0.01
            cx = bed.x + ax * side * off + math.cos(theta) * (ns.depth - item("bed_double").depth) / 2
            cy = bed.y + ay * side * off + math.sin(theta) * (ns.depth - item("bed_double").depth) / 2
            if r.fits(ns, cx, cy, theta, check_front=False):
                r.add(ns, cx, cy, theta)
            else:
                rep.skipped.append({"item": "nightstand", "reason": "no space beside bed"})
    if r.place_on_wall(item("wardrobe")) is None:
        rep.skipped.append({"item": "wardrobe", "reason": "no wall with 0.7 m clear in front"})


def _living(r: _Room, rep: RoomReport) -> None:
    sofa_cat = item("sofa")
    sofa = r.place_on_wall(sofa_cat)
    if sofa is None:
        rep.skipped.append({"item": "sofa", "reason": "no suitable wall"})
        return
    th = math.radians(sofa.rotation_deg)
    fx, fy = math.cos(th), math.sin(th)
    ct = item("coffee_table")
    dist = sofa_cat.depth / 2 + 0.45 + ct.depth / 2
    if r.fits(ct, sofa.x + fx * dist, sofa.y + fy * dist, th, check_front=False):
        r.add(ct, sofa.x + fx * dist, sofa.y + fy * dist, th)
    else:
        rep.skipped.append({"item": "coffee_table", "reason": "not enough space in front of sofa"})
    tv = item("tv_unit")
    if r.place_on_wall(tv, prefer_normal=(-fx, -fy)) is None:
        rep.skipped.append({"item": "tv_unit", "reason": "no wall space"})


def _dining(r: _Room, rep: RoomReport) -> None:
    table = item("dining_table")
    c = r.usable.centroid
    if not r.usable.contains(c):
        c = r.usable.representative_point()
    mrr = r.usable.minimum_rotated_rectangle
    pts = list(mrr.exterior.coords)
    e0 = (pts[1][0] - pts[0][0], pts[1][1] - pts[0][1])
    e1 = (pts[2][0] - pts[1][0], pts[2][1] - pts[1][1])
    long_edge = e0 if math.hypot(*e0) >= math.hypot(*e1) else e1
    # table's width axis along the room's long axis => front axis perpendicular
    theta = math.atan2(long_edge[1], long_edge[0]) + math.pi / 2
    placed = None
    for tt in (theta, theta + math.pi / 2):
        if r.fits(table, c.x, c.y, tt, check_front=False):
            placed = r.add(table, c.x, c.y, tt)
            break
    if placed is None:
        rep.skipped.append({"item": "dining_table", "reason": "room too small for table"})
        return
    th = math.radians(placed.rotation_deg)
    fx, fy, ax, ay = math.cos(th), math.sin(th), math.sin(th), -math.cos(th)
    chair = item("chair")
    for side in (1, -1):                       # two long sides
        for k in (-0.3, 0.3):                  # two chairs per side
            off_f = side * (table.depth / 2 + chair.depth / 2 + 0.05)
            cx = placed.x + fx * off_f + ax * k * table.width
            cy = placed.y + fy * off_f + ay * k * table.width
            face = th + (math.pi if side > 0 else 0.0)  # chair front faces the table
            if r.fits(chair, cx, cy, face, check_front=False, ignore_doors=False):
                r.add(chair, cx, cy, face)
            else:
                rep.skipped.append({"item": "chair", "reason": "no space around table"})


def _kitchen(r: _Room, rep: RoomReport) -> None:
    """Fridge in a wall corner, then a flush run of base cabinets along the same wall."""
    base, fr = item("kitchen_base"), item("fridge")

    def run(x: float, y: float, th: float, n_max: int = 6) -> int:
        ux, uy = math.sin(th), -math.cos(th)  # width axis == wall direction for CCW edges
        n = 0
        while n < n_max and r.fits(base, x, y, th, gap=0):
            r.add(base, x, y, th)
            x, y, n = x + ux * base.width, y + uy * base.width, n + 1
        return n

    shift = (fr.depth - base.depth) / 2  # base sits flush to the wall, fridge is deeper
    for cx, cy, th in r.wall_slots(fr.width, fr.depth, align="start"):
        if not r.fits(fr, cx, cy, th):
            continue
        ux, uy = math.sin(th), -math.cos(th)
        saved = len(r.placed)
        r.add(fr, cx, cy, th)
        n = run(cx + ux * (fr.width / 2 + base.width / 2) - math.cos(th) * shift,
                cy + uy * (fr.width / 2 + base.width / 2) - math.sin(th) * shift, th)
        if n >= 3:
            return
        del r.placed[saved:]               # wall too short/blocked here: try the next wall
    # Fallback: cabinets only (no wall fits fridge + 3 modules)
    for cx, cy, th in r.wall_slots(base.width, base.depth, align="start"):
        if r.fits(base, cx, cy, th, gap=0):
            n = run(cx, cy, th)
            if n:
                rep.skipped.append({"item": "fridge", "reason": "no wall with room for fridge and counters"})
                if n < 3:
                    rep.skipped.append({"item": "kitchen_base", "reason": f"only {n} cabinet module(s) fit"})
                return
    rep.skipped.append({"item": "kitchen_base", "reason": "no wall with space for cabinets"})


def _bathroom(r: _Room, rep: RoomReport) -> None:
    sh = item("shower")
    placed_sh = None
    for align in ("start", "end"):
        for cx, cy, th in r.wall_slots(sh.width, sh.depth, align):
            if r.fits(sh, cx, cy, th, check_front=False):
                placed_sh = r.add(sh, cx, cy, th)
                break
        if placed_sh:
            break
    if placed_sh is None:
        rep.skipped.append({"item": "shower", "reason": "no corner space"})
    for cid in ("wc", "basin"):
        if r.place_on_wall(item(cid)) is None:
            rep.skipped.append({"item": cid, "reason": "no wall space with clearance"})


RECIPES = {
    RoomType.BEDROOM: _bedroom,
    RoomType.LIVING: _living,
    RoomType.DINING: _dining,
    RoomType.KITCHEN: _kitchen,
    RoomType.BATHROOM: _bathroom,
}


def furnish(ir: ArchitecturalIR, *, room_ids: set[str] | None = None) -> tuple[ArchitecturalIR, list[dict]]:
    """Return (new IR with auto-furniture, per-room report). Manual furniture is preserved and
    treated as an obstacle; previous *automatic* furniture in furnished rooms is replaced."""
    out = ir.model_copy(deep=True)
    reports: list[dict] = []
    for floor in out.floors:
        manual = [f for f in floor.furniture if f.origin == Origin.MANUAL]
        keep_auto = [f for f in floor.furniture if f.origin != Origin.MANUAL]
        new_items: list[Furniture] = []
        refurnished: set[str] = set()
        counter = len(floor.furniture) + 1
        used = {f.id for f in floor.furniture}
        for room in floor.rooms:
            if room_ids is not None and room.id not in room_ids:
                continue
            rep = RoomReport(room.id, room.name, room.room_type.value)
            recipe = RECIPES.get(room.room_type)
            if recipe is None:
                reason = ("room type not set — set it in the editor to furnish this room"
                          if room.room_type == RoomType.UNKNOWN
                          else f"no furniture rules for room type '{room.room_type.value}'")
                rep.skipped.append({"item": "*", "reason": reason})
                reports.append(rep.as_dict())
                continue
            rr = _Room(room, floor)
            if rr.usable.is_empty:
                rep.skipped.append({"item": "*", "reason": "room too small"})
                reports.append(rep.as_dict())
                continue
            for m in manual:                      # manual items are fixed obstacles
                if m.room_id == room.id:
                    from shared.ir import furniture_footprint
                    rr.placed.append(Placement(m.catalog_id, m.x, m.y, m.rotation_deg,
                                               furniture_footprint(m)))
            n_manual = len(rr.placed)
            recipe(rr, rep)
            refurnished.add(room.id)
            for pl in rr.placed[n_manual:]:
                cat = item(pl.catalog_id)
                while f"fu{counter}" in used:
                    counter += 1
                fid = f"fu{counter}"
                used.add(fid)
                new_items.append(Furniture(
                    id=fid, catalog_id=cat.id, room_id=room.id, x=round(pl.x, 4),
                    y=round(pl.y, 4), rotation_deg=round(pl.rotation_deg, 3),
                    width=FloatValue.default(cat.width), depth=FloatValue.default(cat.depth),
                    height=FloatValue.default(cat.height),
                    placement_provenance=Provenance.INFERRED, origin=Origin.DETECTED,
                    confidence=0.5,
                ))
                rep.placed.append(cat.id)
            reports.append(rep.as_dict())
        floor.furniture = [f for f in keep_auto if f.room_id not in refurnished] + manual + new_items
    return out, reports
