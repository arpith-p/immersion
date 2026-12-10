"""Build validated architectural IR from extracted geometry, applying documented defaults."""

from __future__ import annotations

from shared.defaults import DEFAULTS, DefaultAttributes
from shared.ir import (
    ArchitecturalIR,
    FloatValue,
    Floor,
    Metadata,
    Opening,
    OpeningKind,
    Origin,
    Point,
    Provenance,
    Room,
    ScaleInfo,
    Wall,
)

from .extraction import GeometryResult


def build_ir(
    geometry: GeometryResult,
    *,
    project_name: str = "",
    source_file_id: str | None = None,
    scale_supplied: bool,
    defaults: DefaultAttributes = DEFAULTS,
) -> ArchitecturalIR:
    """Create IR for a single-floor plan.

    * Plan-derived values (positions, lengths, thickness, opening widths) are ``extracted`` --
      but their *metric* accuracy depends on the scale, so when the scale was assumed rather than
      supplied, everything geometric is downgraded to ``inferred`` and flagged.
    * Heights and sills are never read from a 2D plan: always ``default`` unless supplied later.
    """
    geo_prov = Provenance.EXTRACTED if scale_supplied else Provenance.INFERRED
    notes: list[str] = list(geometry.issues)
    if not scale_supplied:
        notes.append(
            f"Scale was ASSUMED ({geometry.pixels_per_meter:.1f} px/m); all metric values are "
            "unverified. Supply a known dimension to calibrate."
        )

    def geo(value: float, conf: float) -> FloatValue:
        return FloatValue(value=round(value, 4), provenance=geo_prov, confidence=conf)

    walls: list[Wall] = []
    for w in geometry.walls:
        walls.append(
            Wall(
                id=w.id,
                start=Point(x=round(w.x1, 4), y=round(w.y1, 4)),
                end=Point(x=round(w.x2, 4), y=round(w.y2, 4)),
                thickness=geo(w.thickness, w.confidence),
                height=FloatValue.default(defaults.wall_height),
                origin=Origin.DETECTED,
                confidence=round(w.confidence if scale_supplied else min(w.confidence, 0.6), 3),
            )
        )

    openings: list[Opening] = []
    for i, op in enumerate(geometry.openings):
        is_door = op.kind == "door"
        openings.append(
            Opening(
                id=f"o{i + 1}",
                wall_id=op.wall_id,
                kind=OpeningKind.DOOR if is_door else OpeningKind.WINDOW,
                offset=FloatValue.inferred(round(op.offset, 4), op.confidence),
                width=FloatValue.inferred(round(op.width, 4), op.confidence),
                height=FloatValue.default(
                    defaults.door_height if is_door else defaults.window_height
                ),
                sill_height=FloatValue.default(0.0 if is_door else defaults.window_sill_height),
                confidence=op.confidence,
            )
        )

    rooms: list[Room] = [
        Room(
            id=r.id,
            name=f"Room {i + 1}",
            name_provenance=Provenance.DEFAULT,
            polygon=[Point(x=round(x, 4), y=round(y, 4)) for x, y in r.coords],
            confidence=0.7 if scale_supplied else 0.5,
        )
        for i, r in enumerate(geometry.rooms)
    ]

    floor = Floor(
        id="f0",
        level=0,
        elevation=FloatValue.default(0.0),
        ceiling_height=FloatValue.default(defaults.ceiling_height),
        floor_thickness=FloatValue.default(defaults.floor_thickness),
        walls=walls,
        openings=openings,
        rooms=rooms,
    )
    return ArchitecturalIR(
        metadata=Metadata(project_name=project_name, source_file_id=source_file_id, notes=notes),
        scale=ScaleInfo(
            pixels_per_meter=(
                FloatValue.supplied(geometry.pixels_per_meter)
                if scale_supplied
                else FloatValue.default(geometry.pixels_per_meter)
            )
        ),
        floors=[floor],
    )
