"""Step-by-step assembly instructions, drawn from the model with no AI in the loop.

    mortise instructions examples/wood_rack_10in/wood_rack_10in.py -o rack.pdf      # or .html

Each step draws what is already built in pale colours and the parts it adds in full colour, with
their cut-list letters on them, a parts box ("2 x A 13-5/8in"), the fasteners for the new joints,
and an arrow when a part slides in from one side. A cover page shows the finished design and every
part. The same design always gives the same pages.

The steps come from the design file, or are worked out:

    INSTRUCTIONS = {
        "title": "10-inch rack frame",
        "skip": ["gear"],                              # stand-ins that aren't built
        "names": {"left_rail": "Rack rail", "right_rail": "Rack rail"},   # parts that aren't stock
        "fastener": "#8 x 2-1/2in wood screw", "per_joint": 2,
        "steps": [("Left side", ["front_left", "rear_left", "left_low", "left_high"]), ...],
    }

Without "steps", parts are added in groups of the same part, lowest first, each once it touches
what is built. Every step is checked: each new part must slide into place along X, Y or Z past
everything built before it (an exact `insertable` check); if none does, the step says so and the
command exits 2. Joints are pairs of parts that touch (within 0.01 mm).

Drawings are rendered in software (a z-buffer over the parts' triangles, 0.2 mm tessellation,
2x supersampled), so they need no graphics card or display.
"""
from __future__ import annotations

import base64
import io
import math
from dataclasses import dataclass, field

import cadquery as cq
import numpy as np
from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE
from OCP.TopExp import TopExp
from OCP.TopTools import TopTools_IndexedDataMapOfShapeListOfShape
from PIL import Image, ImageDraw, ImageFont

from . import geom
from .checks import X, Y, Z, insertable, touches
from .geom import Part, occ

WOOD = (216, 176, 122)
STEEL = (120, 126, 134)
PAL = [(233, 196, 106), (244, 162, 97), (142, 202, 230), (167, 201, 87), (205, 180, 219), (255, 175, 204),
       (144, 190, 109), (249, 132, 74), (189, 224, 254)]
DIRS = [(Z, "from above"), (-Y, "from the front"), (Y, "from the back"), (-X, "from the left"),
        (X, "from the right"), (-Z, "from below")]
PIC_W = 740          # the drawing's width on a page; the parts box sits to its right


@dataclass
class Item:
    key: str            # path in build()'s dict
    obj: object         # Member, Workplane or Shape
    name: str           # what it's called
    letter: str         # cut-list letter, or a letter after them for bought parts
    size: str           # "13-5/8in" for stock, "" otherwise
    color: tuple


@dataclass
class StepPlan:
    title: str
    items: list[Item]
    joints: list[tuple[str, str]] = field(default_factory=list)
    fastener: str | None = None
    per_joint: int = 2
    slides: dict = field(default_factory=dict)          # key -> (direction, text) or None
    problems: list[str] = field(default_factory=list)


@dataclass
class Instructions:
    title: str
    items: list[Item]
    steps: list[StepPlan]
    fastener: str | None
    per_joint: int
    pages: list[Image.Image] = field(default_factory=list)

    @property
    def problems(self) -> list[str]:
        return [f"step {i}: {p}" for i, s in enumerate(self.steps, 1) for p in s.problems]

    def save_pdf(self, path) -> None:
        pages = [p.convert("RGB") for p in self.pages]
        pages[0].save(path, save_all=True, append_images=pages[1:], resolution=110)

    def html(self) -> str:
        imgs = []
        for i, p in enumerate(self.pages):
            buf = io.BytesIO()
            p.save(buf, format="PNG")
            alt = "Parts" if i == 0 else f"Step {i}: {self.steps[i - 1].title}"
            imgs.append(f'<section><img alt="{alt}" src="data:image/png;base64,'
                        f'{base64.b64encode(buf.getvalue()).decode()}"></section>')
        return ("<!DOCTYPE html><html><head><meta charset='utf-8'><meta name='viewport' "
                "content='width=device-width,initial-scale=1'>"
                f"<title>{self.title}: instructions</title><style>body{{margin:0;background:#eee;"
                "font-family:sans-serif}}section{{max-width:1100px;margin:16px auto;background:#fff;"
                "box-shadow:0 1px 4px #0003}}img{{width:100%;display:block}}</style></head><body>"
                + "".join(imgs) + "</body></html>")

    def save(self, path) -> None:
        p = str(path)
        if p.endswith(".pdf"):
            self.save_pdf(p)
        elif p.endswith(".html"):
            with open(p, "w", encoding="utf-8") as f:
                f.write(self.html())
        else:
            raise ValueError("instructions are saved as .pdf or .html")


