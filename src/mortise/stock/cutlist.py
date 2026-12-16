"""Cut lists: what to buy, what to cut from each length or sheet, and what's left over.

    from mortise.stock import cutlist, Stock, inch, ft
    cl = cutlist(build(), kerf=1/8 * inch, buy=[Stock("2x4", 8 * ft, price=4.98)])
    print(cl.markdown())          # parts table, cutting plan, shopping list, totals
    cl.csv(), cl.plan_csv(), cl.json(), cl.svg()
    cl.count("2x4")               # boards to buy (a measurement for requirements: <= 2)
    cl.waste                      # fraction of what you buy that isn't in a part

Lengths are designed lengths; the report shows them as lengths you can mark (nearest 1/16 in or
1 mm) and, when that is 0.05 mm or more off, by how much: `9-15/16in (+0.4mm)`. Mitered pieces are
listed at their long point. Packing uses the designed lengths.

Algorithm (recorded in every report as `mortise-cutlist/1`): linear stock is packed with first-fit
and best-fit decreasing (ties broken by member path) for each purchasable length, and with mixed
lengths (pack into the longest, then shrink each board to the shortest length that holds it); the
best result by the `optimize` goal wins. Sheets are packed in guillotine shelves, tallest first,
respecting grain. Deterministic: the same design gives the same plan.
"""
from __future__ import annotations

import csv
import io
import json as _json
from dataclasses import dataclass, field

from ..checks import Check, Measure
from .catalog import Profile, profile as _profile
from .member import Member, members as _members
from .units import fmt_len, fmt_stock_len, inch

ALGORITHM = "mortise-cutlist/1"


@dataclass(frozen=True)
class Stock:
    """Something you can buy: `Stock("2x4", 8 * ft, price=4.98)` or `Stock("plywood_3/4", x=96*inch, y=48*inch)`."""

    id: str
    length: float | None = None
    x: float | None = None
    y: float | None = None
    price: float | None = None

    @property
    def profile(self) -> Profile:
        return _profile(self.id)


class Count(Measure):
    """A count with how it was found; comparisons give a Check."""

    def _cmp(self, other, ok, op):
        return Check(ok, f"{self.message} (needs {op} {float(other):g})", measured=True)


class Share(Measure):
    """A fraction (0..1) shown as a percentage; comparisons give a Check."""

    def _cmp(self, other, ok, op):
        return Check(ok, f"{self.message} (needs {op} {float(other) * 100:.0f}%)", measured=True)


@dataclass
class Piece:
    path: str
    member: Member

    @property
    def length(self) -> float:
        return self.member.length

    @property
    def label(self) -> str:
        return self.member.label or self.path


@dataclass
class Board:
    """One length of linear stock and the pieces cut from it, in cutting order."""

    id: str
    length: float
    pieces: list[Piece]
    price: float | None
    kerf: float
    trim: float

    @property
    def used(self) -> float:
        n = len(self.pieces)
        return _trim(self.trim, self.kerf) + sum(p.length for p in self.pieces) + self.kerf * max(0, n - 1)

    @property
    def offcut(self) -> float:
        rest = self.length - self.used
        return max(0.0, rest - self.kerf) if rest > self.kerf else 0.0


@dataclass
class Placed:
    piece: Piece
    x: float
    y: float
    w: float            # along the sheet's long side (grain)
    h: float
    turned: bool


@dataclass
class Sheet:
    id: str
    x: float
    y: float
    placed: list[Placed]
    price: float | None

    @property
    def area_used(self) -> float:
        return sum(p.piece.member.length * p.piece.member.width for p in self.placed)


def _trim(trim: float, kerf: float) -> float:
    return trim + kerf if trim > 0 else 0.0


def _fits(lens: list[float], L: float, kerf: float, trim: float) -> bool:
    return _trim(trim, kerf) + sum(lens) + kerf * max(0, len(lens) - 1) <= L + 1e-6


