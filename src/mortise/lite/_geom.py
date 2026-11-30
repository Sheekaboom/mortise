"""Vectors, affine matrices, planes, locations and bounding boxes for the Lite kernel.

Pure Python (no NumPy, LK-060). Conventions follow CadQuery 2.x exactly (LK-011): the named planes,
`Plane(origin, xDir=None, normal)` choosing xDir as OpenCascade's gp_Ax3 does, `Plane.rotated`
composing its rotations as CadQuery does, and `Location` composition.
"""
from __future__ import annotations

import math
from typing import Iterable, Sequence

_EPS = 1e-12


class Vector:
    """A 3D vector, as cadquery.Vector (the parts the Lite kernel supports)."""

    __slots__ = ("x", "y", "z")

    def __init__(self, *args):
        if len(args) == 0:
            x = y = z = 0.0
        elif len(args) == 1:
            a = args[0]
            if isinstance(a, Vector):
                x, y, z = a.x, a.y, a.z
            else:
                t = tuple(a)
                if len(t) == 2:
                    x, y, z = t[0], t[1], 0.0
                elif len(t) == 3:
                    x, y, z = t
                else:
                    raise TypeError(f"Expected 2 or 3 coordinates, got {t!r}")
        elif len(args) == 2:
            x, y, z = args[0], args[1], 0.0
        elif len(args) == 3:
            x, y, z = args
        else:
            raise TypeError(f"Expected 0 to 3 arguments, got {len(args)}")
        self.x, self.y, self.z = float(x), float(y), float(z)

    # --- cadquery.Vector API ---
    def toTuple(self) -> tuple[float, float, float]:
        return (self.x, self.y, self.z)

    @property
    def Length(self) -> float:
        return math.sqrt(self.x * self.x + self.y * self.y + self.z * self.z)

    def add(self, v) -> "Vector":
        v = Vector(v)
        return Vector(self.x + v.x, self.y + v.y, self.z + v.z)

    def sub(self, v) -> "Vector":
        v = Vector(v)
        return Vector(self.x - v.x, self.y - v.y, self.z - v.z)

    def multiply(self, s: float) -> "Vector":
        return Vector(self.x * s, self.y * s, self.z * s)

    def dot(self, v) -> float:
        v = Vector(v)
        return self.x * v.x + self.y * v.y + self.z * v.z

    def cross(self, v) -> "Vector":
        v = Vector(v)
        return Vector(self.y * v.z - self.z * v.y, self.z * v.x - self.x * v.z, self.x * v.y - self.y * v.x)

    def normalized(self) -> "Vector":
        n = self.Length
        if n < _EPS:
            raise ValueError("Cannot normalize a null vector")
        return self.multiply(1.0 / n)

    def Center(self) -> "Vector":
        return Vector(self)

    def getAngle(self, v) -> float:
        v = Vector(v)
        c = self.dot(v) / (self.Length * v.Length)
        return math.acos(max(-1.0, min(1.0, c)))

    def projectToPlane(self, plane: "Plane") -> "Vector":
        n = plane.zDir
        d = self.sub(plane.origin).dot(n)
        return self.sub(n.multiply(d))

    def transform(self, m: "Matrix") -> "Vector":
        return m.apply(self)

    __add__ = add
    __sub__ = sub

    def __mul__(self, s: float) -> "Vector":
        return self.multiply(s)

    __rmul__ = __mul__

    def __truediv__(self, s: float) -> "Vector":
        return self.multiply(1.0 / s)

    def __neg__(self) -> "Vector":
        return self.multiply(-1.0)

    def __abs__(self) -> float:
        return self.Length

    def __iter__(self):
        return iter((self.x, self.y, self.z))

    def __eq__(self, other) -> bool:
        if not isinstance(other, Vector):
            return NotImplemented
        return (self - other).Length < 1e-7

    def __hash__(self):
        return hash((round(self.x, 7), round(self.y, 7), round(self.z, 7)))

    def __repr__(self) -> str:
        return f"Vector: ({self.x}, {self.y}, {self.z})"