# ------------------------------------------------------------------ planning

def _shape(obj) -> cq.Shape:
    if isinstance(obj, cq.Workplane):
        vals = [v for v in obj.vals() if isinstance(v, cq.Shape)]
        return vals[0] if len(vals) == 1 else cq.Compound.makeCompound(vals)
    if isinstance(obj, cq.Shape):
        return obj
    return cq.Shape.cast(occ(obj))


def _items(built: dict, cfg: dict, cl) -> list[Item]:
    from .stock.member import Member
    skip = set(cfg.get("skip", []))
    names = cfg.get("names", {})
    parts = cl.parts() if cl is not None else []
    letter = {path: r["part"] for r in parts for path in r["members"]}
    flat: list[tuple[str, object]] = []
    for k, v in built.items():
        if k in skip:
            continue
        if isinstance(v, (list, tuple)):
            flat += [(f"{k}[{i}]", x) for i, x in enumerate(v) if f"{k}[{i}]" not in skip]
        else:
            flat.append((k, v))
    out: list[Item] = []
    bought: dict[str, str] = {}
    next_letter = len(parts)
    for i, (k, v) in enumerate(flat):
        if isinstance(v, Member):
            r = next(r for r in parts if k in r["members"])
            col = PAL[parts.index(r) % len(PAL)]
            out.append(Item(k, v, r["label"].split(" / ")[0] if v.label == "" else v.label, letter[k],
                            r["length"].split(" (")[0], col))
        else:
            nm = names.get(k, names.get(k.split("[")[0], k.split("[")[0].replace("_", " ").capitalize()))
            if nm not in bought:
                bought[nm] = chr(ord("A") + next_letter) if next_letter < 26 else f"Z{next_letter}"
                next_letter += 1
            out.append(Item(k, v, nm, bought[nm], "", STEEL))
    return out


def _touch(a: Item, b: Item) -> bool:
    return bool(touches(Part(a.key, occ(a.obj)), Part(b.key, occ(b.obj))))


def _joint(a: Item, b: Item) -> bool:
    """`a` and `b` touch face to face: the contact is at least 1 mm across in two directions.

    Parts that only meet along an edge or at a corner aren't a joint."""
    if not _touch(a, b):
        return False
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Section
    sec = BRepAlgoAPI_Section(occ(a.obj), occ(b.obj))
    sec.Build()
    if not sec.IsDone():
        return False
    bb = geom.bbox(sec.Shape())
    size = [hi - lo for lo, hi in zip(bb.min, bb.max)]
    return sum(1 for d in size if d >= 1.0) >= 2


def _bottom(it: Item) -> float:
    return geom.bbox(occ(it.obj)).min[2]


def _auto_steps(items: list[Item]) -> list[tuple[str, list[str]]]:
    remaining = list(items)
    built: list[Item] = []
    steps = []
    while remaining:
        cands = [r for r in remaining if not built or any(_touch(r, b) for b in built)]
        if not cands:
            cands = remaining
        groups: dict[str, list[Item]] = {}
        for c in cands:
            groups.setdefault(c.letter, []).append(c)
        if not built:
            first = min(remaining, key=lambda r: (_bottom(r), -geom.volume(occ(r.obj)), r.key))
            grp = [r for r in groups.get(first.letter, [first]) if r in cands]
        else:
            grp = min(groups.values(), key=lambda g: (min(_bottom(r) for r in g), g[0].letter, g[0].key))
        names: dict[str, int] = {}
        for g in grp:
            names[g.name] = names.get(g.name, 0) + 1
        what = " and ".join(f"the {k[0].lower() + k[1:]}" if n == 1 else f"{n} x {k}" for k, n in names.items())
        steps.append((f"Add {what}", [g.key for g in grp]))
        built += grp
        remaining = [r for r in remaining if r not in grp]
    return steps


