"""Printability checks for FDM parts, on exact B-rep geometry.

`print_passes(parts, printer="prusa_mk4", max_bridge=10)` checks each part printed as modelled
(z up, its lowest point on the bed):

| check | fails when |
|---|---|
| `closed_solid` | the part isn't one valid closed solid (several pieces = something floats) |
| `fits_bed` | it doesn't fit the printer's build volume (either way round in plan) |
| `min_wall` | two nearly opposite faces (within 30°) are closer than 2 × nozzle |
| `knife_edge` | a face is narrower than nozzle / 2: a sliver where a slope or cut stops just short of a face |
| `min_feature` | a hole or pin is under 2 × nozzle across |
| `overhang` | a downward face flatter than 45° reaches more than 5 mm across its narrowest direction; a flat downward face held on one side sticks out more than 2 × nozzle; held on no side at all (floating) |
| `bridge` | a flat downward face held on two opposite sides spans more than `max_bridge` |
| `first_layer` | under 5% of the part's plan footprint is on the bed |

The top of a round hole and an arch are held: the curve beside them slopes down and away.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Iterable, Sequence

from OCP.BRep import BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepGProp import BRepGProp
from OCP.BRepLProp import BRepLProp_SLProps
from OCP.BRepTools import BRepTools
from OCP.GeomAbs import GeomAbs_Cylinder, GeomAbs_Plane
from OCP.GProp import GProp_GProps
from OCP.IntCurvesFace import IntCurvesFace_ShapeIntersector
from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_REVERSED
from OCP.TopExp import TopExp, TopExp_Explorer
from OCP.TopTools import TopTools_IndexedDataMapOfShapeListOfShape
from OCP.TopoDS import TopoDS
from OCP.gp import gp_Dir, gp_Lin, gp_Pnt

from . import geom
from .checks import Check, _items, _pt

PRINTERS = {
    "prusa_mk4": (250.0, 210.0, 220.0),
    "prusa_mini": (180.0, 180.0, 180.0),
    "bambu_x1c": (256.0, 256.0, 256.0),
    "bambu_a1_mini": (180.0, 180.0, 180.0),
    "ender3": (220.0, 220.0, 250.0),
}

SLOPE_LIMIT = math.cos(math.radians(45))  # downward normals with -n_z ≥ this are flatter than 45°
FLAT = 0.9995                              # -n_z ≥ this: a horizontal face
SLOPE_REACH = 5.0


@dataclass
class Finding:
    check: str
    message: str
    at: tuple[float, float, float] = (0.0, 0.0, 0.0)


@dataclass
class PartReport:
    name: str
    findings: list[Finding] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.findings


# ---------------------------------------------------------------- sampling

def _face_samples(f, step: float, cap: int = 400, inset: float = 0.02):
    """(point, outward normal) samples on a face, on a UV grid about `step` mm apart."""
    s = BRepAdaptor_Surface(f)
    u0, u1, v0, v1 = BRepTools.UVBounds_s(f)
    p = GProp_GProps()
    BRepGProp.SurfaceProperties_s(f, p)
    area = p.Mass()
    n = max(3, min(int(math.sqrt(max(area, 1e-9)) / step) + 2, int(math.sqrt(cap))))
    props = BRepLProp_SLProps(s, 1, 1e-6)
    from OCP.BRepClass import BRepClass_FaceClassifier
    from OCP.gp import gp_Pnt2d
    from OCP.TopAbs import TopAbs_IN
    rev = f.Orientation() == TopAbs_REVERSED
    out = []
    for i in range(n):
        for j in range(n):
            u = u0 + (u1 - u0) * (inset + (1 - 2 * inset) * (i + 0.5) / n)
            v = v0 + (v1 - v0) * (inset + (1 - 2 * inset) * (j + 0.5) / n)
            if BRepClass_FaceClassifier(f, gp_Pnt2d(u, v), 1e-7).State() != TopAbs_IN:
                continue
            props.SetParameters(u, v)
            if not props.IsNormalDefined():
                continue
            pt = props.Value()
            nd = props.Normal()
            nv = (-nd.X(), -nd.Y(), -nd.Z()) if rev else (nd.X(), nd.Y(), nd.Z())
            out.append(((pt.X(), pt.Y(), pt.Z()), nv))
    return out, area


def _face_area_perimeter(f) -> tuple[float, float]:
    p = GProp_GProps()
    BRepGProp.SurfaceProperties_s(f, p)
    q = GProp_GProps()
    BRepGProp.LinearProperties_s(f, q)
    return p.Mass(), q.Mass()


# ---------------------------------------------------------------- the checks

def _min_wall(shape, limit: float) -> Finding | None:
    inter = IntCurvesFace_ShapeIntersector()
    inter.Load(shape, 1e-7)
    worst = None
    for f in geom.faces(shape):
        samples, _ = _face_samples(f, step=2.0, cap=144)
        for p, n in samples:
            line = gp_Lin(gp_Pnt(*p), gp_Dir(-n[0], -n[1], -n[2]))
            inter.Perform(line, 1e-6, limit)
            best = None
            for k in range(1, inter.NbPnt() + 1):
                w = inter.WParameter(k)
                if w <= 1e-6:
                    continue
                hf = inter.Face(k)
                hs = BRepAdaptor_Surface(hf)
                props = BRepLProp_SLProps(hs, inter.UParameter(k), inter.VParameter(k), 1, 1e-6)
                if not props.IsNormalDefined():
                    continue
                hn = props.Normal()
                hv = (hn.X(), hn.Y(), hn.Z())
                if hf.Orientation() == TopAbs_REVERSED:
                    hv = (-hv[0], -hv[1], -hv[2])
                if sum(a * b for a, b in zip(n, hv)) > -math.cos(math.radians(30)):
                    continue   # a face at an angle (a corner), not the other side of a wall
                if best is None or w < best:
                    best = w
            if best is not None and best < limit - 1e-6 and (worst is None or best < worst[0]):
                worst = (best, p)
    if worst:
        return Finding("min_wall", f"wall only {worst[0]:.2f} mm thick at {_pt(worst[1])} (limit {limit:g} mm)", worst[1])
    return None


def _knife_edges(shape, limit: float) -> Finding | None:
    worst = None
    for f in geom.faces(shape):
        a, per = _face_area_perimeter(f)
        if per <= 0 or a <= 1e-9:
            continue
        width = 2 * a / per
        if width < limit and (worst is None or width < worst[0]):
            from OCP.BRepGProp import BRepGProp as G
            p = GProp_GProps()
            G.SurfaceProperties_s(f, p)
            c = p.CentreOfMass()
            worst = (width, (c.X(), c.Y(), c.Z()))
    if worst:
        return Finding("knife_edge", f"a face only {worst[0]:.3f} mm wide at {_pt(worst[1])}: a knife edge, "
                                     f"where a slope or cut stops just short of another face (limit {limit:g} mm)", worst[1])
    return None


def _min_feature(shape, limit: float) -> Finding | None:
    for f in geom.faces(shape):
        s = BRepAdaptor_Surface(f)
        if s.GetType() != GeomAbs_Cylinder:
            continue
        r = s.Cylinder().Radius()
        u0, u1, _, _ = BRepTools.UVBounds_s(f)
        if 2 * r < limit and (u1 - u0) >= math.radians(270):
            p = GProp_GProps()
            BRepGProp.SurfaceProperties_s(f, p)
            c = p.CentreOfMass()
            return Finding("min_feature", f"a hole or pin only {2 * r:.2f} mm across at {_pt((c.X(), c.Y(), c.Z()))} "
                                          f"(limit {limit:g} mm)", (c.X(), c.Y(), c.Z()))
    return None


def _plan_width(points: Sequence[Sequence[float]]) -> float:
    """Width of points in plan across their narrowest direction (axis-aligned or principal)."""
    if len(points) < 2:
        return 0.0
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    w = min(max(xs) - min(xs), max(ys) - min(ys))
    if len(points) >= 3:
        mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
        sxx = sum((x - mx) ** 2 for x in xs)
        syy = sum((y - my) ** 2 for y in ys)
        sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
        a = 0.5 * math.atan2(2 * sxy, sxx - syy) + math.pi / 2
        c, s = math.cos(a), math.sin(a)
        proj = [x * c + y * s for x, y in zip(xs, ys)]
        w = min(w, max(proj) - min(proj))
    return w


def _edge_points(edge, step: float) -> list[tuple[float, float, float]]:
    """Points along an edge about `step` mm apart (both ends included)."""
    from OCP.BRepAdaptor import BRepAdaptor_Curve
    from OCP.GCPnts import GCPnts_AbscissaPoint
    c = BRepAdaptor_Curve(TopoDS.Edge_s(edge))
    a, b = c.FirstParameter(), c.LastParameter()
    length = GCPnts_AbscissaPoint.Length_s(c)
    n = max(2, int(length / step) + 1)
    out = []
    for i in range(n):
        pt = c.Value(a + (b - a) * i / (n - 1))
        out.append((pt.X(), pt.Y(), pt.Z()))
    return out


def _edge_supported(edge, face, adjacency, z: float) -> bool:
    """Is there material below the edge? The neighbouring face goes down from it, right here.

    Steps 0.05 mm into the neighbouring face from points along the edge and looks at the height
    there. (A big face, a wall or a panel's back, usually reaches the bed somewhere; what matters
    is whether it goes down at this edge or up.)
    """
    from OCP.BRepAdaptor import BRepAdaptor_Curve
    from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
    if BRep_Tool.Degenerated_s(TopoDS.Edge_s(edge)):
        return False
    c = BRepAdaptor_Curve(TopoDS.Edge_s(edge))
    a, b = c.FirstParameter(), c.LastParameter()
    for other in adjacency.FindFromKey(edge):
        if other.IsSame(face):
            continue
        of = TopoDS.Face_s(other)
        surf = BRep_Tool.Surface_s(of)
        down = 0
        tried = 0
        for k in (0.25, 0.5, 0.75):
            pt = gp_Pnt()
            tan = None
            from OCP.gp import gp_Vec
            tan = gp_Vec()
            c.D1(a + (b - a) * k, pt, tan)
            if tan.Magnitude() < 1e-12:
                continue
            proj = GeomAPI_ProjectPointOnSurf(pt, surf)
            if proj.NbPoints() == 0:
                continue
            u, v = proj.LowerDistanceParameters()
            props = BRepLProp_SLProps(BRepAdaptor_Surface(of), u, v, 1, 1e-6)
            if not props.IsNormalDefined():
                continue
            n = props.Normal()
            side = gp_Vec(n.X(), n.Y(), n.Z()).Crossed(tan)
            if side.Magnitude() < 1e-12:
                continue
            side.Normalize()
            for sgn in (1, -1):
                q = gp_Pnt(pt.X() + sgn * 0.05 * side.X(), pt.Y() + sgn * 0.05 * side.Y(), pt.Z() + sgn * 0.05 * side.Z())
                pq = GeomAPI_ProjectPointOnSurf(q, surf)
                if pq.NbPoints() == 0:
                    continue
                uq, vq = pq.LowerDistanceParameters()
                from OCP.BRepClass import BRepClass_FaceClassifier
                from OCP.gp import gp_Pnt2d
                from OCP.TopAbs import TopAbs_IN
                if BRepClass_FaceClassifier(of, gp_Pnt2d(uq, vq), 1e-7).State() != TopAbs_IN:
                    continue
                tried += 1
                if pq.NearestPoint().Z() < pt.Z() - 1e-4:
                    down += 1
                break
        if tried and down * 2 >= tried:
            return True
    return False


def _overhangs(shape, nozzle: float, max_bridge: float, z0: float) -> list[Finding]:
    out: list[Finding] = []
    cant_limit = 2 * nozzle
    adj = TopTools_IndexedDataMapOfShapeListOfShape()
    TopExp.MapShapesAndAncestors_s(shape, TopAbs_EDGE, TopAbs_FACE, adj)
    for f in geom.faces(shape):
        samples, area = _face_samples(f, step=1.0, cap=400)
        down = [(p, n) for p, n in samples if -n[2] >= SLOPE_LIMIT and p[2] > z0 + 0.01]
        if not down:
            continue
        s = BRepAdaptor_Surface(f)
        flat = s.GetType() == GeomAbs_Plane and all(-n[2] >= FLAT for _, n in down)
        if not flat:
            # A slope (or the downward part of a curve) flatter than 45°: how far does it reach?
            reach = _plan_width([p for p, _ in down])
            if reach > SLOPE_REACH:
                at = down[len(down) // 2][0]
                out.append(Finding("overhang", f"surface flatter than 45° reaching {reach:.1f} mm at {_pt(at)} "
                                               f"(limit {SLOPE_REACH:g} mm)", at))
            continue
        # A flat downward face: which of its edges have material below them?
        z = sum(p[2] for p, _ in down) / len(down)
        supported = []
        e = TopExp_Explorer(f, TopAbs_EDGE)
        while e.More():
            ed = e.Current()
            e.Next()
            if _edge_supported(ed, f, adj, z):
                supported.append(ed)
        if not supported:
            at = down[len(down) // 2][0]
            out.append(Finding("overhang", f"a flat area held on no side (floating) at {_pt(at)}", at))
            continue
        # Points along the supported edges; from each sample, the nearest one, and the nearest one
        # on the opposite side (a bridge, even round a single circular edge) if there is one.
        sup = [q for ed in supported for q in _edge_points(ed, 0.25)]
        cant, span = 0.0, 0.0
        cant_at = span_at = down[0][0]
        for p, _ in down:
            ds = []
            for q in sup:
                u = (q[0] - p[0], q[1] - p[1])
                ds.append((math.hypot(u[0], u[1]), u))
            ds.sort(key=lambda t: t[0])
            d1, u1 = ds[0]
            opp = next((d for d, u in ds[1:] if d1 > 1e-9 and d > 1e-9
                        and (u[0] * u1[0] + u[1] * u1[1]) / (d1 * d) < -0.5), None)
            if opp is not None:
                if d1 + opp > span:
                    span, span_at = d1 + opp, p
            elif d1 > cant:
                cant, cant_at = d1, p
        if cant > cant_limit:
            out.append(Finding("overhang", f"horizontal overhang reaching {cant:.1f} mm from its support at "
                                           f"{_pt(cant_at)} (limit {cant_limit:g} mm)", cant_at))
        if span > max_bridge:
            out.append(Finding("bridge", f"bridge spanning {span:.1f} mm at {_pt(span_at)} (limit {max_bridge:g} mm)", span_at))
    return out


def _first_layer(shape, z0: float) -> Finding | None:
    contact = 0.0
    for f in geom.faces(shape):
        s = BRepAdaptor_Surface(f)
        if s.GetType() != GeomAbs_Plane:
            continue
        b = geom._bnd(f)
        _, _, zmin, _, _, zmax = b.Get()
        if zmax > z0 + 0.01:
            continue
        a, _ = _face_area_perimeter(f)
        contact += a
    bb = geom.bbox(shape)
    footprint = bb.size[0] * bb.size[1]
    if footprint > 0 and contact / footprint < 0.05:
        return Finding("first_layer", f"only {100 * contact / footprint:.1f}% of the footprint is on the bed (need 5%)")
    return None


def check_part(part, printer=(250.0, 210.0, 220.0), nozzle: float = 0.4, max_bridge: float = 10.0,
               skip: Iterable[str] = ()) -> PartReport:
    it = _items(part)[0]
    s = it.shape
    rep = PartReport(it.name)
    skip = set(skip)

    def add(f: Finding | None):
        if f and f.check not in skip:
            rep.findings.append(f)

    sol = geom.solids(s)
    if len(sol) != 1:
        add(Finding("closed_solid", f"{len(sol)} separate solids: a part must be one piece (something floats)"))
    elif not BRepCheck_Analyzer(s).IsValid():
        add(Finding("closed_solid", "not a valid closed solid"))
    bb = geom.bbox(s)
    vol = sorted(printer[:2])
    plan = sorted(bb.size[:2])
    if plan[0] > vol[0] + 1e-6 or plan[1] > vol[1] + 1e-6 or bb.size[2] > printer[2] + 1e-6:
        add(Finding("fits_bed", f"{bb.size[0]:.1f} × {bb.size[1]:.1f} × {bb.size[2]:.1f} mm doesn't fit the "
                                f"{printer[0]:g} × {printer[1]:g} × {printer[2]:g} mm build volume"))
    add(_knife_edges(s, nozzle / 2))
    add(_min_wall(s, 2 * nozzle))
    add(_min_feature(s, 2 * nozzle))
    for f in _overhangs(s, nozzle, max_bridge, bb.min[2]):
        add(f)
    add(_first_layer(s, bb.min[2]))
    return rep


def print_passes(parts, printer="prusa_mk4", max_bridge: float = 10.0, nozzle: float = 0.4,
                 skip: Iterable[str] = ()) -> Check:
    """Every part prints without supports, printed as modelled (z up). See the module docs.

    `printer` is a name (`"prusa_mk4"`, …) or a build volume `(x, y, z)` in mm. `skip` names
    checks agreed not to apply, visibly, e.g. `skip=["first_layer"]`.
    """
    vol = PRINTERS[printer] if isinstance(printer, str) else tuple(printer)
    bad = []
    for p in _items(parts):
        rep = check_part(p, vol, nozzle, max_bridge, skip)
        for f in rep.findings:
            bad.append(f"`{rep.name}` fails {f.check}: {f.message}")
    if bad:
        more = f" and {len(bad) - 1} more" if len(bad) > 1 else ""
        return Check(False, bad[0] + more)
    return Check(True, "every part prints")
