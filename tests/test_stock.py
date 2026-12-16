"""mortise.stock: catalogs, members, shop operations, placement, cut lists and the CLI."""
import json
from pathlib import Path

import cadquery as cq
import pytest

from mortise import requirements as rq
from mortise.cli import main
from mortise.stock import (CATALOG, Stock, catalog_ids, cutlist, fmt_in, ft, inch, length, lumber, panel, profile,
                           section, stock)

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "wood_rack_10in"


def slice_x(m, axis, lo, hi):
    """x extent of the member's local shape within a slab across `axis`."""
    slab = (cq.Workplane().box(5000, hi - lo, 5000).translate((0, (lo + hi) / 2, 0)) if axis == "y"
            else cq.Workplane().box(5000, 5000, hi - lo).translate((0, 0, (lo + hi) / 2)))
    bb = m.local.intersect(slab.val()).BoundingBox()
    return round(bb.xmin, 1), round(bb.xmax, 1)


# ---------------------------------------------------------------- units and catalog

def test_lengths_and_fractions():
    assert length("1/8in") == pytest.approx(3.175)
    assert length("9-15/16in") == pytest.approx(252.4125)
    assert length("8ft") == pytest.approx(2438.4)
    assert length("2.4m") == 2400 and length(12) == 12
    assert fmt_in(252.3) == "9-15/16in (+0.1mm)"
    assert fmt_in(13.625 * inch) == "13-5/8in"
    with pytest.raises(ValueError):
        length("two feet")


def test_catalog_records_actual_sizes_and_sources():
    s = section("2x4")
    assert (s.thickness, s.width) == pytest.approx((38.1, 88.9))
    assert profile("plywood_3/4").thickness == pytest.approx(23 / 32 * inch)
    assert all(p.source for p in CATALOG.values())
    assert {"lumber", "sheet", "steel", "aluminium"} <= {p.family for p in CATALOG.values()}
    assert "square_tube_1x1x0.065" in catalog_ids("steel") and "tslot_2020" in catalog_ids("aluminium")
    with pytest.raises(KeyError, match="did you mean"):
        profile("2x44")


@pytest.mark.parametrize("id_", ["2x4", "square_tube_1x1x0.065", "angle_1.5x1.5x0.125", "channel_C3x4.1",
                                 "pipe_sch40_1", "round_bar_0.5", "tslot_2020", "SHS_40x40x3", "C24_47x100"])
def test_every_kind_of_section_builds_at_catalog_size(id_):
    p = profile(id_)
    m = stock(id_, 100)
    assert m.box.size == pytest.approx((100, p.width, p.thickness), abs=1e-6)
    assert 0 < m.volume < 100 * p.width * p.thickness + 1e-6
    assert m.weight > 0


# ---------------------------------------------------------------- operations

@pytest.mark.parametrize("end,across,side,full,short", [
    ("start", "width", "+", (43, 44.4), (-44.4, -43)),
    ("start", "width", "-", (-44.4, -43), (43, 44.4)),
    ("end", "width", "+", (43, 44.4), (-44.4, -43)),
    ("start", "thickness", "+", (18, 19), (-19, -18)),
    ("end", "thickness", "-", (-19, -18), (18, 19)),
])
def test_miter_keeps_the_long_point_on_the_side_asked(end, across, side, full, short):
    m = lumber("2x4", 600).miter(end, 45, across=across, long_side=side)
    axis = "y" if across == "width" else "z"
    i = 0 if end == "start" else 1
    assert abs(slice_x(m, axis, *full)[i]) == pytest.approx(300, abs=0.2)
    assert abs(slice_x(m, axis, *short)[i]) < 300 - 30
    assert m.box.size[0] == pytest.approx(600)          # long point length


def test_notch_dado_rabbet_drill_remove_the_right_volume():
    b = lumber("2x4", 600)
    assert b.volume - b.notch(at=100, width=38.1, depth=19, face="front").volume == pytest.approx(38.1 * 19 * 38.1, rel=1e-6)
    assert b.volume - b.dado(at=0, width=20, depth=5, face="top").volume == pytest.approx(20 * 5 * 88.9, rel=1e-6)
    assert b.volume - b.rabbet("back_bottom", 10, 5).volume == pytest.approx(600 * 50, rel=1e-6)
    assert b.volume - b.drill(at=50, d=10, face="back", depth=20).volume == pytest.approx(3.14159265 * 25 * 20, rel=1e-4)
    with pytest.raises(ValueError, match="runs off"):
        b.notch(at=590, width=20, depth=5).local
    with pytest.raises(ValueError, match="face is"):
        b.notch(at=0, width=1, depth=1, face="side")


