"""Members cut from stock: lumber, steel and aluminium lengths, and panels cut from sheets.

A member is created in its own frame, centred on the origin: length along X (the `start` end at
-X, the `end` end at +X), the profile's width along Y (front = -Y, back = +Y) and its thickness
along Z (bottom = -Z, top = +Z). Shop operations (miter, notch, drill, ...) are given in that frame,
so they mean the same thing wherever the member is placed, and each one is recorded for the cut list.

    post = lumber("2x4", 13.625 * inch, label="Front post")      # a 2x4, 13-5/8in long
    post = post.notch(at=2 * inch, width=1.5 * inch, depth=0.75 * inch, face="front")
    post = post.orient(length="Z", width="Y").place(bottom=0, left=-150, front=-180)
    post.box.top        # world bounds: left/right (x), front/back (y), bottom/top (z), x/y/z centre

Members are values: every method returns a new member. Hand them to mortise like any CadQuery
shape (`build()` returns them in its dict), and to `cutlist(...)` for the cut list.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from functools import cached_property

import cadquery as cq
from OCP.Bnd import Bnd_Box
from OCP.BRepBndLib import BRepBndLib
from OCP.gp import gp_Trsf

from .catalog import Profile, profile as _profile

_IDENTITY = ((1.0, 0.0, 0.0, 0.0), (0.0, 1.0, 0.0, 0.0), (0.0, 0.0, 1.0, 0.0))
_BIG = 1.0e4

_AXES = {"x": (1.0, 0.0, 0.0), "y": (0.0, 1.0, 0.0), "z": (0.0, 0.0, 1.0)}
_LOCAL = {"length": 0, "width": 1, "thickness": 2}


def _vec(d) -> tuple[float, float, float]:
    """A direction from "X", "-Y", "+Z", a mortise Direction or an (x, y, z) tuple."""
    if isinstance(d, str):
        s = d.strip().lower()
        sign = -1.0 if s.startswith("-") else 1.0
        s = s.lstrip("+-")
        if s not in _AXES:
            raise ValueError(f"not a direction: {d!r} (use \"X\", \"-Y\", \"Z\", ...)")
        return tuple(sign * c for c in _AXES[s])  # type: ignore[return-value]
    v = tuple(float(c) for c in d)
    n = math.sqrt(sum(c * c for c in v))
    if len(v) != 3 or n == 0:
        raise ValueError(f"not a direction: {d!r}")
    return tuple(c / n for c in v)  # type: ignore[return-value]


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _dot(a, b):
    return sum(p * q for p, q in zip(a, b))


def _rot_between(a, b):
    """The smallest rotation (3x3, rows) taking unit vector a to b."""
    c = _dot(a, b)
    if c > 1 - 1e-12:
        return ((1, 0, 0), (0, 1, 0), (0, 0, 1))
    if c < -1 + 1e-12:
        # Half turn about an axis perpendicular to a: Z for X/Y, X for Z.
        axis = (0.0, 0.0, 1.0) if abs(a[2]) < 0.9 else (1.0, 0.0, 0.0)
        axis = _cross(_cross(a, axis), a)
        n = math.sqrt(_dot(axis, axis))
        k = tuple(x / n for x in axis)
        return tuple(tuple(2 * k[i] * k[j] - (1 if i == j else 0) for j in range(3)) for i in range(3))
    v = _cross(a, b)
    s = math.sqrt(_dot(v, v))
    k = tuple(x / s for x in v)
    K = ((0, -k[2], k[1]), (k[2], 0, -k[0]), (-k[1], k[0], 0))
    K2 = tuple(tuple(sum(K[i][m] * K[m][j] for m in range(3)) for j in range(3)) for i in range(3))
    return tuple(tuple((1 if i == j else 0) + s * K[i][j] + (1 - c) * K2[i][j] for j in range(3)) for i in range(3))


def _trsf(m) -> gp_Trsf:
    t = gp_Trsf()
    t.SetValues(*m[0], *m[1], *m[2])
    return t


@dataclass(frozen=True)
class Bounds:
    """World bounds of a member: `left`/`right` (x), `front`/`back` (y), `bottom`/`top` (z), centre `x`/`y`/`z`."""

    min: tuple[float, float, float]
    max: tuple[float, float, float]

    left = property(lambda s: s.min[0])
    right = property(lambda s: s.max[0])
    front = property(lambda s: s.min[1])
    back = property(lambda s: s.max[1])
    bottom = property(lambda s: s.min[2])
    top = property(lambda s: s.max[2])
    x = property(lambda s: (s.min[0] + s.max[0]) / 2)
    y = property(lambda s: (s.min[1] + s.max[1]) / 2)
    z = property(lambda s: (s.min[2] + s.max[2]) / 2)

    @property
    def size(self) -> tuple[float, float, float]:
        return tuple(b - a for a, b in zip(self.min, self.max))  # type: ignore[return-value]

    @property
    def center(self) -> tuple[float, float, float]:
        return (self.x, self.y, self.z)


_PLACE = {"left": (0, 0), "right": (0, 1), "front": (1, 0), "back": (1, 1), "bottom": (2, 0), "top": (2, 1),
          "x": (0, None), "y": (1, None), "z": (2, None)}

_FACES = ("top", "bottom", "front", "back")
_ENDS = ("start", "end", "left", "right")


@dataclass(frozen=True, eq=False)
class Member:
    """A length of stock (or a panel of sheet) with its shop operations and its placement."""

    profile: Profile
    length: float
    label: str = ""
    width: float = 0.0                  # across Y: the profile's width, a rip, or a panel's y
    grain: str = "x"                    # panels: "x", "y" or "any" (can rotate on the sheet)
    ops: tuple = ()
    trsf: tuple = _IDENTITY
    color: str | None = None

    # ------------------------------------------------------------ geometry
    @property
    def thickness(self) -> float:
        return self.profile.thickness

    @property
    def is_panel(self) -> bool:
        return self.profile.is_sheet

    @cached_property
    def local(self) -> cq.Shape:
        """The member in its own frame (centred, length along X), with every operation applied."""
        wp = _section(self.profile, self.width, self.length)
        for op in self.ops:
            wp = _apply(self, wp, op)
        s = wp.val()
        if wp.size() > 1 or not isinstance(s, cq.Solid):
            s = cq.Compound.makeCompound([v for v in wp.vals() if isinstance(v, cq.Shape)])
        return s

    @cached_property
    def shape(self) -> cq.Shape:
        """The member where it is placed (a CadQuery shape)."""
        return self.local.moved(cq.Location(_trsf(self.trsf)))

    def workplane(self) -> cq.Workplane:
        return cq.Workplane("XY").add(self.shape)

    def __occ__(self):
        return self.shape.wrapped

    @cached_property
    def box(self) -> Bounds:
        """Tight world bounds: `.left .right .front .back .bottom .top .x .y .z .size`."""
        b = Bnd_Box()
        BRepBndLib.AddOptimal_s(self.shape.wrapped, b, False, False)
        x0, y0, z0, x1, y1, z1 = b.Get()
        return Bounds((x0, y0, z0), (x1, y1, z1))

    @property
    def volume(self) -> float:
        return self.local.Volume()

    @property
    def weight(self) -> float:
        """kg, from the catalog material's density."""
        return self.volume * 1e-9 * self.profile.mat.density

    def __repr__(self) -> str:
        return f"Member({self.profile.id!r}, {self.length:.1f}mm, label={self.label!r})"

    # ------------------------------------------------------------ placement
    def orient(self, length=None, width=None, thickness=None) -> "Member":
        """Turn the member so its length/width/thickness axes point along world directions.

        `orient(length="Z")` stands it up (smallest turn); `orient(length="Z", width="X")` fixes it
        completely. Directions: "X", "-Y", "Z", ... The member's origin stays where it was.
        """
        given = {k: _vec(v) for k, v in (("length", length), ("width", width), ("thickness", thickness))
                 if v is not None}
        if not given:
            raise ValueError("orient() needs length=, width= or thickness=")
        cols: list = [None, None, None]
        for k, v in given.items():
            cols[_LOCAL[k]] = v
        known = [i for i in range(3) if cols[i] is not None]
        if len(known) == 1:
            i = known[0]
            R = _rot_between(_AXES["xyz"[i]], cols[i])
            cols = [tuple(R[r][c] for r in range(3)) for c in range(3)]
        else:
            for a in range(len(known)):
                for b in range(a + 1, len(known)):
                    if abs(_dot(cols[known[a]], cols[known[b]])) > 1e-9:
                        raise ValueError(f"orient(): {', '.join(given)} must point in perpendicular directions")
            if len(known) == 2:
                i, j = known
                k = 3 - i - j
                cols[k] = _cross(cols[i], cols[j]) if (j - i) % 3 == 1 else _cross(cols[j], cols[i])
            elif _dot(_cross(cols[0], cols[1]), cols[2]) < 0:
                raise ValueError("orient(): length, width and thickness would mirror the member; give two of them")
        t = self.trsf
        m = tuple(tuple(cols[c][r] for c in range(3)) + (t[r][3],) for r in range(3))
        return replace(self, trsf=m)

    def place(self, **at) -> "Member":
        """Move the member so its world bounds land where given (mm). One key per axis:

        `left`/`right`/`x` (X), `front`/`back`/`y` (Y; front is -Y), `bottom`/`top`/`z` (Z).
        `post.place(bottom=0, left=other.box.right, front=-depth / 2)` sits it on the floor,
        against `other`, flush with the front.
        """
        bad = sorted(set(at) - set(_PLACE))
        if bad:
            raise TypeError(f"place(): unknown {', '.join(bad)}; use left/right/x, front/back/y, bottom/top/z")
        d = [0.0, 0.0, 0.0]
        seen: dict[int, str] = {}
        b = self.box
        for k, v in at.items():
            ax, side = _PLACE[k]
            if ax in seen:
                raise ValueError(f"place(): {seen[ax]}= and {k}= both set the {'xyz'[ax]} position")
            seen[ax] = k
            cur = b.center[ax] if side is None else (b.min[ax] if side == 0 else b.max[ax])
            d[ax] = float(v) - cur
        return self.move(*d)

    def move(self, x: float = 0.0, y: float = 0.0, z: float = 0.0) -> "Member":
        t = self.trsf
        return replace(self, trsf=tuple(t[r][:3] + (t[r][3] + (x, y, z)[r],) for r in range(3)))

    def rotate(self, axis, degrees: float) -> "Member":
        """Turn about a world axis ("X", "-Z", ...) through the member's bounds centre (for braces)."""
        k = _vec(axis)
        a = math.radians(degrees)
        c, s = math.cos(a), math.sin(a)
        K = ((0, -k[2], k[1]), (k[2], 0, -k[0]), (-k[1], k[0], 0))
        K2 = tuple(tuple(sum(K[i][m] * K[m][j] for m in range(3)) for j in range(3)) for i in range(3))
        R = tuple(tuple((1 if i == j else 0) + s * K[i][j] + (1 - c) * K2[i][j] for j in range(3)) for i in range(3))
        ctr = self.box.center
        t = self.trsf
        rot = tuple(tuple(sum(R[i][m] * t[m][j] for m in range(3)) for j in range(3)) for i in range(3))
        pos = tuple(t[i][3] - ctr[i] for i in range(3))
        pos = tuple(sum(R[i][m] * pos[m] for m in range(3)) + ctr[i] for i in range(3))
        return replace(self, trsf=tuple(rot[r] + (pos[r],) for r in range(3)))

    def named(self, label: str) -> "Member":
        return replace(self, label=label)

    # ------------------------------------------------------------ shop operations
    def _op(self, name: str, **kw) -> "Member":
        return replace(self, ops=self.ops + ((name, tuple(sorted(kw.items()))),))

    def cut_to(self, length: float) -> "Member":
        """The same member at a new length (operations stay measured from the start end)."""
        if length <= 0:
            raise ValueError(f"cut_to(): length must be positive, got {length}")
        return replace(self, length=float(length))

    def miter(self, end: str, angle: float, across: str = "width", long_side: str = "+") -> "Member":
        """An angled end cut. `angle` is degrees from square (45 for a picture-frame corner).

        `across` is the axis the cut slopes across ("width" = Y, "thickness" = Z); `long_side` ("+"
        or "-") is the side of that axis that keeps the full length. The cut list gives long-point
        lengths, and says so.
        """
        _end(end)
        if across not in ("width", "thickness"):
            raise ValueError('miter(): across is "width" or "thickness"')
        if long_side not in ("+", "-"):
            raise ValueError('miter(): long_side is "+" or "-"')
        if not 0 < angle < 89:
            raise ValueError(f"miter(): angle is degrees from square, between 0 and 89; got {angle}")
        return self._op("miter", end=end, angle=float(angle), across=across, long_side=long_side)

    def bevel(self, end: str, angle: float, long_side: str = "+") -> "Member":
        """A miter across the thickness (the end slopes when seen from the side)."""
        return self.miter(end, angle, across="thickness", long_side=long_side)

    def notch(self, at: float, width: float, depth: float, face: str = "top") -> "Member":
        """A rectangular notch right across `face`; its near side is `at` mm from the start end."""
        _face(face)
        return self._op("notch", at=float(at), width=float(width), depth=float(depth), face=face)

    def dado(self, at: float, width: float, depth: float, face: str = "top") -> "Member":
        """A groove across `face` (for a shelf or a crosspiece); `at` is from the start end."""
        _face(face)
        return self._op("dado", at=float(at), width=float(width), depth=float(depth), face=face)

    def rabbet(self, edge: str, width: float, depth: float) -> "Member":
        """A step along the whole length on `edge`: "front_top", "back_top", "front_bottom", "back_bottom".

        `width` is measured across Y (into the face), `depth` down Z from the face.
        """
        if edge not in ("front_top", "back_top", "front_bottom", "back_bottom"):
            raise ValueError('rabbet(): edge is "front_top", "back_top", "front_bottom" or "back_bottom"')
        return self._op("rabbet", edge=edge, width=float(width), depth=float(depth))

    def drill(self, at: float, d: float, face: str = "top", across: float = 0.0, depth="through") -> "Member":
        """A hole into `face`, `at` mm from the start end and `across` mm off the face's centre line.

        For top/bottom faces `across` is along Y (+ toward the back); for front/back along Z (+ up).
        `depth` is mm or "through".
        """
        _face(face)
        if depth != "through" and not (isinstance(depth, (int, float)) and depth > 0):
            raise ValueError('drill(): depth is a positive length in mm or "through"')
        return self._op("drill", at=float(at), d=float(d), face=face, across=float(across),
                        depth=depth if depth == "through" else float(depth))

    def rip(self, width: float) -> "Member":
        """Rip a board (or panel) to a narrower width, kept centred on the original."""
        if self.profile.kind not in ("rect", "sheet"):
            raise ValueError(f"rip(): only boards and panels can be ripped, not {self.profile.kind} stock")
        if not 0 < width <= self.width + 1e-9:
            raise ValueError(f"rip(): width must be more than 0 and at most {self.width:.2f} mm")
        return replace(self, width=float(width), ops=self.ops + (("rip", (("width", float(width)),)),))

    @property
    def mitered(self) -> bool:
        return any(o[0] == "miter" for o in self.ops)


