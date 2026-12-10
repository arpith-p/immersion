# blender_engine (not implemented)

Blender automation (spec v0.10) is **not implemented**: Blender is not installed in the
development environment and could not be verified. Procedural geometry and GLB export are
implemented in pure Python in `mesh_engine/` instead, which satisfies the "real GLB from validated
IR" acceptance criterion but NOT the "Blender automation" one. Blender will be added later for
baked lighting / material work (v1.3+) consuming the same validated IR.
