"""A wall shelf bracket: an L of two plates, four counterbored screw holes and a stiffening rib.

The workbench's starter example. Each keyword parameter of build() shows in Info > Parameters.
"""
import cadquery as cq


def build(width=40.0, wall_height=60.0, shelf_depth=50.0, thickness=5.0, hole=4.5, rib=True):
    wall = cq.Workplane("XY").box(width, thickness, wall_height, centered=(True, False, False))
    shelf = cq.Workplane("XY").box(width, shelf_depth, thickness, centered=(True, False, False))
    bracket = wall.union(shelf)

    # four screw holes through the wall plate, counterbored on the front (the -Y face)
    bracket = (bracket.faces("<Y").workplane(centerOption="CenterOfBoundBox")
               .rarray(width / 2, wall_height / 2, 2, 2)
               .cboreHole(hole, hole * 2, 2.0))

    if rib:   # a triangular gusset in the middle, between the holes
        pts = [(thickness, thickness), (shelf_depth * 0.8, thickness), (thickness, wall_height * 0.8)]
        gusset = cq.Workplane("YZ").polyline(pts).close().extrude(thickness / 2, both=True)
        bracket = bracket.union(gusset)

    return {"bracket": bracket}