def _end(end: str) -> None:
    if end not in _ENDS:
        raise ValueError('end is "start" (the -X end, also "left") or "end" (the +X end, also "right")')


def _face(face: str) -> None:
    if face not in _FACES:
        raise ValueError('face is "top" (+Z), "bottom" (-Z), "front" (-Y) or "back" (+Y)')


# ------------------------------------------------------------------ building the section

def _section(p: Profile, width: float, length: float) -> cq.Workplane:
    """The profile extruded along X, centred on the origin."""
    w, t = width, p.thickness
    wp = cq.Workplane("YZ")
    k = p.kind
    if k in ("rect", "sheet"):
        s = wp.rect(w, t)
    elif k == "tube":
        s = wp.rect(w, t).rect(w - 2 * p.wall, t - 2 * p.wall)
    elif k == "round_tube":
        s = wp.circle(w / 2).circle(w / 2 - p.wall)
    elif k == "round_bar":
        s = wp.circle(w / 2)
    elif k == "angle":
        a = p.wall
        s = wp.polyline([(-w / 2, -t / 2), (w / 2, -t / 2), (w / 2, -t / 2 + a), (-w / 2 + a, -t / 2 + a),
                         (-w / 2 + a, t / 2), (-w / 2, t / 2)]).close()
    elif k == "channel":
        tw, tf = p.wall, p.flange
        s = wp.polyline([(-w / 2, -t / 2), (w / 2, -t / 2), (w / 2, t / 2), (w / 2 - tf, t / 2),
                         (w / 2 - tf, -t / 2 + tw), (-w / 2 + tf, -t / 2 + tw), (-w / 2 + tf, t / 2),
                         (-w / 2, t / 2)]).close()
    elif k == "tslot":
        return _tslot(p, length)
    else:
        raise ValueError(f"unknown profile kind {k!r}")
    return s.extrude(length / 2, both=True)


