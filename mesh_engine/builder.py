"""Procedural building generation from validated IR.

Walls are extruded from their centre-lines with openings cut as separate solid pieces (below
sill / above head / full-height spans). Floors and ceilings come from room polygons. Output is
deterministic: the same IR always yields byte-identical GLB.
"""

from __future__ import annotations

import math

import numpy as np
from shapely import constrained_delaunay_triangles
from shapely.geometry import Polygon

from shared.furniture_catalog import item as catalog_item
from shared.ir import ArchitecturalIR, Floor, Furniture, Opening, Wall, assert_valid

from .glb import MeshBuffer, write_glb

MATERIALS = {
    "walls": {"pbrMetallicRoughness": {"baseColorFactor": [0.93, 0.92, 0.89, 1.0],
                                      "metallicFactor": 0.0, "roughnessFactor": 0.9}},
    "floors": {"pbrMetallicRoughness": {"baseColorFactor": [0.62, 0.50, 0.38, 1.0],
                                       "metallicFactor": 0.0, "roughnessFactor": 0.7},
               "doubleSided": True},
    "ceilings": {"pbrMetallicRoughness": {"baseColorFactor": [0.97, 0.97, 0.97, 1.0],
                                         "metallicFactor": 0.0, "roughnessFactor": 0.95},
                 "doubleSided": True},
    "furniture": {"pbrMetallicRoughness": {"baseColorFactor": [0.55, 0.38, 0.24, 1.0],
                                          "metallicFactor": 0.0, "roughnessFactor": 0.6}},
    "upholstery": {"pbrMetallicRoughness": {"baseColorFactor": [0.42, 0.48, 0.55, 1.0],
                                           "metallicFactor": 0.0, "roughnessFactor": 0.95}},
    "fixtures": {"pbrMetallicRoughness": {"baseColorFactor": [0.95, 0.95, 0.96, 1.0],
                                         "metallicFactor": 0.0, "roughnessFactor": 0.25}},
    "glass": {"pbrMetallicRoughness": {"baseColorFactor": [0.6, 0.8, 0.9, 0.3],
                                      "metallicFactor": 0.0, "roughnessFactor": 0.05},
              "alphaMode": "BLEND", "doubleSided": True},
}


def _wall_pieces(length: float, height: float, openings: list[Opening]) -> tuple[list, list]:
    """Return (solid boxes, glass panes) as (s0, s1, z0, z1) rectangles in wall-local space."""
    solids, glass = [], []
    cursor = 0.0
    for op in sorted(openings, key=lambda o: o.offset.value):
        s0 = max(0.0, op.offset.value)
        s1 = min(length, s0 + op.width.value)
        z0 = max(0.0, op.sill_height.value)
        z1 = min(height, z0 + op.height.value)
        if s0 > cursor + 1e-9:
            solids.append((cursor, s0, 0.0, height))
        if z0 > 1e-9:
            solids.append((s0, s1, 0.0, z0))
        if z1 < height - 1e-9:
            solids.append((s0, s1, z1, height))
        if op.kind == "window":
            glass.append((s0, s1, z0, z1))
        cursor = s1
    if cursor < length - 1e-9:
        solids.append((cursor, length, 0.0, height))
    return solids, glass


def _touches_other_wall(point: tuple[float, float], wall: Wall, floor: Floor, tol: float) -> bool:
    for other in floor.walls:
        if other.id == wall.id:
            continue
        (ax, ay), (bx, by) = other.start.as_tuple(), other.end.as_tuple()
        dx, dy = bx - ax, by - ay
        denom = dx * dx + dy * dy
        t = 0.0 if denom == 0 else max(0.0, min(1.0, ((point[0] - ax) * dx + (point[1] - ay) * dy) / denom))
        if math.hypot(point[0] - (ax + t * dx), point[1] - (ay + t * dy)) <= tol:
            return True
    return False


