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

from ._compare import differences, members  # noqa: E402


@pytest.mark.parametrize("name", sorted(CASES))
def test_parity(name):
    fn = CASES[name]
    problems = differences(members(fn(cq), cq), members(fn(lite), lite), name)
    assert not problems, "\n".join(problems)
