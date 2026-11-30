# Known differences between the Lite kernel and CadQuery

LK-042: every accepted difference between the Lite kernel and real CadQuery is listed here, with how
it shows and why it is accepted. Anything not listed is a bug: add a parity case that shows it.

Geometry differences within LK-012's tolerance (curves divided into straight segments, chord error at
most `lite_tolerance`) are not listed; they are the Lite kernel's contract.

## Seam edges and their vertices

**What:** OpenCascade gives every full cylinder, cone, sphere and revolved face a *seam*: a straight
edge where the surface's parameter wraps around, with a vertex at each end, and gives each full
circle one vertex. Lite has neither: a closed circular edge has no vertices, and a cylinder side has
no seam edge.

**How it shows:** counts and selections that include them differ. Measured with CadQuery 2.8:

| Shape | | Faces | Edges | Vertices | `edges("\|Z")` |
|---|---|---|---|---|---|
| Box with a through hole | CadQuery | 7 | 15 | 10 | 5 |
| | Lite | 7 | 14 | 8 | 4 |
| Cylinder | CadQuery | 3 | 3 | 2 | 1 |
| | Lite | 3 | 2 | 0 | 0 |

Faces always match. Edge and vertex selections on planar parts (boxes, plates, brackets) match.

**Why accepted:** the seam is an artefact of how OpenCascade parametrises surfaces, not part of the
design; selecting it is almost always accidental. Lite uses edges for display and for positions
(LK-014), where the seam adds nothing.

## Order of selected objects

**What:** `faces()`, `edges()` and `vertices()` list objects in the order they come out of the mesh,
not OpenCascade's exploration order. Selections with `and`, `or`, `exc` and `not` keep the input
order (CadQuery's use Python sets, whose order isn't defined either).

**How it shows:** `.first()`, `.last()`, `.item(n)` and `.vals()[n]` after a selection that picks
several objects can pick a different one.

**Why accepted:** CadQuery doesn't promise an order. Designs should select by position (`>Z[1]`,
`>X and <Y`), not by index.

## Normals and centres of curved faces

**What:** `normalAt()` on a curved face returns the normal of the nearest mesh triangle, and a curved
face's `Center()` and `Area()` are those of its triangles.

**How it shows:** values differ from CadQuery's by up to the chord error (LK-012) for centres and
areas, and by up to half a segment's angle (360° / 2n, under 4° at the minimum 48 segments) for
normals.

**Why accepted:** Lite only builds on planar faces: `workplane()` on a curved face is refused
(LK-003), so these values are used for display and selection by position, where the error is far
below what a selector distinguishes.

## Neighbouring curved faces are not merged

**What:** like CadQuery's default `clean=True`, Lite merges neighbouring planar faces that lie in one
plane. It does not merge neighbouring curved faces on the same surface (two touching coaxial
cylinders of the same radius stay two faces).

**How it shows:** a face count one higher in that case.

**Why accepted:** it's rare in printed parts, and selection by position still picks both.

## Positions are 32-bit in the browser

**What:** manifold-3d's JavaScript build takes and returns mesh positions as 32-bit floats (about 7
significant digits); natively they are 64-bit. manifold computes in double precision inside, so only
the positions going in and out are rounded.

**How it shows:** in the browser, sizes and positions differ from the native Lite kernel's by up to
about 1e-5 mm on a 200 mm part, and volumes by about 1e-6 relative; a face whose area rounds to
nothing is folded into its neighbour. For the rack cradle, every member's face count, volume (within
1e-5) and bounding box (within 0.001 mm) match the native build (tests/web/test_browser.py).

**Why accepted:** it is far below LK-012's 0.02 mm, and parity with CadQuery (LK-040) is measured
natively, where positions are exact.
