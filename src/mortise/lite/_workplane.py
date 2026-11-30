"""`Workplane`: CadQuery's fluent API, for the calls the Lite kernel supports (LK-001).

Semantics follow CadQuery 2.x's `cadquery/cq.py` closely (stack, parent chain, shared context,
`eachpoint`, combining with the solid found up the chain), so a design written for CadQuery builds
the same here. Calls CadQuery has and Lite doesn't raise `LiteUnsupported` (LK-003).
"""
from __future__ import annotations

import math
from copy import copy
from typing import Any, Callable, Iterable, Optional, Sequence

from ._geom import Location, Matrix, Plane, Vector, vec
from ._shapes import (Edge, Shape, Wire, compound, make_box, make_cylinder, make_prism, make_sphere,
                      nest_rings, new_face)
from ._unsupported import LiteUnsupported, refuse_args

# Workplane methods CadQuery has that Lite doesn't (yet). Asking for one raises LiteUnsupported, so
# a design gets "needs Full" instead of an AttributeError; a misspelt name still gets AttributeError.
_CADQUERY_ONLY = {
    "ancestors", "apply", "bezier", "cboreHole", "chamfer", "compounds", "consolidateWires",
    "cskHole", "cutBlind", "cutEach", "cutThruAll", "each", "edges", "ellipse", "ellipseArc",
    "export", "exportSvg", "faces", "fillet", "filter", "hLine", "hLineTo", "hole", "interpPlate",
    "invoke", "largestDimension", "line", "lineTo", "loft", "map", "mirrorX", "mirrorY", "move",
    "moveTo", "offset2D", "parametricCurve", "parametricSurface", "placeSketch", "polarArray",
    "polarLine", "polarLineTo", "pushPoints", "radiusArc", "rarray", "revolve", "sagittaArc",
    "section", "shell", "shells", "siblings", "sketch", "slot2D", "solids", "sort", "spline",
    "splineApprox", "split", "sweep", "tangentArcPoint", "text", "threePointArc", "toOCC",
    "toPending", "toSvg", "twistExtrude", "vLine", "vLineTo", "vertices", "wedge", "wires",
}


class _Context:
    """Shared by every Workplane in one chain, as CadQuery's CQContext."""

    def __init__(self):
        self.pendingWires: list[Wire] = []
        self.pendingEdges: list[Edge] = []
        self.firstPoint: Optional[Vector] = None
        self.tolerance = 0.0001
        self.tags: dict[str, "Workplane"] = {}

    def popPendingWires(self) -> list[Wire]:
        if not self.pendingWires:
            raise ValueError("No pending wires present")
        out, self.pendingWires = self.pendingWires, []
        return out

    def popPendingEdges(self) -> list[Edge]:
        if not self.pendingEdges:
            raise ValueError("No pending edges present")
        out, self.pendingEdges = self.pendingEdges, []
        return out


def _shapes_of(objs: Iterable[Any]) -> list[Shape]:
    return [o for o in objs if isinstance(o, Shape)]