class Matrix:
    """An affine transform: rows of a 3x4 matrix [R | t]. Applies to points as R p + t."""

    __slots__ = ("m",)

    def __init__(self, rows: Sequence[Sequence[float]] | None = None):
        if rows is None:
            rows = ((1, 0, 0, 0), (0, 1, 0, 0), (0, 0, 1, 0))
        self.m = tuple(tuple(float(v) for v in r) for r in rows)

    @staticmethod
    def translation(v) -> "Matrix":
        v = Vector(v)
        return Matrix(((1, 0, 0, v.x), (0, 1, 0, v.y), (0, 0, 1, v.z)))

    @staticmethod
    def rotation(axis, angle_rad: float, center=(0, 0, 0)) -> "Matrix":
        """Right-handed rotation by `angle_rad` about the line through `center` along `axis`."""
        a = Vector(axis).normalized()
        c, s = math.cos(angle_rad), math.sin(angle_rad)
        t = 1 - c
        x, y, z = a.x, a.y, a.z
        r = (
            (t * x * x + c, t * x * y - s * z, t * x * z + s * y),
            (t * x * y + s * z, t * y * y + c, t * y * z - s * x),
            (t * x * z - s * y, t * y * z + s * x, t * z * z + c),
        )
        p = Vector(center)
        rp = Vector(*(r[i][0] * p.x + r[i][1] * p.y + r[i][2] * p.z for i in range(3)))
        tr = p - rp
        return Matrix(tuple((r[i][0], r[i][1], r[i][2], (tr.x, tr.y, tr.z)[i]) for i in range(3)))

    @staticmethod
    def mirror(normal, base=(0, 0, 0)) -> "Matrix":
        """Reflection in the plane through `base` with normal `normal`."""
        n = Vector(normal).normalized()
        x, y, z = n.x, n.y, n.z
        r = (
            (1 - 2 * x * x, -2 * x * y, -2 * x * z),
            (-2 * x * y, 1 - 2 * y * y, -2 * y * z),
            (-2 * x * z, -2 * y * z, 1 - 2 * z * z),
        )
        p = Vector(base)
        rp = Vector(*(r[i][0] * p.x + r[i][1] * p.y + r[i][2] * p.z for i in range(3)))
        tr = p - rp
        return Matrix(tuple((r[i][0], r[i][1], r[i][2], (tr.x, tr.y, tr.z)[i]) for i in range(3)))

    @staticmethod
    def frame(origin, xdir, ydir, zdir) -> "Matrix":
        """Local frame to world: local (u, v, w) maps to origin + u xdir + v ydir + w zdir."""
        o, x, y, z = Vector(origin), Vector(xdir), Vector(ydir), Vector(zdir)
        return Matrix(((x.x, y.x, z.x, o.x), (x.y, y.y, z.y, o.y), (x.z, y.z, z.z, o.z)))

    def __mul__(self, other: "Matrix") -> "Matrix":
        """Composition: (self * other)(p) == self(other(p))."""
        a, b = self.m, other.m
        rows = []
        for i in range(3):
            row = [sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)]
            row.append(sum(a[i][k] * b[k][3] for k in range(3)) + a[i][3])
            rows.append(row)
        return Matrix(rows)

    def apply(self, p) -> Vector:
        p = Vector(p)
        m = self.m
        return Vector(
            m[0][0] * p.x + m[0][1] * p.y + m[0][2] * p.z + m[0][3],
            m[1][0] * p.x + m[1][1] * p.y + m[1][2] * p.z + m[1][3],
            m[2][0] * p.x + m[2][1] * p.y + m[2][2] * p.z + m[2][3],
        )

    def apply_dir(self, d) -> Vector:
        d = Vector(d)
        m = self.m
        return Vector(
            m[0][0] * d.x + m[0][1] * d.y + m[0][2] * d.z,
            m[1][0] * d.x + m[1][1] * d.y + m[1][2] * d.z,
            m[2][0] * d.x + m[2][1] * d.y + m[2][2] * d.z,
        )

    def determinant(self) -> float:
        (a, b, c, _), (d, e, f, _), (g, h, i, _) = self.m
        return a * (e * i - f * h) - b * (d * i - f * g) + c * (d * h - e * g)

    def inverse(self) -> "Matrix":
        (a, b, c, tx), (d, e, f, ty), (g, h, i, tz) = self.m
        det = self.determinant()
        if abs(det) < _EPS:
            raise ValueError("Matrix is not invertible")
        inv = (
            ((e * i - f * h) / det, (c * h - b * i) / det, (b * f - c * e) / det),
            ((f * g - d * i) / det, (a * i - c * g) / det, (c * d - a * f) / det),
            ((d * h - e * g) / det, (b * g - a * h) / det, (a * e - b * d) / det),
        )
        t = [-(inv[r][0] * tx + inv[r][1] * ty + inv[r][2] * tz) for r in range(3)]
        return Matrix(tuple((inv[r][0], inv[r][1], inv[r][2], t[r]) for r in range(3)))

    def flat(self) -> list[float]:
        """Column-major 4x3 (12 numbers), the layout manifold's transform takes."""
        m = self.m
        return [m[r][c] for c in range(4) for r in range(3)]

    def __repr__(self) -> str:
        return f"Matrix({self.m})"


