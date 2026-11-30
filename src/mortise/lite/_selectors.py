"""CadQuery's string selectors, for faces, edges and vertices (LK-001 "Selection").

Same grammar and meaning as cadquery/selectors.py: `>Z <Z` (with `[n]`), `>>Z <<Z`, `|Z #Z +Z -Z`,
a bare direction (`Z`), `%TYPE`, named views (`front` ...), vectors `(x,y,z)`, and the operators
`and`, `or`, `exc`/`except`, `not`, with CadQuery's precedence (and > or > exc > not) and parentheses.
Results keep the input order (CadQuery's set-based operators don't promise an order).
"""
from __future__ import annotations

import math
import re
from typing import Sequence

from ._geom import Vector

_TOL = 0.0001
_AXES = {"X": Vector(1, 0, 0), "Y": Vector(0, 1, 0), "Z": Vector(0, 0, 1),
         "XY": Vector(1, 1, 0), "YZ": Vector(0, 1, 1), "XZ": Vector(1, 0, 1)}
_VIEWS = {"front": ("Z", True), "back": ("Z", False), "left": ("X", False), "right": ("X", True),
          "top": ("Y", True), "bottom": ("Y", False)}
_TYPES = {"PLANE", "CYLINDER", "CONE", "SPHERE", "TORUS", "BEZIER", "BSPLINE", "REVOLUTION",
          "EXTRUSION", "OFFSET", "OTHER", "LINE", "CIRCLE", "ELLIPSE", "HYPERBOLA", "PARABOLA"}


def _test_vector(o):
    """A face's normal if planar, an edge's direction if straight; otherwise None (not tested)."""
    if o.ShapeType() == "Face" and o.geomType() == "PLANE":
        return o.normalAt(None)
    if o.ShapeType() == "Edge" and o.geomType() == "LINE":
        return o.tangentAt()
    return None


class _Sel:
    def filter(self, objs: Sequence) -> list:
        return list(objs)


class _Dir(_Sel):
    def __init__(self, v: Vector, test):
        self.v, self.test = v, test

    def filter(self, objs):
        out = []
        for o in objs:
            t = _test_vector(o)
            if t is not None and self.test(self.v, t):
                out.append(o)
        return out


def _parallel(v, t):
    return v.cross(t).Length < _TOL


def _same(v, t):
    return v.getAngle(t) < _TOL


def _perpendicular(v, t):
    return abs(v.getAngle(t) - math.pi / 2) < _TOL


class _Nth(_Sel):
    """Cluster by the centre's projection on `v` (tolerance 0.0001), then take cluster n."""

    def __init__(self, v: Vector, n: int, maximum: bool, parallel_only: bool):
        self.v, self.n, self.maximum, self.parallel_only = v, n, maximum, parallel_only

    def filter(self, objs):
        if self.parallel_only:
            objs = _Dir(self.v, _parallel).filter(objs)
        if not objs:
            raise ValueError("Can not return the Nth element of an empty list")
        keyed = sorted(((o.Center().dot(self.v), i, o) for i, o in enumerate(objs)), key=lambda k: k[0])
        clusters, start = [[]], keyed[0][0]
        for k, i, o in keyed:
            if abs(k - start) <= _TOL:
                clusters[-1].append((i, o))
            else:
                clusters.append([(i, o)])
                start = k
        if not self.maximum:
            clusters.reverse()
        try:
            chosen = clusters[self.n]
        except IndexError:
            raise IndexError(f"Attempted to access index {self.n} of a list with length {len(clusters)}") from None
        return [o for _, o in sorted(chosen, key=lambda x: x[0])]


class _Type(_Sel):
    def __init__(self, name: str):
        self.name = name.upper()

    def filter(self, objs):
        return [o for o in objs if o.geomType() == self.name]


class _And(_Sel):
    def __init__(self, a, b):
        self.a, self.b = a, b

    def filter(self, objs):
        right = {id(o) for o in self.b.filter(objs)}
        return [o for o in self.a.filter(objs) if id(o) in right]


class _Or(_Sel):
    def __init__(self, a, b):
        self.a, self.b = a, b

    def filter(self, objs):
        chosen = {id(o) for o in self.a.filter(objs)} | {id(o) for o in self.b.filter(objs)}
        return [o for o in objs if id(o) in chosen]


class _Exc(_Sel):
    def __init__(self, a, b):
        self.a, self.b = a, b

    def filter(self, objs):
        drop = {id(o) for o in self.b.filter(objs)}
        return [o for o in self.a.filter(objs) if id(o) not in drop]


