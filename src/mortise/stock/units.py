"""Lengths: mortise works in millimetres. These help write and read inches and feet.

    from mortise.stock import inch, ft
    post = lumber("2x4", 13.625 * inch)
    length("9-15/16in"), length("3mm"), length("8ft")    # -> mm
    fmt_in(252.3)  -> "9-15/16in (+0.4mm)"               # nearest 1/16in, and how far that is off
"""
from __future__ import annotations

import math
import re
from fractions import Fraction

mm = 1.0
cm = 10.0
m = 1000.0
inch = 25.4
ft = 304.8

_UNITS = {"mm": mm, "cm": cm, "m": m, "in": inch, '"': inch, "inch": inch, "ft": ft, "'": ft, "feet": ft}


def length(v) -> float:
    """A length in mm from a number (already mm) or text: "3mm", "1/8in", "9-15/16in", "8ft", "2.4m"."""
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().lower().replace(" ", "")
    mt = re.fullmatch(r"([0-9./\-]+)(mm|cm|m|in|inch|\"|ft|feet|')?", s)
    if not mt:
        raise ValueError(f"not a length: {v!r} (use e.g. 3mm, 1/8in, 9-15/16in, 8ft)")
    num, unit = mt.group(1), mt.group(2) or "mm"
    if "-" in num and not num.startswith("-"):
        whole, frac = num.split("-", 1)
        val = float(whole) + float(Fraction(frac))
    else:
        val = float(Fraction(num)) if "/" in num else float(num)
    return val * _UNITS[unit]


def _frac(x_in: float, den: int) -> str:
    n = round(x_in * den)
    whole, rest = divmod(abs(n), den)
    sign = "-" if n < 0 else ""
    if rest == 0:
        return f"{sign}{whole}"
    f = Fraction(rest, den)
    return f"{sign}{whole}-{f.numerator}/{f.denominator}" if whole else f"{sign}{f.numerator}/{f.denominator}"


def fmt_in(v_mm: float, den: int = 16, diff: bool = True) -> str:
    """Inches to the nearest 1/den, e.g. "9-15/16in"; adds "(+0.4mm)" when that is 0.05 mm or more off."""
    s = _frac(v_mm / inch, den) + "in"
    off = round(v_mm / inch * den) / den * inch - v_mm
    if diff and abs(off) >= 0.05:
        s += f" ({off:+.1f}mm)"
    return s


def fmt_mm(v_mm: float, step: float = 1.0, diff: bool = True) -> str:
    """Millimetres to the nearest `step`, e.g. "252mm (-0.3mm)"."""
    r = round(v_mm / step) * step
    s = (f"{r:.0f}" if step >= 1 else f"{r:.{max(0, -int(math.floor(math.log10(step))))}f}") + "mm"
    if diff and abs(r - v_mm) >= 0.05:
        s += f" ({r - v_mm:+.1f}mm)"
    return s


def fmt_len(v_mm: float, units: str, diff: bool = True) -> str:
    return fmt_in(v_mm, diff=diff) if units == "in" else fmt_mm(v_mm, diff=diff)


def fmt_stock_len(v_mm: float, units: str) -> str:
    """A purchasable length as it's sold: "8ft", "92-5/8in", "2.4m", "6000mm"."""
    if units == "in":
        feet = v_mm / ft
        if abs(feet - round(feet)) < 1e-6:
            return f"{round(feet)}ft"
        return fmt_in(v_mm, diff=False)
    metres = v_mm / 1000
    if abs(metres * 10 - round(metres * 10)) < 1e-6:
        return f"{metres:g}m"
    return fmt_mm(v_mm, diff=False)
