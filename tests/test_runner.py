"""`mortise test`: requirement files, exit codes, approval, recording, --locked."""
import json
import textwrap
from pathlib import Path

from mortise.cli import main

DESIGN = textwrap.dedent('''
    import cadquery as cq
    def build(width=40.0):
        floor = cq.Workplane().box(width, 50, 2).translate((0, 25, -1))
        stop = cq.Workplane().box(width, 2, 10).translate((0, 49, 5))
        block = cq.Workplane().box(18, 30, 8).translate((0, 25, 4))
        return {"floor": floor, "stop": stop, "block": block, "screws": []}
''')

REQS = textwrap.dedent('''
    from mortise import require, subject, manual, insertable, retained, clear, box, matches, Y
    import shelf
    s = subject(shelf.build, variants=[{"width": 40.0}, {"width": 60.0}])
    BLOCK = box((0, 18), (0, 30), (0, 8), name="block fixture")
    require("R1", lambda m: matches(m.block, BLOCK), text="Holds the block")
    require("R2", lambda m: insertable(m.block, into=[m.floor, m.stop], frm=-Y), text="It slides out the front")
    require("R3", lambda m: insertable(m.block, into=[m.floor, m.stop], frm=Y), text="It slides out the back")
    require("R4", manual("Shake it"), text="It doesn't rattle", priority="should")
''')


def setup(tmp_path: Path, reqs=REQS) -> Path:
    (tmp_path / "shelf.py").write_text(DESIGN)
    f = tmp_path / "shelf.req.py"
    f.write_text(reqs)
    return f


def run(capsys, *args) -> tuple[int, dict]:
    code = main(["test", *args, "--json"])
    return code, json.loads(capsys.readouterr().out)


def test_pass_fail_and_messages(tmp_path, capsys):
    f = setup(tmp_path)
    code, doc = run(capsys, str(f))
    assert code == 2
    st = {r["id"]: [x["status"] for x in r["results"]] for r in doc["requirements"]}
    assert st == {"R1": ["pass", "pass"], "R2": ["pass", "pass"], "R3": ["fail", "fail"], "R4": ["manual", "manual"]}
    r3 = next(r for r in doc["requirements"] if r["id"] == "R3")
    assert "blocked by `stop`" in r3["results"][0]["message"]
    code, doc = run(capsys, str(f), "--only", "R1,R2")
    assert code == 0 and [r["id"] for r in doc["requirements"]] == ["R1", "R2"]
    code, _ = run(capsys, str(f), "--only", "R1,R2", "--strict")
    assert code == 0
    code, _ = run(capsys, str(f), "--only", "R9")
    assert code == 1


def test_a_broken_requirement_is_unverified_never_pass(tmp_path, capsys):
    f = setup(tmp_path, REQS + 'require("R5", lambda m: m.nothing, text="Refers to a member that isn\'t there")\n')
    code, doc = run(capsys, str(f), "--only", "R5")
    r = doc["requirements"][0]
    assert r["results"][0]["status"] == "unverified" and "no member `nothing`" in r["results"][0]["message"]
    assert code == 0
    code, _ = run(capsys, str(f), "--only", "R5", "--strict")
    assert code == 2


def test_approve_lock_and_record(tmp_path, capsys):
    f = setup(tmp_path)
    code, _ = run(capsys, str(f), "--only", "R1", "--locked")
    assert code == 2                                     # nothing approved yet
    run(capsys, str(f), "--approve")
    code, doc = run(capsys, str(f), "--only", "R1,R2", "--locked")
    assert code == 0 and all(r["approval"] == "approved" for r in doc["requirements"])
    # Changing a requirement's text un-approves only it.
    f.write_text(f.read_text().replace("It slides out the front", "It slides out of the front"))
    code, doc = run(capsys, str(f), "--only", "R1,R2", "--locked")
    assert code == 2
    assert {r["id"]: r["approval"] for r in doc["requirements"]} == {"R1": "approved", "R2": "changed"}
    # Changing the context (a fixture) un-approves everything.
    f.write_text(f.read_text().replace("(0, 30)", "(0, 30.0)"))
    _, doc = run(capsys, str(f), "--only", "R1")
    assert doc["requirements"][0]["approval"] == "changed"
    # Recording a manual check lasts until the design changes.
    run(capsys, str(f), "--record", "R4", "Shook it: no rattle")
    _, doc = run(capsys, str(f), "--only", "R4")
    assert doc["requirements"][0]["results"][0]["status"] == "recorded"
    (tmp_path / "shelf.py").write_text(DESIGN.replace("18, 30, 8", "18, 30, 8.0"))
    _, doc = run(capsys, str(f), "--only", "R4")
    assert doc["requirements"][0]["results"][0]["status"] == "manual"


def test_a_design_that_doesnt_build_fails(tmp_path, capsys):
    f = setup(tmp_path)
    (tmp_path / "shelf.py").write_text(DESIGN.replace("    return {", "    raise ValueError('boom')\n    return {"))
    code, doc = run(capsys, str(f), "--only", "R1")
    assert code == 2 and doc["errors"] and "boom" in doc["requirements"][0]["results"][0]["message"]


def test_a_design_that_doesnt_load_is_the_designs_fault(tmp_path, capsys):
    f = setup(tmp_path)
    (tmp_path / "shelf.py").write_text("def build(:\n")
    code, doc = run(capsys, str(f))
    assert code == 2 and "shelf.py" in doc["error"] and doc["error"].startswith("the design doesn't load")
