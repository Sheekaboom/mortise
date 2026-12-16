"""mortise.stock: lumber, sheet goods, steel and aluminium, shop operations, and cut lists.

    from mortise.stock import lumber, panel, stock, section, cutlist, Stock, inch, ft

    s = section("2x4")                                   # actual: 38.1 x 88.9 mm
    leg = lumber("2x4", 30 * inch, label="Leg").orient(length="Z").place(bottom=0, x=0, y=0)
    top = panel("plywood_3/4", x=48 * inch, y=24 * inch, label="Top").place(bottom=leg.box.top)
    rail = stock("square_tube_1x1x0.065", 600, label="Rail").miter("start", 45)

    def build():
        return {"leg": leg, "top": top, "rail": rail}  # members go to mortise like any shape

    print(cutlist(build(), kerf=1/8 * inch, buy=[Stock("2x4", 8 * ft, price=4.98)]).markdown())

See docs/stock-card.md. `mortise cutlist design.py` prints the cut list from the command line.
"""
from .catalog import CATALOG, MATERIALS, Profile, catalog_ids, custom, profile
from .cutlist import ALGORITHM, CutList, Stock, cutlist
from .member import Bounds, Member, aluminium, assembly, lumber, members, panel, section, steel, stock
from .units import cm, fmt_in, fmt_mm, ft, inch, length, m, mm

__all__ = ["ALGORITHM", "CATALOG", "MATERIALS", "Bounds", "CutList", "Member", "Profile", "Stock", "aluminium",
           "assembly", "catalog_ids", "cm", "custom", "cutlist", "fmt_in", "fmt_mm", "ft", "inch", "length",
           "lumber", "m", "members", "mm", "panel", "profile", "section", "steel", "stock"]