def plan(built: dict, cfg: dict | None = None, cl=None) -> tuple[list[Item], list[StepPlan]]:
    cfg = dict(cfg or {})
    items = _items(built, cfg, cl)
    by_key = {it.key: it for it in items}
    raw = cfg.get("steps") or _auto_steps(items)
    plans: list[StepPlan] = []
    seen: set[str] = set()
    for st in raw:
        title, keys = st[0], st[1]
        opts = dict(st[2]) if len(st) > 2 else {}
        sp = StepPlan(title, [], fastener=opts.get("fastener", cfg.get("fastener")),
                      per_joint=int(opts.get("per_joint", cfg.get("per_joint", 2))))
        sp.screw_to = opts.get("screw_to")  # type: ignore[attr-defined]
        for k in keys:
            ks = [x for x in by_key if x == k or x.startswith(k + "[")]
            if not ks:
                sp.problems.append(f"`{k}` is not in the design (or is skipped)")
            for x in ks:
                if x in seen:
                    sp.problems.append(f"`{x}` was already added in an earlier step")
                else:
                    sp.items.append(by_key[x])
                    seen.add(x)
        plans.append(sp)
    missing = [k for k in by_key if k not in seen]
    if missing:
        plans[-1].problems.append(f"never added: {', '.join(missing)}")
    # Joints and how each part goes in.
    done: list[Item] = []
    for sp in plans:
        for it in sp.items:
            screw_to = getattr(sp, "screw_to", None)
            touching = [b for b in done if _joint(it, b)]
            for b in touching:
                if screw_to is None or any(b.key == k or b.key.startswith(k + "[") for k in screw_to):
                    sp.joints.append((it.key, b.key))
            if touching:
                obstacles = [Part(b.key, occ(b.obj)) for b in done]
                me = Part(it.key, occ(it.obj))
                how = None
                for d, text in DIRS:
                    if insertable(me, obstacles, frm=d):
                        how = (d, text)
                        break
                sp.slides[it.key] = how
                if how is None:
                    sp.problems.append(f"`{it.key}` ({it.name}) can't slide into place along X, Y or Z past "
                                       "the parts already built; change the order")
            done.append(it)
    return items, plans


# ------------------------------------------------------------------ drawing

class View:
    """An orthographic view from the front-left, above."""

    def __init__(self, shapes: list[cq.Shape], w: int, h: int, az: float = -32.0, el: float = 28.0, margin=0.08):
        to_cam = np.array([math.cos(math.radians(el)) * math.sin(math.radians(az)),
                           -math.cos(math.radians(el)) * math.cos(math.radians(az)), math.sin(math.radians(el))])
        fwd = -to_cam / np.linalg.norm(to_cam)
        right = np.cross(fwd, [0, 0, 1.0])
        right /= np.linalg.norm(right)
        up = np.cross(right, fwd)
        self.R = np.stack([right, -up, fwd])     # screen x, screen y (down), depth
        pts = []
        for s in shapes:
            bb = s.BoundingBox()
            pts += [(x, y, z) for x in (bb.xmin, bb.xmax) for y in (bb.ymin, bb.ymax) for z in (bb.zmin, bb.zmax)]
        P = np.array(pts) @ self.R.T
        lo, hi = P.min(0), P.max(0)
        sc = min(w * (1 - 2 * margin) / (hi[0] - lo[0]), h * (1 - 2 * margin) / (hi[1] - lo[1]))
        self.scale = sc
        self.off = np.array([w / 2 - sc * (lo[0] + hi[0]) / 2, h / 2 - sc * (lo[1] + hi[1]) / 2])
        self.w, self.h = w, h

    def project(self, P: np.ndarray) -> np.ndarray:
        Q = np.asarray(P, float) @ self.R.T
        return np.column_stack([Q[:, 0] * self.scale + self.off[0], Q[:, 1] * self.scale + self.off[1], Q[:, 2]])