def _occ_xdir(normal: Vector) -> Vector:
    """The X direction OpenCascade's gp_Ax2/gp_Ax3 picks for a main direction alone."""
    a, b, c = normal.x, normal.y, normal.z
    aa, ba, ca = abs(a), abs(b), abs(c)
    if ba <= aa and ba <= ca:
        d = Vector(-c, 0.0, a) if aa > ca else Vector(c, 0.0, -a)
    elif aa <= ba and aa <= ca:
        d = Vector(0.0, -c, b) if ba > ca else Vector(0.0, c, -b)
    else:
        d = Vector(-b, a, 0.0) if aa > ba else Vector(b, -a, 0.0)
    return d.normalized()


class Plane:
    """A workplane frame, as cadquery.Plane (LK-011)."""

    _NAMED = {
        "XY": ((1, 0, 0), (0, 0, 1)),
        "YZ": ((0, 1, 0), (1, 0, 0)),
        "ZX": ((0, 0, 1), (0, 1, 0)),
        "XZ": ((1, 0, 0), (0, -1, 0)),
        "YX": ((0, 1, 0), (0, 0, -1)),
        "ZY": ((0, 0, 1), (-1, 0, 0)),
        "front": ((1, 0, 0), (0, 0, 1)),
        "back": ((-1, 0, 0), (0, 0, -1)),
        "left": ((0, 0, 1), (-1, 0, 0)),
        "right": ((0, 0, -1), (1, 0, 0)),
        "top": ((1, 0, 0), (0, 1, 0)),
        "bottom": ((1, 0, 0), (0, -1, 0)),
    }

    def __init__(self, origin=(0, 0, 0), xDir=None, normal=(0, 0, 1)):
        if isinstance(origin, Location):
            m = origin.m
            self.zDir = m.apply_dir((0, 0, 1)).normalized()
            self._set_xdir(m.apply_dir((1, 0, 0)))
            self.origin = m.apply((0, 0, 0))
            return
        z = Vector(normal)
        if z.Length == 0.0:
            raise ValueError("normal should be non null")
        self.zDir = z.normalized()
        if xDir is None:
            xd = _occ_xdir(self.zDir)
        else:
            xd = Vector(xDir)
            if xd.Length == 0.0:
                raise ValueError("xDir should be non null")
        self._set_xdir(xd)
        self.origin = Vector(origin)

    def _set_xdir(self, xd) -> None:
        self.xDir = Vector(xd).normalized()
        self.yDir = self.zDir.cross(self.xDir).normalized()

    @classmethod
    def named(cls, name: str, origin=(0, 0, 0)) -> "Plane":
        try:
            x, n = cls._NAMED[name]
        except KeyError:
            raise ValueError(f"Supported names are {list(cls._NAMED)}") from None
        return cls(origin, x, n)

    def __copy__(self) -> "Plane":
        p = Plane.__new__(Plane)
        p.origin, p.xDir, p.yDir, p.zDir = Vector(self.origin), Vector(self.xDir), Vector(self.yDir), Vector(self.zDir)
        return p

    copy = __copy__

    @property
    def matrix(self) -> Matrix:
        """Local plane coordinates to world coordinates."""
        return Matrix.frame(self.origin, self.xDir, self.yDir, self.zDir)

    @property
    def location(self) -> "Location":
        return Location(self.matrix)

    def toWorldCoords(self, p) -> Vector:
        return self.matrix.apply(Vector(p))

    def toLocalCoords(self, p) -> Vector:
        v = Vector(p) - self.origin
        return Vector(v.dot(self.xDir), v.dot(self.yDir), v.dot(self.zDir))

    def setOrigin2d(self, x: float, y: float) -> None:
        self.origin = self.toWorldCoords((x, y))

    def rotated(self, rotate=(0, 0, 0)) -> "Plane":
        """As cadquery.Plane.rotated: T1*T2*T3 about the plane's x, y and z axes (degrees)."""
        r = Vector(rotate).multiply(math.pi / 180.0)
        t1 = Matrix.rotation(self.xDir, r.x)
        t2 = Matrix.rotation(self.yDir, r.y)
        t3 = Matrix.rotation(self.zDir, r.z)
        t = t1 * t2 * t3
        return Plane(self.origin, t.apply_dir(self.xDir), t.apply_dir(self.zDir))

    def __repr__(self) -> str:
        return f"Plane(origin={self.origin.toTuple()}, xDir={self.xDir.toTuple()}, normal={self.zDir.toTuple()})"


