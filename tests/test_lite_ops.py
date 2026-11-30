"""LK-030: the Lite kernel records the operations a build runs, for the workbench's overlays (WB-035).

Checks the recorded entries (kind, source span, values, boxes) and their `uses`: which members
show each entry, and where, after every later move.
"""
from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("manifold3d")

from mortise import lite  # noqa: E402
from mortise.lite import _ops, _runner  # noqa: E402

PEG = '''import cadquery as cq


def peg():
    s = (cq.Workplane("XY").box(10, 10, 40)
         .translate((0, 0, 20))
         .rotate((0, 0, 20), (1, 0, 20), 90))
    return s


def build():
    a = peg()
    b = peg().translate((100, 0, 0))
    unused = cq.Workplane("XY").box(1, 1, 1)
    return {"a": a, "b": b}
'''


def _build(src: str, **kw) -> dict:
    r = _runner.build({"part.py": src}, "part.py", **kw)
    assert r["diagnostics"] == [], r["diagnostics"]
    return r


def _at(r: dict, line: int) -> list[dict]:
    return [o for o in r["ops"] if o["span"]["start"][0] == line]


def _apply(m, p):
    return [m[4 * i] * p[0] + m[4 * i + 1] * p[1] + m[4 * i + 2] * p[2] + m[4 * i + 3] for i in range(3)]


def test_entries_kinds_and_spans():
    r = _build(PEG)
    assert [o["kind"] for o in r["ops"]] == ["box", "move", "rotate", "box", "move", "rotate", "move", "box"]
    box, move, rot = r["ops"][:3]
    # each call in a chain has its own span, from the method's name to its closing parenthesis
    assert box["span"] == {"file": "part.py", "start": [5, 29], "end": [5, 43]}
    assert move["span"] == {"file": "part.py", "start": [6, 11], "end": [6, 31]}
    assert rot["span"]["start"] == [7, 11] and rot["span"]["end"] == [7, 44]
    assert box["size"] == [10, 10, 40] and box["after"] == {"min": [-5, -5, -20], "max": [5, 5, 20]}
    assert move["vector"] == [0, 0, 20]
    assert move["before"]["min"][2] == -20 and move["after"]["min"][2] == 0
    assert rot["origin"] == [0, 0, 20] and rot["dir"] == [1, 0, 0] and rot["angle_deg"] == 90
    assert r["ops_dropped"] == 0


def test_uses_follow_every_later_move():
    r = _build(PEG)
    # peg() ran twice: two entries per line, one for member a and one for member b
    for line in (5, 6, 7):
        entries = _at(r, line)
        assert [[u["node"] for u in o["uses"]] for o in entries] == [["a"], ["b"]]
    box_a, box_b = _at(r, 5)
    # the box's own outline, placed where each member shows it: rotated 90° about X through z = 20
    corner_a = _apply(box_a["uses"][0]["m"], [5, 5, 20])
    corner_b = _apply(box_b["uses"][0]["m"], [5, 5, 20])
    assert corner_a == pytest.approx([5, -20, 25])
    assert corner_b == pytest.approx([105, -20, 25])                     # plus build()'s translate
    (move_b,) = _at(r, 13)
    assert move_b["kind"] == "move" and move_b["vector"] == [100, 0, 0]
    assert [u["node"] for u in move_b["uses"]] == ["b"]
    assert move_b["uses"][0]["m"] == [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0]
    (unused,) = _at(r, 14)
    assert unused["uses"] == []                                           # not part of the model shown


def test_holes_one_entry_per_point_with_the_drill_axis():
    src = Path(__file__).resolve().parents[1].joinpath("examples", "bracket", "bracket.py").read_text()
    r = _runner.build({"bracket.py": src}, "bracket.py")
    holes = [o for o in r["ops"] if o["kind"] == "hole"]
    assert len(holes) == 4 and {o["span"]["start"][0] for o in holes} == {16}
    assert sorted((o["origin"][0], o["origin"][2]) for o in holes) == [(-10, 15), (-10, 45), (10, 15), (10, 45)]
    for o in holes:
        assert o["dir"] == [0, 1, 0]                       # drilled from the front face, into the part
        assert o["diameter"] == 4.5 and o["cbore_diameter"] == 9 and o["cbore_depth"] == 2
        assert len(o["operands"]) == 1 and [u["node"] for u in o["uses"]] == ["bracket"]
    (ext,) = [o for o in r["ops"] if o["kind"] == "extrude"]
    assert ext["vector"] == [5, 0, 0] and ext["length"] == 5 and len(ext["outline"]) == 3
    assert [o["kind"] for o in r["ops"] if o["kind"] == "union"] == ["union", "union"]


