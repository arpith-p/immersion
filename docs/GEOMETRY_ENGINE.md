# Geometry engine
Pixels → plan metres with +y up (`y_m = (H − y_px)/ppm`). Steps: bridge collinear gaps 0.55–3.0 m into one wall +
inferred opening (≤1.3 m door, else window; confidence 0.45/0.30) → snap wall ends to perpendicular walls within
1.5× thickness → `polygonize(unary_union(centre-lines))` for rooms → report disconnected walls / no rooms.
Deterministic ordering and ids. Scale: user-supplied px/m or one known dimension; otherwise assumed (50 px/m) and
every geometric value is downgraded to `inferred` with a note. Orthogonal walls only.
