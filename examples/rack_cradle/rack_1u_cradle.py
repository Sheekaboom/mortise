"""The M720q 1U rack cradle (spec/examples/rack_1u_cradle.tenon), ported to CadQuery.

The reference answer for the CadQuery arm of the comparison (AI-044). Same geometry and the same
interface as the Tenon design:

    rack_mount(keystone="right", vents=True) -> {
        "left", "right", "bar",   # printed parts, in print orientation (z up), mm
        "computer",               # stand-in: where the M720q sits
        "jack",                   # stand-in: the keystone jack's body (only if keystone != "none")
        "joint_fasteners",        # list: stand-ins for screws joining the halves directly
    }

Frame: x to the right seen from the front, y from the front face (y = 0) to the back, z up from
the bottom of the panel (z = 0).
"""
import cadquery as cq

# ---- Lenovo M720q Tiny (datasheet) ----
PC_X, PC_Y, PC_Z = 179.0, 183.0, 34.5

# ---- rack (EIA-310, 10-inch) ----
RACK_U = 44.45
PANEL_GAP = 0.79
H = RACK_U - PANEL_GAP                  # 43.66 mm panel height
PANEL_W, HOLE_SPACING, OPENING = 254.0, 236.5, 222.25
HOLE_Z = [6.35, 22.225, 38.1]

# ---- cradle ----
PLATE_T, FLOOR_T, WALL_T = 4.0, 5.0, 3.0
PLAY = 0.6
LIP_W, TAB_W, TAB_H, REAR = 2.5, 7.0, 5.0, 16.0
XI = PC_X / 2 + PLAY
XO = XI + WALL_T
Z_FLOOR = FLOOR_T
Z_LIP = Z_FLOOR + PC_Z + PLAY
Y_PC = (PLATE_T, PLATE_T + PC_Y)
Y_BACK = Y_PC[1] + PLAY
Y_END = Y_BACK + REAR

# ---- dovetails ----
DT_ROOT, DT_TIP, DT_LEN, DT_PLAY = 3.5, 5.5, 8.0, 0.15
DT_YS = [24.0, 100.0, 176.0]

# ---- rear bar and screws (M3: 3.4 mm clearance, 6.5 mm counterbore, 4.0 mm insert) ----
BAR_X = (-30.0, 30.0)
BAR_T = 6.0
BAR_Y = (Y_BACK + 1.0, Y_END)
SCREW_XS = [-22.0, -10.0, 10.0, 22.0]

# ---- keystone ----
KS_X = (XO + OPENING / 2) / 2
KS_BODY = 17.0


def box(x, y, z):
    """A box from bounds: box((x0, x1), (y0, y1), (z0, z1))."""
    return (cq.Workplane("XY")
            .box(x[1] - x[0], y[1] - y[0], z[1] - z[0], centered=False)
            .translate((x[0], y[0], z[0])))


def cyl_z(d, z0, z1, x, y):
    return cq.Workplane("XY").circle(d / 2).extrude(z1 - z0).translate((x, y, z0))


def cyl_y(d, y0, y1, x, z):
    return cq.Workplane("XZ").circle(d / 2).extrude(-(y1 - y0)).translate((x, y0, z))


def union(*shapes):
    out = shapes[0]
    for s in shapes[1:]:
        out = out.union(s)
    return out


def mirror_x(s):
    return s.mirror("YZ")


def panel():
    plate = box((-PANEL_W / 2, PANEL_W / 2), (0, PLATE_T), (0, H))
    tools = []
    hd, w = 6.5, 8.0 - 6.5
    for zc in HOLE_Z:
        z = zc - PANEL_GAP / 2
        for x in (-HOLE_SPACING / 2, HOLE_SPACING / 2):
            tools.append(box((x - w / 2, x + w / 2), (-1, PLATE_T + 1), (z - hd / 2, z + hd / 2)))
            tools.append(cyl_y(hd, -1, PLATE_T + 1, x - w / 2, z))
            tools.append(cyl_y(hd, -1, PLATE_T + 1, x + w / 2, z))
    for t in tools:
        plate = plate.cut(t)
    return plate


def dovetail(yc, grow):
    slope = (DT_TIP - DT_ROOT) / DT_LEN
    r = DT_ROOT - slope * 1.0 + grow
    pts = [(-1.0, yc - r), (DT_LEN + grow, yc - DT_TIP - grow),
           (DT_LEN + grow, yc + DT_TIP + grow), (-1.0, yc + r)]
    return (cq.Workplane("XY").polyline(pts).close()
            .extrude(FLOOR_T + 2 * grow).translate((0, 0, -grow)))


