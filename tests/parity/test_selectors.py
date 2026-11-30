"""LK-040 for selectors: Lite picks the same faces, edges and vertices as CadQuery.

For each shape and selector string, both must select the same number of objects, and each object
CadQuery selects must have a Lite match of the same type with its centre within 2 x lite_tolerance
and, for planar faces, its normal within 0.01 degrees. Whole-shape face counts must match too.
Selections that depend on what Lite doesn't model (cylinder seam edges, the vertex on a closed
circle) are listed in spec/lite-differences.md, not tested here.
"""
from __future__ import annotations

import math

import pytest

cq = pytest.importorskip("cadquery")
pytest.importorskip("manifold3d")

from mortise import lite  # noqa: E402

TOL = 0.02


def box(m):
    return m.Workplane().box(10, 20, 30)


def holed(m):
    return m.Workplane().box(20, 20, 10).faces(">Z").workplane().hole(5)


def stepped(m):
    return m.Workplane().box(20, 10, 4, centered=False).union(
        m.Workplane().box(10, 10, 4, centered=False).translate((0, 0, 4)))


def notched(m):
    # two separate top faces at the same height, and a lower floor between them
    return m.Workplane().box(20, 10, 4).cut(m.Workplane().box(4, 20, 2).translate((0, 0, 1)))


def tilted(m):
    return m.Workplane().box(10, 10, 10).rotate((0, 0, 0), (1, 1, 0), 30)


def cyl(m):
    return m.Workplane().cylinder(10, 3)


def plate(m):
    return m.Workplane().box(40, 30, 5).faces(">Z").workplane().rarray(10, 10, 3, 2).hole(3)


SHAPES = {f.__name__: f for f in (box, holed, stepped, notched, tilted, cyl, plate)}

FACE_CASES = [
    ("box", s) for s in (">Z", "<Z", ">X", "<Y", "|Z", "#Z", "+Z", "-Z", "Z", "%PLANE", "front", "back",
                         "left", "right", "top", "bottom", ">(1,1,0)", "|X or |Y", ">Z or <Z",
                         "not >Z", "|Z and >Z", "(>Z or <Z) and %PLANE", ">X exc |X", "<<Z[1]", ">>X[0]")
] + [
    ("holed", ">Z"), ("holed", "%CYLINDER"), ("holed", "%PLANE"), ("holed", "not %CYLINDER"),
    ("stepped", ">Z"), ("stepped", ">Z[-2]"), ("stepped", "<Z[1]"), ("stepped", ">>Z[1]"), ("stepped", "|Z"),
    ("stepped", ">X"), ("stepped", "<X"),
    ("notched", ">Z"), ("notched", ">Z[1]"), ("notched", ">Z[-2]"), ("notched", "#Z"),
    ("tilted", ">Z"), ("tilted", "<Z"), ("tilted", "|X"),
    ("cyl", ">Z"), ("cyl", "%CYLINDER"), ("cyl", "|Z"),
    ("plate", ">Z"), ("plate", "%CYLINDER"), ("plate", "%CYLINDER and >X"),
]

EDGE_CASES = [("box", s) for s in ("|Z", ">Z", "<X and <Y", "#Z", "%LINE", "|X and >Y", ">Z and |X")] + [
    ("holed", "%CIRCLE"), ("holed", ">Z and %LINE"), ("stepped", "|Y and >Z"), ("cyl", "%CIRCLE"),
    ("cyl", ">Z"),
]

VERTEX_CASES = [("box", s) for s in (">Z", "<X and <Y and <Z", ">X and >Y", "front")] + [
    ("stepped", ">Z"), ("notched", ">Z"), ("tilted", ">Z"),
]


def _match(e_objs, a_objs, where):
    assert len(e_objs) == len(a_objs), f"{where}: CadQuery selects {len(e_objs)}, Lite {len(a_objs)}"
    left = list(a_objs)
    for e in e_objs:
        ec = e.Center()
        def fits(a):
            if a.geomType() != e.geomType():
                return False
            d = math.dist(ec.toTuple(), a.Center().toTuple())
            if d > 2 * TOL:
                return False
            if e.ShapeType() == "Face" and e.geomType() == "PLANE":
                en, an = e.normalAt(), a.normalAt()
                c = max(-1.0, min(1.0, en.x * an.x + en.y * an.y + en.z * an.z))
                return math.degrees(math.acos(c)) < 0.01
            return True
        found = next((a for a in left if fits(a)), None)
        assert found is not None, (f"{where}: CadQuery's {e.geomType()} at {tuple(round(x, 3) for x in ec.toTuple())} "
                                   f"has no match in Lite ({[(a.geomType(), tuple(round(x, 3) for x in a.Center().toTuple())) for a in left]})")
        left.remove(found)


@pytest.mark.parametrize("shape", sorted(SHAPES))
def test_face_counts(shape):
    e = SHAPES[shape](cq).faces().vals()
    a = SHAPES[shape](lite).faces().vals()
    _match(e, a, f"{shape}.faces()")


@pytest.mark.parametrize("shape,sel", FACE_CASES)
def test_face_selectors(shape, sel):
    _match(SHAPES[shape](cq).faces(sel).vals(), SHAPES[shape](lite).faces(sel).vals(), f"{shape}.faces({sel!r})")


@pytest.mark.parametrize("shape,sel", EDGE_CASES)
def test_edge_selectors(shape, sel):
    _match(SHAPES[shape](cq).edges(sel).vals(), SHAPES[shape](lite).edges(sel).vals(), f"{shape}.edges({sel!r})")


@pytest.mark.parametrize("shape,sel", VERTEX_CASES)
def test_vertex_selectors(shape, sel):
    _match(SHAPES[shape](cq).vertices(sel).vals(), SHAPES[shape](lite).vertices(sel).vals(),
           f"{shape}.vertices({sel!r})")


def test_selector_errors_match():
    for m in (cq, lite):
        with pytest.raises(IndexError):
            box(m).faces(">Z[5]")
        with pytest.raises(ValueError):
            box(m).faces("%CYLINDER").faces(">Z[0]")
