"""Architectural Intermediate Representation (IR).

The IR is the single source of truth between recognition, review/editing and 3D generation.
AI components only ever *produce IR*; the 3D engine only ever *consumes validated IR*.

Coordinate system (documented contract)
---------------------------------------
* Units: metres (``units == "meters"``).
* Plan axes: +x to the right, +y *up* on the page (i.e. image rows are flipped on import).
* +z is vertical. ``Floor.elevation`` is the z of the finished floor surface.
* Opening ``offset`` is measured in metres along the wall from ``start`` to ``end``.

Every measured property carries provenance: ``supplied`` (architect), ``extracted`` (read
from the drawing), ``inferred`` (system deduction) or ``default`` (configured assumption).
"""

from __future__ import annotations

import math
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
from shapely.geometry import Polygon

CURRENT_SCHEMA_VERSION = "0.10.0"


class Provenance(StrEnum):
    SUPPLIED = "supplied"
    EXTRACTED = "extracted"
    INFERRED = "inferred"
    DEFAULT = "default"


class Origin(StrEnum):
    """Whether geometry came from automatic detection or was authored/corrected by a human."""

    DETECTED = "detected"
    MANUAL = "manual"


class OpeningKind(StrEnum):
    DOOR = "door"
    WINDOW = "window"


class RoomType(StrEnum):
    UNKNOWN = "unknown"
    LIVING = "living"
    BEDROOM = "bedroom"
    KITCHEN = "kitchen"
    BATHROOM = "bathroom"
    DINING = "dining"
    HALLWAY = "hallway"
    STORAGE = "storage"
    UTILITY = "utility"
    BALCONY = "balcony"
    OTHER = "other"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Point(_Strict):
    x: float
    y: float

    def as_tuple(self) -> tuple[float, float]:
        return (self.x, self.y)


class FloatValue(_Strict):
    """A numeric value with provenance and confidence."""

    value: float
    provenance: Provenance
    confidence: float = Field(1.0, ge=0.0, le=1.0)

    @classmethod
    def default(cls, value: float) -> FloatValue:
        return cls(value=value, provenance=Provenance.DEFAULT, confidence=1.0)

    @classmethod
    def supplied(cls, value: float) -> FloatValue:
        return cls(value=value, provenance=Provenance.SUPPLIED, confidence=1.0)

    @classmethod
    def extracted(cls, value: float, confidence: float = 0.8) -> FloatValue:
        return cls(value=value, provenance=Provenance.EXTRACTED, confidence=confidence)

    @classmethod
    def inferred(cls, value: float, confidence: float = 0.5) -> FloatValue:
        return cls(value=value, provenance=Provenance.INFERRED, confidence=confidence)


class Wall(_Strict):
    id: str
    start: Point
    end: Point
    thickness: FloatValue
    height: FloatValue
    is_exterior: bool | None = None
    origin: Origin = Origin.DETECTED
    confidence: float = Field(1.0, ge=0.0, le=1.0)

    @property
    def length(self) -> float:
        return math.hypot(self.end.x - self.start.x, self.end.y - self.start.y)


class Opening(_Strict):
    id: str
    wall_id: str
    kind: OpeningKind
    offset: FloatValue
    width: FloatValue
    height: FloatValue
    sill_height: FloatValue
    style: str | None = None
    origin: Origin = Origin.DETECTED
    confidence: float = Field(1.0, ge=0.0, le=1.0)


class Room(_Strict):
    id: str
    name: str = ""
    name_provenance: Provenance = Provenance.DEFAULT
    room_type: RoomType = RoomType.UNKNOWN
    polygon: list[Point]
    origin: Origin = Origin.DETECTED
    confidence: float = Field(1.0, ge=0.0, le=1.0)

    def shapely(self) -> Polygon:
        return Polygon([p.as_tuple() for p in self.polygon])

    @property
    def area(self) -> float:
        return abs(self.shapely().area)


class Staircase(_Strict):
    id: str
    polygon: list[Point]
    direction: Point | None = None
    rise: FloatValue | None = None
    to_floor_id: str | None = None
    origin: Origin = Origin.DETECTED
    confidence: float = Field(1.0, ge=0.0, le=1.0)


class Furniture(_Strict):
    """A placed furniture item.

    ``x``/``y`` is the footprint centre; ``rotation_deg`` is the direction (CCW from +x) the
    item's front faces. Dimensions come from the catalog (provenance ``default``) unless the
    architect overrides them. Automatic layout is a *suggestion*: ``placement_provenance`` is
    ``inferred`` and ``origin`` is ``detected`` until a human moves or confirms it.
    """

    id: str
    catalog_id: str
    room_id: str | None = None
    x: float
    y: float
    rotation_deg: float = 0.0
    width: FloatValue
    depth: FloatValue
    height: FloatValue
    placement_provenance: Provenance = Provenance.INFERRED
    origin: Origin = Origin.DETECTED
    confidence: float = Field(0.5, ge=0.0, le=1.0)


class Dimension(_Strict):
    id: str
    start: Point
    end: Point
    value: FloatValue
    label: str | None = None


