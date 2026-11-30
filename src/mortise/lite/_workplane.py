"""`Workplane`: CadQuery's fluent API, for the calls the Lite kernel supports (LK-001).

Semantics follow CadQuery 2.x's `cadquery/cq.py` closely (stack, parent chain, shared context,
`eachpoint`, combining with the solid found up the chain), so a design written for CadQuery builds
the same here. Calls CadQuery has and Lite doesn't raise `LiteUnsupported` (LK-003).
"""
from __future__ import annotations

import math
from copy import copy
from typing import Any, Callable, Iterable, Optional, Sequence

from ._geom import BoundBox, Location, Matrix, Plane, Vector, vec
from ._ops import note, operation
from ._selectors import parse as _parse_selector
from ._shapes import (Edge, Shape, Wire, compound, make_box, make_cone, make_cylinder, make_prism,
                      make_revolution, make_sphere, make_wedge, mirror_normal, nest_rings, new_face)
from ._topology import Face, MeshEdge, Vertex
from ._unsupported import LiteUnsupported, refuse_args

# Workplane methods CadQuery has that Lite doesn't (yet). Asking for one raises LiteUnsupported, so
# a design gets "needs Full" instead of an AttributeError; a misspelt name still gets AttributeError.
_CADQUERY_ONLY = {
    "ancestors", "apply", "bezier", "chamfer", "compounds", "consolidateWires", "cutEach", "each",
    "ellipse", "ellipseArc", "export", "exportSvg", "fillet", "filter", "interpPlate", "invoke",
    "loft", "map", "mirrorX", "mirrorY", "move", "offset2D", "parametricCurve", "parametricSurface",
    "placeSketch", "polarLine", "polarLineTo", "radiusArc", "sagittaArc", "section", "shell",
    "shells", "siblings", "sketch", "solids", "sort", "spline", "splineApprox", "split", "sweep",
    "tangentArcPoint", "text", "threePointArc", "toOCC", "toPending", "toSvg", "twistExtrude",
    "wires",
}

_POINTLIKE = (Vector, Shape, Wire, Edge, Face, MeshEdge, Vertex)


def _made(kind: str, solid: Shape, frame: Matrix, local: BoundBox, **fields) -> Shape:
    """Record a solid for the overlays (LK-030): its outline in its own placement `frame`."""
    note(kind, solid, frame, after=local, **fields)
    return solid


