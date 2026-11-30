"""The workbench's `build` message, run natively: members as meshes, and diagnostics (WB-010..WB-013)."""
from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("manifold3d")

from mortise.lite import _runner  # noqa: E402

CRADLE = Path(__file__).resolve().parents[1] / "examples" / "rack_cradle" / "rack_1u_cradle.py"


def test_builds_the_cradle_as_meshes():
    r = _runner.build({"rack_1u_cradle.py": CRADLE.read_text()}, "rack_1u_cradle.py", "rack_mount",
                      {"keystone": "right"})
    assert r["diagnostics"] == []
    assert r["tier"] == "lite" and r["exact"] is False
    names = [m["name"] for m in r["members"]]
    assert names == ["left", "right", "bar", "computer", "jack"]      # joint_fasteners is an empty list
    left = r["members"][0]
    assert len(left["positions"]) % 3 == 0 and len(left["indices"]) % 3 == 0
    assert len(left["faces"]) == len(left["indices"]) // 3
    assert max(left["faces"]) == left["face_count"] - 1 == 132          # CadQuery's 133 faces
    assert left["volume"] == pytest.approx(102325.67, rel=1e-4)


def test_unsupported_call_names_file_and_line():
    src = "import cadquery as cq\n\ndef build():\n    b = cq.Workplane().box(1, 1, 1)\n    return b.edges().fillet(0.1)\n"
    r = _runner.build({"part.py": src}, "part.py")
    (d,) = r["diagnostics"]
    assert d["kind"] == "lite-unsupported" and d["call"] == "fillet"
    assert d["file"] == "part.py" and d["line"] == 5
    assert "Build with Full" in d["message"]


def test_error_points_at_the_deepest_workspace_line():
    lib = "def width():\n    return 1 / 0\n"
    main = "import cadquery as cq\nfrom lib import width\n\ndef build():\n    return cq.Workplane().box(width(), 1, 1)\n"
    r = _runner.build({"main.py": main, "lib.py": lib}, "main.py")
    (d,) = r["diagnostics"]
    assert d["kind"] == "error" and d["type"] == "ZeroDivisionError"
    assert d["file"] == "lib.py" and d["line"] == 2


def test_imports_resolve_against_the_workspace_and_are_reloaded():
    main = "import cadquery as cq\nimport sizes\n\ndef build():\n    return cq.Workplane().box(sizes.W, 1, 1)\n"
    r1 = _runner.build({"main.py": main, "sizes.py": "W = 2\n"}, "main.py")
    r2 = _runner.build({"main.py": main, "sizes.py": "W = 5\n"}, "main.py")
    assert r1["members"][0]["volume"] == pytest.approx(2)
    assert r1["files_used"] == ["main.py", "sizes.py"]
    assert _runner.build({"main.py": main, "sizes.py": "W = 1\n", "other.py": ""}, "main.py")["files_used"] == ["main.py", "sizes.py"]
    assert r2["members"][0]["volume"] == pytest.approx(5)


def test_syntax_error_and_missing_entry():
    r = _runner.build({"bad.py": "def build(:\n"}, "bad.py")
    (d,) = r["diagnostics"]
    assert d["type"] == "SyntaxError" and d["file"] == "bad.py" and d["line"] == 1
    r = _runner.build({"x.py": "A = 1\n"}, "x.py")
    assert "has no function `build(**params)`" in r["diagnostics"][0]["message"]


def test_paths_cannot_leave_the_workspace():
    r = _runner.build({"../escape.py": "x = 1\n"}, "../escape.py")
    assert r["diagnostics"] and "leaves the workspace" in r["diagnostics"][0]["message"]


def test_missing_stdlib_module_message():
    finder = _runner._NotInLite()
    with pytest.raises(ModuleNotFoundError, match="isn't in the Lite tier's Python"):
        finder.find_spec("xml.dom")
    assert finder.find_spec("numpy") is None            # not stdlib: the normal error


def test_describe_finds_entry_params_and_variants():
    req = ('import rack_1u_cradle as design\nfrom mortise import subject\n'
           's = subject(design.rack_mount, variants=[{"keystone": k} for k in ("none", "left", "right")])\n')
    files = {"rack_1u_cradle.py": CRADLE.read_text(), "rack_1u_cradle.req.py": req}
    d = _runner.describe(files, "rack_1u_cradle.py")
    assert d["entry"] == "rack_mount"
    assert d["requirements"] == ["rack_1u_cradle.req.py"]
    params = {p["name"]: p for p in d["params"]}
    assert params["keystone"]["default"] == "right" and params["keystone"]["options"] == ["right", "none", "left"]
    assert params["vents"]["type"] == "bool"
    assert [v["label"] for v in d["variants"]] == ["keystone='none'", "keystone='left'", "keystone='right'"]


def test_describe_prefers_build_and_falls_back_to_a_function_with_defaults():
    src = "def helper(x):\n    pass\ndef lip():\n    pass\ndef union(*s):\n    pass\ndef make(w=2.5, n=3):\n    pass\n"
    assert _runner.describe({"a.py": src}, "a.py")["entry"] == "make"
    assert _runner.describe({"a.py": "def lip():\n    pass\ndef part():\n    pass\n"}, "a.py")["entry"] == "part"
    d = _runner.describe({"a.py": "def make(w=1):\n    pass\ndef build(width=40, label='x'):\n    pass\n"}, "a.py")
    assert d["entry"] == "build"
    assert [(p["name"], p["type"], p["int"]) for p in d["params"]] == [("width", "number", True), ("label", "text", False)]
    assert _runner.describe({"a.py": "def build(:\n"}, "a.py")["entry"] is None


def test_build_with_no_entry_uses_describe():
    r = _runner.build({"rack_1u_cradle.py": CRADLE.read_text()}, "rack_1u_cradle.py", None, {"keystone": "none"})
    assert r["entry"] == "rack_mount" and not r["diagnostics"]
    assert [m["name"] for m in r["members"]] == ["left", "right", "bar", "computer"]
