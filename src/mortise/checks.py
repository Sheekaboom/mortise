"""Design checks for requirements: exact, on OpenCascade B-rep.

Each check returns a `Check`: truthy when it passes, with a `message` saying what was found.
Combine them with Python's `and` / `or` (the result keeps the deciding check's message), or with
`all_of` / `any_of`. Measurements (`play`, `gap`) return a `Measure`: a number of millimetres
that remembers how it was measured, so comparing it (`play(...) >= 0.05`) gives a `Check` whose
message shows the measurement.

Directions: `X`, `Y`, `Z` and their negatives (`-Y`). The design's front faces −Y and up is +Z,
so `frm=Y` means "goes in from the back".
"""
from __future__ import annotations

import math
from typing import Iterable, Sequence

import cadquery as cq

from . import geom
from .geom import CONTACT_TOL, VOLUME_TOL, Box3, Part, bbox, occ


# ---------------------------------------------------------------- results

class Check:
    """A check's outcome: truthy when it passes; `message` explains."""

    __slots__ = ("ok", "message", "measured")

    def __init__(self, ok: bool, message: str = "", measured: bool = False):
        self.ok = bool(ok)
        self.message = message
        self.measured = measured

    def __bool__(self) -> bool:
        return self.ok

    def __invert__(self) -> "Check":
        return Check(not self.ok, ("not: " + self.message) if self.message else "", self.measured)

    def __repr__(self) -> str:
        return f"Check({'pass' if self.ok else 'fail'}, {self.message!r})"


def all_of(*checks) -> Check:
    """Passes when every check passes; the message is the first failure's."""
    flat = [c for x in checks for c in (x if isinstance(x, (list, tuple)) else [x])]
    for c in flat:
        if not c:
            return c if isinstance(c, Check) else Check(False)
    return Check(True, "; ".join(c.message for c in flat if isinstance(c, Check) and c.message))


def any_of(*checks) -> Check:
    flat = [c for x in checks for c in (x if isinstance(x, (list, tuple)) else [x])]
    for c in flat:
        if c:
            return c if isinstance(c, Check) else Check(True)
    return Check(False, "; ".join(c.message for c in flat if isinstance(c, Check) and c.message))


class Measure(float):
    """Millimetres, with how they were measured. Comparisons return a `Check`."""

    message: str

    def __new__(cls, value: float, message: str):
        m = super().__new__(cls, value)
        m.message = message
        return m

    def _cmp(self, other, ok: bool, op: str) -> Check:
        return Check(ok, f"{self.message} (needs {op} {_mm(float(other))})", measured=True)

    def __ge__(self, o):  # noqa: D105
        return self._cmp(o, float(self) >= float(o), "≥")

    def __gt__(self, o):
        return self._cmp(o, float(self) > float(o), ">")

    def __le__(self, o):
        return self._cmp(o, float(self) <= float(o), "≤")

    def __lt__(self, o):
        return self._cmp(o, float(self) < float(o), "<")


def _mm(v: float) -> str:
    if math.isinf(v):
        return "∞"
    s = f"{v:.3f}".rstrip("0").rstrip(".")
    return f"{s if s not in ('-0', '') else '0'} mm"


def _pt(p: Sequence[float]) -> str:
    return "(" + ", ".join(f"{c:.1f}" for c in p) + ")"


# ---------------------------------------------------------------- directions

class Direction(tuple):
    """A unit direction. `X`, `Y`, `Z` and `-X`, `-Y`, `-Z`; any other via `direction(x, y, z)`."""

    def __new__(cls, x: float, y: float, z: float):
        n = math.sqrt(x * x + y * y + z * z)
        if n == 0:
            raise ValueError("a direction can't be zero")
        return super().__new__(cls, (x / n, y / n, z / n))

    def __neg__(self) -> "Direction":
        return Direction(-self[0], -self[1], -self[2])

    @property
    def label(self) -> str:
        names = {(1, 0, 0): "+X (to the right)", (-1, 0, 0): "−X (to the left)",
                 (0, 1, 0): "+Y (out the back)", (0, -1, 0): "−Y (out the front)",
                 (0, 0, 1): "+Z (up)", (0, 0, -1): "−Z (down)"}
        key = tuple(round(c) if abs(abs(c) - 1) < 1e-9 or abs(c) < 1e-9 else None for c in self)
        return names.get(key, "(" + ", ".join(f"{c:.2f}" for c in self) + ")")  # type: ignore[arg-type]


