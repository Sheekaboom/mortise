"""LK-041: the rack cradle example builds in Lite for every variant and agrees with CadQuery.

The mutant comparison builds 37 copies x 3 variants with CadQuery (several minutes), so it is marked
`slow` and runs in its own CI job; run it locally with `pytest -m slow tests/parity/test_example.py`
or `python -m tests.parity.example`.
"""
from __future__ import annotations

import pytest

pytest.importorskip("cadquery")
pytest.importorskip("manifold3d")

from . import example  # noqa: E402


def test_reference_agrees_for_every_variant():
    r = example.compare(example.cases()[0])
    assert r["status"] == "agree", "\n".join(r["details"])


def test_every_mutant_edit_applies():
    for c in example.cases():
        example._text(c)


@pytest.mark.slow
def test_mutants_agree_or_are_unsupported():
    results = example.run(jobs=2)
    print("\n" + example.markdown(results))
    differ = [r for r in results if r["status"] == "differs"]
    assert not differ, "\n".join(f"{r['id']}: " + "; ".join(r["details"]) for r in differ)


def test_starter_bracket_agrees():
    """The workbench's starter example (examples/bracket) builds the same in Lite, for a few settings."""
    import types
    from pathlib import Path

    import cadquery as cq

    from mortise import lite

    from ._compare import differences, members
    src = (Path(__file__).resolve().parents[2] / "examples" / "bracket" / "bracket.py").read_text()

    def run(use_lite, **kw):
        mod = types.ModuleType("bracket")
        if use_lite:
            with lite.activate():
                exec(compile(src, "bracket.py", "exec"), mod.__dict__)
                return mod.build(**kw)
        exec(compile(src, "bracket.py", "exec"), mod.__dict__)
        return mod.build(**kw)

    for kw in ({}, {"rib": False}, {"width": 60.0, "hole": 5.5}):
        problems = differences(members(run(False, **kw), cq), members(run(True, **kw), lite), f"bracket{kw}")
        assert not problems, "\n".join(problems)
