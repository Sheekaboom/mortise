"""Parity cases for the Lite kernel (LK-040).

Each case is a function of the `cq` module. The suite runs it once with real CadQuery and once with
the Lite kernel and compares what it returns (a Workplane, a shape, or a dict of them). Add a case for
every call or argument added to LK-001.
"""
from __future__ import annotations

CASES = {}


def case(fn):
    CASES[fn.__name__] = fn
    return fn


# ---- named planes and box placement (LK-011) -------------------------------------------------

PLANES = ["XY", "YZ", "ZX", "XZ", "YX", "ZY", "front", "back", "left", "right", "top", "bottom"]


def _plane_case(name):
    def fn(cq):
        return cq.Workplane(name, origin=(1, 2, 3)).box(1, 2, 3, centered=False)
    fn.__name__ = f"box_on_plane_{name}"
    return fn


for _p in PLANES:
    case(_plane_case(_p))


@case
def box_default(cq):
    return cq.Workplane().box(10, 20, 30)


@case
def box_centered_mixed(cq):
    return cq.Workplane("XZ").box(4, 5, 6, centered=(True, False, True))


@case
def box_on_box_stack_point(cq):
    # a second box is placed at the centre of the solid on the stack
    return cq.Workplane().box(10, 10, 10, centered=False).box(2, 2, 20)


# ---- cylinders and spheres --------------------------------------------------------------------

@case
def cylinder_default(cq):
    return cq.Workplane().cylinder(20, 5)


@case
def cylinder_not_centered(cq):
    return cq.Workplane("YZ").cylinder(8, 3, centered=False)


@case
def cylinder_direct_x(cq):
    return cq.Workplane().cylinder(10, 2, direct=(1, 0, 0))


@case
def cylinder_direct_skew(cq):
    return cq.Workplane().cylinder(10, 2, direct=(1, 1, 1))


@case
def cylinder_small(cq):
    return cq.Workplane().cylinder(3, 0.8)


@case
def sphere_default(cq):
    return cq.Workplane().sphere(6)


@case
def sphere_not_centered(cq):
    return cq.Workplane("XZ").sphere(2, centered=False)


# ---- 2D wires and extrude ---------------------------------------------------------------------

@case
def rect_extrude(cq):
    return cq.Workplane().rect(10, 4).extrude(3)


@case
def rect_not_centered_negative(cq):
    return cq.Workplane("XZ").rect(10, 4, centered=False).extrude(-7)


@case
def circle_on_xz_negative(cq):
    # the cradle example's pattern: a hole along +Y
    return cq.Workplane("XZ").circle(1.7).extrude(-12).translate((3, 4, 5))


@case
def polygon_hex(cq):
    return cq.Workplane().polygon(6, 10).extrude(2)


@case
def polygon_circumscribed(cq):
    return cq.Workplane().polygon(5, 8, circumscribed=True).extrude(1)


@case
def polyline_triangle(cq):
    return cq.Workplane().polyline([(0, 0), (10, 0), (10, 5)]).close().extrude(3)


@case
def polyline_closed_already(cq):
    return cq.Workplane().polyline([(0, 0), (4, 0), (4, 4), (0, 4), (0, 0)]).close().extrude(2)


@case
def polyline_dovetail_xz(cq):
    pts = [(-1.75, 0), (1.75, 0), (2.75, 5), (-2.75, 5)]
    return cq.Workplane("XZ").polyline(pts).close().extrude(-8).translate((0, 24, 0))


@case
def rect_with_hole(cq):
    return cq.Workplane().rect(20, 20).circle(5).extrude(4)


@case
def rect_with_two_holes_polygon(cq):
    return cq.Workplane().rect(30, 20).polygon(6, 6).extrude(2)


@case
def two_circles(cq):
    a = cq.Workplane().circle(2).extrude(1)
    return a.union(cq.Workplane().center(10, 0).circle(3).extrude(1))