class Floor(_Strict):
    id: str
    level: int = 0
    elevation: FloatValue
    ceiling_height: FloatValue
    floor_thickness: FloatValue
    walls: list[Wall] = Field(default_factory=list)
    openings: list[Opening] = Field(default_factory=list)
    rooms: list[Room] = Field(default_factory=list)
    staircases: list[Staircase] = Field(default_factory=list)
    dimensions: list[Dimension] = Field(default_factory=list)
    furniture: list[Furniture] = Field(default_factory=list)


class ScaleInfo(_Strict):
    pixels_per_meter: FloatValue | None = None


class Metadata(_Strict):
    project_name: str = ""
    source_file_id: str | None = None
    generator: str = "immersion"
    created_at: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
    notes: list[str] = Field(default_factory=list)


class ArchitecturalIR(_Strict):
    schema_version: str = CURRENT_SCHEMA_VERSION
    units: Literal["meters"] = "meters"
    metadata: Metadata = Field(default_factory=Metadata)
    scale: ScaleInfo = Field(default_factory=ScaleInfo)
    floors: list[Floor] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check_version(self) -> ArchitecturalIR:
        if self.schema_version != CURRENT_SCHEMA_VERSION:
            raise ValueError(
                f"schema_version {self.schema_version} != {CURRENT_SCHEMA_VERSION}; "
                "run shared.ir.load_ir() to migrate"
            )
        return self


# --------------------------------------------------------------------------- validation


class IRValidationError(ValueError):
    def __init__(self, issues: list[Issue]):
        self.issues = issues
        super().__init__("; ".join(f"{i.path}: {i.message}" for i in issues if i.level == "error"))


class Issue(_Strict):
    level: Literal["error", "warning"]
    path: str
    message: str


def validate_integrity(ir: ArchitecturalIR) -> list[Issue]:
    """Semantic validation beyond what the pydantic types guarantee.

    Returns every issue found; callers decide whether warnings are acceptable. Errors make the
    IR unfit for 3D generation.
    """
    issues: list[Issue] = []

    def err(path: str, msg: str) -> None:
        issues.append(Issue(level="error", path=path, message=msg))

    def warn(path: str, msg: str) -> None:
        issues.append(Issue(level="warning", path=path, message=msg))

    seen_floor_ids: set[str] = set()
    for fi, floor in enumerate(ir.floors):
        fp = f"floors[{fi}]"
        if floor.id in seen_floor_ids:
            err(fp, f"duplicate floor id {floor.id!r}")
        seen_floor_ids.add(floor.id)

        if floor.ceiling_height.value <= 0:
            err(f"{fp}.ceiling_height", "must be > 0")
        if floor.floor_thickness.value < 0:
            err(f"{fp}.floor_thickness", "must be >= 0")

        walls: dict[str, Wall] = {}
        for wi, wall in enumerate(floor.walls):
            wp = f"{fp}.walls[{wi}]"
            if wall.id in walls:
                err(wp, f"duplicate wall id {wall.id!r}")
            walls[wall.id] = wall
            if wall.length < 1e-6:
                err(wp, "zero-length wall")
            if wall.thickness.value <= 0:
                err(f"{wp}.thickness", "must be > 0")
            if wall.height.value <= 0:
                err(f"{wp}.height", "must be > 0")
            if wall.confidence < 0.5:
                warn(wp, f"low-confidence wall ({wall.confidence:.2f}); review recommended")

        opening_ids: set[str] = set()
        per_wall: dict[str, list[Opening]] = {}
        for oi, op in enumerate(floor.openings):
            op_path = f"{fp}.openings[{oi}]"
            if op.id in opening_ids:
                err(op_path, f"duplicate opening id {op.id!r}")
            opening_ids.add(op.id)
            wall = walls.get(op.wall_id)
            if wall is None:
                err(op_path, f"references unknown wall {op.wall_id!r}")
                continue
            if op.width.value <= 0 or op.height.value <= 0:
                err(op_path, "width/height must be > 0")
            if op.offset.value < -1e-9 or op.offset.value + op.width.value > wall.length + 1e-6:
                err(op_path, "opening extends beyond the wall it belongs to")
            if op.sill_height.value < 0:
                err(op_path, "sill height must be >= 0")
            if op.sill_height.value + op.height.value > wall.height.value + 1e-6:
                warn(op_path, "opening is taller than its wall; it will be clipped")
            if op.confidence < 0.5:
                warn(op_path, f"low-confidence opening ({op.confidence:.2f}); review recommended")
            per_wall.setdefault(op.wall_id, []).append(op)

        for wall_id, ops in per_wall.items():
            ops_sorted = sorted(ops, key=lambda o: o.offset.value)
            for a, b in zip(ops_sorted, ops_sorted[1:], strict=False):
                if a.offset.value + a.width.value > b.offset.value + 1e-6:
                    err(f"{fp}.walls[{wall_id}]", f"openings {a.id!r} and {b.id!r} overlap")

        room_ids: set[str] = set()
        for ri, room in enumerate(floor.rooms):
            rp = f"{fp}.rooms[{ri}]"
            if room.id in room_ids:
                err(rp, f"duplicate room id {room.id!r}")
            room_ids.add(room.id)
            if len(room.polygon) < 3:
                err(rp, "room polygon needs >= 3 points")
                continue
            poly = room.shapely()
            if not poly.is_valid:
                err(rp, "room polygon is invalid (self-intersecting)")
            elif poly.area < 1e-6:
                err(rp, "room polygon has zero area")
            if room.confidence < 0.5:
                warn(rp, f"low-confidence room ({room.confidence:.2f}); review recommended")

        issues.extend(_validate_furniture(floor, fp))

    return issues


