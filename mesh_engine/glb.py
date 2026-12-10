"""Minimal glTF 2.0 binary (GLB) writer. Pure Python + numpy, no external 3D dependency."""

from __future__ import annotations

import json
import struct

import numpy as np


class MeshBuffer:
    """Accumulates triangles for one material. Z-up plan space is converted at export."""

    def __init__(self) -> None:
        self.positions: list[tuple[float, float, float]] = []
        self.normals: list[tuple[float, float, float]] = []
        self.indices: list[int] = []

    def add_quad(self, a, b, c, d) -> None:
        """Counter-clockwise quad (outward normal by right-hand rule)."""
        pa, pb, pc, pd = (np.array(p, dtype=float) for p in (a, b, c, d))
        n = np.cross(pb - pa, pc - pa)
        norm = np.linalg.norm(n)
        n = n / norm if norm > 0 else np.array([0.0, 0.0, 1.0])
        base = len(self.positions)
        for p in (a, b, c, d):
            self.positions.append(tuple(float(v) for v in p))
            self.normals.append(tuple(float(v) for v in n))
        self.indices += [base, base + 1, base + 2, base, base + 2, base + 3]

    def add_triangle(self, a, b, c) -> None:
        pa, pb, pc = (np.array(p, dtype=float) for p in (a, b, c))
        n = np.cross(pb - pa, pc - pa)
        norm = np.linalg.norm(n)
        n = n / norm if norm > 0 else np.array([0.0, 0.0, 1.0])
        base = len(self.positions)
        for p in (a, b, c):
            self.positions.append(tuple(float(v) for v in p))
            self.normals.append(tuple(float(v) for v in n))
        self.indices += [base, base + 1, base + 2]

    def add_box(self, origin, u, v, w) -> None:
        """Parallelepiped from ``origin`` spanned by edge vectors u, v, w (u x v . w > 0)."""
        o = np.array(origin, dtype=float)
        u, v, w = (np.array(e, dtype=float) for e in (u, v, w))
        if np.dot(np.cross(u, v), w) < 0:
            v = -v  # keep outward-facing winding regardless of input handedness
            o = o - v
        p = [o, o + u, o + u + v, o + v, o + w, o + u + w, o + u + v + w, o + v + w]
        self.add_quad(p[0], p[3], p[2], p[1])  # bottom (-w)
        self.add_quad(p[4], p[5], p[6], p[7])  # top (+w)
        self.add_quad(p[0], p[1], p[5], p[4])  # -v face
        self.add_quad(p[1], p[2], p[6], p[5])  # +u face
        self.add_quad(p[2], p[3], p[7], p[6])  # +v face
        self.add_quad(p[3], p[0], p[4], p[7])  # -u face

    @property
    def empty(self) -> bool:
        return not self.indices


def _zup_to_yup(arr: np.ndarray) -> np.ndarray:
    """glTF is Y-up, right-handed: (x, y, z)_plan -> (x, z, -y)."""
    return np.stack([arr[:, 0], arr[:, 2], -arr[:, 1]], axis=1)


def write_glb(meshes: dict[str, tuple[MeshBuffer, dict]]) -> bytes:
    """``meshes``: node name -> (buffer, material dict). Returns GLB bytes."""
    blob = bytearray()
    buffer_views, accessors, materials, gltf_meshes, nodes = [], [], [], [], []

    def add_view(data: bytes, target: int) -> int:
        while len(blob) % 4:
            blob.append(0)
        buffer_views.append(
            {"buffer": 0, "byteOffset": len(blob), "byteLength": len(data), "target": target}
        )
        blob.extend(data)
        return len(buffer_views) - 1

    for name, (mb, mat) in meshes.items():
        if mb.empty:
            continue
        pos = _zup_to_yup(np.array(mb.positions, dtype=np.float32))
        nrm = _zup_to_yup(np.array(mb.normals, dtype=np.float32))
        idx = np.array(mb.indices, dtype=np.uint32)
        pv = add_view(pos.astype("<f4").tobytes(), 34962)
        nv = add_view(nrm.astype("<f4").tobytes(), 34962)
        iv = add_view(idx.astype("<u4").tobytes(), 34963)
        accessors += [
            {"bufferView": pv, "componentType": 5126, "count": len(pos), "type": "VEC3",
             "min": pos.min(axis=0).tolist(), "max": pos.max(axis=0).tolist()},
            {"bufferView": nv, "componentType": 5126, "count": len(nrm), "type": "VEC3"},
            {"bufferView": iv, "componentType": 5125, "count": len(idx), "type": "SCALAR"},
        ]
        a = len(accessors) - 3
        materials.append(mat | {"name": name})
        gltf_meshes.append(
            {"name": name,
             "primitives": [{"attributes": {"POSITION": a, "NORMAL": a + 1}, "indices": a + 2,
                             "material": len(materials) - 1, "mode": 4}]}
        )
        nodes.append({"name": name, "mesh": len(gltf_meshes) - 1})

    if not nodes:
        raise ValueError("model contains no geometry")

    doc = {
        "asset": {"version": "2.0", "generator": "Immersion mesh_engine"},
        "scene": 0,
        "scenes": [{"nodes": list(range(len(nodes)))}],
        "nodes": nodes,
        "meshes": gltf_meshes,
        "materials": materials,
        "accessors": accessors,
        "bufferViews": buffer_views,
        "buffers": [{"byteLength": len(blob)}],
    }
    jbytes = json.dumps(doc, separators=(",", ":"), sort_keys=True).encode()
    jbytes += b" " * (-len(jbytes) % 4)
    bbytes = bytes(blob) + b"\x00" * (-len(blob) % 4)
    total = 12 + 8 + len(jbytes) + 8 + len(bbytes)
    return (
        struct.pack("<III", 0x46546C67, 2, total)
        + struct.pack("<II", len(jbytes), 0x4E4F534A) + jbytes
        + struct.pack("<II", len(bbytes), 0x004E4942) + bbytes
    )


def read_glb(data: bytes) -> tuple[dict, bytes]:
    """Parse a GLB back into (json, bin). Used by tests and verification."""
    magic, version, length = struct.unpack_from("<III", data, 0)
    if magic != 0x46546C67 or version != 2 or length != len(data):
        raise ValueError("not a valid GLB 2.0 file")
    jlen, jtype = struct.unpack_from("<II", data, 12)
    doc = json.loads(data[20 : 20 + jlen])
    blen, _ = struct.unpack_from("<II", data, 20 + jlen)
    return doc, data[28 + jlen : 28 + jlen + blen]
