"""Solids, wires and edges for the Lite kernel.

Every solid is a closed manifold mesh (LK-010) built here as explicit triangles, each tagged with
the ID of the face it belongs to. Face IDs are unique per created face, and their kind (plane,
cylinder, sphere) is kept in a registry, so selectors can work like CadQuery's (LK-013; task T02).
Curves are divided so the chord error is at most `lite_tolerance` (LK-012).
"""
from __future__ import annotations

import itertools
import math
from typing import Iterable, Sequence

from . import _backend as B
from ._geom import BoundBox, Location, Matrix, Plane, Vector, vec

# ---- settings -------------------------------------------------------------------------------

_settings = {"tolerance": 0.02, "min_segments": 48}


def get_tolerance() -> float:
    return _settings["tolerance"]


def set_tolerance(value: float) -> None:
    if value <= 0:
        raise ValueError("lite_tolerance must be positive")
    _settings["tolerance"] = float(value)


def segments(radius: float, minimum: int | None = None) -> int:
    """Segments for a full circle of `radius`: chord error <= tolerance, at least `minimum` (48),
    a multiple of 4 so the axis-aligned extremes are vertices (exact bounding boxes)."""
    tol = _settings["tolerance"]
    minimum = _settings["min_segments"] if minimum is None else minimum
    r = abs(radius)
    if r <= tol / 2:
        n = 4
    else:
        n = math.ceil(math.pi / math.acos(max(-1.0, 1.0 - tol / r)))
    n = max(n, minimum)
    return int(math.ceil(n / 4.0) * 4)


# ---- faces ----------------------------------------------------------------------------------

FACE_KIND: dict[int, str] = {}
_face_ids = itertools.count(1)


def new_face(kind: str) -> int:
    fid = next(_face_ids)
    FACE_KIND[fid] = kind
    return fid


# ---- solids ---------------------------------------------------------------------------------

class Shape:
    """A solid, or several (a compound), as cadquery.Shape/Solid/Compound for what Lite supports."""

    def __init__(self, handle):
        self._h = handle

    # identity
    @property
    def wrapped(self):
        return self._h

    def isNull(self) -> bool:
        return B.is_empty(self._h)

    def isValid(self) -> bool:
        return not B.is_empty(self._h)

    def ShapeType(self) -> str:
        return "Solid" if len(B.components(self._h)) == 1 else "Compound"

    def Solids(self) -> list["Shape"]:
        return [Shape(h) for h in B.components(self._h)]

    def __iter__(self):
        return iter(self.Solids())

    # measurements
    def BoundingBox(self, tolerance=None, optimal: bool = False) -> BoundBox:
        if B.is_empty(self._h):
            return BoundBox(0, 0, 0, 0, 0, 0)
        return BoundBox(*B.bbox(self._h))

    def Volume(self, tolerance=None) -> float:
        return B.volume(self._h)

    def Center(self) -> Vector:
        return Vector(*B.centroid(self._h))

    def CenterOfBoundBox(self, tolerance=None) -> Vector:
        return self.BoundingBox().center

    # transforms (return new shapes, as CadQuery's do)
    def transformed_by(self, m: Matrix) -> "Shape":
        return Shape(B.transform(self._h, m.m))

    def translate(self, v) -> "Shape":
        return self.transformed_by(Matrix.translation(vec(v)))

    def rotate(self, startVector, endVector, angleDegrees: float) -> "Shape":
        s, e = vec(startVector), vec(endVector)
        return self.transformed_by(Matrix.rotation(e - s, math.radians(angleDegrees), s))

    def mirror(self, mirrorPlane="XY", basePointVector=(0, 0, 0)) -> "Shape":
        return self.transformed_by(Matrix.mirror(mirror_normal(mirrorPlane), vec(basePointVector)))

    def moved(self, loc: Location) -> "Shape":
        return self.transformed_by(loc.m)

    def move(self, loc: Location) -> "Shape":
        self._h = B.transform(self._h, loc.m.m)
        return self

    def transformShape(self, m: Matrix) -> "Shape":
        return self.transformed_by(m)

    # booleans
    def fuse(self, *others: "Shape", glue: bool = False, tol=None) -> "Shape":
        return Shape(B.union([self._h, *(o._h for o in others)]))

    def cut(self, *others: "Shape", tol=None) -> "Shape":
        return Shape(B.difference(self._h, [o._h for o in others]))

    def intersect(self, *others: "Shape", tol=None) -> "Shape":
        return Shape(B.intersection(self._h, [o._h for o in others]))

    def clean(self) -> "Shape":
        return self

    def __add__(self, other: "Shape") -> "Shape":
        return self.fuse(other)

    def __sub__(self, other: "Shape") -> "Shape":
        return self.cut(other)

    def __and__(self, other: "Shape") -> "Shape":
        return self.intersect(other)

    def __repr__(self) -> str:
        return f"<lite {self.ShapeType()} {self.BoundingBox()!r}>"