def furniture_footprint(f: Furniture) -> Polygon:
    import math

    th = math.radians(f.rotation_deg)
    fx, fy = math.cos(th), math.sin(th)       # front axis
    ax, ay = math.sin(th), -math.cos(th)      # width axis (right-hand of front)
    hw, hd = f.width.value / 2, f.depth.value / 2
    return Polygon([
        (f.x + ax * sx * hw + fx * sy * hd, f.y + ay * sx * hw + fy * sy * hd)
        for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))
    ])


def _validate_furniture(floor: Floor, fp: str) -> list[Issue]:
    out: list[Issue] = []
    room_polys = {r.id: r.shapely() for r in floor.rooms if len(r.polygon) >= 3}
    ids: set[str] = set()
    prints: list[tuple[Furniture, Polygon]] = []
    for i, f in enumerate(floor.furniture):
        p = f"{fp}.furniture[{i}]"
        if f.id in ids:
            out.append(Issue(level="error", path=p, message=f"duplicate furniture id {f.id!r}"))
        ids.add(f.id)
        if min(f.width.value, f.depth.value, f.height.value) <= 0:
            out.append(Issue(level="error", path=p, message="dimensions must be > 0"))
            continue
        if f.room_id is not None and f.room_id not in room_polys:
            out.append(Issue(level="error", path=p, message=f"unknown room {f.room_id!r}"))
            continue
        foot = furniture_footprint(f)
        if f.room_id and foot.difference(room_polys[f.room_id].buffer(0.02)).area > 0.02:
            out.append(Issue(level="warning", path=p,
                             message="furniture extends outside its room; review placement"))
        prints.append((f, foot))
    for n, (a, pa) in enumerate(prints):
        for b, pb in prints[n + 1 :]:
            if pa.intersection(pb).area > 0.01:
                out.append(Issue(level="warning", path=fp,
                                 message=f"furniture {a.id!r} overlaps {b.id!r}"))
    return out


def assert_valid(ir: ArchitecturalIR) -> list[Issue]:
    """Raise :class:`IRValidationError` on errors; return the warnings otherwise."""
    issues = validate_integrity(ir)
    errors = [i for i in issues if i.level == "error"]
    if errors:
        raise IRValidationError(issues)
    return issues


# --------------------------------------------------------------------------- migration

MigrationFn = Any  # Callable[[dict], dict]


def _migrate_0_8_to_0_9(data: dict) -> dict:
    """0.9 introduced ``origin`` on walls/openings/rooms/staircases (editor support)."""
    for floor in data.get("floors", []):
        for key in ("walls", "openings", "rooms", "staircases"):
            for item in floor.get(key, []):
                item.setdefault("origin", Origin.DETECTED.value)
    data["schema_version"] = "0.9.0"
    return data


def _migrate_0_9_to_0_10(data: dict) -> dict:
    """0.10 added ``furniture`` to floors (interior layout)."""
    for floor in data.get("floors", []):
        floor.setdefault("furniture", [])
    data["schema_version"] = "0.10.0"
    return data


# from_version -> function producing the next version
MIGRATIONS: dict[str, MigrationFn] = {
    "0.8.0": _migrate_0_8_to_0_9,
    "0.9.0": _migrate_0_9_to_0_10,
}


class UnsupportedSchemaVersion(ValueError):
    pass


def migrate(data: dict) -> dict:
    """Upgrade a raw IR dict to :data:`CURRENT_SCHEMA_VERSION` (does not mutate the input)."""
    import copy

    data = copy.deepcopy(data)
    seen: set[str] = set()
    while (version := data.get("schema_version")) != CURRENT_SCHEMA_VERSION:
        if version in seen or version not in MIGRATIONS:
            raise UnsupportedSchemaVersion(f"cannot migrate schema_version {version!r}")
        seen.add(version)
        data = MIGRATIONS[version](data)
    return data


def load_ir(data: dict | str | bytes) -> ArchitecturalIR:
    """Parse, migrate and structurally validate IR from JSON text or a dict."""
    import json

    if isinstance(data, (str, bytes)):
        data = json.loads(data)
    try:
        return ArchitecturalIR.model_validate(migrate(data))
    except ValidationError as exc:
        raise IRValidationError(
            [Issue(level="error", path=".".join(map(str, e["loc"])), message=e["msg"])
             for e in exc.errors()]
        ) from exc


def dump_ir(ir: ArchitecturalIR) -> dict:
    return ir.model_dump(mode="json")


def json_schema() -> dict:
    return ArchitecturalIR.model_json_schema()