def _tslot(p: Profile, length: float) -> cq.Workplane:
    w, h, slot, depth = p.width, p.thickness, p.wall, p.flange
    module = min(w, h)
    body = cq.Workplane("YZ").rect(w, h).extrude(length / 2, both=True)
    cuts = cq.Workplane("YZ")
    nw, nh = max(1, round(w / module)), max(1, round(h / module))
    for i in range(nw):
        yc = -w / 2 + module * (i + 0.5)
        for zc in (h / 2 - depth / 2, -h / 2 + depth / 2):
            cuts = cuts.add(cq.Workplane("YZ").center(yc, zc).rect(slot, depth).extrude(length / 2 + 1, both=True))
        for j in range(nh):
            zc2 = -h / 2 + module * (j + 0.5)
            bore = float(p.source.split("mm bore")[0].rsplit(", ", 1)[-1]) if "mm bore" in p.source else 4.2
            cuts = cuts.add(cq.Workplane("YZ").center(yc, zc2).circle(bore / 2).extrude(length / 2 + 1, both=True))
    for j in range(nh):
        zc = -h / 2 + module * (j + 0.5)
        for yc in (w / 2 - depth / 2, -w / 2 + depth / 2):
            cuts = cuts.add(cq.Workplane("YZ").center(yc, zc).rect(depth, slot).extrude(length / 2 + 1, both=True))
    for c in cuts.vals():
        body = body.cut(cq.Workplane().add(c))
    return body


