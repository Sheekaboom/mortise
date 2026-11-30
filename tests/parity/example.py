"""LK-041: the rack cradle example, and every mutant of it, built with CadQuery and with Lite.

    python -m tests.parity.example [--jobs 2]      # from the repository root; prints a Markdown report

Each case (the reference design and each copy in examples/rack_cradle/mutants.toml) is built for every
variant the requirements test, once with real CadQuery and once with the Lite kernel, and compared as
LK-040 says. A case is reported as:
- agree: every variant's members agree;
- differs: some member differs beyond tolerance (a Lite bug, unless listed in spec/lite-differences.md);
- unsupported: the copy uses a call Lite refuses (counts as neither);
- exact fails: CadQuery itself can't build the copy (the mutant is broken in a way Lite needn't match).
The exit code is 1 when any case differs.
"""
from __future__ import annotations

import argparse
import sys
import tomllib
import types
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = ROOT / "examples" / "rack_cradle"
MUTANTS = EXAMPLE / "mutants.toml"
# the variants rack_1u_cradle.req.py's subject() tests
VARIANTS = [{"keystone": k} for k in ("none", "left", "right")]


def cases() -> list[dict]:
    spec = tomllib.loads(MUTANTS.read_text(encoding="utf-8"))
    design = (MUTANTS.parent / spec["design"]).resolve()
    ref = {"id": "reference", "defect": False, "edit": [], "design": str(design)}
    return [ref] + [{**m, "design": str(design)} for m in spec["mutant"]]


def _text(case: dict) -> str:
    text = Path(case["design"]).read_text(encoding="utf-8")
    for e in case.get("edit", []):
        n = text.count(e["old"])
        if n != 1:
            raise LookupError(f"edit target found {n} times: {e['old'][:60]!r}")
        text = text.replace(e["old"], e["new"])
    return text


def _module(text: str, name: str):
    mod = types.ModuleType(name)
    mod.__file__ = name
    exec(compile(text, name, "exec"), mod.__dict__)
    return mod


def _build(text: str, use_lite: bool) -> list:
    """The design's members for every variant."""
    if use_lite:
        from mortise import lite
        with lite.activate():
            mod = _module(text, "rack_1u_cradle.py")
            return [mod.rack_mount(**v) for v in VARIANTS]
    mod = _module(text, "rack_1u_cradle.py")
    return [mod.rack_mount(**v) for v in VARIANTS]


def compare(case: dict) -> dict:
    """Build one case both ways and compare; returns {id, status, details}."""
    import cadquery as cq

    from mortise import lite
    from tests.parity._compare import differences, members

    out = {"id": case["id"], "defect": case.get("defect", True), "details": []}
    try:
        text = _text(case)
    except LookupError as e:
        return {**out, "status": "edit fails", "details": [str(e)]}
    try:
        exact = _build(text, False)
    except Exception as e:  # noqa: BLE001 - any failure of CadQuery itself
        return {**out, "status": "exact fails", "details": [f"{type(e).__name__}: {e}"]}
    try:
        approx = _build(text, True)
    except lite.LiteUnsupported as e:
        return {**out, "status": "unsupported", "details": [str(e)]}
    except Exception as e:  # noqa: BLE001 - CadQuery built it, Lite didn't: a Lite bug
        return {**out, "status": "differs", "details": [f"Lite failed to build: {type(e).__name__}: {e}"]}
    problems = []
    for v, e, a in zip(VARIANTS, exact, approx):
        where = ",".join(f"{k}={val}" for k, val in v.items()) + ": "
        problems += differences(members(e, cq), members(a, lite), where)
    return {**out, "status": "differs" if problems else "agree", "details": problems}


def run(jobs: int = 2, only: list[str] | None = None) -> list[dict]:
    todo = [c for c in cases() if not only or c["id"] in only]
    if jobs <= 1:
        return [compare(c) for c in todo]
    with ProcessPoolExecutor(jobs) as ex:
        return list(ex.map(compare, todo))


def markdown(results: list[dict]) -> str:
    counts: dict[str, int] = {}
    for r in results:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    lines = ["## Lite kernel vs CadQuery: rack cradle and its mutants (LK-041)", "",
             f"{len(results)} cases x {len(VARIANTS)} variants: " +
             ", ".join(f"**{n}** {s}" for s, n in sorted(counts.items())), "",
             "| Case | Defect | Result | Details |", "|---|---|---|---|"]
    for r in results:
        detail = "; ".join(r["details"])[:300].replace("|", "\\|")
        lines.append(f"| `{r['id']}` | {'yes' if r['defect'] else 'no'} | {r['status']} | {detail} |")
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--jobs", type=int, default=2)
    ap.add_argument("--only", nargs="*")
    args = ap.parse_args(argv)
    results = run(args.jobs, args.only)
    print(markdown(results))
    return 1 if any(r["status"] == "differs" for r in results) else 0


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    sys.exit(main())