X, Y, Z = Direction(1, 0, 0), Direction(0, 1, 0), Direction(0, 0, 1)
ALL_DIRECTIONS = (X, -X, Y, -Y, Z, -Z)


def direction(x: float, y: float, z: float) -> Direction:
    return Direction(x, y, z)


def _dir(d) -> Direction:
    if isinstance(d, Direction):
        return d
    if isinstance(d, str):
        s = d.strip().upper()
        sign = -1 if s.startswith("-") else 1
        axis = s.lstrip("+-")
        v = {"X": X, "Y": Y, "Z": Z}.get(axis)
        if v is None:
            raise ValueError(f"unknown direction {d!r}: use X, Y, Z, -X, …")
        return v if sign > 0 else -v
    return Direction(*d)


# ---------------------------------------------------------------- shapes for requirements

def box(x: Sequence[float], y: Sequence[float], z: Sequence[float], name: str = "box") -> Part:
    """A box from bounds, `box((x0, x1), (y0, y1), (z0, z1))`: a fixture or a region."""
    s = (cq.Workplane("XY").box(x[1] - x[0], y[1] - y[0], z[1] - z[0], centered=False)
         .translate((x[0], y[0], z[0])))
    return Part(name, occ(s))


def part(shape, name: str) -> Part:
    """Name a shape (a fixture made with CadQuery) so messages can refer to it."""
    return Part(name, occ(shape))


def world_box(x) -> Box3:
    """The bounding box of a part or list of parts: `.min`, `.max`, `.size`, `.center` (x, y, z)."""
    return bbox(x)


RACK_U = 44.45
RACK_STANDARDS = {
    "10in": {"panel_width": 254.0, "hole_spacing": 236.5, "opening": 222.25},
    "19in": {"panel_width": 482.6, "hole_spacing": 465.1, "opening": 450.0},
}


def rack_space(units: int = 1, standard: str = "10in", depth: float = 300.0) -> Part:
    """The region a rack slot gives a mount, bottom-centre at the origin, front face at y = 0.

    The full panel width from y = −25 to y = 6 mm (the panel and its ears in front of the rails),
    and the opening between the rails from y = 0 to `depth`.
    """
    s = RACK_STANDARDS[standard]
    h = units * RACK_U
    w, o = s["panel_width"], s["opening"]
    front = cq.Workplane("XY").box(w, 31.0, h, centered=False).translate((-w / 2, -25.0, 0))
    body = cq.Workplane("XY").box(o, depth, h, centered=False).translate((-o / 2, 0, 0))
    return Part(f"{units}U {standard} rack space", occ(front.union(body)))


# ---------------------------------------------------------------- checks

def matches(x, fixture, tol: float = 0.1, volume_tol: float = 0.005) -> Check:
    """`x` is the fixture's size (each axis within `tol` mm) and volume (within `volume_tol`).

    Proves a stand-in is the real object's size without needing the design's coordinates. It may
    be moved, not rotated.
    """
    a, b = bbox(x), bbox(fixture)
    sa, sb = a.size, b.size
    fmt = lambda s: " × ".join(f"{v:.2f}".rstrip("0").rstrip(".") for v in s) + " mm"  # noqa: E731
    if any(abs(p - q) > tol for p, q in zip(sa, sb)):
        return Check(False, f"`{geom.name_of(x)}` is {fmt(sa)}; `{geom.name_of(fixture)}` is {fmt(sb)} (±{tol} mm)")
    va, vb = geom.volume(occ(x)), geom.volume(occ(fixture))
    if vb > 0 and abs(va - vb) / vb > volume_tol:
        return Check(False, f"`{geom.name_of(x)}` has the size but {va:.0f} mm³ of volume, not {vb:.0f} mm³")
    return Check(True, f"`{geom.name_of(x)}` is {fmt(sa)}, like `{geom.name_of(fixture)}`")