def mirror_normal(mirrorPlane) -> Vector:
    """CadQuery's mirror-plane names: XY/YX -> Z, XZ/ZX -> Y, YZ/ZY -> X; or a normal vector."""
    if isinstance(mirrorPlane, str):
        names = {"XY": (0, 0, 1), "YX": (0, 0, 1), "XZ": (0, 1, 0), "ZX": (0, 1, 0), "YZ": (1, 0, 0), "ZY": (1, 0, 0)}
        if mirrorPlane not in names:
            raise ValueError(f"Mirror plane must be one of {list(names)} or a vector, not {mirrorPlane!r}")
        return Vector(names[mirrorPlane])
    return vec(mirrorPlane)


def compound(shapes: Iterable[Shape]) -> Shape:
    """Several shapes as one (a union: overlapping solids merge, as a fuse with a compound would)."""
    return Shape(B.union([s._h for s in shapes]))


# ---- building meshes ------------------------------------------------------------------------

def _solid(verts_local, tris, fids, m: Matrix) -> Shape:
    verts = [m.apply(p).toTuple() for p in verts_local]
    if m.determinant() < 0:
        tris = [(a, c, b) for a, b, c in tris]
    return Shape(B.make(verts, tris, fids))


def make_box(length: float, width: float, height: float, corner, m: Matrix) -> Shape:
    """A box with a corner at `corner` (local) spanning +length, +width, +height, placed by `m`."""
    if length <= 0 or width <= 0 or height <= 0:
        raise ValueError("Box dimensions must be positive")
    c = vec(corner)
    xs, ys, zs = (c.x, c.x + length), (c.y, c.y + width), (c.z, c.z + height)
    v = [Vector(xs[i], ys[j], zs[k]) for k in (0, 1) for j in (0, 1) for i in (0, 1)]
    # index = i + 2j + 4k
    quads = [  # outward-wound quads and their faces
        ((0, 2, 3, 1), "-z"), ((4, 5, 7, 6), "+z"),
        ((0, 1, 5, 4), "-y"), ((2, 6, 7, 3), "+y"),
        ((0, 4, 6, 2), "-x"), ((1, 3, 7, 5), "+x"),
    ]
    tris, fids = [], []
    for (a, b, cc, d), _ in quads:
        fid = new_face("plane")
        tris += [(a, b, cc), (a, cc, d)]
        fids += [fid, fid]
    return _solid(v, tris, fids, m)


def _signed_area(pts: Sequence[tuple[float, float]]) -> float:
    return 0.5 * sum(pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1]
                     for i in range(len(pts)))


def _point_in_polygon(p: tuple[float, float], poly: Sequence[tuple[float, float]]) -> bool:
    x, y = p
    inside = False
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        if (y1 > y) != (y2 > y):
            xi = x1 + (y - y1) * (x2 - x1) / (y2 - y1)
            if xi > x:
                inside = not inside
    return inside


Ring = tuple[list[tuple[float, float]], list[int]]   # points, face ID of the side from point i to i+1


def nest_rings(rings: list[Ring]) -> list[list[Ring]]:
    """Group closed rings into faces: [outer, hole, hole, ...], by containment (even depth = outer)."""
    pts = [r[0] for r in rings]
    depth = [sum(1 for j in range(len(rings)) if j != i and _point_in_polygon(pts[i][0], pts[j]))
             for i in range(len(rings))]
    faces = []
    for i, r in enumerate(rings):
        if depth[i] % 2:
            continue
        holes = [rings[j] for j in range(len(rings))
                 if depth[j] == depth[i] + 1 and _point_in_polygon(pts[j][0], pts[i])]
        faces.append([r, *holes])
    return faces


def _orient(ring: Ring, ccw: bool) -> Ring:
    pts, ids = ring
    if (_signed_area(pts) > 0) == ccw:
        return pts, ids
    # reverse the points; side i (p_i -> p_i+1) becomes side (p_i+1 -> p_i)
    n = len(pts)
    rpts = [pts[(n - k) % n] for k in range(n)]               # p0, p_{n-1}, ..., p1
    rids = [ids[(n - k - 1) % n] for k in range(n)]           # side p0->p_{n-1} was side n-1
    return rpts, rids


def make_prism(face: list[Ring], z0: float, z1: float, m: Matrix) -> Shape:
    """Extrude one planar face (outer ring + holes, local XY) from z0 to z1 along local Z, placed by `m`."""
    if abs(z1 - z0) < 1e-12:
        raise ValueError("Extrusion distance must be non-zero")
    if z1 < z0:
        z0, z1 = z1, z0
    rings = [_orient(face[0], True)] + [_orient(h, False) for h in face[1:]]
    flat = [p for r in rings for p in r[0]]
    n = len(flat)
    verts = [Vector(x, y, z0) for x, y in flat] + [Vector(x, y, z1) for x, y in flat]
    cap = B.triangulate([r[0] for r in rings])
    bottom, top = new_face("plane"), new_face("plane")
    tris, fids = [], []
    for a, b, c in cap:
        tris.append((n + a, n + b, n + c))
        fids.append(top)
        tris.append((a, c, b))
        fids.append(bottom)
    start = 0
    for pts, ids in rings:
        k = len(pts)
        for i in range(k):
            bi, bj = start + i, start + (i + 1) % k
            tris += [(bi, bj, n + bj), (bi, n + bj, n + bi)]
            fids += [ids[i], ids[i]]
        start += k
    return _solid(verts, tris, fids, m)