def _tess(s: cq.Shape):
    vs, tris = s.tessellate(0.2, 0.3)
    return np.array([v.toTuple() for v in vs]), np.array(tris, dtype=int).reshape(-1, 3)


def _edges(s: cq.Shape) -> list[np.ndarray]:
    """Outline edges of a shape as point lists (seam edges of cylinders left out)."""
    m = TopTools_IndexedDataMapOfShapeListOfShape()
    TopExp.MapShapesAndAncestors_s(s.wrapped, TopAbs_EDGE, TopAbs_FACE, m)
    out = []
    for i in range(1, m.Extent() + 1):
        faces = m.FindFromIndex(i)
        fs = []
        for f in faces:
            if not any(f.IsSame(g) for g in fs):
                fs.append(f)
        if len(fs) < 2:
            continue                                    # seam
        e = cq.Edge(m.FindKey(i))
        n = max(2, min(200, int(e.Length() / 1.5) + 2))
        out.append(np.array([e.positionAt(t).toTuple() for t in np.linspace(0, 1, n)]))
    return out


def render(layers: list[tuple[cq.Shape, tuple, bool]], view: View, ss: int = 2) -> tuple[Image.Image, np.ndarray]:
    """Draw (shape, rgb, highlighted) layers. Returns the image and the depth buffer (at 1x)."""
    W, H = view.w * ss, view.h * ss
    zb = np.full((H, W), np.inf)
    img = np.full((H, W, 3), 255.0)
    light = np.array([0.35, 0.55, -0.76])          # in screen space: from upper-left, toward viewer
    light /= np.linalg.norm(light)
    for shape, rgb, hi in layers:
        V, T = _tess(shape)
        if len(T) == 0:
            continue
        P = view.project(V)
        P[:, :2] *= ss
        base = np.array(rgb, float)
        if not hi:
            base = base * 0.35 + 255 * 0.65
        for tri in T:
            p = P[tri]
            x0, y0 = np.floor(p[:, :2].min(0)).astype(int)
            x1, y1 = np.ceil(p[:, :2].max(0)).astype(int)
            x0, y0, x1, y1 = max(x0, 0), max(y0, 0), min(x1, W - 1), min(y1, H - 1)
            if x0 > x1 or y0 > y1:
                continue
            (ax, ay, az), (bx, by, bz), (cx, cy, cz) = p
            den = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy)
            if abs(den) < 1e-12:
                continue
            xs, ys = np.meshgrid(np.arange(x0, x1 + 1) + 0.5, np.arange(y0, y1 + 1) + 0.5)
            l1 = ((by - cy) * (xs - cx) + (cx - bx) * (ys - cy)) / den
            l2 = ((cy - ay) * (xs - cx) + (ax - cx) * (ys - cy)) / den
            l3 = 1 - l1 - l2
            inside = (l1 >= -1e-9) & (l2 >= -1e-9) & (l3 >= -1e-9)
            if not inside.any():
                continue
            z = l1 * az + l2 * bz + l3 * cz
            sub = zb[y0:y1 + 1, x0:x1 + 1]
            mask = inside & (z < sub)
            if not mask.any():
                continue
            n = np.cross(p[1] - p[0], p[2] - p[0])
            n /= (np.linalg.norm(n) + 1e-12)
            if n[2] > 0:
                n = -n
            shade = 0.74 + 0.26 * max(0.0, float(-(n @ light)))
            sub[mask] = z[mask]
            img[y0:y1 + 1, x0:x1 + 1][mask] = base * shade
    # Outlines, where not hidden.
    lines = Image.fromarray(img.clip(0, 255).astype(np.uint8))
    dr = ImageDraw.Draw(lines)
    zpad = np.pad(zb, 2, constant_values=np.inf)
    zmax = np.max(np.stack([zpad[2 + dy:2 + dy + H, 2 + dx:2 + dx + W] for dy in (-2, 0, 2) for dx in (-2, 0, 2)]), 0)
    for shape, rgb, hi in layers:
        col = (60, 45, 30) if hi else (150, 142, 132)
        width = 2 * ss if hi else ss
        for pts in _edges(shape):
            Q = view.project(pts)
            Q[:, :2] *= ss
            xi = np.clip(Q[:, 0].astype(int), 0, W - 1)
            yi = np.clip(Q[:, 1].astype(int), 0, H - 1)
            vis = Q[:, 2] <= zmax[yi, xi] + 0.8
            for j in range(len(Q) - 1):
                if vis[j] and vis[j + 1]:
                    dr.line([tuple(Q[j, :2]), tuple(Q[j + 1, :2])], fill=col, width=width)
    out = lines.resize((view.w, view.h), Image.LANCZOS)
    return out, zb[::ss, ::ss]