def _compute_xdir(normal: Vector) -> Vector:
    """CadQuery's x direction for a workplane on a face: Z x normal, or X when the face is flat."""
    xd = Vector(0, 0, 1).cross(normal)
    return Vector(1, 0, 0) if xd.Length < 0.0001 else xd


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
            faces = [o for o in self.objects if isinstance(o, Face)]
            if len(faces) < len(self.objects) or not all(f.geomType() == "PLANE" for f in faces):
                raise ValueError("If multiple objects selected, they all must be planar faces.")
            n0, c0 = faces[0].normalAt(), faces[0].Center()
            for f in faces[1:]:
                if f.normalAt().cross(n0).Length > 0.0001 or abs(n0.dot(c0 - f.Center())) > 0.0001:
                    raise ValueError("Selected faces must be co-planar.")
            if centerOption == "CenterOfBoundBox":
                bb = faces[0].BoundingBox()
                for f in faces[1:]:
                    bb = bb.add(f.BoundingBox())
                center = bb.center
            else:
                total = sum(f.Area() for f in faces)
                center = sum((f.Center() * f.Area() for f in faces), Vector()) * (1.0 / total)
            normal = n0
            xdir = _compute_xdir(normal)
        else:
            obj = self.val()
            if isinstance(obj, Face):
                if obj.geomType() != "PLANE":
                    raise LiteUnsupported("workplane() on a curved face")
                center = obj.CenterOfBoundBox() if centerOption == "CenterOfBoundBox" else obj.Center()
                normal = obj.normalAt(center)
                xdir = _compute_xdir(normal)
            elif isinstance(obj, _POINTLIKE):
                if centerOption == "CenterOfBoundBox" and hasattr(obj, "CenterOfBoundBox"):
                    center = obj.CenterOfBoundBox()
                else:
                    center = obj.Center()
                pv = self.parent.val() if self.parent is not None else None
                if isinstance(pv, Face):
                    if pv.geomType() != "PLANE":
                        raise LiteUnsupported("workplane() on a curved face")
                    normal = pv.normalAt(center)
                    xdir = _compute_xdir(normal)
                else:
                    normal, xdir = self.plane.zDir, self.plane.xDir
            else:
                raise ValueError("Needs a face or a vertex or point on a work plane")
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

    def _local_locs(self) -> list[Matrix]:
        """One local placement per stack item, as CadQuery's eachpoint: an object's centre (in the
        plane's orientation), or a Location as given (pushPoints, rarray, polarArray); the plane
        origin when the stack is empty."""
        if not self.objects:
            return [Matrix()]
        out = []
        for o in self.objects:
            if isinstance(o, Location):
                out.append(o.m)
            elif isinstance(o, _POINTLIKE):
                out.append(Matrix.translation(self.plane.toLocalCoords(o.Center())))
            else:
                raise ValueError(f"{o!r} is not supported as a point")
        return out

    def _world_locs(self) -> list[Matrix]:
        base = self.plane.matrix
        return [base * m for m in self._local_locs()]

    def _at_points(self, make: Callable[[Matrix], Any]) -> list[Any]:
        """Call make(world matrix) once per stack point; the matrix maps local to world."""
        return [make(m) for m in self._world_locs()]

    # ---- selecting faces, edges and vertices -------------------------------------------------

    def _collect(self, what: str, tag: Optional[str]) -> list:
        src = self._getTagged(tag) if tag else self
        out: dict = {}
        for o in src.objects:
            if isinstance(o, Shape):
                items = {"Faces": o.Faces, "Edges": o.Edges, "Vertices": o.Vertices}[what]()
            elif isinstance(o, Face):
                items = {"Faces": lambda: [o], "Edges": o.Edges, "Vertices": o.Vertices}[what]()
            elif isinstance(o, MeshEdge):
                items = {"Faces": lambda: [], "Edges": lambda: [o], "Vertices": o.Vertices}[what]()
            elif isinstance(o, Vertex):
                items = [o] if what == "Vertices" else []
            else:
                items = []
            for i in items:
                out[id(i)] = i
        return list(out.values())

    def _select(self, what: str, selector, tag) -> "Workplane":
        objs = self._collect(what, tag)
        if selector is not None:
            if not isinstance(selector, str):
                raise LiteUnsupported(f"{what.lower()}(<Selector object>)", "use a selector string in Lite")
            objs = _parse_selector(selector).filter(objs)
        return self.newObject(objs)

    def faces(self, selector=None, tag: Optional[str] = None) -> "Workplane":
        return self._select("Faces", selector, tag)

    def edges(self, selector=None, tag: Optional[str] = None) -> "Workplane":
        return self._select("Edges", selector, tag)

    def vertices(self, selector=None, tag: Optional[str] = None) -> "Workplane":
        return self._select("Vertices", selector, tag)

    # ---- points -------------------------------------------------------------------------------

    def pushPoints(self, pntList) -> "Workplane":
        return self.newObject([p if isinstance(p, Location) else self.plane.toWorldCoords(tuple(vec(p)))
                               for p in pntList])

    def rarray(self, xSpacing: float, ySpacing: float, xCount: int, yCount: int, center=True) -> "Workplane":
        if (xSpacing <= 0 and ySpacing <= 0) or xCount < 1 or yCount < 1:
            raise ValueError("Spacing and count must be > 0 in at least one direction")
        if isinstance(center, bool):
            center = (center, center)
        ox = -xSpacing * (xCount - 1) * 0.5 if center[0] else 0.0
        oy = -ySpacing * (yCount - 1) * 0.5 if center[1] else 0.0
        pts = [(xSpacing * x + ox, ySpacing * y + oy) for x in range(xCount) for y in range(yCount)]
        return self.pushPoints(pts)

    def polarArray(self, radius: float, startAngle: float, angle: float, count: int, fill: bool = True,
                   rotate: bool = True) -> "Workplane":
        if count < 1:
            raise ValueError(f"At least 1 element required, requested {count}")
        if fill:
            if abs(math.remainder(angle, 360)) < 1e-6:
                angle = angle / count
            else:
                angle = angle / (count - 1) if count > 1 else startAngle
        locs = []
        for i in range(count):
            phi_deg = startAngle + angle * i
            phi = math.radians(phi_deg)
            x, y = radius * math.cos(phi), radius * math.sin(phi)
            locs.append(Location(Vector(x, y), Vector(0, 0, 1), phi_deg) if rotate else Location(Vector(x, y)))
        return self.pushPoints(locs)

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

    @operation
    def box(self, length: float, width: float, height: float, centered=True, combine=True,
            clean: bool = True) -> "Workplane":
        if isinstance(centered, bool):
            centered = (centered, centered, centered)
        corner = Vector(-length / 2 if centered[0] else 0, -width / 2 if centered[1] else 0,
                        -height / 2 if centered[2] else 0)
        local = BoundBox(corner.x, corner.y, corner.z, corner.x + length, corner.y + width, corner.z + height)
        solids = self._at_points(lambda m: _made("box", make_box(length, width, height, corner, m), m, local,
                                                 size=[length, width, height]))
        return self._combineWithBase(solids, combine, clean)

    @operation
    def cylinder(self, height: float, radius: float, direct=(0, 0, 1), angle: float = 360,
                 centered=True, combine=True, clean: bool = True) -> "Workplane":
        refuse_args("cylinder", {"angle": angle}, {"angle": 360})
        if isinstance(centered, bool):
            centered = (centered, centered, centered)
        base = Vector(0 if centered[0] else radius, 0 if centered[1] else radius,
                      -height / 2 if centered[2] else 0)
        frame = Plane(Vector(), None, vec(direct)).matrix
        local = BoundBox(base.x - radius, base.y - radius, base.z, base.x + radius, base.y + radius, base.z + height)
        solids = self._at_points(lambda m: _made("cylinder", make_cylinder(radius, height, base, m * frame),
                                                 m * frame, local, radius=radius, height=height))
        return self._combineWithBase(solids, combine, clean)

    @operation
    def sphere(self, radius: float, direct=(0, 0, 1), angle1: float = -90, angle2: float = 90,
               angle3: float = 360, centered=True, combine=True, clean: bool = True) -> "Workplane":
        refuse_args("sphere", {"angle1": angle1, "angle2": angle2, "angle3": angle3},
                    {"angle1": -90, "angle2": 90, "angle3": 360})
        if isinstance(centered, bool):
            centered = (centered, centered, centered)
        c = Vector(0 if centered[0] else radius, 0 if centered[1] else radius, 0 if centered[2] else radius)
        frame = Plane(Vector(), None, vec(direct)).matrix
        local = BoundBox(c.x - radius, c.y - radius, c.z - radius, c.x + radius, c.y + radius, c.z + radius)
        solids = self._at_points(lambda m: _made("sphere", make_sphere(radius, c, m * frame), m * frame, local,
                                                 radius=radius))
        return self._combineWithBase(solids, combine, clean)

    @operation
    def wedge(self, dx: float, dy: float, dz: float, xmin: float, zmin: float, xmax: float, zmax: float,
              pnt=(0, 0, 0), dir=(0, 0, 1), centered=True, combine=True, clean: bool = True) -> "Workplane":
        # as CadQuery: `pnt` is not used; the centring offset is the wedge's corner
        if isinstance(centered, bool):
            centered = (centered, centered, centered)
        corner = Vector(-dx / 2 if centered[0] else 0, -dy / 2 if centered[1] else 0,
                        -dz / 2 if centered[2] else 0)
        # OpenCascade's wedge axes: origin at the corner, oriented by `dir` (the corner is not rotated)
        frame = Matrix.translation(corner) * Plane(Vector(), None, vec(dir)).matrix
        local = BoundBox(min(0, xmin), 0, min(0, zmin), max(dx, xmax), dy, max(dz, zmax))
        solids = self._at_points(lambda m: _made("wedge", make_wedge(dx, dy, dz, xmin, zmin, xmax, zmax, Vector(), m * frame),
                                                 m * frame, local, size=[dx, dy, dz]))
        return self._combineWithBase(solids, combine, clean)

    # ---- holes --------------------------------------------------------------------------------

    def largestDimension(self) -> float:
        return self.findSolid().BoundingBox().DiagonalLength

    def _cut_at_points(self, make: Callable[[Matrix], Shape], diameter: float, depth: float,
                       **fields) -> "Workplane":
        solid = self.findSolid()
        locs = self._world_locs()
        tools = [make(m) for m in locs]
        result = solid.cut(*tools)
        before, after = solid.BoundingBox(), result.BoundingBox()
        for m, t in zip(locs, tools):
            note("hole", result, origin=m.apply(Vector()), dir=m.apply_dir(Vector(0, 0, -1)), diameter=diameter,
                 length=depth, operands=[t.BoundingBox()], before=before, after=after, **fields)
        return self.newObject([result])

    _DOWN = Plane(Vector(), None, Vector(0, 0, -1)).matrix      # local -Z, OpenCascade's frame

    @operation
    def hole(self, diameter: float, depth: Optional[float] = None, clean: bool = True) -> "Workplane":
        depth = self.largestDimension() if depth is None else depth
        return self._cut_at_points(lambda m: make_cylinder(diameter / 2.0, depth, Vector(), m * self._DOWN),
                                   diameter, depth)

    @operation
    def cboreHole(self, diameter: float, cboreDiameter: float, cboreDepth: float,
                  depth: Optional[float] = None, clean: bool = True) -> "Workplane":
        depth = self.largestDimension() if depth is None else depth

        def tool(m):
            f = m * self._DOWN
            return make_cylinder(diameter / 2.0, depth, Vector(), f).fuse(
                make_cylinder(cboreDiameter / 2.0, cboreDepth, Vector(), f))
        return self._cut_at_points(tool, diameter, depth, cbore_diameter=cboreDiameter, cbore_depth=cboreDepth)

    @operation
    def cskHole(self, diameter: float, cskDiameter: float, cskAngle: float, depth: Optional[float] = None,
                clean: bool = True) -> "Workplane":
        depth = self.largestDimension() if depth is None else depth
        r = cskDiameter / 2.0
        h = r / math.tan(math.radians(cskAngle / 2.0))

        def tool(m):
            f = m * self._DOWN
            return make_cylinder(diameter / 2.0, depth, Vector(), f).fuse(make_cone(r, 0.0, h, Vector(), f))
        return self._cut_at_points(tool, diameter, depth, csk_diameter=cskDiameter, csk_angle_deg=cskAngle)

    # ---- 2D: wires and edges ------------------------------------------------------------------

    def _add_wires(self, local_wire: Wire) -> "Workplane":
        base = self.plane.matrix
        wires = [local_wire.moved(Location(base * m)) for m in self._local_locs()]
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

    def slot2D(self, length: float, diameter: float, angle: float = 0) -> "Workplane":
        return self._add_wires(Wire.slot(length, diameter, angle))

    def moveTo(self, x: float = 0, y: float = 0) -> "Workplane":
        return self.newObject([self.plane.toWorldCoords((x, y))])

    def lineTo(self, x: float, y: float, forConstruction: bool = False) -> "Workplane":
        start = self._findFromPoint(False)
        e = Edge(start, self.plane.toWorldCoords((x, y)))
        if not forConstruction:
            self._addPendingEdge(e)
        return self.newObject([e])

    def line(self, xDist: float, yDist: float, forConstruction: bool = False) -> "Workplane":
        p = self._findFromPoint(True)
        return self.lineTo(p.x + xDist, p.y + yDist, forConstruction)

    def hLine(self, distance: float, forConstruction: bool = False) -> "Workplane":
        return self.line(distance, 0, forConstruction)

    def vLine(self, distance: float, forConstruction: bool = False) -> "Workplane":
        return self.line(0, distance, forConstruction)

    def hLineTo(self, xCoord: float, forConstruction: bool = False) -> "Workplane":
        p = self._findFromPoint(True)
        return self.lineTo(xCoord, p.y, forConstruction)

    def vLineTo(self, yCoord: float, forConstruction: bool = False) -> "Workplane":
        p = self._findFromPoint(True)
        return self.lineTo(p.x, yCoord, forConstruction)

    def _addPendingEdge(self, edge: Edge) -> None:
        self.ctx.pendingEdges.append(edge)
        if self.ctx.firstPoint is None:
            self.ctx.firstPoint = self.plane.toLocalCoords(edge.startPoint())

    def _findFromPoint(self, useLocalCoords: bool = False) -> Vector:
        obj = self.objects[-1] if self.objects else self.plane.origin
        if isinstance(obj, (Edge, MeshEdge)):
            p = obj.endPoint()
        elif isinstance(obj, Vector):
            p = obj
        elif isinstance(obj, Vertex):
            p = obj.Center()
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

    @operation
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
        solids = []
        for f in faces:
            s = make_prism(f, z0, z1, m)
            outline = [m.apply(Vector(x, y, z0)) for x, y in f[0][0]]
            n = max(len(outline), 1)
            origin = Vector(sum(p.x for p in outline) / n, sum(p.y for p in outline) / n, sum(p.z for p in outline) / n)
            note("extrude", s, outline=outline, origin=origin, vector=m.apply_dir(Vector(0, 0, z1 - z0)),
                 length=abs(z1 - z0), after=s.BoundingBox())
            solids.append(s)
        return self._combineWithBase(solids, combine, clean)

    def _prisms(self, z0: float, z1: float) -> list[Shape]:
        faces = nest_rings(self._rings(self.ctx.popPendingWires()))
        m = self.plane.matrix
        return [make_prism(f, z0, z1, m) for f in faces]

    @operation
    def cutBlind(self, until, clean: bool = True, both: bool = False, taper=None) -> "Workplane":
        if not isinstance(until, (int, float)) or isinstance(until, bool):
            raise LiteUnsupported("cutBlind(until=)", "only a distance is supported in Lite")
        if taper not in (None, 0, 0.0):
            raise LiteUnsupported("cutBlind(taper=)", "tapered cuts")
        tools = self._prisms(-until, until) if both else self._prisms(0.0, until)
        return self.newObject([self._noted_cut(self.findSolid(), tools)])

    @staticmethod
    def _noted_cut(solid: Shape, tools: Sequence[Shape]) -> Shape:
        result = solid.cut(*tools)
        note("subtract", result, before=solid.BoundingBox(), operands=[t.BoundingBox() for t in tools],
             after=result.BoundingBox())
        return result

    @operation
    def cutThruAll(self, clean: bool = True, taper: float = 0) -> "Workplane":
        if taper:
            raise LiteUnsupported("cutThruAll(taper=)", "tapered cuts")
        solid = self.findSolid()
        bb = solid.BoundingBox()
        reach = bb.DiagonalLength + (bb.center - self.plane.origin).Length + 1.0
        tools = self._prisms(-reach, reach)
        return self.newObject([self._noted_cut(solid, tools)])

    @operation
    def revolve(self, angleDegrees: float = 360.0, axisStart=None, axisEnd=None, combine=True,
                clean: bool = True) -> "Workplane":
        angleDegrees %= 360.0
        angleDegrees = 360.0 if angleDegrees == 0 else angleDegrees
        # as CadQuery: the axis is given in plane coordinates; the default end depends on the start's
        # world y coordinate (a quirk of CadQuery's code, kept so results match)
        if axisStart is None:
            start = self.plane.toWorldCoords((0, 0))
        else:
            start = self.plane.toWorldCoords(tuple(vec(axisStart)))
        if axisEnd is None:
            end = self.plane.toWorldCoords((0, start.y)) if start.y != 0 else self.plane.toWorldCoords((0, 1))
        else:
            end = self.plane.toWorldCoords(tuple(vec(axisEnd)))
        axis = (end - start).normalized()
        wires = self.ctx.popPendingWires()
        # radial direction: in the workplane, perpendicular to the axis, towards the profile
        radial = self.plane.zDir.cross(axis).normalized()
        pts_all = [p for w in wires for p in w.points]
        side = [(p - start).dot(radial) for p in pts_all]
        if max(side) <= 1e-9:
            radial = radial * -1.0
            side = [-x for x in side]
        if min(side) < -1e-7:
            raise ValueError("The profile crosses the axis of revolution")
        frame = Matrix.frame(start, radial, axis.cross(radial), axis)   # local X radial, Z along the axis
        rings = []
        for w in wires:
            ids = []
            for k, kind in enumerate(w.edge_kinds):
                if kind == "arc":
                    c = w.arc_centers[k]
                    on_axis = c is not None and (c - start).cross(axis).Length < 1e-7
                    ids.append(new_face("sphere" if on_axis else "torus"))
                else:
                    ids.append(None)
            pts = [((p - start).dot(radial), (p - start).dot(axis)) for p in w.points]
            side_ids = []
            for i, e in enumerate(w.side_edges):
                if ids[e] is None:                      # a line: its revolution is a plane, cylinder or cone
                    (r0, h0), (r1, h1) = pts[i], pts[(i + 1) % len(pts)]
                    kind = "plane" if abs(h1 - h0) < 1e-9 else "cylinder" if abs(r1 - r0) < 1e-9 else "cone"
                    ids[e] = new_face(kind)
                side_ids.append(ids[e])
            rings.append((pts, side_ids))
        # manifold revolves (radius, height) polygons; nest them as faces with holes
        faces = nest_rings(rings)
        solids = [make_revolution(f, angleDegrees, frame) for f in faces]
        for s in solids:
            note("revolve", s, origin=start, dir=axis, angle_deg=angleDegrees, after=s.BoundingBox())
        return self._combineWithBase(solids, combine, clean)

    # ---- moving things -----------------------------------------------------------------------

    @operation
    def translate(self, vec_) -> "Workplane":
        v = vec(vec_)
        out = []
        for o in self.objects:
            if isinstance(o, Shape):
                n = o.translate(v)
                note("move", n, vector=v, before=o.BoundingBox(), after=n.BoundingBox())
                o = n
            out.append(o)
        return self.newObject(out)

    def _rotated(self, o: Shape, start: Vector, end: Vector, angleDegrees: float) -> Shape:
        n = o.rotate(start, end, angleDegrees)
        note("rotate", n, origin=start, dir=end - start, angle_deg=angleDegrees, before=o.BoundingBox(),
             after=n.BoundingBox())
        return n

    @operation
    def rotate(self, axisStartPoint, axisEndPoint, angleDegrees: float) -> "Workplane":
        s, e = vec(axisStartPoint), vec(axisEndPoint)
        return self.newObject([self._rotated(o, s, e, angleDegrees) if isinstance(o, Shape) else o
                               for o in self.objects])

    @operation
    def rotateAboutCenter(self, axisEndPoint, angleDegrees: float) -> "Workplane":
        end = vec(axisEndPoint)
        out = []
        for o in self.objects:
            if isinstance(o, Shape):
                c = o.Center()
                o = self._rotated(o, c, c + end, angleDegrees)
            out.append(o)
        return self.newObject(out)

    @operation
    def mirror(self, mirrorPlane="XY", basePointVector=None, union: bool = False) -> "Workplane":
        face = None
        if isinstance(mirrorPlane, Workplane):
            face = mirrorPlane.val()
            if not isinstance(face, Face):
                raise ValueError(f"Face required, got {face}")
        elif isinstance(mirrorPlane, Face):
            face = mirrorPlane
        if face is not None:
            if face.geomType() != "PLANE":
                raise LiteUnsupported("mirror(<curved face>)")
            mp = face.normalAt()
            bp = face.Center() if basePointVector is None else vec(basePointVector)
        else:
            mp = mirrorPlane if isinstance(mirrorPlane, str) else vec(mirrorPlane)
            bp = Vector() if basePointVector is None else vec(basePointVector)
        mirrored = []
        for o in self.vals():
            if isinstance(o, Shape):
                n = o.mirror(mp, bp)
                note("mirror", n, origin=bp, dir=mirror_normal(mp), before=o.BoundingBox(), after=n.BoundingBox())
                mirrored.append(n)
        newS = self.newObject(mirrored)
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

    @operation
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
        note("union", r, operands=[s.BoundingBox() for s in ([ref] if ref is not None else []) + shapes],
             before=ref.BoundingBox() if ref is not None else None, after=r.BoundingBox())
        return self.newObject([r])

    @operation
    def cut(self, toCut, clean: bool = True, tol=None) -> "Workplane":
        ref = self.findSolid()
        shapes = self._operands(toCut, "cut")
        if isinstance(toCut, Workplane):
            self._mergeTags(toCut)
        return self.newObject([self._noted_cut(ref, shapes)])

    @operation
    def intersect(self, toIntersect, clean: bool = True, tol=None) -> "Workplane":
        ref = self.findSolid()
        shapes = self._operands(toIntersect, "intersect")
        if isinstance(toIntersect, Workplane):
            self._mergeTags(toIntersect)
        r = ref.intersect(*shapes)
        note("intersect", r, operands=[s.BoundingBox() for s in [ref, *shapes]], before=ref.BoundingBox(),
             after=r.BoundingBox())
        return self.newObject([r])

    @operation
    def combine(self, clean: bool = True, glue: bool = False, tol=None) -> "Workplane":
        items = _shapes_of(self.objects)
        s = items[0].fuse(*items[1:]) if len(items) > 1 else items[0]
        if len(items) > 1:
            note("union", s, operands=[i.BoundingBox() for i in items], after=s.BoundingBox())
        return self.newObject([s])

    def clean(self) -> "Workplane":
        return self.newObject(list(self.objects))

    __add__ = union
    __sub__ = cut
    __and__ = intersect

    def __repr__(self) -> str:
        return f"<lite Workplane {len(self.objects)} object(s), {self.plane!r}>"
