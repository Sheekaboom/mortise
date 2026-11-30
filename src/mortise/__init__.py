"""mortise: requirements and exact design checks for CadQuery models.

Write what a design must do as requirements a person can approve, and prove them on the
design's exact OpenCascade geometry:

    from mortise import require, subject, manual, matches, inside, insertable, retained, play
    from mortise import touches, clear, gap, print_passes, box, part, world_box, rack_space, X, Y, Z

Run them with `mortise test`. See docs/requirements-card.md.
"""
from .checks import (X, Y, Z, Check, Direction, Measure, all_of, any_of, box, clear, direction, gap,
                     insertable, inside, interferes, matches, part, play, rack_space, retained, touches,
                     world_box)
from .geom import Part
from .printing import PRINTERS, print_passes
from .requirements import manual, require, subject

__version__ = "0.1.0"

__all__ = [
    "X", "Y", "Z", "Check", "Direction", "Measure", "Part", "PRINTERS",
    "all_of", "any_of", "box", "clear", "direction", "gap", "insertable", "inside", "interferes",
    "manual", "matches", "part", "play", "print_passes", "rack_space", "require", "retained", "subject",
    "touches", "world_box",
]
