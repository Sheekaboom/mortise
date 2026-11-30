"""The mesh backend for the Lite kernel: the only module that talks to manifold.

The kernel (pure Python) builds every solid as an explicit triangle mesh with a face ID per triangle,
and calls only the functions below. Natively they use the `manifold3d` Python package (with NumPy),
which is what the parity suite runs on (LK-040). In the browser, a module with the same functions
over manifold-3d's JavaScript build takes its place (open question Q3; feature 001 task T04).

Meshes are double precision (`Mesh64`), so all-planar shapes match CadQuery's volume to 1e-6.
"""
from __future__ import annotations

from typing import Sequence

import manifold3d as _m
import numpy as _np

Handle = _m.Manifold


class BackendError(RuntimeError):
    """manifold rejected a mesh or an operation (for example, a mesh that is not closed)."""


def _check(h: Handle, what: str) -> Handle:
    status = h.status()
    if status != _m.Error.NoError:
        raise BackendError(f"{what}: {status.name}")
    return h


def make(verts: Sequence[Sequence[float]], tris: Sequence[Sequence[int]], face_ids: Sequence[int]) -> Handle:
    """A solid from a closed, outward-wound triangle mesh, with one face ID per triangle."""
    v = _np.asarray(verts, dtype=_np.float64).reshape(-1, 3)
    t = _np.asarray(tris, dtype=_np.uint64).reshape(-1, 3)
    f = _np.asarray(face_ids, dtype=_np.uint32)
    mesh = _m.Mesh64(vert_properties=_np.ascontiguousarray(v), tri_verts=_np.ascontiguousarray(t), face_id=f)
    mesh.merge()
    return _check(_m.Manifold(mesh), "mesh")


def empty() -> Handle:
    return _m.Manifold()


def transform(h: Handle, rows: Sequence[Sequence[float]]) -> Handle:
    """Apply an affine transform given as 3 rows of [R | t]. Mirrors keep the solid outward-facing."""
    return h.transform(_np.asarray(rows, dtype=_np.float64).reshape(3, 4))


def union(hs: Sequence[Handle]) -> Handle:
    hs = [h for h in hs if not h.is_empty()]
    if not hs:
        return empty()
    if len(hs) == 1:
        return hs[0]
    return _check(_m.Manifold.batch_boolean(list(hs), _m.OpType.Add), "union")


def difference(a: Handle, bs: Sequence[Handle]) -> Handle:
    bs = [b for b in bs if not b.is_empty()]
    if not bs or a.is_empty():
        return a
    return _check(_m.Manifold.batch_boolean([a, *bs], _m.OpType.Subtract), "cut")


def intersection(a: Handle, bs: Sequence[Handle]) -> Handle:
    return _check(_m.Manifold.batch_boolean([a, *bs], _m.OpType.Intersect), "intersect")


def is_empty(h: Handle) -> bool:
    return h.is_empty()


def volume(h: Handle) -> float:
    return float(h.volume())


def bbox(h: Handle) -> tuple[float, float, float, float, float, float]:
    """(xmin, ymin, zmin, xmax, ymax, zmax)."""
    return tuple(float(v) for v in h.bounding_box())


def components(h: Handle) -> list[Handle]:
    """The separate solids in `h`. manifold returns an internal void (a cavity) as its own piece with
    negative volume; each void is put back into the smallest solid that contains it, so a box with a
    sealed cavity is one solid, as in OpenCascade."""
    parts = list(h.decompose())
    if len(parts) <= 1:
        return parts
    solids = [p for p in parts if p.volume() > 0]
    voids = [p for p in parts if p.volume() <= 0]
    if not voids:
        return solids
    holes: list[list[Handle]] = [[] for _ in solids]

    def inside(inner, outer):
        a, b = inner.bounding_box(), outer.bounding_box()
        return all(b[i] <= a[i] for i in range(3)) and all(a[i] <= b[i] for i in range(3, 6))

    for v in voids:
        hosts = [i for i, s in enumerate(solids) if inside(v, s)]
        if hosts:
            i = min(hosts, key=lambda k: solids[k].volume())
            holes[i].append(v)
    return [_m.Manifold.compose([s, *hs]) if hs else s for s, hs in zip(solids, holes)]


def centroid(h: Handle) -> tuple[float, float, float]:
    """Centre of mass of the solid (uniform density), from the mesh by the divergence theorem."""
    mesh = h.to_mesh64()
    v = _np.asarray(mesh.vert_properties)[:, :3]
    t = _np.asarray(mesh.tri_verts, dtype=_np.int64)
    a, b, c = v[t[:, 0]], v[t[:, 1]], v[t[:, 2]]
    vol6 = _np.einsum("ij,ij->i", a, _np.cross(b, c))          # 6 x signed tetra volume
    total = vol6.sum()
    if abs(total) < 1e-15:
        lo = v.min(axis=0)
        hi = v.max(axis=0)
        return tuple(float(x) for x in (lo + hi) / 2)
    cen = ((a + b + c) * vol6[:, None]).sum(axis=0) / (4.0 * total)
    return tuple(float(x) for x in cen)


def mesh(h: Handle) -> tuple[list, list, list, list]:
    """(vertices, triangles, face_id per triangle, run number per triangle).

    Two copies of one shape in a result (a part and its mirror image) keep the same face IDs, but
    come from different runs; (run, face_id) tells their faces apart.
    """
    m = h.to_mesh64()
    v = _np.asarray(m.vert_properties)[:, :3].tolist()
    t = _np.asarray(m.tri_verts, dtype=_np.int64).tolist()
    f = list(m.face_id) if len(m.face_id) else [0] * len(t)
    run_index = list(m.run_index)
    runs = [0] * len(t)
    for r in range(len(run_index) - 1):
        lo, hi = run_index[r] // 3, run_index[r + 1] // 3
        for i in range(lo, hi):
            runs[i] = r
    return v, t, [int(x) for x in f], runs


def revolve(polygons: Sequence[Sequence[Sequence[float]]], segments: int, degrees: float) -> Handle:
    """Revolve 2D polygons (x = radius >= 0, y = height; holes allowed, even-odd fill) about the Y
    axis, which becomes Z. The sweep starts at +X and turns right-handed about +Z by `degrees`."""
    polys = [_np.asarray(p, dtype=_np.float64).reshape(-1, 2) for p in polygons]
    cs = _m.CrossSection(polys, _m.FillRule.EvenOdd)
    return _check(_m.Manifold.revolve(cs, int(segments), float(degrees)), "revolve")


def hull(points: Sequence[Sequence[float]]) -> Handle:
    """The convex hull of 3D points."""
    return _check(_m.Manifold.hull_points(_np.asarray(points, dtype=_np.float64).reshape(-1, 3)), "hull")


def triangulate(polygons: Sequence[Sequence[Sequence[float]]]) -> list[tuple[int, int, int]]:
    """Triangulate 2D polygons (outer rings counter-clockwise, holes clockwise).

    Returns triangles indexing the polygons' points concatenated in order, wound counter-clockwise.
    """
    polys = [_np.asarray(p, dtype=_np.float64).reshape(-1, 2) for p in polygons]
    tris = _m.triangulate(polys)
    return [tuple(int(i) for i in tri) for tri in _np.asarray(tris)]
