# 3D engine
`mesh_engine`: IR → GLB (glTF 2.0, Y-up; plan (x,y,z) → glTF (x,z,−y)). Walls are boxes along centre-lines, extended
by half thickness at joined ends; openings split a wall into solid pieces (jamb spans, below-sill, above-head);
windows add a glass quad. Floors/ceilings: constrained Delaunay triangulation of room polygons. Nodes named
`walls|floors|ceilings|glass`. Output is byte-identical for identical IR. Tests check bounding box = 5.2×4.2×2.7 m
for a 5×4 m room with 0.2 m walls (tolerance 1e-4).
Viewer: orbit, and first-person with WASD/Shift, pointer-lock look, horizontal ray collision at two heights with
wall sliding, downward floor ray (cannot walk off floors). No stairs/multi-floor navigation yet.
