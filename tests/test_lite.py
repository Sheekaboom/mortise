"""The Lite kernel's contract outside geometry parity: refusing by name and line (LK-003),
standing in for `cadquery` only inside activate() (LK-004), and its tolerance setting (LK-012)."""
from __future__ import annotations

import sys

import pytest

pytest.importorskip("manifold3d")

from mortise import lite  # noqa: E402
from mortise.lite import LiteUnsupported  # noqa: E402
from mortise.lite._shapes import segments  # noqa: E402


def _line_of(marker: str) -> int:
    import inspect
    src, _ = inspect.getsourcelines(sys.modules[__name__])   # a module's lines, from line 1
    for i, text in enumerate(src, start=1):
        if marker in text and "_line_of" not in text:
            return i
    raise AssertionError(marker)


def test_unsupported_method_names_call_and_line():
    wp = lite.Workplane().box(10, 10, 10)
    with pytest.raises(LiteUnsupported) as e:
        wp.edges("|Z").fillet(1)  # MARK-fillet
    assert e.value.call == "fillet"
    assert e.value.line == _line_of("MARK-fillet")
    assert "needs the full OpenCascade kernel" in str(e.value)
    assert "Build with Full" in str(e.value)
    assert f"(line {e.value.line})" in str(e.value)


def test_unsupported_fillet_on_workplane():
    with pytest.raises(LiteUnsupported, match="`fillet`"):
        lite.Workplane().box(1, 1, 1).fillet(0.1)


def test_misspelt_method_is_an_attribute_error_not_unsupported():
    with pytest.raises(AttributeError) as e:
        lite.Workplane().boxx(1, 1, 1)
    assert not isinstance(e.value, LiteUnsupported)


@pytest.mark.parametrize("call", [
    lambda: lite.Workplane().rect(1, 1).extrude(1, taper=5),
    lambda: lite.Workplane().rect(1, 1).extrude("next"),
    lambda: lite.Workplane().cylinder(1, 1, angle=90),
    lambda: lite.Workplane().sphere(1, angle3=180),
])
def test_unsupported_arguments(call):
    with pytest.raises(LiteUnsupported, match=r"\(\w+=\)"):
        call()


def test_unsupported_module_names():
    for name in ("Assembly", "Sketch", "exporters", "Solid"):
        with pytest.raises(LiteUnsupported, match=f"`{name}`"):
            getattr(lite, name)


def test_activate_stands_in_only_inside_the_block():
    before = sys.modules.get("cadquery")
    with lite.activate():
        import cadquery as cq
        assert cq.__lite__ is True
        assert cq.Workplane is lite.Workplane
        with pytest.raises(LiteUnsupported, match="import OCP"):
            import OCP.gp  # noqa: F401
        with pytest.raises(LiteUnsupported, match="import cadquery.occ_impl"):
            import cadquery.occ_impl.shapes  # noqa: F401
    assert sys.modules.get("cadquery") is before
    if before is not None:
        import cadquery
        assert not hasattr(cadquery, "__lite__")


def test_tolerance_setting():
    old = lite.lite_tolerance
    try:
        n = segments(10)
        lite.lite_tolerance = old / 4
        assert lite.lite_tolerance == old / 4
        assert segments(10) > n
        assert segments(10) % 4 == 0
        with pytest.raises(ValueError):
            lite.lite_tolerance = 0
    finally:
        lite.lite_tolerance = old


def test_chord_error_within_tolerance():
    import math
    for r in (0.5, 2, 10, 100, 1000):
        n = segments(r)
        sag = r * (1 - math.cos(math.pi / n))
        assert sag <= lite.lite_tolerance + 1e-12, (r, n, sag)


def test_workplane_with_several_solids_needs_faces():
    wp = lite.Workplane().box(1, 1, 1).add(lite.Workplane().box(1, 1, 1).translate((3, 0, 0)).val())
    with pytest.raises(ValueError, match="planar faces"):
        wp.workplane()


def test_val_of_empty_stack_is_plane_origin():
    assert lite.Workplane("XY", origin=(1, 2, 3)).val() == lite.Vector(1, 2, 3)


def test_workplane_on_curved_face_is_unsupported():
    with pytest.raises(LiteUnsupported, match="curved face"):
        lite.Workplane().cylinder(10, 3).faces("%CYLINDER").workplane()


def test_selector_objects_are_unsupported_but_strings_work():
    wp = lite.Workplane().box(1, 1, 1)
    assert wp.faces(">Z").size() == 1
    with pytest.raises(LiteUnsupported, match="Selector object"):
        wp.faces(object())


def test_bad_selector_string_is_a_value_error():
    with pytest.raises(ValueError):
        lite.Workplane().box(1, 1, 1).faces(">Q")


def test_revolve_profile_crossing_axis_is_an_error():
    with pytest.raises(ValueError, match="crosses the axis"):
        lite.Workplane().rect(4, 4).revolve()