class Location:
    """A rigid placement, as cadquery.Location (the constructors the Lite kernel supports)."""

    __slots__ = ("m",)

    def __init__(self, *args):
        if not args:
            self.m = Matrix()
        elif len(args) == 1 and isinstance(args[0], Matrix):
            self.m = args[0]
        elif len(args) == 1 and isinstance(args[0], Location):
            self.m = args[0].m
        elif len(args) == 1 and isinstance(args[0], Plane):
            self.m = args[0].matrix
        elif len(args) == 2 and isinstance(args[0], Plane):
            p = args[0].copy()
            p.origin = Vector(args[1])
            self.m = p.matrix
        elif len(args) == 1:
            self.m = Matrix.translation(args[0])
        elif len(args) == 3:
            t, axis, angle = args
            self.m = Matrix.translation(t) * Matrix.rotation(axis, math.radians(angle))
        elif len(args) == 2:
            t, rot = args
            # (translation, (rx, ry, rz) degrees), extrinsic Z*Y*X as cadquery.Location
            rx, ry, rz = (math.radians(a) for a in rot)
            r = Matrix.rotation((0, 0, 1), rz) * Matrix.rotation((0, 1, 0), ry) * Matrix.rotation((1, 0, 0), rx)
            self.m = Matrix.translation(t) * r
        else:
            raise TypeError(f"Unsupported Location arguments: {args!r}")

    @property
    def inverse(self) -> "Location":
        return Location(self.m.inverse())

    def __mul__(self, other: "Location") -> "Location":
        return Location(self.m * other.m)

    def toTuple(self):
        o = self.m.apply((0, 0, 0))
        return (o.toTuple(), None)

    def __repr__(self) -> str:
        return f"Location({self.m.m})"


class BoundBox:
    """An axis-aligned bounding box, as cadquery.BoundBox."""

    def __init__(self, xmin, ymin, zmin, xmax, ymax, zmax):
        self.xmin, self.ymin, self.zmin = float(xmin), float(ymin), float(zmin)
        self.xmax, self.ymax, self.zmax = float(xmax), float(ymax), float(zmax)
        self.xlen = self.xmax - self.xmin
        self.ylen = self.ymax - self.ymin
        self.zlen = self.zmax - self.zmin
        self.center = Vector((self.xmin + self.xmax) / 2, (self.ymin + self.ymax) / 2, (self.zmin + self.zmax) / 2)
        self.DiagonalLength = math.sqrt(self.xlen ** 2 + self.ylen ** 2 + self.zlen ** 2)

    def add(self, other: "BoundBox") -> "BoundBox":
        return BoundBox(
            min(self.xmin, other.xmin), min(self.ymin, other.ymin), min(self.zmin, other.zmin),
            max(self.xmax, other.xmax), max(self.ymax, other.ymax), max(self.zmax, other.zmax),
        )

    def __repr__(self) -> str:
        return (f"BoundBox(x={self.xmin:g}..{self.xmax:g}, y={self.ymin:g}..{self.ymax:g}, "
                f"z={self.zmin:g}..{self.zmax:g})")


def vec(v: Iterable[float] | Vector) -> Vector:
    return v if isinstance(v, Vector) else Vector(v)
