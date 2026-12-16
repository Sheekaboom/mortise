"""A 10-inch rack frame from two 8 ft 2x4s, built around a pair of flanged steel rack rails.

Port of Tenon's examples/wood-10in-rack-6u.tenon to CadQuery with mortise.stock.

- Rails: Gator Rackworks GRW-RACKRAIL-06U style (flanged steel angle, 1-3/4 in per U, 10-32 tapped).
  The 1-1/2 in flange screws to the inner face of each front post; the 0.6 in face, with the holes,
  sits at the post's front edge and faces forward.
- The two sides are ladders (two posts and two stretchers), joined by two back and two front
  crosspieces. The rear posts and back crosspieces lie flat against the wall (1-1/2 in deep). The
  front posts show only their 1-1/2 in edge, so the front is as narrow as it can be; the front
  stays open so gear slides in between the rails.

Coordinates: mm, Z up, front is -Y, the floor is z = 0, centred left-right and front-back.

    mortise cutlist examples/wood_rack_10in/wood_rack_10in.py            # the cut list
    mortise test examples/wood_rack_10in                                 # the requirements
    mortise instructions examples/wood_rack_10in/wood_rack_10in.py -o rack.pdf   # how to build it
"""
import cadquery as cq

from mortise.stock import Stock, ft, inch, lumber, section

RACK_U = 1.75 * inch                 # EIA-310
HOLE_SPACING = 236.5                 # 10-inch rack: hole centre to hole centre, mm
EIA_HOLES = (0.25 * inch, 0.875 * inch, 1.5 * inch)   # hole heights within each U

# What `mortise cutlist` uses unless told otherwise: a 1/8 in blade, 8 ft 2x4s, and 1/2 in squared
# off each board's factory end before the first cut.
CUTLIST = {"kerf": 0.125 * inch, "trim": 0.5 * inch, "buy": [Stock("2x4", 8 * ft)],
           "title": "10-inch wood rack frame"}

# What `mortise instructions` uses: the build order, and what isn't built.
INSTRUCTIONS = {
    "title": "10-inch wood rack frame",
    "skip": ["gear", "screws"],
    "names": {"left_rail": "Rack rail", "right_rail": "Rack rail"},
    "fastener": "#8 x 2-1/2in wood screw",
    "per_joint": 2,
    "steps": [
        ("Build the left side", ["front_left", "rear_left", "left_low", "left_high"]),
        ("Build the right side", ["front_right", "rear_right", "right_low", "right_high"]),
        ("Join the sides at the back", ["back_low", "back_high"]),
        ("Join the sides at the front", ["front_low", "front_high"]),
        ("Screw in the rack rails", ["left_rail", "right_rail"],
         {"fastener": "#10 x 1-1/4in pan-head wood screw", "per_joint": 4, "screw_to": ["front_left", "front_right"]}),
    ],
}


def rack_rail(length, flange_depth=1.5 * inch, face_width=0.6 * inch, steel_t=3.0, hole_offset=7.9,
              hole_d=3.8):
    """The LEFT rail: a 3 mm flange on the outer (-X) side with the face turned inward (+X) at the
    front. Origin at the flange's outer, front, bottom corner. 10-32 tapped holes (3.8 mm tap drill)
    at the EIA heights, `hole_offset` in from the flange's outer surface."""
    flange = cq.Workplane("XY").box(steel_t, flange_depth, length, centered=False)
    face = cq.Workplane("XY").box(face_width, steel_t, length, centered=False)
    rail = flange.union(face)
    for u in range(round(length / RACK_U)):
        for h in EIA_HOLES:
            hole = (cq.Workplane("XZ").workplane(offset=1).center(hole_offset, u * RACK_U + h)
                    .circle(hole_d / 2).extrude(-(steel_t + 2)))
            rail = rail.cut(hole)
    return rail