def test_rip_and_panels():
    assert lumber("2x4", 300).rip(60).box.size == pytest.approx((300, 60, 38.1))
    with pytest.raises(ValueError):
        stock("square_tube_1x1x0.065", 300).rip(10)
    p = panel("plywood_3/4", x=600, y=400, label="Top")
    assert p.box.size == pytest.approx((600, 400, 23 / 32 * inch))
    with pytest.raises(ValueError, match="sheet stock"):
        stock("plywood_3/4", 600)


# ---------------------------------------------------------------- placement

def test_orient_and_place_by_bounds():
    b = lumber("2x4", 600)
    up = b.orient(length="Z", width="X").place(bottom=0, left=10, front=-5)
    assert up.box.min == pytest.approx((10, -5, 0)) and up.box.size == pytest.approx((88.9, 38.1, 600))
    assert b.orient(length="Y", width="Z").box.size == pytest.approx((38.1, 600, 88.9))
    assert b.orient(length="Z").box.size[2] == pytest.approx(600)
    on = b.place(bottom=up.box.top, x=0, y=0)
    assert on.box.bottom == pytest.approx(600)
    with pytest.raises(ValueError, match="both set"):
        b.place(left=0, right=10)
    with pytest.raises(ValueError, match="perpendicular"):
        b.orient(length="Z", width="Z")
    assert b.rotate("Z", 90).box.size == pytest.approx((88.9, 600, 38.1))


def test_members_work_in_mortise_checks():
    from mortise import clear, touches
    a = lumber("2x4", 300).place(left=0)
    b = lumber("2x4", 300).place(left=a.box.right)
    assert touches(a, b) and clear(a, [b])


# ---------------------------------------------------------------- cut lists

def test_cutlist_packs_reports_and_measures():
    d = {"legs": [lumber("2x4", 30 * inch, label="Leg") for _ in range(4)],
         "rails": [lumber("2x4", 45 * inch, label="Rail").miter("start", 45) for _ in range(2)],
         "top": panel("plywood_3/4", x=48 * inch, y=24 * inch, label="Top"),
         "tube": stock("square_tube_1x1x0.065", 700, label="Upright"), "other": cq.Workplane().box(1, 1, 1)}
    cl = cutlist(d, buy=[Stock("2x4", 8 * ft, price=4.98)], title="bench")
    assert cl.count("2x4") == 3 and not (cl.count("2x4") <= 2)
    assert "needs ≤ 2" in (cl.count("2x4") <= 2).message
    assert cl.count("plywood_3/4") == 1
    md = cl.markdown()
    assert "45° miter at start end" in md and "long point" in md and "| 2x4 | 8ft | 3 | 4.98 | 14.94 |" in md
    assert "Other members (not cut from stock): other" in md
    rows = cl.csv().splitlines()
    assert rows[0].startswith("part,name,qty") and len(rows) == 5
    assert json.loads(cl.json())["algorithm"] == "mortise-cutlist/1"
    assert cl.svg().startswith("<svg")
    # every piece is in exactly one board, and no board is overfull
    assert sorted(p.path for b in cl.boards for p in b.pieces) == sorted(
        p.path for p in cl.pieces if not p.member.is_panel)
    assert all(b.used <= b.length + 1e-6 for b in cl.boards)


def test_cutlist_reports_pieces_too_long_and_is_deterministic():
    long = {"beam": lumber("2x4", 9 * ft, label="Beam")}
    cl = cutlist(long, buy=[Stock("2x4", 8 * ft)])
    assert cl.problems and "longest 2x4 you buy is 8ft" in cl.problems[0]
    assert not cl.fits() and not (cl.count("2x4") <= 5)
    d = {f"p{i}": lumber("2x4", (10 + i) * inch) for i in range(12)}
    assert cutlist(d).json() == cutlist(d).json()


def test_min_waste_picks_the_shorter_stock_when_it_wastes_less():
    d = {"a": lumber("2x4", 46 * inch), "b": lumber("2x4", 46 * inch)}
    cl = cutlist(d, buy=[Stock("2x4", 8 * ft), Stock("2x4", 10 * ft)])
    assert [round(b.length / ft) for b in cl.boards] == [8]
    cl = cutlist(d, buy=[Stock("2x4", 8 * ft), Stock("2x4", 10 * ft)], optimize="min_count")
    assert len(cl.boards) == 1


# ---------------------------------------------------------------- the example and the CLI