def _pack(pieces: list[Piece], L: float, kerf: float, trim: float, best: bool) -> list[list[Piece]]:
    bins: list[list[Piece]] = []
    for p in pieces:
        choice, slack = None, None
        for i, b in enumerate(bins):
            lens = [q.length for q in b] + [p.length]
            if _fits(lens, L, kerf, trim):
                if not best:
                    choice = i
                    break
                s = L - (_trim(trim, kerf) + sum(lens) + kerf * (len(lens) - 1))
                if slack is None or s < slack - 1e-9:
                    choice, slack = i, s
        if choice is None:
            bins.append([p])
        else:
            bins[choice].append(p)
    return bins


@dataclass
class CutList:
    """A cut list for a design. Render with `.markdown()`, `.csv()`, `.plan_csv()`, `.json()`, `.svg()`."""

    title: str
    units: str
    kerf: float
    trim: float
    min_offcut: float
    optimize: str
    pieces: list[Piece]
    boards: list[Board] = field(default_factory=list)
    sheets: list[Sheet] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)

    # ------------------------------------------------------------ figures
    def count(self, id: str, length: float | None = None) -> Count:
        """How many lengths (or sheets) of `id` to buy; optionally only those of one length."""
        if _profile(id).is_sheet:
            n = sum(1 for s in self.sheets if s.id == id)
            what = f"{n} sheet{'s' if n != 1 else ''} of {id}"
        else:
            bs = [b for b in self.boards if b.id == id and (length is None or abs(b.length - length) < 0.5)]
            n = len(bs)
            sizes = sorted({fmt_stock_len(b.length, self.units) for b in bs}) or \
                ([fmt_stock_len(length, self.units)] if length else [])
            what = f"{n} x {id}" + (f" ({', '.join(sizes)})" if sizes else "")
        msg = f"the cut list buys {what}"
        if self.problems:
            msg += "; " + "; ".join(self.problems)
            return Count(float("inf"), msg)
        return Count(n, msg)

    @property
    def bought_length(self) -> float:
        return sum(b.length for b in self.boards)

    @property
    def waste(self) -> Share:
        """Fraction of the linear stock (by length) and sheet stock (by area) bought that isn't in a part."""
        bought = sum(b.length * _profile(b.id).width for b in self.boards) + sum(s.x * s.y for s in self.sheets)
        used = sum(p.length * _profile(b.id).width for b in self.boards for p in b.pieces) + \
            sum(s.area_used for s in self.sheets)
        w = 0.0 if bought == 0 else 1 - used / bought
        msg = f"{w * 100:.0f}% of the stock bought is waste or offcut"
        if self.problems:
            return Share(1.0, msg + "; " + "; ".join(self.problems))
        return Share(w, msg)

    @property
    def cost(self) -> float | None:
        """Total price, or None when any stock bought has no price."""
        prices = [b.price for b in self.boards] + [s.price for s in self.sheets]
        return None if any(p is None for p in prices) else sum(prices)  # type: ignore[arg-type]

    @property
    def weight(self) -> float:
        """kg of finished parts."""
        return sum(p.member.weight for p in self.pieces)

    def fits(self) -> Check:
        """Every part can be cut from the stock you buy."""
        if self.problems:
            return Check(False, "; ".join(self.problems))
        return Check(True, f"every part ({len(self.pieces)}) comes out of the stock bought")

    # ------------------------------------------------------------ tables
    def _L(self, v: float) -> str:
        return fmt_len(v, self.units)

    def _ops(self, m: Member) -> list[str]:
        return [_describe(op, m, self.units) for op in m.ops if op[0] != "rip"]

    def parts(self) -> list[dict]:
        """One row per distinct part: same stock, size and operations."""
        rows: dict[tuple, dict] = {}
        for p in self.pieces:
            m = p.member
            key = (m.profile.id, round(m.length, 2), round(m.width, 2), m.ops, m.grain if m.is_panel else "")
            r = rows.get(key)
            if r is None:
                ripped = m.width < m.profile.width - 1e-6 and not m.is_panel
                r = rows[key] = {
                    "labels": [], "qty": 0, "stock": m.profile.id, "nominal": m.profile.nominal,
                    "section": m.profile.describe() + (f", ripped to {self._L(m.width)}" if ripped else ""),
                    "length_mm": round(m.length, 2), "length": self._L(m.length),
                    "width_mm": round(m.width, 2) if (m.is_panel or ripped) else None,
                    "width": self._L(m.width) if (m.is_panel or ripped) else "",
                    "grain": m.grain if m.is_panel else "",
                    "operations": self._ops(m), "members": [], "mitered": m.mitered, "panel": m.is_panel}
            r["qty"] += 1
            if (p.member.label or "") and p.member.label not in r["labels"]:
                r["labels"].append(p.member.label)
            r["members"].append(p.path)
        out = sorted(rows.values(), key=lambda r: (r["panel"], r["stock"], -r["length_mm"], r["members"][0]))
        for i, r in enumerate(out):
            r["part"] = chr(ord("A") + i) if i < 26 else f"A{i - 25}"
            r["label"] = " / ".join(r["labels"]) or r["members"][0]
        return out

    def shopping(self) -> list[dict]:
        rows: dict[tuple, dict] = {}
        for b in self.boards:
            k = (b.id, round(b.length, 1))
            r = rows.setdefault(k, {"stock": b.id, "nominal": _profile(b.id).nominal,
                                    "size": fmt_stock_len(b.length, self.units), "qty": 0, "unit_price": b.price})
            r["qty"] += 1
        for s in self.sheets:
            k = (s.id, round(s.x, 1), round(s.y, 1))
            r = rows.setdefault(k, {"stock": s.id, "nominal": _profile(s.id).nominal,
                                    "size": f"{fmt_stock_len(s.x, self.units)} x {fmt_stock_len(s.y, self.units)}",
                                    "qty": 0, "unit_price": s.price})
            r["qty"] += 1
        for r in rows.values():
            r["total"] = None if r["unit_price"] is None else round(r["unit_price"] * r["qty"], 2)
        return list(rows.values())

    # ------------------------------------------------------------ renderers
    def markdown(self) -> str:
        parts = self.parts()
        letter = {path: r["part"] for r in parts for path in r["members"]}
        L = self._L
        out = [f"# Cut list: {self.title}", ""]
        kerf = L(self.kerf).split(" (")[0]
        out.append(f"Kerf {kerf}" + (f", end trim {L(self.trim).split(' (')[0]}" if self.trim else "")
                   + f". Lengths are designed lengths rounded to {'1/16in' if self.units == 'in' else '1mm'}; "
                   "a bracket gives how far the mark is from the design. "
                   + ("Mitered parts are listed at their long point. " if any(r["mitered"] for r in parts) else "")
                   + f"Plan: {ALGORITHM}, optimised for {self.optimize.replace('_', ' ')}.")
        out.append("")
        if self.problems:
            out += ["**Problems:**", ""] + [f"- {p}" for p in self.problems] + [""]
        lin = [r for r in parts if not r["panel"]]
        pan = [r for r in parts if r["panel"]]
        if lin:
            out += ["## Parts", "", "| Part | Name | Qty | Stock | Length | Work |", "|---|---|--:|---|---|---|"]
            for r in lin:
                stock_cell = r["nominal"] + (f" (ripped to {r['width']})" if r["width"] else "")
                out.append(f"| {r['part']} | {r['label']} | {r['qty']} | {stock_cell} | {r['length']} | "
                           f"{'; '.join(r['operations']) or 'square ends'} |")
            out.append("")
        if pan:
            out += ["## Panels", "", "| Part | Name | Qty | Sheet | Length (x) | Width (y) | Grain | Work |",
                    "|---|---|--:|---|---|---|---|---|"]
            for r in pan:
                out.append(f"| {r['part']} | {r['label']} | {r['qty']} | {r['nominal']} | {r['length']} | "
                           f"{r['width']} | {r['grain']} | {'; '.join(r['operations']) or '-'} |")
            out.append("")
        if self.boards:
            out += ["## Cutting plan", ""]
            for i, b in enumerate(self.boards, 1):
                cuts = ", ".join(f"{letter[p.path]} {L(p.length).split(' (')[0]}" for p in b.pieces)
                off = b.offcut
                keep = "" if off <= 0 else (f"; offcut {L(off).split(' (')[0]}"
                                            + (" (keep)" if off >= self.min_offcut else " (scrap)"))
                out.append(f"{i}. **{_profile(b.id).nominal} @ {fmt_stock_len(b.length, self.units)}**: {cuts}{keep}")
            out.append("")
        if self.sheets:
            out += ["## Sheet layouts", ""]
            for i, s in enumerate(self.sheets, 1):
                out.append(f"{i}. **{_profile(s.id).nominal}, {fmt_stock_len(s.x, self.units)} x "
                           f"{fmt_stock_len(s.y, self.units)}** ({s.area_used / (s.x * s.y) * 100:.0f}% used):")
                for pl in s.placed:
                    out.append(f"   - {letter[pl.piece.path]} {pl.piece.label}: at {L(pl.x).split(' (')[0]}, "
                               f"{L(pl.y).split(' (')[0]}{' (turned, grain across)' if pl.turned else ''}")
            out.append("")
        shop = self.shopping()
        if shop:
            out += ["## Shopping list", "", "| Buy | Size | Qty | Each | Total |", "|---|---|--:|--:|--:|"]
            for r in shop:
                each = "" if r["unit_price"] is None else f"{r['unit_price']:.2f}"
                tot = "" if r["total"] is None else f"{r['total']:.2f}"
                out.append(f"| {r['nominal']} | {r['size']} | {r['qty']} | {each} | {tot} |")
            out.append("")
        out += ["## Totals", ""]
        for id_ in sorted({b.id for b in self.boards}):
            bs = [b for b in self.boards if b.id == id_]
            bought = sum(b.length for b in bs)
            used = sum(p.length for b in bs for p in b.pieces)
            keep = sum(b.offcut for b in bs if b.offcut >= self.min_offcut)
            out.append(f"- {_profile(id_).nominal}: {len(bs)} length{'s' if len(bs) != 1 else ''}, "
                       f"{fmt_stock_len(bought, self.units) if self.units == 'mm' else f'{bought / inch / 12:.1f}ft'}"
                       f" bought, {(1 - used / bought) * 100:.0f}% left over"
                       + (f" ({L(keep).split(' (')[0]} of it in offcuts worth keeping)" if keep else ""))
        for id_ in sorted({s.id for s in self.sheets}):
            ss = [s for s in self.sheets if s.id == id_]
            a = sum(s.x * s.y for s in ss)
            out.append(f"- {_profile(id_).nominal}: {len(ss)} sheet{'s' if len(ss) != 1 else ''}, "
                       f"{(1 - sum(s.area_used for s in ss) / a) * 100:.0f}% left over")
        out.append(f"- Parts: {len(self.pieces)}, about {self.weight:.1f} kg finished")
        if self.cost is not None and (self.boards or self.sheets):
            out.append(f"- Cost: {self.cost:.2f}")
        elif self.boards or self.sheets:
            out.append("- Cost: give prices with Stock(..., price=) to total it")
        if self.skipped:
            out += ["", f"Other members (not cut from stock): {', '.join(self.skipped)}."]
        return "\n".join(out) + "\n"

    __str__ = markdown

    def csv(self) -> str:
        """The parts table: one row per distinct part."""
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["part", "name", "qty", "stock", "nominal", "section", "length", "length_mm", "width",
                    "width_mm", "grain", "operations", "members"])
        for r in self.parts():
            w.writerow([r["part"], r["label"], r["qty"], r["stock"], r["nominal"], r["section"], r["length"],
                        r["length_mm"], r["width"], "" if r["width_mm"] is None else r["width_mm"], r["grain"],
                        "; ".join(r["operations"]), " ".join(r["members"])])
        return buf.getvalue()

    def plan_csv(self) -> str:
        """The cutting plan: one row per cut, board by board."""
        letter = {path: r["part"] for r in self.parts() for path in r["members"]}
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["board", "stock", "stock_length", "cut", "part", "name", "length", "length_mm", "member"])
        for i, b in enumerate(self.boards, 1):
            for j, p in enumerate(b.pieces, 1):
                w.writerow([i, b.id, fmt_stock_len(b.length, self.units), j, letter[p.path], p.label,
                            self._L(p.length), round(p.length, 2), p.path])
            if b.offcut > 0:
                w.writerow([i, b.id, fmt_stock_len(b.length, self.units), "offcut", "", "", self._L(b.offcut),
                            round(b.offcut, 2), ""])
        return buf.getvalue()

    def to_dict(self) -> dict:
        return {
            "title": self.title, "algorithm": ALGORITHM, "units": self.units, "kerf_mm": self.kerf,
            "trim_mm": self.trim, "optimize": self.optimize, "problems": self.problems, "parts": self.parts(),
            "boards": [{"stock": b.id, "length_mm": round(b.length, 2), "price": b.price,
                        "cuts": [{"member": p.path, "name": p.label, "length_mm": round(p.length, 2)} for p in b.pieces],
                        "offcut_mm": round(b.offcut, 2)} for b in self.boards],
            "sheets": [{"stock": s.id, "x_mm": s.x, "y_mm": s.y, "price": s.price,
                        "panels": [{"member": pl.piece.path, "name": pl.piece.label, "x_mm": round(pl.x, 2),
                                    "y_mm": round(pl.y, 2), "w_mm": round(pl.w, 2), "h_mm": round(pl.h, 2),
                                    "turned": pl.turned} for pl in s.placed]} for s in self.sheets],
            "shopping": self.shopping(), "waste": round(float(self.waste), 4), "cost": self.cost,
            "weight_kg": round(self.weight, 2), "skipped": self.skipped,
        }

    def json(self) -> str:
        return _json.dumps(self.to_dict(), indent=1)

    def svg(self, width: int = 960) -> str:
        """A cutting diagram: every board as a bar and every sheet as a rectangle, parts labelled."""
        letter = {path: r["part"] for r in self.parts() for path in r["members"]}
        pal = ["#e9c46a", "#f4a261", "#8ecae6", "#a7c957", "#cdb4db", "#ffafcc", "#90be6d", "#f9844a", "#bde0fe"]
        col = {r["part"]: pal[i % len(pal)] for i, r in enumerate(self.parts())}
        pad, bar_h, gap = 16, 34, 22
        longest = max([b.length for b in self.boards] + [1.0])
        sc = (width - 2 * pad - 150) / longest
        rows, y = [], pad + 24
        esc = lambda s: str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")  # noqa: E731
        rows.append(f'<text x="{pad}" y="{pad + 6}" font-size="15" font-weight="bold">{esc(self.title)}: cutting plan</text>')
        for i, b in enumerate(self.boards, 1):
            x0 = pad + 150
            rows.append(f'<text x="{pad}" y="{y + bar_h / 2 + 4}" font-size="12">{i}. {esc(_profile(b.id).nominal)} '
                        f'@ {fmt_stock_len(b.length, self.units)}</text>')
            rows.append(f'<rect x="{x0}" y="{y}" width="{b.length * sc:.1f}" height="{bar_h}" fill="#f1ece2" '
                        f'stroke="#8d7b62"/>')
            if b.trim > 0:
                rows.append(f'<rect x="{x0}" y="{y}" width="{b.trim * sc:.1f}" height="{bar_h}" fill="#9c8a70"/>')
            cx = x0 + _trim(b.trim, b.kerf) * sc
            for p in b.pieces:
                k = letter[p.path]
                wpx = p.length * sc
                rows.append(f'<rect x="{cx:.1f}" y="{y}" width="{wpx:.1f}" height="{bar_h}" fill="{col[k]}" '
                            f'stroke="#5b4a33"/>')
                txt = f"{k} {self._L(p.length).split(' (')[0]}"
                if wpx > 7 * len(txt):
                    rows.append(f'<text x="{cx + wpx / 2:.1f}" y="{y + bar_h / 2 + 4}" font-size="11" '
                                f'text-anchor="middle">{esc(txt)}</text>')
                elif wpx > 12:
                    rows.append(f'<text x="{cx + wpx / 2:.1f}" y="{y + bar_h / 2 + 4}" font-size="11" '
                                f'text-anchor="middle">{esc(k)}</text>')
                cx += wpx + b.kerf * sc
            y += bar_h + gap
        if self.boards:
            legend = "  ·  ".join(f"{r['part']} = {r['label']} ({r['length'].split(' (')[0]})"
                               for r in self.parts() if not r["panel"])
            rows.append(f'<text x="{pad}" y="{y}" font-size="12">{esc(legend)}</text>')
            y += gap
        for i, s in enumerate(self.sheets, 1):
            ssc = (width - 2 * pad) / s.x
            hpx = s.y * ssc
            rows.append(f'<text x="{pad}" y="{y + 4}" font-size="12">Sheet {i}: {esc(_profile(s.id).nominal)} '
                        f'{fmt_stock_len(s.x, self.units)} x {fmt_stock_len(s.y, self.units)}</text>')
            y += 12
            rows.append(f'<rect x="{pad}" y="{y}" width="{s.x * ssc:.1f}" height="{hpx:.1f}" fill="#f1ece2" '
                        f'stroke="#8d7b62"/>')
            for pl in s.placed:
                k = letter[pl.piece.path]
                rows.append(f'<rect x="{pad + pl.x * ssc:.1f}" y="{y + pl.y * ssc:.1f}" width="{pl.w * ssc:.1f}" '
                            f'height="{pl.h * ssc:.1f}" fill="{col[k]}" stroke="#5b4a33"/>')
                rows.append(f'<text x="{pad + (pl.x + pl.w / 2) * ssc:.1f}" y="{y + (pl.y + pl.h / 2) * ssc + 4:.1f}" '
                            f'font-size="11" text-anchor="middle">{esc(k)} {esc(pl.piece.label)}</text>')
            y += hpx + gap
        h = y + pad
        return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{h:.0f}" '
                f'viewBox="0 0 {width} {h:.0f}" font-family="Helvetica, Arial, sans-serif">'
                f'<rect width="100%" height="100%" fill="white"/>' + "".join(rows) + "</svg>")