def inside(x, region) -> Check:
    """All of `x` (a part or a list of parts) is inside `region` (to 0.001 mm³)."""
    rs = occ(region)
    rb = bbox(rs)
    for it in _items(x):
        for sol in geom.solids(it.shape) or [it.shape]:
            out = geom.cut_volume(sol, rs)
            if out <= VOLUME_TOL:
                continue
            from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
            from OCP.BRepGProp import BRepGProp
            from OCP.GProp import GProp_GProps
            op = BRepAlgoAPI_Cut(sol, rs)
            op.Build()
            p = GProp_GProps()
            BRepGProp.VolumeProperties_s(op.Shape(), p)
            c = p.CentreOfMass()
            ob = bbox(sol)
            worst = max(max(rb.min[i] - ob.min[i], ob.max[i] - rb.max[i]) for i in range(3))
            far = f"{worst:.2f} mm" if worst > 0.005 else "partly"
            return Check(False, f"`{it.name}` is {far} outside `{geom.name_of(region)}` ({out:.1f} mm³) at "
                                f"{_pt((c.X(), c.Y(), c.Z()))}")
    names = ", ".join(f"`{i.name}`" for i in _items(x))
    return Check(True, f"{names} inside `{geom.name_of(region)}`")


def _items(xs) -> list[Part]:
    if isinstance(xs, (list, tuple)):
        out = []
        for i, x in enumerate(xs):
            out += _items(x) if isinstance(x, (list, tuple)) else [x if isinstance(x, Part) else Part(f"shape {i + 1}", occ(x))]
        return out
    return [xs if isinstance(xs, Part) else Part("shape", occ(xs))]


def interferes(a, b) -> Check:
    """`a` and `b` overlap (share volume). Touching isn't overlapping. Use `clear` for the opposite."""
    sa, sb = occ(a), occ(b)
    v = geom.common_volume(sa, sb)
    if v > VOLUME_TOL:
        return Check(True, f"`{geom.name_of(a)}` and `{geom.name_of(b)}` overlap by {v:.1f} mm³ at "
                           f"{_pt(geom.overlap_point(sa, sb))}")
    return Check(False, f"`{geom.name_of(a)}` and `{geom.name_of(b)}` don't overlap")


def clear(a, *others) -> Check:
    """`a` overlaps none of `others` (parts or lists of parts). Touching is fine."""
    for o in _items(list(others)):
        c = interferes(a, o)
        if c:
            return Check(False, c.message)
    return Check(True, f"`{geom.name_of(a)}` overlaps nothing")


def touches(a, b, tol: float = 0.01) -> Check:
    """`a` and `b` touch (within `tol` mm) without overlapping."""
    sa, sb = occ(a), occ(b)
    v = geom.common_volume(sa, sb)
    if v > VOLUME_TOL:
        return Check(False, f"`{geom.name_of(a)}` and `{geom.name_of(b)}` overlap by {v:.1f} mm³")
    d, p = geom.distance(sa, sb)
    if d > tol:
        return Check(False, f"`{geom.name_of(a)}` is {_mm(d)} from `{geom.name_of(b)}` at {_pt(p)}")
    return Check(True, f"`{geom.name_of(a)}` touches `{geom.name_of(b)}`")


def gap(a, b) -> Measure:
    """The shortest distance between `a` and `b` (0 when they touch or overlap)."""
    d, p = geom.distance(occ(a), occ(b))
    return Measure(d, f"`{geom.name_of(a)}` is {_mm(d)} from `{geom.name_of(b)}` at {_pt(p)}")


