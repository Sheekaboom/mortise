"""Stock catalogs: what you can buy, by the name you buy it by, with its ACTUAL size.

Nominal names ("2x4", "3/4 plywood") are only keys. Every entry records the real cross-section
(a US 2x4 is 1-1/2 x 3-1/2 in; most "3/4" plywood is 23/32 in) and where the numbers come from.
Sizes are in mm. Purchasable lengths are typical retail lengths, not a promise: pass your own with
`Stock(...)` when you know what your yard sells.

Section shapes are the catalog's nominal geometry:
- lumber and flat bar are sharp-cornered rectangles (real lumber has eased 1/8 in edges);
- tubes are sharp-cornered (real tube has an outside corner radius of about 2 x wall);
- channels have uniform flanges at the average flange thickness (real flanges taper);
- T-slot extrusions are simplified: the outline, four slots and the centre bore, no undercuts.
These matter for looks and for checks within a millimetre of a corner, not for cut lists.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .units import ft, inch

# kind:
#   rect        solid rectangle, width (Y) x thickness (Z)            lumber, flat bar, square bar
#   tube        hollow rectangle, wall                                square/rect tube
#   round_tube  hollow circle, width = OD, wall                       round tube, pipe
#   round_bar   solid circle, width = OD
#   angle       L, legs width (Y) and thickness (Z), wall
#   channel     C, web width (Y) and flange height (Z), web/flange thickness
#   tslot       aluminium T-slot extrusion (simplified)
#   sheet       sheet goods: thickness only; panels give their own x and y


@dataclass(frozen=True)
class Material:
    name: str
    density: float          # kg/m³
    modulus: float          # Pa (Young's modulus along the length / grain)
    color: str


MATERIALS = {
    "softwood_spf": Material("softwood (SPF)", 420.0, 9.6e9, "#c8a165"),
    "softwood_c24": Material("softwood (C24)", 420.0, 11.0e9, "#c8a165"),
    "plywood": Material("plywood", 600.0, 8.0e9, "#d9b77e"),
    "birch_plywood": Material("birch plywood", 680.0, 9.0e9, "#e3c99a"),
    "mdf": Material("MDF", 750.0, 4.0e9, "#a68a64"),
    "osb": Material("OSB", 620.0, 5.0e9, "#c9a46a"),
    "hardboard": Material("hardboard", 950.0, 4.5e9, "#7b5b3a"),
    "steel": Material("steel", 7850.0, 200.0e9, "#8a9097"),
    "aluminium": Material("aluminium 6061/6063", 2700.0, 69.0e9, "#c4c9cf"),
}


@dataclass(frozen=True)
class Profile:
    """A catalog cross-section (or sheet), and the lengths or sheet sizes it is sold in."""

    id: str
    family: str                 # lumber | sheet | steel | aluminium
    kind: str
    width: float                # mm, along the member's Y (sheet: 0)
    thickness: float            # mm, along the member's Z
    wall: float = 0.0           # mm: tube/angle/channel wall; channel web
    flange: float = 0.0         # mm: channel flange thickness
    material: str = "softwood_spf"
    nominal: str = ""           # how it's sold, e.g. "2x4", "3/4 in plywood"
    region: str = "US"
    units: str = "in"           # how the cut list shows lengths
    lengths: tuple = ()         # mm, purchasable lengths (linear stock)
    sheets: tuple = ()          # (x, y) mm, purchasable sheet sizes
    source: str = ""

    @property
    def is_sheet(self) -> bool:
        return self.kind == "sheet"

    @property
    def mat(self) -> Material:
        return MATERIALS[self.material]

    def describe(self) -> str:
        """The actual section, as a builder reads it: "1-1/2 x 3-1/2in", "1 x 1 x 0.065in wall"."""
        from .units import _frac
        if self.units == "in":
            f = lambda v: _frac(v / inch, 32)  # noqa: E731
            dec = lambda v: f"{v / inch:.3f}".rstrip("0").rstrip(".")  # noqa: E731
            u = "in"
        else:
            f = dec = lambda v: f"{v:g}"  # noqa: E731
            u = "mm"
        if self.kind == "sheet":
            return f"{f(self.thickness)}{u} thick"
        if self.kind == "rect":
            return f"{f(self.thickness)} x {f(self.width)}{u}"
        if self.kind in ("round_tube",):
            return f"{dec(self.width)}{u} OD x {dec(self.wall)}{u} wall"
        if self.kind == "round_bar":
            return f"{f(self.width)}{u} dia"
        if self.kind == "channel":
            return f"{dec(self.width)} x {dec(self.thickness)}{u}, web {dec(self.wall)}, flange {dec(self.flange)}"
        if self.kind == "tslot":
            return f"{dec(self.width)} x {dec(self.thickness)}{u} T-slot"
        return f"{dec(self.width)} x {dec(self.thickness)}{u} x {dec(self.wall)}{u} wall"


CATALOG: dict[str, Profile] = {}


def _add(p: Profile) -> None:
    if p.id in CATALOG:
        raise ValueError(f"duplicate catalog id {p.id}")
    CATALOG[p.id] = p


# ------------------------------------------------------------------ lumber, US / Canada
_PS20 = "American Softwood Lumber Standard (NIST PS 20), dressed dry sizes"
_US_2X_LEN = tuple(x * ft for x in (8, 10, 12, 14, 16))
_US_1X_LEN = tuple(x * ft for x in (6, 8, 10, 12))
for nom, t, w in [("1x2", .75, 1.5), ("1x3", .75, 2.5), ("1x4", .75, 3.5), ("1x6", .75, 5.5), ("1x8", .75, 7.25),
                  ("1x10", .75, 9.25), ("1x12", .75, 11.25), ("5/4x6", 1.0, 5.5),
                  ("2x2", 1.5, 1.5), ("2x3", 1.5, 2.5), ("2x4", 1.5, 3.5), ("2x6", 1.5, 5.5), ("2x8", 1.5, 7.25),
                  ("2x10", 1.5, 9.25), ("2x12", 1.5, 11.25), ("4x4", 3.5, 3.5), ("4x6", 3.5, 5.5), ("6x6", 5.5, 5.5)]:
    _add(Profile(nom, "lumber", "rect", w * inch, t * inch, nominal=nom, source=_PS20,
                 lengths=_US_1X_LEN if nom.startswith(("1x", "5/4")) else _US_2X_LEN))
# Precut studs, bought by name.
_add(Profile("2x4_stud_92-5/8", "lumber", "rect", 3.5 * inch, 1.5 * inch, nominal="2x4 precut stud",
             lengths=(92.625 * inch,), source=_PS20 + "; precut stud length for 8ft walls"))
_add(Profile("2x4_stud_104-5/8", "lumber", "rect", 3.5 * inch, 1.5 * inch, nominal="2x4 precut stud",
             lengths=(104.625 * inch,), source=_PS20 + "; precut stud length for 9ft walls"))

# ------------------------------------------------------------------ lumber, UK / EU (metric)
_EN336 = "EN 336 / BS 4978 regularised and CLS sizes"
_EU_LEN = (2400.0, 3000.0, 3600.0, 4200.0, 4800.0)
for nom, t, w in [("CLS_38x63", 38, 63), ("CLS_38x89", 38, 89), ("CLS_38x140", 38, 140),
                  ("C24_47x75", 47, 75), ("C24_47x100", 47, 100), ("C24_47x125", 47, 125),
                  ("C24_47x150", 47, 150), ("C24_47x175", 47, 175), ("C24_47x200", 47, 200),
                  ("C24_47x225", 47, 225), ("PSE_18x44", 18, 44), ("PSE_18x69", 18, 69), ("PSE_18x94", 18, 94),
                  ("PSE_18x119", 18, 119), ("PSE_18x144", 18, 144)]:
    _add(Profile(nom, "lumber", "rect", float(w), float(t), material="softwood_c24", nominal=nom.replace("_", " "),
                 region="EU", units="mm", lengths=_EU_LEN, source=_EN336))

# ------------------------------------------------------------------ sheet goods
_US_SHEET = ((96 * inch, 48 * inch),)
_US_SHEET_HALF = ((96 * inch, 48 * inch), (48 * inch, 48 * inch), (48 * inch, 24 * inch))
_EU_SHEET = ((2440.0, 1220.0),)
_PS1 = "US PS 1 / PS 2 panel sizes; actual thickness as sold (sanded/sized 'nominal minus 1/32')"
for nom, t, mat, sheets in [("plywood_1/4", 7 / 32, "plywood", _US_SHEET_HALF), ("plywood_3/8", 11 / 32, "plywood", _US_SHEET),
                            ("plywood_1/2", 15 / 32, "plywood", _US_SHEET_HALF), ("plywood_5/8", 19 / 32, "plywood", _US_SHEET),
                            ("plywood_3/4", 23 / 32, "plywood", _US_SHEET_HALF), ("osb_7/16", 7 / 16, "osb", _US_SHEET),
                            ("osb_23/32", 23 / 32, "osb", _US_SHEET), ("mdf_1/4", .25, "mdf", _US_SHEET),
                            ("mdf_1/2", .5, "mdf", _US_SHEET), ("mdf_3/4", .75, "mdf", _US_SHEET_HALF),
                            ("hardboard_1/8", .125, "hardboard", _US_SHEET)]:
    _add(Profile(nom, "sheet", "sheet", 0.0, t * inch, material=mat,
                 nominal=nom.replace("_", " ").replace("plywood", "plywood").replace(" ", " ") + " in",
                 sheets=sheets, source=_PS1))
for t in (3, 6, 9, 12, 15, 18, 24):
    _add(Profile(f"baltic_birch_{t}mm", "sheet", "sheet", 0.0, float(t), material="birch_plywood",
                 nominal=f"Baltic birch {t}mm", region="EU", units="mm", sheets=((1525.0, 1525.0),),
                 source="Baltic (Russian/Latvian) birch plywood, 5 x 5 ft (1525 mm) sheets"))
for t in (6, 9, 12, 18, 25):
    _add(Profile(f"mdf_{t}mm", "sheet", "sheet", 0.0, float(t), material="mdf", nominal=f"MDF {t}mm",
                 region="EU", units="mm", sheets=_EU_SHEET, source="EN 622-5 MDF, 2440 x 1220 mm sheets"))
for t in (9, 12, 18):
    _add(Profile(f"plywood_{t}mm", "sheet", "sheet", 0.0, float(t), material="plywood", nominal=f"plywood {t}mm",
                 region="EU", units="mm", sheets=_EU_SHEET, source="EN 636 plywood, 2440 x 1220 mm sheets"))
for t in (0.063, 0.125):
    _add(Profile(f"al_sheet_{t:g}", "sheet", "sheet", 0.0, t * inch, material="aluminium",
                 nominal=f"5052 aluminium sheet {t:g} in", sheets=((96 * inch, 48 * inch), (48 * inch, 24 * inch)),
                 source="ASTM B209 5052-H32 sheet"))

# ------------------------------------------------------------------ steel, US (inch)
_A500 = "ASTM A500 / A513 structural and mechanical tube, nominal OD x wall"
_A36 = "ASTM A36 hot-rolled shapes (AISC Steel Construction Manual dimensions)"
_STEEL_LEN = (20 * ft, 24 * ft, 10 * ft, 8 * ft, 6 * ft, 4 * ft)
_SHORT_LEN = (20 * ft, 12 * ft, 8 * ft, 6 * ft, 4 * ft, 3 * ft)


def _steel(id_, kind, w, t, wall=0.0, flange=0.0, src=_A500, nominal=None, lengths=_STEEL_LEN):
    _add(Profile(id_, "steel", kind, w * inch, t * inch, wall * inch, flange * inch, material="steel",
                 nominal=nominal or id_.replace("_", " "), lengths=lengths, source=src))


for w, h, wall in [(1, 1, .065), (1, 1, .083), (1, 1, .120), (1.25, 1.25, .083), (1.5, 1.5, .083), (1.5, 1.5, .120),
                   (2, 2, .083), (2, 2, .120), (2, 2, .188), (2, 2, .250), (3, 3, .188), (4, 4, .250)]:
    _steel(f"square_tube_{w:g}x{h:g}x{wall:g}", "tube", w, h, wall)
for w, h, wall in [(2, 1, .083), (2, 1, .120), (3, 1, .120), (3, 2, .120), (4, 2, .120), (4, 2, .188), (6, 2, .188)]:
    _steel(f"rect_tube_{w:g}x{h:g}x{wall:g}", "tube", w, h, wall)
for od, wall in [(.75, .065), (1, .065), (1, .120), (1.25, .083), (1.5, .083), (1.5, .120), (2, .120)]:
    _steel(f"round_tube_{od:g}x{wall:g}", "round_tube", od, od, wall)
# Schedule 40 pipe (ASME B36.10): NPS -> OD, wall.
for nps, od, wall in [("1/2", .840, .109), ("3/4", 1.050, .113), ("1", 1.315, .133), ("1-1/4", 1.660, .140),
                      ("1-1/2", 1.900, .145), ("2", 2.375, .154), ("3", 3.500, .216)]:
    _steel(f"pipe_sch40_{nps}", "round_tube", od, od, wall, src="ASME B36.10 schedule 40 pipe (NPS -> OD, wall)",
           nominal=f"{nps} in sch 40 pipe", lengths=(21 * ft, 10 * ft, 5 * ft))
for leg_a, leg_b, wall in [(1, 1, .125), (1.25, 1.25, .125), (1.5, 1.5, .125), (1.5, 1.5, .1875), (2, 2, .125),
                           (2, 2, .1875), (2, 2, .25), (3, 3, .25)]:
    _steel(f"angle_{leg_a:g}x{leg_b:g}x{wall:g}", "angle", leg_a, leg_b, wall, src=_A36)
# American Standard channels: depth, flange width, web, average flange thickness.
for name, d, bf, tw, tf in [("C3x4.1", 3.0, 1.410, .170, .273), ("C4x5.4", 4.0, 1.580, .184, .296),
                            ("C5x6.7", 5.0, 1.750, .190, .320), ("C6x8.2", 6.0, 1.920, .200, .343)]:
    _steel(f"channel_{name}", "channel", d, bf, tw, tf, src=_A36, nominal=name)
for w, t in [(1, .125), (1, .1875), (1, .25), (1.5, .125), (1.5, .25), (2, .125), (2, .25), (2, .375), (3, .25),
             (4, .25)]:
    _steel(f"flat_bar_{w:g}x{t:g}", "rect", w, t, src=_A36, lengths=_SHORT_LEN)
for d in (.25, .375, .5, .625, .75, 1.0):
    _steel(f"round_bar_{d:g}", "round_bar", d, d, src="ASTM A36 / 1018 cold-drawn round bar", lengths=_SHORT_LEN)
for d in (.5, .75, 1.0):
    _steel(f"square_bar_{d:g}", "rect", d, d, src="ASTM A36 square bar", lengths=_SHORT_LEN)

# ------------------------------------------------------------------ steel, EU (metric)
_EN10219 = "EN 10219 cold-formed hollow sections (SHS/RHS), nominal sizes"
for w, h, wall in [(20, 20, 2), (25, 25, 2), (30, 30, 2), (40, 40, 2), (40, 40, 3), (50, 50, 3), (60, 60, 3),
                   (80, 80, 4)]:
    _add(Profile(f"SHS_{w}x{h}x{wall}", "steel", "tube", float(w), float(h), float(wall), material="steel",
                 nominal=f"SHS {w}x{h}x{wall}", region="EU", units="mm", lengths=(6000.0, 3000.0), source=_EN10219))
for w, h, wall in [(40, 20, 2), (50, 25, 2.5), (60, 40, 3), (80, 40, 3), (100, 50, 4)]:
    _add(Profile(f"RHS_{w}x{h}x{wall:g}", "steel", "tube", float(w), float(h), float(wall), material="steel",
                 nominal=f"RHS {w}x{h}x{wall:g}", region="EU", units="mm", lengths=(6000.0, 3000.0), source=_EN10219))
for a, wall in [(20, 3), (30, 3), (40, 4), (50, 5), (60, 6)]:
    _add(Profile(f"L_{a}x{a}x{wall}", "steel", "angle", float(a), float(a), float(wall), material="steel",
                 nominal=f"L {a}x{a}x{wall}", region="EU", units="mm", lengths=(6000.0, 3000.0),
                 source="EN 10056 equal-leg angle"))
for w, t in [(20, 3), (25, 5), (30, 5), (40, 5), (50, 6), (60, 8)]:
    _add(Profile(f"FL_{w}x{t}", "steel", "rect", float(w), float(t), material="steel", nominal=f"flat {w}x{t}",
                 region="EU", units="mm", lengths=(6000.0, 3000.0), source="EN 10058 hot-rolled flat bar"))

# ------------------------------------------------------------------ aluminium
_AL = "6061-T6 / 6063-T52 aluminium extrusions, nominal size x wall"
_AL_LEN = (12 * ft, 8 * ft, 6 * ft, 4 * ft)
for w, h, wall in [(.75, .75, .0625), (1, 1, .0625), (1, 1, .125), (1.5, 1.5, .125), (2, 2, .125), (2, 1, .125)]:
    _add(Profile(f"al_{'square' if w == h else 'rect'}_tube_{w:g}x{h:g}x{wall:g}", "aluminium", "tube", w * inch,
                 h * inch, wall * inch, material="aluminium", lengths=_AL_LEN, source=_AL,
                 nominal=f"aluminium tube {w:g}x{h:g}x{wall:g}"))
for a, wall in [(.75, .0625), (1, .125), (1.5, .125), (2, .125)]:
    _add(Profile(f"al_angle_{a:g}x{a:g}x{wall:g}", "aluminium", "angle", a * inch, a * inch, wall * inch,
                 material="aluminium", lengths=_AL_LEN, source=_AL, nominal=f"aluminium angle {a:g}x{a:g}x{wall:g}"))
for w, t in [(.75, .125), (1, .125), (1, .25), (1.5, .25), (2, .25)]:
    _add(Profile(f"al_flat_bar_{w:g}x{t:g}", "aluminium", "rect", w * inch, t * inch, material="aluminium",
                 lengths=_AL_LEN, source=_AL, nominal=f"aluminium flat {w:g}x{t:g}"))
for od, wall in [(.75, .065), (1, .065), (1, .125)]:
    _add(Profile(f"al_round_tube_{od:g}x{wall:g}", "aluminium", "round_tube", od * inch, od * inch, wall * inch,
                 material="aluminium", lengths=_AL_LEN, source=_AL, nominal=f"aluminium round tube {od:g}x{wall:g}"))
# T-slot: (id, width, height, slot opening, slot depth, bore) mm. Sold cut to length or in long bars.
for id_, w, h, slot, depth, bore, src in [
        ("tslot_2020", 20, 20, 6.2, 6.0, 4.2, "20 mm series (B-type, 6 mm slot) T-slot"),
        ("tslot_2040", 40, 20, 6.2, 6.0, 4.2, "20 mm series (B-type, 6 mm slot) T-slot"),
        ("tslot_3030", 30, 30, 8.2, 9.0, 6.8, "30 mm series (B-type, 8 mm slot) T-slot"),
        ("tslot_4040", 40, 40, 8.2, 12.0, 6.8, "40 mm series (I-type, 8 mm slot) T-slot"),
        ("tslot_1010", 25.4, 25.4, 6.6, 7.1, 5.3, "80/20 1010 (1 in, 10 series) T-slot"),
        ("tslot_1020", 50.8, 25.4, 6.6, 7.1, 5.3, "80/20 1020 (1 x 2 in, 10 series) T-slot")]:
    imperial = id_ in ("tslot_1010", "tslot_1020")
    _add(Profile(id_, "aluminium", "tslot", float(w), float(h), slot, depth, material="aluminium",
                 nominal=id_.replace("tslot_", "T-slot "), region="US" if imperial else "EU",
                 units="in" if imperial else "mm",
                 lengths=(97 * inch, 72 * inch, 48 * inch) if imperial else (2000.0, 1500.0, 1000.0),
                 source=src + f"; simplified section (outline, slots, {bore} mm bore)"))


def profile(id: str) -> Profile:
    """The catalog entry for `id`, e.g. "2x4", "plywood_3/4", "square_tube_1x1x0.065", "tslot_2020"."""
    p = CATALOG.get(id)
    if p is None:
        import difflib
        near = difflib.get_close_matches(id, CATALOG, n=5, cutoff=0.4)
        raise KeyError(f"no stock {id!r} in the catalog" + (f"; did you mean {', '.join(near)}?" if near else
                                                             "; see mortise.stock.catalog_ids()"))
    return p


def catalog_ids(family: str | None = None, region: str | None = None) -> list[str]:
    """Catalog ids, optionally only one family ("lumber", "sheet", "steel", "aluminium") or region."""
    return [k for k, p in CATALOG.items() if (family is None or p.family == family)
            and (region is None or p.region == region)]


def custom(id: str, kind: str = "rect", *, width: float, thickness: float = 0.0, wall: float = 0.0,
           flange: float = 0.0, material: str = "softwood_spf", lengths=(), sheets=(), units: str = "in",
           family: str | None = None, nominal: str | None = None, source: str = "custom") -> Profile:
    """Add a profile the catalog lacks (a hardwood board, a local size). Sizes in mm.

    `custom("oak_4/4x6", width=5.5*inch, thickness=13/16*inch, material="softwood_spf", lengths=(8*ft,))`
    """
    if material not in MATERIALS:
        raise KeyError(f"no material {material!r}; use one of {', '.join(MATERIALS)}")
    fam = family or ("sheet" if kind == "sheet" else {"steel": "steel", "aluminium": "aluminium"}.get(material, "lumber"))
    p = Profile(id, fam, kind, float(width), float(thickness), float(wall), float(flange), material,
                nominal or id, "custom", units, tuple(lengths), tuple(sheets), source)
    CATALOG[id] = p
    return p