class _Not(_Sel):
    def __init__(self, a):
        self.a = a

    def filter(self, objs):
        drop = {id(o) for o in self.a.filter(objs)}
        return [o for o in objs if id(o) not in drop]


_NUM = r"[+-]?\d+(?:\.\d*)?"
_VEC = rf"\(\s*({_NUM})\s*,\s*({_NUM})\s*,\s*({_NUM})\s*\)"
_DIR = rf"(?:{_VEC}|XY|XZ|YZ|X|Y|Z)"
_TOKEN = re.compile(
    rf"\s*(?:(?P<kw>and|or|not|exc|except)\b"
    rf"|(?P<type>%\s*[A-Za-z]+)"
    rf"|(?P<nth>(?:>>|<<|>|<)\s*{_DIR}(?:\s*\[\s*-?\d+\s*\])?)"
    rf"|(?P<other>[|#+\-]\s*{_DIR})"
    rf"|(?P<view>front|back|left|right|top|bottom)\b"
    rf"|(?P<dir>{_DIR})"
    rf"|(?P<lp>\()|(?P<rp>\)))"
)


def _direction(text: str) -> Vector:
    text = text.strip()
    m = re.fullmatch(_VEC, text)
    if m:
        return Vector(float(m.group(1)), float(m.group(2)), float(m.group(3)))
    return Vector(_AXES[text])


def _atom(kind: str, text: str) -> _Sel:
    text = text.strip()
    if kind == "type":
        name = text[1:].strip().upper()
        if name not in _TYPES:
            raise ValueError(f"Unknown type in selector: {text!r}")
        return _Type(name)
    if kind == "nth":
        m = re.fullmatch(rf"(>>|<<|>|<)\s*({_DIR})(?:\s*\[\s*(-?\d+)\s*\])?", text)
        op, d, idx = m.group(1), m.group(2), m.group(6)
        v = _direction(d)
        maximum = op in (">", ">>")
        if op in (">", "<"):
            return _Nth(v, int(idx), maximum, True) if idx is not None else _Nth(v, -1, maximum, False)
        return _Nth(v, int(idx) if idx is not None else -1, maximum, False)
    if kind == "other":
        op, d = text[0], text[1:]
        v = _direction(d)
        return {"|": _Dir(v, _parallel), "#": _Dir(v, _perpendicular), "+": _Dir(v, _same),
                "-": _Dir(v * -1.0, _same)}[op]
    if kind == "view":
        axis, maximum = _VIEWS[text]
        return _Nth(_AXES[axis], -1, maximum, False)
    if kind == "dir":
        return _Dir(_direction(text), _same)
    raise ValueError(text)


def _tokens(s: str) -> list[tuple[str, str]]:
    out, pos = [], 0
    s = s.rstrip()
    while pos < len(s):
        m = _TOKEN.match(s, pos)
        if not m or m.end() == pos:
            raise ValueError(f"Can't parse selector {s!r} at {s[pos:]!r}")
        kind = m.lastgroup
        out.append((kind, m.group(kind)))
        pos = m.end()
    return out


class _Parser:
    def __init__(self, toks):
        self.t, self.i = toks, 0

    def peek(self):
        return self.t[self.i] if self.i < len(self.t) else (None, None)

    def take(self):
        tok = self.peek()
        self.i += 1
        return tok

    def expr(self):                       # not (loosest)
        k, v = self.peek()
        if k == "kw" and v == "not":
            self.take()
            return _Not(self.expr())
        return self.exc()

    def exc(self):
        left = self.or_()
        while self.peek()[0] == "kw" and self.peek()[1] in ("exc", "except"):
            self.take()
            left = _Exc(left, self.or_())
        return left

    def or_(self):
        left = self.and_()
        while self.peek() == ("kw", "or"):
            self.take()
            left = _Or(left, self.and_())
        return left

    def and_(self):
        left = self.base()
        while self.peek() == ("kw", "and"):
            self.take()
            left = _And(left, self.base())
        return left

    def base(self):
        k, v = self.take()
        if k == "lp":
            e = self.expr()
            if self.take()[0] != "rp":
                raise ValueError("Missing ')' in selector")
            return e
        if k in ("type", "nth", "other", "view", "dir"):
            return _atom(k, v)
        raise ValueError(f"Unexpected {v!r} in selector")


def parse(selector: str) -> _Sel:
    p = _Parser(_tokens(selector))
    e = p.expr()
    if p.i != len(p.t):
        raise ValueError(f"Unexpected {p.t[p.i][1]!r} in selector {selector!r}")
    return e