def _already(item: Part, obstacles: list[Part]) -> Check | None:
    for o in obstacles:
        v = geom.common_volume(item.shape, o.shape)
        if v > VOLUME_TOL:
            return Check(False, f"`{item.name}` already overlaps `{o.name}` ({v:.1f} mm³ of shared volume) at "
                                f"{_pt(geom.overlap_point(item.shape, o.shape))}, so it can't be shown to move or "
                                f"be held; fix the overlap first")
    return None


def _project(b: Box3, d: Direction) -> tuple[float, float]:
    """The box's extent along `d`: (lowest, highest) value of p·d over its corners."""
    lo = sum(min(b.min[i] * d[i], b.max[i] * d[i]) for i in range(3))
    hi = sum(max(b.min[i] * d[i], b.max[i] * d[i]) for i in range(3))
    return lo, hi


def insertable(item, into, frm=Y) -> Check:
    """`item` slides straight out along `frm` past everything in `into` without hitting it.

    `frm=Y` means it goes in from the back (+Y) and comes out the same way.
    """
    it = _items(item)[0]
    obstacles = _items(into)
    d = _dir(frm)
    if (c := _already(it, obstacles)) is not None:
        return c
    lo_item, _ = _project(bbox(it.shape), d)
    worst: tuple[float, Part] | None = None
    for o in obstacles:
        _, hi_o = _project(bbox(o.shape), d)
        clear_at = max(hi_o - lo_item + 1.0, 1.0)
        if geom.swept_overlap(*_sweep_args(it.shape, d, clear_at, o.shape)) <= VOLUME_TOL:
            continue
        t = geom.free_travel(it.shape, d, o.shape, clear_at)
        if worst is None or t < worst[0]:
            worst = (t, o)
    if worst is not None:
        t, o = worst
        how = "right against it" if t < 0.01 else f"after {_mm(round(t, 2))}"
        return Check(False, f"`{it.name}` is blocked by `{o.name}` {how}, moving {d.label}")
    return Check(True, f"`{it.name}` slides out {d.label} without hitting anything")


def _sweep_args(item, d, t, obstacle):
    # Sweep whichever has fewer faces; moving the obstacle the other way is the same test.
    if geom.face_count(obstacle) < geom.face_count(item):
        return obstacle, (-d[0], -d[1], -d[2]), t, item
    return item, tuple(d), t, obstacle


def retained(item, by, play: float = 1.0, directions: Iterable = ALL_DIRECTIONS) -> Check:
    """`item` can't move more than `play` mm in any of `directions` before it touches one of `by`."""
    it = _items(item)[0]
    obstacles = _items(by)
    if (c := _already(it, obstacles)) is not None:
        return c
    free = []
    for d in (_dir(x) for x in directions):
        t = play + 0.001
        if not any(geom.swept_overlap(*_sweep_args(it.shape, d, t, o.shape)) > VOLUME_TOL for o in obstacles):
            free.append(d.label)
    if free:
        return Check(False, f"`{it.name}` is free to move more than {_mm(play)} " + ", ".join(free))
    return Check(True, f"`{it.name}` is held within {_mm(play)}")


def play(item, by, direction, up_to: float = 10.0) -> Measure:
    """How far `item` moves along `direction` before it touches one of `by` (`up_to` if nothing).

    Use it for clearance (`play(lid, by=[box], direction=Z) >= 0.1`) and rattle (`<= 1`).
    """
    it = _items(item)[0]
    obstacles = _items(by)
    d = _dir(direction)
    best, who = up_to, None
    for o in obstacles:
        t = geom.free_travel(it.shape, d, o.shape, best)
        if t < best:
            best, who = t, o
    if who is None:
        return Measure(up_to, f"`{it.name}` moves at least {_mm(up_to)} {d.label} without hitting anything")
    return Measure(best, f"`{it.name}` moves {_mm(round(best, 2))} {d.label} before it hits `{who.name}`")