def _box(x0, x1, y0, y1, z0, z1) -> cq.Workplane:
    return cq.Workplane("XY").box(x1 - x0, y1 - y0, z1 - z0, centered=False).translate((x0, y0, z0))


def _apply(m: Member, wp: cq.Workplane, op) -> cq.Workplane:
    name, kw = op[0], dict(op[1])
    L, w, t = m.length, m.width, m.thickness
    x0 = -L / 2
    if name == "rip":
        return wp                                   # the section is already built at the ripped width
    if name in ("notch", "dado"):
        a, nw, dp, face = kw["at"], kw["width"], kw["depth"], kw["face"]
        if a < -1e-9 or a + nw > L + 1e-9:
            raise ValueError(f"{name} at {a:.1f} mm, {nw:.1f} mm wide, runs off a {L:.1f} mm member")
        xa, xb = x0 + a, x0 + a + nw
        e = 1.0
        cut = {"top": _box(xa, xb, -w / 2 - e, w / 2 + e, t / 2 - dp, t / 2 + e),
               "bottom": _box(xa, xb, -w / 2 - e, w / 2 + e, -t / 2 - e, -t / 2 + dp),
               "front": _box(xa, xb, -w / 2 - e, -w / 2 + dp, -t / 2 - e, t / 2 + e),
               "back": _box(xa, xb, w / 2 - dp, w / 2 + e, -t / 2 - e, t / 2 + e)}[face]
        return wp.cut(cut)
    if name == "rabbet":
        rw, dp, edge = kw["width"], kw["depth"], kw["edge"]
        e = 1.0
        ys = (-w / 2 - e, -w / 2 + rw) if edge.startswith("front") else (w / 2 - rw, w / 2 + e)
        zs = (t / 2 - dp, t / 2 + e) if edge.endswith("top") else (-t / 2 - e, -t / 2 + dp)
        return wp.cut(_box(-L / 2 - e, L / 2 + e, *ys, *zs))
    if name == "drill":
        a, d, face, ac, depth = kw["at"], kw["d"], kw["face"], kw["across"], kw["depth"]
        x = x0 + a
        far = (t if face in ("top", "bottom") else w) + 2.0
        dl = far if depth == "through" else depth
        if face == "top":
            cyl = cq.Workplane("XY").workplane(offset=t / 2 - dl).center(x, ac).circle(d / 2).extrude(dl + 1)
        elif face == "bottom":
            cyl = cq.Workplane("XY").workplane(offset=-t / 2 - 1).center(x, ac).circle(d / 2).extrude(dl + 1)
        elif face == "front":
            cyl = (cq.Workplane("XZ").workplane(offset=w / 2 + 1).center(x, ac).circle(d / 2).extrude(-(dl + 1)))
            cyl = cq.Workplane("XY").add(cyl.val())
        else:
            cyl = (cq.Workplane("XZ").workplane(offset=-w / 2 - 1).center(x, ac).circle(d / 2).extrude(dl + 1))
        return wp.cut(cyl)
    if name == "miter":
        end, ang, across, ls = kw["end"], kw["angle"], kw["across"], kw["long_side"]
        left = end in ("start", "left")
        xe = -L / 2 if left else L / 2
        blade = _box(xe - _BIG, xe, -_BIG / 2, _BIG / 2, -_BIG / 2, _BIG / 2) if left else \
            _box(xe, xe + _BIG, -_BIG / 2, _BIG / 2, -_BIG / 2, _BIG / 2)
        if across == "width":
            pivot = (xe, (w / 2) if ls == "+" else (-w / 2), 0.0)
            sign = {(True, "+"): 1, (True, "-"): -1, (False, "+"): -1, (False, "-"): 1}[(left, ls)]
            axis = (0, 0, 1)
        else:
            pivot = (xe, 0.0, (t / 2) if ls == "+" else (-t / 2))
            sign = {(True, "+"): -1, (True, "-"): 1, (False, "+"): 1, (False, "-"): -1}[(left, ls)]
            axis = (0, 1, 0)
        blade = blade.rotate(pivot, tuple(p + q for p, q in zip(pivot, axis)), sign * ang)
        return wp.cut(blade)
    raise ValueError(f"unknown operation {name!r}")


