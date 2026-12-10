"""Procedural furniture catalog.

Each item has default dimensions (metres) and a mesh described as boxes in *normalised item
space*: x in [-0.5, 0.5] across the width, y in [-0.5, 0.5] front/back (+y = front, the side a
person faces/uses), z in [0, 1] of the item height. Scaling to real width/depth/height keeps one
description valid for any size. Dimensions here are catalog defaults, never measurements.
"""

from __future__ import annotations

from dataclasses import dataclass

# (x0, x1, y0, y1, z0, z1) in normalised item space
Part = tuple[float, float, float, float, float, float]


@dataclass(frozen=True)
class CatalogItem:
    id: str
    label: str
    width: float
    depth: float
    height: float
    material: str          # "furniture" | "upholstery" | "fixtures"
    parts: tuple[Part, ...]
    front_clearance: float = 0.0  # free floor needed in front for use (m)


def _legs(inset: float, top: float, leg: float = 0.06) -> tuple[Part, ...]:
    a, b = -0.5 + inset, 0.5 - inset
    return tuple(
        (x - leg / 2, x + leg / 2, y - leg / 2, y + leg / 2, 0.0, top)
        for x in (a, b) for y in (a, b)
    )


_FULL = (-0.5, 0.5, -0.5, 0.5)

CATALOG: dict[str, CatalogItem] = {
    i.id: i for i in (
        CatalogItem("bed_double", "Double bed", 1.6, 2.0, 0.9, "furniture", (
            (*_FULL, 0.0, 0.28),                              # frame
            (-0.48, 0.48, -0.47, 0.5, 0.28, 0.55),            # mattress
            (-0.5, 0.5, -0.5, -0.45, 0.0, 1.0),               # headboard (back, against wall)
        ), front_clearance=0.6),
        CatalogItem("nightstand", "Bedside table", 0.45, 0.4, 0.5, "furniture", (
            (*_FULL, 0.0, 1.0),)),
        CatalogItem("wardrobe", "Wardrobe", 1.8, 0.6, 2.1, "furniture", (
            (*_FULL, 0.0, 1.0),), front_clearance=0.7),
        CatalogItem("sofa", "Sofa", 2.0, 0.9, 0.85, "upholstery", (
            (*_FULL, 0.0, 0.45),                              # seat base
            (-0.5, 0.5, -0.5, -0.2, 0.45, 1.0),               # backrest
            (-0.5, -0.42, -0.2, 0.5, 0.45, 0.75),             # left arm
            (0.42, 0.5, -0.2, 0.5, 0.45, 0.75),               # right arm
        ), front_clearance=0.5),
        CatalogItem("coffee_table", "Coffee table", 1.0, 0.5, 0.4, "furniture", (
            (*_FULL, 0.88, 1.0), *_legs(0.04, 0.88))),
        CatalogItem("tv_unit", "TV unit", 1.6, 0.4, 0.5, "furniture", (
            (*_FULL, 0.0, 1.0),)),
        CatalogItem("dining_table", "Dining table", 1.6, 0.9, 0.75, "furniture", (
            (*_FULL, 0.93, 1.0), *_legs(0.05, 0.93, 0.08))),
        CatalogItem("chair", "Dining chair", 0.45, 0.45, 0.9, "furniture", (
            (*_FULL, 0.47, 0.54),                             # seat
            *_legs(0.05, 0.47, 0.07),
            (-0.5, 0.5, -0.5, -0.4, 0.54, 1.0),               # backrest (back = -y)
        )),
        CatalogItem("kitchen_base", "Base cabinet", 0.6, 0.6, 0.9, "furniture", (
            (-0.5, 0.5, -0.5, 0.5, 0.0, 0.94),
            (-0.5, 0.5, -0.5, 0.52, 0.94, 1.0),               # worktop slightly proud
        ), front_clearance=0.9),
        CatalogItem("fridge", "Refrigerator", 0.7, 0.7, 1.8, "fixtures", (
            (*_FULL, 0.0, 1.0),), front_clearance=0.8),
        CatalogItem("wc", "Toilet", 0.4, 0.7, 0.75, "fixtures", (
            (-0.5, 0.5, -0.1, 0.5, 0.0, 0.55),                # bowl
            (-0.5, 0.5, -0.5, -0.1, 0.0, 1.0),                # cistern
        ), front_clearance=0.6),
        CatalogItem("basin", "Wash basin", 0.55, 0.45, 0.85, "fixtures", (
            (-0.2, 0.2, -0.2, 0.2, 0.0, 0.75),                # pedestal
            (*_FULL, 0.75, 1.0),                              # bowl
        ), front_clearance=0.6),
        CatalogItem("shower", "Shower tray", 0.9, 0.9, 0.12, "fixtures", (
            (*_FULL, 0.0, 1.0),)),
    )
}


def item(catalog_id: str) -> CatalogItem:
    try:
        return CATALOG[catalog_id]
    except KeyError as exc:
        raise KeyError(f"unknown furniture catalog id {catalog_id!r}") from exc
