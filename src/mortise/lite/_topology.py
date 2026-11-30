"""Faces, edges and vertices of a Lite solid, recovered from its mesh (LK-013, LK-014).

A face is the set of triangles that share one source face ID in one copy of a shape ("run"), split
into connected pieces. Neighbouring planar faces in the same plane are merged, as CadQuery's default
`clean=True` merges them. Edges are where two faces meet, split at vertices where three or more faces
meet. This reproduces CadQuery's faces and selections for planar faces; known differences (no seam
edges on cylinders, a closed circular edge has no vertex) are listed in spec/lite-differences.md.
"""
from __future__ import annotations

import math
from collections import defaultdict

from . import _backend as B
from ._geom import BoundBox, Vector
from ._shapes import FACE_KIND

_GEOM = {"plane": "PLANE", "cylinder": "CYLINDER", "cone": "CONE", "sphere": "SPHERE",
         "torus": "TORUS", "revolution": "REVOLUTION"}


class _UF:
    def __init__(self, n):
        self.p = list(range(n))

    def find(self, a):
        p = self.p
        while p[a] != a:
            p[a] = p[p[a]]
            a = p[a]
        return a

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.p[max(ra, rb)] = min(ra, rb)


def _bbox(points) -> BoundBox:
    xs = [p.x for p in points]
    ys = [p.y for p in points]
    zs = [p.z for p in points]
    return BoundBox(min(xs), min(ys), min(zs), max(xs), max(ys), max(zs))


class Vertex:
    """A corner of a solid, as cadquery.Vertex."""

    def __init__(self, p: Vector):
        self._p = p

    def ShapeType(self) -> str:
        return "Vertex"

    def geomType(self) -> str:
        return "Vertex"

    def Center(self) -> Vector:
        return Vector(self._p)

    def toTuple(self):
        return self._p.toTuple()

    @property
    def X(self):
        return self._p.x

    @property
    def Y(self):
        return self._p.y

    @property
    def Z(self):
        return self._p.z

    def Vertices(self):
        return [self]

    def BoundingBox(self) -> BoundBox:
        return _bbox([self._p])

    def __repr__(self) -> str:
        return f"<lite Vertex {self._p.toTuple()}>"


class MeshEdge:
    """An edge of a solid, as cadquery.Edge: a polyline where two faces meet."""

    def __init__(self, points: list[Vector], closed: bool, geom: str, ends: list[Vertex]):
        self.points = points
        self.closed = closed
        self._geom = geom
        self._ends = ends
        self.faces: list = []

    def ShapeType(self) -> str:
        return "Edge"

    def geomType(self) -> str:
        return self._geom

    def _segments(self):
        pts = self.points + ([self.points[0]] if self.closed else [])
        return list(zip(pts[:-1], pts[1:]))

    def Length(self) -> float:
        return sum((b - a).Length for a, b in self._segments())

    def Center(self) -> Vector:
        segs = self._segments()
        total = sum((b - a).Length for a, b in segs)
        if total == 0:
            return Vector(self.points[0])
        acc = Vector()
        for a, b in segs:
            acc = acc + ((a + b) * 0.5) * (b - a).Length
        return acc * (1.0 / total)

    def startPoint(self) -> Vector:
        return Vector(self.points[0])

    def endPoint(self) -> Vector:
        return Vector(self.points[0] if self.closed else self.points[-1])

    def tangentAt(self, locationParam: float = 0.5) -> Vector:
        if self._geom != "LINE":
            raise ValueError("tangentAt is only supported for straight edges in Lite")
        return (self.points[-1] - self.points[0]).normalized()

    def radius(self) -> float:
        if self._geom != "CIRCLE":
            raise ValueError("Can not get a radius from this object")
        c = self.Center() if self.closed else _circumcenter(self.points)
        return sum((p - c).Length for p in self.points) / len(self.points)

    def Vertices(self) -> list[Vertex]:
        return list(self._ends)

    def BoundingBox(self) -> BoundBox:
        return _bbox(self.points)

    def __repr__(self) -> str:
        return f"<lite Edge {self._geom} {len(self.points)} points>"