def _add_wall(wall: Wall, floor: Floor, z_base: float, walls: MeshBuffer, glass: MeshBuffer):
    sx, sy = wall.start.as_tuple()
    ex, ey = wall.end.as_tuple()
    length = wall.length
    ux, uy = (ex - sx) / length, (ey - sy) / length
    nx, ny = -uy, ux
    t = wall.thickness.value
    # Extend ends that join another wall by half a thickness to close outer corners.
    ext0 = t / 2 if _touches_other_wall((sx, sy), wall, floor, t) else 0.0
    ext1 = t / 2 if _touches_other_wall((ex, ey), wall, floor, t) else 0.0
    ox, oy = sx - ux * ext0, sy - uy * ext0
    total = length + ext0 + ext1

    ops = [o for o in floor.openings if o.wall_id == wall.id]
    # Openings are specified relative to the true start; shift into the extended frame.
    shifted = [
        o.model_copy(update={"offset": o.offset.model_copy(
            update={"value": o.offset.value + ext0})})
        for o in ops
    ]
    solids, panes = _wall_pieces(total, wall.height.value, shifted)

    for s0, s1, z0, z1 in solids:
        origin = (ox + ux * s0 - nx * t / 2, oy + uy * s0 - ny * t / 2, z_base + z0)
        walls.add_box(origin, (ux * (s1 - s0), uy * (s1 - s0), 0), (nx * t, ny * t, 0),
                      (0, 0, z1 - z0))
    for s0, s1, z0, z1 in panes:
        mx, my = ox + ux * s0, oy + uy * s0
        glass.add_quad((mx, my, z_base + z0), (mx + ux * (s1 - s0), my + uy * (s1 - s0), z_base + z0),
                       (mx + ux * (s1 - s0), my + uy * (s1 - s0), z_base + z1), (mx, my, z_base + z1))


def _triangulate(poly: Polygon) -> list[Polygon]:
    tris = constrained_delaunay_triangles(poly)
    return sorted(
        (g for g in tris.geoms if g.area > 1e-9),
        key=lambda g: (round(g.centroid.y, 6), round(g.centroid.x, 6)),
    )


def _add_room_surfaces(floor: Floor, z_floor: float, floors: MeshBuffer, ceilings: MeshBuffer):
    z_ceil = z_floor + floor.ceiling_height.value
    for room in floor.rooms:
        poly = room.shapely()
        if not poly.is_valid or poly.area < 1e-6:
            continue
        for tri in _triangulate(poly):
            pts = list(tri.exterior.coords)[:-1]
            if not tri.exterior.is_ccw:
                pts.reverse()
            floors.add_triangle(*[(x, y, z_floor) for x, y in pts])
            ceilings.add_triangle(*[(x, y, z_ceil) for x, y in reversed(pts)])


def _add_furniture(f: Furniture, z_base: float, buffers: dict[str, MeshBuffer]) -> None:
    cat = catalog_item(f.catalog_id)
    th = math.radians(f.rotation_deg)
    fx, fy = math.cos(th), math.sin(th)       # front axis
    ax, ay = math.sin(th), -math.cos(th)      # width axis
    w, d, h = f.width.value, f.depth.value, f.height.value
    buf = buffers[cat.material]
    for x0, x1, y0, y1, z0, z1 in cat.parts:
        origin = (f.x + ax * x0 * w + fx * y0 * d, f.y + ay * x0 * w + fy * y0 * d,
                  z_base + z0 * h)
        buf.add_box(origin, (ax * (x1 - x0) * w, ay * (x1 - x0) * w, 0),
                    (fx * (y1 - y0) * d, fy * (y1 - y0) * d, 0), (0, 0, (z1 - z0) * h))


def generate_glb(ir: ArchitecturalIR) -> bytes:
    """Validate IR (raises on errors) and generate a GLB for all floors."""
    assert_valid(ir)
    walls, floors, ceilings, glass = MeshBuffer(), MeshBuffer(), MeshBuffer(), MeshBuffer()
    furn = {k: MeshBuffer() for k in ("furniture", "upholstery", "fixtures")}
    for floor in sorted(ir.floors, key=lambda f: f.level):
        z = floor.elevation.value
        for wall in floor.walls:
            _add_wall(wall, floor, z, walls, glass)
        _add_room_surfaces(floor, z, floors, ceilings)
        for piece in floor.furniture:
            _add_furniture(piece, z, furn)
    return write_glb({
        "walls": (walls, MATERIALS["walls"]),
        "floors": (floors, MATERIALS["floors"]),
        "ceilings": (ceilings, MATERIALS["ceilings"]),
        **{k: (v, MATERIALS[k]) for k, v in furn.items()},
        "glass": (glass, MATERIALS["glass"]),
    })


def glb_bounds(glb: bytes) -> tuple[np.ndarray, np.ndarray]:
    """Axis-aligned bounds of the whole model in *plan* axes (x, y, z-up), for verification."""
    from .glb import read_glb

    doc, _ = read_glb(glb)
    mins, maxs = [], []
    for acc in doc["accessors"]:
        if "min" in acc:
            mins.append(acc["min"])
            maxs.append(acc["max"])
    lo, hi = np.min(mins, axis=0), np.max(maxs, axis=0)
    # glTF (x, y_up, z) -> plan (x, y=-z, z=y_up)
    return (np.array([lo[0], -hi[2], lo[1]]), np.array([hi[0], -lo[2], hi[1]]))
