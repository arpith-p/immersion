# Interior engine
Input: validated IR whose rooms have a **type** (set by the architect; `unknown` rooms are skipped, never guessed).
Usable area = room centre-line polygon inset by half the adjacent wall thickness. Per-type recipes:
bedroom (bed against wall + bedside tables + wardrobe), living (sofa, coffee table, TV unit opposite),
dining (table + up to 4 chairs), kitchen (fridge in corner + flush counter run), bathroom (shower in corner, WC, basin).
Constraints: inside usable area, door zones clear (1 m each side of doors), front clearance per item,
tall items off windows, no overlaps, deterministic scan order. Anything that cannot be placed is reported with a reason.
Output items are `placement_provenance=inferred`, sizes `default` (catalog). Moving/rotating an item in the editor makes it
`manual`; manual items are kept as obstacles on re-layout. Re-running replaces only automatic items. Each run is a new IR version.
Meshes: each catalog item is a set of boxes in normalised item space scaled to its dimensions (`shared/furniture_catalog.py`).
Limits: rectangular-ish rooms; no recognition of existing furniture in the drawing; no materials/textures or lighting yet.