def circle_points(radius: float, center=(0.0, 0.0)) -> list[tuple[float, float]]:
    n = segments(radius)
    cx, cy = center
    return [(cx + radius * math.cos(2 * math.pi * i / n), cy + radius * math.sin(2 * math.pi * i / n)) for i in range(n)]


def make_cylinder(radius: float, height: float, base, m: Matrix) -> Shape:
    """A cylinder along local +Z from `base` (local), placed by `m`."""
    b = vec(base)
    side = new_face("cylinder")
    pts = circle_points(radius, (b.x, b.y))
    return make_prism([(pts, [side] * len(pts))], b.z, b.z + height, m)


def make_sphere(radius: float, center, m: Matrix) -> Shape:
    """A sphere (latitude-longitude mesh), placed by `m`."""
    c = vec(center)
    n_lon = segments(radius, minimum=64)
    n_lat = n_lon // 2
    fid = new_face("sphere")
    verts = [Vector(c.x, c.y, c.z - radius)]
    for i in range(1, n_lat):
        phi = -math.pi / 2 + math.pi * i / n_lat
        rr, z = radius * math.cos(phi), radius * math.sin(phi)
        for j in range(n_lon):
            th = 2 * math.pi * j / n_lon
            verts.append(Vector(c.x + rr * math.cos(th), c.y + rr * math.sin(th), c.z + z))
    verts.append(Vector(c.x, c.y, c.z + radius))
    top = len(verts) - 1

    def ring(i, j):  # ring i in 1..n_lat-1
        return 1 + (i - 1) * n_lon + (j % n_lon)

    tris = []
    for j in range(n_lon):
        tris.append((0, ring(1, j + 1), ring(1, j)))
        tris.append((top, ring(n_lat - 1, j), ring(n_lat - 1, j + 1)))
    for i in range(1, n_lat - 1):
        for j in range(n_lon):
            a, b2 = ring(i, j), ring(i, j + 1)
            c2, d = ring(i + 1, j + 1), ring(i + 1, j)
            tris += [(a, b2, c2), (a, c2, d)]
    return _solid(verts, tris, [fid] * len(tris), m)


# ---- edges and wires (2D sketching on a workplane) -------------------------------------------

class Edge:
    """A straight edge between two world points."""

    def __init__(self, start, end):
        self.start, self.end = vec(start), vec(end)

    def startPoint(self) -> Vector:
        return self.start

    def endPoint(self) -> Vector:
        return self.end

    def Center(self) -> Vector:
        return (self.start + self.end) * 0.5

    def __repr__(self) -> str:
        return f"<lite Edge {self.start.toTuple()} -> {self.end.toTuple()}>"


class Wire:
    """A closed wire: world points, and for each side (point i to i+1) the edge it belongs to.

    `edge_kinds[k]` is "line" or "arc" for edge k; extruding a wire makes one face per edge (a plane
    for a line, a cylinder for an arc).
    """

    def __init__(self, points: Sequence[Vector], side_edges: Sequence[int], edge_kinds: Sequence[str],
                 forConstruction: bool = False):
        self.points = [vec(p) for p in points]
        self.side_edges = list(side_edges)
        self.edge_kinds = list(edge_kinds)
        self.forConstruction = forConstruction

    @staticmethod
    def polygon(points: Sequence[Vector], forConstruction: bool = False) -> "Wire":
        pts = [vec(p) for p in points]
        if len(pts) > 1 and (pts[0] - pts[-1]).Length < 1e-9:
            pts = pts[:-1]
        return Wire(pts, list(range(len(pts))), ["line"] * len(pts), forConstruction)

    @staticmethod
    def circle(radius: float, forConstruction: bool = False) -> "Wire":
        pts = [Vector(x, y, 0) for x, y in circle_points(radius)]
        return Wire(pts, [0] * len(pts), ["arc"], forConstruction)

    @staticmethod
    def assemble(edges: Sequence[Edge]) -> "Wire":
        if not edges:
            raise ValueError("No edges to make a wire from")
        pts = [edges[0].start]
        for e in edges:
            if (e.start - pts[-1]).Length > 1e-6:
                raise ValueError("Edges do not form a connected wire")
            pts.append(e.end)
        if (pts[-1] - pts[0]).Length > 1e-6:
            raise ValueError("Wire is not closed")
        pts = pts[:-1]
        return Wire(pts, list(range(len(pts))), ["line"] * len(pts))

    def moved(self, loc: Location) -> "Wire":
        return Wire([loc.m.apply(p) for p in self.points], self.side_edges, self.edge_kinds, self.forConstruction)

    def Center(self) -> Vector:
        n = len(self.points)
        return Vector(sum(p.x for p in self.points) / n, sum(p.y for p in self.points) / n,
                      sum(p.z for p in self.points) / n)

    def __repr__(self) -> str:
        return f"<lite Wire {len(self.points)} points>"