@case
def extrude_both(cq):
    return cq.Workplane("YZ").rect(4, 6).extrude(5, both=True)


# ---- workplanes -------------------------------------------------------------------------------

@case
def workplane_offset(cq):
    return cq.Workplane().box(10, 10, 10).workplane(offset=5).circle(2).extrude(3)


@case
def workplane_invert(cq):
    return cq.Workplane().workplane(offset=4, invert=True).rect(3, 3).extrude(2)


@case
def center_then_box(cq):
    return cq.Workplane("XZ").center(5, 7).box(1, 2, 3)


@case
def transformed_box(cq):
    return cq.Workplane().transformed(rotate=(30, 0, 45), offset=(5, 0, 2)).box(4, 2, 1)


@case
def transformed_extrude(cq):
    return cq.Workplane("XZ").transformed(rotate=(0, 90, 0), offset=(1, 2, 3)).rect(2, 3).extrude(4)


# ---- combining --------------------------------------------------------------------------------

@case
def chain_fuses_with_base(cq):
    return cq.Workplane().box(10, 10, 2, centered=False).center(5, 5).circle(2).extrude(6)


@case
def combine_false(cq):
    return cq.Workplane().box(10, 10, 10).box(2, 2, 2, combine=False)


@case
def combine_cut(cq):
    return cq.Workplane().box(10, 10, 10).box(4, 4, 20, combine="cut")


@case
def union_overlap(cq):
    return cq.Workplane().box(10, 10, 10).union(cq.Workplane().box(10, 10, 10).translate((5, 0, 0)))


@case
def cut_cylinder(cq):
    return cq.Workplane().box(20, 20, 5).cut(cq.Workplane().cylinder(10, 4))


@case
def intersect_box_sphere(cq):
    return cq.Workplane().box(10, 10, 10).intersect(cq.Workplane().sphere(6.5))


@case
def operators(cq):
    a = cq.Workplane().box(10, 10, 10)
    b = cq.Workplane().box(4, 4, 20)
    c = cq.Workplane().box(12, 2, 2)
    return (a - b) + c


@case
def disjoint_union_two_solids(cq):
    return cq.Workplane().box(2, 2, 2).union(cq.Workplane().box(2, 2, 2).translate((5, 0, 0)))


# ---- moving things ----------------------------------------------------------------------------

@case
def translate(cq):
    return cq.Workplane().box(1, 2, 3).translate((10, -5, 2))


@case
def rotate(cq):
    return cq.Workplane().box(1, 2, 3, centered=False).rotate((1, 0, 0), (1, 0, 1), 30)


@case
def rotate_about_center(cq):
    return cq.Workplane().box(1, 2, 3, centered=False).rotateAboutCenter((0, 1, 0), 90)


@case
def mirror_yz(cq):
    return cq.Workplane().box(1, 2, 3, centered=False).translate((5, 0, 0)).mirror("YZ")


@case
def mirror_base_point(cq):
    return cq.Workplane().box(1, 2, 3, centered=False).mirror("XZ", (0, 4, 0))


@case
def mirror_union(cq):
    return cq.Workplane().box(2, 2, 2, centered=False).translate((1, 0, 0)).mirror("YZ", union=True)


@case
def mirror_vector(cq):
    return cq.Workplane().box(1, 2, 3, centered=False).mirror((1, 1, 0))


# ---- dicts of members (the shape a mortise design returns) ------------------------------------

@case
def members(cq):
    left = cq.Workplane().box(10, 10, 4, centered=False)
    right = left.mirror("YZ")
    pin = cq.Workplane().cylinder(6, 1.5).translate((0, 5, 2))
    return {"left": left.cut(pin), "right": right.cut(pin), "pin": pin}


@case
def members_with_list(cq):
    screws = [cq.Workplane().cylinder(6, 1.5).translate((x, 0, 0)) for x in (-5, 5)]
    return {"plate": cq.Workplane().box(20, 6, 2), "joint_fasteners": screws}
