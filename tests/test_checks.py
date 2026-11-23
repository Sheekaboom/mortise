"""Exact geometry checks on small shapes, where the right answer is known."""
import cadquery as cq
import pytest

from mortise import (X, Y, Z, box, clear, gap, inside, insertable, interferes, matches, part, play, retained,
                     touches, world_box)


def wp_box(x, y, z, name):
    return box(x, y, z, name=name)


# A slot: a floor, two walls and a back stop; a block sits in it.
FLOOR = wp_box((-20, 20), (0, 50), (-2, 0), "floor")
LEFT = wp_box((-20, -10), (0, 50), (0, 10), "left wall")
RIGHT = wp_box((10, 20), (0, 50), (0, 10), "right wall")
BACK = wp_box((-10, 10), (48, 50), (0, 10), "back stop")
BLOCK = wp_box((-9, 9), (10, 40), (0, 8), "block")


def test_matches_size_and_volume():
    assert matches(BLOCK, wp_box((0, 18), (0, 30), (0, 8), "fixture"))
    c = matches(BLOCK, wp_box((0, 18), (0, 31), (0, 8), "fixture"))
    assert not c and "18 × 30 × 8 mm" in c.message


def test_inside_and_outside():
    region = wp_box((-30, 30), (-5, 60), (-5, 20), "region")
    assert inside([BLOCK, LEFT], region)
    small = wp_box((-30, 30), (-5, 39), (-5, 20), "small region")
    c = inside([LEFT, BLOCK], small)
    assert not c and "`left wall`" in c.message


def test_interferes_clear_touches_gap():
    assert not interferes(BLOCK, FLOOR)            # resting on it: touching, not overlapping
    assert touches(BLOCK, FLOOR)
    assert clear(BLOCK, [LEFT, RIGHT, FLOOR, BACK])
    sunk = wp_box((-9, 9), (10, 40), (-1, 8), "sunk block")
    assert interferes(sunk, FLOOR)
    c = clear(sunk, FLOOR)
    assert not c and "overlap by 540" in c.message
    assert abs(float(gap(BLOCK, LEFT)) - 1.0) < 1e-6
    assert not touches(BLOCK, LEFT)


def test_insertable_slides_out_the_front_not_the_back():
    assert insertable(BLOCK, into=[FLOOR, LEFT, RIGHT, BACK], frm=-Y)
    c = insertable(BLOCK, into=[FLOOR, LEFT, RIGHT, BACK], frm=Y)
    assert not c and "blocked by `back stop` after 8 mm" in c.message


def test_retained_and_play():
    held = retained(BLOCK, by=[FLOOR, LEFT, RIGHT, BACK], play=2, directions=[X, -X, -Z])
    assert held
    c = retained(BLOCK, by=[FLOOR, LEFT, RIGHT, BACK], play=2)
    assert not c and "+Y (out the back)" in c.message and "−Y (out the front)" in c.message and "+Z (up)" in c.message
    assert abs(float(play(BLOCK, by=[LEFT, RIGHT], direction=X)) - 1.0) < 0.01
    m = play(BLOCK, by=[BACK], direction=Y)
    assert abs(float(m) - 8.0) < 0.01
    assert (m >= 5) and not (m >= 9)
    assert "8 mm +Y" in (m >= 5).message
    assert float(play(BLOCK, by=[FLOOR], direction=-Z)) == 0.0     # resting on the floor
    assert float(play(BLOCK, by=[FLOOR], direction=Y, up_to=5)) == 5.0   # slides along it freely


def test_a_thin_wall_is_not_tunnelled_through():
    thin = wp_box((-10, 10), (45, 45.05), (0, 10), "thin wall")
    assert abs(float(play(BLOCK, by=[thin], direction=Y, up_to=30)) - 5.0) < 0.01


def test_round_peg_in_a_hole():
    peg = part(cq.Workplane().circle(2).extrude(20).translate((0, 0, -5)), "peg")
    plate = part(cq.Workplane().box(20, 20, 6).faces(">Z").workplane().hole(4.2).translate((0, 0, 3)), "plate")
    assert insertable(peg, into=[plate], frm=Z)
    assert abs(float(play(peg, by=[plate], direction=X)) - 0.1) < 0.01
    assert retained(peg, by=[plate], play=0.2, directions=[X, -X, Y, -Y])


def test_world_box():
    b = world_box([BLOCK, BACK])
    assert b.min == pytest.approx((-10, 10, 0)) and b.max == pytest.approx((10, 50, 10))
