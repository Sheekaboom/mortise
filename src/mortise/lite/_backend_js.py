"""The browser mesh backend: manifold-3d's WebAssembly build, called from Pyodide.

The page's worker loads manifold-3d and registers it as the JavaScript module `_manifold`
(web/lite.mjs). Same functions as `_backend_native`. manifold-3d's JavaScript meshes hold 32-bit
positions (about 7 significant digits), so REL_EPS is looser than natively; manifold computes in
double precision inside, so only input and output positions are rounded.

manifold objects live in WebAssembly memory and are freed when their Python handle is collected.
"""
from __future__ import annotations

from typing import Sequence

import _manifold as M  # registered by web/lite.mjs
from js import Float32Array, Object, Uint32Array
from pyodide.ffi import to_js

REL_EPS = 1e-5
NORMAL_EPS = 1e-8      # 1 - cos(angle) below which two plane normals count as equal


class BackendError(RuntimeError):
    """manifold rejected a mesh or an operation (for example, a mesh that is not closed)."""


class Handle:
    """A manifold-3d Manifold, deleted from WebAssembly memory when no longer referenced."""

    __slots__ = ("js",)

    def __init__(self, js_obj):
        self.js = js_obj

    def __del__(self):
        try:
            self.js.delete()
        except Exception:  # noqa: BLE001 - interpreter shutdown, or already deleted
            pass


def _js(x):
    return to_js(x, dict_converter=Object.fromEntries)


def _check(m, what: str) -> Handle:
    status = m.status()
    if status != "NoError":
        m.delete()
        raise BackendError(f"{what}: {status}")
    return Handle(m)


def make(verts, tris, face_ids) -> Handle:
    vp = Float32Array.new(_js([c for v in verts for c in v]))
    tv = Uint32Array.new(_js([i for t in tris for i in t]))
    fid = Uint32Array.new(_js(list(face_ids)))
    mesh = M.Mesh.new(_js({"numProp": 3, "vertProperties": vp, "triVerts": tv, "faceID": fid}))
    mesh.merge()
    try:
        m = M.Manifold.new(mesh)
    except Exception as e:  # noqa: BLE001 - manifold throws on a non-manifold mesh
        raise BackendError(f"mesh: {e}") from None
    return _check(m, "mesh")


def empty() -> Handle:
    return Handle(M.Manifold.new())


def transform(h: Handle, rows) -> Handle:
    (a, b, c, tx), (d, e, f, ty), (g, hh, i, tz) = rows
    mat = [a, d, g, 0.0, b, e, hh, 0.0, c, f, i, 0.0, tx, ty, tz, 1.0]     # column-major 4x4
    return Handle(h.js.transform(_js(mat)))


def union(hs: Sequence[Handle]) -> Handle:
    hs = [h for h in hs if not h.js.isEmpty()]
    if not hs:
        return empty()
    if len(hs) == 1:
        return hs[0]
    return _check(M.Manifold.union(_js([h.js for h in hs])), "union")


def difference(a: Handle, bs: Sequence[Handle]) -> Handle:
    bs = [b for b in bs if not b.js.isEmpty()]
    if not bs or a.js.isEmpty():
        return a
    return _check(M.Manifold.difference(_js([a.js, *(b.js for b in bs)])), "cut")


def intersection(a: Handle, bs: Sequence[Handle]) -> Handle:
    return _check(M.Manifold.intersection(_js([a.js, *(b.js for b in bs)])), "intersect")


def is_empty(h: Handle) -> bool:
    return bool(h.js.isEmpty())


def volume(h: Handle) -> float:
    return float(h.js.volume())


def bbox(h: Handle):
    b = h.js.boundingBox()
    lo, hi = b.min, b.max
    return (float(lo[0]), float(lo[1]), float(lo[2]), float(hi[0]), float(hi[1]), float(hi[2]))


def components(h: Handle) -> list[Handle]:
    parts = [Handle(p) for p in h.js.decompose()]
    if len(parts) <= 1:
        return parts or [h]
    solids = [p for p in parts if p.js.volume() > 0]
    voids = [p for p in parts if p.js.volume() <= 0]
    if not voids:
        return solids
    holes: list[list[Handle]] = [[] for _ in solids]

    def inside(inner, outer):
        a, b = bbox(inner), bbox(outer)
        return all(b[i] <= a[i] for i in range(3)) and all(a[i] <= b[i] for i in range(3, 6))

    for v in voids:
        hosts = [i for i, s in enumerate(solids) if inside(v, s)]
        if hosts:
            holes[min(hosts, key=lambda k: solids[k].js.volume())].append(v)
    return [Handle(M.Manifold.compose(_js([s.js, *(x.js for x in hs)]))) if hs else s
            for s, hs in zip(solids, holes)]


def mesh(h: Handle):
    m = h.js.getMesh()
    n = int(m.numProp)
    vp = m.vertProperties.to_py().tolist()
    verts = [vp[i:i + 3] for i in range(0, len(vp), n)]
    tv = m.triVerts.to_py().tolist()
    tris = [tv[i:i + 3] for i in range(0, len(tv), 3)]
    fids = m.faceID.to_py().tolist() if m.faceID is not None and m.faceID.length else [0] * len(tris)
    runs = [0] * len(tris)
    if m.runIndex is not None:
        ri = m.runIndex.to_py().tolist()
        for r in range(len(ri) - 1):
            for t in range(ri[r] // 3, ri[r + 1] // 3):
                runs[t] = r
    return verts, tris, [int(x) for x in fids], runs


def centroid(h: Handle):
    verts, tris, _, _ = mesh(h)
    total, cx, cy, cz = 0.0, 0.0, 0.0, 0.0
    for a, b, c in tris:
        ax, ay, az = verts[a]
        bx, by, bz = verts[b]
        qx, qy, qz = verts[c]
        v6 = ax * (by * qz - bz * qy) - ay * (bx * qz - bz * qx) + az * (bx * qy - by * qx)
        total += v6
        cx += (ax + bx + qx) * v6
        cy += (ay + by + qy) * v6
        cz += (az + bz + qz) * v6
    if abs(total) < 1e-15:
        b = bbox(h)
        return ((b[0] + b[3]) / 2, (b[1] + b[4]) / 2, (b[2] + b[5]) / 2)
    return (cx / (4 * total), cy / (4 * total), cz / (4 * total))


def revolve(polygons, segments: int, degrees: float) -> Handle:
    cs = M.CrossSection.new(_js([[list(p) for p in poly] for poly in polygons]), "EvenOdd")
    try:
        return _check(M.Manifold.revolve(cs, int(segments), float(degrees)), "revolve")
    finally:
        cs.delete()


def hull(points) -> Handle:
    return _check(M.Manifold.hull(_js([list(p) for p in points])), "hull")


def triangulate(polygons):
    tris = M.triangulate(_js([[list(p) for p in poly] for poly in polygons]))
    return [tuple(int(i) for i in t) for t in tris]


__all__ = ["NORMAL_EPS", "REL_EPS", "BackendError", "bbox", "centroid", "components", "difference", "empty", "hull",
           "intersection", "is_empty", "make", "mesh", "revolve", "transform", "triangulate", "union", "volume"]