def test_cli_cutlist_for_the_rack(capsys, tmp_path):
    out = tmp_path / "plan.csv"
    assert main(["cutlist", str(EXAMPLE / "wood_rack_10in.py"), "--format", "plan-csv", "-o", str(out)]) == 0
    assert out.read_text().startswith("board,stock")
    assert main(["cutlist", str(EXAMPLE / "wood_rack_10in.py"), "-p", "rack_units=6"]) == 0
    md = capsys.readouterr().out
    assert "| A | Front post / Rear post | 4 | 2x4 | 13-5/8in |" in md and "2 lengths" in md
    assert main(["cutlist", str(EXAMPLE / "wood_rack_10in.py"), "--buy", "2x4=4ft"]) == 0
    assert main(["cutlist", str(EXAMPLE / "wood_rack_10in.py"), "-p", "rack_units=60", "--buy", "2x4=8ft"]) == 2


def _run_example(**params):
    rf = rq.load(EXAMPLE / "wood_rack_10in.req.py")
    rf.subject = rq.Subject(rf.subject.build, [params])
    _, results, errors = rq.run(rf)
    assert not errors
    return {k: v[0].status for k, v in results.items()}


def test_rack_example_passes_and_its_requirements_catch_defects():
    ok = _run_example(rack_units=6)
    assert all(s in ("pass", "manual") for s in ok.values()), ok
    assert _run_example(rack_units=6, gear_width=9 * inch)["R1"] == "fail"
    assert _run_example(rack_units=20)["R9"] == "fail"
    assert _run_example(rack_units=6, play=0.5)["R4"] == "fail"


# ---------------------------------------------------------------- assembly instructions

def _rack():
    import importlib.util
    import sys
    sys.path.insert(0, str(EXAMPLE))
    spec = importlib.util.spec_from_file_location("wood_rack_10in_mod", EXAMPLE / "wood_rack_10in.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_instruction_plan_follows_the_design_and_checks_each_step():
    from mortise.instructions import plan
    mod = _rack()
    built = mod.build()
    items, steps = plan(built, mod.INSTRUCTIONS, cutlist(built))
    assert [s.title for s in steps][0] == "Build the left side" and len(steps) == 5
    assert sorted(i.key for s in steps for i in s.items) == sorted(i.key for i in items)
    assert "gear" not in {i.key for i in items}
    assert all(not s.problems for s in steps)
    # butt joints only (an edge meeting an edge isn't one); the rails screw to the posts only
    assert [len(s.joints) for s in steps] == [4, 4, 4, 4, 2]
    rails = steps[-1]
    assert {v[1] for v in rails.slides.values()} == {"from the front"}     # the top crosspiece is in the way
    bad = dict(mod.INSTRUCTIONS, steps=[("Rails", ["left_rail"]), ("Everything", [k for k in mod.INSTRUCTIONS["steps"][0][1]])])
    _, steps = plan(built, bad, cutlist(built))
    assert any("never added" in p for s in steps for p in s.problems)


def test_wrong_order_is_reported():
    from mortise.instructions import plan
    a = lumber("2x4", 300, label="Bottom").place(bottom=0, x=0, y=0)
    lid = lumber("2x4", 300, label="Lid").place(bottom=100, x=0, y=0)
    box = panel("plywood_3/4", x=400, y=200, label="Wall").orient(length="X", width="Z")
    front = box.place(front=a.box.back, x=0, bottom=0)
    back = box.place(back=a.box.front, x=0, bottom=0)
    mid = lumber("2x2", 300, label="Cleat").place(bottom=a.box.top, x=0, y=0)
    end = lumber("2x4", 200, label="End").orient(length="Z", width="Y")
    built = {"a": a, "front": front, "back": back, "ends": [end.place(left=150, y=0, bottom=0),
                                                            end.place(right=-150, y=0, bottom=0)],
             "lid": lid.place(bottom=a.box.top + 40, x=0, y=0), "mid": mid}
    _, steps = plan(built, {"steps": [("Base", ["a"]), ("Walls", ["front", "back", "ends"]),
                                      ("Lid", ["lid"]), ("Cleat", ["mid"])]}, cutlist(built))
    # the cleat sits under the lid between the walls: it can't get in once the lid is on
    assert any("can't slide into place" in p for p in steps[3].problems)


def test_instructions_cli_writes_pdf_and_html(tmp_path):
    pdf, html = tmp_path / "rack.pdf", tmp_path / "rack.html"
    assert main(["instructions", str(EXAMPLE / "wood_rack_10in.py"), "-o", str(pdf)]) == 0
    assert pdf.read_bytes()[:5] == b"%PDF-" and pdf.read_bytes().count(b"/Type /Page\n") + \
        pdf.read_bytes().count(b"/Type /Page\r") + pdf.read_bytes().count(b"/Type /Page ") >= 1
    assert main(["instructions", str(EXAMPLE / "wood_rack_10in.py"), "--auto", "-p", "rack_units=4",
                 "-o", str(html)]) == 0
    text = html.read_text()
    assert text.count("<section>") == 6 and 'alt="Step 1: Add 2 x Front post and 2 x Rear post"' in text