def test_solids_at_several_points_and_booleans():
    src = '''import cadquery as cq

def build():
    plate = cq.Workplane("XY").box(100, 60, 5)
    pins = cq.Workplane("XY").rarray(40, 20, 2, 2).cylinder(10, 2)
    slot = cq.Workplane("XY").rect(20, 8).extrude(10).translate((0, 0, -5))
    return plate.union(pins).cut(slot)
'''
    r = _build(src)
    cyl = _at(r, 5)
    assert len(cyl) == 4 and all(o["kind"] == "cylinder" and o["radius"] == 2 for o in cyl)
    assert all(o["after"] == {"min": [-2, -2, -5], "max": [2, 2, 5]} for o in cyl)      # outline in its own frame
    assert sorted(tuple(o["uses"][0]["m"][3::4]) for o in cyl) == [(-20, -10, 0), (-20, 10, 0), (20, -10, 0), (20, 10, 0)]
    union, cut = _at(r, 7)
    assert union["kind"] == "union" and len(union["operands"]) == 2      # the plate and the pins (one compound)
    assert cut["kind"] == "subtract" and len(cut["operands"]) == 1
    assert all([u["node"] for u in o["uses"]] == ["result"] for o in r["ops"])


def test_nested_calls_are_part_of_the_outer_call():
    src = '''import cadquery as cq

def build():
    half = cq.Workplane("XY").box(10, 10, 10, centered=False)
    return half.mirror("YZ", union=True)
'''
    r = _build(src)
    assert [o["kind"] for o in r["ops"]] == ["box", "mirror"]            # mirror's own union isn't listed
    mirror = r["ops"][1]
    assert mirror["dir"] == [1, 0, 0] and mirror["after"]["min"][0] == -10
    # the box shows twice in the result: as it was and mirrored
    box = r["ops"][0]
    assert sorted(u["m"][0] for u in box["uses"]) == [-1, 1]


def test_columns_count_characters_not_bytes():
    src = '# größe\nimport cadquery as cq\n\ndef build():\n    w = "ä"; b = cq.Workplane("XY").box(1, 1, 1)\n    return b\n'
    r = _build(src)
    (box,) = r["ops"]
    line = src.splitlines()[4]
    assert box["span"]["start"] == [5, line.index("box") + 1]
    assert box["span"]["end"] == [5, len(line)]


def test_operators_and_helper_files():
    lib = 'import cadquery as cq\n\ndef block(x):\n    return cq.Workplane("XY").box(x, x, x)\n'
    main = 'from lib import block\n\ndef build():\n    return block(4) - block(2)\n'
    r = _runner.build({"part.py": main, "lib.py": lib}, "part.py")
    assert r["diagnostics"] == []
    kinds = [(o["kind"], o["span"]["file"], o["span"]["start"][0]) for o in r["ops"]]
    assert kinds == [("box", "lib.py", 4), ("box", "lib.py", 4), ("subtract", "part.py", 4)]


def test_limits(monkeypatch):
    monkeypatch.setattr(_ops, "MAX_OPS", 3)
    monkeypatch.setattr(_ops, "MAX_USES", 2)
    src = '''import cadquery as cq

def build():
    parts = []
    for i in range(5):
        parts.append(cq.Workplane("XY").box(1, 1, 1).translate((3 * i, 0, 0)))
    return parts[0].union(parts[1]).union(parts[2])
'''
    r = _build(src)
    assert len(r["ops"]) == 3 and r["ops_dropped"] == 9
    src2 = '''import cadquery as cq

def build():
    return cq.Workplane("XY").rarray(5, 1, 4, 1).box(1, 1, 1)
'''
    monkeypatch.setattr(_ops, "MAX_OPS", 4096)
    r = _build(src2)
    # 4 entries, each shown once: the per-entry cap doesn't apply across entries
    assert len(r["ops"]) == 4 and all(len(o["uses"]) == 1 for o in r["ops"])


def test_uses_per_entry_are_capped():
    src = '''import cadquery as cq

def build():
    b = cq.Workplane("XY").box(1, 1, 1)
    out = b
    for i in range(1, 70):
        out = out.union(b.translate((2 * i, 0, 0)))
    return out
'''
    r = _build(src)
    box = r["ops"][0]
    assert len(box["uses"]) == 64 and box["uses_dropped"] == 6


def test_nothing_is_recorded_outside_a_build():
    with lite.activate():
        import cadquery as cq
        s = cq.Workplane("XY").box(1, 1, 1).translate((1, 0, 0)).val()
    assert s._lin == {}