class Face:
    """A face of a solid, as cadquery.Face."""

    def __init__(self, verts: list[Vector], tris: list[tuple[int, int, int]], kind: str):
        self._v = verts
        self._tris = tris
        self._kind = kind
        area, acc, nrm = 0.0, Vector(), Vector()
        for a, b, c in tris:
            pa, pb, pc = verts[a], verts[b], verts[c]
            cr = (pb - pa).cross(pc - pa)
            ar = cr.Length / 2
            area += ar
            acc = acc + ((pa + pb + pc) * (1.0 / 3.0)) * ar
            nrm = nrm + cr
        self._area = area
        self._center = acc * (1.0 / area) if area > 0 else Vector(verts[tris[0][0]])
        # meaningful for planar faces; a closed curved face's normals sum to about zero
        self._normal = nrm.normalized() if nrm.Length > 1e-9 else Vector(0, 0, 1)
        self.edges: list[MeshEdge] = []

    def ShapeType(self) -> str:
        return "Face"

    def geomType(self) -> str:
        return _GEOM.get(self._kind, "OTHER")

    def Area(self) -> float:
        return self._area

    def Center(self) -> Vector:
        return Vector(self._center)

    def CenterOfBoundBox(self) -> Vector:
        return self.BoundingBox().center

    def normalAt(self, locationVector=None) -> Vector:
        if self._kind == "plane":
            return Vector(self._normal)
        p = self._center if locationVector is None else Vector(locationVector)
        best, bd = None, math.inf
        for a, b, c in self._tris:
            pa, pb, pc = self._v[a], self._v[b], self._v[c]
            d = (((pa + pb + pc) * (1.0 / 3.0)) - p).Length
            if d < bd:
                best, bd = (pa, pb, pc), d
        pa, pb, pc = best
        return (pb - pa).cross(pc - pa).normalized()

    def Edges(self) -> list[MeshEdge]:
        return list(self.edges)

    def Vertices(self) -> list[Vertex]:
        seen = {}
        for e in self.edges:
            for v in e.Vertices():
                seen[id(v)] = v
        return list(seen.values())

    def BoundingBox(self) -> BoundBox:
        idx = {i for t in self._tris for i in t}
        return _bbox([self._v[i] for i in idx])

    def __repr__(self) -> str:
        return f"<lite Face {self.geomType()} area {self._area:.4g}>"