def build(rack_units=6, depth=14 * inch, hole_offset=7.9, face_width=0.6 * inch, play=0.125 * inch,
          gear_width=8.7 * inch, gear_depth=10 * inch):
    """The frame, its rails, and stand-ins for the gear it holds and the screws in the rail holes.

    rack_units   rails' height in U (1-3/4 in each)
    depth        front to back, mm
    hole_offset  rail hole centre to the flange's outer surface: measure your rail
    play         slack between the rails' top and the upper front crosspiece
    gear_width, gear_depth   the widest and deepest 10-inch gear body it must take (stand-in)
    """
    s = section("2x4")
    T, W = s.thickness, s.width                     # 1-1/2 and 3-1/2 in
    rail_length = rack_units * RACK_U
    gap = HOLE_SPACING + 2 * hole_offset            # between the front posts' inner faces
    outer = gap + 2 * T                             # overall width
    post_length = rail_length + play + 2 * T        # two flat crosspieces, the rail and its play

    # Front posts: on end, 3-1/2 in front to back, so the front shows only their 1-1/2 in edge.
    front_y = -depth / 2
    front = lumber("2x4", post_length, label="Front post").orient(length="Z", width="Y")
    front_left = front.place(bottom=0, right=-gap / 2, front=front_y)
    front_right = front.place(bottom=0, left=gap / 2, front=front_y)

    # Rear posts: on end, 3-1/2 in face flat to the wall, outer edges flush with the front posts.
    rear = lumber("2x4", post_length, label="Rear post").orient(length="Z", width="X")
    rear_left = rear.place(bottom=0, left=-outer / 2, back=depth / 2)
    rear_right = rear.place(bottom=0, right=outer / 2, back=depth / 2)

    # Side stretchers: on edge, front to back, flush with the posts' outer faces, tops and bottoms;
    # they butt the back of a front post and the front of a rear post.
    stretcher = lumber("2x4", depth - W - T, label="Side stretcher").orient(length="Y", width="Z")
    sy = front_left.box.back
    left_low = stretcher.place(bottom=0, left=-outer / 2, front=sy)
    left_high = stretcher.place(top=post_length, left=-outer / 2, front=sy)
    right_low = stretcher.place(bottom=0, right=outer / 2, front=sy)
    right_high = stretcher.place(top=post_length, right=outer / 2, front=sy)

    # Back crosspieces: on edge between the rear posts, flat to the wall.
    back = lumber("2x4", outer - 2 * W, label="Back crosspiece").orient(length="X", width="Z")
    back_low = back.place(bottom=0, x=0, back=depth / 2)
    back_high = back.place(top=post_length, x=0, back=depth / 2)

    # Front crosspieces: flat between the front posts, flush with their fronts. The rails run from
    # the top of the lower one to just under the upper one.
    fx = lumber("2x4", gap, label="Front crosspiece")          # already flat: length X, width Y
    front_low = fx.place(bottom=0, x=0, front=front_y)
    front_high = fx.place(top=post_length, x=0, front=front_y)

    # Rails: flange against each front post's inner face, resting on the lower front crosspiece.
    rail = rack_rail(rail_length, face_width=face_width, hole_offset=hole_offset)
    left_rail = rail.translate((-gap / 2, front_y, T))
    right_rail = rail.mirror("YZ").translate((gap / 2, front_y, T))

    # Stand-ins: the screws in the bottom holes, and the gear body, installed behind the rail faces.
    def screw(x):
        return (cq.Workplane("XZ").workplane(offset=-front_y).center(x, T + EIA_HOLES[0])
                .circle(1.9).extrude(-9.5))     # 10-32 x 3/8 in, from the rail's front face backward
    screws = [screw(-gap / 2 + hole_offset), screw(gap / 2 - hole_offset)]
    gear_h = rail_length - 0.8                  # EIA: 1/32 in less than the U height
    gear = (cq.Workplane("XY").box(gear_width, gear_depth, gear_h, centered=False)
            .translate((-gear_width / 2, front_y + 3.0, T + 0.4)))

    return {
        "front_left": front_left, "front_right": front_right, "rear_left": rear_left, "rear_right": rear_right,
        "left_low": left_low, "left_high": left_high, "right_low": right_low, "right_high": right_high,
        "back_low": back_low, "back_high": back_high, "front_low": front_low, "front_high": front_high,
        "left_rail": left_rail, "right_rail": right_rail, "screws": screws, "gear": gear,
    }