# ------------------------------------------------------------------ constructors

def lumber(id: str, length: float, label: str = "", color: str | None = None) -> Member:
    """A board: `lumber("2x4", 13.625 * inch, label="Front post")`. Lengths in mm."""
    return stock(id, length, label, color)


def stock(id: str, length: float, label: str = "", color: str | None = None) -> Member:
    """Any linear stock by catalog id: lumber, steel or aluminium (`stock("square_tube_1x1x0.065", 600)`)."""
    p = _profile(id) if isinstance(id, str) else id
    if p.is_sheet:
        raise ValueError(f"{p.id} is sheet stock; use panel({p.id!r}, x=..., y=...)")
    if length <= 0:
        raise ValueError(f"length must be positive, got {length}")
    return Member(p, float(length), label, p.width, "x", (), _IDENTITY, color)


steel = stock
aluminium = stock


def panel(id: str, x: float, y: float, grain: str = "x", label: str = "", color: str | None = None) -> Member:
    """A panel cut from sheet stock, `x` long (along X) by `y` wide (along Y), thickness along Z.

    `grain` is the direction the face grain must run on the panel: "x", "y", or "any" (the cut list
    may turn it on the sheet). Sheets' grain runs along their long side.
    """
    p = _profile(id) if isinstance(id, str) else id
    if not p.is_sheet:
        raise ValueError(f"{p.id} is not sheet stock; use stock({p.id!r}, length)")
    if grain not in ("x", "y", "any"):
        raise ValueError('grain is "x", "y" or "any"')
    return Member(p, float(x), label, float(y), grain, (), _IDENTITY, color)


