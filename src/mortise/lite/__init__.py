"""The Lite kernel: a CadQuery stand-in on manifold meshes, for the workbench's Lite tier.

Spec: `spec/lite-kernel.md` (LK-*). A design's own code runs unchanged: inside `activate()`,
`import cadquery as cq` gives this module (LK-004). What it supports it builds like CadQuery within
`lite_tolerance` (default 0.02 mm chord error, LK-012); anything else raises `LiteUnsupported`
naming the call and line (LK-003).

    from mortise import lite
    with lite.activate():
        import cadquery as cq                 # the Lite kernel
        part = cq.Workplane().box(10, 10, 5)
"""
from __future__ import annotations

import importlib.abc
import importlib.machinery
import sys
from contextlib import contextmanager

from ._geom import BoundBox, Location, Matrix, Plane, Vector
from ._shapes import Shape, get_tolerance, set_tolerance
from ._unsupported import LiteUnsupported
from ._workplane import Workplane

__lite__ = True

__all__ = ["BoundBox", "Location", "LiteUnsupported", "Matrix", "Plane", "Shape", "Vector", "Workplane",
           "activate", "lite_tolerance"]

# Names real CadQuery exports that Lite doesn't: using one raises LiteUnsupported (LK-003).
_CADQUERY_ONLY = {
    "Assembly", "CQ", "Color", "Compound", "Constraint", "DirectionMinMaxSelector", "DirectionSelector",
    "Edge", "Face", "Material", "NearestToPointSelector", "ParallelDirSelector",
    "PerpendicularDirSelector", "Selector", "Shell", "Sketch", "Solid", "StringSyntaxSelector",
    "TypeSelector", "UnitLiterals", "Vertex", "Wire", "assembly", "exporters", "hull", "importers",
    "occ_impl", "plugins", "selectors", "sketch", "sortWiresByBuildOrder", "types", "units", "utils",
}


def __getattr__(name: str):
    if name == "lite_tolerance":
        return get_tolerance()
    if name in _CADQUERY_ONLY:
        raise LiteUnsupported(name)
    raise AttributeError(f"module 'cadquery' (Lite) has no attribute '{name}'")


class _LiteModule(type(sys)):
    """Lets `cq.lite_tolerance = 0.01` set the kernel's tolerance (LK-012)."""

    def __setattr__(self, name, value):
        if name == "lite_tolerance":
            set_tolerance(value)
        else:
            super().__setattr__(name, value)


sys.modules[__name__].__class__ = _LiteModule


class _Refuse(importlib.abc.MetaPathFinder, importlib.abc.Loader):
    """While active, `import OCP...` and `import cadquery.<sub>` raise LiteUnsupported."""

    def find_spec(self, fullname, path=None, target=None):
        if fullname == "OCP" or fullname.startswith("OCP.") or fullname.startswith("cadquery."):
            return importlib.machinery.ModuleSpec(fullname, self)
        return None

    def create_module(self, spec):
        raise LiteUnsupported(f"import {spec.name}")

    def exec_module(self, module):  # pragma: no cover - create_module always raises
        raise LiteUnsupported(f"import {module.__name__}")


@contextmanager
def activate():
    """Within this block, `import cadquery` gives the Lite kernel and OpenCascade imports are refused.

    Outside it, the name `cadquery` means whatever it meant before (real CadQuery, or nothing): Lite
    never stays installed under that name (LK-004).
    """
    module = sys.modules[__name__]
    saved = {k: v for k, v in sys.modules.items() if k == "cadquery" or k.startswith(("cadquery.", "OCP"))}
    for k in saved:
        del sys.modules[k]
    sys.modules["cadquery"] = module
    finder = _Refuse()
    sys.meta_path.insert(0, finder)
    try:
        yield module
    finally:
        sys.meta_path.remove(finder)
        for k in [k for k in sys.modules if k == "cadquery" or k.startswith(("cadquery.", "OCP"))]:
            del sys.modules[k]
        sys.modules.update(saved)
