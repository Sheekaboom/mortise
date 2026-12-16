"""OpenCascade helpers: shapes, volumes, boxes, moves and exact swept-overlap tests.

Everything is in millimetres. A "shape" here is anything CadQuery can hold one or more solids in:
a `cq.Workplane`, a `cq.Shape`, an `OCP` `TopoDS_Shape`, or a `Part` (a named shape).
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterable, Sequence

import cadquery as cq
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common, BRepAlgoAPI_Cut
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.BRepGProp import BRepGProp
from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism
from OCP.Bnd import Bnd_Box
from OCP.GeomAbs import GeomAbs_Cylinder, GeomAbs_Plane, GeomAbs_SurfaceOfExtrusion
from OCP.GProp import GProp_GProps
from OCP.TopAbs import TopAbs_FACE, TopAbs_SOLID
from OCP.TopExp import TopExp_Explorer
from OCP.TopoDS import TopoDS, TopoDS_Compound, TopoDS_Shape
from OCP.BRep import BRep_Builder
from OCP.gp import gp_Trsf, gp_Vec

#: Overlaps smaller than this (mm³) are touching, not overlapping.
VOLUME_TOL = 1e-3
#: Distances within this (mm) are contact.
CONTACT_TOL = 1e-3


@dataclass(frozen=True)
class Part:
    """A named shape: a member of the design under test (``m.left``) or a fixture."""

    name: str
    shape: TopoDS_Shape

    def __repr__(self) -> str:
        return f"Part({self.name!r})"


def occ(x) -> TopoDS_Shape:
    """The OCP shape behind a Workplane, CadQuery shape, Part, TopoDS shape, or a list of them."""
    if isinstance(x, Part):
        return x.shape
    if isinstance(x, TopoDS_Shape):
        return x
    if isinstance(x, cq.Shape):
        return x.wrapped
    if isinstance(x, cq.Workplane):
        vals = [v.wrapped for v in x.vals() if isinstance(v, cq.Shape)]
        if not vals:
            raise ValueError("a Workplane with no solid in it")
        return vals[0] if len(vals) == 1 else compound(vals)
    if isinstance(x, cq.Assembly):
        return x.toCompound().wrapped
    if isinstance(x, (list, tuple)):
        return compound([occ(v) for v in x])
    if hasattr(x, "__occ__"):          # mortise.stock members
        return x.__occ__()
    raise TypeError(f"expected a CadQuery shape, Workplane or Part, got {type(x).__name__}")


def name_of(x, default: str = "shape") -> str:
    if isinstance(x, Part):
        return x.name
    if isinstance(x, (list, tuple)) and len(x) == 1:
        return name_of(x[0], default)
    return default


def compound(shapes: Iterable[TopoDS_Shape]) -> TopoDS_Compound:
    c = TopoDS_Compound()
    b = BRep_Builder()
    b.MakeCompound(c)
    for s in shapes:
        b.Add(c, s)
    return c


def solids(s: TopoDS_Shape) -> list[TopoDS_Shape]:
    out = []
    e = TopExp_Explorer(s, TopAbs_SOLID)
    while e.More():
        out.append(TopoDS.Solid_s(e.Current()))
        e.Next()
    return out


def faces(s: TopoDS_Shape) -> list:
    out = []
    e = TopExp_Explorer(s, TopAbs_FACE)
    while e.More():
        out.append(TopoDS.Face_s(e.Current()))
        e.Next()
    return out


def volume(s: TopoDS_Shape) -> float:
    p = GProp_GProps()
    BRepGProp.VolumeProperties_s(s, p)
    return abs(p.Mass())


@dataclass(frozen=True)
class Box3:
    """An axis-aligned bounding box (``.min``, ``.max``, ``.size``, ``.center``)."""

    min: tuple[float, float, float]
    max: tuple[float, float, float]

    @property
    def size(self) -> tuple[float, float, float]:
        return tuple(b - a for a, b in zip(self.min, self.max))  # type: ignore[return-value]

    @property
    def center(self) -> tuple[float, float, float]:
        return tuple((a + b) / 2 for a, b in zip(self.min, self.max))  # type: ignore[return-value]

    def overlaps(self, o: "Box3", tol: float = 0.0) -> bool:
        return all(self.min[i] <= o.max[i] + tol and o.min[i] <= self.max[i] + tol for i in range(3))


def bbox(x) -> Box3:
    """The tight bounding box of a shape."""
    b = Bnd_Box()
    BRepBndLib.AddOptimal_s(occ(x), b, False, False)
    x0, y0, z0, x1, y1, z1 = b.Get()
    return Box3((x0, y0, z0), (x1, y1, z1))


def _bnd(s: TopoDS_Shape) -> Bnd_Box:
    b = Bnd_Box()
    BRepBndLib.Add_s(s, b)
    return b


def moved(s: TopoDS_Shape, v: Sequence[float]) -> TopoDS_Shape:
    t = gp_Trsf()
    t.SetTranslation(gp_Vec(*v))
    return BRepBuilderAPI_Transform(s, t, True).Shape()


def common_volume(a: TopoDS_Shape, b: TopoDS_Shape) -> float:
    if _bnd(a).IsOut(_bnd(b)):
        return 0.0
    op = BRepAlgoAPI_Common(a, b)
    op.Build()
    return volume(op.Shape()) if op.IsDone() else 0.0


def cut_volume(a: TopoDS_Shape, b: TopoDS_Shape) -> float:
    """Volume of `a` outside `b`."""
    op = BRepAlgoAPI_Cut(a, b)
    op.Build()
    return volume(op.Shape())


def distance(a: TopoDS_Shape, b: TopoDS_Shape) -> tuple[float, tuple[float, float, float]]:
    """Shortest distance between two shapes (0 when they touch or overlap) and a point on `a`."""
    d = BRepExtrema_DistShapeShape(a, b)
    d.Perform()
    if not d.IsDone() or d.NbSolution() == 0:
        return math.inf, (0.0, 0.0, 0.0)
    p = d.PointOnShape1(1)
    return d.Value(), (p.X(), p.Y(), p.Z())


def overlap_point(a: TopoDS_Shape, b: TopoDS_Shape) -> tuple[float, float, float]:
    """A point inside the overlap of `a` and `b` (its centroid), for messages."""
    op = BRepAlgoAPI_Common(a, b)
    op.Build()
    p = GProp_GProps()
    BRepGProp.VolumeProperties_s(op.Shape(), p)
    c = p.CentreOfMass()
    return (c.X(), c.Y(), c.Z())


_PIECES: dict[int, list] = {}

#: Curved faces are swept as their triangles, at this chord tolerance (mm).
CURVE_TOL = 0.01


def _sweep_pieces(shape: TopoDS_Shape) -> list:
    """The faces a sweep is built from: planar faces as they are, curved faces as triangles.

    The prism of a curved face isn't a usable solid in OpenCascade (a closed hole wall comes out
    inside-out, with no volume), so curved faces are swept as their tessellation, to CURVE_TOL.
    """
    key = shape.HashCode(2 ** 31 - 1) if hasattr(shape, "HashCode") else id(shape)
    key = (key, id(shape))
    if key in _PIECES:
        return _PIECES[key]
    from OCP.BRep import BRep_Tool
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    from OCP.TopLoc import TopLoc_Location
    from OCP.gp import gp_Pnt
    pieces = []
    meshed = False
    for f in faces(shape):
        s = BRepAdaptor_Surface(f)
        if s.GetType() == GeomAbs_Plane:
            pieces.append(f)
            continue
        if not meshed:
            BRepMesh_IncrementalMesh(shape, CURVE_TOL, False, 0.2, True)
            meshed = True
        loc = TopLoc_Location()
        tri = BRep_Tool.Triangulation_s(f, loc)
        if tri is None:
            continue
        tr = loc.Transformation()
        pts = [tri.Node(i).Transformed(tr) for i in range(1, tri.NbNodes() + 1)]
        for i in range(1, tri.NbTriangles() + 1):
            a, b, c = tri.Triangle(i).Get()
            pa, pb, pc = pts[a - 1], pts[b - 1], pts[c - 1]
            if pa.Distance(pb) < 1e-7 or pb.Distance(pc) < 1e-7 or pa.Distance(pc) < 1e-7:
                continue
            poly = BRepBuilderAPI_MakePolygon(pa, pb, pc, True)
            if not poly.IsDone():
                continue
            mf = BRepBuilderAPI_MakeFace(poly.Wire(), True)
            if mf.IsDone():
                pieces.append(mf.Face())
    if len(_PIECES) > 64:
        _PIECES.clear()
    _PIECES[key] = pieces
    return pieces


def swept_overlap(item: TopoDS_Shape, d: Sequence[float], t: float, obstacle: TopoDS_Shape) -> float:
    """Volume (mm³, an upper estimate) of `obstacle` that `item` passes through moving `t` along `d`.

    The swept volume of a solid under translation is the solid at the start, at the end, and the
    prism every boundary face sweeps. Faces that contain the direction (a plane along it, a
    cylinder whose axis is along it) sweep no volume and are skipped, so a part sliding along a
    face it touches isn't blocked. Exact for planar faces, within CURVE_TOL on curved ones.
    Overlaps found in several pieces are added, so the result can double-count; it is only
    compared with VOLUME_TOL.
    """
    if t <= 0:
        return common_volume(item, obstacle)
    v = gp_Vec(d[0] * t, d[1] * t, d[2] * t)
    ob = _bnd(obstacle)
    end = moved(item, (v.X(), v.Y(), v.Z()))
    sweep_box = _bnd(item)
    sweep_box.Add(_bnd(end))
    if sweep_box.IsOut(ob):
        return 0.0
    total = common_volume(end, obstacle)
    if total > VOLUME_TOL:
        return total
    for f in _sweep_pieces(item):
        if parallel_to(f, d):
            continue
        pr = BRepPrimAPI_MakePrism(f, v).Shape()
        if _bnd(pr).IsOut(ob):
            continue
        total += common_volume(pr, obstacle)
        if total > VOLUME_TOL:
            break
    return total


def parallel_to(f, d: Sequence[float]) -> bool:
    """Does the face contain direction `d` everywhere (a plane along it, a cylinder or extrusion
    whose axis is along it)? Such a face sweeps no volume; its degenerate prism must be skipped."""
    s = BRepAdaptor_Surface(f)
    t = s.GetType()
    dot = lambda a: abs(a.X() * d[0] + a.Y() * d[1] + a.Z() * d[2])  # noqa: E731
    if t == GeomAbs_Plane:
        return dot(s.Plane().Axis().Direction()) < 1e-9
    if t == GeomAbs_Cylinder:
        return dot(s.Cylinder().Axis().Direction()) > 1 - 1e-9
    if t == GeomAbs_SurfaceOfExtrusion:
        return dot(s.Direction()) > 1 - 1e-9
    # Anything else: sample its normals.
    from OCP.BRepLProp import BRepLProp_SLProps
    from OCP.BRepTools import BRepTools
    u0, u1, v0, v1 = BRepTools.UVBounds_s(f)
    props = BRepLProp_SLProps(s, 1, 1e-6)
    for i in range(5):
        for j in range(5):
            props.SetParameters(u0 + (u1 - u0) * (i + 0.5) / 5, v0 + (v1 - v0) * (j + 0.5) / 5)
            if props.IsNormalDefined() and dot(props.Normal()) > 1e-6:
                return False
    return True


def face_count(s: TopoDS_Shape) -> int:
    return len(faces(s))


def free_travel(item: TopoDS_Shape, d: Sequence[float], obstacle: TopoDS_Shape, up_to: float,
                precision: float = 0.005) -> float:
    """How far `item` moves along unit direction `d` before it overlaps `obstacle` (≤ `up_to`).

    Sweeps whichever of the two has fewer faces (moving the obstacle the other way is the same
    test). Returns 0 if they already overlap, `up_to` if nothing is hit.
    """
    if common_volume(item, obstacle) > VOLUME_TOL:
        return 0.0
    if face_count(obstacle) < face_count(item):
        a, b, dd = obstacle, item, (-d[0], -d[1], -d[2])
    else:
        a, b, dd = item, obstacle, tuple(d)
    if swept_overlap(a, dd, up_to, b) <= VOLUME_TOL:
        return up_to
    lo, hi = 0.0, up_to
    while hi - lo > precision:
        mid = (lo + hi) / 2
        if swept_overlap(a, dd, mid, b) > VOLUME_TOL:
            hi = mid
        else:
            lo = mid
    return lo
