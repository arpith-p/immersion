"""Convert recognised pixel-space walls into metric architectural geometry (v0.7).

Pipeline: calibrate -> flip to plan coordinates -> bridge door gaps -> snap/extend corners ->
polygonize rooms -> validate. Everything is deterministic: identical inputs give identical
output ordering and ids.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from shapely.geometry import LineString, Point
from shapely.ops import polygonize, unary_union

from ai_engine.baseline_detector import DetectedWall

# Gap range (metres) between two collinear wall pieces that is treated as an opening.
DOOR_GAP_RANGE = (0.55, 1.3)
WIDE_OPENING_RANGE = (1.3, 3.0)


class CalibrationError(ValueError):
    pass


def calibrate_scale(pixel_distance: float, real_distance_m: float) -> float:
    """Pixels-per-metre from one known dimension (e.g. a labelled wall length)."""
    if pixel_distance <= 0 or real_distance_m <= 0:
        raise CalibrationError("distances must be positive")
    return pixel_distance / real_distance_m


@dataclass
class WallSeg:
    id: str
    x1: float
    y1: float
    x2: float
    y2: float
    thickness: float
    confidence: float

    @property
    def length(self) -> float:
        return math.hypot(self.x2 - self.x1, self.y2 - self.y1)

    @property
    def horizontal(self) -> bool:
        return abs(self.x2 - self.x1) >= abs(self.y2 - self.y1)


@dataclass
class OpeningSeg:
    wall_id: str
    kind: str  # "door" | "window"
    offset: float
    width: float
    confidence: float


@dataclass
class RoomPoly:
    id: str
    coords: list[tuple[float, float]]
    area: float


@dataclass
class GeometryResult:
    walls: list[WallSeg]
    openings: list[OpeningSeg]
    rooms: list[RoomPoly]
    pixels_per_meter: float
    issues: list[str] = field(default_factory=list)
    bounds: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)


def pixels_to_plan(
    walls: list[DetectedWall], pixels_per_meter: float, image_height_px: float
) -> list[WallSeg]:
    """Metric plan coordinates (+y up) from pixel walls (+y down)."""
    if pixels_per_meter <= 0:
        raise CalibrationError("pixels_per_meter must be positive")
    s = 1.0 / pixels_per_meter
    out = []
    for i, w in enumerate(walls):
        out.append(
            WallSeg(
                id=f"w{i + 1}",
                x1=w.x1 * s,
                y1=(image_height_px - w.y1) * s,
                x2=w.x2 * s,
                y2=(image_height_px - w.y2) * s,
                thickness=w.thickness_px * s,
                confidence=w.confidence,
            )
        )
    return out


def _bridge_gaps(walls: list[WallSeg]) -> tuple[list[WallSeg], list[OpeningSeg]]:
    """Merge collinear wall pieces separated by a door/window-sized gap into one wall that
    carries an *opening*. Openings found this way are inferred (low confidence)."""
    openings: list[OpeningSeg] = []
    remaining = list(walls)
    merged_any = True
    while merged_any:
        merged_any = False
        for horizontal in (True, False):
            group = sorted(
                (w for w in remaining if w.horizontal == horizontal),
                key=lambda w: ((w.y1 if horizontal else w.x1), (w.x1 if horizontal else w.y1)),
            )
            for a in group:
                for b in group:
                    if a is b or a not in remaining or b not in remaining:
                        continue
                    if horizontal:
                        if abs(a.y1 - b.y1) > max(a.thickness, b.thickness) * 0.5:
                            continue
                        a_lo, a_hi = sorted((a.x1, a.x2))
                        b_lo, b_hi = sorted((b.x1, b.x2))
                    else:
                        if abs(a.x1 - b.x1) > max(a.thickness, b.thickness) * 0.5:
                            continue
                        a_lo, a_hi = sorted((a.y1, a.y2))
                        b_lo, b_hi = sorted((b.y1, b.y2))
                    gap = b_lo - a_hi
                    if gap < DOOR_GAP_RANGE[0] or gap > WIDE_OPENING_RANGE[1]:
                        continue
                    kind, conf = (
                        ("door", 0.45) if gap <= DOOR_GAP_RANGE[1] else ("window", 0.3)
                    )
                    thickness = max(a.thickness, b.thickness)
                    if horizontal:
                        y = (a.y1 + b.y1) / 2
                        new = WallSeg(a.id, a_lo, y, b_hi, y, thickness, min(a.confidence, b.confidence))
                    else:
                        x = (a.x1 + b.x1) / 2
                        new = WallSeg(a.id, x, a_lo, x, b_hi, thickness, min(a.confidence, b.confidence))
                    # Re-home earlier openings of a/b onto the merged wall.
                    for op in openings:
                        if op.wall_id == b.id:
                            op.wall_id = new.id
                            op.offset += b_lo - a_lo
                    openings.append(OpeningSeg(new.id, kind, a_hi - a_lo, gap, conf))
                    remaining.remove(a)
                    remaining.remove(b)
                    remaining.append(new)
                    merged_any = True
                    break
                if merged_any:
                    break
            if merged_any:
                break
    return remaining, openings


def _snap_walls(walls: list[WallSeg], tol: float) -> None:
    """Extend/trim wall ends onto perpendicular walls they nearly touch (in place).

    Horizontal wall ends snap to the x of a nearby vertical wall (and vice versa) when the
    end lies within ``tol`` of that wall's span. This closes the half-thickness notches left
    by pixel-box centre-lines at corners and T-junctions.
    """
    verticals = [w for w in walls if not w.horizontal]
    horizontals = [w for w in walls if w.horizontal]

    def span(w: WallSeg, vertical: bool) -> tuple[float, float]:
        lo, hi = sorted((w.y1, w.y2) if vertical else (w.x1, w.x2))
        return lo, hi

    for h in horizontals:
        for end in ("1", "2"):
            ex = getattr(h, f"x{end}")
            best, best_d = None, tol
            for v in verticals:
                lo, hi = span(v, True)
                if not (lo - tol <= h.y1 <= hi + tol):
                    continue
                d = abs(ex - v.x1)
                if d <= best_d:
                    best, best_d = v, d
            if best is not None:
                setattr(h, f"x{end}", best.x1)
    for v in verticals:
        for end in ("1", "2"):
            ey = getattr(v, f"y{end}")
            best, best_d = None, tol
            for h in horizontals:
                lo, hi = span(h, False)
                if not (lo - tol <= v.x1 <= hi + tol):
                    continue
                d = abs(ey - h.y1)
                if d <= best_d:
                    best, best_d = h, d
            if best is not None:
                setattr(v, f"y{end}", best.y1)


def extract_geometry(
    detected: list[DetectedWall],
    *,
    pixels_per_meter: float,
    image_height_px: float,
    min_room_area_m2: float = 1.0,
) -> GeometryResult:
    issues: list[str] = []
    if not detected:
        return GeometryResult([], [], [], pixels_per_meter, ["No walls detected"])

    walls = pixels_to_plan(detected, pixels_per_meter, image_height_px)
    walls, openings = _bridge_gaps(walls)

    mean_t = sum(w.thickness for w in walls) / len(walls)
    _snap_walls(walls, tol=max(mean_t * 1.5, 0.15))

    # Stable ordering and ids after merging.
    walls.sort(key=lambda w: (not w.horizontal, round(w.y1, 3), round(w.x1, 3)))
    id_map = {}
    for i, w in enumerate(walls):
        id_map[w.id] = f"w{i + 1}"
    for op in openings:
        op.wall_id = id_map[op.wall_id]
    for w in walls:
        w.id = id_map[w.id]
    # Normalise direction so start <= end (deterministic offsets).
    for w in walls:
        if (w.x2, w.y2) < (w.x1, w.y1):
            w.x1, w.y1, w.x2, w.y2 = w.x2, w.y2, w.x1, w.y1

    lines = [LineString([(w.x1, w.y1), (w.x2, w.y2)]) for w in walls]
    union = unary_union(lines)
    rooms: list[RoomPoly] = []
    polys = sorted(
        (p for p in polygonize(union) if p.is_valid and p.area >= min_room_area_m2),
        key=lambda p: (round(p.centroid.y, 3), round(p.centroid.x, 3)),
    )
    for i, p in enumerate(polys):
        rooms.append(RoomPoly(f"r{i + 1}", list(p.exterior.coords)[:-1], p.area))
    if not rooms:
        issues.append("No closed rooms could be formed from the detected walls")

    issues.extend(_connectivity_issues(walls, mean_t))
    minx, miny, maxx, maxy = union.bounds
    return GeometryResult(
        walls, openings, rooms, pixels_per_meter, issues, (minx, miny, maxx, maxy)
    )


def _connectivity_issues(walls: list[WallSeg], thickness: float) -> list[str]:
    """Report walls that touch no other wall (disconnected geometry)."""
    issues = []
    lines = {w.id: LineString([(w.x1, w.y1), (w.x2, w.y2)]) for w in walls}
    tol = max(thickness, 0.1)
    for wid, ln in lines.items():
        if not any(
            oid != wid and ln.distance(other) <= tol for oid, other in lines.items()
        ):
            issues.append(f"Wall {wid} is disconnected from all other walls")
    return issues


def point_in_any_room(x: float, y: float, rooms: list[RoomPoly]) -> bool:
    from shapely.geometry import Polygon

    return any(Polygon(r.coords).contains(Point(x, y)) for r in rooms)
