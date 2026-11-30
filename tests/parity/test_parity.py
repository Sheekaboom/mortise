"""LK-040: every Lite kernel call builds what real CadQuery builds, within tolerance.

For each case in cases.py, both results must agree on:
- the bounding box, within 2 x lite_tolerance on each side;
- the volume, within 0.5% when the shape has curved faces and 1e-6 relative when all planar;
- the number of solids;
- the centre of mass, within 2 x lite_tolerance.
"""
from __future__ import annotations

import pytest

cq = pytest.importorskip("cadquery")
pytest.importorskip("manifold3d")

from mortise import lite  # noqa: E402

from .cases import CASES  # noqa: E402

TOL = 0.02


def _shapes(result, mod):
    """{member: shape} from a Workplane, a shape or a dict of them."""
    if isinstance(result, dict):
        out = {}
        for k, v in result.items():
            out.update({f"{k}{n}": s for n, s in _shapes(v, mod).items()})
        return out
    if isinstance(result, (list, tuple)):
        out = {}
        for i, v in enumerate(result):
            out.update({f"[{i}]{n}": s for n, s in _shapes(v, mod).items()})
        return out
    if isinstance(result, mod.Workplane):
        vals = [v for v in result.vals() if isinstance(v, mod.Shape)]
    else:
        vals = [result]
    assert vals, "the case returned no solid"
    if len(vals) == 1:
        return {"": vals[0]}
    return {f"[{i}]": v for i, v in enumerate(vals)}


def _curved(shape) -> bool:
    return any(f.geomType() != "PLANE" for f in shape.Faces())


@pytest.mark.parametrize("name", sorted(CASES))
def test_parity(name):
    fn = CASES[name]
    exact = _shapes(fn(cq), cq)
    approx = _shapes(fn(lite), lite)
    assert exact.keys() == approx.keys(), f"members differ: {sorted(exact)} vs {sorted(approx)}"
    for key, e in exact.items():
        a = approx[key]
        where = f"{name}{key}"
        eb, ab = e.BoundingBox(), a.BoundingBox()
        for side in ("xmin", "ymin", "zmin", "xmax", "ymax", "zmax"):
            d = abs(getattr(eb, side) - getattr(ab, side))
            assert d <= 2 * TOL, f"{where}: bounding box {side} differs by {d:.4f} mm " \
                                 f"(CadQuery {getattr(eb, side):.4f}, Lite {getattr(ab, side):.4f})"
        ev, av = e.Volume(), a.Volume()
        rel = abs(ev - av) / abs(ev)
        limit = 0.005 if _curved(e) else 1e-6
        assert rel <= limit, f"{where}: volume differs by {rel:.3%} (CadQuery {ev:.4f}, Lite {av:.4f}, limit {limit:.4%})"
        assert len(e.Solids()) == len(a.Solids()), f"{where}: {len(e.Solids())} solids vs {len(a.Solids())}"
        ec, ac = e.Center(), a.Center()
        d = (ec - cq.Vector(*ac.toTuple())).Length
        assert d <= 2 * TOL, f"{where}: centre of mass differs by {d:.4f} mm"