def _describe(op, m: Member, units: str) -> str:
    name, kw = op[0], dict(op[1])
    L = lambda v: fmt_len(v, units).split(" (")[0]  # noqa: E731
    end = lambda e: "start" if e in ("start", "left") else "end"  # noqa: E731
    if name == "miter":
        what = "miter" if kw["across"] == "width" else "bevel"
        return f"{kw['angle']:g}° {what} at {end(kw['end'])} end"
    if name in ("notch", "dado"):
        return (f"{name} {L(kw['width'])} wide x {L(kw['depth'])} deep in {kw['face']}, "
                f"{L(kw['at'])} from start")
    if name == "rabbet":
        return f"rabbet {L(kw['width'])} x {L(kw['depth'])} along {kw['edge'].replace('_', '-')} edge"
    if name == "drill":
        depth = "through" if kw["depth"] == "through" else f"{L(kw['depth'])} deep"
        off = f", {L(kw['across'])} off centre" if abs(kw["across"]) > 1e-6 else ""
        return f"Ø{L(kw['d'])} hole {depth} {kw['face']}, {L(kw['at'])} from start{off}"
    return name


def _options(id_: str, buy) -> list[Stock]:
    p = _profile(id_)
    if buy:
        mine = [s for s in buy if s.id == id_]
        if mine:
            return mine
    if p.is_sheet:
        return [Stock(id_, x=x, y=y) for x, y in p.sheets]
    return [Stock(id_, L) for L in p.lengths]


