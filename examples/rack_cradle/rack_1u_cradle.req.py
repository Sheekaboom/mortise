"""Requirements for a 1U, 10-inch rack mount for a Lenovo ThinkCentre M720q Tiny.

Ported from Tenon's approved spec/examples/rack_1u_cradle.req.tenon, plus R13 (joint clearance).
Run: mortise test examples/rack_cradle
"""
from mortise import (X, Y, box, clear, inside, insertable, manual, matches, play, print_passes,
                     rack_space, require, retained, subject, touches, world_box)

import rack_1u_cradle as design

# Fixtures: the real objects, with sources.
M720Q = box((0, 179), (0, 183), (0, 34.5), name="M720q")   # Lenovo ThinkCentre M720q Tiny datasheet
JACK = box((0, 17), (0, 30), (0, 22), name="keystone jack")  # body behind the panel
SLOT = rack_space(units=1, standard="10in")

mount = subject(design.rack_mount, variants=[{"keystone": k} for k in ("none", "left", "right")])


def printed(m):
    return [m.left, m.right, m.bar]


def front_space(m):
    """In front of the computer's face: power button, USB and audio."""
    pc = world_box(m.computer)
    return box((pc.min[0] + 10, pc.max[0] - 10), (pc.min[1] - 10, pc.min[1]), (pc.min[2] + 6, pc.max[2] - 3),
               name="space in front of the computer")


def port_space(m):
    """Behind the rear ports: plugs and cable bends."""
    pc = world_box(m.computer)
    return box((pc.min[0] + 10, pc.max[0] - 10), (pc.max[1], pc.max[1] + 40), (pc.min[2] + 8, pc.max[2]),
               name="space behind the ports")


require("R1", lambda m: matches(m.computer, M720Q),
        text="Holds a Lenovo M720q Tiny (179 x 183 x 34.5 mm)",
        source="Lenovo ThinkCentre M720q Tiny datasheet", tags=["fit"])

require("R2", lambda m: inside(printed(m), SLOT),
        text="Fits one 1U slot of a 10-inch rack",
        source="EIA-310 / 10-inch rack: 254 mm panel, 222.25 mm between rails, 44.45 mm per U", tags=["fit"])

require("R3", lambda m: clear(m.computer, printed(m)),
        text="The computer fits without overlapping any printed part", tags=["fit"])

require("R4", lambda m: insertable(m.computer, into=[m.left, m.right], frm=Y),
        text="The computer slides in from the back after the halves are joined",
        why="It must go in and come out without taking the mount apart", tags=["assembly"])

require("R5", lambda m: retained(m.computer, by=printed(m), play=2),
        text="Once assembled, the computer can't move more than 2 mm in any direction", tags=["assembly"])

require("R6", lambda m: retained(m.left, by=[m.right, *m.joint_fasteners], play=0.5, directions=[X, -X, Y, -Y]),
        text="The halves are fixed to each other directly, sideways and front to back, "
             "not only through the rack or the bar",
        why="A joint that interlocks (dovetails) or is screwed (screws are the design's `joint_fasteners` "
            "stand-ins, counted as solid) both do; the bar's screws hold them vertically (R7)",
        tags=["assembly"])

require("R7", lambda m: touches(m.bar, m.left) and touches(m.bar, m.right),
        text="The rear bar sits on both halves, so its screws hold them together", tags=["assembly"])

require("R8", lambda m: print_passes(printed(m), printer="prusa_mk4", max_bridge=16),
        text="Every part prints on a Prusa MK4 in PETG without supports",
        why="PETG bridges 16 mm reliably; the keystone opening needs 15 mm", tags=["print"])

require("R9", lambda m: m.params["keystone"] == "none"
        or (matches(m.jack, JACK) and clear(m.jack, printed(m)) and inside(m.jack, SLOT)),
        text="The keystone jack fits behind the panel, clear of the walls and the rack rails", tags=["fit"])

require("R10", manual("Plug power, DisplayPort, USB and Ethernet into the back with the mount assembled; "
                      "no plug presses on the bar."),
        text="The rear ports can be used", priority="should")

require("R11", lambda m: clear(front_space(m), printed(m)),
        text="The front of the computer (power button, USB and audio) stays open",
        source="Lenovo ThinkCentre M720q Tiny: front ports across the face", tags=["service"])

require("R12", lambda m: clear(port_space(m), printed(m)),
        text="Nothing is in the first 40 mm behind the rear ports, above the bottom 8 mm of the computer",
        why="Room for plugs and cable bends. The 8 mm is an estimate of the lowest port: measure yours",
        tags=["service"])

require("R13", lambda m: play(m.left, by=[m.right], direction=Y) >= 0.05,
        text="The halves' joint has printing clearance: they can shift at least 0.05 mm front to back "
             "before it engages",
        why="Printed PETG comes out slightly oversize; a joint with no clearance won't slide together",
        tags=["assembly"])