class Workplane:
    """cadquery.Workplane, built on the Lite kernel's meshes."""

    def __init__(self, inPlane="XY", origin=(0, 0, 0), obj=None):
        if isinstance(inPlane, Plane):
            plane = inPlane
        elif isinstance(inPlane, str):
            plane = Plane.named(inPlane, origin)
        elif isinstance(inPlane, (Vector, Location, Shape)):
            obj = inPlane
            plane = Plane.named("XY", origin)
        else:
            raise ValueError(f"Provided value {inPlane} is not a valid work plane")
        self.plane = plane
        self.objects: list[Any] = [obj] if obj is not None else []
        self.parent: Optional[Workplane] = None
        self.ctx = _Context()
        self._tag: Optional[str] = None

    # ---- unsupported calls -------------------------------------------------------------------

    def __getattr__(self, name: str):
        if name in _CADQUERY_ONLY:
            raise LiteUnsupported(name)
        raise AttributeError(f"'Workplane' object has no attribute '{name}'")

    # ---- the stack ---------------------------------------------------------------------------

    def newObject(self, objlist: Iterable[Any]) -> "Workplane":
        ns = self.__class__()
        ns.plane = copy(self.plane)
        ns.parent = self
        ns.objects = list(objlist)
        ns.ctx = self.ctx
        return ns

    def vals(self) -> list[Any]:
        return self.objects

    def val(self) -> Any:
        return self.objects[0] if self.objects else self.plane.origin

    def size(self) -> int:
        return len(self.objects)

    def add(self, obj) -> "Workplane":
        if isinstance(obj, list):
            self.objects.extend(obj)
        elif isinstance(obj, Workplane):
            self.objects.extend(obj.objects)
            self._mergeTags(obj)
        else:
            self.objects.append(obj)
        return self

    def first(self) -> "Workplane":
        return self.newObject(self.objects[0:1])

    def last(self) -> "Workplane":
        return self.newObject(self.objects[-1:])

    def item(self, i: int) -> "Workplane":
        return self.newObject([self.objects[i]])

    def end(self, n: int = 1) -> "Workplane":
        rv = self
        for _ in range(n):
            if rv.parent is None:
                raise ValueError("Cannot End the chain-- no parents!")
            rv = rv.parent
        return rv

    def all(self) -> list["Workplane"]:
        return [self.newObject([o]) for o in self.objects]

    def tag(self, name: str) -> "Workplane":
        self._tag = name
        self.ctx.tags[name] = self
        return self

    def _mergeTags(self, obj: "Workplane") -> "Workplane":
        if self.ctx is not obj.ctx:
            self.ctx.tags = {**obj.ctx.tags, **self.ctx.tags}
        return self

    def _getTagged(self, name: str) -> "Workplane":
        rv = self.ctx.tags.get(name)
        if rv is None:
            raise ValueError(f"No Workplane object named {name} in chain")
        return rv

    def copyWorkplane(self, obj: "Workplane") -> "Workplane":
        out = copy(obj)
        out.parent = self
        out.ctx = self.ctx
        return out

    def workplaneFromTagged(self, name: str) -> "Workplane":
        return self.copyWorkplane(self._getTagged(name))

    def _findType(self, searchStack: bool = True, searchParents: bool = True) -> Optional[Shape]:
        if searchStack:
            found = _shapes_of(self.objects)
            if found:
                return found[0] if len(found) == 1 else compound(found)
        if searchParents and self.parent is not None:
            return self.parent._findType(True, True)
        return None

    def findSolid(self, searchStack: bool = True, searchParents: bool = True) -> Shape:
        found = self._findType(searchStack, searchParents)
        if found is None:
            where = "on the stack or " if searchStack else ""
            raise ValueError(f"Cannot find a solid {where}in the parent chain")
        return found

    # ---- workplanes --------------------------------------------------------------------------

    def workplane(self, offset: float = 0.0, invert: bool = False, centerOption: str = "ProjectedOrigin",
                  origin=None) -> "Workplane":
        if centerOption not in {"CenterOfMass", "ProjectedOrigin", "CenterOfBoundBox"}:
            raise ValueError("Undefined centerOption value provided.")
        if len(self.objects) > 1:
            raise ValueError("If multiple objects selected, they all must be planar faces.")
        obj = self.val()
        if not isinstance(obj, (Shape, Vector, Wire, Edge)):
            raise ValueError("Needs a face or a vertex or point on a work plane")
        if centerOption == "CenterOfBoundBox" and isinstance(obj, Shape):
            center = obj.CenterOfBoundBox()
        else:
            center = obj.Center()
        normal, xdir = self.plane.zDir, self.plane.xDir
        if centerOption == "ProjectedOrigin":
            orig = self.plane.origin if origin is None else vec(origin)
            center = orig.projectToPlane(Plane(center, xdir, normal))
        if invert:
            normal = normal * -1.0
        plane = Plane(center + normal.normalized() * offset, xdir, normal)
        s = self.__class__(plane)
        s.parent = self
        s.ctx = self.ctx
        return s

    def transformed(self, rotate=(0, 0, 0), offset=(0, 0, 0)) -> "Workplane":
        p = self.plane.rotated(tuple(vec(rotate)))
        p.origin = self.plane.toWorldCoords(tuple(vec(offset)))
        ns = self.newObject([p.origin])
        ns.plane = p
        return ns

    def center(self, x: float, y: float) -> "Workplane":
        new_origin = self.plane.toWorldCoords((x, y))
        n = self.newObject([new_origin])
        n.plane.setOrigin2d(x, y)
        return n

    # ---- placing things at each point on the stack ------------------------------------------

    def _local_points(self) -> list[Vector]:
        """The stack's points in plane coordinates (the plane origin when the stack is empty)."""
        if not self.objects:
            return [Vector()]
        pts = []
        for o in self.objects:
            if isinstance(o, (Vector, Shape, Wire, Edge)):
                pts.append(self.plane.toLocalCoords(o.Center()))
            elif isinstance(o, Location):
                pts.append(self.plane.toLocalCoords(o.m.apply((0, 0, 0))))
            else:
                raise ValueError(f"{o!r} is not supported as a point")
        return pts

    def _at_points(self, make: Callable[[Matrix], Any]) -> list[Any]:
        """Call make(world matrix) once per stack point; the matrix maps local to world."""
        base = self.plane.matrix
        return [make(base * Matrix.translation(p)) for p in self._local_points()]

    def _combineWithBase(self, objs: Sequence[Shape], mode=True, clean: bool = True) -> "Workplane":
        if mode:
            obj = objs[0] if len(objs) == 1 else compound(objs)
            base = self._findType(True, True)
            if mode in ("cut", "s"):
                r = base.cut(obj) if base is not None else obj
            elif mode in (True, "a"):
                r = base.fuse(obj) if base is not None else obj
            else:
                raise ValueError(f"Unknown combine mode {mode!r}")
            return self.newObject([r])
        return self.newObject(list(objs))

    # ---- solids ------------------------------------------------------------------------------

    def box(self, length: float, width: float, height: float, centered=True, combine=True,
            clean: bool = True) -> "Workplane":
        if isinstance(centered, bool):
            centered = (centered, centered, centered)
        corner = Vector(-length / 2 if centered[0] else 0, -width / 2 if centered[1] else 0,
                        -height / 2 if centered[2] else 0)
        solids = self._at_points(lambda m: make_box(length, width, height, corner, m))
        return self._combineWithBase(solids, combine, clean)

    def cylinder(self, height: float, radius: float, direct=(0, 0, 1), angle: float = 360,
                 centered=True, combine=True, clean: bool = True) -> "Workplane":
        refuse_args("cylinder", {"angle": angle}, {"angle": 360})
        if isinstance(centered, bool):
            centered = (centered, centered, centered)
        base = Vector(0 if centered[0] else radius, 0 if centered[1] else radius,
                      -height / 2 if centered[2] else 0)
        frame = Plane(Vector(), None, vec(direct)).matrix
        solids = self._at_points(lambda m: make_cylinder(radius, height, base, m * frame))
        return self._combineWithBase(solids, combine, clean)

    def sphere(self, radius: float, direct=(0, 0, 1), angle1: float = -90, angle2: float = 90,
               angle3: float = 360, centered=True, combine=True, clean: bool = True) -> "Workplane":
        refuse_args("sphere", {"angle1": angle1, "angle2": angle2, "angle3": angle3},
                    {"angle1": -90, "angle2": 90, "angle3": 360})
        if isinstance(centered, bool):
            centered = (centered, centered, centered)
        c = Vector(0 if centered[0] else radius, 0 if centered[1] else radius, 0 if centered[2] else radius)
        frame = Plane(Vector(), None, vec(direct)).matrix
        solids = self._at_points(lambda m: make_sphere(radius, c, m * frame))
        return self._combineWithBase(solids, combine, clean)

    # ---- 2D: wires and edges ------------------------------------------------------------------

    def _add_wires(self, local_wire: Wire) -> "Workplane":
        base = self.plane.matrix
        wires = [local_wire.moved(Location(base * Matrix.translation(p))) for p in self._local_points()]
        if not local_wire.forConstruction:
            self.ctx.pendingWires.extend(wires)
        return self.newObject(wires)

    def rect(self, xLen: float, yLen: float, centered=True, forConstruction: bool = False) -> "Workplane":
        if isinstance(centered, bool):
            centered = (centered, centered)
        ox = 0 if centered[0] else xLen / 2
        oy = 0 if centered[1] else yLen / 2
        pts = [Vector(-xLen / 2 + ox, -yLen / 2 + oy), Vector(xLen / 2 + ox, -yLen / 2 + oy),
               Vector(xLen / 2 + ox, yLen / 2 + oy), Vector(-xLen / 2 + ox, yLen / 2 + oy)]
        return self._add_wires(Wire.polygon(pts, forConstruction))

    def circle(self, radius: float, forConstruction: bool = False) -> "Workplane":
        return self._add_wires(Wire.circle(radius, forConstruction))

    def polygon(self, nSides: int, diameter: float, forConstruction: bool = False,
                circumscribed: bool = False) -> "Workplane":
        angle = 2.0 * math.pi / nSides
        radius = diameter / 2.0
        if circumscribed:
            radius /= math.cos(angle / 2.0)
        pts = []
        for i in range(nSides):
            o = angle * i + (angle / 2.0 if circumscribed else 0.0)
            pts.append(Vector(radius * math.cos(o), radius * math.sin(o)))
        return self._add_wires(Wire.polygon(pts, forConstruction))

    def _addPendingEdge(self, edge: Edge) -> None:
        self.ctx.pendingEdges.append(edge)
        if self.ctx.firstPoint is None:
            self.ctx.firstPoint = self.plane.toLocalCoords(edge.startPoint())

    def _findFromPoint(self, useLocalCoords: bool = False) -> Vector:
        obj = self.objects[-1] if self.objects else self.plane.origin
        if isinstance(obj, Edge):
            p = obj.endPoint()
        elif isinstance(obj, Vector):
            p = obj
        else:
            raise ValueError(f"Cannot convert object type {type(obj)} to vector.")
        return self.plane.toLocalCoords(p) if useLocalCoords else p

    def polyline(self, listOfXYTuple: Sequence, forConstruction: bool = False,
                 includeCurrent: bool = False) -> "Workplane":
        pts = list(listOfXYTuple)
        if includeCurrent:
            start = self._findFromPoint(False)
        else:
            start = self.plane.toWorldCoords(tuple(vec(pts[0])))
            pts = pts[1:]
        edges = []
        for t in pts:
            end = self.plane.toWorldCoords(tuple(vec(t)))
            edges.append(Edge(start, end))
            start = end
            if not forConstruction:
                self._addPendingEdge(edges[-1])
        return self.newObject(edges)

    def close(self) -> "Workplane":
        end = self._findFromPoint(True)
        if self.ctx.firstPoint is None:
            raise ValueError("No start point specified - cannot close")
        start = self.ctx.firstPoint
        if (end - start).Length > 1e-6:
            self.polyline([end.toTuple(), start.toTuple()])     # adds the closing edge to the context
        self.ctx.firstPoint = None
        return self.wire()

    def wire(self, forConstruction: bool = False) -> "Workplane":
        if not self.ctx.pendingEdges:
            return self
        w = Wire.assemble(self.ctx.popPendingEdges())
        w.forConstruction = forConstruction
        if not forConstruction:
            self.ctx.pendingWires.append(w)
        others = [e for e in self.objects if not isinstance(e, Edge)]
        return self.newObject(others + [w])

    # ---- 3D from 2D --------------------------------------------------------------------------

    def _rings(self, wires: Sequence[Wire]):
        """Pending wires as rings in plane coordinates, with a new face ID for each edge."""
        rings = []
        for w in wires:
            ids = [new_face("plane" if k == "line" else "cylinder") for k in w.edge_kinds]
            pts = []
            for p in w.points:
                q = self.plane.toLocalCoords(p)
                if abs(q.z) > 1e-6:
                    raise LiteUnsupported("extrude", "a wire that isn't on the current workplane")
                pts.append((q.x, q.y))
            rings.append((pts, [ids[e] for e in w.side_edges]))
        return rings

    def extrude(self, until, combine=True, clean: bool = True, both: bool = False, taper=None) -> "Workplane":
        if not isinstance(until, (int, float)) or isinstance(until, bool):
            raise LiteUnsupported("extrude(until=)", "only a distance is supported in Lite")
        if taper not in (None, 0, 0.0):
            raise LiteUnsupported("extrude(taper=)", "tapered extrusion")
        if combine in ("cut", "s"):
            raise LiteUnsupported("extrude(combine='cut')", "use cut() in Lite")
        faces = nest_rings(self._rings(self.ctx.popPendingWires()))
        z0, z1 = (-until, until) if both else (0.0, until)
        m = self.plane.matrix
        solids = [make_prism(f, z0, z1, m) for f in faces]
        return self._combineWithBase(solids, combine, clean)

    # ---- moving things -----------------------------------------------------------------------

    def translate(self, vec_) -> "Workplane":
        v = vec(vec_)
        return self.newObject([o.translate(v) if isinstance(o, Shape) else o for o in self.objects])

    def rotate(self, axisStartPoint, axisEndPoint, angleDegrees: float) -> "Workplane":
        return self.newObject([o.rotate(vec(axisStartPoint), vec(axisEndPoint), angleDegrees)
                               if isinstance(o, Shape) else o for o in self.objects])

    def rotateAboutCenter(self, axisEndPoint, angleDegrees: float) -> "Workplane":
        end = vec(axisEndPoint)
        out = []
        for o in self.objects:
            if isinstance(o, Shape):
                c = o.Center()
                o = o.rotate(c, c + end, angleDegrees)
            out.append(o)
        return self.newObject(out)

    def mirror(self, mirrorPlane="XY", basePointVector=None, union: bool = False) -> "Workplane":
        if isinstance(mirrorPlane, Workplane) or not isinstance(mirrorPlane, (str, tuple, list, Vector)):
            raise LiteUnsupported("mirror(mirrorPlane=<face>)", "mirroring about a selected face")
        bp = Vector() if basePointVector is None else vec(basePointVector)
        newS = self.newObject([o.mirror(mirrorPlane, bp) for o in self.vals() if isinstance(o, Shape)])
        return self.union(newS) if union else newS

    # ---- booleans ----------------------------------------------------------------------------

    @staticmethod
    def _operands(other, what: str) -> list[Shape]:
        if isinstance(other, Workplane):
            shapes = _shapes_of(other.vals())
            if not shapes:
                raise ValueError(f"Workplane object must have at least one solid on the stack to {what}!")
            return shapes
        if isinstance(other, Shape):
            return [other]
        raise ValueError(f"Cannot {what} type '{type(other)}'")

    def union(self, toUnion=None, clean: bool = True, glue: bool = False, tol=None) -> "Workplane":
        shapes = [] if toUnion is None else self._operands(toUnion, "union")
        if isinstance(toUnion, Workplane):
            self._mergeTags(toUnion)
        ref = self._findType(True, True)
        if ref is not None:
            r = ref.fuse(*shapes)
        elif len(shapes) > 1:
            r = shapes[0].fuse(*shapes[1:])
        elif shapes:
            r = shapes[0]
        else:
            raise ValueError("Nothing to union")
        return self.newObject([r])

    def cut(self, toCut, clean: bool = True, tol=None) -> "Workplane":
        ref = self.findSolid()
        shapes = self._operands(toCut, "cut")
        if isinstance(toCut, Workplane):
            self._mergeTags(toCut)
        return self.newObject([ref.cut(*shapes)])

    def intersect(self, toIntersect, clean: bool = True, tol=None) -> "Workplane":
        ref = self.findSolid()
        shapes = self._operands(toIntersect, "intersect")
        if isinstance(toIntersect, Workplane):
            self._mergeTags(toIntersect)
        return self.newObject([ref.intersect(*shapes)])

    def combine(self, clean: bool = True, glue: bool = False, tol=None) -> "Workplane":
        items = _shapes_of(self.objects)
        s = items[0].fuse(*items[1:]) if len(items) > 1 else items[0]
        return self.newObject([s])

    def clean(self) -> "Workplane":
        return self.newObject(list(self.objects))

    __add__ = union
    __sub__ = cut
    __and__ = intersect

    def __repr__(self) -> str:
        return f"<lite Workplane {len(self.objects)} object(s), {self.plane!r}>"