def _score(boards: list[list[Piece]], lens: list[float], prices: list, optimize: str):
    total = sum(lens)
    n = len(lens)
    if optimize == "min_count":
        return (n, total)
    if optimize == "min_cost" and all(p is not None for p in prices):
        return (sum(prices), total, n)
    return (round(total, 3), n, max(lens) if lens else 0)


def _plan_linear(id_: str, pieces: list[Piece], opts: list[Stock], kerf, trim, optimize, problems) -> list[Board]:
    opts = sorted(opts, key=lambda s: s.length)
    longest = opts[-1].length
    ok = []
    for p in pieces:
        if not _fits([p.length], longest, kerf, trim):
            problems.append(f"`{p.path}` ({p.label}) is {fmt_len(p.length, _profile(id_).units).split(' (')[0]} "
                            f"long; the longest {id_} you buy is {fmt_stock_len(longest, _profile(id_).units)}")
        else:
            ok.append(p)
    if not ok:
        return []
    price = {round(s.length, 3): s.price for s in opts}
    if optimize == "none":
        candidates = [[(longest, b) for b in _pack(ok, longest, kerf, trim, best=False)]]
    else:
        srt = sorted(ok, key=lambda p: (-p.length, p.path))
        candidates = []
        for s in opts:
            if s.length + 1e-6 < max(p.length for p in ok):
                continue
            for best in (False, True):
                candidates.append([(s.length, b) for b in _pack(srt, s.length, kerf, trim, best)])
        for best in (False, True):
            mixed = []
            for b in _pack(srt, longest, kerf, trim, best):
                L = next(s.length for s in opts if _fits([q.length for q in b], s.length, kerf, trim))
                mixed.append((L, b))
            candidates.append(mixed)
        candidates = [c for c in candidates if c]
    best_c = min(candidates, key=lambda c: _score([b for _, b in c], [L for L, _ in c],
                                                  [price[round(L, 3)] for L, _ in c], optimize))
    best_c = sorted(best_c, key=lambda lb: (-lb[0], -sum(p.length for p in lb[1]), lb[1][0].path))
    return [Board(id_, L, b, price[round(L, 3)], kerf, trim) for L, b in best_c]


