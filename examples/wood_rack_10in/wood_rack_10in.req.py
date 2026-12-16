"""Requirements for a 10-inch rack frame built from 2x4s around a pair of flanged rack rails.

Ported from the checks in Tenon's examples/wood-10in-rack-6u.tenon, plus fit, joint and
cut-list requirements. Run: mortise test examples/wood_rack_10in
"""
from mortise import Check, Y, Z, all_of, clear, insertable, manual, play, require, subject, touches, world_box
from mortise.stock import Stock, cutlist, ft, inch

import wood_rack_10in as design

rack = subject(design.build, variants=[{"rack_units": 6}, {"rack_units": 4}, {"rack_units": 8},
                                       {"rack_units": 6, "depth": 18 * inch}])


WOOD = ["front_left", "front_right", "rear_left", "rear_right", "left_low", "left_high", "right_low",
        "right_high", "back_low", "back_high", "front_low", "front_high"]
HOLE_SPACING = 236.5     # mm, 10-inch rack standard


def wood(m):
    return [getattr(m, k) for k in WOOD]


def rails(m):
    return [m.left_rail, m.right_rail]


def hole_spacing(m) -> Check:
    a, b = world_box(m.screws[0]).center[0], world_box(m.screws[1]).center[0]
    d = abs(b - a)
    return Check(abs(d - HOLE_SPACING) <= 0.1,
                 f"the rails' holes are {d:.2f} mm apart, centre to centre (needs {HOLE_SPACING} ± 0.1 mm)")


def joints(m) -> Check:
    pairs = [("left_low", "front_left"), ("left_low", "rear_left"), ("left_high", "front_left"),
             ("left_high", "rear_left"), ("right_low", "front_right"), ("right_low", "rear_right"),
             ("right_high", "front_right"), ("right_high", "rear_right"), ("back_low", "rear_left"),
             ("back_low", "rear_right"), ("back_high", "rear_left"), ("back_high", "rear_right"),
             ("front_low", "front_left"), ("front_low", "front_right"), ("front_high", "front_left"),
             ("front_high", "front_right")]
    return all_of(*[touches(getattr(m, a), getattr(m, b)) for a, b in pairs])


def no_overlaps(m) -> Check:
    ws = wood(m)
    return all_of(*[clear(w, ws[i + 1:]) for i, w in enumerate(ws[:-1])])


def flat_back(m) -> Check:
    back = max(world_box(w).max[1] for w in wood(m))
    flush = [k for k in ("rear_left", "rear_right", "back_low", "back_high")
             if abs(world_box(getattr(m, k)).max[1] - back) > 0.01]
    deep = [k for k in ("rear_left", "rear_right", "back_low", "back_high")
            if abs(world_box(getattr(m, k)).size[1] - 1.5 * inch) > 0.01]
    if flush or deep:
        return Check(False, f"not flat to the wall: {', '.join(flush) or 'none'} not at the back plane; "
                            f"{', '.join(deep) or 'none'} not 1-1/2 in deep")
    return Check(True, "the rear posts and back crosspieces all lie flat on the back plane, 1-1/2 in deep")


def on_floor(m) -> Check:
    low = {k: world_box(getattr(m, k)).min[2] for k in ("front_left", "front_right", "rear_left", "rear_right")}
    off = {k: v for k, v in low.items() if abs(v) > 0.01}
    lowest = min(world_box(w).min[2] for w in wood(m) + rails(m))
    return Check(not off and lowest >= -0.01,
                 f"posts off the floor: {off}" if off else f"all four posts stand on the floor; lowest point {lowest:.2f} mm")


require("R1", lambda m: insertable(m.gear, into=wood(m) + rails(m) + m.screws, frm=-Y),
        text="10-inch rack gear up to 8.7 in wide and 10 in deep, filling every U, slides in from the front "
             "between the rails",
        why="10-inch rack gear is at most 8-3/4 in wide behind its panel; 8.7 in leaves room to slide",
        source="EIA-310 10-inch rack: 222.25 mm opening between rails", tags=["fit"])

require("R2", hole_spacing,
        text="The rails' holes are 236.5 mm apart, centre to centre",
        source="10-inch rack standard (EIA-310 derived): 236.5 mm hole spacing", tags=["fit"])

require("R3", lambda m: touches(m.left_rail, m.front_left) and touches(m.right_rail, m.front_right),
        text="Each rail's flange sits flat against the inner face of its front post, where it is screwed",
        tags=["assembly"])

require("R4", lambda m: (touches(m.left_rail, m.front_low) and touches(m.right_rail, m.front_low)
                         and play(m.left_rail, by=[m.front_high], direction=Z) >= 1.5),
        text="The rails rest on the lower front crosspiece with at least 1.5 mm to spare under the upper one",
        why="The rails' real length varies a little; they must go in without forcing", tags=["fit"])

require("R5", no_overlaps, text="No two pieces of wood overlap", tags=["fit"])

require("R6", joints,
        text="Every stretcher and crosspiece butts squarely against both posts it is screwed to",
        tags=["assembly"])

require("R7", flat_back,
        text="The back sits flat against a wall: the rear posts and back crosspieces share one back plane",
        tags=["fit"])

require("R8", on_floor, text="All four posts stand on the floor and nothing is below it", tags=["fit"])

require("R9", lambda m: cutlist(m, kerf=0.125 * inch, trim=0.5 * inch, buy=[Stock("2x4", 8 * ft)]).count("2x4") <= 2,
        text="The whole frame is cut from two 8 ft 2x4s, with a 1/8 in blade and each board's end squared first",
        why="The point of the design: one trip, two boards", tags=["cost"])

require("R10", manual("Measure the real rail: hole centre to the flange's outer surface (hole_offset, 7.9 mm in "
                      "the design) and the flange depth (1-1/2 in). Rebuild with the measured hole_offset."),
        text="The rail model matches the rails bought",
        why="Retailer listings for these rails disagree", source="Gator Rackworks GRW-RACKRAIL-06U listings")

require("R11", manual("Load the rack with its gear, push the top corner sideways hard; it must not rack "
                      "(lean) more than a few millimetres. If it does, add a diagonal brace or a plywood back."),
        text="The frame stays square under a sideways push", priority="should",
        why="Butt joints with screws alone can rack; a brace or a back panel stops it")
