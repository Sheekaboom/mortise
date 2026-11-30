"""The mesh backend for the Lite kernel: the only code that talks to manifold.

The kernel (pure Python) builds every solid as an explicit triangle mesh with a face ID per triangle
and calls only these functions: make, empty, transform, union, difference, intersection, is_empty,
volume, bbox, components, centroid, mesh, revolve, hull, triangulate; and REL_EPS, the relative
precision of positions. Natively they come from `_backend_native` (manifold3d, double precision);
in the browser (Pyodide, sys.platform == "emscripten") from `_backend_js` (manifold-3d's JavaScript
build, whose meshes hold 32-bit positions).
"""
import sys

if sys.platform == "emscripten":  # pragma: no cover - runs in the browser
    from ._backend_js import (NORMAL_EPS, REL_EPS, BackendError, bbox, centroid, components, difference, empty, hull,
                              intersection, is_empty, make, mesh, revolve, transform, triangulate, union,
                              volume)
else:
    from ._backend_native import (NORMAL_EPS, REL_EPS, BackendError, bbox, centroid, components, difference, empty, hull,
                                  intersection, is_empty, make, mesh, revolve, transform, triangulate, union,
                                  volume)

__all__ = ["NORMAL_EPS", "REL_EPS", "BackendError", "bbox", "centroid", "components", "difference", "empty", "hull",
           "intersection", "is_empty", "make", "mesh", "revolve", "transform", "triangulate", "union", "volume"]