def _plan_sheets(id_: str, pieces: list[Piece], opts: list[Stock], kerf, problems) -> list[Sheet]:
    opts = sorted(opts, key=lambda s: -(s.x * s.y))
    big = opts[0]
    SX, SY = max(big.x, big.y), min(big.x, big.y)
    units = _profile(id_).units

    def dims(p: Piece):
        m = p.member
        a, b = m.length, m.width
        if m.grain == "x":
            return [(a, b, False)]
        if m.grain == "y":
            return [(b, a, True)]
        return sorted({(a, b, False), (b, a, True)}, key=lambda d: (d[1], d[0]))

    items = []
    for p in pieces:
        ds = [d for d in dims(p) if d[0] <= SX + 1e-6 and d[1] <= SY + 1e-6]
        if not ds:
            m = p.member
            problems.append(f"`{p.path}` ({p.label}) is {fmt_len(m.length, units).split(' (')[0]} x "
                            f"{fmt_len(m.width, units).split(' (')[0]} (grain {m.grain}); it doesn't fit a "
                            f"{fmt_stock_len(SX, units)} x {fmt_stock_len(SY, units)} {id_} sheet")
            continue
        items.append((p, ds[0]))
    items.sort(key=lambda it: (-it[1][1], -it[1][0], it[0].path))
    sheets: list[dict] = []          # {"shelves": [[y, h, x_used]], "placed": [...], "y_used": float}
    for p, (w, h, turned) in items:
        done = False
        for sh in sheets:
            for shelf in sh["shelves"]:
                y, sh_h, xu = shelf
                if h <= sh_h + 1e-6 and xu + w <= SX + 1e-6:
                    sh["placed"].append(Placed(p, xu, y, w, h, turned))
                    shelf[2] = xu + w + kerf
                    done = True
                    break
            if done:
                break
            if sh["y_used"] + h <= SY + 1e-6:
                y = sh["y_used"]
                sh["shelves"].append([y, h, w + kerf])
                sh["y_used"] = y + h + kerf
                sh["placed"].append(Placed(p, 0.0, y, w, h, turned))
                done = True
                break
        if not done:
            sheets.append({"shelves": [[0.0, h, w + kerf]], "y_used": h + kerf, "placed": [Placed(p, 0.0, 0.0, w, h, turned)]})
    out = []
    for sh in sheets:
        need_x = max(pl.x + pl.w for pl in sh["placed"])
        need_y = max(pl.y + pl.h for pl in sh["placed"])
        fit = [s for s in opts if max(s.x, s.y) + 1e-6 >= need_x and min(s.x, s.y) + 1e-6 >= need_y]
        s = min(fit, key=lambda s: s.x * s.y)
        out.append(Sheet(id_, max(s.x, s.y), min(s.x, s.y), sh["placed"], s.price))
    return out


