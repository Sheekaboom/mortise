"""Print checks on small parts with known answers."""
import cadquery as cq

from mortise import part, print_passes
from mortise.printing import check_part


def findings(shape, **kw):
    return {f.check for f in check_part(part(shape, "p"), **kw).findings}


def test_a_plain_block_prints():
    assert print_passes(part(cq.Workplane().box(20, 20, 10).translate((0, 0, 5)), "block"))


def test_thin_wall():
    s = cq.Workplane().box(20, 0.6, 10).translate((0, 0, 5))
    assert "min_wall" in findings(s)


def test_ledge_cantilever_and_chamfered_ledge():
    wall = cq.Workplane().box(5, 20, 20).translate((0, 0, 10))
    ledge = cq.Workplane().box(3, 20, 2).translate((4, 0, 15))
    assert "overhang" in findings(wall.union(ledge))
    # The same ledge with a 45° underside prints.
    chamfer = cq.Workplane("XZ").polyline([(2.5, 11), (5.5, 14), (5.5, 16), (2.5, 16)]).close().extrude(-20).translate((0, -10, 0))
    assert "overhang" not in findings(wall.union(chamfer))


def test_bridge_span():
    posts = cq.Workplane().box(3, 10, 10).translate((-10, 0, 5)).union(cq.Workplane().box(3, 10, 10).translate((10, 0, 5)))
    top = cq.Workplane().box(23, 10, 2).translate((0, 0, 11))
    s = posts.union(top)
    assert "bridge" not in findings(s, max_bridge=20)
    assert "bridge" in findings(s, max_bridge=10)


def test_round_hole_top_is_held_and_long_holes_are_fine():
    s = cq.Workplane().box(60, 10, 12).translate((0, 0, 6)).faces(">X").workplane().center(0, 0).hole(3.4)
    assert not findings(s)


def test_knife_edge_and_floating_piece():
    # A sloped lip that ends 0.01 mm under the top: a sliver face.
    body = cq.Workplane().box(10, 20, 20).translate((0, 0, 10))
    lip = cq.Workplane("XZ").polyline([(5, 16.45), (8.5, 19.99), (8.5, 20), (5, 20)]).close().extrude(-20).translate((0, -10, 0))
    assert "knife_edge" in findings(body.union(lip))
    two = cq.Workplane().box(5, 5, 5).translate((0, 0, 2.5)).union(cq.Workplane().box(5, 5, 5).translate((20, 0, 10)))
    assert "closed_solid" in findings(two)


def test_fits_bed():
    s = cq.Workplane().box(300, 10, 10).translate((0, 0, 5))
    assert "fits_bed" in findings(s)