def _font(size: int, bold: bool = False):
    for name in (("DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"),
                 ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold
                  else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ImageFont.load_default(size)


def _badge(dr: ImageDraw.ImageDraw, x: float, y: float, text: str, fill, r: int = 15) -> None:
    dr.ellipse([x - r, y - r, x + r, y + r], fill=fill, outline=(40, 30, 20), width=2)
    f = _font(int(r * 1.1), bold=True)
    dr.text((x, y), text, font=f, fill=(20, 20, 20), anchor="mm")


def _counts(items: list[Item]) -> list[tuple[Item, int]]:
    out: dict[tuple, list] = {}
    for it in items:
        out.setdefault((it.letter, it.name), [it, 0])[1] += 1
    return [(v[0], v[1]) for k, v in sorted(out.items())]


def _parts_box(dr, x, y, items: list[Item], fasteners: dict) -> tuple[int, int]:
    f = _font(16)
    rows = [(it, f"{n} x {it.name}" + (f"  {it.size}" if it.size else "")) for it, n in _counts(items)]
    rows += [(None, f"{n} x {name}") for name, n in fasteners.items() if n]
    wbox = 60 + max(dr.textlength(t, font=f) for _, t in rows)
    hbox = 16 + 34 * len(rows)
    dr.rounded_rectangle([x, y, x + wbox, y + hbox], 10, fill=(250, 248, 242), outline=(120, 110, 95), width=2)
    for i, (it, t) in enumerate(rows):
        cy = y + 25 + 34 * i
        if it is not None:
            _badge(dr, x + 24, cy, it.letter, it.color, 13)
        else:
            dr.line([x + 14, cy, x + 34, cy], fill=(60, 60, 60), width=4)
            dr.polygon([(x + 34, cy - 6), (x + 34, cy + 6), (x + 40, cy)], fill=(60, 60, 60))
        dr.text((x + 46, cy), t, font=f, fill=(20, 20, 20), anchor="lm")
    return int(wbox), int(hbox)


def _arrow(dr, view: View, it: Item, d) -> None:
    bb = geom.bbox(occ(it.obj))
    c = np.array([(a + b) / 2 for a, b in zip(bb.min, bb.max)])
    size = np.array(bb.max) - np.array(bb.min)
    dv = np.array(tuple(d), float)
    reach = float(np.abs(size) @ np.abs(dv)) / 2
    start = c + dv * (reach + 70)
    end = c + dv * (reach + 12)
    P = view.project(np.array([start, end]))
    (sx, sy), (ex, ey) = P[0, :2], P[1, :2]
    dr.line([sx, sy, ex, ey], fill=(200, 40, 40), width=5)
    ang = math.atan2(ey - sy, ex - sx)
    hd = 16
    dr.polygon([(ex, ey), (ex - hd * math.cos(ang - 0.45), ey - hd * math.sin(ang - 0.45)),
                (ex - hd * math.cos(ang + 0.45), ey - hd * math.sin(ang + 0.45))], fill=(200, 40, 40))


def _label_points(view: View, it: Item, zb: np.ndarray) -> tuple[float, float] | None:
    """A visible point on the part to put its letter."""
    V, _ = _tess(_shape(it.obj))
    P = view.project(V)
    bb = geom.bbox(occ(it.obj))
    c = np.array([(a + b) / 2 for a, b in zip(bb.min, bb.max)])
    cand = [c] + [c + (np.array(bb.max) - np.array(bb.min)) * f * np.array(ax) for f in (0.3,)
                  for ax in ((0, 0, 1), (0, 0, -1), (1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0))]
    for q in view.project(np.array(cand)):
        x, y = int(q[0]), int(q[1])
        if 0 <= x < view.w and 0 <= y < view.h:
            # visible if the nearest surface there belongs to roughly this depth or we're on its face
            if abs(zb[y, x] - q[2]) < 200 and np.isfinite(zb[y, x]):
                return float(q[0]), float(q[1])
    xs = P[:, 0]
    ys = P[:, 1]
    return float(np.median(xs)), float(np.median(ys))


def make(built: dict, cfg: dict | None = None, *, cutlist_opts: dict | None = None, title: str | None = None,
         size: tuple[int, int] = (1200, 850)) -> Instructions:
    """Plan and draw instructions for what `build()` returned."""
    from .stock import cutlist
    cfg = dict(cfg or {})
    cl = cutlist(built, **(cutlist_opts or {}))
    items, plans = plan(built, cfg, cl)
    ttl = title or cfg.get("title") or cl.title
    doc = Instructions(ttl, items, plans, cfg.get("fastener"), int(cfg.get("per_joint", 2)))
    W, H = size
    shapes = {it.key: _shape(it.obj) for it in items}
    view = View(list(shapes.values()), PIC_W, H - 120)
    head, small = _font(30, bold=True), _font(18)

    # Cover: the finished design and every part.
    pic, _ = render([(shapes[it.key], it.color if it.size else STEEL, True) for it in items], view)
    page = Image.new("RGB", (W, H), "white")
    page.paste(pic, (0, 110))
    dr = ImageDraw.Draw(page)
    dr.text((30, 30), ttl, font=head, fill=(20, 20, 20))
    nsteps = len(plans)
    dr.text((30, 72), f"{nsteps} steps · lengths are cut lengths, lettered as in the cut list", font=small, fill=(90, 90, 90))
    totals: dict[str, int] = {}
    for p in plans:
        if p.fastener and p.joints:
            totals[p.fastener] = totals.get(p.fastener, 0) + len(p.joints) * p.per_joint
    _parts_box(dr, PIC_W + 10, 120, items, totals)
    doc.pages.append(page)

    done: list[Item] = []
    for i, sp in enumerate(plans, 1):
        layers = [(shapes[it.key], it.color, False) for it in done] + \
                 [(shapes[it.key], it.color, True) for it in sp.items]
        pic, zb = render(layers, view)
        page = Image.new("RGB", (W, H), "white")
        page.paste(pic, (0, 110))
        dr = ImageDraw.Draw(page)
        _badge(dr, 52, 55, str(i), (255, 255, 255), 30)
        dr.text((100, 38), sp.title, font=head, fill=(20, 20, 20))
        n_fast = len(sp.joints) * sp.per_joint
        notes = []
        if sp.joints and sp.fastener:
            notes.append(f"{sp.per_joint} screws at each of {len(sp.joints)} joint"
                         f"{'s' if len(sp.joints) != 1 else ''}")
        slid = sorted({v[1] for k, v in sp.slides.items() if v and v[1] != "from above"})
        if slid:
            notes.append("slide in " + ", ".join(slid))
        if notes:
            dr.text((100, 80), "; ".join(notes), font=small, fill=(90, 90, 90))
        _parts_box(dr, PIC_W + 10, 120, sp.items, {sp.fastener: n_fast} if sp.fastener else {})
        for it in sp.items:
            how = sp.slides.get(it.key)
            if how and how[1] != "from above":
                _arrow(dr, _Shift(view, 110), it, how[0])
        for it in sp.items:
            pt = _label_points(view, it, zb)
            if pt:
                _badge(dr, pt[0], pt[1] + 110, it.letter, it.color, 15)
        y = H - 30
        for p in sp.problems:
            dr.text((30, y), "Check: " + p, font=small, fill=(190, 30, 30))
            y -= 26
        doc.pages.append(page)
        done += sp.items
    return doc


class _Shift:
    """A view whose projections are moved down by the page header."""

    def __init__(self, view: View, dy: float):
        self.v, self.dy = view, dy

    def project(self, P):
        Q = self.v.project(P)
        Q[:, 1] += self.dy
        return Q
