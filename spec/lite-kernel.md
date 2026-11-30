# The Lite kernel: a CadQuery stand-in for the browser

The Lite tier ([workbench.md](workbench.md) WB-001) runs the person's CadQuery code unchanged, with `import cadquery as cq` answered by a small module that builds the same shapes on [manifold-3d](https://github.com/elalish/manifold) meshes instead of OpenCascade B-rep. It exists so designs can be developed in a ~5 MB page on any device ([ADR-0001](adr/0001-two-tier-web-workbench.md)).

Its contract has two halves: what it supports, it builds the same as CadQuery within stated tolerances; what it doesn't, it refuses by name. It never approximates silently.

## 1. Scope

**LK-001** **Supported calls (v1).** These MUST behave as CadQuery 2.4+ documents them, for the arguments listed. Anything else is unsupported (LK-003).

| Area | Calls |
|---|---|
| Workplanes | `cq.Workplane(plane)` for `"XY" "YZ" "ZX" "XZ" "YX" "ZY" "front" "back" "left" "right" "top" "bottom"`; `.workplane(offset=, invert=, centerOption=)`; `.transformed(offset=, rotate=)`; `.center(x, y)` |
| 2D | `.rect(w, h, centered=)`, `.circle(r)`, `.polygon(n, d)`, `.slot2D(length, diameter, angle=)`, `.polyline(pts)`, `.moveTo`, `.lineTo`, `.hLine`, `.vLine`, `.line`, `.hLineTo`, `.vLineTo`, `.close()`; `.pushPoints(pts)`, `.rarray(xs, ys, nx, ny)`, `.polarArray(r, start, angle, n)` |
| 3D from 2D | `.extrude(d, combine=, both=, taper=0)` (negative `d` allowed), `.revolve(angle, axisStart, axisEnd)`, `.cutBlind(d)`, `.cutThruAll()` |
| Solids | `.box(l, w, h, centered=)`, `.cylinder(h, r, centered=)`, `.sphere(r, centered=)`, `.wedge(...)` |
| Holes | `.hole(d, depth=)`, `.cboreHole(d, cboreD, cboreDepth, depth=)`, `.cskHole(d, cskD, cskAngle, depth=)` |
| Booleans | `.union(o)`, `.cut(o)`, `.intersect(o)`, and the operators `+ - &` |
| Placement | `.translate(v)`, `.rotate(axisStart, axisEnd, angle)`, `.mirror(plane, basePoint=, union=)`, `.rotateAboutCenter(axis, angle)` |
| Selection | `.faces(sel)`, `.edges(sel)` (for display only, LK-021), `.vertices(sel)` with `>X <X >Y <Y >Z <Z \|X \|Y \|Z #X #Y #Z` and `and`/`or`/`not`; `.tag(name)`, `.workplaneFromTagged(name)`; `.first()`, `.last()` |
| Values | `.val()`, `.vals()`, `.objects`, `.findSolid()`, `.BoundingBox()` / `.val().BoundingBox()` (xmin…zlen), `.val().Volume()`, `.val().Center()`, `cq.Vector`, `cq.Location`, `cq.Plane` (construction and the attributes above) |

**LK-002** **Growth.** A call MAY be added to LK-001 only with its parity cases (LK-040), and only when a real design or the examples need it. The list above is what the rack cradle example and typical printed brackets, enclosures and mounts use.

**LK-003** **Unsupported calls.** Calling anything not in LK-001, including `fillet`, `chamfer`, `shell`, `loft`, `sweep`, `twistExtrude`, `text`, `spline`, `offset2D`, `cq.Sketch`, `cq.Assembly`, `importers.*`, `exporters.*` and any `OCP` import, MUST raise `cq.LiteUnsupported` whose message names the call and the line, e.g. "`fillet` needs the full OpenCascade kernel: Build with Full (line 41)". The workbench turns it into the `lite-unsupported` diagnostic (WB-013). An argument outside LK-001's (for example `extrude(taper=5)`) MUST raise the same error naming the argument.

**LK-004** **Identity.** In the Lite tier, `import cadquery` and `import cadquery as cq` MUST give the Lite kernel. `cq.__lite__` MUST be `True` (absent in real CadQuery), so a design or a check can tell. The Lite kernel MUST NOT be importable outside the Lite tier under the name `cadquery`.

## 2. Geometry