def lip():
    pts = [(XI + 0.5, Z_LIP), (XI, Z_LIP), (XI - LIP_W, Z_LIP + LIP_W + 0.05), (XI - LIP_W, H), (XI + 0.5, H)]
    y0, y1 = PLATE_T - 1.0, Y_BACK
    # The XZ workplane's normal is -Y: extrude by -(length) to go +Y from y0.
    return cq.Workplane("XZ").polyline(pts).close().extrude(-(y1 - y0)).translate((0, y0, 0))


def cradle(keystone, vents):
    face = panel()
    floor = box((-XO, XO), (PLATE_T - 1, Y_END), (0, Z_FLOOR))
    wall = box((XI, XO), (PLATE_T - 1, Y_BACK), (0, H))
    tab = box((XI - TAB_W, XI), (0, PLATE_T), (Z_FLOOR, Z_FLOOR + TAB_H))
    right = union(wall, lip(), tab)
    body = union(face, floor, right, mirror_x(right))

    window = box((-XI, XI), (-1, PLATE_T + 1), (Z_FLOOR, H + 1))
    inserts = [cyl_z(4.0, Z_FLOOR + 0.5 - 4.0, Z_FLOOR + 0.5, x, (BAR_Y[0] + BAR_Y[1]) / 2) for x in SCREW_XS]
    cut = body.cut(window)
    for i in inserts:
        cut = cut.cut(i)
    cut = cut.union(tab).union(mirror_x(tab))
    if not vents and keystone == "none":
        return cut

    out = cut
    if vents:
        side = [box((XI - 1, XO + 1), (PLATE_T + 16 + i * 14, PLATE_T + 16 + i * 14 + 6), (Z_FLOOR + 6, Z_LIP - 6))
                for i in range(12)]
        floor_v = [box((x, x + 6), (34 + y, 90 + y), (-1, Z_FLOOR + 1))
                   for x in (14, 26, 38, 50, 62) for y in (0, 76)]
        for v in side + floor_v:
            out = out.cut(v).cut(mirror_x(v))
    if keystone == "none":
        return out
    x = -KS_X if keystone == "left" else KS_X
    zc = H / 2
    opening = box((x - 14.9 / 2, x + 14.9 / 2), (0, 3.0), (zc - 9.8, zc + 9.8))
    pocket = box((x - 8.5, x + 8.5), (2.0, 32.0), (zc - 11, zc + 11))
    notch = box((x - KS_BODY / 2, x + KS_BODY / 2), (2.0, PLATE_T + 1), (zc, H + 1))
    return out.cut(opening).cut(pocket).cut(notch)


def half(side, keystone, vents):
    full = cradle(keystone, vents)
    if side == "left":
        h = full.intersect(box((-200, 0), (-1, Y_END + 1), (-1, H + 1)))
        for y in DT_YS:
            h = h.union(dovetail(y, 0.0))
        return h
    h = full.intersect(box((0, 200), (-1, Y_END + 1), (-1, H + 1)))
    for y in DT_YS:
        h = h.cut(dovetail(y, DT_PLAY))
    return h


def rear_bar():
    b = box(BAR_X, BAR_Y, (Z_FLOOR, Z_FLOOR + BAR_T))
    top = Z_FLOOR + BAR_T + 0.5
    ym = (BAR_Y[0] + BAR_Y[1]) / 2
    for x in SCREW_XS:
        b = b.cut(cyl_z(3.4, top - (BAR_T + 1), top, x, ym)).cut(cyl_z(6.5, top - 3.8, top, x, ym))
    return b


def rack_mount(keystone="right", vents=True):
    parts = {
        "left": half("left", keystone, vents),
        "right": half("right", keystone, vents),
        "bar": rear_bar(),
        "computer": box((-PC_X / 2, PC_X / 2), Y_PC, (Z_FLOOR, Z_FLOOR + PC_Z)),
        # The dovetails join the halves; the bar's screws join the bar to each half.
        "joint_fasteners": [],
    }
    if keystone != "none":
        x = -KS_X if keystone == "left" else KS_X
        parts["jack"] = box((x - KS_BODY / 2, x + KS_BODY / 2), (2, 32), (H / 2 - 11, H / 2 + 11))
    return parts