def section(id: str) -> Profile:
    """The catalog entry: `section("2x4").thickness` is 38.1 mm, `.width` 88.9 mm."""
    return _profile(id)


def members(design) -> list[tuple[str, Member]]:
    """Every stock member in a design (a dict from `build()`, a Variant, a list or one member), with its path."""
    out: list[tuple[str, Member]] = []
    seen: set[int] = set()

    def walk(path: str, v) -> None:
        if isinstance(v, Member):
            if id(v) not in seen:
                seen.add(id(v))
                out.append((path, v))
        elif isinstance(v, dict):
            for k, x in v.items():
                walk(f"{path}.{k}" if path else str(k), x)
        elif isinstance(v, (list, tuple)):
            for i, x in enumerate(v):
                walk(f"{path}[{i}]", x)

    raw = getattr(design, "raw", None)
    walk("", raw if raw is not None else design)
    return out


def assembly(design, name: str = "design") -> cq.Assembly:
    """A CadQuery assembly of a design's members, coloured by material (for STEP export and viewing)."""
    a = cq.Assembly(name=name)
    raw = getattr(design, "raw", None)
    d = raw if raw is not None else design
    items = d.items() if isinstance(d, dict) else enumerate(d if isinstance(d, (list, tuple)) else [d])

    def add(path, v):
        if isinstance(v, Member):
            a.add(v.shape, name=path, color=cq.Color(v.color or v.profile.mat.color))
        elif isinstance(v, (list, tuple)):
            for i, x in enumerate(v):
                add(f"{path}_{i}", x)
        elif isinstance(v, cq.Workplane):
            if v.vals():
                a.add(v, name=path, color=cq.Color("#9aa0a6"))
        elif isinstance(v, cq.Shape):
            a.add(v, name=path, color=cq.Color("#9aa0a6"))

    for k, v in items:
        add(str(k), v)
    return a
