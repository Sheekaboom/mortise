"""mortise: requirements and exact design checks for CadQuery models.

Write what a design must do as requirements a person can approve, and prove them on the
design's exact OpenCascade geometry:

    from mortise import require, subject, manual, matches, inside, insertable, retained, play
    from mortise import touches, clear, gap, print_passes, box, part, world_box, rack_space, X, Y, Z

Run them with `mortise test`. See docs/requirements-card.md.

Names load on first use, so `from mortise import lite` (the browser's CadQuery stand-in) works
without CadQuery or OpenCascade installed.
"""
from __future__ import annotations

import importlib

__version__ = "0.1.0"

_EXPORTS = {
    "checks": ["X", "Y", "Z", "Check", "Direction", "Measure", "all_of", "any_of", "box", "clear", "direction",
               "gap", "insertable", "inside", "interferes", "matches", "part", "play", "rack_space", "retained",
               "touches", "world_box"],
    "geom": ["Part"],
    "printing": ["PRINTERS", "print_passes"],
    "requirements": ["manual", "require", "subject"],
}
_WHERE = {name: module for module, names in _EXPORTS.items() for name in names}

__all__ = sorted(_WHERE)


def __getattr__(name: str):
    module = _WHERE.get(name)
    if module is None:
        raise AttributeError(f"module 'mortise' has no attribute '{name}'")
    value = getattr(importlib.import_module(f".{module}", __name__), name)
    globals()[name] = value
    return value


def __dir__():
    return sorted(list(globals()) + __all__)