def _circumcenter(points: list[Vector]) -> Vector:
    a, b, c = points[0], points[len(points) // 2], points[-1]
    ab, ac = b - a, c - a
    n = ab.cross(ac)
    d = 2 * n.dot(n)
    if d < 1e-18:
        return (a + c) * 0.5
    return a + (n.cross(ab) * ac.dot(ac) + ac.cross(n) * ab.dot(ab)) * (1.0 / d)


def _classify(points: list[Vector], closed: bool, scale: float) -> str:
    tol = B.REL_EPS * scale
    if not closed and len(points) >= 2:
        a, b = points[0], points[-1]
        d = b - a
        if d.Length > tol and all(((p - a).cross(d)).Length / d.Length <= tol for p in points):
            return "LINE"
    if len(points) >= 3:
        c = (sum((p for p in points), Vector()) * (1.0 / len(points))) if closed else _circumcenter(points)
        rs = [(p - c).Length for p in points]
        r = sum(rs) / len(rs)
        if r > tol and max(abs(x - r) for x in rs) <= max(10 * B.REL_EPS * scale, 1e-3 * r):
            return "CIRCLE"
    return "BSPLINE"


class Topology:
    def __init__(self, faces, edges, vertices, verts=(), tris=(), tri_face=()):
        self.faces = faces
        self.edges = edges
        self.vertices = vertices
        self.verts = verts          # mesh positions, (x, y, z)
        self.tris = tris            # mesh triangles, vertex indices
        self.tri_face = tri_face    # index into faces of each triangle


def build(shape) -> Topology:
    verts, tris, fids, runs = B.mesh(shape.wrapped)
    V = [Vector(*v) for v in verts]
    nt = len(tris)
    if nt == 0:
        return Topology([], [], [])
    bb = shape.BoundingBox()
    scale = max(1.0, bb.xlen, bb.ylen, bb.zlen)

    # groups: one per (run, face ID)
    gkey = [(runs[t], fids[t]) for t in range(nt)]
    gindex: dict = {}
    tri_group = []
    for k in gkey:
        tri_group.append(gindex.setdefault(k, len(gindex)))
    ng = len(gindex)
    gkind = [""] * ng
    for k, g in gindex.items():
        gkind[g] = FACE_KIND.get(k[1], "plane")

    # plane of each planar group
    gnormal = [Vector() for _ in range(ng)]
    gpoint = [None] * ng
    for t, (a, b, c) in enumerate(tris):
        g = tri_group[t]
        cr = (V[b] - V[a]).cross(V[c] - V[a])
        gnormal[g] = gnormal[g] + cr
        if gpoint[g] is None:
            gpoint[g] = V[a]
    for g in range(ng):
        if gnormal[g].Length > 1e-9:
            gnormal[g] = gnormal[g].normalized()

    # mesh edges -> triangles
    edge_tris: dict = defaultdict(list)
    for t, (a, b, c) in enumerate(tris):
        for u, w in ((a, b), (b, c), (c, a)):
            edge_tris[(u, w) if u < w else (w, u)].append(t)

    # merge neighbouring coplanar planar groups (CadQuery's clean)
    guf = _UF(ng)
    for ts in edge_tris.values():
        if len(ts) != 2:
            continue
        g1, g2 = tri_group[ts[0]], tri_group[ts[1]]
        if g1 == g2 or gkind[g1] != "plane" or gkind[g2] != "plane":
            continue
        n1, n2 = gnormal[g1], gnormal[g2]
        if n1.dot(n2) > 1 - B.NORMAL_EPS and abs(n1.dot(gpoint[g1]) - n1.dot(gpoint[g2])) < B.REL_EPS * scale:
            guf.union(g1, g2)

    # faces: connected pieces of each merged group
    tuf = _UF(nt)
    for ts in edge_tris.values():
        if len(ts) == 2 and guf.find(tri_group[ts[0]]) == guf.find(tri_group[ts[1]]):
            tuf.union(ts[0], ts[1])
    face_of_root: dict = {}
    tri_face = [0] * nt
    members: list[list[int]] = []
    face_kind: list[str] = []
    for t in range(nt):
        r = tuf.find(t)
        if r not in face_of_root:
            face_of_root[r] = len(members)
            members.append([])
            face_kind.append(gkind[guf.find(tri_group[t])])
        f = face_of_root[r]
        tri_face[t] = f
        members[f].append(t)

    # a face with no area is a rounding artefact (32-bit positions in the browser): fold it into a
    # neighbouring face
    def tri_area(t):
        a, b, c = tris[t]
        return (V[b] - V[a]).cross(V[c] - V[a]).Length / 2

    sliver = (10 * B.REL_EPS * scale) ** 2
    areas = [sum(tri_area(t) for t in ts) for ts in members]
    for f, ts in enumerate(members):
        if areas[f] >= sliver or not ts:
            continue
        target = None
        for t in ts:
            a, b, c = tris[t]
            for u, w in ((a, b), (b, c), (c, a)):
                for o in edge_tris[(u, w) if u < w else (w, u)]:
                    g = tri_face[o]
                    if g != f and areas[g] >= sliver:
                        target = g
                        break
                if target is not None:
                    break
            if target is not None:
                break
        if target is not None:
            for t in ts:
                tri_face[t] = target
            members[target] += ts
            members[f] = []
    keep = [f for f in range(len(members)) if members[f]]
    renumber = {f: i for i, f in enumerate(keep)}
    tri_face = [renumber[f] for f in tri_face]
    face_kind = [face_kind[f] for f in keep]
    faces = [Face(V, [tris[t] for t in members[f]], k) for f, k in zip(keep, face_kind)]

    # edges: mesh edges between two different faces, chained and split at corners
    vfaces: dict = defaultdict(set)
    for t, (a, b, c) in enumerate(tris):
        for v in (a, b, c):
            vfaces[v].add(tri_face[t])
    pair_segs: dict = defaultdict(list)
    for (u, w), ts in edge_tris.items():
        if len(ts) == 2 and tri_face[ts[0]] != tri_face[ts[1]]:
            pair = tuple(sorted((tri_face[ts[0]], tri_face[ts[1]])))
            pair_segs[pair].append((u, w))
    vertex_obj: dict = {}

    def vertex(i):
        if i not in vertex_obj:
            vertex_obj[i] = Vertex(V[i])
        return vertex_obj[i]

    edges: list[MeshEdge] = []
    for pair, segs in pair_segs.items():
        adj: dict = defaultdict(list)
        for u, w in segs:
            adj[u].append(w)
            adj[w].append(u)
        breaks = {v for v in adj if len(adj[v]) != 2 or len(vfaces[v]) >= 3}
        used = set()

        def walk(start, nxt):
            chain = [start, nxt]
            used.add((min(start, nxt), max(start, nxt)))
            prev, cur = start, nxt
            while cur not in breaks:
                options = [x for x in adj[cur] if x != prev and (min(cur, x), max(cur, x)) not in used]
                if not options:
                    break
                prev, cur = cur, options[0]
                used.add((min(prev, cur), max(prev, cur)))
                chain.append(cur)
            return chain

        chains = []
        for b in sorted(breaks):
            for n in adj[b]:
                if (min(b, n), max(b, n)) not in used:
                    chains.append((walk(b, n), False))
        for u, w in segs:                                   # closed loops with no corner
            if (min(u, w), max(u, w)) not in used:
                ch = walk(u, w)
                closed = ch[-1] == ch[0]
                chains.append((ch[:-1] if closed else ch, closed))
        for ch, closed in chains:
            pts = [V[i] for i in ch]
            ends = [] if closed else [vertex(ch[0]), vertex(ch[-1])]
            e = MeshEdge(pts, closed, _classify(pts, closed, scale), ends)
            e.faces = [faces[pair[0]], faces[pair[1]]]
            faces[pair[0]].edges.append(e)
            faces[pair[1]].edges.append(e)
            edges.append(e)

    vertices = []
    seen = set()
    for e in edges:
        for v in e.Vertices():
            if id(v) not in seen:
                seen.add(id(v))
                vertices.append(v)
    return Topology(faces, edges, vertices, verts, tris, tri_face)