**LK-010** Every shape MUST be a closed manifold mesh (manifold-3d's guarantee). Coordinates are in the design's units (mm by convention), as in CadQuery.

**LK-011** **Conventions MUST match CadQuery exactly:** each named plane's origin, x direction and normal (e.g. `"XZ"`'s normal is −Y, so `extrude(-d)` goes +Y), `centered=` defaults, `workplane()` on a selected face with `centerOption="ProjectedOrigin"` as CadQuery's default, the direction of `hole` (into the solid against the workplane normal), and the order of points from `rarray`/`polarArray`. Parity cases (LK-040) MUST cover each.

**LK-012** **Curves.** Circles and arcs MUST be divided so the chord error is at most **0.02 mm** (setting `cq.lite_tolerance`, default 0.02). Spheres and revolves use the same rule on each curved direction.

**LK-013** **Faces.** The kernel MUST keep, for each mesh triangle, the planar or curved face it came from (manifold's face IDs, merged for coplanar triangles from the same source face), so `.faces(">Z")` selects the same faces CadQuery would for planar faces. For a curved face (a cylinder's side), selectors MUST use its axis as CadQuery does (`|Z` selects a cylinder side whose axis is Z).

**LK-014** **Edges** are kept for display only (the outline drawing). Selecting edges MUST work for display and selection-based placement (`.edges(">Z").vertices()` positions), but a call that would modify edges is unsupported (LK-003).

## 3. Recording operations

**LK-030** The kernel MUST record each supported call that creates or changes a solid (solids, extrude, revolve, holes, booleans, placement, arrays, cutBlind/cutThruAll) with its source line (the deepest frame in the workspace's files), its kind, its main values and its result's bounding box before and after, for the operation overlays (WB-035). Limits as Tenon TOOL-046i: 4096 operations and 64 instances per operation per build.

## 4. Staying faithful to CadQuery

**LK-040** **Parity suite.** For every call in LK-001 there MUST be parity cases: a small script run twice in CI, once natively with real CadQuery and once with the Lite kernel (in Pyodide, or natively, since the kernel is pure Python over manifold). The outputs MUST agree:
- bounding box within 2 × `lite_tolerance` on each side;
- volume within 0.5% when the shape has curved faces, and within 1e-6 relative when it is all planar;
- the same number of solids;
- for selector cases, the selected faces' planes (normal within 0.01°, offset within 0.001 mm).

**LK-041** **The example.** The rack cradle example MUST build in Lite for every variant, and each member MUST agree with the exact build as LK-040 says. CI MUST also build every mutant in `examples/rack_cradle/mutants.toml` that Lite supports and report how many differ.

**LK-042** A parity failure MUST fail CI. A known, accepted difference MUST be listed in `spec/lite-differences.md` with its case and reason.

## 5. Checks in Lite

**LK-050** `mortise`'s checks MUST run in Lite on the meshes, with these tolerances stated in their results (WB-062):
- **Fit** (`matches`, `inside`, `clear`, `interferes`, `touches`, `gap`): mesh booleans and distances; exact for the mesh, within the chord error (LK-012) of the real shape.
- **Motion** (`insertable`, `retained`, `play`): swept volumes of mesh triangles, which are exact for the mesh because every face is planar; distances by bisection to 0.005 mm as in Native.
- **Printing** (`print_passes`): on the mesh, ported from Tenon's mesh judge (parity 37/37 with the exact judge, one known miss: a 0.02 mm knife edge on coarse flat faces). Each finding MUST say "preview". A design with curved surfaces MUST report overhangs on them as approximate.
- A check that depends on exact B-rep and has no mesh version MUST be **unverified (needs Full)**.

## 6. Size

**LK-060** The Lite tier MUST NOT load NumPy or any OpenCascade binary. The kernel MUST be pure Python, calling manifold-3d's WebAssembly build through Pyodide's JavaScript bridge in the worker (natively, through the `manifold3d` Python package for the parity suite).

**LK-061** The Pyodide distribution served for Lite MUST be trimmed to the standard library modules that the Lite kernel, mortise's requirement runner and its checks import, plus a documented allow-list for designs (`math`, `itertools`, `functools`, `dataclasses`, `typing`, `enum`, `collections`, `json`, `re`, `random`, `statistics`, `fractions`, `decimal`). Importing a removed module MUST fail with a message saying it isn't in the Lite tier and naming Full.