def cutlist(design, *, kerf: float = 0.125 * inch, buy=None, optimize: str = "min_waste",
            min_offcut: float = 6 * inch, trim: float = 0.0, units: str | None = None,
            title: str = "design") -> CutList:
    """The cut list for every stock member in `design` (a `build()` dict, a requirements variant `m`,
    a list, or one member).

    - `kerf`: blade width (mm), lost at every cut. Default 1/8 in.
    - `buy`: `[Stock("2x4", 8 * ft, price=4.98), ...]`; stock not listed is bought in catalog lengths.
    - `optimize`: "min_waste" (least length bought), "min_count" (fewest lengths), "min_cost" (when
      every option has a price) or "none" (in design order, longest stock).
    - `min_offcut`: offcuts at least this long are reported as worth keeping.
    - `trim`: squaring cut taken off each length before the first part (0 = factory ends are square).
    - `units`: "in" or "mm" for the report; default from the stock's catalog.
    """
    if optimize not in ("min_waste", "min_count", "min_cost", "none"):
        raise ValueError('optimize is "min_waste", "min_count", "min_cost" or "none"')
    buy = [b if isinstance(b, Stock) else Stock(*b) for b in (buy or [])]
    for b in buy:
        p = b.profile
        if p.is_sheet and (b.x is None or b.y is None):
            raise ValueError(f"Stock({b.id!r}): sheet stock needs x= and y=")
        if not p.is_sheet and not b.length:
            raise ValueError(f"Stock({b.id!r}): linear stock needs a length")
    found = _members(design)
    pieces = [Piece(path, m) for path, m in found]
    skipped = _skipped(design)
    if units is None:
        us = [p.member.profile.units for p in pieces]
        units = "in" if (not us or us.count("in") >= us.count("mm")) else "mm"
    cl = CutList(title, units, float(kerf), float(trim), float(min_offcut), optimize, pieces, skipped=skipped)
    ids = sorted({p.member.profile.id for p in pieces})
    for id_ in ids:
        mine = [p for p in pieces if p.member.profile.id == id_]
        opts = _options(id_, buy)
        if not opts:
            cl.problems.append(f"no purchasable size for {id_}; give one with Stock({id_!r}, ...)")
            continue
        if _profile(id_).is_sheet:
            cl.sheets += _plan_sheets(id_, mine, opts, float(kerf), cl.problems)
        else:
            cl.boards += _plan_linear(id_, mine, opts, float(kerf), float(trim), optimize, cl.problems)
    return cl


def _skipped(design) -> list[str]:
    raw = getattr(design, "raw", None)
    d = raw if raw is not None else design
    if not isinstance(d, dict):
        return []
    out = []
    for k, v in d.items():
        vs = v if isinstance(v, (list, tuple)) else [v]
        if vs and not any(isinstance(x, Member) for x in vs) and not isinstance(v, (int, float, str, dict)) \
                and v is not None:
            out.append(str(k))
    return out
